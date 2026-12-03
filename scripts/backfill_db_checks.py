"""回填存量用例的 DB 校验配置（写接口落库/无副作用 + 读接口一致性）。

用法：
    cd backend && .venv/bin/python ../scripts/backfill_db_checks.py [--dry-run]

背景：旧版 api_case_gen 给写接口生成的是说明文字（如「失败场景：验证无副作用」），
读接口完全不生成 dbCheck。本脚本按当前契约 + trace_relations 的确认表映射，
重新计算 dbCheck / verifyDb 并写回，使所有接口用例都有可执行、语义正确的 DB 校验。
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.api_case_gen import _consistency_db, _write_db  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.store import store  # noqa: E402
from sqlalchemy import text as sa_text  # noqa: E402

PID = "ecommerce"
_SQL = re.compile(r"^(select|with)\b", re.I)


def _api_index(db) -> dict[tuple[str, str], dict]:
    rows = db.execute(sa_text("""
        SELECT a.id, a.method, a.path, a.request_schema, a.response_schema,
               array_agg(r.dst_id) FILTER (WHERE r.dst_type='table' AND r.status='confirmed') AS tables
        FROM trace_apis a
        LEFT JOIN trace_relations r ON r.src_id=a.id AND r.project_id=a.project_id
        WHERE a.project_id=:pid AND a.status='active'
        GROUP BY a.id, a.method, a.path, a.request_schema, a.response_schema
    """), {"pid": PID}).fetchall()
    out = {}
    for aid, method, path, req, resp, tables in rows:
        parsed = []
        for tid in tables or []:
            parts = str(tid).split(":")
            parsed.append(".".join(parts[2:]) if len(parts) >= 4 else parts[-1])
        out[(method.upper(), path)] = {
            "id": aid, "req": req or {}, "resp": resp or {}, "tables": parsed,
        }
    return out


def _is_negative(case: dict) -> bool:
    return any(k in str(case.get("title") or "") + str(case.get("designMethod") or "")
               for k in ("缺少", "缺失", "缺省", "未携带", "非法", "为空", "空提交", "超长"))


def _need_backfill(case: dict) -> bool:
    sql = str(case.get("dbCheck") or "").strip()
    # 空 SQL / 说明文字都要补；已有真实 SQL 的保留（避免覆盖人工修正）
    return not sql or not _SQL.match(sql)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    with SessionLocal() as db:
        api_index = _api_index(db)

    stats: Counter = Counter()
    for case in store.all("testCases"):
        case_type = case.get("caseType")
        related = str(case.get("relatedApi") or "").strip()
        parts = related.split(None, 1)
        if case_type != "api" or len(parts) != 2:
            continue
        method, path = parts[0].upper(), parts[1]
        info = api_index.get((method, path))
        if not info:
            stats["无契约匹配"] += 1
            continue

        # 已有真实 SQL 且当前已有 verifyDb：不动（保留人工或新生成器结果）
        # 导出类接口：CSV 流无 JSON 可比，清掉历史误配的一致性校验
        if method == "GET" and (path.endswith("/export") or "导出" in str(case.get("title") or "")):
            if case.get("dbCheck") or case.get("verifyDb"):
                case["dbCheck"] = ""
                case["verifyDb"] = {}
                if not args.dry_run:
                    store.put("testCases", case["id"], case)
            stats["导出类跳过"] += 1
            continue

        if not _need_backfill(case) and case.get("verifyDb"):
            stats["已就绪跳过"] += 1
            continue

        if method in ("POST", "PUT", "DELETE", "PATCH"):
            sql, verify = _write_db(True, info["tables"],
                                    info["req"].get("bodyFields") or [],
                                    negative=_is_negative(case))
            mode = "写-无副作用" if verify.get("mode") == "no_side_effect" else "写-落库"
        elif method == "GET":
            # 安全用例（未携带令牌）无数据可比对，不生成 DB 校验
            if _is_negative(case):
                sql, verify = "", {}
            else:
                sql, verify = _consistency_db(type("Api", (), {
                    "response_schema": info["resp"],
                    "request_schema": info["req"]})(), info["tables"])
            mode = "读-一致性" if sql else "读-跳过"
        else:
            continue

        if not sql:
            stats["无表映射跳过"] += 1
            case["dbCheck"] = ""
            case["verifyDb"] = {}
        else:
            case["dbCheck"] = sql
            case["verifyDb"] = verify
            stats[mode] += 1
        if not args.dry_run:
            store.put("testCases", case["id"], case)

    print("回填统计:", dict(stats))
    print("模式:", "DRY-RUN（未写库）" if args.dry_run else "已写回数据库")


if __name__ == "__main__":
    main()
