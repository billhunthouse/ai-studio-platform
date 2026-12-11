"""用例来源与证据：来源推断、证据层、指纹去重与惰性回填。

指纹 = 接口身份 + 测试意图 + 断言签名（不含标题）。
来源证据用于回答「这条用例凭什么这么测」，也是后续同步与冲突判定的锚点。
"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from types import SimpleNamespace
from typing import Any

from .api_assets import endpoint_key, normalize_path

ORIGINS = (
    "endpoint_contract", "requirement_code", "mined_requirement",
    "functional_case", "api_spec", "manual", "debug",
)
BASIS = ("requirement", "code_contract", "api_spec", "functional_case", "mined_requirement")

_ORIGIN_LABELS: tuple[tuple[str, str], ...] = (
    ("调试", "debug"),
    ("挖掘", "mined_requirement"),
    ("义务定向", "endpoint_contract"),
    ("契约", "endpoint_contract"),
    ("内部逻辑", "requirement_code"),
    ("外部AI", "requirement_code"),
    ("需求", "requirement_code"),
    ("规范", "api_spec"),
    ("接口文档", "api_spec"),
    ("功能用例", "functional_case"),
    ("手工", "manual"),
    ("Excel", "manual"),
)


def endpoint_of(case: dict[str, Any]) -> str:
    raw = str(case.get("relatedApi") or "").strip()
    if not raw:
        return ""
    parts = raw.split(maxsplit=1)
    if len(parts) == 2:
        return endpoint_key(parts[0], parts[1])
    return endpoint_key("GET", raw)


def origin_of(case: dict[str, Any]) -> str:
    explicit = str(case.get("origin") or "").strip()
    if explicit in ORIGINS:
        return explicit
    source = str(case.get("source") or "")
    for label, origin in _ORIGIN_LABELS:
        if label.lower() in source.lower():
            return origin
    if case.get("caseType") == "api" and case.get("relatedApi"):
        return "endpoint_contract"
    return "manual"


def intent_of(case: dict[str, Any]) -> str:
    text = f"{case.get('type') or ''} {case.get('designMethod') or ''} {case.get('title') or ''}"
    if any(word in text for word in ("安全", "越权", "鉴权", "注入", "敏感")):
        return "security"
    if any(word in text for word in ("边界", "限额", "上下限", "超长")):
        return "boundary"
    if any(word in text for word in ("反向", "异常", "负向", "非法", "缺失", "缺参", "为空", "失败")):
        return "negative"
    return "positive"


def _assertion_signature(assertions: list[Any] | None) -> list[str]:
    signature: list[str] = []
    for item in assertions or []:
        if isinstance(item, dict):
            signature.append("|".join(str(item.get(key) or "") for key in ("type", "expression", "expected")))
        else:
            signature.append(str(item))
    return sorted(signature)


def fingerprint(case: dict[str, Any]) -> str:
    endpoint = endpoint_of(case)
    signature = _assertion_signature(case.get("assertions") or [])
    if not signature:
        expected = str(case.get("expected") or "").strip()
        if expected:
            signature = [f"expected|{expected}"]
    if not endpoint and not signature:
        signature = [f"title|{case.get('title') or ''}"]
    payload = {
        "endpoint": endpoint,
        "intent": intent_of(case),
        "assertions": signature,
    }
    digest = hashlib.sha1(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return digest[:16]


def _requirement_refs(case: dict[str, Any]) -> list[dict[str, Any]]:
    ids = []
    if case.get("requirementId"):
        ids.append(str(case["requirementId"]))
    ids.extend(str(item) for item in (case.get("relatedRequirementIds") or []) if item)
    refs = []
    for requirement_id in dict.fromkeys(ids):
        refs.append({
            "type": "requirement", "refId": requirement_id,
            "label": f"需求 {requirement_id}", "version": str(case.get("requirementUpdatedAt") or ""),
        })
    return refs


def source_refs_of(case: dict[str, Any], origin: str | None = None) -> list[dict[str, Any]]:
    origin = origin or origin_of(case)
    refs: list[dict[str, Any]] = []
    endpoint = endpoint_of(case)
    if endpoint:
        refs.append({
            "type": "endpoint", "refId": endpoint,
            "label": str(case.get("relatedApi") or endpoint),
            "version": str(case.get("contractVersion") or ""),
        })
    refs.extend(_requirement_refs(case))
    for spec_id in case.get("specIds") or []:
        refs.append({"type": "api_spec", "refId": str(spec_id), "label": f"规范 {spec_id}", "version": ""})
    if origin == "mined_requirement":
        feature = str(case.get("featureKey") or case.get("sourceSection") or "")
        if feature:
            refs.append({"type": "mined_feature", "refId": feature, "label": feature, "version": ""})
    if origin == "functional_case":
        source_case = str(case.get("derivedFromCaseId") or case.get("sourceCaseId") or "")
        if source_case:
            refs.append({
                "type": "functional_case", "refId": source_case,
                "label": f"功能用例 {source_case}", "version": str(case.get("sourceCaseUpdatedAt") or ""),
            })
    if origin in ("manual", "debug") and not refs:
        refs.append({"type": "manual", "refId": str(case.get("id") or ""), "label": "手工维护", "version": ""})
    return refs


def basis_of(case: dict[str, Any], origin: str | None = None) -> list[str]:
    origin = origin or origin_of(case)
    basis: list[str] = []
    if endpoint_of(case):
        basis.append("code_contract")
    if case.get("requirementId") or case.get("relatedRequirementIds"):
        basis.append("requirement")
    if case.get("specIds"):
        basis.append("api_spec")
    if case.get("derivedFromCaseId") or origin == "functional_case":
        basis.append("functional_case")
    if origin == "mined_requirement":
        basis.append("mined_requirement")
    if origin == "api_spec" and "api_spec" not in basis:
        basis.append("api_spec")
    return list(dict.fromkeys(basis))


def evidence_of(basis: list[str]) -> str:
    layers = set()
    for item in basis:
        if item == "code_contract":
            layers.add("code")
        elif item == "requirement":
            layers.add("requirement")
        elif item == "api_spec":
            layers.add("spec")
        elif item == "functional_case":
            layers.add("functional")
        elif item == "mined_requirement":
            layers.add("mined")
    if len(layers) >= 3:
        return "triangulated"
    if len(layers) == 2:
        return "dual"
    return "single"


def derive_request_from_steps(case: dict[str, Any]) -> dict[str, Any]:
    """功能用例转 API 用例时，从自然语言步骤中提取接口、查询串与请求体（页面不展示步骤）。"""
    doc = deepcopy(case)
    if doc.get("requestQuery") and doc.get("requestBody"):
        return doc
    text = "\n".join(str(step) for step in (doc.get("steps") or []))
    if not doc.get("relatedApi"):
        match = re.search(r"(GET|POST|PUT|DELETE|PATCH)\s+(/\S+)", text, re.I)
        if match:
            doc["relatedApi"] = f"{match.group(1).upper()} {match.group(2)}"
    if not doc.get("requestQuery"):
        match = re.search(r"((?:[A-Za-z0-9_]+=[^&\s]+)(?:&[A-Za-z0-9_]+=[^&\s]+)*)", text)
        if match:
            doc["requestQuery"] = match.group(1)
    if not doc.get("requestBody"):
        match = re.search(r"(\{.*\})", text, re.S)
        if match:
            try:
                parsed = json.loads(match.group(1))
                if isinstance(parsed, dict):
                    doc["requestBody"] = parsed
            except json.JSONDecodeError:
                pass
    return doc


def backfill_case(case: dict[str, Any]) -> dict[str, Any]:
    """补齐来源字段；幂等，供列表读取时惰性回填。"""
    doc = deepcopy(case)
    origin = origin_of(doc)
    doc["origin"] = origin
    refs = doc.get("sourceRefs") or source_refs_of(doc, origin)
    doc["sourceRefs"] = refs
    basis = doc.get("basis") or basis_of(doc, origin)
    if not basis:
        ref_types = {str(ref.get("type") or "") for ref in refs}
        basis = (
            (["code_contract"] if "endpoint" in ref_types else [])
            + (["requirement"] if "requirement" in ref_types else [])
            + (["api_spec"] if "api_spec" in ref_types else [])
            + (["functional_case"] if "functional_case" in ref_types else [])
            + (["mined_requirement"] if "mined_feature" in ref_types else [])
        )
    doc["basis"] = list(dict.fromkeys(basis))
    doc["evidence"] = doc.get("evidence") or evidence_of(doc["basis"])
    doc["fingerprint"] = doc.get("fingerprint") or fingerprint(doc)
    doc.setdefault("sync", {"state": "synced", "changedLayers": [], "sourceVersion": ""})
    doc.setdefault("manualEdited", origin in ("manual", "debug"))
    doc.setdefault("lockedFields", [])
    return doc


def normalized_path_of(case: dict[str, Any]) -> str:
    raw = str(case.get("relatedApi") or "").strip()
    parts = raw.split(maxsplit=1)
    return normalize_path(parts[1] if len(parts) == 2 else raw)


def check_evidence(*, has_requirement: bool, has_code: bool, has_spec: bool) -> dict[str, Any]:
    """生成前证据完整性检查；缺失层明确返回，不把单方说成三方。"""
    layers = []
    missing = []
    if has_requirement:
        layers.append("requirement")
    else:
        missing.append("requirement")
    if has_code:
        layers.append("code_contract")
    else:
        missing.append("code_contract")
    if has_spec:
        layers.append("api_spec")
    else:
        missing.append("api_spec")
    level = "triangulated" if len(layers) >= 3 else "dual" if len(layers) == 2 else "single"
    labels = {"requirement": "需求", "code_contract": "代码契约", "api_spec": "接口文档"}
    return {
        "level": level,
        "basis": layers,
        "missing": missing,
        "message": (
            "三层证据齐全" if not missing
            else "缺少证据：" + "、".join(labels[item] for item in missing)
        ),
    }


def spec_endpoint_as_api(spec: dict[str, Any], endpoint: dict[str, Any]) -> SimpleNamespace:
    """规范端点适配成 api_case_gen 需要的契约形态（属性访问）。"""
    method = str(endpoint.get("method") or "GET").upper()
    path = str(endpoint.get("path") or "/")
    return SimpleNamespace(
        id=f"spec:{spec.get('id')}:{method}:{path}",
        method=method,
        path=path,
        summary=str(endpoint.get("summary") or ""),
        service="",
        request_schema=endpoint.get("requestSchema") or {},
        response_schema=endpoint.get("responseSchema") or {},
        auth_requirement=str(endpoint.get("authRequirement") or "public"),
        status="active",
    )


def plan_generation(
    candidates: list[dict[str, Any]],
    existing_cases: list[dict[str, Any]],
) -> dict[str, Any]:
    """生成预检：按指纹去重，并标出同接口同意图但断言不同的疑似补充项。"""
    existing_by_fp: dict[str, dict[str, Any]] = {}
    for case in existing_cases:
        fp = str(case.get("fingerprint") or fingerprint(case))
        existing_by_fp.setdefault(fp, case)
    new: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    suspects: list[dict[str, Any]] = []
    for candidate in candidates:
        fp = str(candidate.get("fingerprint") or fingerprint(candidate))
        if fp in existing_by_fp:
            skipped.append({
                "title": candidate.get("title") or "",
                "existingId": existing_by_fp[fp].get("id") or "",
                "fingerprint": fp,
            })
            continue
        item = {**candidate, "fingerprint": fp}
        new.append(item)
        same_intent = [
            case for case in existing_cases
            if endpoint_of(case) and endpoint_of(case) == endpoint_of(candidate)
            and intent_of(case) == intent_of(candidate)
        ]
        if same_intent:
            suspects.append({
                "title": candidate.get("title") or "",
                "existingId": same_intent[0].get("id") or "",
                "existingTitle": same_intent[0].get("title") or "",
            })
    return {
        "new": new,
        "skipped": skipped,
        "suspects": suspects,
        "total": len(candidates),
    }
