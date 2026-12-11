"""场景用例：来源生成、指纹与变量处理。"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from typing import Any

from .api_assets import endpoint_key
from .case_origin import derive_request_from_steps

_METHOD_PATH = re.compile(r"(GET|POST|PUT|DELETE|PATCH)\s+(/\S+)", re.I)
# 路径占位符：{id} / {orderId}；已关联的 ${var} 不再处理
_PLACEHOLDER = re.compile(r"(?<!\$)\{([^{}]+)\}")
_GENERIC_PLACEHOLDER = {"id", "ids", "pk", "key", "code"}
# 创建类接口的返回值候选路径：分页包装 / 直接返回 / 直接返回 id
_ID_EXPRESSION = "$.data.id|$.id|$.data"


def _endpoint_key(endpoint: str) -> str:
    method, _, path = str(endpoint or "").partition(" ")
    return endpoint_key(method, path)


def _split_endpoint(endpoint: str) -> tuple[str, str]:
    method, _, path = str(endpoint or "").partition(" ")
    return method.strip().upper(), path.strip()


def _camel(name: str) -> str:
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", str(name or "")) if part]
    if not parts:
        return "value"
    head = parts[0]
    return head[:1].lower() + head[1:] + "".join(p[:1].upper() + p[1:] for p in parts[1:])


def _singular(segment: str) -> str:
    """集合路径段转为单数资源名：warehouses → warehouse、categories → category。"""
    text = re.sub(r"[^A-Za-z0-9]+", "", str(segment or ""))
    if not text:
        return ""
    if text.lower().endswith("ies") and len(text) > 3:
        return text[:-3] + "y"
    if text.lower().endswith(("sses", "xes", "zes", "ches", "shes")):
        return text[:-2]
    if text.lower().endswith("s") and not text.lower().endswith("ss"):
        return text[:-1]
    return text


def _variable_name(collection: str, placeholder: str) -> str:
    """占位符是通用 id 时按集合名生成变量名：/admin/warehouses + {id} → warehouseId。"""
    name = _camel(placeholder)
    if placeholder.strip().lower() not in _GENERIC_PLACEHOLDER:
        return name or "id"
    resource = _singular(collection.rstrip("/").rsplit("/", 1)[-1])
    return f"{_camel(resource) or 'record'}Id"


def _find_create_source(steps: list[dict[str, Any]], index: int, collection: str) -> int:
    """向前查找同一集合的创建步骤（POST /admin/warehouses）。"""
    target = collection.rstrip("/")
    if not target:
        return -1
    for cursor in range(index - 1, -1, -1):
        method, path = _split_endpoint(steps[cursor].get("endpoint") or "")
        if method == "POST" and path.rstrip("/") == target:
            return cursor
    return -1


def _id_references(value: Any, name: str) -> Any:
    """把后续步骤里显式引用该 id 的字段值替换为 ${变量}。"""
    token = "${" + name + "}"
    if isinstance(value, dict):
        return {
            key: token if str(key) == name and not isinstance(item, (dict, list))
            else _id_references(item, name)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_id_references(item, name) for item in value]
    return value


def _query_references(query: str, name: str) -> str:
    if not query:
        return query
    token = "${" + name + "}"
    parts = []
    for part in str(query).split("&"):
        key, sep, value = part.partition("=")
        parts.append(f"{key}={token}" if sep and key.strip() == name else part)
    return "&".join(parts)


def auto_link_variables(
    steps: list[dict[str, Any]], variables: list[dict[str, Any]] | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """自动建立步骤间变量传递：创建接口的返回值 → 后续步骤的路径/查询串/请求体。

    规则：路径中的 {id} 等占位符，若前面存在同一集合的 POST 创建步骤，则在创建步骤追加
    提取器，并把占位符替换为 ${变量}；后续请求体中同名 id 字段与查询串参数一并替换。
    重复执行不会产生新的变更。
    """
    linked = deepcopy(steps or [])
    result_vars = deepcopy(variables or [])
    changes: list[str] = []
    existing = {str(item.get("name")) for item in result_vars if item.get("name")}
    bindings: dict[str, int] = {}
    for cursor, step in enumerate(linked):
        for extraction in step.get("extractions") or []:
            name = str(extraction.get("name") or "")
            if name:
                bindings.setdefault(name, cursor)

    for index, step in enumerate(linked):
        method, path = _split_endpoint(step.get("endpoint") or "")
        if not path:
            continue
        for match in list(_PLACEHOLDER.finditer(path)):
            placeholder = match.group(1).strip()
            if not placeholder:
                continue
            bound = bindings.get(placeholder, -1)
            if 0 <= bound < index:
                # 已有提取器（人工或上一次自动关联）直接复用
                path = path.replace("{" + placeholder + "}", "${" + placeholder + "}")
                step["endpoint"] = f"{method} {path}" if method else path
                continue
            collection = path[: match.start()].rstrip("/")
            source_index = _find_create_source(linked, index, collection)
            if source_index < 0:
                continue
            name = _variable_name(collection, placeholder)
            if name in bindings and bindings[name] != source_index:
                base, suffix = name, 2
                while f"{base}{suffix}" in bindings:
                    suffix += 1
                name = f"{base}{suffix}"
            if name not in bindings:
                bindings[name] = source_index
                source_step = linked[source_index]
                source_step.setdefault("extractions", []).append(
                    {"name": name, "expression": _ID_EXPRESSION})
                if name not in existing:
                    result_vars.append({"name": name, "value": ""})
                    existing.add(name)
                changes.append(
                    f"步骤 {source_index + 1} 提取 {name} ← {_ID_EXPRESSION}；"
                    f"步骤 {index + 1} {method} {path} 使用 ${{{name}}}")
            path = path.replace("{" + placeholder + "}", "${" + name + "}")
            step["endpoint"] = f"{method} {path}" if method else path
            step["requestQuery"] = _query_references(str(step.get("requestQuery") or ""), name)
            if step.get("requestBody") is not None:
                step["requestBody"] = _id_references(step["requestBody"], name)

    # 后续步骤显式引用创建结果（如过滤查询 warehouseId=5）也改为变量
    for index, step in enumerate(linked):
        for name, source_index in bindings.items():
            if source_index >= index:
                continue
            step["requestQuery"] = _query_references(str(step.get("requestQuery") or ""), name)
            if step.get("requestBody") is not None:
                step["requestBody"] = _id_references(step["requestBody"], name)
    return linked, result_vars, changes


def scenario_fingerprint(steps: list[dict[str, Any]], variables: list[dict[str, Any]]) -> str:
    endpoints = [_endpoint_key(str(step.get("endpoint") or "")) for step in steps]
    names = sorted(str(item.get("name") or "") for item in variables if item.get("name"))
    payload = {"endpoints": endpoints, "variables": names}
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def _step(
    index: int,
    *,
    name: str,
    endpoint: str = "",
    request_query: str = "",
    request_headers: dict[str, str] | None = None,
    request_body: Any = None,
    extractions: list[dict[str, Any]] | None = None,
    assertions: list[dict[str, Any]] | None = None,
    source_step: str = "",
    unmapped: bool = False,
) -> dict[str, Any]:
    return {
        "id": f"st-{index}",
        "order": index,
        "name": name,
        "endpoint": endpoint,
        "requestQuery": request_query,
        "requestHeaders": request_headers or {},
        "requestBody": request_body,
        "extractions": extractions or [],
        "assertions": assertions or [],
        "continueOnFailure": False,
        "sourceStep": source_step,
        "unmapped": unmapped,
    }


def _dedupe_consecutive(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for step in steps:
        if out and step.get("endpoint") and step["endpoint"] == out[-1].get("endpoint"):
            continue
        out.append(step)
    for index, step in enumerate(out, start=1):
        step["order"] = index
        step["id"] = f"st-{index}"
    return out


def steps_from_functional_case(case: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """功能用例 → 步骤。未映射步骤保留并返回警告。"""
    title = str(case.get("title") or case.get("id") or "功能用例")
    steps_text = list(case.get("steps") or [])
    text = "\n".join(str(item) for item in steps_text)
    derived = derive_request_from_steps({**case, "caseType": "api"})
    matches: list[tuple[str, str, str]] = []
    for method, raw_path in _METHOD_PATH.findall(text):
        path, _, query = raw_path.partition("?")
        endpoint = f"{method.upper()} {path}"
        if not matches or matches[-1][1] != endpoint:
            matches.append((method.upper(), endpoint, query))
    if not matches and case.get("relatedApi"):
        matches.append(("", str(case["relatedApi"]).strip(), ""))
    if not matches:
        return [_step(
            1, name=title, source_step=text or title, unmapped=True,
            request_query=str(derived.get("requestQuery") or ""),
            request_body=derived.get("requestBody"),
        )], [f"{title}：未找到接口路径，已保留为未映射步骤"]

    steps: list[dict[str, Any]] = []
    for index, (_, endpoint, query) in enumerate(matches, start=1):
        steps.append(_step(
            index, name=f"{title} · 步骤 {index}", endpoint=endpoint,
            request_query=query or str(derived.get("requestQuery") or ""),
            request_body=derived.get("requestBody"),
            source_step=text,
            assertions=(case.get("assertions") or []) if index == 1 else [],
            extractions=(case.get("extractions") or []) if index == 1 else [],
        ))
    return _dedupe_consecutive(steps), []


def steps_from_api_case(case: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    endpoint = str(case.get("relatedApi") or "").strip()
    if not endpoint:
        return [_step(1, name=str(case.get("title") or case.get("id") or "接口用例"),
                      source_step=str(case.get("title") or ""), unmapped=True)], [
            f"{case.get('title') or case.get('id')}：接口用例未关联被测接口"
        ]
    return [_step(
        1, name=str(case.get("title") or endpoint), endpoint=endpoint,
        request_query=str(case.get("requestQuery") or ""),
        request_headers=case.get("requestHeaders") or {},
        request_body=case.get("requestBody"),
        extractions=case.get("extractions") or [],
        assertions=case.get("assertions") or [],
        source_step=str(case.get("title") or ""),
    )], []


def build_from_cases(cases: list[dict[str, Any]], source_type: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """按来源类型批量生成步骤、来源引用与警告。"""
    steps: list[dict[str, Any]] = []
    warnings: list[str] = []
    refs: list[dict[str, Any]] = []
    for case in cases:
        if source_type == "functional_case":
            generated, case_warnings = steps_from_functional_case(case)
            ref_type = "functional_case"
        else:
            generated, case_warnings = steps_from_api_case(case)
            ref_type = "api_case"
        warnings.extend(case_warnings)
        refs.append({
            "type": ref_type, "refId": str(case.get("id") or ""),
            "label": str(case.get("title") or case.get("id") or ""),
            "version": str(case.get("updatedAt") or ""),
        })
        steps.extend(generated)
    steps = _dedupe_consecutive(steps)
    return steps, refs, warnings


def build_scenario(
    pid: str,
    name: str,
    source_type: str,
    steps: list[dict[str, Any]],
    refs: list[dict[str, Any]],
    variables: list[dict[str, Any]] | None = None,
    description: str = "",
    scenario_id: str = "",
) -> dict[str, Any]:
    from .logic import now_label, uid

    variables = variables or []
    # 生成时自动建立「上一步返回值 → 后续步骤入参」的变量关联
    steps, variables, _changes = auto_link_variables(steps, variables)
    return {
        "id": scenario_id or uid("SC"),
        "projectId": pid,
        "name": name or "未命名场景",
        "description": description,
        "status": "草稿",
        "sourceType": source_type,
        "sourceRefs": refs,
        "variables": deepcopy(variables),
        "steps": [
            {**deepcopy(step), "order": index, "id": step.get("id") or f"st-{index}"}
            for index, step in enumerate(steps, start=1)
        ],
        "fingerprint": scenario_fingerprint(steps, variables),
        "createdAt": now_label(),
        "updatedAt": now_label(),
    }
