"""Independent, read-only verdicts from frozen contracts and raw runner evidence.

The platform supplies the approved manifest and execution identity, never the runner.
Hashes detect changes after collection; they are not remote attestation of a runner.
DOM extraction covers serialized light DOM, not browser layout or shadow trees.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any

from lxml import etree, html
from pydantic import ValidationError

from .contracts import Oracle, TestIR


_HASH = re.compile(r"[a-f0-9]{64}\Z")
_CORE = {"observations.json", "runner.log", "junit.xml"}


def _digest(value: Any) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def _json(raw: bytes) -> Any:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError(f"non-finite JSON value: {value}")

    def number(value):
        parsed = float(value)
        if parsed in (float("inf"), float("-inf")):
            invalid(value)
        return parsed

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid, parse_float=number)


def _safe_name(name: Any) -> bool:
    return (isinstance(name, str) and bool(name) and "\\" not in name and "\0" not in name
            and not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts
            and name == PurePosixPath(name).as_posix() and name != ".")


def _evidence(root: Path, hashes: dict, required: set[str], issues: list[str]) -> dict[str, bytes]:
    """Hash the same byte snapshots subsequently parsed; reject links and traversal."""
    result = {}
    root = root.resolve()
    for name in sorted(set(hashes) | required):
        if not _safe_name(name):
            issues.append(f"unsafe evidence path: {name!r}")
            continue
        fingerprint = hashes.get(name)
        if not isinstance(fingerprint, str) or not _HASH.fullmatch(fingerprint):
            issues.append(f"missing or invalid evidence hash: {name}")
            continue
        path = root / name
        try:
            if not path.resolve().is_relative_to(root) or any(
                part.is_symlink() for part in (path, *path.parents) if part != root and part.is_relative_to(root)
            ):
                raise ValueError("symlink or escaping path")
            if not path.is_file():
                raise ValueError("not a regular evidence file")
            raw = path.read_bytes()
            if _digest(raw) != fingerprint:
                raise ValueError("evidence hash mismatch")
            result[name] = raw
        except (OSError, ValueError, RuntimeError) as exc:
            issues.append(f"untrusted evidence {name}: {exc}")
    return result


def _records(value: Any, planned: set[str], label: str, issues: list[str]) -> dict[str, dict]:
    if not isinstance(value, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in value
    ):
        issues.append(f"invalid {label} records")
        return {}
    counts = Counter(row["id"] for row in value)
    if counts != Counter(planned):
        issues.append(f"{label} IDs differ: missing={sorted(planned - counts.keys())}, "
                      f"unknown={sorted(counts.keys() - planned)}, "
                      f"duplicate={sorted(key for key, count in counts.items() if count > 1)}")
    return {row["id"]: row for row in value if counts[row["id"]] == 1 and row["id"] in planned}


def _junit(raw: bytes) -> dict[str, int]:
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True, recover=False)
    root = etree.fromstring(raw, parser=parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("JUnit DTD/entities are forbidden")
    local = lambda node: etree.QName(node).localname if isinstance(node.tag, str) else ""
    if local(root) not in {"testsuite", "testsuites"}:
        raise ValueError("invalid JUnit root")
    cases = [node for node in root.iter() if local(node) == "testcase"]
    if not cases:
        raise ValueError("JUnit has zero tests")
    ids = [(case.get("classname", ""), case.get("name")) for case in cases]
    if any(not name for _, name in ids) or len(ids) != len(set(ids)):
        raise ValueError("JUnit missing or duplicate testcase identity")
    for case in cases:
        if case.get("status", "run") not in {"run", "passed", "success"}:
            raise ValueError("JUnit contains unexecuted or unknown testcase status")
    for suite in (node for node in root.iter() if local(node) in {"testsuite", "testsuites"}):
        descendants = list(suite.iter())
        actual = {"tests": sum(local(node) == "testcase" for node in descendants)}
        actual.update({key: sum(local(node) == tag for node in descendants)
                       for key, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped"))})
        for key, count in actual.items():
            if key in suite.attrib and (not suite.get(key, "").isdigit() or int(suite.get(key)) != count):
                raise ValueError(f"JUnit {key} counter hides or contradicts testcase results")
        if suite.get("disabled", "0") != "0":
            raise ValueError("JUnit contains disabled tests")
    return {"tests": len(cases), **{key: sum(local(node) == tag for node in root.iter())
            for key, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped"))}}


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _matches(value: str, needle: str, exact: bool) -> bool:
    return value == needle if exact else needle.casefold() in value.casefold()


def _accessible_name(node, document) -> str:
    if node.get("aria-labelledby"):
        parts = []
        for identity in node.get("aria-labelledby").split():
            matches = document.xpath("//*[@id=$identity]", identity=identity)
            if len(matches) != 1:
                raise ValueError("ambiguous or missing aria-labelledby target")
            parts.append(_text(matches[0]))
        return " ".join(parts)
    if node.get("aria-label") is not None:
        return " ".join(node.get("aria-label").split())
    labels = document.xpath("//label[@for=$identity]", identity=node.get("id")) if node.get("id") else []
    labels += list(node.iterancestors("label"))
    if labels:
        return " ".join(_text(label) for label in labels)
    if node.tag == "img" or (node.tag == "input" and node.get("type") == "image"):
        return node.get("alt", "")
    if node.tag == "input" and node.get("type") in {"submit", "reset", "button"}:
        return node.get("value", "")
    return _text(node) or node.get("title", "")


def _role(node) -> str:
    if node.get("role"):
        return node.get("role").split()[0]
    if node.tag == "input":
        kind = node.get("type", "text").lower()
        return {"button": "button", "submit": "button", "reset": "button", "image": "button",
                "checkbox": "checkbox", "radio": "radio", "number": "spinbutton", "search": "searchbox",
                "text": "textbox", "email": "textbox", "tel": "textbox", "url": "textbox"}.get(kind, "")
    if node.tag == "select":
        return "listbox" if "multiple" in node.attrib or int(node.get("size", "0")) > 1 else "combobox"
    if node.tag == "a":
        return "link" if node.get("href") is not None else ""
    return {"button": "button", "textarea": "textbox", "img": "img", "table": "table", "tr": "row",
            "td": "cell", "th": "columnheader", "ul": "list", "ol": "list", "li": "listitem",
            "h1": "heading", "h2": "heading", "h3": "heading", "h4": "heading", "h5": "heading",
            "h6": "heading", "option": "option", "nav": "navigation", "main": "main"}.get(node.tag, "")


def _nodes(document, locator: dict) -> list:
    strategy, value, exact = locator["strategy"], locator["value"], locator["exact"]
    if strategy == "css":
        # cssselect is a maintained parser; missing support never means zero matches.
        try:
            from cssselect import SelectorError
        except ImportError as exc:
            raise ValueError("CSS extraction requires installed cssselect") from exc
        try:
            return document.cssselect(value)
        except SelectorError as exc:
            raise ValueError(f"unsupported or invalid CSS selector: {exc}") from exc
    elements = [node for node in document.iter() if isinstance(node.tag, str)]
    if strategy == "placeholder":
        return [node for node in elements if _matches(node.get("placeholder", ""), value, exact)
                and node.get("placeholder") is not None]
    if strategy == "label":
        def labelled(node):
            if node.get("aria-label") is not None or node.get("aria-labelledby"):
                return _matches(_accessible_name(node, document), value, exact)
            labels = list(node.iterancestors("label"))
            if node.get("id"):
                labels += document.xpath("//label[@for=$identity]", identity=node.get("id"))
            return any(_matches(_text(label), value, exact) for label in labels)
        return [node for node in elements if node.tag in {"input", "textarea", "select", "button", "meter", "progress", "output"}
                and labelled(node)]
    if strategy == "role":
        def exposed(node):
            return all("hidden" not in item.attrib and item.get("aria-hidden") != "true"
                       and not re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", item.get("style", ""), re.I)
                       for item in (node, *node.iterancestors()))
        return [node for node in elements if _role(node) == value and exposed(node)
                and (locator.get("name") is None or _matches(_accessible_name(node, document), locator["name"], exact))]
    if strategy == "text":
        matches = [node for node in elements if node.tag not in {"script", "style", "head", "title"}
                   and _matches(_text(node), value, exact)]
        # Playwright text locators choose the smallest matching element, not ancestors.
        selected = set(matches)
        return [node for node in matches if not any(child in selected for child in node.iterdescendants())]
    raise ValueError(f"unsupported locator strategy: {strategy}")


def _extract(assertion: dict, raw: bytes) -> Any:
    kind = assertion["kind"]
    if kind.startswith("api_"):
        response = _json(raw)
        if (not isinstance(response, dict) or type(response.get("status")) is not int
                or not 100 <= response["status"] <= 599 or "body" not in response):
            raise ValueError("invalid API response evidence")
        if kind == "api_status":
            return response["status"]
        value = response["body"]
        for part in assertion["json_path"].split(".") if assertion["json_path"] else []:
            if isinstance(value, dict) and part in value:
                value = value[part]
            elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
                value = value[int(part)]
            else:
                raise ValueError(f"JSON extraction path is missing: {assertion['json_path']}")
        return value
    if kind == "ui_url":
        value = _json(raw)
        if not isinstance(value, dict) or not isinstance(value.get("url"), str) or not value["url"]:
            raise ValueError("invalid page URL evidence")
        return value["url"]
    document = html.fromstring(raw.decode("utf-8"), parser=html.HTMLParser(no_network=True))
    nodes = _nodes(document, assertion["locator"])
    if kind == "ui_count":
        return len(nodes)
    if len(nodes) != 1:
        raise ValueError(f"UI text locator must resolve uniquely, found {len(nodes)}")
    return _text(nodes[0])


def _equal(actual: Any, expected: Any) -> bool:
    if type(actual) is bool or type(expected) is bool:
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_equal(actual[key], expected[key]) for key in actual)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _compare(actual: Any, expected: Any, operator: str) -> bool:
    if operator == "equals":
        return _equal(actual, expected)
    if operator in {"contains", "not_contains"}:
        if isinstance(actual, (str, dict)) and isinstance(expected, str):
            contains = expected in actual
        elif isinstance(actual, list):
            contains = any(_equal(item, expected) for item in actual)
        else:
            raise ValueError("contains requires a string, array or object with a compatible expectation")
        return contains if operator == "contains" else not contains
    if operator == "gte" and type(actual) in {int, float} and type(expected) in {int, float}:
        return actual >= expected
    raise ValueError("unsupported comparison or incompatible expected/actual types")


def _report(results: list[dict], issues: list[str], execution_issues: list[str], environment: bool,
            exit_code: Any, junit: dict) -> dict:
    counts = {"planned": len(results), "required": sum(row["required"] for row in results),
              "observed": sum(row["status"] in {"PASS", "FAIL"} for row in results)}
    counts.update({status.lower(): sum(row["status"] == status for row in results)
                   for status in ("PASS", "FAIL", "BLOCKED", "INCONCLUSIVE")})
    failed = any(row["required"] and row["status"] == "FAIL" for row in results)
    if issues or any(row["status"] == "INCONCLUSIVE" for row in results):
        status = "INCONCLUSIVE"
    elif failed:
        status = "FAIL"
    elif environment:
        status = "BLOCKED"
    elif exit_code != 0 or any(junit.get(key, 0) for key in ("failures", "errors", "skipped")):
        status = "INCONCLUSIVE"
    else:
        status = "PASS"
    return {"finalStatus": status, "assertionResults": results, "integrityIssues": issues,
            "executionIssues": execution_issues, "counts": counts, "junit": junit}


def evaluate(ir: dict, oracles: list[dict], observation: dict, evidence_root: Path,
             execution: dict, manifest: dict) -> dict:
    """Recompute every assertion; never trust observation.actual or an outcome string."""
    issues: list[str] = []
    execution_issues: list[str] = []
    results: list[dict] = []
    junit: dict[str, int] = {}
    try:
        ir = TestIR.model_validate(ir).model_dump()
        oracles = sorted((Oracle.model_validate(item).model_dump() for item in oracles), key=lambda item: item["id"])
        ir_hash, oracle_hash = _digest(ir), _digest(oracles)
    except (ValidationError, TypeError, ValueError) as exc:
        return _report([], [f"invalid frozen contract: {exc}"], [], False, None, {})
    if any(not isinstance(item, dict) for item in (observation, execution, manifest)):
        return _report([], ["observation, execution and manifest must be objects"], [], False, None, {})
    environment = isinstance(observation.get("environmentError"), str) and bool(observation["environmentError"].strip())
    for field in ("environmentError", "runnerError"):
        value = observation.get(field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            issues.append(f"invalid {field}")
        elif value:
            execution_issues.append(f"{field}: {value}")
            if field == "runnerError":
                issues.append("runner reported an internal error")
    if execution.get("approved") is not True:
        issues.append("execution was not approved")
    if type(execution.get("exitCode")) is not int:
        issues.append("missing or invalid exitCode")
    elif execution["exitCode"] != 0:
        execution_issues.append(f"runner exitCode: {execution['exitCode']}")
    for field in ("scriptHash", "runnerImageId"):
        value = manifest.get(field)
        if not isinstance(value, str) or not value.strip() or execution.get(field) != value:
            issues.append(f"frozen {field} mismatch or missing")
        elif field == "scriptHash" and not _HASH.fullmatch(value):
            issues.append("invalid frozen scriptHash")
    for field, expected in (("irHash", ir_hash), ("oracleHash", oracle_hash),
                            ("assetHashes", {ref["asset_id"]: ref["version"] for ref in ir["asset_references"]})):
        if manifest.get(field) != expected:
            issues.append(f"manifest {field} differs from frozen contract")
        if field != "oracleHash" and observation.get(field) != expected:
            issues.append(f"observation {field} differs from frozen contract")
    if observation.get("schemaVersion") != "automation-observation-v1" or observation.get("testId") != ir["test_id"]:
        issues.append("observation schemaVersion or testId mismatch")
    for label, item in (("observation", observation), ("execution", execution), ("manifest", manifest)):
        for key, expected in (("projectId", ir["project_id"]), ("project_id", ir["project_id"]), ("testId", ir["test_id"])):
            if key in item and item[key] != expected:
                issues.append(f"{label} {key} mismatch")
    oracle_map = {item["id"]: item for item in oracles}
    if len(oracle_map) != len(oracles) or set(oracle_map) != set(ir["oracle_references"]):
        issues.append("Oracle IDs must exactly match references without duplicates")
    if any(item["project_id"] != ir["project_id"] for item in oracles):
        issues.append("Oracle project mismatch")
    for key, oracle in oracle_map.items():
        if oracle["source_type"] == "approved_case" and (oracle["source_id"] != ir["test_id"] or
                oracle["source_version"] != ir["case_version"] or oracle["source_hash"] != ir["case_hash"]):
            issues.append(f"approved-case Oracle no longer matches frozen source: {key}")
        if oracle["source_type"] == "authorized_fixture" and (oracle["source_version"] != ir["test_data"].get("fixtureVersion") or
                oracle["source_hash"] != ir["test_data"].get("fixtureHash")):
            issues.append(f"authorized fixture Oracle does not match fixture snapshot: {key}")
    records = _records(observation.get("assertions"), {row["id"] for row in ir["assertions"]}, "assertion", issues)
    steps = _records(observation.get("steps"), {row["id"] for row in ir["steps"]}, "step", issues)
    for key, row in steps.items():
        if row.get("status") == "error" and isinstance(row.get("error"), str) and row["error"].strip():
            execution_issues.append(f"step {key}: {row['error']}")
            if not environment:
                issues.append(f"step {key} did not complete")
        elif row.get("status") != "completed" or row.get("error"):
            issues.append(f"step {key} has invalid or contradictory status")
    requirements = ir["evidence_requirements"]["files"]
    if any(not _safe_name(name) for name in requirements):
        issues.append("unsafe evidence requirement path")
    required = _CORE | (set(requirements) if not environment else set())
    hashes = manifest.get("evidenceHashes")
    if not isinstance(hashes, dict) or any(not isinstance(name, str) for name in hashes):
        issues.append("missing or invalid evidenceHashes")
        hashes = {}
    for assertion in ir["assertions"]:
        key, kind = assertion["id"], assertion["kind"]
        source = f"api-{key}.json" if kind.startswith("api_") else "page-url.json" if kind == "ui_url" else "dom.html"
        row = records.get(key, {})
        if row.get("status") == "observed":
            required.add(source)
        if row and (row.get("kind") != kind or row.get("sourceFile") != source):
            issues.append(f"assertion {key} kind/sourceFile differs from frozen extraction")
        oracle = oracle_map.get(assertion["oracle_id"])
        results.append({"id": key, "kind": kind, "required": assertion["required"], "oracleId": assertion["oracle_id"],
                        "operator": assertion["operator"], "expected": oracle["expected"] if oracle else None,
                        "actual": None, "source": {"file": source, "sha256": hashes.get(source),
                        "locator": assertion["locator"], "jsonPath": assertion["json_path"]}, "status": "INCONCLUSIVE"})
    evidence = _evidence(Path(evidence_root), hashes, required, issues)
    if "observations.json" in evidence:
        try:
            if _digest(_json(evidence["observations.json"])) != _digest(observation):
                issues.append("observation argument differs from hashed observations.json")
        except (ValueError, TypeError, UnicodeError) as exc:
            issues.append(f"invalid observations.json: {exc}")
    if "junit.xml" in evidence:
        try:
            junit = _junit(evidence["junit.xml"])
            for key in ("failures", "errors", "skipped"):
                if junit[key]:
                    execution_issues.append(f"JUnit {key}: {junit[key]}")
        except (etree.Error, ValueError) as exc:
            issues.append(f"invalid JUnit: {exc}")
    for assertion, result in zip(ir["assertions"], results):
        row, key = records.get(assertion["id"], {}), assertion["id"]
        if row.get("status") == "error" and isinstance(row.get("error"), str) and row["error"].strip():
            result["error"] = row["error"]
            result["status"] = "BLOCKED" if environment else "INCONCLUSIVE"
            execution_issues.append(f"assertion {key}: {row['error']}")
            if not environment:
                issues.append(f"assertion {key} was not observed")
            continue
        if row.get("status") != "observed" or row.get("error"):
            issues.append(f"assertion {key} has missing, invalid or contradictory status")
            continue
        if result["source"]["file"] not in evidence or assertion["oracle_id"] not in oracle_map:
            continue
        try:
            result["actual"] = _extract(assertion, evidence[result["source"]["file"]])
            result["status"] = "PASS" if _compare(result["actual"], result["expected"], assertion["operator"]) else "FAIL"
        except (ValueError, TypeError, LookupError, etree.Error, ImportError) as exc:
            result["error"] = str(exc)
            issues.append(f"assertion {key} cannot be independently evaluated: {exc}")
    return _report(results, issues, execution_issues, environment, execution.get("exitCode"), junit)
