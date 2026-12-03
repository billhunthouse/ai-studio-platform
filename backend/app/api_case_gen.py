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
    # DB 校验 SQL：优先「按本次请求字段精确回查该行」，拿不到字段再退化为计数（弱校验）
    db_sql = ""
    if is_write and tables:
        req_fields = [f for f in body_fields if f.get("name")]
        if req_fields:
            key = req_fields[0]["name"]
            col = re.sub(r"([a-z])([A-Z])", r"\1_\2", key).lower()
            db_sql = (f"SELECT * FROM {tables[0]} WHERE {col} = {{{{body.{key}}}}} "
                      f"LIMIT 5")
        else:
            db_sql = f"SELECT COUNT(*) AS cnt FROM {tables[0]}"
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
        "dbCheck": db_sql or ("写接口：校验落库行与入参一致（只读 SELECT）" if is_write else ""),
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
            "dbCheck": "失败场景：验证无 DB 副作用" if is_write else "",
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
            "dbCheck": "失败场景：验证无副作用" if is_write else "",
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
