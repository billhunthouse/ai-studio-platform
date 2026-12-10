"""Registry for bundled platform skills.

Design rules:
- Skill assets are part of the repository, never a user-local WorkBuddy directory.
- Platform-scope skills are mandatory: if one is missing or invalid, startup fails.
- Quality-scope skills are optional; an invalid one is skipped with an error record.
- Every loaded skill has a deterministic content hash for version locking/audit.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

CORE_SKILL_ID = "platform.test-case-designer"
_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


class SkillUnavailable(RuntimeError):
    """Raised when a required skill is missing, invalid or disabled."""


@dataclass
class LoadedSkill:
    id: str
    name: str
    version: str
    scope: str
    kind: str
    path: Path
    manifest: dict[str, Any]
    status: str
    content_sha256: str
    schemas: dict[str, Any] = field(default_factory=dict)
    entrypoint: Any = None
    error: str = ""

    def asset_path(self, relative: str) -> Path:
        target = (self.path / relative).resolve()
        root = self.path.resolve()
        if root not in target.parents and target != root:
            raise SkillUnavailable(f"非法 Skill 资产路径: {relative}")
        if not target.is_file():
            raise SkillUnavailable(f"Skill 资产缺失: {self.id} / {relative}")
        return target


def _sha256_files(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = str(path.relative_to(root))
        digest.update(relative.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


class SkillRegistry:
    def __init__(self, backend_root: Path | None = None) -> None:
        self.backend_root = Path(backend_root or Path(__file__).resolve().parents[2]).resolve()
        self.platform_root = self.backend_root / "skills"
        self.quality_root = self.backend_root / "app" / "quality" / "skills"
        self.skills: dict[str, LoadedSkill] = {}
        self.errors: list[str] = []
        self.reload()

    def reload(self) -> None:
        self.skills = {}
        self.errors = []
        for manifest in sorted(self.platform_root.glob("*/skill.json")):
            self._load_one(manifest, default_scope="platform")
        for manifest in sorted(self.quality_root.glob("*/skill.json")):
            self._load_one(manifest, default_scope="quality")
        if CORE_SKILL_ID not in self.skills:
            raise SkillUnavailable(
                f"核心 Skill 缺失或非法: {CORE_SKILL_ID}（检查 {self.platform_root}）"
            )

    def _load_one(self, manifest_path: Path, default_scope: str) -> None:
        root = manifest_path.parent
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            scope = str(manifest.get("scope") or default_scope)
            kind = str(manifest.get("kind") or "quality")
            identifier = str(manifest.get("id") or f"{scope}.{root.name}")
            version = str(manifest.get("version") or "0.0.0")
            if not _SEMVER.match(version):
                raise ValueError(f"版本号不符合语义化规范: {version}")
            if identifier in self.skills:
                raise ValueError(f"Skill ID 重复: {identifier}")

            schemas: dict[str, Any] = {}
            if scope == "platform":
                for rel in manifest.get("requiredFiles") or []:
                    target = root / str(rel)
                    if not target.is_file():
                        raise ValueError(f"必需资产缺失: {rel}")
                for key in ("inputSchema", "outputSchema"):
                    rel = manifest.get(key)
                    if not rel:
                        continue
                    schema = json.loads((root / str(rel)).read_text(encoding="utf-8"))
                    Draft202012Validator.check_schema(schema)
                    schemas[key] = schema
                entrypoint = self._load_entrypoint(str(manifest.get("entrypoint") or ""))
            else:
                entrypoint = None

            skill = LoadedSkill(
                id=identifier,
                name=str(manifest.get("name") or root.name),
                version=version,
                scope=scope,
                kind=kind,
                path=root,
                manifest=manifest,
                status=str(manifest.get("status") or "active"),
                content_sha256=_sha256_files(root),
                schemas=schemas,
                entrypoint=entrypoint,
            )
            self.skills[identifier] = skill
        except Exception as exc:  # noqa: BLE001 - 加载失败必须变成可诊断记录
            message = f"Skill 加载失败 {manifest_path}: {exc}"
            self.errors.append(message)
            if default_scope == "platform":
                raise SkillUnavailable(message) from exc

    def _load_entrypoint(self, target: str):
        if not target or ":" not in target:
            raise ValueError("manifest.entrypoint 缺失或格式错误（应为 module:Class）")
        module_name, class_name = target.split(":", 1)
        module = importlib.import_module(module_name)
        obj = getattr(module, class_name, None)
        if obj is None:
            raise ValueError(f"entrypoint 不存在: {target}")
        return obj

    def get(self, skill_id: str = CORE_SKILL_ID, status: str = "active") -> LoadedSkill:
        skill = self.skills.get(skill_id)
        if skill is None or skill.status != status or not skill.entrypoint:
            raise SkillUnavailable(f"Skill 不可用: {skill_id}")
        return skill

    def list(self, scope: str | None = None) -> list[dict[str, Any]]:
        return [
            {
                "id": s.id,
                "name": s.name,
                "version": s.version,
                "scope": s.scope,
                "kind": s.kind,
                "status": s.status,
                "contentSha256": s.content_sha256,
            }
            for s in self.skills.values()
            if scope is None or s.scope == scope
        ]

    def health(self) -> dict[str, Any]:
        return {
            "ready": CORE_SKILL_ID in self.skills,
            "skills": self.list(),
            "errors": list(self.errors),
        }


registry = SkillRegistry()
