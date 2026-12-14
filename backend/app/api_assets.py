"""接口资产台账：身份归一、来源证据与字段级合并。

一条接口资产可以同时来自规范、代码扫描、需求设计与人工维护：
- 身份按「方法 + 规范化路径」判定，避免 `{id}` / `:id` / `<id>` 写法差异产生重复；
- 来源以 `sources[]` 证据形式保留，不互相覆盖；
- 字段按用途定优先级：代码回答「实际是什么」，规范回答「声明是什么」；
- 人工编辑字段进入 `lockedFields`，自动同步不得覆盖。
"""
from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime
from typing import Any, Iterable

SOURCE_TYPES = ("SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME")

# 现有接口来源中文标签 → 证据类型
SOURCE_ALIASES: dict[str, str] = {
    "规范": "SPEC",
    "OpenAPI 导入": "SPEC",
    "OPENAPI": "SPEC",
    "代码扫描": "CODE_SCAN",
    "扫描同步": "CODE_SCAN",
    "CODE_SCAN": "CODE_SCAN",
    "需求设计": "DOC_PARSE",
    "需求导入": "DOC_PARSE",
    "DOC_PARSE": "DOC_PARSE",
    "人工": "HUMAN",
    "手工": "HUMAN",
    "HUMAN": "HUMAN",
    "AI 导入": "AI_INFER",
    "AI_INFER": "AI_INFER",
    "运行时": "OTEL_RUNTIME",
    "OTEL_RUNTIME": "OTEL_RUNTIME",
}

# 每个字段的来源优先级（越靠前越优先）
FIELD_PRIORITY: dict[str, tuple[str, ...]] = {
    "service": ("CODE_SCAN", "SPEC", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME"),
    "module": ("CODE_SCAN", "SPEC", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME"),
    "contract": ("SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME"),
    "summary": ("SPEC", "DOC_PARSE", "HUMAN", "CODE_SCAN", "AI_INFER", "OTEL_RUNTIME"),
    "status": ("HUMAN", "SPEC", "CODE_SCAN", "DOC_PARSE", "AI_INFER", "OTEL_RUNTIME"),
}

CONTRACT_FIELDS = ("requestSchema", "responseSchema", "authRequirement")

_PARAM_SEGMENT = re.compile(r"^(\{[^/{}]+\}|<[^/<>]+>|:[A-Za-z_][\w-]*|\$\{[^/{}]+\})$")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def normalize_path(path: str) -> str:
    """路径归一：去协议/主机、query、hash，合并斜杠，参数段统一为 `{}`，去尾斜杠。"""
    raw = str(path or "").strip()
    raw = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^/]+", "", raw)
    raw = raw.split("?", 1)[0].split("#", 1)[0]
    raw = re.sub(r"/{2,}", "/", raw)
    if not raw:
        return "/"
    segments = [seg for seg in raw.split("/") if seg != ""]
    normalized = ["{}" if _PARAM_SEGMENT.match(seg) else seg for seg in segments]
    return "/" + "/".join(normalized) if normalized else "/"


def endpoint_key(method: str, path: str) -> str:
    return f"{str(method or '').upper()} {normalize_path(path)}"


_PREFIX_SEGMENTS = {"api", "gateway", "rest", "service"}
_VERSION_SEGMENT = re.compile(r"^v\d+$", re.I)


def duplicate_signature(path: str) -> str:
    """疑似重复比较用签名：数字段参数化、剥离常见 API 前缀/版本段（不用于自动合并）。"""
    segments = [seg for seg in normalize_path(path).split("/") if seg]
    while segments and (segments[0].lower() in _PREFIX_SEGMENTS or _VERSION_SEGMENT.match(segments[0])):
        segments.pop(0)
    normalized = ["{}" if seg.isdigit() else seg.lower() for seg in segments]
    return "/" + "/".join(normalized) if normalized else "/"


_CATALOG_SKIP = {"api", "admin", "gateway", "rest", "service"}

# 目录自动生成的可读映射（未知服务/资源保留原名，仍可人工调整）
SERVICE_DOMAIN = {
    "commerce-service": "电商核心",
    "identity-service": "身份认证",
    "payment-service": "支付",
    "order-service": "订单",
    "warehouse-service": "仓储",
}
RESOURCE_MODULE = {
    "warehouse": "仓库管理", "warehouses": "仓库管理",
    "order": "订单管理", "orders": "订单管理",
    "payment": "支付", "payments": "支付",
    "product": "商品管理", "products": "商品管理",
    "user": "用户管理", "users": "用户管理",
    "attribute": "属性管理", "attributes": "属性管理",
    "brand": "品牌管理", "brands": "品牌管理",
    "category": "类目管理", "categories": "类目管理",
    "coupon": "优惠券", "coupons": "优惠券",
    "address": "地址管理", "addresses": "地址管理",
    "in-out": "出入库", "inventory": "库存管理",
}


def suggest_catalog(doc: dict) -> str:
    """按 服务/业务模块 + 资源段 生成候选目录；人工目录保持不变。"""
    current = str(doc.get("catalogPath") or "").strip()
    if current and (doc.get("fieldSources") or {}).get("catalogPath") in ("HUMAN", "AUTO"):
        return current
    service = str(doc.get("service") or (doc.get("services") or [""])[0] or "").strip()
    module = str(doc.get("module") or "").strip()
    # 手工接口沿用 module 作为 service，不代表代码服务维度，不当作业务域
    explicit_source = doc.get("primarySource") or doc.get("sourceType") or doc.get("source")
    if explicit_source and source_type_of(explicit_source) == "HUMAN" and service == module:
        service = ""
    segments = [seg for seg in normalize_path(str(doc.get("path") or "")).split("/") if seg]
    resource = ""
    for seg in segments:
        lower = seg.lower()
        if lower in _CATALOG_SKIP or _VERSION_SEGMENT.match(seg):
            continue
        resource = seg
        break
    has_chinese = bool(re.search(r"[\u4e00-\u9fff]", module))
    domain = SERVICE_DOMAIN.get(service.lower(), service) or ("通用" if has_chinese else "未归类")
    resource_label = RESOURCE_MODULE.get(resource.lower(), resource)
    if module and module != service and module not in ("未分组", "导入"):
        catalog_module = module
    else:
        catalog_module = resource_label or module or "未归类"
    return f"{domain}/{catalog_module}"


def duplicate_groups(docs: list[dict]) -> list[dict]:
    """按方法 + 疑似重复签名聚合，返回至少两个接口的分组。"""
    buckets: dict[tuple[str, str], list[dict]] = {}
    for doc in docs:
        if doc.get("mergedInto"):
            continue
        method = str(doc.get("method") or "").upper()
        signature = duplicate_signature(str(doc.get("path") or ""))
        buckets.setdefault((method, signature), []).append(doc)
    groups = []
    for (method, signature), items in buckets.items():
        if len(items) < 2:
            continue
        groups.append({
            "method": method,
            "signature": signature,
            "items": sorted(items, key=lambda item: str(item.get("path") or "")),
        })
    groups.sort(key=lambda group: (-len(group["items"]), group["method"], group["signature"]))
    return groups


def source_type_of(label: str | None) -> str:
    text = str(label or "").strip()
    if text in SOURCE_TYPES:
        return text
    for alias, source in SOURCE_ALIASES.items():
        if alias.lower() in text.lower():
            return source
    return "HUMAN"


def make_source_ref(
    source_type: str,
    ref_id: str = "",
    label: str = "",
    version: str = "",
    at: str = "",
    status: str = "active",
) -> dict[str, Any]:
    source = source_type_of(source_type)
    return {
        "type": source,
        "refId": str(ref_id or ""),
        "label": label or source,
        "version": str(version or ""),
        "at": at or _now(),
        "status": status or "active",
    }


def merge_sources(existing: Iterable[dict] | None, incoming: Iterable[dict] | None) -> list[dict]:
    """按 (type, refId) 合并来源证据；同一证据保留更新的版本与时间。"""
    merged: dict[tuple[str, str], dict] = {}
    for ref in list(existing or []) + list(incoming or []):
        if not isinstance(ref, dict):
            continue
        source = source_type_of(ref.get("type") or ref.get("label"))
        ref_id = str(ref.get("refId") or ref.get("ref") or "")
        key = (source, ref_id)
        candidate = {
            **ref,
            "type": source,
            "refId": ref_id,
            "label": str(ref.get("label") or source),
            "version": str(ref.get("version") or ""),
            "at": str(ref.get("at") or _now()),
            "status": str(ref.get("status") or "active"),
        }
        old = merged.get(key)
        if old is None:
            merged[key] = candidate
            continue
        # 保留较新的时间与版本；状态以 active 优先
        newer = candidate.get("at", "") >= old.get("at", "")
        keep = candidate if newer else old
        other = old if newer else candidate
        keep["version"] = keep.get("version") or other.get("version", "")
        if other.get("status") == "active":
            keep["status"] = "active"
        merged[key] = keep
    order = {source: index for index, source in enumerate(SOURCE_TYPES)}
    return sorted(merged.values(), key=lambda ref: (order.get(ref["type"], 99), ref.get("at", "")))


def _rank(field: str, source_type: str) -> int:
    priority = FIELD_PRIORITY.get(field, FIELD_PRIORITY["summary"])
    source = source_type_of(source_type)
    return priority.index(source) if source in priority else len(priority)


def _field_source(item: dict, field: str) -> str:
    field_sources = item.get("fieldSources") or {}
    raw = field_sources.get(field)
    if not raw and field in CONTRACT_FIELDS:
        raw = item.get("contractSource") or item.get("primarySource")
    if not raw:
        raw = item.get("primarySource") or item.get("source")
    return source_type_of(raw) if raw else ""


def _is_placeholder_summary(summary: str, method: str, path: str) -> bool:
    text = str(summary or "").strip()
    return text in ("", f"{method} {path}", f"{method.upper()} {path}")


def _accept(field: str, item: dict, source_type: str, policy: str) -> bool:
    if policy == "apply_all":
        return True
    current_source = _field_source(item, field)
    if not current_source:
        return True
    return _rank(field, source_type) <= _rank(field, current_source)


def _set_field(
    merged: dict[str, Any],
    incoming: dict[str, Any],
    field: str,
    policy: str,
    changes: list[dict[str, Any]],
    *,
    source_type: str,
    alias: str | None = None,
) -> None:
    target = alias or field
    value = incoming.get(field)
    if value in (None, "", [], {}):
        return
    if field in (merged.get("lockedFields") or []):
        return
    if field == "summary" and source_type == "CODE_SCAN" and _is_placeholder_summary(
        str(value), str(incoming.get("method") or merged.get("method") or ""), str(incoming.get("path") or merged.get("path") or "")
    ) and not _is_placeholder_summary(
        str(merged.get("summary") or ""), str(merged.get("method") or ""), str(merged.get("path") or "")
    ):
        return
    if field == "status":
        if merged.get("status") and not _accept("status", merged, source_type, policy):
            return
    elif not _accept("contract" if field in CONTRACT_FIELDS else field, merged, source_type, policy):
        return
    old = merged.get(target)
    if old == value:
        return
    merged[target] = deepcopy(value)
    merged.setdefault("fieldSources", {})[target] = source_type
    changes.append({"field": target, "from": old, "to": value, "source": source_type})


def _normalize_incoming(incoming: dict[str, Any]) -> dict[str, Any]:
    item = deepcopy(incoming)
    item["method"] = str(item.get("method") or "GET").upper()
    item["path"] = str(item.get("path") or "/")
    item["summary"] = str(item.get("summary") or "")
    # 合并时不默认写状态：扫描同步不应把人工「启用」改回「待调试」
    item["status"] = str(item.get("status") or "")
    item["module"] = str(item.get("module") or item.get("service") or "未分组")
    item["service"] = str(item.get("service") or item.get("module") or "")
    item["sourceType"] = source_type_of(item.get("sourceType") or item.get("source"))
    item["services"] = [str(s) for s in (item.get("services") or []) if s]
    if item["service"] and item["service"] not in item["services"]:
        item["services"].insert(0, item["service"])
    item["sources"] = merge_sources([], item.get("sources") or [])
    item["fieldSources"] = dict(item.get("fieldSources") or {})
    item["lockedFields"] = list(item.get("lockedFields") or [])
    item["firstSeenAt"] = item.get("firstSeenAt") or item.get("createdAt") or _now()
    item["lastSeenAt"] = item.get("lastSeenAt") or _now()
    item["stale"] = bool(item.get("stale"))
    return item


def merge_endpoint(
    existing: dict[str, Any] | None,
    incoming: dict[str, Any],
    policy: str = "merge_contract",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """把 incoming 合并进 existing。

    policy:
    - add_only: 仅合并来源证据与最后发现时间，不更新字段；
    - merge_contract: 按字段优先级合并（默认）；
    - apply_all: 覆盖全部非锁定字段（人工确认/冲突采用）。
    """
    if policy not in ("add_only", "merge_contract", "apply_all"):
        raise ValueError(f"unknown merge policy: {policy}")
    source = _normalize_incoming(incoming)
    source_type = source["sourceType"]
    changes: list[dict[str, Any]] = []

    if not existing:
        merged = source
        merged.setdefault("catalogPath", merged.get("module") or merged.get("service") or "未归类")
        merged["status"] = merged.get("status") or "待调试"
        merged["primarySource"] = source_type
        if not merged.get("contractSource") and any(merged.get(f) for f in CONTRACT_FIELDS):
            merged["contractSource"] = source_type
            merged["contractUpdatedAt"] = _now()
        for field in ("summary", "service", "module", "status"):
            if merged.get(field):
                merged["fieldSources"].setdefault(field, source_type)
        return merged, []

    merged = deepcopy(existing)
    merged["method"] = str(merged.get("method") or source["method"]).upper()
    merged["path"] = str(merged.get("path") or source["path"])
    merged["sources"] = merge_sources(merged.get("sources"), source.get("sources"))
    merged["services"] = list(dict.fromkeys(
        [str(s) for s in (merged.get("services") or []) if s]
        + [str(s) for s in (source.get("services") or []) if s]
    ))
    if source.get("lastSeenAt"):
        old_seen = str(merged.get("lastSeenAt") or "")
        merged["lastSeenAt"] = max(old_seen, str(source["lastSeenAt"]))
    if source.get("firstSeenAt"):
        old_first = str(merged.get("firstSeenAt") or "")
        merged["firstSeenAt"] = min(old_first, str(source["firstSeenAt"])) if old_first else str(source["firstSeenAt"])
    if source_type == "CODE_SCAN":
        merged["stale"] = bool(source.get("stale"))
    merged.setdefault("lockedFields", [])
    merged.setdefault("fieldSources", {})

    if policy != "add_only":
        for field in ("summary", "service", "module", "status"):
            _set_field(merged, source, field, policy, changes, source_type=source_type)
        accepted_contract: list[str] = []
        for field in CONTRACT_FIELDS:
            before = len(changes)
            _set_field(merged, source, field, policy, changes, source_type=source_type)
            if len(changes) > before:
                accepted_contract.append(field)
        if accepted_contract:
            current_contract = source_type_of(merged.get("contractSource"))
            if not current_contract or _rank("contract", source_type) <= _rank("contract", current_contract):
                merged["contractSource"] = source_type
                merged["contractUpdatedAt"] = _now()

    if merged["services"] and not merged.get("service"):
        merged["service"] = merged["services"][0]
    if changes:
        merged["updatedAt"] = _now()
    elif not merged.get("updatedAt"):
        merged["updatedAt"] = _now()
    return merged, changes


def diff_endpoint(existing: dict[str, Any] | None, incoming: dict[str, Any]) -> list[dict[str, Any]]:
    """预览差异：以 merge_contract 计算，不写回。"""
    if not existing:
        return [{"field": "new", "from": None, "to": endpoint_key(incoming.get("method", ""), incoming.get("path", "")), "source": "new"}]
    _, changes = merge_endpoint(existing, incoming, "merge_contract")
    return changes


def backfill_api_def(item: dict[str, Any], trace_api: dict[str, Any] | None = None) -> dict[str, Any]:
    """旧 apiDefs 记录补齐来源证据字段（幂等）。"""
    doc = deepcopy(item)
    source_labels = [doc.get("source")] if doc.get("source") else []
    source_type = source_type_of(doc.get("sourceType") or (source_labels[0] if source_labels else "HUMAN"))
    refs = list(doc.get("sources") or [])
    if not refs:
        refs.append(make_source_ref(
            source_type,
            ref_id=str(doc.get("traceId") or doc.get("id") or ""),
            label=str(doc.get("source") or source_type),
            at=str(doc.get("createdAt") or ""),
        ))
    if trace_api:
        refs.append(make_source_ref(
            "CODE_SCAN",
            ref_id=str(trace_api.get("id") or doc.get("traceId") or ""),
            label=f"代码扫描 · {trace_api.get('service') or ''}".strip(" ·"),
            version=str(trace_api.get("updatedAt") or ""),
            at=str(trace_api.get("updatedAt") or ""),
            status="stale" if trace_api.get("status") == "stale" else "active",
        ))
        # 台账没有契约时用扫描契约回填；已有契约不覆盖
        for field in CONTRACT_FIELDS:
            if not doc.get(field) and trace_api.get(field):
                doc[field] = deepcopy(trace_api[field])
                doc["contractSource"] = "CODE_SCAN"
                doc["contractUpdatedAt"] = str(trace_api.get("updatedAt") or "")
                doc.setdefault("fieldSources", {})[field] = "CODE_SCAN"
        if not doc.get("service") and trace_api.get("service"):
            doc["service"] = trace_api["service"]
            doc.setdefault("fieldSources", {})["service"] = "CODE_SCAN"
        if trace_api.get("status") == "stale":
            doc["stale"] = True
    doc["sources"] = merge_sources([], refs)
    doc.setdefault("services", [s for s in [doc.get("service") or doc.get("module")] if s])
    doc.setdefault("catalogPath", str(doc.get("module") or doc.get("service") or "未归类"))
    doc.setdefault("aliases", [])
    doc.setdefault("lockedFields", [])
    doc.setdefault("fieldSources", {})
    doc.setdefault("firstSeenAt", doc.get("createdAt") or "")
    doc.setdefault("lastSeenAt", doc.get("updatedAt") or doc.get("createdAt") or "")
    doc.setdefault("stale", False)
    if not doc.get("contractSource") and any(doc.get(f) for f in CONTRACT_FIELDS):
        doc["contractSource"] = source_type
        doc["contractUpdatedAt"] = doc.get("updatedAt") or ""
    doc.setdefault("sourceType", source_type)
    doc.setdefault("primarySource", source_type)
    return doc
