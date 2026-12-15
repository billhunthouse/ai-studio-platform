"""Explicit reviewed intent -> frozen IR. Missing semantics never become a demo."""
from __future__ import annotations

from copy import deepcopy

from ..runtime.service import digest
from .assets import validate_package
from .compiler import reject_secrets, substitute, validate_ir
from .contracts import Assertion, Oracle, Step, TestIR


class NeedsReview(ValueError):
    def __init__(self, message):
        super().__init__("NEEDS_REVIEW: " + message)
        self.status = "NEEDS_REVIEW"


def _coverage(original, mapped, mapping, label):
    """For human steps, require explicit position coverage instead of title guessing."""
    if original is None or original == []:
        return
    if not isinstance(original, list):
        raise NeedsReview(f"original {label} must be a list")
    if all(isinstance(item, dict) and {"asset_id", "operation"} <= item.keys() for item in original) and label == "steps":
        if [Step.model_validate(item).model_dump() for item in original] != mapped:
            raise NeedsReview("original structured steps cannot be replaced")
        return
    if all(isinstance(item, dict) and {"kind", "oracle_id"} <= item.keys() for item in original) and label == "assertions":
        if [Assertion.model_validate(item).model_dump() for item in original] != mapped:
            raise NeedsReview("original structured assertions cannot be replaced")
        return
    covered = mapping.get(label, {})
    if not isinstance(covered, dict) or set(covered) != {str(index) for index in range(len(original))}:
        raise NeedsReview(f"explicit coverage required for every original {label} position")
    ids = {item["id"] for item in mapped}
    for targets in covered.values():
        if not isinstance(targets, list) or not targets or any(not isinstance(target, str) or target not in ids for target in targets):
            raise NeedsReview(f"invalid original {label} coverage")


def expected_items(case):
    value = case.get("expected")
    if value is None or value == [] or (isinstance(value, str) and not value.strip()):
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(item is not None and item != "" for item in value):
        return deepcopy(value)
    raise NeedsReview("original expected must be a non-empty string or a list of expected items")


def case_preconditions(case):
    result = []
    for key in ("precondition", "preconditions"):
        value = case.get(key)
        if value is None or value == "":
            continue
        values = [value] if isinstance(value, str) else value
        if not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values):
            raise NeedsReview(f"original {key} must contain explicit text")
        for item in values:
            if item not in result:
                result.append(item)
    return result


def _expected_coverage(case, assertions, coverage, oracle_index, fixture_case):
    expected = expected_items(case)
    if not expected:
        return
    _coverage(expected, assertions, coverage, "expected")
    required = {item["id"]: item for item in assertions if item["required"]}
    for index, value in enumerate(expected):
        for target in coverage["expected"][str(index)]:
            if target not in required:
                raise NeedsReview("original expected must be covered by required assertions")
            oracle = oracle_index[required[target]["oracle_id"]]
            source_type = "authorized_fixture" if fixture_case else "approved_case"
            if oracle.source_type != source_type or digest(oracle.expected) != digest(value):
                raise NeedsReview("original expected does not match the approved Oracle value/source")


def build_ir(case, package, oracles, test_data, credential_ref=None, intent=None):
    try:
        return _build(case, package, oracles, test_data, credential_ref, intent)
    except NeedsReview:
        raise
    except (ValueError, KeyError, TypeError) as error:
        raise NeedsReview(str(error)) from error


def _build(case, package, oracles, test_data, credential_ref, intent):
    if not isinstance(case, dict) or not case.get("id") or not case.get("version"):
        raise NeedsReview("an immutable case id/version is required")
    fixture_case = case.get("status") == "authorized_fixture" and case.get("source") == "authorized-acceptance-fixture"
    fixture_hash = None
    if fixture_case:
        fixture_id = case.get("fixtureId")
        fixture_hash = case.get("fixtureHash")
        if not fixture_id or not fixture_hash or not case.get("fixtureVersion"):
            raise NeedsReview("authorized fixture identity/version/hash is incomplete")
    elif case.get("status") not in {"approved", "已审核", "通过"} and case.get("reviewStatus") not in {"approved", "已审核", "通过"}:
        raise NeedsReview("case must have an approved review or an explicitly authorized fixture")
    pid = case.get("projectId")
    if not pid or package.get("projectId") != pid:
        raise NeedsReview("case and assets must belong to the same project")
    if intent is not None and case.get("automationIntent") is not None and intent != case["automationIntent"]:
        raise NeedsReview("external proposal cannot replace the case's explicit automation intent")
    source_intent = intent if intent is not None else case.get("automationIntent")
    if not isinstance(source_intent, dict) or not source_intent.get("steps") or not source_intent.get("assertions"):
        raise NeedsReview("explicit automation intent with all actions and assertions is required")
    allowed = {"steps", "assertions", "coverage", "business_domain", "execution_policy", "evidence_requirements"}
    if set(source_intent) - allowed:
        raise NeedsReview("unknown automation intent fields")
    reject_secrets(test_data)
    if not isinstance(test_data, dict):
        raise NeedsReview("test data must be an object")
    assets = validate_package(package, pid)
    asset_index = {a["asset_id"]: a for a in assets}
    steps = [Step.model_validate(substitute(s, test_data)).model_dump() for s in source_intent["steps"]]
    assertions = [Assertion.model_validate(substitute(a, test_data)).model_dump() for a in source_intent["assertions"]]
    coverage = source_intent.get("coverage", {})
    if not isinstance(coverage, dict):
        raise NeedsReview("coverage must be an object")
    _coverage(case.get("steps"), steps, coverage, "steps")
    _coverage(case.get("assertions"), assertions, coverage, "assertions")
    case_hash = digest(case)
    oracle_models = [Oracle.model_validate(o) for o in oracles]
    oracle_index = {o.id: o for o in oracle_models}
    referenced_oracles = sorted({a["oracle_id"] for a in assertions})
    if len(oracle_index) != len(oracle_models) or not set(referenced_oracles) <= oracle_index.keys():
        raise NeedsReview("missing or ambiguous independent Oracle")
    for key in referenced_oracles:
        oracle = oracle_index[key]
        if oracle.project_id != pid:
            raise NeedsReview("cross-project Oracle")
        if oracle.source_type == "authorized_fixture" and case.get("fixtureHash") != oracle.source_hash:
            raise NeedsReview("authorized fixture hash does not match immutable case snapshot")
        if oracle.source_type == "approved_case" and (oracle.source_id != case["id"] or
                oracle.source_version != str(case["version"]) or oracle.source_hash != case_hash):
            raise NeedsReview("approved case Oracle does not match the original case snapshot")
        if oracle.source_type == "authorized_fixture":
            if not fixture_case or oracle.source_id != case.get("fixtureId") or oracle.source_version != str(case.get("fixtureVersion")) or oracle.source_hash != fixture_hash:
                raise NeedsReview("authorized fixture Oracle does not match the frozen authorized fixture")
    _expected_coverage(case, assertions, coverage, oracle_index, fixture_case)
    required_assets = {s["asset_id"] for s in steps} | {a["api_asset_id"] for a in assertions if a["api_asset_id"]}
    def include(key):
        if key not in asset_index:
            raise NeedsReview(f"unknown asset: {key}")
        for dep in asset_index[key]["dependencies"]:
            if dep in asset_index and dep not in required_assets:
                required_assets.add(dep)
                include(dep)
    for key in list(required_assets):
        include(key)
    policy = deepcopy(source_intent.get("execution_policy", {}))
    if policy.get("credential_ref") and policy["credential_ref"] != credential_ref:
        raise NeedsReview("intent cannot override credential reference")
    policy["credential_ref"] = credential_ref
    preconditions = case_preconditions(case)
    ir = TestIR(test_id=case["id"], project_id=pid, case_version=str(case["version"]), case_hash=case_hash,
        source_commit=package["commit"], business_domain=source_intent.get("business_domain", "orders"),
        preconditions=preconditions, steps=steps,
        asset_references=[{"asset_id": key, "version": asset_index[key]["asset_version"]} for key in sorted(required_assets)],
        test_data=deepcopy(test_data), assertions=assertions, oracle_references=referenced_oracles,
        execution_policy=policy, evidence_requirements=source_intent.get("evidence_requirements", {})).model_dump()
    validate_ir(ir, package, oracles)
    return ir
