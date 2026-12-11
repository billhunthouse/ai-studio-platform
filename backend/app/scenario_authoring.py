"""智能场景编排：接口资源分组、目标匹配与可运行场景草稿生成。"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from . import api_scenario
from .db import SessionLocal
from .trace_models import TraceApi

_PARAM = re.compile(r"^(\{[^/{}]+\}|<[^/<>]+>|:[A-Za-z_][\w-]*|\$\{[^/{}]+\})$")
_CN_RUN = re.compile(r"[一-鿿]+")
_WORD = re.compile(r"[a-z0-9]{3,}")
_NAME_FIELDS = ("name", "title", "nickName", "nickname")


def _resource_path(path: str) -> str:
    """去掉路径参数及其后续段，得到资源前缀：/admin/warehouses/{id} → /admin/warehouses。"""
    clean = str(path or "").split("?", 1)[0]
    segments: list[str] = []
    for segment in clean.split("/"):
        if not segment:
            continue
        # 模板参数与已替换的具体数字 id 都视为资源边界
        if _PARAM.match(segment) or segment.isdigit():
            break
        segments.append(segment)
    return "/" + "/".join(segments) if segments else "/"


def _tokens(text: str) -> set[str]:
    value = str(text or "").lower()
    words = set(_WORD.findall(value))
    for run in _CN_RUN.findall(value):
        words.update(run[index:index + 2] for index in range(max(0, len(run) - 1)))
    return words


def _label(prefix: str, items: list[dict[str, Any]]) -> str:
    for item in items:
        summary = str(item.get("summary") or "")
        if item.get("method") == "POST" and not _PARAM.match(str(item.get("path") or "").rsplit("/", 1)[-1]):
            for verb in ("创建", "新增", "添加", "新建", "保存"):
                if summary.startswith(verb) and len(summary) > len(verb):
                    return summary[len(verb):]
    return prefix.rsplit("/", 1)[-1] or prefix


def _load_apis(pid: str) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(TraceApi).where(
            TraceApi.project_id == pid, TraceApi.status == "active")).all()
        return [{
            "method": str(row.method or "").upper(),
            "path": str(row.path or ""),
            "summary": str(row.summary or ""),
            "service": str(row.service or ""),
            "request_schema": row.request_schema or {},
            "response_schema": row.response_schema or {},
        } for row in rows]


def _classify(prefix: str, item: dict[str, Any]) -> str:
    method = item["method"]
    path = str(item["path"] or "").rstrip("/")
    exact = path == prefix
    with_param = bool(re.fullmatch(re.escape(prefix) + r"/\{[^/{}]+\}", path))
    if method == "POST" and exact:
        return "create"
    if method == "GET" and exact:
        return "list"
    if method == "GET" and with_param:
        return "detail"
    if method in ("PUT", "PATCH") and with_param:
        return "update"
    if method == "DELETE" and with_param:
        return "delete"
    return ""


def _pick(picked: dict[str, dict[str, Any]], kind: str, item: dict[str, Any]) -> None:
    current = picked.get(kind)
    if current is None or (not current.get("summary") and item.get("summary")):
        picked[kind] = item


def _group(apis: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for item in apis:
        prefix = _resource_path(item["path"])
        if prefix == "/":
            continue
        group = groups.setdefault(prefix, {"path": prefix, "items": [], "picked": {}})
        group["items"].append(item)
        kind = _classify(prefix, item)
        if kind:
            _pick(group["picked"], kind, item)
    resources = []
    for prefix, group in groups.items():
        if not group["picked"]:
            continue
        label = _label(prefix, group["items"])
        methods = {
            kind: f"{item['method']} {item['path']}" for kind, item in group["picked"].items()
        }
        resources.append({
            "path": prefix, "label": label,
            "count": len(group["items"]), "methods": methods,
            "summaries": [item["summary"] for item in group["items"] if item["summary"]],
            "picked": group["picked"],
        })
    resources.sort(key=lambda item: (-item["count"], item["path"]))
    return resources


def resources(pid: str) -> list[dict[str, Any]]:
    """可编排资源候选（只返回对外字段）。"""
    return [{
        "path": item["path"], "label": item["label"],
        "count": item["count"], "methods": item["methods"],
    } for item in _group(_load_apis(pid))]


def _score(goal: str, resource: dict[str, Any]) -> int:
    goal_tokens = _tokens(goal)
    resource_tokens = _tokens(" ".join([
        resource["label"], resource["path"], " ".join(resource["summaries"]),
    ]))
    return len(goal_tokens & resource_tokens)


def _select_resource(pid: str, goal: str, resource_path: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    grouped = _group(_load_apis(pid))
    if resource_path:
        for item in grouped:
            if item["path"] == resource_path:
                return item, grouped
        raise ValueError(f"资源不存在：{resource_path}")
    if not goal.strip():
        raise ValueError("请选择资源或输入目标描述")
    scored = sorted(grouped, key=lambda item: _score(goal, item), reverse=True)
    if not scored or _score(goal, scored[0]) <= 0:
        raise ValueError("没有匹配到接口资源，请从候选资源中选择")
    return scored[0], scored


def _name_field(schema: dict[str, Any] | None) -> str:
    fields = (schema or {}).get("bodyFields") or []
    for field in fields:
        if field.get("name") in _NAME_FIELDS:
            return str(field["name"])
    for field in fields:
        if field.get("required") and str(field.get("type") or "").lower() == "string":
            return str(field["name"])
    return ""


def _ok_assertions(extra_data: bool = False) -> list[dict[str, Any]]:
    items = [
        {"type": "状态码", "expression": "-", "expected": "200"},
        {"type": "JSONPath", "expression": "$.code", "expected": "0"},
    ]
    if extra_data:
        items.append({"type": "响应字段存在", "expression": "$.data", "expected": "非空"})
    return items


def _step(index: int, name: str, endpoint: str, *, request_query: str = "", extractions=None,
          assertions=None, continue_on_failure=False, teardown=False) -> dict[str, Any]:
    return {
        "id": f"st-{index}", "order": index, "name": name, "endpoint": endpoint,
        "requestQuery": request_query, "requestHeaders": {}, "requestBody": None,
        "extractions": extractions or [], "assertions": assertions or [],
        "continueOnFailure": continue_on_failure, "teardown": teardown,
        "sourceStep": "智能编排", "unmapped": False,
    }


def _build_steps(prefix: str, picked: dict[str, dict[str, Any]], cleanup: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    label = _label(prefix, list(picked.values()))
    variable = api_scenario._variable_name(prefix, "id")
    steps: list[dict[str, Any]] = []
    warnings: list[str] = []
    create = picked.get("create")
    update = picked.get("update")
    detail = picked.get("detail")
    list_api = picked.get("list")
    delete = picked.get("delete")
    name_field = _name_field((update or create or {}).get("request_schema"))
    has_variable = bool(create)

    def endpoint(api: dict[str, Any]) -> str:
        path = str(api["path"])
        if has_variable:
            path = re.sub(r"\{[^/{}]+\}", "${" + variable + "}", path)
        return f"{api['method']} {path}"

    write_step = 0
    if create:
        steps.append(_step(
            len(steps) + 1, create.get("summary") or f"创建{label}", endpoint(create),
            extractions=[{"name": variable, "expression": "$.data.id|$.id|$.data"}],
            assertions=_ok_assertions(extra_data=True)))
        write_step = len(steps)
    if update:
        steps.append(_step(
            len(steps) + 1, update.get("summary") or f"更新{label}", endpoint(update),
            assertions=_ok_assertions()))
        write_step = len(steps)
    if detail:
        assertions = _ok_assertions()
        if name_field and write_step:
            assertions.append({
                "type": "JSONPath", "expression": f"$.data.{name_field}",
                "expected": f"${{step{write_step}.requestBody.{name_field}}}",
            })
        steps.append(_step(len(steps) + 1, detail.get("summary") or f"查询{label}详情", endpoint(detail),
                           assertions=assertions))
    if list_api:
        params = (list_api.get("request_schema") or {}).get("params") or []
        query_names = {str(item.get("name")) for item in params if item.get("in") == "query"}
        name_param = next((name for name in _NAME_FIELDS if name in query_names), "")
        paginated = bool(query_names & {"page", "size"})
        # 更新会改名，列表应按最后一次写入的名称定位新建数据
        name_ref = f"${{step{write_step}.requestBody.{name_field}}}" if name_field and write_step else ""
        list_query = ""
        if create and name_ref and name_param:
            list_query = f"{name_param}={name_ref}"
        assertions = _ok_assertions()
        if create and (not paginated or list_query):
            # 列表可能直接返回数组，也可能返回分页对象 records
            assertions.append({"type": "响应包含", "expression": "$.data[*].id|$.data.records[*].id",
                               "expected": "${" + variable + "}"})
            if name_ref:
                assertions.append({"type": "响应包含", "expression": "$.data[*].name|$.data.records[*].name",
                                   "expected": name_ref})
        steps.append(_step(len(steps) + 1, list_api.get("summary") or f"查询{label}列表",
                           endpoint(list_api), request_query=list_query, assertions=assertions))
        if create and paginated and not list_query:
            warnings.append("列表接口分页且无可用的名称过滤参数，已跳过「包含新建数据」断言，建议增加详情接口校验")
        elif list_query:
            warnings.append(f"列表断言已通过 {name_param} 过滤定位新建数据")
    if cleanup:
        if create and delete:
            steps.append(_step(
                len(steps) + 1, delete.get("summary") or f"清理{label}", endpoint(delete),
                continue_on_failure=True, teardown=True))
        elif not delete:
            warnings.append("未找到删除接口，未添加清理步骤")
        elif not create:
            warnings.append("未找到创建接口，无法安全生成清理步骤")
    if not create:
        warnings.append("未找到创建接口：路径参数将在运行时使用样本 id，断言不包含新建数据校验")
    if not any(api.get("request_schema", {}).get("bodyFields") for api in picked.values()):
        warnings.append("接口契约未声明请求体字段，执行时将无法按契约自动造数")

    variables = [{"name": variable, "value": ""}] if create else []
    return steps, variables, warnings


def smart_preview(pid: str, goal: str = "", resource_path: str = "", cleanup: bool = True) -> dict[str, Any]:
    resource, grouped = _select_resource(pid, goal, resource_path)
    steps, variables, warnings = _build_steps(resource["path"], resource["picked"], cleanup)
    if not steps:
        raise ValueError("该资源没有可编排的接口")
    summary = " → ".join(step["name"] for step in steps)
    return {
        "resource": {
            "path": resource["path"], "label": resource["label"],
            "count": resource["count"], "methods": resource["methods"],
        },
        "candidates": [{"path": item["path"], "label": item["label"],
                        "count": item["count"], "methods": item["methods"]} for item in grouped[:20]],
        "label": resource["label"],
        "goal": goal,
        "steps": steps,
        "variables": variables,
        "warnings": warnings,
        "summary": summary,
    }


def smart_generate(
    pid: str, goal: str = "", resource_path: str = "", cleanup: bool = True, name: str = "",
) -> dict[str, Any]:
    draft = smart_preview(pid, goal, resource_path, cleanup)
    title = name or f"智能场景 · {draft['label']}"
    doc = api_scenario.build_scenario(
        pid, title, "smart", draft["steps"], [], draft["variables"],
        description=f"由智能编排生成：{draft['summary']}")
    existing = next((item for item in _all_scenarios(pid)
                     if item.get("fingerprint") == doc["fingerprint"]), None)
    if existing:
        return {"scenario": existing, "id": existing.get("id"), "name": existing.get("name"),
                "steps": existing.get("steps") or [], "sourceRefs": existing.get("sourceRefs") or [],
                "warnings": draft["warnings"] + ["已存在相同步骤的场景，直接复用"],
                "fingerprint": doc["fingerprint"], "existingId": existing.get("id") or ""}
    from .store import store
    store.put("apiScenarios", doc["id"], doc)
    return {"scenario": doc, "id": doc["id"], "name": doc["name"],
            "steps": doc["steps"], "sourceRefs": doc["sourceRefs"],
            "warnings": draft["warnings"], "fingerprint": doc["fingerprint"], "existingId": ""}


def _all_scenarios(pid: str) -> list[dict[str, Any]]:
    from .store import store
    return store.all("apiScenarios", pid)
