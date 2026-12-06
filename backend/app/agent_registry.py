"""Agent / Skill 注册表：十大专业 Agent、30 个内置 Skills、Agent 调用记录。

对齐《FDE 实战训练营》推进清单 §四.2 / §四.3 / §四.4：
- agents：十大专业 Agent 注册表（软关联 skills/tools）
- builtin_skills：30 个内置专业 Skills（含 schema/rules/正反例/质量检查/版本）
- agent_runs：Agent 调用记录（保存 agent/skill 版本、模型信息、人工审核状态）

存储采用现有 JSONB 文档存储（store），不改关系表。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from .auth import get_current_user
from .models import User
from .response import ok
from .skillmd import build_skill_md
from .store import store

router = APIRouter()

AGENTS_COLLECTION = "agents"
BUILTIN_SKILLS_COLLECTION = "builtin_skills"
AGENT_RUNS_COLLECTION = "agent_runs"

SKILL_CATEGORY_LABEL = {
    "requirement": "需求分析",
    "design": "产品设计",
    "architecture": "架构设计",
    "test-analysis": "测试分析",
    "case-gen": "用例生成",
    "automation": "自动化",
    "diagnosis": "执行诊断",
    "eval": "AI 评测",
    "governance": "质量治理",
    "security-performance": "安全与性能",
}

# 内置 Skill 分类 → skillmd.py 的生成分类（决定 SKILL.md 的用途文案与工作流骨架）
_SKILLMD_CATEGORY = {
    "requirement": "spec",
    "design": "spec",
    "architecture": "spec",
    "test-analysis": "spec",
    "case-gen": "case_gen",
    "automation": "case_gen",
    "diagnosis": "spec",
    "eval": "spec",
    "governance": "spec",
}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _skill_md_for(skill: dict[str, Any]) -> str:
    """基于 skillmd.py 的生成逻辑，为内置 Skill 生成规范化 SKILL.md 文本。

    内置 Skill 已结构化（有 schema/rules/examples），此处构造兼容 skillmd 输入的
    最小结构并调用 build_skill_md；若生成失败则回退到简单模板。
    """
    prompt_lines: list[str] = [f"用途：{skill.get('description', '')}"]
    rules = skill.get("rules") or []
    if rules:
        prompt_lines.append("规则：")
        for r in rules:
            prompt_lines.append(f"- {r.get('ruleId', '')} {r.get('name', '')}")
    prompt_lines.append("输出要求：")
    prompt_lines.append("- 输出结构化结果，层次清晰、可直接复核")
    content = "\n".join(prompt_lines)

    fake_version = {"content": content, "rules": rules}
    try:
        built = build_skill_md(
            {
                "id": skill["id"],
                "name": skill["name"],
                "category": _SKILLMD_CATEGORY.get(skill.get("category"), "spec"),
            },
            fake_version,
            force_mode="local",
        )
        return built.get("content") or content
    except Exception:  # noqa: BLE001
        return content


def _ensure_builtin_agents() -> None:
    """幂等初始化十大 Agent；已存在则跳过。"""
    from . import agent_registry_data  # 延迟导入，避免循环

    if store.count(AGENTS_COLLECTION) > 0:
        return
    for item in agent_registry_data.AGENTS:
        value = dict(item)
        value.setdefault("id", f"agent-{item['code'].lower()}")
        value.setdefault("created_at", _now())
        value.setdefault("updated_at", _now())
        store.put(AGENTS_COLLECTION, value["id"], value)


def _ensure_builtin_skills() -> None:
    """幂等初始化 30 个内置 Skills；已存在则跳过。"""
    from . import agent_registry_data  # 延迟导入，避免循环

    if store.count(BUILTIN_SKILLS_COLLECTION) > 0:
        return
    for item in agent_registry_data.SKILLS:
        value = dict(item)
        value.setdefault("skill_md", _skill_md_for(item))
        value.setdefault("tests", [])
        value.setdefault("created_at", _now())
        value.setdefault("updated_at", _now())
        store.put(BUILTIN_SKILLS_COLLECTION, value["id"], value)


def ensure_builtin_registry() -> int:
    """启动时幂等初始化 Agent 与 Skills，返回新增数量。"""
    added = 0
    if store.count(AGENTS_COLLECTION) == 0:
        _ensure_builtin_agents()
        added += store.count(AGENTS_COLLECTION)
    if store.count(BUILTIN_SKILLS_COLLECTION) == 0:
        _ensure_builtin_skills()
        added += store.count(BUILTIN_SKILLS_COLLECTION)
    return added


# --------------------------------------------------------------------------
# 查询 API
# --------------------------------------------------------------------------

@router.get("/agents")
def list_agents(_: User = Depends(get_current_user)) -> dict[str, Any]:
    agents = store.all(AGENTS_COLLECTION)
    # 附带每个 Agent 绑定的 Skill 名称与 Tool 数量，便于前端展示
    for a in agents:
        a["skill_count"] = len(a.get("skills") or [])
        a["tool_count"] = len(a.get("tools") or [])
    return ok(agents)


@router.get("/agents/{agent_id}")
def get_agent(agent_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    agent = store.get(AGENTS_COLLECTION, agent_id)
    if not agent:
        raise HTTPException(404, f"Agent 不存在: {agent_id}")
    return ok(agent)


def case_design_entry():
    from .quality.engine import CATALOG, OUTPUT

    skill = CATALOG["case-suite-generation"]
    return {"id": skill["id"], "name": skill["title"], "category": "case-gen",
            "description": skill["description"], "version": skill["version"], "skill_md": skill["guide"],
            "schema": {"input": skill["schema"], "output": OUTPUT}, "tools": skill["members"],
            "quality_checks": skill["checks"],
            "examples": {"positive": [s["input"] for s in skill["examples"] if s["expected_status"] == "pass"],
                         "negative": [s["input"] for s in skill["examples"] if s["expected_status"] != "pass"]}}


@router.get("/builtin-skills")
def list_builtin_skills(category: str | None = None, _: User = Depends(get_current_user)) -> dict[str, Any]:
    suite = case_design_entry()
    skills = [item for item in store.all(BUILTIN_SKILLS_COLLECTION) if item["id"] not in suite["tools"]]
    if category in (None, "test-analysis", "case-gen"):
        skills.append({**suite, "category": category or suite["category"]})
    if category:
        skills = [s for s in skills if s.get("category") == category]
    return ok(skills)


@router.get("/builtin-skills/{skill_id}")
def get_builtin_skill(skill_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    if skill_id == "case-suite-generation":
        return ok(case_design_entry())
    skill = store.get(BUILTIN_SKILLS_COLLECTION, skill_id)
    if not skill:
        raise HTTPException(404, f"Skill 不存在: {skill_id}")
    return ok(skill)


@router.get("/agent-runs")
def list_agent_runs(
    agent_id: str | None = None,
    limit: int = 50,
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    runs = store.all(AGENT_RUNS_COLLECTION)
    if agent_id:
        runs = [r for r in runs if r.get("agentId") == agent_id]
    runs = sorted(runs, key=lambda r: r.get("startedAt") or "", reverse=True)
    return ok(runs[:limit])


def record_agent_run(
    agent_id: str,
    skill_id: str | None,
    tool_ids: list[str] | None,
    model_info: dict[str, Any] | None,
    input_summary: str,
    result_summary: str,
    status: str,
    human_review_status: str = "pending",
) -> dict[str, Any]:
    """记录一次 Agent 调用，供质量链路追踪（Agent/Skill 版本、模型、人工审核状态）。"""
    run_id = f"AR-{secrets.token_hex(6)}"
    record = {
        "id": run_id,
        "agentId": agent_id,
        "skillId": skill_id,
        "toolIds": tool_ids or [],
        "modelInfo": model_info or {},
        "inputSummary": input_summary,
        "resultSummary": result_summary,
        "status": status,
        "humanReviewStatus": human_review_status,
        "startedAt": _now(),
        "finishedAt": _now(),
    }
    store.put(AGENT_RUNS_COLLECTION, run_id, record)
    return record


def update_agent_run_review(run_id: str, review_status: str) -> dict[str, Any] | None:
    """人工确认后联动更新调用记录的审核状态（approved / rejected）。"""
    record = store.get(AGENT_RUNS_COLLECTION, run_id)
    if not record:
        return None
    record["humanReviewStatus"] = review_status
    store.put(AGENT_RUNS_COLLECTION, run_id, record)
    return record


def latest_agent_run(
    agent_id: str,
    skill_id: str | None = None,
    project_id: str | None = None,
    requirement_id: str | None = None,
) -> dict[str, Any] | None:
    """取最近一次 Agent 调用记录，用于人工确认点联动（按输入摘要中的需求 id 匹配）。"""
    runs = store.all(AGENT_RUNS_COLLECTION)
    candidates = [r for r in runs if r.get("agentId") == agent_id]
    if skill_id:
        candidates = [r for r in candidates if r.get("skillId") == skill_id]
    if requirement_id:
        candidates = [r for r in candidates if requirement_id in (r.get("inputSummary") or "")]
    candidates = sorted(candidates, key=lambda r: r.get("startedAt") or "", reverse=True)
    return candidates[0] if candidates else None
