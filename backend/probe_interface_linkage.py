"""用例↔接口关联率基线测量（地基四 P0 前置指标，只读）。

口径（与《地基四评估》§5.2 一致）：
- 接口侧覆盖率 = 至少关联 1 条有效用例的接口数 / 接口总数
  · 接口来源优先 trace_apis（代码扫描产物）；不存在或为空时回落到 apiDefs（接口管理），并在输出中注明
  · 只统计 status='active' 的接口（trace_apis 无该列时视为全部）
- 用例侧有效率 = relatedApi 可解析且能对上接口的 API 类用例 / API 类用例数
- 数据充分性：接口数 < 10 或 API 类用例数 < 10 时判定 INSUFFICIENT，不给出达标/不达标结论

安全：只发 SELECT；事务设为只读；不写库、不改表。

用法：
    cd backend
    .venv/bin/python probe_interface_linkage.py                    # 使用 .env 的 DATABASE_URL
    .venv/bin/python probe_interface_linkage.py --database-url ... --project ecommerce --json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict

import psycopg

GATE = 0.70
MIN_INTERFACES = 10
MIN_API_CASES = 10
RELATED = re.compile(r"^(GET|POST|PUT|PATCH|DELETE)\s+(\S+)", re.IGNORECASE)
PLACEHOLDER = re.compile(r"\{[^}]*\}")


def load_dsn(explicit: str | None) -> str:
    if explicit:
        return explicit
    try:
        from app.config import settings

        url = settings.database_url
    except Exception:  # noqa: BLE001
        print("无法读取 app.config.settings，请用 --database-url 指定连接串", file=sys.stderr)
        raise SystemExit(2)
    return url.replace("postgresql+psycopg://", "postgresql://")


def table_exists(cur, name: str) -> bool:
    cur.execute("select to_regclass(%s) is not null", (f"public.{name}",))
    return bool(cur.fetchone()[0])


def load_interfaces(cur, project: str | None) -> tuple[str, list[dict]]:
    """返回 (来源, [{method, path, service}])。"""
    if table_exists(cur, "trace_apis"):
        cols = {row[0] for row in _columns(cur, "trace_apis")}
        where = ["1=1"]
        params: list = []
        if "status" in cols:
            where.append("status = 'active'")
        if project:
            where.append("project_id = %s")
            params.append(project)
        cur.execute(
            f"select method, path, coalesce(service,'') from trace_apis where {' and '.join(where)}",
            params,
        )
        rows = cur.fetchall()
        if rows:
            return "trace_apis", [{"method": m.upper(), "path": p, "service": s} for m, p, s in rows]

    # 回落：接口管理 apiDefs（documents JSONB）
    where = ["collection = 'apiDefs'"]
    params = []
    if project:
        where.append("data->>'projectId' = %s")
        params.append(project)
    cur.execute(f"select data from documents where {' and '.join(where)}", params)
    items = []
    for (data,) in cur.fetchall():
        method = str(data.get("method") or "").upper()
        path = str(data.get("path") or "")
        if method and path:
            items.append({"method": method, "path": path, "service": str(data.get("module") or "")})
    return "apiDefs", items


def _columns(cur, table: str) -> list[tuple]:
    cur.execute(
        "select column_name from information_schema.columns where table_schema='public' and table_name=%s",
        (table,),
    )
    return cur.fetchall()


def load_cases(cur, project: str | None) -> list[dict]:
    where = ["collection = 'testCases'", "coalesce((data->>'archived')::boolean, false) = false"]
    params: list = []
    if project:
        where.append("data->>'projectId' = %s")
        params.append(project)
    cur.execute(f"select data from documents where {' and '.join(where)}", params)
    return [data for (data,) in cur.fetchall()]


def normalize(path: str) -> str:
    return PLACEHOLDER.sub("*", path.split("?")[0].rstrip("/")) or "/"


def key(method: str, path: str) -> str:
    return f"{method.upper()} {normalize(path)}"


def measure(interfaces: list[dict], cases: list[dict]) -> dict:
    by_key: dict[str, list[int]] = defaultdict(list)
    for index, api in enumerate(interfaces):
        by_key[key(api["method"], api["path"])].append(index)

    api_cases = [c for c in cases if (c.get("caseType") == "api") or str(c.get("relatedApi") or "").strip()]
    linked = Counter()          # interface index -> 关联用例数
    parsed = 0
    dangling: list[str] = []
    dropped: list[str] = []
    for case in api_cases:
        raw = str(case.get("relatedApi") or "").strip()
        match = RELATED.match(raw)
        if not match:
            dropped.append(f"{case.get('id')}: {raw or '(空)'}")
            continue
        target = key(match.group(1), match.group(2))
        hits = by_key.get(target)
        if hits:
            parsed += 1
            for index in hits:
                linked[index] += 1
        else:
            dangling.append(f"{case.get('id')}: {raw}")

    covered = len(linked)
    total = len(interfaces)
    services: dict[str, dict] = defaultdict(lambda: {"total": 0, "covered": 0})
    uncovered = []
    for index, api in enumerate(interfaces):
        service = api.get("service") or "（未标注）"
        services[service]["total"] += 1
        if index in linked:
            services[service]["covered"] += 1
        else:
            uncovered.append(f"{api['method']} {api['path']}")

    return {
        "interfaces": total,
        "coveredInterfaces": covered,
        "coverageRate": round(covered / total, 4) if total else 0.0,
        "apiCases": len(api_cases),
        "resolvableCases": parsed,
        "caseRate": round(parsed / len(api_cases), 4) if api_cases else 0.0,
        "danglingRefs": dangling,
        "unparsableRefs": dropped,
        "uncovered": uncovered,
        "services": {k: {**v, "rate": round(v["covered"] / v["total"], 4) if v["total"] else 0.0}
                     for k, v in sorted(services.items(), key=lambda kv: -kv[1]["total"])},
    }


def verdict(result: dict) -> tuple[str, str]:
    if result["interfaces"] < MIN_INTERFACES or result["apiCases"] < MIN_API_CASES:
        return "INSUFFICIENT", (
            f"数据不足：接口 {result['interfaces']} 个（需≥{MIN_INTERFACES}）、"
            f"API 类用例 {result['apiCases']} 条（需≥{MIN_API_CASES}）。"
            "当前库不是真实项目数据集，不能给出达标结论。"
        )
    rate = result["coverageRate"]
    if rate >= GATE:
        return "PASS", f"接口覆盖率 {rate:.1%} ≥ 门槛 {GATE:.0%}，可立项地基四 P0。"
    return "FAIL", f"接口覆盖率 {rate:.1%} < 门槛 {GATE:.0%}，应先补用例↔接口关联。"


def main() -> None:
    parser = argparse.ArgumentParser(description="用例↔接口关联率基线测量（只读）")
    parser.add_argument("--database-url", help="覆盖 DATABASE_URL（postgresql://...）")
    parser.add_argument("--project", help="只统计指定项目 ID")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--top", type=int, default=20, help="未覆盖接口展示条数")
    args = parser.parse_args()

    dsn = load_dsn(args.database_url)
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            source, interfaces = load_interfaces(cur, args.project)
            cases = load_cases(cur, args.project)

    result = measure(interfaces, cases)
    status, message = verdict(result)
    payload = {"source": source, "project": args.project or "(全部)", "status": status,
               "message": message, **result,
               "uncovered": result["uncovered"][: args.top]}

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print(f"数据源：{source}　项目：{args.project or '(全部)'}")
    print(f"接口：{result['interfaces']} 个，其中被用例关联 {result['coveredInterfaces']} 个 → 覆盖率 {result['coverageRate']:.1%}")
    print(f"API 类用例：{result['apiCases']} 条，relatedApi 可解析并命中接口 {result['resolvableCases']} 条 → 有效率 {result['caseRate']:.1%}")
    if result["unparsableRefs"]:
        print(f"无法解析的 relatedApi：{len(result['unparsableRefs'])} 条（示例：{result['unparsableRefs'][:3]}）")
    if result["danglingRefs"]:
        print(f"指向不存在接口的引用：{len(result['danglingRefs'])} 条（示例：{result['danglingRefs'][:3]}）")
    if result["interfaces"]:
        print("\n按服务：")
        for name, stat in result["services"].items():
            print(f"  {name or '（未标注）'}: {stat['covered']}/{stat['total']} = {stat['rate']:.1%}")
    if result["uncovered"][: args.top]:
        print(f"\n未覆盖接口（前 {min(args.top, len(result['uncovered']))} 个）：")
        for item in result["uncovered"][: args.top]:
            print(f"  - {item}")
    print(f"\n判定：{status} —— {message}")


if __name__ == "__main__":
    main()
