"""地基二 §4.4：缺陷 MCP 工具集与 AI 助手工具循环验收测试。"""
from __future__ import annotations

import json


EXPECTED_TOOLS = {
    "query_defects", "get_defect_detail", "query_defect_stats",
    "query_defect_trend", "create_defect_draft", "transition_defect", "add_defect_comment",
}


def _call(client, headers, name, args=None):
    return client.post(f"/api/v1/agent/tools/{name}", headers=headers, json={"args": args or {}})


def test_tool_discovery(app_client, admin_headers) -> None:
    resp = app_client.get("/api/v1/agent/tools", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    tools = resp.json()["data"]
    names = {t["name"] for t in tools}
    # 缺陷工具集是子集；代码分析工具（问代码）在 code_tools 中注册后总数会增加
    assert EXPECTED_TOOLS <= names
    assert {"search_symbol", "explain_method", "find_api", "list_untested_functions",
            "search_source", "security_findings"} <= names
    by_name = {t["name"]: t for t in tools}
    # 写工具必须显式标记，供权限校验与 UI 提示
    assert by_name["create_defect_draft"]["scope"] == "write"
    assert by_name["transition_defect"]["scope"] == "write"
    assert by_name["query_defects"]["scope"] == "read"
    # 参数 schema 是 OpenAI function-calling 兼容的 JSON Schema
    params = by_name["query_defects"]["parameters"]
    assert params["type"] == "object"
    assert "severity" in params["properties"]


def test_read_tools(app_client, admin_headers) -> None:
    defect = app_client.post("/api/v1/defects", headers=admin_headers,
                             json={"title": "工具集查询验收", "severity": "P1"}).json()["data"]

    listed = _call(app_client, admin_headers, "query_defects", {"severity": "P1", "limit": 5}).json()["data"]["result"]
    assert listed["total"] >= 1
    assert any(item["id"] == defect["id"] for item in listed["items"])
    assert all(item["severity"] == "P1" for item in listed["items"])

    detail = _call(app_client, admin_headers, "get_defect_detail", {"defectId": defect["id"]}).json()["data"]
    assert detail["result"]["title"] == "工具集查询验收"

    stats = _call(app_client, admin_headers, "query_defect_stats").json()["data"]["result"]
    assert stats["total"] >= 1
    assert "draftsPending" in stats

    trend = _call(app_client, admin_headers, "query_defect_trend", {"days": 3}).json()["data"]["result"]
    assert len(trend["points"]) == 3
    assert trend["points"][-1]["created"] >= 1

    missing = _call(app_client, admin_headers, "get_defect_detail", {"defectId": "DEF-NOPE"})
    assert missing.status_code == 404


def test_write_tool_draft_two_phase(app_client, admin_headers) -> None:
    draft = _call(app_client, admin_headers, "create_defect_draft",
                  {"title": "AI 提单验收", "detail": "登录接口 500"}).json()["data"]["result"]
    assert draft["status"] == "待确认"
    assert draft["source"] == "手工"
    assert draft["trigger"].startswith("AI 助手")

    # 草稿不进正式缺陷统计
    total_before = app_client.get("/api/v1/defects/stats", headers=admin_headers).json()["data"]["total"]
    confirmed = app_client.post(f"/api/v1/defect-drafts/{draft['id']}/confirm", headers=admin_headers,
                                json={"severity": "P2"}).json()["data"]
    total_after = app_client.get("/api/v1/defects/stats", headers=admin_headers).json()["data"]["total"]
    assert total_after == total_before + 1

    # 通过工具流转状态（状态机约束同样生效）
    ok_transition = _call(app_client, admin_headers, "transition_defect",
                          {"defectId": confirmed["id"], "to": "已确认", "comment": "工具流转"})
    assert ok_transition.status_code == 200
    illegal = _call(app_client, admin_headers, "transition_defect",
                    {"defectId": confirmed["id"], "to": "已关闭"})
    assert illegal.status_code == 400

    commented = _call(app_client, admin_headers, "add_defect_comment",
                      {"defectId": confirmed["id"], "text": "工具备注"}).json()["data"]["result"]
    assert commented["comments"][-1]["text"] == "工具备注"


def test_write_tool_requires_editor_role(app_client, admin_headers) -> None:
    """评审者可以读工具，但写工具 403。"""
    invite = app_client.post(
        "/api/v1/auth/invites",
        headers={"Authorization": admin_headers["Authorization"]},
        json={"email": "pytest-tools-reviewer@corp.com", "role": "评审者"},
    ).json()["data"]
    accepted = app_client.post("/api/v1/auth/invites/accept",
                               json={"token": invite["token"], "name": "tools reviewer", "password": "Passw0rd!"}).json()["data"]
    app_client.post("/api/v1/projects/ecommerce/members", headers=admin_headers,
                    json={"userId": accepted["user"]["id"], "role": "评审者"})
    headers = {"Authorization": f"Bearer {accepted['accessToken']}", "X-Project-Id": "ecommerce"}

    assert _call(app_client, headers, "query_defect_stats").status_code == 200
    blocked = _call(app_client, headers, "create_defect_draft", {"title": "越权提单"})
    assert blocked.status_code == 403


def test_unknown_tool(app_client, admin_headers) -> None:
    assert _call(app_client, admin_headers, "drop_database").status_code == 404


def test_chat_tool_loop(app_client, admin_headers, monkeypatch) -> None:
    """AI 助手：模型发起工具调用 → 平台执行 → 结果回传模型 → 最终回答；轨迹随消息落库。"""
    calls: list[list[dict]] = []

    def fake_chat_with_tools(messages, tools, _model=None):
        calls.append(list(messages))
        if len(calls) == 1:
            return {
                "content": "",
                "toolCalls": [{"id": "call_1", "name": "query_defect_stats", "arguments": "{}"}],
                "rawMessage": {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "call_1", "type": "function",
                     "function": {"name": "query_defect_stats", "arguments": "{}"}},
                ]},
                "usage": {"prompt": 10, "completion": 5},
            }
        # 第二轮：验证工具结果已回传
        tool_messages = [m for m in messages if m.get("role") == "tool"]
        assert tool_messages and "total" in tool_messages[-1]["content"]
        return {"content": "当前共 3 个缺陷。", "toolCalls": [], "rawMessage": {"role": "assistant", "content": "当前共 3 个缺陷。"},
                "usage": {"prompt": 12, "completion": 6}}

    monkeypatch.setattr("app.react_runtime.chat_with_tools", fake_chat_with_tools)

    created = app_client.post("/api/v1/ai/conversations", headers=admin_headers, json={}).json()["data"]
    conversation_id = created.get("id") if isinstance(created, dict) else created
    resp = app_client.post(f"/api/v1/ai/conversations/{conversation_id}/messages",
                           headers=admin_headers, json={"text": "现在有多少缺陷？"})
    assert resp.status_code == 200, resp.text
    message = resp.json()["data"]["message"]
    assert message["content"] == "当前共 3 个缺陷。"
    names = [t["name"] for t in message["toolCalls"]]
    assert "query_defect_stats" in names
    assert "knowledge.search" in names
    trace = next(t for t in message["toolCalls"] if t["name"] == "query_defect_stats")
    assert trace["result"] == "ok"


def test_chat_write_tool_is_intercepted(app_client, admin_headers, monkeypatch) -> None:
    """批次 5：对话中的写工具不再直接执行，而是转为待审批（错误反馈由只读工具用例覆盖）。"""
    rounds: list[list[dict]] = []

    def fake_chat_with_tools(messages, _tools, _model=None):
        rounds.append(list(messages))
        if len(rounds) == 1:
            return {
                "content": "", "usage": {"prompt": 1, "completion": 1},
                "toolCalls": [{"id": "c1", "name": "transition_defect",
                               "arguments": json.dumps({"defectId": "DEF-NOPE", "to": "已关闭"})}],
                "rawMessage": {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "c1", "type": "function",
                     "function": {"name": "transition_defect", "arguments": json.dumps({"defectId": "DEF-NOPE", "to": "已关闭"})}}]},
            }
        return {"content": "该缺陷不存在。", "toolCalls": [], "rawMessage": {"role": "assistant", "content": "该缺陷不存在。"},
                "usage": {"prompt": 1, "completion": 1}}

    monkeypatch.setattr("app.react_runtime.chat_with_tools", fake_chat_with_tools)
    created = app_client.post("/api/v1/ai/conversations", headers=admin_headers, json={}).json()["data"]
    conversation_id = created.get("id") if isinstance(created, dict) else created
    resp = app_client.post(f"/api/v1/ai/conversations/{conversation_id}/messages",
                           headers=admin_headers, json={"text": "关闭 DEF-NOPE"})
    assert resp.status_code == 200, resp.text
    message = resp.json()["data"]["message"]
    assert message["content"] == "该缺陷不存在。"
    trace = next(t for t in message["toolCalls"] if t["name"] == "transition_defect")
    assert trace["result"] == "ok"  # 已转为审批，不再执行真实流转
    approvals = app_client.get("/api/v1/approvals", headers=admin_headers).json()["data"]
    assert any(a["toolName"] == "transition_defect" and a["status"] == "待审批" for a in approvals)