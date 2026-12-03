"""Skill Hub（技能市场）API：元模型、生命周期、版本治理、权限、检索、反馈。

生命周期：上传(草稿) → 安全扫描卡点 → 上架 → 检索订阅 → 软/硬下架。
版本治理：多版本共存、beta/stable/archived 标记、回滚。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import external_market, linkage_ops, security_scanner, skillmd
from ..auth import ROLE_ADMIN, ROLE_DEVELOPER, get_current_user, require_roles
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/hub/skills")

SKILLS = "hubSkills"
VERSIONS = "skillVersions"
SUBS = "skillSubs"
FEEDBACK = "skillFeedback"

CATEGORIES = {"spec": "规范类", "executor": "执行类", "tool": "工具类", "assertion": "断言类", "case_gen": "用例生成类"}
L_LEVELS = ("L1", "L2", "L3")


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _must(skill_id: str) -> dict[str, Any]:
    skill = store.get(SKILLS, skill_id)
    if not skill:
        raise HTTPException(404, "Skill 不存在")
    return skill


def _versions_of(skill_id: str) -> list[dict[str, Any]]:
    return [v for v in store.all(VERSIONS) if v.get("skillId") == skill_id]


def _refresh_rating(skill_id: str) -> None:
    skill = store.get(SKILLS, skill_id)
    if not skill:
        return
    marks = [f for f in store.all(FEEDBACK) if f.get("targetId") == skill_id and f.get("rating")]
    skill["rating"] = round(sum(f["rating"] for f in marks) / len(marks), 1) if marks else 0
    store.put(SKILLS, skill_id, skill)


class SkillCreate(BaseModel):
    name: str
    description: str = ""
    category: str = Field(default="executor")
    tags: list[str] = []
    lLevel: str = "L1"
    visibility: str = "team"
    content: str = ""                # Skill 包文本内容（prompt/脚本/规则定义）
    rules: list[dict[str, Any]] = []  # 规范类专属
    specDoc: str = ""                 # 规范类专属：规范文档


class VersionCreate(BaseModel):
    version: str
    content: str = ""
    rules: list[dict[str, Any]] = []
    changelog: str = ""


def _make_version(skill: dict[str, Any], body: VersionCreate, tag: str, user: User) -> dict[str, Any]:
    # 卡点：发布即触发 AI 安全扫描
    report = security_scanner.run_scan(
        "skill_package",
        {"id": skill["id"], "name": skill["name"], "version": body.version},
        body.content, {"category": skill.get("category"), "rules": body.rules}, actor=user.name,
    )
    version = {
        "id": f"SV-{secrets.token_hex(5)}",
        "skillId": skill["id"],
        "version": body.version,
        "tag": tag,
        "content": body.content,
        "rules": body.rules,
        "changelog": body.changelog,
        "scanReportId": report["id"],
        "scanVerdict": report["verdict"],
        "publishedBy": user.name,
        "publishedAt": _now(),
    }
    store.put(VERSIONS, version["id"], version)
    skill["riskLevel"] = "high" if report["summary"]["critical"] else ("medium" if report["summary"]["major"] else "low")
    skill["scanStatus"] = {"passed": "passed", "blocked": "failed", "exempted": "exempted"}[report["verdict"]]
    return version


@router.post("")
def create_skill(body: SkillCreate, user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    if body.category not in CATEGORIES:
        raise HTTPException(400, f"非法分类，可选：{'/'.join(CATEGORIES)}")
    if body.lLevel not in L_LEVELS:
        raise HTTPException(400, "lLevel 必须是 L1/L2/L3")
    if body.category == "spec" and not (body.rules or body.content):
        raise HTTPException(400, "规范类 Skill 必须提供 rules 规则定义或规范内容")
    skill = {
        "id": f"SK-{secrets.token_hex(5)}",
        "name": body.name,
        "description": body.description,
        "category": body.category,
        "categoryLabel": CATEGORIES[body.category],
        "tags": body.tags,
        "lLevel": body.lLevel,
        "visibility": body.visibility,
        "ownerName": user.name,
        "currentVersion": "0.1.0",
        "riskLevel": "low",
        "scanStatus": "pending",
        "onlineStatus": "draft",
        "rating": 0,
        "subscribeCount": 0,
        "invokeCount": 0,
        "specDoc": body.specDoc,
        "createdAt": _now(),
        "updatedAt": _now(),
    }
    store.put(SKILLS, skill["id"], skill)
    version = _make_version(skill, VersionCreate(version="0.1.0", content=body.content, rules=body.rules,
                                                 changelog="初始版本"), "beta", user)
    store.put(SKILLS, skill["id"], skill)
    return ok({**skill, "firstVersion": version})


@router.get("")
def list_skills(category: str = "", lLevel: str = "", risk: str = "", minRating: float = 0,
                keyword: str = "", tag: str = "", online: str = "",
                _: User = Depends(get_current_user)) -> dict[str, Any]:
    items = list(reversed(store.all(SKILLS)))
    if category:
        items = [s for s in items if s.get("category") == category]
    if lLevel:
        items = [s for s in items if s.get("lLevel") == lLevel]
    if risk:
        items = [s for s in items if s.get("riskLevel") == risk]
    if minRating:
        items = [s for s in items if s.get("rating", 0) >= minRating]
    if tag:
        items = [s for s in items if tag in s.get("tags", [])]
    if online:
        items = [s for s in items if s.get("onlineStatus") == online]
    if keyword:
        items = [s for s in items if keyword in s.get("name", "") or keyword in s.get("description", "")]
    return ok(items)


@router.get("/{skill_id}")
def skill_detail(skill_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    skill = _must(skill_id)
    versions = _versions_of(skill_id)
    reports = security_scanner.reports_for(f"skill_package:{skill_id}")
    feedback = [f for f in reversed(store.all(FEEDBACK)) if f.get("targetId") == skill_id]
    return ok({**skill, "versions": versions, "scanReports": reports, "feedback": feedback})


@router.post("/{skill_id}/versions")
def publish_version(skill_id: str, body: VersionCreate,
                    user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    skill = _must(skill_id)
    if any(v["version"] == body.version for v in _versions_of(skill_id)):
        raise HTTPException(400, f"版本 {body.version} 已存在")
    version = _make_version(skill, body, "beta", user)
    skill["updatedAt"] = _now()
    store.put(SKILLS, skill_id, skill)
    return ok(version)


@router.post("/{skill_id}/versions/{version}/tag")
def tag_version(skill_id: str, version: str, body: dict[str, str],
                _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    skill = _must(skill_id)
    tag_value = body.get("tag", "")
    if tag_value not in ("beta", "stable", "archived"):
        raise HTTPException(400, "tag 必须是 beta/stable/archived")
    target = next((v for v in _versions_of(skill_id) if v["version"] == version), None)
    if not target:
        raise HTTPException(404, "版本不存在")
    if tag_value == "stable" and target.get("scanVerdict") == "blocked":
        raise HTTPException(400, "该版本安全扫描存在未豁免高危漏洞，禁止标记 stable")
    target["tag"] = tag_value
    store.put(VERSIONS, target["id"], target)
    if tag_value == "stable":
        skill["currentVersion"] = version
        skill["updatedAt"] = _now()
        store.put(SKILLS, skill_id, skill)
    return ok(target)


@router.post("/{skill_id}/versions/{version}/rollback")
def rollback_version(skill_id: str, version: str,
                     _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    skill = _must(skill_id)
    target = next((v for v in _versions_of(skill_id) if v["version"] == version and v.get("tag") == "stable"), None)
    if not target:
        raise HTTPException(404, "目标 stable 版本不存在")
    skill["currentVersion"] = version
    skill["updatedAt"] = _now()
    store.put(SKILLS, skill_id, skill)
    return ok(skill)


@router.post("/{skill_id}/online")
def online(skill_id: str, _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    skill = _must(skill_id)
    current = next((v for v in _versions_of(skill_id) if v["version"] == skill.get("currentVersion")), None)
    if not current or current.get("tag") != "stable":
        raise HTTPException(400, "上架前必须先将某个版本标记为 stable")
    if current.get("scanVerdict") == "blocked":
        raise HTTPException(400, "当前版本存在未豁免高危漏洞，禁止上架")
    # 重新上架需复扫
    if skill.get("onlineStatus") in ("soft_offline", "hard_offline"):
        report = security_scanner.run_scan("skill_package", {"id": skill_id, "name": skill["name"]},
                                           current.get("content", ""), {"category": skill.get("category")})
        if report["verdict"] == "blocked":
            raise HTTPException(400, "复扫发现高危漏洞，禁止重新上架")
        current["scanReportId"] = report["id"]
        current["scanVerdict"] = report["verdict"]
        store.put(VERSIONS, current["id"], current)
    skill["onlineStatus"] = "online"
    skill["updatedAt"] = _now()
    store.put(SKILLS, skill_id, skill)
    return ok(skill)


@router.post("/{skill_id}/offline")
def offline(skill_id: str, body: dict[str, str],
            _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    skill = _must(skill_id)
    mode = body.get("mode", "soft")
    if mode not in ("soft", "hard"):
        raise HTTPException(400, "mode 必须是 soft/hard")
    skill["onlineStatus"] = "soft_offline" if mode == "soft" else "hard_offline"
    skill["updatedAt"] = _now()
    store.put(SKILLS, skill_id, skill)
    degraded = []
    if mode == "hard":
        degraded = linkage_ops.degrade_flows_using(skill_id, skill["name"], "Skill 被硬下架")
    return ok({**skill, "degradedFlows": degraded})


@router.post("/{skill_id}/subscribe")
def subscribe(skill_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    skill = _must(skill_id)
    if skill.get("onlineStatus") != "online":
        raise HTTPException(400, "仅已上架的 Skill 可订阅")
    sub = {
        "id": f"SUB-{secrets.token_hex(5)}",
        "skillId": skill_id,
        "subscriber": user.name,
        "token": f"sk-sub-{secrets.token_hex(12)}",
        "quotaQps": 10,
        "quotaDaily": 1000,
        "createdAt": _now(),
    }
    store.put(SUBS, sub["id"], sub)
    skill["subscribeCount"] = skill.get("subscribeCount", 0) + 1
    store.put(SKILLS, skill_id, skill)
    return ok(sub)


class FeedbackCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    category: str = "suggestion"
    comment: str = ""


@router.get("/external/catalog")
def external_catalog(keyword: str = "", _: User = Depends(get_current_user)) -> dict[str, Any]:
    """外部技能市场目录（skills.sh 风格），支持关键词检索。"""
    items = external_market.catalog_for("skill", keyword)
    ids = external_market.imported_external_ids("skill")
    return ok([{**s, "imported": external_market.is_imported(s, "skill", ids)} for s in items])


@router.post("/external/import/{external_id}")
def import_external(external_id: str, user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    """从外部市场导入 Skill：安全扫描卡点通过后自动 stable + 上架。"""
    try:
        result = external_market.import_external_skill(external_id, actor=user.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok(result)


@router.get("/{skill_id}/skill.md")
def export_skill_md(skill_id: str, mode: str = "auto", _: User = Depends(get_current_user)) -> dict[str, Any]:
    """把 Skill 转换为 Anthropic SKILL.md。mode=auto|local|ai（ai 不可用时自动回退 local）。"""
    if mode not in ("auto", "local", "ai"):
        raise HTTPException(400, "mode 必须是 auto/local/ai")
    skill = _must(skill_id)
    versions = _versions_of(skill_id)
    current = next((v for v in versions if v.get("version") == skill.get("currentVersion")), None)
    if current is None and versions:
        current = versions[-1]
    return ok(skillmd.build_skill_md(skill, current, force_mode=mode))


@router.post("/{skill_id}/install")
def install_skill_to_claude(skill_id: str, mode: str = "local", _: User = Depends(get_current_user)) -> dict[str, Any]:
    """生成 SKILL.md 并安装到本机 ~/.claude/skills/<slug>/SKILL.md，供 Claude Code 直接加载。"""
    if mode not in ("auto", "local", "ai"):
        raise HTTPException(400, "mode 必须是 auto/local/ai")
    skill = _must(skill_id)
    versions = _versions_of(skill_id)
    current = next((v for v in versions if v.get("version") == skill.get("currentVersion")), None)
    if current is None and versions:
        current = versions[-1]
    doc = skillmd.build_skill_md(skill, current, force_mode=mode)
    slug = doc["filename"][:-3] if doc["filename"].endswith(".md") else doc["filename"]
    from .. import install_util
    installed = install_util.install_skill(slug, doc["content"])
    return ok({**installed, "filename": doc["filename"], "version": doc["version"]})


@router.post("/{skill_id}/feedback")
def feedback(skill_id: str, body: FeedbackCreate, user: User = Depends(get_current_user)) -> dict[str, Any]:
    _must(skill_id)
    record = {
        "id": f"FB-{secrets.token_hex(5)}",
        "targetType": "skill",
        "targetId": skill_id,
        "userName": user.name,
        "rating": body.rating,
        "category": body.category,
        "comment": body.comment,
        "status": "open",
        "createdAt": _now(),
    }
    store.put(FEEDBACK, record["id"], record)
    _refresh_rating(skill_id)
    return ok(record)
