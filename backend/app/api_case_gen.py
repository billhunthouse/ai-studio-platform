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
    else:
        resp_path = _resp_path(resp)
        # 列表项主键：优先契约里的 id；契约未列 id（Map 形态）时仍按 id 取，
        # 真实响应一般带 id，取不到会渲染 NULL → 0 行 → 不符（正确暴露问题）
        key = next((n for n in fields if _snake(n) == "id"), "id")
        ref = f"{{{{response.{resp_path}.{key}}}}}"

    col = _snake(key)
    sql = f"SELECT * FROM {tables[0]} WHERE {col} = {ref} LIMIT 5"
    return sql, {"mode": "consistency", "respPath": resp_path,
                 "fields": [f for f in fields[:8]]}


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


def gen_for_module(db: Any, pid: str, module_key: str) -> list[dict[str, Any]]:
    """按模块（路径首段）批量生成。module_key 如 'orders'。"""
    from sqlalchemy import select

    from .trace_models import TraceApi

    from sqlalchemy import text as _text

    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active")).all()

    def tables_of(api_id: str) -> list[str]:
        rows = db.execute(_text(
            "SELECT dst_id FROM trace_relations WHERE project_id=:pid AND src_id=:aid "
            "AND dst_type='table' AND status='confirmed'"), {"pid": pid, "aid": api_id}).fetchall()
        # dst_id 形如 table:{库}:{schema}:{表}：生成 SQL 用 schema.表（被测库按 schema 分域）
        out = []
        for (tid,) in rows:
            parts = tid.split(":")
            out.append(".".join(parts[2:]) if len(parts) >= 4 else parts[-1])
        return out

    out: list[dict[str, Any]] = []
    for a in apis:
        m = re.match(r"^/(?:api|admin)/([A-Za-z0-9_\-]+)", a.path)
        if m and m.group(1) == module_key:
            out.extend(gen_for_api(a, tables=tables_of(a.id)))
    return out
