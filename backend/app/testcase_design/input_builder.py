"""Build canonical skill input; delegates normalization to the bundled asset."""

from __future__ import annotations

import importlib.util
from typing import Any


def build(skill: Any, requirement: dict[str, Any], analysis: dict[str, Any] | None,
          existing_cases: list[dict[str, Any]] | None, project_id: str) -> dict[str, Any]:
    path = skill.asset_path("scripts/build_input.py")
    spec = importlib.util.spec_from_file_location("testcase_designer_build_input", path)
    if not spec or not spec.loader:
        raise RuntimeError("输入构建脚本无法加载")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build_input(requirement, analysis, existing_cases, project_id)
