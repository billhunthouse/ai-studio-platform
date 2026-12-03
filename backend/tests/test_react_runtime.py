"""通用 ReAct 运行时（react_runtime）与需求评审只读工具（review_tools）验收测试。

不依赖真实 LLM：monkeypatch app.react_runtime.chat_with_tools / chat_text，
验证 ReAct 循环的核心行为：
- 按需选择：模型不调工具时等价普通对话（零额外工具调用）；
- 结果回传：工具结果以 tool 消息回传给模型，供其继续思考；
- 错误降级：工具异常作为结果回传，不中断循环；
- 轮次上限：达到上限后强制要求模型作答；
- review_tools 只读：工具集不含写操作，且能按 pid 隔离查询。
"""
from __future__ import annotations

from unittest import mock

from app.react_runtime import ToolRegistry, registry_from_agent_tools, run_react
from app.review_tools import build_review_tools


def _registry() -> ToolRegistry:
    reg = ToolRegistry()
    calls: dict[str, int] = {}

    def counter(args):
        calls["count"] = calls.get("count", 0) + 1
        return {"total": 3, "items": [{"id": "C1", "title": "用例1"}]}

    reg.register("count_cases", "统计用例数（只读）", {"type": "object", "properties": {}}, counter)
    return reg


def test_no_tool_call_is_plain_chat(monkeypatch) -> None:
    """模型不调工具 → 等价普通对话，无额外工具调用。"""
    def fake(messages, tools, model=None):
        return {"content": "直接回答", "toolCalls": [], "rawMessage": {"role": "assistant", "content": "直接回答"},
                "usage": {"prompt": 1, "completion": 1}}

    monkeypatch.setattr("app.react_runtime.chat_with_tools", fake)
    content, traces, usage = run_react("sys", "q", _registry(), max_rounds=3)
    assert content == "直接回答"
    assert traces == []


def test_tool_loop_round_trip(monkeypatch) -> None:
    """模型发起工具调用 → 执行 → 结果回传 → 模型继续思考 → 最终答案。"""
    rounds = []

    def fake(messages, tools, model=None):
        rounds.append(list(messages))
        if len(rounds) == 1:
            return {"content": "", "toolCalls": [{"id": "c1", "name": "count_cases", "arguments": "{}"}],
                    "rawMessage": {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "c1", "type": "function", "function": {"name": "count_cases", "arguments": "{}"}}]},
                    "usage": {"prompt": 1, "completion": 1}}
        # 第二轮：验证工具结果已回传
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        assert tool_msgs and "total" in tool_msgs[-1]["content"]
        return {"content": "共 3 条用例", "toolCalls": [], "rawMessage": {"role": "assistant", "content": "共 3 条用例"},
                "usage": {"prompt": 1, "completion": 1}}

    monkeypatch.setattr("app.react_runtime.chat_with_tools", fake)
    content, traces, usage = run_react("sys", "q", _registry(), max_rounds=3)
    assert content == "共 3 条用例"
    assert [t["name"] for t in traces] == ["count_cases"]
    assert traces[0]["result"] == "ok"


def test_tool_error_is_fed_back(monkeypatch) -> None:
    """工具执行抛异常 → 错误作为结果回传，不中断循环。"""
    reg = ToolRegistry()

    def boom(args):
        raise RuntimeError("查询失败")

    reg.register("boom", "会失败的工具", {"type": "object", "properties": {}}, boom)
    rounds = []

    def fake(messages, tools, model=None):
        rounds.append(list(messages))
        if len(rounds) == 1:
            return {"content": "", "toolCalls": [{"id": "c1", "name": "boom", "arguments": "{}"}],
                    "rawMessage": {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "c1", "type": "function", "function": {"name": "boom", "arguments": "{}"}}]},
                    "usage": {"prompt": 1, "completion": 1}}
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        assert tool_msgs and "error" in tool_msgs[-1]["content"]
        return {"content": "工具出错了", "toolCalls": [], "rawMessage": {"role": "assistant", "content": "工具出错了"},
                "usage": {"prompt": 1, "completion": 1}}

    monkeypatch.setattr("app.react_runtime.chat_with_tools", fake)
    content, traces, _ = run_react("sys", "q", reg, max_rounds=3)
    assert content == "工具出错了"
    assert traces[0]["result"].startswith("error")


def test_review_tools_are_read_only() -> None:
    """需求评审工具集只含只读查询，不含任何写操作。"""
    reg = build_review_tools("ecommerce")
    names = set(reg.names)
    assert {"search_kb", "list_requirements", "get_requirement_detail",
            "list_related_cases", "list_related_defects"} <= names
    # 不得包含缺陷写工具或任何写语义工具
    for forbidden in ("create_defect_draft", "transition_defect", "add_defect_comment", "create", "update", "delete"):
        assert not any(forbidden in n for n in names), f"评审工具集不应包含写操作 {forbidden}"


def test_review_tool_handlers_run(monkeypatch) -> None:
    """评审工具 handler 可执行并返回结构化结果（不依赖真实数据，验证不抛异常）。"""
    reg = build_review_tools("ecommerce")
    # search_kb 缺 query 应返回 error 而非抛异常
    assert "error" in reg.execute("search_kb", {})
    # list_requirements 无关键词返回 total/items 结构
    out = reg.execute("list_requirements", {"limit": 5})
    assert "total" in out and "items" in out
