import ast
from copy import deepcopy
import json

import pytest

from app.automation.assets import versions
from app.automation.compiler import compile_ir
from app.automation.contracts import Asset
from app.automation.mapper import NeedsReview, build_ir
from app.runtime.service import digest


@pytest.fixture
def inputs():
    source = {"repository": "/frozen", "commit": "a" * 40, "file": "orders.ts", "symbol": "orders", "sha256": digest(b"source")}
    assets = [Asset(asset_id="page.orders", asset_name="Orders", asset_type="page", project_id="p",
        business_domain="orders", source=source, dependencies=["orders.ts"], asset_version="0" * 64,
        operations=[{"name": "open", "action": "navigate", "path": "/orders"}]).model_dump(),
        Asset(asset_id="api.orders", asset_name="Orders API", asset_type="api", project_id="p",
        business_domain="orders", source=source, dependencies=["orders.ts"], asset_version="0" * 64,
        operations=[{"name": "detail", "action": "api_get", "path": "/api/orders/{id}", "parameters": ["id"]}]).model_dump()]
    package = {"projectId": "p", "repository": "/frozen", "commit": "a" * 40,
               "sources": [{"file": "orders.ts", "sha256": source["sha256"]}], "assets": assets}
    for key, version in versions(assets, package["sources"]).items():
        next(a for a in assets if a["asset_id"] == key)["asset_version"] = version
    case = {"id": "case-1", "projectId": "p", "version": "v3", "status": "approved", "title": "Original business target",
            "preconditions": ["Use authorized synthetic data"], "automationIntent": {
                "steps": [{"id": "open", "asset_id": "page.orders", "operation": "open"}],
                "assertions": [{"id": "check", "kind": "api_json", "oracle_id": "oracle-1", "api_asset_id": "api.orders",
                                "api_operation": "detail", "arguments": {"id": "{order_id}"}, "json_path": "data.order.status"}]}}
    oracle = {"id": "oracle-1", "project_id": "p", "source_type": "approved_case", "source_id": "case-1",
              "source_version": "v3", "source_hash": digest(case), "approved_by": "reviewer",
              "basis": "Reviewed business expectation", "expected": "EXPECTED_MUST_NOT_ENTER_RUNNER"}
    return case, package, [oracle], {"order_id": "synthetic-order"}


def test_original_case_frozen_and_deterministic_runner_payload(inputs):
    case, package, oracles, data = inputs
    before = deepcopy(case)
    ir = build_ir(case, package, oracles, data)
    assert case == before
    assert ir["case_hash"] == digest(before)
    assert ir["case_version"] == "v3"
    assert ir["preconditions"] == before["preconditions"]
    script = compile_ir(ir, package, oracles)
    assert script == compile_ir(ir, package, oracles)
    verified = deepcopy(package)
    for asset in verified["assets"]:
        asset.update(verification_status="VERIFIED", last_verified_at="later", verification={"runId": "real-run"})
    assert script == compile_ir(ir, verified, oracles)
    tree = ast.parse(script)
    assert len(tree.body) == 3
    assert "EXPECTED_MUST_NOT_ENTER_RUNNER" not in script
    assert "approved_by" not in script
    payload = json.loads(ast.literal_eval(tree.body[2].body[0].value.args[0].args[0]))
    assert set(payload) == {"ir", "assets"}
    assert payload["ir"]["assertions"][0]["arguments"] == {"id": "synthetic-order"}


def test_external_intent_does_not_change_case_hash(inputs):
    case, package, oracles, data = inputs
    intent = case.pop("automationIntent")
    oracles[0]["source_hash"] = digest(case)
    ir = build_ir(case, package, oracles, data, intent=intent)
    assert "automationIntent" not in case
    assert ir["case_hash"] == digest(case)


def test_title_keyword_never_replaces_test_target(inputs):
    case, package, oracles, data = inputs
    case.pop("automationIntent")
    case["title"] = "订单查询登录退款拒绝测试"
    with pytest.raises(NeedsReview, match="explicit automation intent"):
        build_ir(case, package, oracles, data)


@pytest.mark.parametrize("mutation", ["missing_operation", "unknown_parameter", "missing_oracle", "cross_project", "stale", "hash"])
def test_gaps_and_frozen_identity_fail_closed(inputs, mutation):
    case, package, oracles, data = inputs
    if mutation == "missing_operation":
        case["automationIntent"]["steps"][0]["operation"] = "refund"
    elif mutation == "unknown_parameter":
        case["automationIntent"]["steps"][0]["arguments"] = {"url": "https://evil.invalid"}
    elif mutation == "missing_oracle":
        oracles = []
    elif mutation == "cross_project":
        oracles[0]["project_id"] = "other"
    elif mutation == "stale":
        package["assets"][0]["verification_status"] = "STALE"
    else:
        package["assets"][0]["asset_version"] = "f" * 64
    for oracle in oracles:
        oracle["source_hash"] = digest(case)
    with pytest.raises(NeedsReview, match="NEEDS_REVIEW"):
        build_ir(case, package, oracles, data)


def test_human_steps_require_explicit_complete_coverage(inputs):
    case, package, oracles, data = inputs
    case["steps"] = ["Open orders", "Inspect required order"]
    oracles[0]["source_hash"] = digest(case)
    with pytest.raises(NeedsReview, match="coverage"):
        build_ir(case, package, oracles, data)
    case["automationIntent"]["coverage"] = {"steps": {"0": ["open"]}}
    oracles[0]["source_hash"] = digest(case)
    with pytest.raises(NeedsReview, match="coverage"):
        build_ir(case, package, oracles, data)


def test_case_oracle_identity_cannot_drift(inputs):
    case, package, oracles, data = inputs
    case["title"] = "Changed reviewed target"
    with pytest.raises(NeedsReview, match="original case snapshot"):
        build_ir(case, package, oracles, data)


def test_compiler_rejects_replaced_version_or_missing_transitive_ref(inputs):
    case, package, oracles, data = inputs
    ir = build_ir(case, package, oracles, data)
    ir["asset_references"][0]["version"] = "0" * 64
    with pytest.raises(ValueError, match="version"):
        compile_ir(ir, package, oracles)
    ir = build_ir(case, package, oracles, data)
    package["assets"][0]["dependencies"].append("api.orders")
    new_versions = versions(package["assets"], package["sources"])
    for asset in package["assets"]:
        asset["asset_version"] = new_versions[asset["asset_id"]]
    ir["asset_references"] = [{"asset_id": "page.orders", "version": new_versions["page.orders"]}]
    ir["assertions"] = [{"id": "check", "kind": "ui_url", "oracle_id": "oracle-1"}]
    with pytest.raises(ValueError, match="transitive"):
        compile_ir(ir, package, oracles)


@pytest.mark.parametrize("value", ["../escape", 'x"] button', "a?other=1", "{missing}"])
def test_identifier_injection_rejected(inputs, value):
    case, package, oracles, data = inputs
    data["order_id"] = value
    with pytest.raises(NeedsReview):
        build_ir(case, package, oracles, data)


def test_secrets_and_arbitrary_code_are_not_payload(inputs):
    case, package, oracles, data = inputs
    data["authToken"] = "raw-secret"
    with pytest.raises(NeedsReview, match="secrets"):
        build_ir(case, package, oracles, data)
    data.pop("authToken")
    case["automationIntent"]["steps"][0]["python"] = "raise Exception()"
    oracles[0]["source_hash"] = digest(case)
    with pytest.raises(NeedsReview):
        build_ir(case, package, oracles, data)


def test_unapproved_case_does_not_compile(inputs):
    case, package, oracles, data = inputs
    case["status"] = "draft"
    with pytest.raises(NeedsReview, match="approved review"):
        build_ir(case, package, oracles, data)


def test_ordinary_preconditions_and_expected_are_preserved(inputs):
    case, package, oracles, data = inputs
    case['precondition'] = 'Original singular condition'
    case['preconditions'] = ['Additional condition', 'Original singular condition']
    case['expected'] = oracles[0]['expected']
    case['automationIntent']['coverage'] = {'expected': {'0': ['check']}}
    oracles[0]['source_hash'] = digest(case)
    before = deepcopy(case)
    ir = build_ir(case, package, oracles, data)
    assert ir['preconditions'] == ['Original singular condition', 'Additional condition']
    assert ir['case_hash'] == digest(before)
    assert case == before


@pytest.mark.parametrize('mutation', ['omitted', 'unknown', 'optional', 'other_value', 'other_case', 'other_version', 'other_hash', 'partial'])
def test_original_expected_cannot_be_omitted_or_bound_to_unrelated_oracle(inputs, mutation):
    case, package, oracles, data = inputs
    case['expected'] = oracles[0]['expected']
    case['automationIntent']['coverage'] = {'expected': {'0': ['check']}}
    if mutation == 'omitted':
        case['automationIntent'].pop('coverage')
    elif mutation == 'unknown':
        case['automationIntent']['coverage']['expected']['0'] = ['missing']
    elif mutation == 'optional':
        case['automationIntent']['assertions'][0]['required'] = False
    elif mutation == 'partial':
        case['expected'] = [case['expected'], 'Another required outcome']
    oracles[0]['source_hash'] = digest(case)
    if mutation == 'other_value':
        oracles[0]['expected'] = 'Another approved outcome'
    elif mutation == 'other_case':
        oracles[0]['source_id'] = 'other-case'
    elif mutation == 'other_version':
        oracles[0]['source_version'] = 'v4'
    elif mutation == 'other_hash':
        oracles[0]['source_hash'] = 'f' * 64
    with pytest.raises(NeedsReview):
        build_ir(case, package, oracles, data)


@pytest.mark.parametrize('field,value', [('expected', {'value': 'unsupported'}), ('precondition', 123), ('steps', 'not a list'), ('assertions', 'not a list')])
def test_malformed_nonempty_source_fields_do_not_disappear(inputs, field, value):
    case, package, oracles, data = inputs
    case[field] = value
    oracles[0]['source_hash'] = digest(case)
    with pytest.raises(NeedsReview):
        build_ir(case, package, oracles, data)
