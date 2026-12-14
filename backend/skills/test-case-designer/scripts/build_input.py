"""Normalize platform evidence into test-case-designer skill input.

This module is intentionally dependency-free so it can run in CI and at runtime.
"""

from __future__ import annotations

from typing import Any


def normalize_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("scenario") or item.get("name")
                if text:
                    out.append(str(text))
        return out
    return []


def build_input(
    requirement: dict[str, Any],
    analysis: dict[str, Any] | None = None,
    existing_cases: list[dict[str, Any]] | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Build the canonical skill input from a platform requirement and analysis evidence."""
    analysis = analysis or {}
    prd_sections = analysis.get("sections") or {}
    ac = normalize_list(analysis.get("ac") or prd_sections.get("acceptance"))
    rules = normalize_list(analysis.get("businessRules") or prd_sections.get("businessRules"))
    if not rules:
        rules = [str(x[0]) for x in (analysis.get("rules") or []) if x and str(x[0]).strip()]
    nfr = normalize_list(analysis.get("nfr") or prd_sections.get("nfr"))
    exceptions = normalize_list(analysis.get("exceptions") or prd_sections.get("exceptions"))
    if not exceptions:
        exceptions = [
            str(x[1]) for x in (analysis.get("negs") or [])
            if isinstance(x, (list, tuple)) and len(x) > 1 and str(x[1]).strip()
        ]
    apis = analysis.get("apis") or []

    return {
        "feature": requirement.get("title") or analysis.get("title") or "",
        "projectId": project_id or analysis.get("projectId") or "",
        "requirement": {
            "id": requirement.get("id") or analysis.get("reqId") or "",
            "title": requirement.get("title") or analysis.get("title") or "",
            "description": requirement.get("description") or "",
            "priority": requirement.get("priority") or "",
            "version": requirement.get("version") or "v1",
            "points": normalize_list(requirement.get("points")),
            "acceptance": ac,
            "businessRules": rules,
            "nfr": nfr,
            "exceptions": exceptions,
        },
        "apis": apis,
        "tables": analysis.get("tables") or [],
        "existingCases": [
            {"id": str(c.get("id") or ""), "title": str(c.get("title") or "")}
            for c in (existing_cases or [])
            if c.get("title")
        ],
        "sourceLevel": "L0" if ac or apis else "L1",
    }
