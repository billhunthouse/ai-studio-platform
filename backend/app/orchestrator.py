"""主控 Agent 路由层（Orchestrator）。

对齐《FDE 实战训练营》清单 §二·07「Agent 工程」的混合架构：
「主控 Agent + 专业 Agent + Skills + Tools」。

设计要点（与前期对齐结论一致）：
1. 按需加载，不常驻：路由阶段只注入 Skill 的 id/name/description（极省 token），
   执行阶段才加载选中 Skill 的完整 skill_md + 规则。
2. 组合编排，不嵌套：Skill 保持原子，主控按顺序编排多个 Skill，
   前一个 Skill 的输出作为后一个的输入（声明式流水线，而非运行时递归调用）。
3. 全链路记录：每次编排调用 record_agent_run 记录到 agent_runs，保存
   选中的 Skill 序列、模型信息、人工审核状态，供质量链路追踪。

token 预算说明：路由阶段 30 个 Skill 的目录信息约 500~800 token；
执行阶段单次只加载 1~3 个选中 Skill，增量可控。
"""
from __future__ import annotations

import json
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import get_current_user
from .llm import chat_json
from .models import User
from .response import ok
from .store import store

router = APIRouter()

AGENTS_COLLECTION = "agents"
BUILTIN_SKILLS_COLLECTION = "builtin_skills"

# 主控 Agent 的稳定 id（逻辑上的编排者，不要求独立服务）
ORCHESTRATOR_AGENT_ID = "agent-orchestrator"

# 固定流水线：声明式组合规则。关键词列表为触发条件，值为按顺序编排的 Skill 序列。
# 不写进 Skill 内部，避免 Skill 之间互相引用（不嵌套）。
PIPELINES: list[tuple[list[str], list[str]]] = [
    (["生成用例", "用例生成", "设计用例", "生成测试用例"], [
        "test-scope-analysis",
        "equivalence-partitioning",
        "test-case-generation",
    ]),
    (["用例评审", "评审用例", "用例审查"], [
        "requirement-completeness",
        "acceptance-criteria-check",
        "test-case-generation",
    ]),
    (["失败诊断", "根因分析", "失败分析", "定位问题"], [
        "failure-classification",
        "bug-root-cause-analysis",
    ]),
    (["发布检查", "发布就绪", "质量门禁", "上线检查", "质量报告"], [
        "defect-risk-analysis",
        "release-readiness-check",
        "quality-report-generation",
    ]),
]


class OrchestrateRequest(BaseModel):
    task: str
    mode: str = "auto"  # auto：规则优先匹配流水线；llm：交给模型路由
    max_skills: int = 3


def _skill_catalog() -> list[dict[str, Any]]:
    """路由阶段用的 Skill 目录：只含 id/name/category/description，不加载 skill_md。"""
    skills = store.all(BUILTIN_SKILLS_COLLECTION)
    return [
        {
            "id": s.get("id"),
            "name": s.get("name"),
            "category": s.get("category"),
            "description": s.get("description"),
        }
        for s in skills
    ]


def _match_pipeline(task: str) -> list[str] | None:
    """规则优先：任一关键词命中即返回该流水线，零 token。"""
    for keywords, skills in PIPELINES:
        if any(k in task for k in keywords):
            return list(skills)
    return None


def _llm_route(task: str, catalog: list[dict[str, Any]], max_skills: int) -> list[str]:
    """LLM 路由：基于目录（id+name+description）选出匹配的 Skill 序列。"""
    system = (
        "你是 AI 测试平台的编排主控。根据任务，从给出的 Skill 目录中选出按顺序执行的 "
        "1~N 个 Skill（最多 %d 个），只输出 JSON："
        '{"skills":["skill-id"],"reason":"一句话说明"}' % max_skills
    )
    user = json.dumps(
        {"task": task, "catalog": catalog},
        ensure_ascii=False,
    )
    result = chat_json(system, user)
    skills = result.get("skills") or []
    valid_ids = {s["id"] for s in catalog}
    return [s for s in skills if s in valid_ids][:max_skills]


def _load_skill(skill_id: str) -> dict[str, Any] | None:
    return store.get(BUILTIN_SKILLS_COLLECTION, skill_id)


def _execution_brief(skill_ids: list[str]) -> list[dict[str, Any]]:
    """执行阶段：仅加载选中 Skill 的完整定义（skill_md + 规则），供专业 Agent 执行。"""
    briefs = []
    for sid in skill_ids:
        skill = _load_skill(sid)
        if not skill:
            continue
        briefs.append(
            {
                "id": skill.get("id"),
                "name": skill.get("name"),
                "category": skill.get("category"),
                "skill_md": skill.get("skill_md"),
                "rules": skill.get("rules") or [],
            }
        )
    return briefs


def _agent_for_skill(skill: dict[str, Any]) -> str | None:
    """按 Skill 找到绑定的专业 Agent（软关联：Agent.skills 含该 skill id）。"""
    agents = store.all(AGENTS_COLLECTION)
    for a in agents:
        if skill.get("id") in (a.get("skills") or []):
            return a.get("id")
    return None


def run_orchestration(task: str, max_skills: int = 3) -> dict[str, Any]:
    """编排核心（纯函数，供路由与 AI 助手工具共用）。

    返回 {routeWay, selectedSkills, plan, executionBriefs, agentRunId}（不含 ok 包装）。
    """
    task = (task or "").strip()
    if not task:
        raise HTTPException(400, "任务描述不能为空")

    catalog = _skill_catalog()

    # 1) 路由：规则优先，命中流水线零 token；否则 LLM 基于目录路由
    skill_ids = _match_pipeline(task)
    route_way = "pipeline"
    if not skill_ids:
        skill_ids = _llm_route(task, catalog, max_skills)
        route_way = "llm"

    # 2) 执行阶段：仅加载选中 Skill 的完整定义
    briefs = _execution_brief(skill_ids)

    # 3) 编排计划：每个 Skill 绑定专业 Agent
    plan = [
        {
            "skillId": brief["id"],
            "skillName": brief["name"],
            "agentId": _agent_for_skill(brief),
        }
        for brief in briefs
    ]

    # 4) 记录到 agent_runs（质量链路追踪）
    from .agent_registry import record_agent_run

    run = record_agent_run(
        agent_id=ORCHESTRATOR_AGENT_ID,
        skill_id=",".join(skill_ids) if skill_ids else None,
        tool_ids=None,
        model_info={"route_way": route_way},
        input_summary=f"编排任务：{task[:80]}",
        result_summary=f"选中 {len(skill_ids)} 个 Skill：{', '.join(skill_ids)}",
        status="planned",
        human_review_status="pending",
    )

    return {
        "status": "planned",
        "executionStarted": False,
        "routeWay": route_way,
        "selectedSkills": skill_ids,
        "plan": plan,
        "executionBriefs": briefs,
        "agentRunId": run["id"],
    }


@router.post("/orchestrate")
def orchestrate(body: OrchestrateRequest, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """主控编排入口：任务 → 路由选 Skill → 编排执行 → 记录 agent_runs。

    返回：选中的 Skill 序列、每个 Skill 的执行说明、绑定的专业 Agent、调用记录 id。
    """
    return ok(run_orchestration(body.task, body.max_skills))


@router.get("/orchestrate/catalog")
def skill_catalog(_: User = Depends(get_current_user)) -> dict[str, Any]:
    """路由阶段的 Skill 目录（仅 id/name/category/description，验证 token 预算）。"""
    return ok(_skill_catalog())
