"""接口规范解析：OpenAPI 3.x / Swagger 2.0（JSON/YAML）。

只做阶段一需要的端点与契约提取：方法、路径、摘要、参数、请求体字段、响应字段、鉴权。
解析失败返回 ``( [], 原因 )``，由任务执行器写入规范状态，不虚构端点。
"""
from __future__ import annotations

from typing import Any

import yaml

HTTP_METHODS = {"get", "post", "put", "delete", "patch", "head", "options"}
SUPPORTED_TYPES = {"Swagger/OpenAPI"}


def _resolve(node: Any, doc: dict[str, Any], seen: set[str] | None = None) -> Any:
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if not ref or not isinstance(ref, str) or not ref.startswith("#/"):
        return node
    seen = seen or set()
    if ref in seen:
        return {}
    target: Any = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict):
            return {}
        target = target.get(part)
    return _resolve(target, doc, seen | {ref})


def _schema_fields(schema: Any, doc: dict[str, Any]) -> list[dict[str, Any]]:
    schema = _resolve(schema, doc)
    if not isinstance(schema, dict):
        return []
    if "allOf" in schema:
        merged: dict[str, Any] = {}
        required: list[str] = []
        for part in schema.get("allOf") or []:
            part = _resolve(part, doc)
            merged.update(part.get("properties") or {})
            required.extend(part.get("required") or [])
        schema = {"properties": merged, "required": required}
    if schema.get("type") == "array":
        schema = _resolve(schema.get("items"), doc)
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict):
        return []
    required = set(schema.get("required") or [])
    fields: list[dict[str, Any]] = []
    for name, prop in properties.items():
        prop = _resolve(prop, doc)
        if not isinstance(prop, dict):
            prop = {}
        item_type = prop.get("type") or ""
        if item_type == "array":
            inner = _resolve(prop.get("items"), doc)
            inner_type = inner.get("type") if isinstance(inner, dict) else ""
            item_type = f"array<{inner_type or 'object'}>"
        fields.append({
            "name": name,
            "type": item_type or "object",
            "required": name in required,
            "description": str(prop.get("description") or ""),
            "example": prop.get("example", ""),
        })
    return fields


def _params(operation: dict[str, Any], doc: dict[str, Any], is_v2: bool) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    params: list[dict[str, Any]] = []
    body_schema: dict[str, Any] | None = None
    for raw in operation.get("parameters") or []:
        param = _resolve(raw, doc)
        if not isinstance(param, dict):
            continue
        location = str(param.get("in") or "")
        if location == "body" and is_v2:
            body_schema = _resolve(param.get("schema"), doc)
            continue
        if location in ("formData",):
            fields = body_schema.setdefault("properties", {}) if isinstance(body_schema, dict) else {}
            fields[str(param.get("name") or "")] = {
                "type": param.get("type") or "string",
                "description": param.get("description") or "",
            }
            if param.get("required"):
                body_schema.setdefault("required", []).append(str(param.get("name") or ""))
            continue
        schema = _resolve(param.get("schema"), doc) if isinstance(param.get("schema"), dict) else {}
        if not isinstance(schema, dict):
            schema = {}
        params.append({
            "in": location or "query",
            "name": str(param.get("name") or ""),
            "type": str(schema.get("type") or param.get("type") or "string"),
            "required": bool(param.get("required")),
            "description": str(param.get("description") or ""),
            "example": param.get("example", ""),
        })
    if not is_v2:
        body = _resolve(operation.get("requestBody"), doc)
        if isinstance(body, dict):
            content = body.get("content") or {}
            media = content.get("application/json") or next(iter(content.values()), {})
            body_schema = _resolve((media or {}).get("schema"), doc)
    return params, body_schema if isinstance(body_schema, dict) else None


def _response_schema(operation: dict[str, Any], doc: dict[str, Any], is_v2: bool) -> dict[str, Any]:
    responses = operation.get("responses") or {}
    selected: Any = None
    for code in ("200", "201", "202", "204", "default"):
        if code in responses:
            selected = _resolve(responses[code], doc)
            break
    if not isinstance(selected, dict):
        return {}
    if is_v2:
        schema = _resolve(selected.get("schema"), doc)
    else:
        content = selected.get("content") or {}
        media = content.get("application/json") or next(iter(content.values()), {})
        schema = _resolve((media or {}).get("schema"), doc)
    if not isinstance(schema, dict):
        return {}
    fields = _schema_fields(schema, doc)
    properties = schema.get("properties") if isinstance(schema, dict) else None
    shape = "object"
    if isinstance(properties, dict) and any(key in properties for key in ("records", "items", "list")):
        shape = "page"
    if not fields and not properties:
        shape = "empty"
    return {"wrapper": "", "shape": shape, "fields": fields[:20]}


def _auth_requirement(doc: dict[str, Any], operation: dict[str, Any]) -> str:
    security = operation.get("security")
    if security is None:
        security = doc.get("security")
    if security:
        return "authenticated"
    if doc.get("securityDefinitions") or doc.get("components", {}).get("securitySchemes"):
        return "authenticated"
    return "public"


def parse_spec_text(text: str, spec_type: str = "Swagger/OpenAPI") -> tuple[list[dict[str, Any]], str]:
    """解析规范文本；返回 (端点列表, 错误原因)。"""
    if spec_type not in SUPPORTED_TYPES:
        return [], f"暂不支持该类型解析：{spec_type}"
    try:
        doc = yaml.safe_load(text)
    except Exception as exc:  # noqa: BLE001 —— 解析错误需要原样反馈给用户
        return [], f"文件格式解析失败：{exc}"
    if not isinstance(doc, dict):
        return [], "文件内容不是合法的 OpenAPI / Swagger 文档"
    is_v3 = str(doc.get("openapi") or "").startswith("3")
    is_v2 = str(doc.get("swagger") or "") == "2.0"
    if not (is_v3 or is_v2):
        return [], "仅支持 OpenAPI 3.x 与 Swagger 2.0"
    paths = doc.get("paths")
    if not isinstance(paths, dict) or not paths:
        return [], "规范中没有 paths 定义"
    endpoints: list[dict[str, Any]] = []
    for path, operations in paths.items():
        if not isinstance(operations, dict):
            continue
        for method, operation in operations.items():
            if str(method).lower() not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            params, body_schema = _params(operation, doc, is_v2)
            body_fields = _schema_fields(body_schema, doc) if body_schema else []
            request_schema: dict[str, Any] = {"params": params, "bodyFields": body_fields}
            if body_schema:
                request_schema["bodyType"] = str(body_schema.get("title") or body_schema.get("$ref") or "object")
            endpoints.append({
                "method": str(method).upper(),
                "path": str(path),
                "summary": str(operation.get("summary") or operation.get("operationId") or ""),
                "description": str(operation.get("description") or ""),
                "operationId": str(operation.get("operationId") or ""),
                "tags": [str(tag) for tag in (operation.get("tags") or [])],
                "requestSchema": request_schema,
                "responseSchema": _response_schema(operation, doc, is_v2),
                "authRequirement": _auth_requirement(doc, operation),
            })
    if not endpoints:
        return [], "未从规范中解析到接口定义"
    endpoints.sort(key=lambda item: (item["path"], item["method"]))
    return endpoints, ""
