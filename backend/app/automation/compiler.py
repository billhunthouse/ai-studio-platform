"""Validate finite contracts and emit only a frozen harness invocation."""
from __future__ import annotations

import ast
import json
import re
from copy import deepcopy
from urllib.parse import urlsplit

from .assets import validate_package
from .contracts import Locator, Oracle, TestIR

PARAMETER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
SECRET_KEYS = {"cPhone", "cSms", "authToken"}
SENSITIVE = {"password", "passwd", "token", "authtoken", "authorization", "cookie", "apikey", "secret", "cphone", "csms", "phone", "smscode"}


def reject_secrets(value):
    if isinstance(value, dict):
        if set(value) == {"secret"} and isinstance(value["secret"], str) and value["secret"] in SECRET_KEYS:
            return
        for key, child in value.items():
            reference = isinstance(child, dict) and set(child) == {"secret"} and isinstance(child["secret"], str) and child["secret"] in SECRET_KEYS
            if key.lower().replace("_", "") in SENSITIVE and not reference:
                raise ValueError("NEEDS_REVIEW: secrets must use an approved credential reference")
            if key.lower() in {"expected", "oracles"}:
                raise ValueError("NEEDS_REVIEW: business expectations must stay outside the Runner")
            reject_secrets(child)
    elif isinstance(value, list):
        for child in value:
            reject_secrets(child)


def substitute(value, arguments):
    if isinstance(value, str):
        match = PARAMETER.fullmatch(value)
        if match:
            if match[1] not in arguments:
                raise ValueError(f"NEEDS_REVIEW: missing parameter {match[1]}")
            return deepcopy(arguments[match[1]])
        def replace(match):
            if match[1] not in arguments or not isinstance(arguments[match[1]], (str, int, float)):
                raise ValueError("NEEDS_REVIEW: invalid embedded parameter")
            return str(arguments[match[1]])
        return PARAMETER.sub(replace, value)
    if isinstance(value, dict):
        return {key: substitute(child, arguments) for key, child in value.items()}
    if isinstance(value, list):
        return [substitute(child, arguments) for child in value]
    return value


def _validate_path(path):
    parts = urlsplit(path)
    if not path.startswith("/") or path.startswith("//") or parts.scheme or parts.netloc or "\\" in path:
        raise ValueError("NEEDS_REVIEW: unsafe environment-relative path")
    if any(segment in {".", ".."} for segment in parts.path.split("/")) or re.search(r"[\x00-\x20]", path):
        raise ValueError("NEEDS_REVIEW: unsafe path segments")


def validate_ir(ir, package, oracles):
    model = TestIR.model_validate(ir)
    data = model.model_dump()
    all_assets = validate_package(package, model.project_id)
    index = {asset["asset_id"]: asset for asset in all_assets}
    refs = {ref.asset_id: ref.version for ref in model.asset_references}
    for key, version in refs.items():
        asset = index.get(key)
        if not asset or asset["asset_version"] != version:
            raise ValueError("NEEDS_REVIEW: missing or changed asset version")
        if asset["verification_status"] in {"STALE", "BLOCKED"}:
            raise ValueError("NEEDS_REVIEW: stale or blocked asset")
        for dependency in asset["dependencies"]:
            if dependency in index and dependency not in refs:
                raise ValueError("NEEDS_REVIEW: unfrozen transitive asset dependency")
        names = [op["name"] for op in asset["operations"]]
        if len(set(names)) != len(names):
            raise ValueError("NEEDS_REVIEW: duplicate asset operation")
    if model.source_commit != package["commit"]:
        raise ValueError("NEEDS_REVIEW: source commit mismatch")
    oracle_models = [Oracle.model_validate(o) for o in oracles]
    oracle_index = {o.id: o for o in oracle_models}
    if len(oracle_index) != len(oracle_models) or not set(model.oracle_references) <= oracle_index.keys():
        raise ValueError("NEEDS_REVIEW: missing or duplicate Oracle")
    for key in model.oracle_references:
        oracle = oracle_index[key]
        if oracle.project_id != model.project_id:
            raise ValueError("NEEDS_REVIEW: cross-project Oracle")
        if oracle.source_type == "approved_case" and (oracle.source_id != model.test_id or
                oracle.source_version != model.case_version or oracle.source_hash != model.case_hash):
            raise ValueError("NEEDS_REVIEW: Oracle case version/hash mismatch")
    reject_secrets(model.test_data)
    used, secret_used = set(), False

    def call(asset_id, name, arguments, stack=()):
        nonlocal secret_used
        if len(stack) >= 20 or (asset_id, name) in stack:
            raise ValueError("NEEDS_REVIEW: cyclic or excessive business composition")
        if asset_id not in refs:
            raise ValueError("NEEDS_REVIEW: operation asset not frozen")
        asset = index[asset_id]
        operation = next((op for op in asset["operations"] if op["name"] == name), None)
        if not operation:
            raise ValueError("NEEDS_REVIEW: unknown asset operation")
        params = operation["parameters"]
        if len(set(params)) != len(params) or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", p) for p in params):
            raise ValueError("NEEDS_REVIEW: invalid operation parameter contract")
        if not isinstance(arguments, dict) or set(arguments) - set(params):
            raise ValueError("NEEDS_REVIEW: unknown operation parameters")
        action = operation["action"]
        permitted = {"page": {"navigate", "fill", "click"}, "api": {"api_get"}, "business": {"compose"}}
        if action not in permitted[asset["asset_type"]]:
            raise ValueError("NEEDS_REVIEW: operation violates asset type")
        if action == "fill" and params != ["value"]:
            raise ValueError("NEEDS_REVIEW: fill operation requires exactly one value parameter")
        required = set(params) if action in {"fill", "compose"} else (set(params) & set(arguments) if action == "api_get" else set())
        for template in (operation.get("path"), (operation.get("locator") or {}).get("value"),
                         (operation.get("locator") or {}).get("name")):
            required.update(PARAMETER.findall(template or ""))
        if required - arguments.keys():
            raise ValueError("NEEDS_REVIEW: missing operation parameters")
        reject_secrets(arguments)
        for key, value in arguments.items():
            is_secret = isinstance(value, dict) and set(value) == {"secret"} and isinstance(value["secret"], str) and value["secret"] in SECRET_KEYS
            if is_secret:
                secret_used = True
                if action not in {"fill", "compose"}:
                    raise ValueError("NEEDS_REVIEW: secret cannot enter URL/locator/API query")
            elif not isinstance(value, (str, int, float, bool)) or isinstance(value, str) and (len(value) > 500 or "{" in value or "}" in value):
                raise ValueError("NEEDS_REVIEW: operation arguments must be bounded literals")
            if key in {"id", "orderId"} and not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", str(value)):
                raise ValueError("NEEDS_REVIEW: unsafe identifier parameter")
        if asset_id == "page.login" and name in {"fill_phone", "fill_code"}:
            wanted = "cPhone" if name == "fill_phone" else "cSms"
            if arguments.get("value") != {"secret": wanted}:
                raise ValueError("NEEDS_REVIEW: login fields require credential references")
        if action in {"navigate", "api_get"}:
            _validate_path(substitute(operation["path"], arguments))
        if operation["locator"]:
            locator = Locator.model_validate(substitute(operation["locator"], arguments))
            if not locator.exact or re.search(r"[\x00-\x1f]", locator.value):
                raise ValueError("NEEDS_REVIEW: locator must be exact and bounded")
        if action == "api_get" and asset["asset_type"] != "api":
            raise ValueError("NEEDS_REVIEW: API operation requires API asset")
        if action == "compose":
            if asset["asset_type"] != "business":
                raise ValueError("NEEDS_REVIEW: composition requires business asset")
            for nested in operation["calls"]:
                if set(nested) != {"asset_id", "operation", "arguments"} or nested["asset_id"] not in asset["dependencies"]:
                    raise ValueError("NEEDS_REVIEW: invalid business dependency call")
                call(nested["asset_id"], nested["operation"], substitute(nested["arguments"], arguments), stack + ((asset_id, name),))
        elif operation["calls"]:
            raise ValueError("NEEDS_REVIEW: non-business operation has nested calls")
        used.add(asset_id)

    for step in model.steps:
        call(step.asset_id, step.operation, step.arguments)
    for assertion in model.assertions:
        reject_secrets(assertion.arguments)
        if assertion.kind.startswith("api_"):
            call(assertion.api_asset_id, assertion.api_operation, assertion.arguments)
            operation = next(op for op in index[assertion.api_asset_id]["operations"] if op["name"] == assertion.api_operation)
            if operation["action"] != "api_get":
                raise ValueError("NEEDS_REVIEW: API observation requires a read-only operation")
        elif assertion.arguments:
            raise ValueError("NEEDS_REVIEW: UI observation does not take arguments")
        if assertion.locator and PARAMETER.search(assertion.locator.value):
            raise ValueError("NEEDS_REVIEW: unresolved observation locator")
    if secret_used and not model.execution_policy.credential_ref:
        raise ValueError("NEEDS_REVIEW: credential reference required")
    closure = set(used)
    def include(key):
        for dep in index[key]["dependencies"]:
            if dep in index and dep not in closure:
                closure.add(dep)
                include(dep)
    for key in used:
        include(key)
    if closure != set(refs):
        raise ValueError("NEEDS_REVIEW: asset references must exactly cover used dependency closure")
    return data, [index[key] for key in sorted(refs)]


def compile_ir(ir, package, oracles):
    data, assets = validate_ir(ir, package, oracles)
    # Verification metadata may contain evidence paths; it is not executable input.
    frozen_assets = [{k: deepcopy(v) for k, v in a.items() if k not in {"verification", "last_verified_at", "verification_status"}} for a in assets]
    payload = json.dumps({"ir": data, "assets": frozen_assets}, ensure_ascii=False,
                         sort_keys=True, separators=(",", ":"), allow_nan=False)
    script = "import json\nfrom automation_harness import run\n\ndef test_automation():\n    run(json.loads(" + repr(payload) + "))\n"
    ast.parse(script)
    return script
