from __future__ import annotations

import pytest

from app.skills.registry import CORE_SKILL_ID, SkillRegistry, SkillUnavailable, registry


def test_core_skill_is_loaded_from_repository():
    health = registry.health()
    assert health["ready"] is True
    assert CORE_SKILL_ID in [item["id"] for item in health["skills"]]
    core = registry.get(CORE_SKILL_ID)
    assert core.scope == "platform"
    assert core.status == "active"
    assert len(core.content_sha256) == 64
    assert core.asset_path("SKILL.md").is_file()


def test_quality_skills_are_discoverable_without_entrypoints():
    quality = registry.list(scope="quality")
    assert quality, "expected bundled quality skills"
    assert all(item["scope"] == "quality" for item in quality)


def test_missing_core_skill_fails_closed(tmp_path):
    with pytest.raises(SkillUnavailable, match="核心 Skill 缺失"):
        SkillRegistry(tmp_path)
