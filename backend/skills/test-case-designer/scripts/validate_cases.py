#!/usr/bin/env python3
"""Validate generated test cases against the quality rubric.

Usage:
    validate_cases.py cases.json

Input JSON shape:
    {"feature": "...", "sourceLevel": "L0", "cases": [{...}]}
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REQUIRED_FIELDS = [
    "id", "scenario", "type", "priority", "precondition",
    "data", "steps", "assertions", "trace", "automation",
]
VALID_TYPES = {"normal", "abnormal", "boundary", "permission", "security", "state", "concurrency", "regression"}
VALID_AUTOMATION = {"A", "B", "C", "D"}
VAGUE_WORDS = ["检查是否正常", "验证功能正确", "测试一下", "看看是否", "确认没问题"]


def load_cases(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def validate(data: dict) -> dict:
    cases = data.get("cases", [])
    issues = []
    seen_ids = set()
    fingerprints = {}

    for idx, case in enumerate(cases, 1):
        label = case.get("id", f"#{idx}")

        missing = [f for f in REQUIRED_FIELDS if f not in case or case[f] in (None, "", [])]
        if missing:
            issues.append({"case": label, "severity": "error", "message": f"missing fields: {', '.join(missing)}"})

        if case.get("id") in seen_ids:
            issues.append({"case": label, "severity": "error", "message": "duplicate case id"})
        seen_ids.add(case.get("id"))

        if case.get("type") not in VALID_TYPES:
            issues.append({"case": label, "severity": "warn", "message": f"unknown type: {case.get('type')}"})
        if case.get("priority") not in {"P0", "P1", "P2"}:
            issues.append({"case": label, "severity": "warn", "message": f"unknown priority: {case.get('priority')}"})
        if case.get("automation") not in VALID_AUTOMATION:
            issues.append({"case": label, "severity": "error", "message": f"invalid automation level: {case.get('automation')}"})

        steps_text = " ".join(str(s) for s in normalize_list(case.get("steps")))
        for word in VAGUE_WORDS:
            if word in steps_text:
                issues.append({"case": label, "severity": "error", "message": f"vague step: {word}"})

        assertions = normalize_list(case.get("assertions"))
        if len(assertions) > 5:
            issues.append({"case": label, "severity": "warn", "message": "more than 5 assertions; consider splitting"})

        trace = normalize_list(case.get("trace"))
        if not trace:
            issues.append({"case": label, "severity": "error", "message": "trace is empty"})

        if isinstance(case.get("data"), str) and case["data"].strip() in {"", "合适的数据", "任意数据"}:
            issues.append({"case": label, "severity": "error", "message": "data is not concrete"})

        fingerprint = (
            "|".join(str(s) for s in normalize_list(case.get("steps"))),
            "|".join(str(s) for s in assertions),
            json.dumps(case.get("data"), sort_keys=True, ensure_ascii=False),
        )
        if fingerprint in fingerprints:
            issues.append({
                "case": label,
                "severity": "warn",
                "message": f"possible duplicate of {fingerprints[fingerprint]}",
            })
        else:
            fingerprints[fingerprint] = label

    type_counts = Counter(c.get("type") for c in cases)
    priority_counts = Counter(c.get("priority") for c in cases)
    automation_counts = Counter(c.get("automation") for c in cases)

    coverage_checks = {
        "normal": type_counts.get("normal", 0) > 0,
        "abnormal": type_counts.get("abnormal", 0) > 0,
        "boundary": type_counts.get("boundary", 0) > 0,
        "permission": type_counts.get("permission", 0) > 0,
        "P0": priority_counts.get("P0", 0) > 0,
    }
    for key, ok in coverage_checks.items():
        if not ok:
            issues.append({"case": "-", "severity": "warn", "message": f"no coverage for {key}"})

    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warn"]
    base = 100 - len(errors) * 10 - len(warnings) * 2
    score = max(0, base)
    passed = not errors and len(warnings) <= 5 and score >= 90

    return {
        "totalCases": len(cases),
        "typeCounts": dict(type_counts),
        "priorityCounts": dict(priority_counts),
        "automationCounts": dict(automation_counts),
        "errors": errors,
        "warnings": warnings,
        "score": score,
        "passed": passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="cases.json")
    args = parser.parse_args()

    path = Path(args.path).expanduser()
    if not path.exists():
        print(json.dumps({"error": f"file not found: {path}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    report = validate(load_cases(path))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
