"""Platform-level skill registry.

All bundled skills live in the repository and are available to every project.
"""

from .registry import CORE_SKILL_ID, SkillUnavailable, LoadedSkill, SkillRegistry, registry

__all__ = [
    "CORE_SKILL_ID",
    "SkillUnavailable",
    "LoadedSkill",
    "SkillRegistry",
    "registry",
]
