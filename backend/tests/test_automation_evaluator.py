"""Pure temporary evidence tests; no runner, database, network or browser required."""
from copy import deepcopy
import builtins
import hashlib
import json

import pytest

from app.automation.contracts import Oracle, TestIR as IRContract
from app.automation.evaluator import evaluate


@pytest.fixture(scope="session", autouse=True)
def prepare_database():
    """Override the repository's database-reset fixture for this pure test module."""
    yield


def digest(value):
    raw = value if isinstance(value, bytes) else json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def write(root, name, value):
    raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
    (root / name).write_bytes(raw)
    return digest(raw)


def freeze(bundle):
    ir, oracles, observation, root, execution, manifest = bundle
    manifest.update(irHash=digest(IRContract.model_validate(ir).model_dump()),
                    oracleHash=digest(sorted((Oracle.model_validate(row).model_dump() for row in oracles), key=lambda row: row["id"])),
                    assetHashes={row["asset_id"]: row["version"] for row in ir["asset_references"]})
    observation.update(irHash=manifest["irHash"], assetHashes=deepcopy(manifest["assetHashes"]))
    sync(bundle)


def sync(bundle):
    _, _, observation, root, _, manifest = bundle
    write(root, "observations.json", observation)
    manifest["evidenceHashes"] = {p.name: digest(p.read_bytes()) for p in root.iterdir() if p.is_file()}


@pytest.fixture
def bundle(tmp_path):
    root = tmp_path / "evidence"
    root.mkdir()
    assertions = [
        {"id": "status", "kind": "api_status", "oracle_id": "o-status", "api_asset_id": "orders", "api_operation": "get"},
        {"id": "order", "kind": "api_json", "oracle_id": "o-order", "api_asset_id": "orders", "api_operation": "get", "json_path": "data.orderNo"},
        {"id": "title", "kind": "ui_text", "oracle_id": "o-title", "locator": {"strategy": "text", "value": "订单详情"}},
        {"id": "url", "kind": "ui_url", "oracle_id": "o-url"},
        {"id": "rows", "kind": "ui_count", "oracle_id": "o-rows", "locator": {"strategy": "role", "value": "listitem"}, "operator": "gte"},
    ]
    expectations = [200, "SYNTH-1001", "订单详情", "https://synthetic.invalid/orders/1001", 2]
    oracles = [{"id": assertion["oracle_id"], "project_id": "project-orders", "source_type": "authorized_fixture",
                "source_id": "synthetic-order-manifest", "source_version": "1", "source_hash": "a" * 64,
                "approved_by": "fixture-reviewer", "basis": "Approved synthetic order fixture", "expected": expected}
               for assertion, expected in zip(assertions, expectations)]
    ir = {"test_id": "order_detail", "project_id": "project-orders", "case_version": "1", "case_hash": "b" * 64,
          "source_commit": "frozen-source-commit", "business_domain": "orders",
          "test_data": {"fixtureId": "synthetic-order-manifest", "fixtureVersion": "1", "fixtureHash": "a" * 64},
          "steps": [{"id": "open", "asset_id": "orders", "operation": "get"}],
          "asset_references": [{"asset_id": "orders", "version": "c" * 64}],
          "assertions": assertions, "oracle_references": [row["id"] for row in oracles],
          "evidence_requirements": {"files": ["observations.json", "junit.xml", "runner.log", "dom.html", "page-url.json", "page.png", "trace.zip"]}}
    observation = {"schemaVersion": "automation-observation-v1", "testId": ir["test_id"],
                   "assertions": [{"id": a["id"], "kind": a["kind"], "status": "observed", "actual": "UNTRUSTED",
                                   "sourceFile": f"api-{a['id']}.json" if a["kind"].startswith("api_") else "page-url.json" if a["kind"] == "ui_url" else "dom.html"}
                                  for a in assertions], "steps": [{"id": "open", "status": "completed"}]}
    execution = {"exitCode": 0, "scriptHash": "d" * 64, "runnerImageId": "sha256:" + "e" * 64, "approved": True}
    manifest = {"scriptHash": execution["scriptHash"], "runnerImageId": execution["runnerImageId"]}
    for key in ("status", "order"):
        write(root, f"api-{key}.json", {"status": 200, "body": {"data": {"orderNo": "SYNTH-1001"}}})
    write(root, "dom.html", '<html><body><h1>订单详情</h1><ul><li>甲</li><li>乙</li></ul></body></html>'.encode())
    write(root, "page-url.json", {"url": expectations[3]})
    write(root, "junit.xml", b'<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0"><testcase classname="automation" name="order_detail"/></testsuite></testsuites>')
    write(root, "runner.log", b"runner completed\n")
    write(root, "page.png", b"synthetic screenshot evidence")
    write(root, "trace.zip", b"synthetic trace evidence")
    value = (ir, oracles, observation, root, execution, manifest)
    freeze(value)
    return value


def result(bundle):
    return evaluate(*bundle)


def assertion(report, identity):
    return next(row for row in report["assertionResults"] if row["id"] == identity)


def environment_failure(bundle):
    _, _, observation, root, execution, _ = bundle
    observation["environmentError"] = "isolated application unavailable"
    observation["steps"][0].update(status="error", error="connection refused")
    for row in observation["assertions"]:
        row.update(status="error", error="environment prevented observation")
    for file in root.iterdir():
        if file.name not in {"observations.json", "runner.log", "junit.xml"}:
            file.unlink()
    execution["exitCode"] = 1
    write(root, "junit.xml", b'<testsuite tests="1" errors="1" failures="0"><testcase name="order_detail"><error>connection refused</error></testcase></testsuite>')
    sync(bundle)


def test_complete_trusted_run_passes_and_ignores_actual_and_outcome(bundle):
    bundle[2]["outcome"] = "failed"
    for row in bundle[2]["assertions"]:
        row["outcome"] = "failed"
    sync(bundle)
    report = result(bundle)
    assert report["finalStatus"] == "PASS"
    assert report["integrityIssues"] == []
    assert report["counts"] == {"planned": 5, "required": 5, "observed": 5, "pass": 5, "fail": 0, "blocked": 0, "inconclusive": 0}
    assert assertion(report, "order")["actual"] == "SYNTH-1001"
    assert assertion(report, "order")["source"]["file"] == "api-order.json"
    assert assertion(report, "title")["actual"] == "订单详情"


def test_oracle_order_and_ir_defaults_are_normalized(bundle):
    bundle[1].reverse()
    bundle[0].pop("schema_version", None)
    assert result(bundle)["finalStatus"] == "PASS"


def test_wrong_approved_business_expectation_fails_even_with_fake_pass(bundle):
    bundle[1][1]["expected"] = "SYNTH-9999"
    bundle[2]["assertions"][1].update(actual="SYNTH-9999", outcome="passed")
    freeze(bundle)
    report = result(bundle)
    assert report["finalStatus"] == "FAIL"
    assert assertion(report, "order")["expected"] == "SYNTH-9999"
    assert assertion(report, "order")["actual"] == "SYNTH-1001"


def test_optional_failure_does_not_replace_required_verdict(bundle):
    bundle[0]["assertions"][1]["required"] = False
    bundle[1][1]["expected"] = "SYNTH-9999"
    freeze(bundle)
    report = result(bundle)
    assert report["finalStatus"] == "PASS"
    assert report["counts"]["fail"] == 1


@pytest.mark.parametrize("field", ["irHash", "oracleHash", "assetHashes", "scriptHash", "runnerImageId"])
def test_manifest_frozen_identity_cannot_change(bundle, field):
    bundle[5][field] = {} if field == "assetHashes" else "0" * 64
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("field,value", [("approved", False), ("approved", "true"), ("exitCode", None),
                                        ("exitCode", False), ("scriptHash", "f" * 64), ("runnerImageId", "different-image")])
def test_execution_identity_or_approval_is_required(bundle, field, value):
    bundle[4][field] = value
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("field,value", [("schemaVersion", "old"), ("testId", "other_test"), ("irHash", "f" * 64),
                                        ("assetHashes", {}), ("projectId", "another-project")])
def test_observation_identity_is_checked_against_contract(bundle, field, value):
    bundle[2][field] = value
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("target", ["assertions", "steps"])
@pytest.mark.parametrize("change", ["missing", "duplicate", "unknown", "invalid"])
def test_record_identity_sets_are_exact(bundle, target, change):
    rows = bundle[2][target]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(deepcopy(rows[0]))
    elif change == "unknown":
        rows[0]["id"] = "unexpected"
    else:
        rows[0] = "not-an-object"
    sync(bundle)
    report = result(bundle)
    assert report["finalStatus"] == "INCONCLUSIVE"
    assert report["integrityIssues"]


@pytest.mark.parametrize("target", ["assertions", "steps"])
@pytest.mark.parametrize("status", ["skipped", "passed", "error"])
def test_unexecuted_or_unknown_records_never_pass(bundle, target, status):
    bundle[2][target][0]["status"] = status
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("mutation", ["duplicate", "missing", "unknown", "project", "no-required", "bad-reference", "unknown-kind"])
def test_invalid_or_incomplete_contracts_are_inconclusive(bundle, mutation):
    if mutation == "duplicate":
        bundle[1].append(deepcopy(bundle[1][0]))
    elif mutation == "missing":
        bundle[1].pop()
    elif mutation == "unknown":
        extra = deepcopy(bundle[1][0])
        extra["id"] = "not-referenced"
        bundle[1].append(extra)
    elif mutation == "project":
        bundle[1][0]["project_id"] = "another-project"
    elif mutation == "no-required":
        for row in bundle[0]["assertions"]:
            row["required"] = False
    elif mutation == "bad-reference":
        bundle[0]["assertions"][0]["oracle_id"] = "missing"
    else:
        bundle[0]["assertions"][0]["kind"] = "always_pass"
    if mutation in {"duplicate", "missing", "unknown", "project"}:
        freeze(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("name", ["dom.html", "api-order.json", "junit.xml", "observations.json", "runner.log"])
@pytest.mark.parametrize("mutation", ["remove", "tamper", "unhashed"])
def test_required_evidence_must_exist_with_matching_hash(bundle, name, mutation):
    if mutation == "remove":
        (bundle[3] / name).unlink()
    elif mutation == "tamper":
        (bundle[3] / name).write_bytes(b"tampered")
    else:
        bundle[5]["evidenceHashes"].pop(name)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("target", [4, 5])
def test_execution_and_manifest_project_context_cannot_cross_projects(bundle, target):
    bundle[target]["projectId"] = "another-project"
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("mutation", ["empty-assertions", "duplicate-step", "duplicate-assertion"])
def test_zero_assertions_and_duplicate_contract_identities_are_rejected(bundle, mutation):
    if mutation == "empty-assertions":
        bundle[0]["assertions"] = []
    elif mutation == "duplicate-step":
        bundle[0]["steps"].append(deepcopy(bundle[0]["steps"][0]))
    else:
        bundle[0]["assertions"].append(deepcopy(bundle[0]["assertions"][0]))
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_declared_but_unproduced_environment_evidence_is_still_untrusted(bundle):
    environment_failure(bundle)
    bundle[5]["evidenceHashes"]["dom.html"] = "f" * 64
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_observed_assertion_cannot_hide_missing_source_behind_environment_error(bundle):
    environment_failure(bundle)
    bundle[2]["assertions"][0].update(status="observed")
    bundle[2]["assertions"][0].pop("error")
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_observation_argument_must_equal_hashed_file(bundle):
    bundle[2]["assertions"][0]["actual"] = "changed outside the hashed document"
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("name", ["../outside.json", "/tmp/outside.json", "nested/../../outside", "a\\b", "./dom.html"])
def test_evidence_paths_cannot_escape_or_alias(bundle, name):
    bundle[5]["evidenceHashes"][name] = "0" * 64
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_symlink_evidence_is_rejected_even_when_bytes_match(bundle):
    root = bundle[3]
    outside = root.parent / "outside.html"
    outside.write_bytes((root / "dom.html").read_bytes())
    (root / "dom.html").unlink()
    (root / "dom.html").symlink_to(outside)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("field,value", [("sourceFile", "api-status.json"), ("sourceFile", "../api-order.json"), ("kind", "api_status")])
def test_source_file_and_kind_cannot_be_substituted(bundle, field, value):
    bundle[2]["assertions"][1][field] = value
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("xml", [
    b'<testsuite tests="0"/>', b'<testsuite>', b'<not-junit/>',
    b'<testsuite tests="2"><testcase name="one"/></testsuite>',
    b'<testsuite tests="1" failures="0"><testcase name="one"><failure>hidden</failure></testcase></testsuite>',
    b'<testsuite tests="1" errors="0"><testcase name="one"><error>hidden</error></testcase></testsuite>',
    b'<testsuite tests="1" failures="1"><testcase name="one"/></testsuite>',
    b'<testsuite tests="2"><testcase name="one"/><testcase name="one"/></testsuite>',
    b'<testsuite tests="1"><testcase name="one" status="notrun"/></testsuite>',
    b'<!DOCTYPE testsuite [<!ENTITY file SYSTEM "file:///etc/passwd">]><testsuite tests="1"><testcase name="one">&file;</testcase></testsuite>',
    b'<testsuite tests="1" disabled="1"><testcase name="one"/></testsuite>',
])
def test_malformed_zero_hidden_or_untrusted_junit_never_passes(bundle, xml):
    write(bundle[3], "junit.xml", xml)
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("tag,counter", [("failure", "failures"), ("error", "errors"), ("skipped", "skipped")])
def test_junit_failure_error_or_skip_with_matching_counters_prevents_pass(bundle, tag, counter):
    write(bundle[3], "junit.xml", f'<testsuite tests="1" {counter}="1"><testcase name="one"><{tag}/></testcase></testsuite>'.encode())
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_real_environment_block_can_omit_unproduced_dom_and_screenshot(bundle):
    environment_failure(bundle)
    report = result(bundle)
    assert report["finalStatus"] == "BLOCKED"
    assert report["integrityIssues"] == []
    assert report["counts"]["observed"] == 0
    assert report["counts"]["blocked"] == 5


@pytest.mark.parametrize("mutation", ["missing-core", "tampered", "missing-record", "zero-tests", "runner-error"])
def test_environment_error_cannot_hide_integrity_failures(bundle, mutation):
    environment_failure(bundle)
    if mutation == "missing-core":
        (bundle[3] / "runner.log").unlink()
    elif mutation == "tampered":
        (bundle[3] / "observations.json").write_bytes(b"{}")
    elif mutation == "missing-record":
        bundle[2]["assertions"].pop()
        sync(bundle)
    elif mutation == "zero-tests":
        write(bundle[3], "junit.xml", b'<testsuite tests="0"/>')
        sync(bundle)
    else:
        bundle[2]["runnerError"] = "internal runner defect"
        sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_trustworthy_business_failure_survives_environment_block_and_nonzero_exit(bundle):
    bundle[1][1]["expected"] = "wrong-order"
    bundle[2]["environmentError"] = "later browser disconnected"
    bundle[4]["exitCode"] = 1
    freeze(bundle)
    assert result(bundle)["finalStatus"] == "FAIL"


def test_integrity_failure_takes_precedence_but_preserves_business_failure(bundle):
    bundle[1][1]["expected"] = "wrong-order"
    freeze(bundle)
    (bundle[3] / "page.png").unlink()
    report = result(bundle)
    assert report["finalStatus"] == "INCONCLUSIVE"
    assert assertion(report, "order")["status"] == "FAIL"


def test_nonzero_exit_without_valid_business_failure_is_inconclusive(bundle):
    bundle[4]["exitCode"] = 1
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


@pytest.mark.parametrize("raw", [b'not-json', b'{"status":200,"body":NaN}', b'{"status":200,"body":1e999}', b'{"status":200,"body":{},"body":{}}',
                                 b'{"status":true,"body":{}}', b'{"status":200}', b'{"status":200,"body":{}}'])
def test_api_evidence_must_be_valid_and_have_the_extraction_path(bundle, raw):
    write(bundle[3], "api-order.json", raw)
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_boolean_does_not_equal_numeric_business_expectation(bundle):
    write(bundle[3], "api-order.json", {"status": 200, "body": {"data": {"orderNo": True}}})
    bundle[1][1]["expected"] = 1
    freeze(bundle)
    assert result(bundle)["finalStatus"] == "FAIL"


@pytest.mark.parametrize("operator,expected,status", [("contains", "SYNTH", "PASS"), ("not_contains", "UNKNOWN", "PASS"),
                                                     ("contains", "UNKNOWN", "FAIL"), ("gte", 4, "INCONCLUSIVE")])
def test_comparisons_are_independently_applied(bundle, operator, expected, status):
    bundle[0]["assertions"][1]["operator"] = operator
    bundle[1][1]["expected"] = expected
    freeze(bundle)
    assert result(bundle)["finalStatus"] == status


@pytest.mark.parametrize("locator,markup,expected", [
    ({"strategy": "css", "value": "section.order > h1[data-kind='title']"}, '<section class="order"><h1 data-kind="title">订单详情</h1></section>', "订单详情"),
    ({"strategy": "role", "value": "button", "name": "查看订单"}, '<button aria-label="查看订单">打开</button>', "打开"),
    ({"strategy": "placeholder", "value": "订单备注"}, '<textarea placeholder="订单备注">已审核</textarea>', "已审核"),
    ({"strategy": "label", "value": "订单备注"}, '<label for="note">订单备注</label><textarea id="note">已审核</textarea>', "已审核"),
    ({"strategy": "label", "value": "备注"}, '<textarea aria-label="备注">已审核</textarea>', "已审核"),
    ({"strategy": "text", "value": "订单", "exact": False}, '<div><span>订单详情</span></div>', "订单详情"),
])
def test_supported_locators_reextract_from_dom(bundle, locator, markup, expected):
    bundle[0]["assertions"][2]["locator"] = locator
    bundle[1][2]["expected"] = expected
    write(bundle[3], "dom.html", f'<html><body>{markup}<ul><li>甲</li><li>乙</li></ul></body></html>'.encode())
    freeze(bundle)
    assert result(bundle)["finalStatus"] == "PASS"


@pytest.mark.parametrize("markup", ['<p>未匹配</p>', '<h1>订单详情</h1><h1>订单详情</h1>'])
def test_missing_or_ambiguous_text_locator_is_not_a_pass(bundle, markup):
    write(bundle[3], "dom.html", f'<html><body>{markup}<ul><li>甲</li><li>乙</li></ul></body></html>'.encode())
    sync(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_invalid_css_is_explicitly_inconclusive(bundle):
    bundle[0]["assertions"][2]["locator"] = {"strategy": "css", "value": "div["}
    freeze(bundle)
    assert result(bundle)["finalStatus"] == "INCONCLUSIVE"


def test_missing_cssselect_dependency_is_explicitly_inconclusive(bundle, monkeypatch):
    bundle[0]["assertions"][2]["locator"] = {"strategy": "css", "value": "h1"}
    freeze(bundle)
    original = builtins.__import__

    def without_cssselect(name, *args, **kwargs):
        if name == "cssselect" or name.startswith("cssselect."):
            raise ImportError("dependency deliberately unavailable")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_cssselect)
    report = result(bundle)
    assert report["finalStatus"] == "INCONCLUSIVE"
    assert "cssselect" in " ".join(report["integrityIssues"])


def test_evaluate_is_read_only(bundle):
    before = deepcopy((bundle[0], bundle[1], bundle[2], bundle[4], bundle[5]))
    files = {path.name: path.read_bytes() for path in bundle[3].iterdir()}
    result(bundle)
    assert (bundle[0], bundle[1], bundle[2], bundle[4], bundle[5]) == before
    assert {path.name: path.read_bytes() for path in bundle[3].iterdir()} == files
