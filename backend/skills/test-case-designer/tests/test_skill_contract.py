"""Contract self-check for the bundled test-case-designer skill asset."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_required_files_exist():
    manifest = json.loads((ROOT / "skill.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "platform.test-case-designer"
    assert manifest["scope"] == "platform"
    for rel in manifest["requiredFiles"]:
        assert (ROOT / rel).is_file(), f"missing skill asset: {rel}"


def test_schemas_are_valid():
    for name in ("input.schema.json", "output.schema.json"):
        schema = json.loads((ROOT / name).read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)


def test_quality_gate_importable():
    import importlib.util

    path = ROOT / "scripts" / "validate_cases.py"
    spec = importlib.util.spec_from_file_location("tcd_validate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    report = module.validate({
        "feature": "smoke",
        "cases": [{
            "id": "API-001",
            "scenario": "smoke",
            "type": "normal",
            "priority": "P0",
            "precondition": "已登录",
            "data": {"id": 1},
            "steps": ["GET /api/smoke"],
            "assertions": ["http=200"],
            "trace": ["GET /api/smoke"],
            "automation": "A",
        }],
    })
    assert report["passed"] is True
