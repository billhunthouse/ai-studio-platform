"""Deterministic quality gate for test-case-designer output.

The rule implementation lives in the bundled skill asset so the same checks can
run in CI, in local tooling and at platform runtime.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any


def _load_validator(path: Path):
    spec = importlib.util.spec_from_file_location("testcase_designer_validator", path)
    if not spec or not spec.loader:
        raise RuntimeError("质量门禁脚本无法加载")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(skill: Any, output: dict[str, Any]) -> dict[str, Any]:
    path = skill.asset_path("scripts/validate_cases.py")
    validator = _load_validator(path)
    report = validator.validate({
        "feature": output.get("feature") or "",
        "sourceLevel": output.get("sourceLevel") or "L1",
        "cases": output.get("cases") or [],
    })
    report["gaps"] = output.get("gaps") or []
    return report
