"""通用 ReAct 自主循环运行时。

对齐《FDE 实战训练营》§二·07「Agent 工程」的落地目标：
真正实现「思考（Thought）→ 行动（Action：调用工具）→ 观察（Observation）→ 再思考」
的自主闭环，而不是固定顺序地裸调 LLM。

与前期的差异（补齐完整 ReAct）：
- 前期：需求评审是「固定序列」——4 个维度顺序/并发地各调一次 LLM，Skill 规则由引擎/AI 分派；
  对话里的工具循环（routers/ai.py）是缺陷工具专用的内联实现，未抽象。
- 现在：本模块提供一个**通用的、可复用的 ReAct 运行时**，让任意专业 Agent
  （需求评审、失败诊断、发布检查……）都能在运行时**自主决定**是否调用工具、调用哪些工具、
  调用几次，模型根据观察结果迭代直到产出最终答案。

设计原则：
- 纯函数、无全局状态：工具由调用方注入（callable 注册表 + OpenAI function spec），
  运行时只负责「循环 + 消息拼接 + 结果回填 + 留痕 + 降级」。
- 按需选择：模型不调工具时等价于普通对话（零额外 token）；
  调工具时每轮把工具观察回填，直到模型给出无 tool_calls 的最终答案或达到轮次上限。
- 安全：写操作默认不进自主循环（由调用方决定暴露哪些工具）；
  工具异常作为观察结果回传给模型，由模型解释，不让整个循环失败。
- 可追溯：每一步的工具调用（名称/参数/结果摘要）写入 trace，供留痕与人工审核。

用法示例：
    tools = review_tools.build_registry(pid)
    final, traces, usage = run_react(
        system="你是需求评审专家…",
        user="请评审这条需求…",
        tools=tools,          # ToolRegistry：name -> (spec, handler)
        max_rounds=4,
    )
"""
from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import HTTPException

from .llm import LLMError, LLMUnavailable, chat_text, chat_with_tools

# 工具 handler 签名：(args: dict) -> Any，执行结果会序列化回填给模型。
ToolHandler = Callable[[dict[str, Any]], Any]


class ToolRegistry:
    """工具注册表：名称 -> (OpenAI function spec, 本地 handler)。

    只读视角，运行时通过它拿到可调用工具的 schema 与执行入口。
    """

    def __init__(self) -> None:
        self._specs: list[dict[str, Any]] = []
        self._handlers: dict[str, ToolHandler] = {}

    def register(self, name: str, description: str, parameters: dict[str, Any], handler: ToolHandler) -> None:
        self._specs.append({
            "type": "function",
            "function": {"name": name, "description": description, "parameters": parameters},
        })
        self._handlers[name] = handler

    @property
    def specs(self) -> list[dict[str, Any]]:
        return self._specs

    @property
    def names(self) -> list[str]:
        return list(self._handlers.keys())

    def execute(self, name: str, args: dict[str, Any]) -> Any:
        handler = self._handlers.get(name)
        if handler is None:
            raise HTTPException(404, f"工具不存在: {name}")
        return handler(args or {})

    def catalog_text(self) -> str:
        lines = []
        for spec in self._specs:
            fn = spec["function"]
            lines.append(f"- {fn['name']}：{fn['description']}")
        return "\n".join(lines)

    def __bool__(self) -> bool:
        return bool(self._handlers)


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def registry_from_agent_tools(
    pid: str,
    operator: str,
    approval_mode: bool = True,
    *,
    role: str | None = None,
) -> "ToolRegistry":
    """把平台内建工具集（agent_tools.TOOLS）适配为通用 ReAct 的 ToolRegistry。

    agent_tools 的 handler 签名为 (pid, operator, args)，这里把 pid/operator
    绑定进闭包，统一成 react_runtime 的 (args) -> Any 单参签名。

    approval_mode（批次 5）：写操作工具不直接执行，改为生成审批项并回填
    「已提交审批」的结果——AI 能提出写意图，但要人点头才落地。
    """
    from . import agent_tools, approvals

    def _enqueue(tool: "agent_tools.Tool", args: dict[str, Any]) -> dict[str, Any]:
        record = approvals.create(pid, tool.name, args, operator)
        return {
            "approvalId": record["id"],
            "status": "已提交审批",
            "note": "该写操作未执行。请告知用户到「任务与报告 → 待审批」通过后执行。",
        }

    registry = ToolRegistry()
    from .auth import ROLE_ADMIN, ROLE_DEVELOPER, ROLE_REVIEWER
    for tool in agent_tools.TOOLS.values():
        if tool.scope == "write" and role is not None and role not in {ROLE_ADMIN, ROLE_DEVELOPER}:
            continue
        if approval_mode and tool.scope == "write":
            registry.register(
                tool.name,
                f"{tool.description}（写操作：调用将转为待审批，不会立即执行）",
                tool.parameters,
                lambda args, _t=tool: _enqueue(_t, args),
            )
            continue
        registry.register(
            tool.name,
            tool.description,
            tool.parameters,
            lambda args, _t=tool: agent_tools.execute(
                _t.name, pid, operator, args, role=role or ROLE_REVIEWER
            ),
        )
    return registry


def _result_payload(output: Any, max_len: int = 4000) -> str:
    """把工具执行结果序列化为回填给模型的内容（截断防 token 爆炸）。"""
    try:
        payload = json.dumps(output, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        payload = str(output)
    return payload[:max_len]


def _summarize(name: str, output: Any, error: str | None = None) -> str:
    """trace 用的结果摘要（可读、短，兼容旧行为：成功返回 "ok"）。"""
    if error:
        return f"error: {error[:80]}"
    return "ok"


def run_react(
    system: str,
    user: str,
    tools: ToolRegistry,
    model: str | None = None,
    max_rounds: int = 4,
    max_tool_calls_per_round: int = 6,
) -> tuple[str, list[dict[str, Any]], dict[str, int]]:
    """通用 ReAct 主循环。

    :param system: 系统提示词（可含工具使用说明）
    :param user: 用户任务描述
    :param tools: ToolRegistry（空注册表 = 普通对话，不注入任何工具）
    :param model: 覆盖模型（None 用当前生效配置）
    :param max_rounds: 最多多少轮「模型→工具→观察」迭代
    :param max_tool_calls_per_round: 单轮最多并行工具调用数（防一次调太多）
    :return: (final_content, traces, usage_total)
        - final_content: 模型最终文字回答
        - traces: 每步工具调用留痕 [{name, args, result}]
        - usage_total: {prompt, completion} 累计 token
    """
    traces: list[dict[str, Any]] = []
    usage_total = {"prompt": 0, "completion": 0}

    # 无工具：等价普通对话，一次调用返回。
    if not tools:
        content, usage = chat_text(system, user, model)
        return content, traces, usage

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": system + "\n\n"
            "你可以按需调用以下工具获取信息（不要编造工具结果，拿不到就据实说明）：\n"
            + tools.catalog_text(),
        },
        {"role": "user", "content": user},
    ]

    for round_no in range(max_rounds):
        try:
            result = chat_with_tools(messages, tools.specs, model)
        except (LLMUnavailable, LLMError):
            if round_no > 0:
                raise  # 循环中途模型失败：交给上层降级
            # 首轮就失败：模型/网关可能不支持 function calling，回退普通对话。
            content, usage = chat_text(system, user, model)
            usage_total["prompt"] += usage.get("prompt", 0)
            usage_total["completion"] += usage.get("completion", 0)
            return content, traces, usage_total

        usage_total["prompt"] += result["usage"].get("prompt", 0)
        usage_total["completion"] += result["usage"].get("completion", 0)

        # 模型不再要求调工具 → 这就是最终答案。
        if not result["toolCalls"]:
            return result["content"], traces, usage_total

        messages.append(result["rawMessage"])

        # 本轮的调用数受上限约束，超出部分截断（防一次滥调）。
        calls = result["toolCalls"][:max_tool_calls_per_round]
        for call in calls:
            try:
                args = json.loads(call["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            if not isinstance(args, dict):
                args = {}
            output = None  # 异常分支不产出结果，下面按「无回引」处理
            try:
                output = tools.execute(call["name"], args)
                payload = _result_payload(output)
                summary = _summarize(call["name"], output)
            except HTTPException as exc:
                payload = json.dumps({"error": str(exc.detail)}, ensure_ascii=False)
                summary = _summarize(call["name"], None, error=str(exc.detail))
            except Exception as exc:  # noqa: BLE001 —— 工具异常回传给模型，不中断循环
                payload = json.dumps({"error": f"工具执行异常：{exc}"}, ensure_ascii=False)
                summary = _summarize(call["name"], None, error=str(exc))
            traces.append({
                "name": call["name"],
                "args": json.dumps(args, ensure_ascii=False)[:300],
                "result": summary,
                # 结构化回引：编排类工具输出 agentRunId 时透传，供消息组装确认卡等载荷
                **({"ref": {"agentRunId": output["agentRunId"]}}
                   if isinstance(output, dict) and output.get("agentRunId") else {}),
            })
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": payload})

    # 达到轮次上限：要求模型基于已有观察直接作答，不再调工具。
    messages.append({"role": "user", "content": "请基于以上工具结果直接给出最终回答，不要再调用工具。"})
    fallback = chat_with_tools(messages, [], model)
    usage_total["prompt"] += fallback["usage"].get("prompt", 0)
    usage_total["completion"] += fallback["usage"].get("completion", 0)
    return fallback["content"], traces, usage_total
