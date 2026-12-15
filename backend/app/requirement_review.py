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
from . import skill_executor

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

# ---------------------------------------------------------------------------
# 问题类型归一化：LLM 生成的标题措辞极不稳定（库里同一问题有十几种写法），
# 按关键词归并到稳定类型，供跨维度去重与高频统计使用。
# 规则按优先级匹配，命中第一条即返回；exclude 避免「缺失类」被误判为
# 「不可量化类」（如「验收标准缺失，需求不可测试」应归为验收标准缺失）。
# ---------------------------------------------------------------------------
ISSUE_TYPE_RULES: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("acceptance_unquantifiable", "验收标准不可量化",
     ("不可量化", "不可测试", "不可验证", "不可判定", "量化指标", "量化约束", "量化阈值", "容差", "判定口径"),
     ("缺失", "缺少", "无验收", "无任何", "没有", "整体缺失")),
    ("acceptance_missing", "验收标准缺失",
     ("验收标准", "验收条件", "验收项", "验收依据", "验收准则", "验收方式", "预期结果",
      "期望结果", "通过标准", "判定标准", "通过条件", "可验证的判定", "可判定的", "验收环境"),
     ()),
    ("role_permission", "角色与权限缺失",
     ("角色", "权限", "授权", "登录态", "越权", "账号体系"), ()),
    ("business_goal", "业务目标缺失",
     ("业务目标", "业务背景", "业务价值", "背景与目标", "目标与背景", "业务动机", "业务结果"), ()),
    ("boundary_exception", "边界与异常缺失",
     ("边界条件", "边界场景", "边界规则", "边界界定", "异常场景", "异常与边界", "异常与失败",
      "异常与降级", "异常处理", "异常流程", "异常分支", "边界与异常"), ()),
    ("business_rule", "业务规则缺失",
     ("业务规则", "规则缺失", "规则未定义", "规则不可执行", "规则完全缺失", "规则不可",
      "规则一致性", "规则清单", "规则集合"), ()),
    ("scope_range", "需求范围不清",
     ("功能范围", "需求范围", "范围边界", "范围界定", "范围缺失", "功能边界", "模块组成", "范围与"), ()),
    ("ambiguity", "歧义与术语不明",
     ("歧义", "二义", "指代不明", "术语", "含义不明", "多重解释", "表述模糊", "模糊量词",
      "解释空间", "语义不清", "指代", "存在多重"), ()),
    ("nonfunctional", "非功能需求缺失",
     ("非功能", "性能", "兼容性", "安全要求", "合规"), ()),
    ("precondition_data", "前置条件与数据缺失",
     ("前置条件", "测试数据", "数据来源", "字段定义", "数据字段", "数据模型", "数据规格",
      "数据一致性", "埋点"), ()),
    ("content_empty", "需求内容缺失",
     ("正文为空", "正文缺失", "仅有标题", "只是重复标题", "重复标题", "无实质内容",
      "只有标题", "标题即全部", "零信息", "与标题同义", "标题完全一致"), ()),
)

# 引擎规则有稳定 ruleId，优先直接映射，不受标题措辞影响
ENGINE_RULE_TYPES: dict[str, tuple[str, str]] = {
    "RC-01": ("business_goal", "业务目标缺失"),
    "RC-02": ("role_permission", "角色与权限缺失"),
    "RC-04": ("acceptance_missing", "验收标准缺失"),
    "RA-01": ("ambiguity", "歧义与术语不明"),
    "BR-02": ("business_rule", "业务规则缺失"),
}


def _severity_rank(severity: Any) -> int:
    """严重度序号，越小越严重；未知值按 minor 处理。"""
    return SEVERITY_LEVELS.index(severity if severity in SEVERITY_LEVELS else "minor")


def issue_type(issue: dict[str, Any]) -> tuple[str, str]:
    """把一条问题归一化到 (typeKey, typeName)。

    引擎规则按 ruleId 直接映射；其余按标题关键词匹配。
    无法归类时以原标题作为 type，避免误合并不同问题。
    """
    existing = str(issue.get("type") or "").strip()
    if existing:
        return existing, str(issue.get("typeName") or "").strip() or existing
    mapped = ENGINE_RULE_TYPES.get(str(issue.get("ruleId") or ""))
    if mapped:
        return mapped
    title = str(issue.get("title") or "").strip()
    for key, name, keywords, excludes in ISSUE_TYPE_RULES:
        if any(x in title for x in excludes):
            continue
        if any(k in title for k in keywords):
            return key, name
    return f"other:{title}", title


def dedupe_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """跨维度去重：同一问题类型只保留最严重的一条。

    严重度相同时保留 detail 更完整的条目（证据更充分）。每条 issue 补上
    type/typeName 字段供聚合层按类型统计；不修改输入列表，保持首次出现顺序。
    """
    best: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for issue in issues:
        key, name = issue_type(issue)
        enriched = {**issue, "type": key, "typeName": name}
        if key not in best:
            best[key] = enriched
            order.append(key)
            continue
        current = best[key]
        rank, current_rank = _severity_rank(issue.get("severity")), _severity_rank(current.get("severity"))
        if rank < current_rank or (
            rank == current_rank
            and len(str(enriched.get("detail") or "")) > len(str(current.get("detail") or ""))
        ):
            best[key] = enriched
    return [best[k] for k in order]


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


def _load_skill_rules(skill_id: str) -> list[dict[str, Any]]:
    """使用声明式 Skill 目录中的规则，避免未初始化副本被误判为零问题满分。"""
    from .agent_registry_data import SKILLS
    skill = next(item for item in SKILLS if item["id"] == skill_id)
    return skill["rules"]


def _skill_with_rules(dim: dict[str, Any]) -> dict[str, Any]:
    """把 REVIEW_DIMENSIONS 的维度定义，补上落库 Skill 的真实 rules。"""
    merged = dict(dim)
    merged["id"] = dim["skillId"]  # skill_executor 用 id 取 skillId
    merged["rules"] = _load_skill_rules(dim["skillId"])
    return merged


def _evaluate_dimension(skill: dict[str, Any], title: str, text: str) -> dict[str, Any]:
    """执行单个评估维度：走 skill_executor 真正跑 rules（engine 本地 + ai 调 LLM）。

    相比旧版「裸调 chat_json」，现在：
    - engine 规则（如业务目标/角色权限/验收标准缺失检测）本地确定性执行，零 token、带证据；
    - ai 规则才交给 LLM 语义判断；
    - 两条路径 issue 合并，任一失败不阻塞维度。
    """
    key = skill["key"]
    try:
        return skill_executor.run_skill_rules(skill, text, title)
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


def _gather_context_react(
    title: str,
    text: str,
    pid: str | None,
) -> tuple[str, list[dict[str, Any]], dict[str, int]]:
    """ReAct 自主上下文搜集阶段（可选）。

    当传入 pid 时，让需求评审 Agent 在正式评估前，用 ReAct 循环**自主决定**
    是否查阅项目知识库、相关需求、关联用例/缺陷等只读上下文（按需选择工具），
    把模型认为有价值的上下文拼回评估输入，让评审更贴合项目实际。

    - 不传 pid 或工具不可用 → 返回空上下文（等价旧行为，零额外 token）；
    - LLM 不可用/工具循环失败 → 静默降级，不影响主评估。
    """
    if not pid:
        return "", [], {"prompt": 0, "completion": 0}
    try:
        from .react_runtime import run_react
        from .review_tools import build_review_tools

        tools = build_review_tools(pid)
        system = (
            "你是需求评审的前置信息搜集助手。你的任务是判断：为了更准确地评审下面这条需求，"
            "是否需要查阅项目的知识库、相关需求、关联用例或缺陷。"
            "只有在确实能帮助评审时才调用工具，不要为了调用而调用。"
            "最终请输出一段精简的『评审补充上下文』，汇总你查到且与评审相关的关键信息；"
            "若无需补充，直接输出『无补充』。"
        )
        user = f"待评审需求标题：{title}\n\n需求正文：\n{text[:6000]}"
        context, traces, usage = run_react(system, user, tools, max_rounds=3)
        return context, traces, usage
    except Exception:  # noqa: BLE001 —— 上下文搜集是增强项，任何失败都不影响主评审
        return "", [], {"prompt": 0, "completion": 0}


def evaluate_requirement(title: str, text: str, pid: str | None = None) -> dict[str, Any]:
    """对单条需求跑 4 个评估维度（并发），返回结构化评估结果（纯函数，不落库）。

    每个维度经 skill_executor 真正执行 Skill 的 rules：
    - engine 规则（业务目标/角色权限/验收标准缺失、模糊量词等）本地确定性执行；
    - ai 规则才调 LLM 语义判断。

    传入 pid 时，会先经 ReAct 自主循环按需搜集项目上下文（知识库/相关需求/关联用例/缺陷），
    注入各维度评估，让评审更准确；不传 pid 或搜集失败则等价旧行为。

    4 个维度互相独立，用 ThreadPoolExecutor 并发执行，把单条耗时从
    「4 维累加」降为「最慢维度」，单条评估提速约 4×。

    注意：线程池 worker 不自动传播 ContextVar，这里把 current_user_id 的当前值
    显式读出后作为参数传入每个 worker，在 worker 内重新 set，避免 LLM 配置丢失。
    """
    from .llm_config import current_user_id

    _uid = current_user_id.get()

    # ReAct 自主上下文搜集（可选、降级安全）
    context, react_traces, _react_usage = _gather_context_react(title, text, pid)

    # 拼上补充上下文：维度评估时让 LLM 也看到项目背景
    eval_text = text
    if context and context.strip() and "无补充" not in context[:20]:
        eval_text = f"{text}\n\n【评审补充上下文（来自项目知识库/关联需求/用例/缺陷）】\n{context[:4000]}"

    # 加载真实 Skill（含 rules），供 skill_executor 执行
    skill_dims = [_skill_with_rules(d) for d in REVIEW_DIMENSIONS]

    def _run(skill: dict[str, Any]) -> dict[str, Any]:
        token = current_user_id.set(_uid)
        try:
            return _evaluate_dimension(skill, title, eval_text)
        finally:
            current_user_id.reset(token)

    if len(skill_dims) == 1:
        dimensions = [_evaluate_dimension(skill_dims[0], title, eval_text)]
    else:
        with ThreadPoolExecutor(max_workers=min(DIMENSION_CONCURRENCY, len(skill_dims))) as pool:
            dimensions = list(pool.map(_run, skill_dims))

    score = _overall_score(dimensions)
    raw_issues = [
        {"dimension": dim["name"], **issue}
        for dim in dimensions
        for issue in dim["issues"]
    ]
    # 同一个问题常被多个维度 + 引擎规则重复报出：按类型保留最严重的一条。
    # 各维度原始 issues 仍完整留在 dimensions 中，人工追溯不受影响。
    issues = dedupe_issues(raw_issues)
    issues.sort(key=lambda i: _severity_rank(i.get("severity")))
    blocker_count = sum(1 for i in issues if i["severity"] == "blocker")
    major_count = sum(1 for i in issues if i["severity"] == "major")
    failed_dims = [d["name"] for d in dimensions if d.get("status") == "failed"]

    return {
        "score": score,
        "grade": _grade(score),
        "verdict": _verdict(score),
        "dimensions": dimensions,
        "issues": issues,
        "rawIssueCount": len(raw_issues),
        "context": {
            "gathered": bool(context and context.strip()),
            "toolTraces": react_traces,
        },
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


def _repair_failed_dimension_scores(record: dict[str, Any]) -> dict[str, Any]:
    """修复历史记录：AI 规则未执行（status=failed）的维度必须记 0 分并重算综合分。"""
    result = record.get("result") or {}
    dimensions = result.get("dimensions") or []
    repaired: list[dict[str, Any]] = []
    changed = False
    for dim in dimensions:
        if dim.get("status") == "failed" and dim.get("score") != 0:
            dim = {**dim, "score": 0}
            changed = True
        repaired.append(dim)
    if not changed:
        return record
    score = _overall_score(repaired)
    grade = _grade(score)
    verdict = _verdict(score)
    updated = {
        **record,
        "score": score,
        "grade": grade,
        "verdict": verdict,
        "result": {**result, "dimensions": repaired, "score": score, "grade": grade, "verdict": verdict},
    }
    store.put("requirement_reviews", str(record.get("id")), updated)
    return updated


def latest_review(requirement_id: str, project_id: str | None = None) -> dict[str, Any] | None:
    """取某需求最新一次评估记录。"""
    records = [
        r for r in store.all("requirement_reviews")
        if r.get("requirementId") == requirement_id
        and (project_id is None or r.get("projectId") == project_id)
    ]
    if not records:
        return None
    return _repair_failed_dimension_scores(max(records, key=lambda r: r.get("reviewedAt") or ""))


def list_reviews(project_id: str) -> list[dict[str, Any]]:
    """按项目列出所有评估记录（最新在前）。"""
    records = [r for r in store.all("requirement_reviews") if r.get("projectId") == project_id]
    ordered = sorted(records, key=lambda r: r.get("reviewedAt") or "", reverse=True)
    return [_repair_failed_dimension_scores(record) for record in ordered]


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
                result = evaluate_requirement(title, text, pid=project_id)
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
    # 线程池 worker 不传播 ContextVar，把 current_user_id 读出后在 worker 内重设
    from .llm_config import current_user_id

    _uid = current_user_id.get()

    def _wrap(pair: tuple[int, tuple[str, str, str]]) -> tuple[int, dict[str, Any]]:
        nonlocal completed
        idx, data = pair
        token = current_user_id.set(_uid)
        try:
            item = _run_one(pair)
        finally:
            current_user_id.reset(token)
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


def review_overview(project_id: str) -> dict[str, Any]:
    """项目级质量评估概览：聚合所有需求的最新一次评估结果。

    返回结构（供前端「质量评估概览」弹窗一次性渲染，避免前端拉全量明细再聚合）：
    {
      evaluatedCount,      # 已评估需求数（取每条需求最新一次）
      avgScore,            # 综合平均分（四舍五入）
      gradeDistribution,   # {"优秀":n,"良好":n,"基本合格":n,"需整改":n,"严重不合格":n}
      verdictDistribution, # {"通过":n,"有条件通过":n,"不通过":n}
      dimensionAvg,        # [{"key","name","avgScore"}...] 四维度平均分
      issueDistribution,   # {"blocker":n,"major":n,"minor":n,"suggestion":n}
      needsFix,            # 待整改清单（score<60，按分数升序）
      topIssues,           # 高频问题 top N（跨需求聚合问题标题）
    }
    """
    records = list_reviews(project_id)

    # 每条需求只取最新一次评估（list_reviews 已最新在前，按 requirementId 去重保留第一条）
    latest_by_req: dict[str, dict[str, Any]] = {}
    for r in records:
        rid = r.get("requirementId")
        if rid and rid not in latest_by_req:
            latest_by_req[rid] = r
    latest = list(latest_by_req.values())

    evaluated = len(latest)
    scores = [r.get("score") for r in latest if isinstance(r.get("score"), int)]

    grade_dist: dict[str, int] = {}
    verdict_dist: dict[str, int] = {}
    dim_scores: dict[str, list[int]] = {}
    issue_dist: dict[str, int] = {"blocker": 0, "major": 0, "minor": 0, "suggestion": 0}
    issue_titles: dict[str, int] = {}
    issue_labels: dict[str, str] = {}
    needs_fix: list[dict[str, Any]] = []

    for r in latest:
        grade = r.get("grade") or "—"
        grade_dist[grade] = grade_dist.get(grade, 0) + 1
        verdict = r.get("verdict") or "—"
        verdict_dist[verdict] = verdict_dist.get(verdict, 0) + 1

        result = r.get("result") or {}
        for dim in result.get("dimensions") or []:
            ds = dim.get("score")
            if isinstance(ds, int):
                dim_scores.setdefault(dim.get("name") or dim.get("key") or "?", []).append(ds)

        issues = result.get("issues") or []
        # 历史评估记录没有 type 字段且存着重复 issue：聚合时也去重，
        # 老数据无需重跑（不消耗模型 token）即可正确展示。
        deduped = dedupe_issues(issues)
        for sev in ("blocker", "major", "minor", "suggestion"):
            issue_dist[sev] += sum(1 for i in deduped if i.get("severity") == sev)

        for issue in deduped:
            key = str(issue.get("type") or "").strip()
            label = str(issue.get("typeName") or "").strip()
            if not key:
                key = str(issue.get("title") or "").strip()
                label = key
            if key:
                issue_titles[key] = issue_titles.get(key, 0) + 1
                issue_labels[key] = label

        score = r.get("score")
        if isinstance(score, int) and score < 60:
            needs_fix.append({
                "requirementId": r.get("requirementId"),
                "title": r.get("title"),
                "score": score,
                "grade": r.get("grade"),
                "verdict": r.get("verdict"),
                "reviewedAt": r.get("reviewedAt"),
            })

    needs_fix.sort(key=lambda x: x["score"])

    # 四维度平均分（维度名需稳定：按 REVIEW_DIMENSIONS 顺序）
    dim_order = [d["name"] for d in REVIEW_DIMENSIONS]
    dimension_avg = []
    for name in dim_order:
        vals = dim_scores.get(name) or []
        dimension_avg.append({
            "name": name,
            "avgScore": round(sum(vals) / len(vals)) if vals else None,
            "count": len(vals),
        })

    top_issues = [
        {"title": issue_labels.get(t, t), "count": c}
        for t, c in sorted(issue_titles.items(), key=lambda kv: kv[1], reverse=True)[:8]
    ]

    return {
        "evaluatedCount": evaluated,
        "avgScore": round(sum(scores) / len(scores)) if scores else None,
        "gradeDistribution": grade_dist,
        "verdictDistribution": verdict_dist,
        "dimensionAvg": dimension_avg,
        "issueDistribution": issue_dist,
        "needsFix": needs_fix,
        "topIssues": top_issues,
    }
