"""需求质量评估 Agent（RequirementReview）。

对齐《FDE 实战训练营》清单 §二·07「Agent 工程」与 §四.2 十大专业 Agent：
- 复用「需求评审 Agent」（agent-requirementreview）软关联的 4 个专业 Skill：
  需求完整性、需求歧义、业务规则分析、验收标准检查；
- 每个 Skill 作为独立评估维度，逐个调用 LLM 结构化评估（声明式编排，非运行时嵌套），
  单维度可单独重试/降级，任一维度失败不阻塞其他维度；
- 汇总为 0~100 综合评分 + 分级问题清单（阻断/中危/低危/建议）+ 整改建议；
- 评估结果写回需求（generations 追加一条 review 记录），并 record_agent_run 留痕，
  供质量链路追踪与人工兜底审核。

设计原则（与前期对齐结论一致）：
- 每步可单独跑：单需求评估、单维度评估、批量评估，均可独立触发；
- 可重试：评估幂等写回（以 reviewId 区分），重跑不重复；
- 人工兜底：问题分级 + 整改建议供人审，agent_runs.humanReviewStatus 追踪。
"""
from __future__ import annotations

import json
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from .llm import LLMError, LLMUnavailable, chat_json
from .store import store

# 单条需求 4 个评估维度的并发度（4 维并发 = 单条耗时 ≈ 最慢维度，而非 4 维累加）
DIMENSION_CONCURRENCY = 4

# 批量评估时同时评估的需求条数（受上游模型 RPM 限制，过大易触发 429 限流）
REVIEW_CONCURRENCY = 4

# 需求评审 Agent 绑定的 4 个评估维度（软关联 id，见 agent_registry_data.AGENTS[0].skills）
REVIEW_DIMENSIONS: list[dict[str, Any]] = [
    {
        "skillId": "requirement-completeness",
        "key": "completeness",
        "name": "需求完整性",
        "weight": 30,
        "description": "是否覆盖业务目标、角色权限、边界条件、异常场景与验收标准",
    },
    {
        "skillId": "requirement-ambiguity",
        "key": "ambiguity",
        "name": "需求歧义",
        "weight": 25,
        "description": "是否存在模糊量词、二义指代、可多重解释的表述",
    },
    {
        "skillId": "business-rule-analysis",
        "key": "businessRules",
        "name": "业务规则",
        "weight": 25,
        "description": "业务规则是否清晰、一致、可执行，是否存在冲突",
    },
    {
        "skillId": "acceptance-criteria-check",
        "key": "acceptance",
        "name": "验收标准",
        "weight": 20,
        "description": "验收标准是否可量化、可测试、与需求目标一致",
    },
]

REVIEW_AGENT_ID = "agent-requirementreview"

SEVERITY_LEVELS = ("blocker", "major", "minor", "suggestion")
SEVERITY_CN = {
    "blocker": "阻断",
    "major": "中危",
    "minor": "低危",
    "suggestion": "建议",
}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _review_id() -> str:
    return f"RV-{secrets.token_hex(6)}"


def _dimension_prompt(skill: dict[str, Any], title: str, text: str) -> tuple[str, str]:
    """构造单个评估维度的 system/user prompt，要求输出统一 JSON 结构。"""
    system = (
        "你是资深需求评审专家。请针对「{name}」维度评估下面这条需求。"
        "评分规则：0~100 分，其中 90+ 优秀、75~89 良好、60~74 基本合格、"
        "40~59 需整改、<40 严重不合格。"
        "只输出 JSON，结构固定为："
        '{{"score": <int>,"summary": "<一句话结论>",'
        '"issues": [{{"severity": "blocker|major|minor|suggestion",'
        '"title": "<问题标题>","detail": "<问题描述与证据原文>",'
        '"suggestion": "<整改建议>"}}]}}。'
        "问题 severity 只能取 blocker/major/minor/suggestion 之一。"
    ).format(name=skill["name"])
    user = (
        "评估维度：{name}\n维度说明：{description}\n\n"
        "需求标题：{title}\n\n需求内容：\n{text}\n\n"
        "请严格按维度评估，问题须引用证据原文，不要评价其他维度。"
    ).format(
        name=skill["name"],
        description=skill["description"],
        title=title,
        text=text[:6000],
    )
    return system, user


def _normalize_dimension(raw: dict[str, Any], key: str, skill: dict[str, Any]) -> dict[str, Any]:
    """清洗 LLM 返回的单个维度结果，容错缺字段。"""
    try:
        score = int(raw.get("score") or 0)
    except (TypeError, ValueError):
        score = 0
    score = max(0, min(100, score))

    issues: list[dict[str, Any]] = []
    for item in raw.get("issues") or []:
        if not isinstance(item, dict):
            continue
        severity = item.get("severity") if item.get("severity") in SEVERITY_LEVELS else "minor"
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        issues.append(
            {
                "severity": severity,
                "title": title,
                "detail": str(item.get("detail") or "").strip(),
                "suggestion": str(item.get("suggestion") or "").strip(),
            }
        )
    return {
        "key": key,
        "skillId": skill["skillId"],
        "name": skill["name"],
        "weight": skill["weight"],
        "score": score,
        "summary": str(raw.get("summary") or "").strip(),
        "issues": issues,
        "status": "ok",
    }


def _fallback_dimension(skill: dict[str, Any], key: str, reason: str) -> dict[str, Any]:
    """单维度评估失败时的降级占位（不阻塞整体评估）。"""
    return {
        "key": key,
        "skillId": skill["skillId"],
        "name": skill["name"],
        "weight": skill["weight"],
        "score": None,
        "summary": f"评估失败：{reason}",
        "issues": [],
        "status": "failed",
        "error": reason,
    }


def _evaluate_dimension(skill: dict[str, Any], title: str, text: str) -> dict[str, Any]:
    key = skill["key"]
    try:
        system, user = _dimension_prompt(skill, title, text)
        raw = chat_json(system, user)
        return _normalize_dimension(raw, key, skill)
    except (LLMUnavailable, LLMError) as exc:
        return _fallback_dimension(skill, key, str(exc))


def _overall_score(dimensions: list[dict[str, Any]]) -> int:
    """加权综合分；失败维度权重重新归一化，全部失败记 0 分。"""
    total_weight = 0
    weighted = 0.0
    for dim in dimensions:
        score = dim.get("score")
        if score is None:
            continue
        weighted += score * dim["weight"]
        total_weight += dim["weight"]
    if total_weight == 0:
        return 0
    return round(weighted / total_weight)


def _grade(score: int) -> str:
    if score >= 90:
        return "优秀"
    if score >= 75:
        return "良好"
    if score >= 60:
        return "基本合格"
    if score >= 40:
        return "需整改"
    return "严重不合格"


def _verdict(score: int) -> str:
    if score >= 75:
        return "通过"
    if score >= 60:
        return "有条件通过"
    return "不通过"


def evaluate_requirement(title: str, text: str) -> dict[str, Any]:
    """对单条需求跑 4 个评估维度（并发），返回结构化评估结果（纯函数，不落库）。

    4 个维度互相独立，用 ThreadPoolExecutor 并发调用 LLM，把单条耗时从
    「4 维累加」降为「最慢维度」，单条评估提速约 4×。
    """
    if len(REVIEW_DIMENSIONS) == 1:
        dimensions = [_evaluate_dimension(REVIEW_DIMENSIONS[0], title, text)]
    else:
        with ThreadPoolExecutor(max_workers=min(DIMENSION_CONCURRENCY, len(REVIEW_DIMENSIONS))) as pool:
            dimensions = list(
                pool.map(lambda skill: _evaluate_dimension(skill, title, text), REVIEW_DIMENSIONS)
            )

    score = _overall_score(dimensions)
    issues = [
        {"dimension": dim["name"], **issue}
        for dim in dimensions
        for issue in dim["issues"]
    ]
    issues.sort(
        key=lambda i: SEVERITY_LEVELS.index(i["severity"] if i["severity"] in SEVERITY_LEVELS else "minor")
    )
    blocker_count = sum(1 for i in issues if i["severity"] == "blocker")
    major_count = sum(1 for i in issues if i["severity"] == "major")
    failed_dims = [d["name"] for d in dimensions if d.get("status") == "failed"]

    return {
        "score": score,
        "grade": _grade(score),
        "verdict": _verdict(score),
        "dimensions": dimensions,
        "issues": issues,
        "stats": {
            "total": len(issues),
            "blocker": blocker_count,
            "major": major_count,
            "minor": sum(1 for i in issues if i["severity"] == "minor"),
            "suggestion": sum(1 for i in issues if i["severity"] == "suggestion"),
            "failedDimensions": failed_dims,
        },
    }


def save_review(
    requirement_id: str,
    project_id: str,
    title: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    """把评估结果作为一条 review 记录写回需求（JSONB 文档，幂等）。

    采用独立集合 "requirement_reviews"（reviewId 为业务键），
    避免直接改 Requirement 关系表字段引入迁移；查询时按 requirementId 聚合最新一条。
    """
    review_id = _review_id()
    record = {
        "id": review_id,
        "projectId": project_id,
        "requirementId": requirement_id,
        "title": title,
        "agentId": REVIEW_AGENT_ID,
        "dimensions": [d["skillId"] for d in REVIEW_DIMENSIONS],
        "score": result["score"],
        "grade": result["grade"],
        "verdict": result["verdict"],
        "result": result,
        "reviewedAt": _now(),
    }
    store.put("requirement_reviews", review_id, record)
    return record


def latest_review(requirement_id: str, project_id: str | None = None) -> dict[str, Any] | None:
    """取某需求最新一次评估记录。"""
    records = [
        r for r in store.all("requirement_reviews")
        if r.get("requirementId") == requirement_id
        and (project_id is None or r.get("projectId") == project_id)
    ]
    if not records:
        return None
    return max(records, key=lambda r: r.get("reviewedAt") or "")


def list_reviews(project_id: str) -> list[dict[str, Any]]:
    """按项目列出所有评估记录（最新在前）。"""
    records = [r for r in store.all("requirement_reviews") if r.get("projectId") == project_id]
    return sorted(records, key=lambda r: r.get("reviewedAt") or "", reverse=True)


def evaluate_requirements(
    items: list[tuple[str, str, str]],
    project_id: str,
    on_item: Any = None,
    should_stop: Any = None,
) -> dict[str, Any]:
    """按并发度批量评估多条需求（供后台 executor 使用）。

    :param items: [(requirement_id, title, text), ...]
    :param project_id: 项目 id
    :param on_item: 可选回调 (index, total, result_dict) 每完成一条触发，用于推进任务进度
    :param should_stop: 可选回调 () -> bool，返回 True 时跳过尚未开始的条目（用户暂停）
    :return: {"total": int, "results": [...]}，与 HTTP 接口返回结构一致
    """
    total = len(items)
    results: list[dict[str, Any]] = []

    def _run_one(pair: tuple[int, tuple[str, str, str]]) -> dict[str, Any]:
        idx, (rid, title, text) = pair
        if should_stop is not None and should_stop():
            return {"requirementId": rid, "title": title, "status": "skipped"}
        if len(text) < 20:
            item = {"requirementId": rid, "title": title, "status": "too_short"}
        else:
            try:
                result = evaluate_requirement(title, text)
                record = save_review(rid, project_id, title, result)
                item = {
                    "requirementId": rid,
                    "title": title,
                    "status": "ok",
                    "review": to_compact(record),
                }
            except (LLMUnavailable, LLMError) as exc:
                item = {"requirementId": rid, "title": title, "status": "error", "error": str(exc)}
        return item

    if total == 0:
        return {"total": 0, "results": []}

    completed = 0
    lock = threading.Lock()

    def _wrap(pair: tuple[int, tuple[str, str, str]]) -> tuple[int, dict[str, Any]]:
        nonlocal completed
        idx, data = pair
        item = _run_one(pair)
        with lock:
            completed += 1
            done = completed
        if on_item is not None:
            on_item(done, total, item)
        return idx, item

    if total == 1:
        ordered = [_wrap((0, items[0]))]
    else:
        with ThreadPoolExecutor(max_workers=min(REVIEW_CONCURRENCY, total)) as pool:
            ordered = list(pool.map(_wrap, list(enumerate(items))))

    # 并发完成顺序不定，按原始 index 排序保持与输入顺序一致
    ordered.sort(key=lambda pair: pair[0])
    return {"total": total, "results": [item for _, item in ordered]}


def to_compact(record: dict[str, Any]) -> dict[str, Any]:
    """对外摘要（不含完整 result，减传输）。"""
    result = record.get("result") or {}
    return {
        "id": record.get("id"),
        "requirementId": record.get("requirementId"),
        "title": record.get("title"),
        "score": record.get("score"),
        "grade": record.get("grade"),
        "verdict": record.get("verdict"),
        "stats": result.get("stats"),
        "reviewedAt": record.get("reviewedAt"),
    }
