"""接口用例生成器（契约 + 需求双驱动，订单模块试点）。

遵循 docs/规范文档/测试用例设计agent.md：
- 断言分层：HTTP 状态码 + Content-Type + 业务码 + 结构（关键字段存在）+ 安全（鉴权）；
  禁止弱断言（只断 200 / 只断 code==0）；
- 每条用例标注设计方法（等价类/边界值/错误猜测/安全）与判定依据（verify）；
- 写接口补 DB 校验提示（dbCheck 字段，执行侧只读 SELECT）。
"""
from __future__ import annotations

import re
from typing import Any

from .trace_models import TraceApi  # noqa: F401  # 类型

# 资金/库存/认证/下单/支付 → P0（规范 §3 优先级口径）
_P0_HINT = re.compile(r"order|pay|stock|auth|login|cart", re.I)


def _priority(path: str, kind: str) -> str:
    if _P0_HINT.search(path):
        return "P0"
    return "P1" if kind == "正向" else "P2"


def _assertion(kind: str, expression: str, expected: str) -> dict[str, str]:
    return {"type": kind, "expression": expression, "expected": expected}


def _structure_assertions(api: Any) -> list[dict[str, str]]:
    """结构层：按响应契约形态推导关键字段断言（page → data.records；void → 省略）。"""
    resp = api.response_schema or {}
    shape = str(resp.get("shape") or "")
    fields = [f for f in (resp.get("fields") or []) if f.get("name")][:2]
    out: list[dict[str, str]] = []
    if shape == "page":
        # 服务端分页形态不统一（records 数组 / 纯数组），只断言 data 非空
        out.append(_assertion("响应字段存在", "$.data", "非空"))
    elif shape == "empty" or str(resp.get("wrapper")) == "void":
        return []  # 无数据体的写接口：结构层省略，由状态码/业务码承载
    else:
        out.append(_assertion("响应字段存在", "$.data", "非空"))
        for f in fields[:2]:
            out.append(_assertion("响应字段存在", f"$.data.{f['name']}", "存在"))
    return out[:3]


def _snake(name: str) -> str:
    return re.sub(r"([a-z])([A-Z])", r"\1_\2", str(name)).lower()


def _resp_path(resp: Any) -> str:
    """从响应契约形态推断记录所在路径（data / data.items.0 / data.records.0）。"""
    shape = str((resp or {}).get("shape") or "")
    return "data.items.0" if shape == "page" else "data"


def _consistency_db(api: Any, tables: list[str] | None) -> tuple[str, dict[str, Any]]:
    """GET 读接口：按本次请求的记录主键回查同一行，逐字段比对响应与 DB（读取一致性）。

    详情接口（契约声明 path 参数）用 {{path.id}} 定位；列表接口用响应里的
    {{response.data.items.0.id}} 定位。两者都是「本次真实取到的行」，避免拿固定样本误判。
    """
    path = str(getattr(api, "path", "") or "")
    if not tables or path.endswith("/export") or "导出" in str(getattr(api, "summary", "") or ""):
        return "", {}  # 导出流非 JSON，无可比对记录
    resp = api.response_schema or {}
    fields = [f.get("name") for f in (resp.get("fields") or []) if f.get("name")]
    params = (api.request_schema or {}).get("params") or []
    path_names = [p.get("name") for p in params
                  if isinstance(p, dict) and p.get("in") == "path" and p.get("name")]

    if path_names:
        # 详情接口：路径 id 即目标行主键（常见 id / orderId / spuId 等）
        key = next((n for n in path_names if _snake(n) == "id"), path_names[0])
        ref = f"{{{{path.{key}}}}}"
        resp_path = "data"
        col = _snake(key)
        sql = f"SELECT * FROM {tables[0]} WHERE {col} = {ref} LIMIT 5"
        return sql, {"mode": "consistency", "respPath": resp_path,
                     "fields": [f for f in fields[:8]]}

    # 列表接口：按「表结构 + 请求入参」构造同一页 SQL（软删除/排序/筛选/分页），
    # 不依赖接口返回值回填。运行时由 db_check 根据实际表列与 query 参数展开占位符。
    resp_path = _resp_path(resp)
    key = next((n for n in fields if _snake(n) == "id"), "id")
    query_names = {str(p.get("name")) for p in params
                   if isinstance(p, dict) and p.get("in") == "query"}
    paginated = "page" in query_names and "size" in query_names
    if paginated:
        sql = (f"SELECT * FROM {tables[0]} WHERE 1=1 {{{{soft_delete}}}} {{{{query_filters}}}} "
               f"ORDER BY {{{{order_by}}}} LIMIT {{{{query.size}}}} "
               f"OFFSET (({{{{query.page}}}} - 1) * {{{{query.size}}}})")
    else:
        # 接口不接受分页参数（返回全部记录）：DB 也必须查全量，否则数量一致性会假失败
        sql = (f"SELECT * FROM {tables[0]} WHERE 1=1 {{{{soft_delete}}}} {{{{query_filters}}}} "
               f"ORDER BY {{{{order_by}}}}")
    return sql, {"mode": "list_page", "respPath": resp_path,
                 "key": key, "fields": fields[:8]}


def _write_db(write: bool, tables: list[str] | None, body_fields: list[dict],
              negative: bool = False) -> tuple[str, dict[str, Any]]:
    """写接口：正向按入参回查落库行；负向比较请求前后表行数（无副作用）。"""
    if not write or not tables:
        return "", {}
    table = tables[0]
    if negative:
        return f"SELECT COUNT(*) AS cnt FROM {table}", {"mode": "no_side_effect"}
    req = [f for f in body_fields if f.get("name")]
    if req:
        key = req[0]["name"]
        return (f"SELECT * FROM {table} WHERE {_snake(key)} = {{{{body.{key}}}}} LIMIT 5",
                {"mode": "landing"})
    return f"SELECT COUNT(*) AS cnt FROM {table}", {"mode": "landing"}


def gen_for_api(api: Any, requirement_id: str = "", tables: list[str] | None = None) -> list[dict[str, Any]]:
    """为一个接口生成用例集（草稿，待评审）。全部断言可指回契约/源码。"""
    method = api.method.upper()
    path = api.path
    label = f"{method} {path}"
    summary = api.summary or label
    is_write = method in ("POST", "PUT", "DELETE", "PATCH")
    auth = (api.auth_requirement or "public").lower()

    body_fields = (api.request_schema or {}).get("bodyFields") or []
    required = [f for f in body_fields if f.get("required")]

    cases: list[dict[str, Any]] = []

    # ---- 正向（功能正向：API 响应 + 结构 + 业务语义弱形式）
    # 导出类端点（CSV 流）响应不是 JSON：不断言 Content-Type/业务码/结构
    is_export = path.endswith("/export") or "导出" in summary or "CSV" in summary.upper()
    positive_assertions = [_assertion("状态码", "-", "200")]
    if not is_export:
        positive_assertions.append(_assertion("响应头包含", "Content-Type", "json"))
        positive_assertions.append(_assertion("JSONPath", "$.code", "0"))
        positive_assertions.extend(_structure_assertions(api))
    steps = [f"按契约构造请求（traceId 透传：X-Request-Id）", f"调用 {label}", "校验响应"]
    if is_write:
        steps.append("（写接口）请求入参与落库行逐字段比对（DB 校验标记）")
    base = {"relatedApi": label, "module": api.service or "未分组", "caseType": "api"}
    # 契约里请求体是 Map 等无字段声明：断言可生成，但执行前必须人工补测试数据（不臆造字段）
    if is_write and not body_fields:
        base["needsTestData"] = True
    # DB 校验：写接口验落库；读接口验「接口响应与 DB 行一致」
    if is_write:
        db_sql, verify_db = _write_db(True, tables, body_fields)
    else:
        db_sql, verify_db = _consistency_db(api, tables)
    cases.append({
        **base,
        "title": f"{summary}-正常调用",
        "kind": "正向", "designMethod": "等价类划分",
        "priority": _priority(path, "正向"),
        "precondition": "目标环境可用；合法身份令牌已就绪" if auth != "public" else "无",
        "steps": steps,
        "expected": "HTTP 200 且 code=0，响应结构关键字段存在",
        "assertions": positive_assertions,
        "verify": "依据：接口契约（代码扫描 trace_apis）" + (f" + 需求 {requirement_id}" if requirement_id else ""),
        "dbCheck": db_sql, "verifyDb": verify_db,
    })

    # ---- 边界/逆向（每个必填字段一条缺失用例）
    # 仅 POST 创建：PUT/PATCH 通常是局部更新（缺字段=不更新），不构成负向场景
    for f in (required[:3] if method == "POST" else []):
        fname = f.get("name", "字段")
        cases.append({
            **base,
            "title": f"{summary}-缺少必填 {fname}",
            "kind": "边界", "designMethod": "边界值分析",
            "priority": "P2",
            "precondition": "无",
            "steps": [f"请求体缺省必填字段 {fname}", f"调用 {label}", "校验参数错误响应"],
            "expected": "HTTP 400 或业务码 40000，且无副作用（不落库/不发消息）",
            "assertions": [_assertion("被拒绝", "-", "拒绝")],
            "verify": f"依据：契约 bodyFields.{fname} required=true（代码扫描）",
            "dbCheck": _write_db(True, tables, body_fields, negative=True)[0],
            "verifyDb": _write_db(True, tables, body_fields, negative=True)[1],
        })

    # ---- 安全（鉴权）
    if auth != "public":
        cases.append({
            **base,
            "title": f"{summary}-未携带令牌",
            "kind": "安全", "designMethod": "错误猜测（鉴权缺失）",
            "priority": _priority(path, "安全"),
            "precondition": "无有效登录态",
            "steps": [f"不带 Authorization 调用 {label}", "校验拒绝响应"],
            "expected": "HTTP 401/403，不泄露业务数据，无副作用",
            "assertions": [_assertion("状态码", "-", "401")],
            "verify": f"依据：契约 auth={api.auth_requirement}（代码扫描 @PreAuthorize/注解）",
            "dbCheck": _write_db(True, tables, body_fields, negative=True)[0],
            "verifyDb": _write_db(True, tables, body_fields, negative=True)[1],
        })

    return cases


def tables_of_api(db: Any, pid: str, api_id: str) -> list[str]:
    """接口 → confirmed 关联表（SQL 用 schema.表，被测库按 schema 分域）。"""
    from sqlalchemy import text as _text
    rows = db.execute(_text(
        "SELECT dst_id FROM trace_relations WHERE project_id=:pid AND src_id=:aid "
        "AND dst_type='table' AND status='confirmed'"), {"pid": pid, "aid": api_id}).fetchall()
    # dst_id 形如 table:{库}:{schema}:{表}
    out = []
    for (tid,) in rows:
        parts = tid.split(":")
        out.append(".".join(parts[2:]) if len(parts) >= 4 else parts[-1])
    return out


_MONEY_FIELD = re.compile(r"amount|price|balance|fee|money|cost|total", re.I)


def _page_param_names(api: Any) -> tuple[str, str] | None:
    """从契约找分页参数的真实名字（page/pageNum/pageNo + size/pageSize/limit）。找不到不臆造。"""
    params = (api.request_schema or {}).get("params") or []
    names = [str(p.get("name")) for p in params if isinstance(p, dict) and p.get("name")]
    page = next((n for n in names if n.lower() in ("page", "pagenum", "pageno", "pageindex")), "")
    size = next((n for n in names if n.lower() in ("size", "pagesize", "limit", "pagesize")), "")
    return (page, size) if page else None


def gen_for_obligation(api: Any, obligation_type: str, tables: list[str] | None = None,
                       requirement_id: str = "") -> list[dict[str, Any]]:
    """义务定向生成（E1）：只补某类测试义务缺口的用例，比按接口全量生成省 token。

    - money_precision：读接口金额一致性（真实可执行）/ 写接口金额边界（需补测试数据）；
    - page_boundary：首页最小页 / 超页空页 / 大页上限（query 用契约真实参数名）；
    - no_side_effect：缺必填被拒无副作用；无必填字段的 POST 用「空提交+无令牌」负向。
    """
    if obligation_type not in ("money_precision", "page_boundary", "no_side_effect"):
        raise ValueError(f"暂不支持的义务类型：{obligation_type}"
                         "（已支持 money_precision / page_boundary / no_side_effect）")

    method = api.method.upper()
    label = f"{method} {api.path}"
    summary = api.summary or label
    base = {"relatedApi": label, "module": api.service or "未分组", "caseType": "api"}
    body_fields = [f for f in ((api.request_schema or {}).get("bodyFields") or []) if f.get("name")]

    # ======================= 分页边界 =======================
    if obligation_type == "page_boundary":
        if method != "GET":
            return []
        names = _page_param_names(api)
        if not names:
            return []  # 契约未声明分页参数，query 名不能臆造
        page_p, size_p = names
        size_q = f"&{size_p}" if size_p else ""
        verify_base = "依据：测试义务「分页边界」（契约分页参数）"
        specs = [
            ("首页最小页", f"{page_p}=1{size_q}=1" if size_p else f"{page_p}=1",
             "第一页且页大小为 1：返回正常，总数与记录数结构正确"),
            ("超页空页", f"{page_p}=999999{size_q}=20" if size_p else f"{page_p}=999999",
             "远超总页数：返回正常空列表，不报 500、不泄露异常堆栈"),
            ("大页上限", f"{page_p}=1{size_q}=1000" if size_p else f"{page_p}=1",
             "超大页大小：服务端正常处理或明确拒绝（限流/封顶），不 500"),
        ]
        out = []
        for tag, query, expected in specs:
            out.append({
                **base,
                "title": f"{summary}-分页边界·{tag}",
                "kind": "边界", "designMethod": "边界值分析", "priority": "P2",
                "precondition": "目标环境可用；列表有样本数据",
                "steps": [f"以 {query} 调用 {label}", "校验响应"],
                "expected": f"HTTP 200 且 code=0；{expected}",
                "assertions": [_assertion("状态码", "-", "200"),
                               _assertion("JSONPath", "$.code", "0"),
                               _assertion("响应字段存在", "$.data", "非空")],
                "verify": verify_base + (f" + 需求 {requirement_id}" if requirement_id else ""),
                "requestQuery": query,
                "obligationType": "page_boundary",
            })
        return out

    # ======================= 负向无副作用 =======================
    if obligation_type == "no_side_effect":
        if method not in ("POST", "PUT", "PATCH") or not tables:
            return []
        count_sql = f"SELECT COUNT(*) AS cnt FROM {tables[0]}"
        verify_db = {"mode": "no_side_effect"}
        verify_base = "依据：测试义务「负向无副作用」（被拒请求不得落库/发消息）"
        required = [f for f in body_fields if f.get("required")]
        if required:
            fname = str(required[0]["name"])
            return [{
                **base,
                "title": f"{summary}-缺少必填 {fname}·无副作用",
                "kind": "边界", "designMethod": "边界值分析", "priority": "P1",
                "precondition": "目标环境可用",
                "steps": [f"请求体缺少必填字段 {fname}（其余为空）", f"调用 {label}",
                          "校验被拒绝，且目标表行数与请求前一致"],
                "expected": "HTTP 400 或业务码非 0；目标表行数不变（无副作用）",
                "assertions": [_assertion("被拒绝", "-", "拒绝")],
                "verify": verify_base + (f" + 需求 {requirement_id}" if requirement_id else ""),
                "dbCheck": count_sql, "verifyDb": verify_db,
                "obligationType": "no_side_effect",
            }]
        # 无必填字段的 POST（如 refresh/logout/发短信）：空提交 + 无令牌负向
        return [{
            **base,
            "title": f"{summary}-空提交且无令牌·无副作用",
            "kind": "安全", "designMethod": "错误猜测（鉴权缺失）", "priority": "P1",
            "precondition": "无有效登录态",
            "steps": [f"不带令牌、空 JSON 体调用 {label}", "校验被拒绝，且目标表行数不变"],
            "expected": "HTTP 400/401/403 或业务码非 0；目标表行数不变（无副作用）",
            "assertions": [_assertion("被拒绝", "-", "拒绝")],
            "verify": verify_base + (f" + 需求 {requirement_id}" if requirement_id else ""),
            "dbCheck": count_sql, "verifyDb": verify_db,
            "obligationType": "no_side_effect",
        }]

    # ======================= 金额精度 =======================
    verify_base = "依据：测试义务「金额精度」（资金字段命中契约/表结构）"
    resp_fields = [str(f.get("name")) for f in ((api.response_schema or {}).get("fields") or [])
                   if f.get("name") and _MONEY_FIELD.search(str(f["name"]))]
    money_body = [str(f["name"]) for f in body_fields if _MONEY_FIELD.search(str(f["name"]))]

    cases: list[dict[str, Any]] = []

    # 读接口：金额精度一致（响应金额字段与 DB 行逐字段比对）
    if method == "GET" and resp_fields and tables:
        db_sql, verify_db = _consistency_db(api, tables)
        if db_sql:
            verify_db = {**verify_db, "fields": resp_fields[:8]}  # 比对收窄到资金字段
            # 记录路径在分页形态下契约猜不准（items/records/list 都有，db_check 有兼容展开），
            # 字段存在断言只打到稳定的 $.data；金额比对由「接口与DB一致」断言承载
            rec = str(verify_db.get("respPath") or "data")
            field_assertions = (
                [_assertion("响应字段存在", f"$.data.{f}", "存在") for f in resp_fields[:2]]
                if rec == "data" else
                [_assertion("响应字段存在", "$.data", "非空")]
            )
            cases.append({
                **base,
                "title": f"{summary}-金额精度一致",
                "kind": "正向", "designMethod": "边界值分析", "priority": "P0",
                "precondition": "目标环境可用；存在含非零金额的样本数据",
                "steps": [f"调用 {label} 取到含金额字段的记录",
                          f"响应金额字段（{', '.join(resp_fields[:3])}）与 DB 行逐字段比对"],
                "expected": "金额字段响应值与库值完全一致（无舍入误差/无单位错位）",
                "assertions": [_assertion("状态码", "-", "200"),
                               _assertion("JSONPath", "$.code", "0"),
                               *field_assertions],
                "verify": verify_base + (f" + 需求 {requirement_id}" if requirement_id else ""),
                "dbCheck": db_sql, "verifyDb": verify_db,
                "obligationType": "money_precision",
            })

    # 写接口：金额边界（0.01 / 上限）+ 落库回查；其余必填字段人工补（不臆造）
    if method in ("POST", "PUT", "PATCH") and money_body and tables:
        col = _snake(money_body[0])
        cases.append({
            **base,
            "title": f"{summary}-金额边界（{money_body[0]}）",
            "kind": "边界", "designMethod": "边界值分析", "priority": "P0",
            "precondition": "目标环境可用；合法身份令牌已就绪",
            "steps": [f"以 {money_body[0]}=0.01 与 99999999.99 两次构造合法请求（其余必填字段按契约补齐）",
                      f"调用 {label}", "校验两次均正确处理且落库值与请求值一致"],
            "expected": "边界金额被正确接受并原样落库（无精度丢失/无溢出）",
            "assertions": [_assertion("状态码", "-", "200"),
                           _assertion("JSONPath", "$.code", "0")],
            "verify": verify_base + (f" + 需求 {requirement_id}" if requirement_id else ""),
            "dbCheck": f"SELECT * FROM {tables[0]} WHERE {col} = {{{{body.{money_body[0]}}}}} LIMIT 5",
            "verifyDb": {"mode": "landing"},
            "needsTestData": True,  # 边界金额之外的必填字段需人工补齐
            "obligationType": "money_precision",
        })

    return cases


def gen_for_module(db: Any, pid: str, module_key: str) -> list[dict[str, Any]]:
    """按模块（路径首段）批量生成。module_key 如 'orders'。"""
    from sqlalchemy import select

    from .trace_models import TraceApi

    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active")).all()

    out: list[dict[str, Any]] = []
    for a in apis:
        m = re.match(r"^/(?:api|admin)/([A-Za-z0-9_\-]+)", a.path)
        if m and m.group(1) == module_key:
            out.extend(gen_for_api(a, tables=tables_of_api(db, pid, a.id)))
    return out
