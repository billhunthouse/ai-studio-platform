"""测试义务分析引擎（E1）：无测试资产时，从接口/表资产推导「该测什么」的义务清单。

与覆盖率对账的区别：覆盖率回答「已有用例覆盖了什么」；义务清单回答「这个接口应该测什么」，
不依赖任何已有用例。义务从静态资产规则化推导（方法/鉴权/关联表/字段语义），
再用现有用例做覆盖判定（义务类型 ↔ 用例证据映射）。

设计约束：
- 读时推导，不落表；人工豁免走 store 集合 obligation_waivers（留出口，本期无 UI）；
- 推导只依赖已扫描资产（trace_apis / trace_relations / trace_tables），离线可用；
- 覆盖判定只认用例里的机器证据（断言类型 / verifyDb.mode / dbCheck），不臆造。
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select, text as sql_text
from sqlalchemy.orm import Session

from .store import store
from .trace_models import TraceApi, TraceTable

# 义务类型枚举（与断言/证据的映射见 _covered_by）
OBLIGATION_TYPES = {
    "structure": "响应结构",
    "auth_reject": "鉴权拒绝",
    "db_landing": "落库回查",
    "db_consistency": "读取一致性",
    "page_boundary": "分页边界",
    "money_precision": "金额精度",
    "no_side_effect": "负向无副作用",
}

_MONEY = re.compile(r"amount|price|balance|fee|money|cost|total", re.I)
_PAGE_PARAM = re.compile(r"^(page|pageNum|pageNo|pageSize|size|limit|offset)$", re.I)
_PAGE_PATH = re.compile(r"/(list|page|search)(/|$)")
_EXPORT = re.compile(r"/export$|导出|CSV", re.I)
_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _is_export(api: TraceApi) -> bool:
    return bool(_EXPORT.search(api.path) or _EXPORT.search(api.summary or ""))


def _money_fields(api: TraceApi, tables: list[TraceTable]) -> list[str]:
    """金额相关字段：只认契约暴露的资金字段（响应字段 / 请求体字段）。

    表列名里的资金字段不算数：接口若不在契约里暴露金额，「金额精度」无法经 API
    机器验证——那是落库回查义务（db_landing）的范畴，不该重复计义务。
    """
    names: list[str] = []
    for f in (api.response_schema or {}).get("fields") or []:
        n = str(f.get("name") or "")
        if n and _MONEY.search(n):
            names.append(n)
    for f in (api.request_schema or {}).get("bodyFields") or []:
        n = str(f.get("name") or "")
        if n and _MONEY.search(n):
            names.append(n)
    return sorted(set(names))


def _page_params(api: TraceApi) -> list[str]:
    params = (api.request_schema or {}).get("params") or []
    hits = [str(p.get("name")) for p in params
            if isinstance(p, dict) and p.get("name") and _PAGE_PARAM.match(str(p["name"]))]
    if not hits and _PAGE_PATH.search(api.path):
        hits.append("(路径形态)")
    return hits


def derive_for_api(api: TraceApi, tables: list[TraceTable]) -> list[dict[str, Any]]:
    """单接口 → 义务清单（不做覆盖判定）。"""
    method = api.method.upper()
    obs: list[dict[str, Any]] = []

    def add(kind: str, reason: str, evidence: str = "") -> None:
        obs.append({"type": kind, "label": OBLIGATION_TYPES[kind], "reason": reason,
                    "evidence": evidence})

    # 导出端点（CSV 流）：响应非 JSON，结构/一致性/金额精度义务不适用，只保留鉴权
    export = _is_export(api)

    # 结构：所有非导出 JSON 接口都欠「关键字段存在」
    if not export:
        add("structure", "JSON 接口须校验响应关键字段存在（仅断 200 属弱断言）")

    # 鉴权：声明了身份要求的接口欠一条「无令牌被拒」
    auth = (api.auth_requirement or "public").lower()
    if auth != "public":
        add("auth_reject", f"契约声明 auth={api.auth_requirement}，须验证无令牌/越权被拒绝")

    # DB：写接口验落库；读接口验响应与库行一致（导出流无可比对记录，跳过一致性）
    if tables:
        table_names = ",".join(t.name for t in tables[:3])
        if method in _WRITE_METHODS:
            add("db_landing", f"写操作须按本次请求字段回查落库行（{table_names}）", table_names)
        elif method == "GET" and not export:
            add("db_consistency", f"读接口须校验响应与库行逐字段一致（{table_names}）", table_names)

    # 分页边界
    page_hits = _page_params(api)
    if page_hits:
        add("page_boundary", "分页接口须覆盖 空页/首页/超页/大页 边界", ",".join(page_hits))

    # 金额精度（导出端点的资金字段无法经 JSON 响应断言，跳过）
    money = [] if export else _money_fields(api, tables)
    if money:
        add("money_precision", "资金字段须验证精度与边界（不舍入误差/不溢出）", ",".join(money[:4]))

    # 负向无副作用：有必填字段的创建接口，且必须有可观测的落库目标（关联表）——
    # 无表接口的副作用（如 OSS 对象）当前无法机器验证，不计义务
    body_fields = (api.request_schema or {}).get("bodyFields") or []
    required = [f for f in body_fields if f.get("required")]
    if method == "POST" and required and tables:
        add("no_side_effect", "缺必填被拒时须验证无副作用（行数不变/不发消息）")

    return obs


def _covered_by(kind: str, api_cases: list[dict[str, Any]]) -> list[str]:
    """覆盖判定：返回覆盖了该义务的用例 id 列表（只认机器证据）。"""
    out: list[str] = []
    for c in api_cases:
        # 义务定向生成的用例自带 obligationType 标记，直接命中
        if c.get("obligationType") == kind:
            out.append(str(c.get("id")))
            continue
        assertions = c.get("assertions") or []
        types = {str(a.get("type") or "") for a in assertions}
        mode = str((c.get("verifyDb") or {}).get("mode") or "")
        title = str(c.get("title") or "")
        hit = False
        if kind == "structure":
            hit = bool(types & {"JSONPath", "响应字段存在"})
        elif kind == "auth_reject":
            hit = ("被拒绝" in types
                   or any(a.get("type") == "状态码" and str(a.get("expected")) in ("401", "403")
                          for a in assertions))
        elif kind == "db_landing":
            hit = mode == "landing" and bool(c.get("dbCheck"))
        elif kind == "db_consistency":
            # 详情接口用 consistency 回查单行；列表接口用 list_page 按表结构+入参
            # 构造同一页 SQL 做数量/逐行一致性校验，二者都是读取一致性证据。
            hit = mode in {"consistency", "list_page"} and bool(c.get("dbCheck"))
        elif kind == "no_side_effect":
            hit = mode == "no_side_effect"
        elif kind == "page_boundary":
            haystack = title + " " + " ".join(str(a.get("expression", "")) for a in assertions)
            hit = bool(re.search(r"分页|页码|页大小|pageNum|pageSize|超页|空页", haystack, re.I))
        elif kind == "money_precision":
            haystack = title + " " + " ".join(str(a.get("expression", "")) for a in assertions)
            hit = bool(_MONEY.search(haystack))
        if hit:
            out.append(str(c.get("id")))
    return out


def derive(db: Session, pid: str) -> dict[str, Any]:
    """全项目推导：接口 → 义务 → 用例覆盖判定 → 汇总统计。"""
    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active").order_by(TraceApi.path)).all()

    # 接口 → confirmed 关联表
    table_rows = db.execute(sql_text(
        "SELECT src_id, dst_id FROM trace_relations WHERE project_id=:pid "
        "AND src_type='api' AND dst_type='table' AND status='confirmed'"),
        {"pid": pid}).fetchall()
    table_ids = {dst for _, dst in table_rows}
    tables_by_id = {t.id: t for t in db.scalars(select(TraceTable).where(
        TraceTable.id.in_(table_ids))).all()} if table_ids else {}
    api_tables: dict[str, list[TraceTable]] = {}
    for src, dst in table_rows:
        t = tables_by_id.get(dst)
        if t:
            api_tables.setdefault(src, []).append(t)

    # 用例按 relatedApi 归组（只认未归档）
    cases_by_api: dict[str, list[dict[str, Any]]] = {}
    for c in store.all("testCases", pid):
        if c.get("archived"):
            continue
        related = str(c.get("relatedApi") or "")
        if related:
            cases_by_api.setdefault(related, []).append(c)

    waivers = {(w.get("apiId"), w.get("type")) for w in store.all("obligation_waivers", pid)}

    items: list[dict[str, Any]] = []
    total = covered = waived = 0
    by_type: dict[str, dict[str, int]] = {}
    for api in apis:
        label = f"{api.method.upper()} {api.path}"
        api_cases = cases_by_api.get(label, [])
        obs = []
        for o in derive_for_api(api, api_tables.get(api.id, [])):
            hit_by = _covered_by(o["type"], api_cases)
            if (api.id, o["type"]) in waivers:
                status = "waived"
                waived += 1
            elif hit_by:
                status = "covered"
                covered += 1
            else:
                status = "gap"
            total += 1
            bucket = by_type.setdefault(o["type"], {"total": 0, "covered": 0, "gap": 0, "waived": 0})
            bucket["total"] += 1
            bucket[status] += 1
            obs.append({**o, "status": status, "coveredBy": hit_by})
        if obs:
            items.append({
                "apiId": api.id, "method": api.method.upper(), "path": api.path,
                "service": api.service, "summary": api.summary,
                "obligations": obs,
                "covered": sum(1 for o in obs if o["status"] == "covered"),
                "gap": sum(1 for o in obs if o["status"] == "gap"),
            })

    items.sort(key=lambda x: (-x["gap"], x["path"]))
    return {
        "items": items,
        "stats": {
            "apis": len(items), "total": total, "covered": covered,
            "gap": total - covered - waived, "waived": waived,
            "byType": {k: v for k, v in sorted(by_type.items())},
            "labels": OBLIGATION_TYPES,
        },
    }
