"""接口版本记录与变更影响分析（P0）。

接口契约变更时保存不可变快照；版本 diff 为字段级结构化差异，并区分
breaking / review / compatible。影响分析复用用例、联动、追踪关系与 AI 解读。
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from sqlalchemy.orm import Session

from . import impact, impact_ai, linkage, radar
from .logic import now_label
from .store import store

COLLECTION = "apiVersions"
SNAPSHOT_FIELDS = (
    "method", "path", "summary", "service", "module", "catalogPath", "status",
    "authRequirement", "requestSchema", "responseSchema", "contractSource",
)
CONTRACT_FIELDS = ("method", "path", "authRequirement", "requestSchema", "responseSchema")


def get_api(pid: str, api_id: str) -> dict[str, Any] | None:
    return store.get("apiDefs", api_id, pid)


def _sources_brief(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {k: item.get(k) for k in ("type", "label", "refId", "status", "version", "at")}
        for item in (doc.get("sources") or [])
    ]


def _snapshot(doc: dict[str, Any]) -> dict[str, Any]:
    snap = {key: deepcopy(doc.get(key)) for key in SNAPSHOT_FIELDS}
    snap["method"] = str(snap.get("method") or "").upper()
    snap["sources"] = _sources_brief(doc)
    snap["lockedFields"] = list(doc.get("lockedFields") or [])
    return snap


def _contract_hash(snap: dict[str, Any]) -> str:
    raw = json.dumps({key: snap.get(key) for key in CONTRACT_FIELDS}, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _all_versions(pid: str, api_id: str) -> list[dict[str, Any]]:
    items = [item for item in store.all(COLLECTION, pid) if item.get("apiId") == api_id]
    items.sort(key=lambda item: int(item.get("version") or 0))
    return items


def _diff_item(field: str, area: str, change: str, before: Any, after: Any,
               breaking: str, reason: str) -> dict[str, Any]:
    return {"field": field, "area": area, "change": change, "before": before, "after": after,
            "breaking": breaking, "reason": reason}


def _type_of(item: dict[str, Any]) -> str:
    return str(item.get("type") or "object")


def _compare_named_fields(prefix: str, area: str, old_items: list[dict[str, Any]],
                          new_items: list[dict[str, Any]], key_fn, added_breaking: bool) -> list[dict[str, Any]]:
    old_map = {key_fn(item): item for item in old_items if isinstance(item, dict)}
    new_map = {key_fn(item): item for item in new_items if isinstance(item, dict)}
    changes: list[dict[str, Any]] = []
    for key in sorted(set(old_map) | set(new_map)):
        label = f"{prefix}.{key}"
        old = old_map.get(key)
        new = new_map.get(key)
        if old is None and new is not None:
            required = bool(new.get("required"))
            breaking = "breaking" if (required and added_breaking) else "compatible"
            changes.append(_diff_item(label, area, "added", None, new, breaking,
                                      "新增必填字段" if required else "新增可选字段"))
            continue
        if new is None and old is not None:
            breaking = "review" if area == "request" else "breaking"
            changes.append(_diff_item(label, area, "removed", old, None, breaking,
                                      "删除请求字段，需确认调用方兼容性" if area == "request" else "删除响应字段"))
            continue
        if not old or not new:
            continue
        for attr in ("type", "required", "in", "location", "enum"):
            if attr not in old and attr not in new:
                continue
            before, after = old.get(attr), new.get(attr)
            if before == after:
                continue
            if attr == "type":
                changes.append(_diff_item(f"{label}.type", area, "modified", before, after, "breaking", "字段类型变化"))
            elif attr == "required":
                breaking = "breaking" if after else "compatible"
                changes.append(_diff_item(f"{label}.required", area, "modified", before, after, breaking,
                                          "字段改为必填" if after else "字段改为可选"))
            elif attr in ("in", "location"):
                changes.append(_diff_item(f"{label}.{attr}", area, "modified", before, after, "review", "参数位置变化"))
            elif attr == "enum":
                changes.append(_diff_item(f"{label}.enum", area, "modified", before, after, "review", "枚举值变化"))
        for attr in ("description", "example"):
            if old.get(attr) != new.get(attr):
                changes.append(_diff_item(f"{label}.{attr}", area, "modified", old.get(attr), new.get(attr),
                                          "compatible", "说明或示例变化"))
        if _type_of(old) != _type_of(new) and not any(c["field"] == f"{label}.type" for c in changes):
            changes.append(_diff_item(f"{label}.type", area, "modified", _type_of(old), _type_of(new),
                                      "breaking", "字段类型变化"))
    return changes


def _schema_request_diff(before: Any, after: Any) -> list[dict[str, Any]]:
    old = before if isinstance(before, dict) else {}
    new = after if isinstance(after, dict) else {}
    if not old and not new:
        return []
    if not old:
        return [_diff_item("request", "request", "added", None, new, "review", "新增请求契约")]
    if not new:
        return [_diff_item("request", "request", "removed", old, None, "breaking", "请求契约被移除")]
    changes: list[dict[str, Any]] = []
    old_params = old.get("params") if isinstance(old.get("params"), list) else []
    new_params = new.get("params") if isinstance(new.get("params"), list) else []
    changes.extend(_compare_named_fields(
        "request.params", "request", old_params, new_params,
        lambda item: f"{item.get('in') or 'query'}:{item.get('name') or ''}", True))
    old_body = old.get("bodyFields") if isinstance(old.get("bodyFields"), list) else []
    new_body = new.get("bodyFields") if isinstance(new.get("bodyFields"), list) else []
    changes.extend(_compare_named_fields(
        "request.body", "request", old_body, new_body,
        lambda item: str(item.get("name") or ""), True))
    if old.get("bodyType") != new.get("bodyType"):
        changes.append(_diff_item("request.bodyType", "request", "modified",
                                  old.get("bodyType"), new.get("bodyType"), "review", "请求体结构变化"))
    # 非标准 schema：落入通用 JSON diff，避免静默漏报
    known = {"params", "bodyFields", "bodyType"}
    if not old_params and not new_params and not old_body and not new_body:
        changes.extend(_generic_diff("request", old, new, "review"))
    elif set(old) - known or set(new) - known:
        left = {k: v for k, v in old.items() if k not in known}
        right = {k: v for k, v in new.items() if k not in known}
        changes.extend(_generic_diff("request", left, right, "review"))
    return changes


def _schema_response_diff(before: Any, after: Any) -> list[dict[str, Any]]:
    old = before if isinstance(before, dict) else {}
    new = after if isinstance(after, dict) else {}
    if not old and not new:
        return []
    if not old:
        return [_diff_item("response", "response", "added", None, new, "compatible", "新增响应契约")]
    if not new:
        return [_diff_item("response", "response", "removed", old, None, "breaking", "响应契约被移除")]
    changes: list[dict[str, Any]] = []
    for attr in ("shape", "wrapper"):
        if old.get(attr) != new.get(attr):
            changes.append(_diff_item(f"response.{attr}", "response", "modified",
                                      old.get(attr), new.get(attr), "breaking" if attr == "shape" else "review",
                                      "响应结构变化" if attr == "shape" else "响应包装变化"))
    old_fields = old.get("fields") if isinstance(old.get("fields"), list) else []
    new_fields = new.get("fields") if isinstance(new.get("fields"), list) else []
    changes.extend(_compare_named_fields(
        "response.fields", "response", old_fields, new_fields,
        lambda item: str(item.get("name") or ""), False))
    if not old_fields and not new_fields:
        known = {"shape", "wrapper", "fields"}
        left = {k: v for k, v in old.items() if k not in known}
        right = {k: v for k, v in new.items() if k not in known}
        changes.extend(_generic_diff("response", left, right, "review"))
    return changes


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            out.update(_flatten(item, f"{prefix}.{key}" if prefix else str(key)))
        return out
    if isinstance(value, list):
        out = {prefix: value} if not value or not all(isinstance(x, dict) for x in value) else {}
        for index, item in enumerate(value):
            if isinstance(item, dict):
                name = item.get("name") or item.get("field") or index
                key = f"{prefix}[{name}]"
                out.update(_flatten(item, key))
        return out
    return {prefix: value}


def _generic_diff(area: str, before: Any, after: Any, default_breaking: str) -> list[dict[str, Any]]:
    old = _flatten(before if isinstance(before, (dict, list)) else {"value": before}, area)
    new = _flatten(after if isinstance(after, (dict, list)) else {"value": after}, area)
    changes = []
    for key in sorted(set(old) | set(new)):
        if key not in old:
            changes.append(_diff_item(key, area, "added", None, new[key], "compatible", "新增字段"))
        elif key not in new:
            changes.append(_diff_item(key, area, "removed", old[key], None, default_breaking, "删除字段"))
        elif old[key] != new[key]:
            changes.append(_diff_item(key, area, "modified", old[key], new[key], "review", "字段值变化"))
    return changes


def diff_snapshots(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """字段级结构化 diff，供版本对比与影响分析共用。"""
    changes: list[dict[str, Any]] = []
    for field in ("method", "path"):
        if old.get(field) != new.get(field):
            changes.append(_diff_item(field, "identity", "modified", old.get(field), new.get(field),
                                      "breaking", "接口身份变化"))
    for field, breaking, reason in (
        ("authRequirement", "breaking", "鉴权要求变化"),
        ("service", "review", "服务归属变化"),
        ("module", "compatible", "模块归属变化"),
        ("catalogPath", "compatible", "目录归属变化"),
        ("summary", "compatible", "接口摘要变化"),
        ("status", "compatible", "接口状态变化"),
    ):
        if old.get(field) != new.get(field):
            changes.append(_diff_item(field, "auth" if field == "authRequirement" else "metadata",
                                      "modified", old.get(field), new.get(field), breaking, reason))
    changes.extend(_schema_request_diff(old.get("requestSchema"), new.get("requestSchema")))
    changes.extend(_schema_response_diff(old.get("responseSchema"), new.get("responseSchema")))
    # 来源证据变化属于上下文，不算破坏性
    old_sources = json.dumps(old.get("sources") or [], ensure_ascii=False, sort_keys=True)
    new_sources = json.dumps(new.get("sources") or [], ensure_ascii=False, sort_keys=True)
    if old_sources != new_sources:
        changes.append(_diff_item("sources", "metadata", "modified", old.get("sources") or [],
                                  new.get("sources") or [], "compatible", "来源证据变化"))
    return changes


def diff_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "total": len(items),
        "breaking": sum(1 for item in items if item.get("breaking") == "breaking"),
        "review": sum(1 for item in items if item.get("breaking") == "review"),
        "compatible": sum(1 for item in items if item.get("breaking") == "compatible"),
    }


def _change_summary(items: list[dict[str, Any]]) -> str:
    counts = diff_counts(items)
    if not items:
        return "接口契约未变化"
    return f"{counts['total']} 项变更（破坏性 {counts['breaking']}，需确认 {counts['review']}，兼容 {counts['compatible']}）"


def record_version(pid: str, doc: dict[str, Any], trigger: str = "update",
                   actor: str = "系统", *, force_initial: bool = False) -> dict[str, Any] | None:
    """在接口台账写入后记录版本；契约哈希不变时不产生新版本。"""
    api_id = str(doc.get("id") or "")
    if not api_id:
        return None
    snap = _snapshot(doc)
    contract_hash = _contract_hash(snap)
    versions = _all_versions(pid, api_id)
    latest = versions[-1] if versions else None
    if latest and latest.get("contractHash") == contract_hash and not force_initial:
        return None
    number = int(latest.get("version") or 0) + 1 if latest else 1
    diff = diff_snapshots(latest.get("snapshot") or {}, snap) if latest else []
    record = {
        "id": f"APV-{api_id}-v{number}",
        "projectId": pid, "apiId": api_id, "version": number,
        "method": snap.get("method"), "path": snap.get("path"),
        "summary": snap.get("summary") or "",
        "capturedAt": now_label(), "actor": actor or "系统", "trigger": trigger,
        "previousVersionId": latest.get("id") if latest else "",
        "contractHash": contract_hash, "snapshot": snap,
        "diff": diff, "diffCounts": diff_counts(diff),
        "changeSummary": _change_summary(diff) if latest else "创建接口初始版本",
    }
    store.put(COLLECTION, record["id"], record)
    return record


def ensure_initial(pid: str, doc: dict[str, Any], actor: str = "系统") -> list[dict[str, Any]]:
    versions = _all_versions(pid, str(doc.get("id") or ""))
    if not versions:
        record_version(pid, doc, trigger="initial", actor=actor, force_initial=True)
        versions = _all_versions(pid, str(doc.get("id") or ""))
    return versions


def version_public(item: dict[str, Any], *, include_snapshot: bool = False) -> dict[str, Any]:
    doc = {k: v for k, v in item.items() if k != "snapshot"}
    if include_snapshot:
        doc["snapshot"] = item.get("snapshot") or {}
    return doc


def list_summaries(pid: str) -> list[dict[str, Any]]:
    docs = [doc for doc in store.all("apiDefs", pid) if not doc.get("mergedInto")]
    result = []
    for doc in docs:
        versions = ensure_initial(pid, doc)
        latest = versions[-1] if versions else None
        snap = latest.get("snapshot") if latest else _snapshot(doc)
        result.append({
            "apiId": doc.get("id"), "method": doc.get("method"), "path": doc.get("path"),
            "summary": doc.get("summary") or "",
            "service": doc.get("service") or doc.get("module") or "",
            "catalogPath": doc.get("catalogPath") or doc.get("module") or "",
            "currentVersion": latest.get("version") if latest else 1,
            "versionId": latest.get("id") if latest else "",
            "capturedAt": latest.get("capturedAt") if latest else str(doc.get("updatedAt") or ""),
            "trigger": latest.get("trigger") if latest else "initial",
            "changeSummary": latest.get("changeSummary") if latest else "尚未生成版本快照",
            "diffCounts": latest.get("diffCounts") if latest else {"total": 0, "breaking": 0, "review": 0, "compatible": 0},
            "hasBreaking": bool((latest.get("diffCounts") or {}).get("breaking")) if latest else False,
            "updatedAt": latest.get("capturedAt") if latest else str(doc.get("updatedAt") or ""),
        })
    result.sort(key=lambda item: (str(item.get("updatedAt") or ""), str(item.get("path") or "")), reverse=True)
    return result


def get_version(pid: str, version_id: str) -> dict[str, Any] | None:
    return store.get(COLLECTION, version_id, pid)


def version_pair(pid: str, api_id: str, from_id: str = "", to_id: str = "") -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    doc = get_api(pid, api_id)
    if not doc:
        raise KeyError("接口不存在")
    versions = ensure_initial(pid, doc)
    by_id = {item["id"]: item for item in versions}
    if from_id or to_id:
        if not to_id:
            to = versions[-1]
        else:
            to = by_id.get(to_id)
        if not from_id:
            idx = versions.index(to) if to in versions else 0
            from_ = versions[idx - 1] if idx > 0 else versions[0]
        else:
            from_ = by_id.get(from_id)
        if not from_ or not to:
            raise KeyError("版本不存在")
    else:
        if len(versions) < 2:
            from_ = to = versions[-1]
        else:
            from_, to = versions[-2], versions[-1]
    items = diff_snapshots(from_.get("snapshot") or {}, to.get("snapshot") or {})
    return doc, from_, to, {**to, "diff": items, "diffCounts": diff_counts(items)}  # type: ignore[return-value]


def _case_matches_api(case: dict[str, Any], api_doc: dict[str, Any]) -> bool:
    key = impact.api_key(str(api_doc.get("method") or ""), str(api_doc.get("path") or ""))
    return impact.related_key(str(case.get("relatedApi") or "")) == key


def _last_token(field: str) -> str:
    return field.replace("[", ".").replace("]", "").split(".")[-1]


def _sensitive_field(field: str) -> bool:
    low = field.lower()
    return any(token in low for token in ("auth", "token", "password", "amount", "money", "price", "stock", "inventory", "status"))


def analyze_impact(pid: str, api_id: str, from_id: str, to_id: str,
                   db: Session, *, with_ai: bool = True) -> dict[str, Any]:
    doc, from_, to, diff_meta = version_pair(pid, api_id, from_id, to_id)
    items = diff_meta["diff"]
    counts = diff_meta["diffCounts"]
    api_key = impact.api_key(str(doc.get("method") or ""), str(doc.get("path") or ""))
    cases = [c for c in store.all("testCases", pid)
             if not c.get("archived") and _case_matches_api(c, doc)]
    cases_by_id = {c.get("id"): c for c in cases}
    recommended: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    case_texts: dict[str, str] = {}
    for case in cases:
        text = json.dumps(case, ensure_ascii=False)
        case_texts[str(case.get("id"))] = text
        reasons: list[str] = []
        actions: list[str] = []
        request_tokens = [_last_token(i["field"]) for i in items if i.get("area") == "request"]
        response_tokens = [_last_token(i["field"]) for i in items if i.get("area") == "response"]
        for item in items:
            token = _last_token(item.get("field", ""))
            if item.get("area") == "request":
                if item.get("change") == "added" and item.get("breaking") == "breaking" and token not in text:
                    reasons.append(f"新增必填请求字段 {token}，当前用例未覆盖")
                    actions.append("update")
                elif token and token in text:
                    reasons.append(f"请求字段 {token} 变化：{item.get('reason') or item.get('change')}")
                    actions.append("update")
            elif item.get("area") == "response":
                if token and token in text:
                    reasons.append(f"响应字段 {token} 变化，需检查断言：{item.get('reason') or item.get('change')}")
                    actions.append("update")
                elif item.get("change") == "removed" and item.get("breaking") == "breaking" and token not in text:
                    reasons.append(f"响应字段 {token} 被删除，需确认用例断言")
                    actions.append("review")
            elif item.get("area") in ("auth", "identity"):
                reasons.append(f"{item.get('reason')}（{item.get('field')}）")
                actions.append("update")
        if item_breaking := any(i.get("breaking") == "breaking" for i in items):
            reasons.append("接口存在破坏性变更，需回归并核对断言")
            actions.append("review")
        if reasons:
            recommended.append({
                "caseId": case.get("id"), "title": case.get("title", ""),
                "priority": case.get("priority", "P1"), "status": case.get("status", ""),
                "relatedApi": case.get("relatedApi", ""),
                "action": "update" if "update" in actions else "review",
                "reasons": list(dict.fromkeys(reasons)),
            })
        elif items:
            recommended.append({
                "caseId": case.get("id"), "title": case.get("title", ""),
                "priority": case.get("priority", "P1"), "status": case.get("status", ""),
                "relatedApi": case.get("relatedApi", ""),
                "action": "regression", "reasons": ["接口契约发生变更，建议回归验证"],
            })
    order = {"P0": 0, "P1": 1, "P2": 2}
    recommended.sort(key=lambda item: (order.get(item.get("priority"), 9), str(item.get("caseId"))))

    # 字段级用例缺口
    for item in items:
        token = _last_token(item.get("field", ""))
        if not token or token in {"params", "fields", "body", "request", "response"}:
            continue
        referenced = any(token in text for text in case_texts.values())
        if item.get("area") == "request" and item.get("change") == "added" and item.get("breaking") == "breaking" and not referenced:
            gaps.append({"field": item.get("field"), "kind": "required_request",
                         "suggestion": f"新增必填字段 {token}，建议补充参数用例"})
        elif item.get("area") == "response" and item.get("change") == "added" and not referenced:
            gaps.append({"field": item.get("field"), "kind": "response_assertion",
                         "suggestion": f"新增响应字段 {token}，建议补充响应断言"})
    if not cases:
        gaps.append({"field": "endpoint", "kind": "no_cases",
                     "suggestion": "该接口没有接口用例，建议先补充回归用例"})

    # 调用方 / 需求 / 页面 / 场景 / 拓扑
    ids = {str(doc.get("id") or ""), str(doc.get("traceId") or "")}
    ids.discard("")
    linkage_doc = linkage.impacts_for_apis(pid, ids)
    label_map = {api_id: f"{doc.get('method')} {doc.get('path')}"}
    try:
        features = radar._affected_features(db, pid, [api_id], label_map)
    except Exception:  # noqa: BLE001
        features = {"requirements": [], "pages": []}
    try:
        from . import topology
        topo = topology.impacts_for_services(db, pid, {str(doc.get("service") or "")} - {""})
    except Exception:  # noqa: BLE001
        topo = []
    scenario_impacts = []
    for scenario in store.all("apiScenarios", pid):
        text = json.dumps(scenario, ensure_ascii=False)
        if api_key in text or str(doc.get("path") or "") in text or any(cid in text for cid in cases_by_id):
            scenario_impacts.append({"id": scenario.get("id"), "name": scenario.get("name", "")})

    risk_reasons = []
    level = "low"
    if counts.get("breaking"):
        level = "high"
        risk_reasons.append(f"存在 {counts['breaking']} 项破坏性契约变更")
    if any(_sensitive_field(i.get("field", "")) for i in items if i.get("breaking") in {"breaking", "review"}):
        level = "high"
        risk_reasons.append("涉及鉴权/金额/库存/状态等敏感字段")
    if counts.get("review"):
        if level == "low":
            level = "medium"
        risk_reasons.append(f"存在 {counts['review']} 项需人工确认的变更")
    if linkage_doc["frontend"] or linkage_doc["callers"] or features.get("requirements"):
        if level == "low":
            level = "medium"
        risk_reasons.append("存在已关联的调用方、页面或需求")
    if gaps:
        risk_reasons.append(f"存在 {len(gaps)} 个字段/接口测试缺口")
    if not risk_reasons:
        risk_reasons.append("契约变更兼容，影响范围较低")

    payload = {
        "api": {"id": doc.get("id"), "method": doc.get("method"), "path": doc.get("path"),
                "summary": doc.get("summary", "")},
        "fromVersion": version_public(from_),
        "toVersion": version_public(to),
        "diff": items,
        "impact": {
            "diffCounts": counts,
            "risk": {"level": level, "reasons": risk_reasons},
            "consumers": {
                "frontend": linkage_doc["frontend"],
                "callers": linkage_doc["callers"],
                "requirements": features.get("requirements") or [],
                "pages": features.get("pages") or [],
                "topology": topo,
                "scenarios": scenario_impacts,
            },
            "cases": recommended,
            "gaps": gaps,
            "caseCount": len(cases),
        },
    }
    payload["ai"] = impact_ai.summarize_impact("api_version", payload, with_ai=with_ai)
    return payload
