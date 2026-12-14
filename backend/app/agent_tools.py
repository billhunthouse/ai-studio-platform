"""平台内建 Agent 工具集（地基二 §4.4）：缺陷能力的工具化暴露。

单一事实来源仍是 defect_service——本模块只做「工具定义 + 参数收敛 + 调用转发」：
- 工具声明（名称/描述/JSON Schema）供 AI 助手与外部 Agent 发现；
- 执行时校验参数并转发；写操作一律走草稿或状态机，不绕过两阶段提交。

工具命名与 TestHub 对齐：query_defects / get_defect_detail / query_defect_stats /
query_defect_trend / create_defect_draft / transition_defect / add_defect_comment。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException

from . import defect_service

Handler = Callable[[str, str, dict[str, Any]], Any]  # (project_id, operator, args) -> result


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Handler
    scope: str = "read"  # read / write
    tags: tuple[str, ...] = ()


TOOLS: dict[str, Tool] = {}


def register(tool: Tool) -> None:
    TOOLS[tool.name] = tool


def list_tools() -> list[dict[str, Any]]:
    return [
        {"name": t.name, "description": t.description, "parameters": t.parameters,
         "scope": t.scope, "tags": list(t.tags)}
        for t in TOOLS.values()
    ]


def openai_specs() -> list[dict[str, Any]]:
    """OpenAI function-calling 格式（自定义字段不传给模型）。"""
    return [
        {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
        for t in TOOLS.values()
    ]


def execute(name: str, pid: str, operator: str, args: dict[str, Any] | None = None, *, role: str | None = None) -> Any:
    tool = TOOLS.get(name)
    if not tool:
        raise HTTPException(404, f"工具不存在: {name}")
    from .auth import ROLE_ADMIN, ROLE_DEVELOPER
    if tool.scope == "write" and role not in {ROLE_ADMIN, ROLE_DEVELOPER}:
        raise HTTPException(403, "写操作工具需要开发者或管理员权限")
    if not isinstance(args, dict):
        raise HTTPException(400, "工具参数必须是对象")
    return tool.handler(pid, operator, args)


# ---------------------------------------------------------------- 参数读取
def _str(args: dict[str, Any], key: str, default: str = "") -> str:
    value = args.get(key, default)
    return str(value).strip() if value is not None else default


def _int(args: dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(args.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(lo, min(hi, value))


# ---------------------------------------------------------------- 查询类
def _query_defects(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    items = defect_service.query(
        pid,
        status=_str(args, "status") or None,
        severity=_str(args, "severity") or None,
        case_id=_str(args, "caseId") or None,
        requirement_id=_str(args, "requirementId") or None,
    )
    limit = _int(args, "limit", 20, 1, 100)
    return {"total": len(items), "returned": min(len(items), limit), "items": items[:limit]}


def _get_defect_detail(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    defect_id = _str(args, "defectId")
    if not defect_id:
        raise HTTPException(400, "缺少 defectId")
    return defect_service._must(defect_service.DEFECTS, defect_id, pid)


def _query_defect_stats(pid: str, _operator: str, _args: dict[str, Any]) -> dict[str, Any]:
    return defect_service.stats(pid)


def _query_defect_trend(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    """近 N 天按创建日期聚合：新增 / 关闭 / 未关闭累计。口径与 stats 一致，只统计正式缺陷。"""
    days = _int(args, "days", 7, 1, 90)
    today = datetime.now().date()
    buckets: dict[str, dict[str, int]] = {
        (today - timedelta(days=offset)).strftime("%Y-%m-%d"): {"created": 0, "closed": 0}
        for offset in range(days - 1, -1, -1)
    }
    open_backlog = 0
    for defect in defect_service.query(pid):
        created = _date_of(str(defect.get("createdAt") or ""))
        closed = _date_of(str(defect.get("closedAt") or ""))
        if created and created in buckets:
            buckets[created]["created"] += 1
        if closed and closed in buckets:
            buckets[closed]["closed"] += 1
        if defect.get("status") in defect_service.OPEN_STATUSES and (created is None or created <= today.strftime("%Y-%m-%d")):
            open_backlog += 1
    return {
        "days": days,
        "points": [{"date": day, **counts} for day, counts in buckets.items()],
        "openBacklog": open_backlog,
    }


def _date_of(raw: str) -> str | None:
    for fmt in ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(raw[:19], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- 写入类（不走两阶段之外的路）
def _create_defect_draft(pid: str, operator: str, args: dict[str, Any]) -> dict[str, Any]:
    title = _str(args, "title")
    if not title:
        raise HTTPException(400, "缺少 title")
    return defect_service.create_draft(
        pid,
        title=title,
        source=_str(args, "source") or "手工",
        trigger=f"AI 助手（{operator}）",
        case_id=_str(args, "caseId"),
        requirement_id=_str(args, "requirementId"),
        detail=_str(args, "detail"),
    )


def _transition_defect(pid: str, operator: str, args: dict[str, Any]) -> dict[str, Any]:
    defect_id = _str(args, "defectId")
    to = _str(args, "to")
    if not defect_id or not to:
        raise HTTPException(400, "缺少 defectId 或 to")
    return defect_service.transition(pid, defect_id, to, operator=operator, comment=_str(args, "comment"))


def _add_defect_comment(pid: str, operator: str, args: dict[str, Any]) -> dict[str, Any]:
    defect_id = _str(args, "defectId")
    text = _str(args, "text")
    if not defect_id or not text:
        raise HTTPException(400, "缺少 defectId 或 text")
    return defect_service.add_comment(pid, defect_id, author=operator, text=text)


# ---------------------------------------------------------------- 主控编排
def _orchestrate_agents(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    """把任务交给主控 Agent 编排：按需加载并组合专业 Skill，返回编排计划。"""
    task = _str(args, "task")
    if not task:
        raise HTTPException(400, "缺少 task")
    from . import orchestrator

    result = orchestrator.run_orchestration(task, _int(args, "maxSkills", 3, 1, 5))
    # 只回传对模型作答有用的摘要，不塞入完整 SKILL.md（省 token）
    return {
        "routeWay": result["routeWay"],
        "plan": [
            {"skillId": p["skillId"], "skillName": p["skillName"], "agentId": p["agentId"]}
            for p in result["plan"]
        ],
        "agentRunId": result["agentRunId"],
    }


# ---------------------------------------------------------------- 注册
def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}


def _search_trace(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    """trace 图检索（P2 检索出口）：命中实体 + 1 跳上下文，token 预算内紧凑输出。"""
    from . import trace_search
    from .db import SessionLocal

    query = _str(args, "query")
    if not query:
        return {"error": "query 不能为空"}
    max_tokens = _int(args, "maxTokens", 2000, 128, 8000)
    with SessionLocal() as db:
        return trace_search.search_graph(db, pid, query, max_tokens=max_tokens)


register(Tool(
    "search_trace",
    "检索需求↔接口↔表↔代码的追溯图谱（只读）：按自然语言或符号返回命中的接口/表/需求/页面，"
    "接口附带读写表、代码位置与上游需求（1 跳上下文）。"
    "生成或评审用例前先调用它拿契约与关联，断言以图谱为准，不要臆造接口与字段",
    _schema({
        "query": {"type": "string",
                  "description": "自然语言或符号关键词（如 订单、orderNo、/api/orders）"},
        "maxTokens": {"type": "integer", "minimum": 128, "maximum": 8000},
    }, ["query"]),
    _search_trace, tags=("追溯",),
))


register(Tool(
    "query_defects", "按状态/级别/用例/需求查询缺陷列表（只读）",
    _schema({
        "status": {"type": "string", "enum": ["新建", "已确认", "修复中", "待回归", "已关闭", "已拒绝"]},
        "severity": {"type": "string", "enum": defect_service.SEVERITIES},
        "caseId": {"type": "string"}, "requirementId": {"type": "string"},
        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
    }),
    _query_defects, tags=("缺陷",),
))
register(Tool(
    "get_defect_detail", "查看单个缺陷的完整信息与流转记录（只读）",
    _schema({"defectId": {"type": "string"}}, ["defectId"]),
    _get_defect_detail, tags=("缺陷",),
))
register(Tool(
    "query_defect_stats", "缺陷统计：总数/打开中/按状态/按级别/SLA 逾期/重开次数/待确认草稿",
    _schema({}),
    _query_defect_stats, tags=("缺陷",),
))
register(Tool(
    "query_defect_trend", "近 N 天缺陷趋势：每日新增与关闭数、未关闭累计",
    _schema({"days": {"type": "integer", "minimum": 1, "maximum": 90}}),
    _query_defect_trend, tags=("缺陷",),
))
register(Tool(
    "create_defect_draft", "创建缺陷草稿（两阶段提交：需人工确认后才成为正式缺陷）",
    _schema({
        "title": {"type": "string"}, "detail": {"type": "string"},
        "caseId": {"type": "string"}, "requirementId": {"type": "string"},
        "source": {"type": "string", "enum": defect_service.SOURCES},
    }, ["title"]),
    _create_defect_draft, scope="write", tags=("缺陷",),
))
register(Tool(
    "transition_defect", "流转缺陷状态（受状态机约束，非法流转会被拒绝）",
    _schema({
        "defectId": {"type": "string"},
        "to": {"type": "string", "enum": ["新建", "已确认", "修复中", "待回归", "已关闭", "已拒绝"]},
        "comment": {"type": "string"},
    }, ["defectId", "to"]),
    _transition_defect, scope="write", tags=("缺陷",),
))
register(Tool(
    "add_defect_comment", "给缺陷添加备注",
    _schema({"defectId": {"type": "string"}, "text": {"type": "string"}}, ["defectId", "text"]),
    _add_defect_comment, scope="write", tags=("缺陷",),
))
register(Tool(
    "orchestrate_agents", "把测试任务交给主控 Agent 编排，按需加载并组合专业 Skill（返回编排计划：选中的 Skill 序列与对应专业 Agent）",
    _schema({
        "task": {"type": "string", "description": "要编排的测试任务描述"},
        "maxSkills": {"type": "integer", "minimum": 1, "maximum": 5},
    }, ["task"]),
    _orchestrate_agents, tags=("编排",),
))


def tool_catalog_text() -> str:
    """给系统提示词用的工具目录（模型据此决定是否调用）。"""
    lines = [f"- {t.name}（{t.scope}）：{t.description}" for t in TOOLS.values()]
    return "\n".join(lines)