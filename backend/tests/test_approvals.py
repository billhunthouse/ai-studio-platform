"""审批队列（批次 5）：写工具拦截、状态机、消费执行。"""
from __future__ import annotations


def _fresh():
    from app.store import store
    for coll in ("approvals", "defectDrafts"):
        for item in list(store.all(coll)):
            store.delete(coll, item["id"])


def _create_approval(app_client, admin_headers, tool="create_defect_draft", args=None) -> dict:
    """直接走服务层创建审批项（等价于助手拦截时的动作）。"""
    from app import approvals
    return approvals.create("ecommerce", tool, args or {"title": "审批验收缺陷", "detail": "x", "source": "API 测试"}, "AI 助手")


def test_state_machine(app_client, admin_headers) -> None:
    _fresh()
    record = _create_approval(app_client, admin_headers)
    items = app_client.get("/api/v1/approvals", headers=admin_headers).json()["data"]
    assert any(i["id"] == record["id"] and i["status"] == "待审批" for i in items)

    approved = app_client.post(f"/api/v1/approvals/{record['id']}/approve", headers=admin_headers).json()["data"]
    assert approved["status"] == "已通过"
    assert approved["reviewedBy"]

    # 已通过的项不能再次通过
    again = app_client.post(f"/api/v1/approvals/{record['id']}/approve", headers=admin_headers)
    assert again.status_code == 409


def test_reject_requires_reason(app_client, admin_headers) -> None:
    _fresh()
    record = _create_approval(app_client, admin_headers)
    bad = app_client.post(f"/api/v1/approvals/{record['id']}/reject", headers=admin_headers, json={"reason": "  "})
    assert bad.status_code == 400
    ok_resp = app_client.post(f"/api/v1/approvals/{record['id']}/reject", headers=admin_headers, json={"reason": "测试环境不需要"})
    assert ok_resp.status_code == 200
    assert ok_resp.json()["data"]["status"] == "已驳回"
    # 驳回后不可执行
    assert app_client.post(f"/api/v1/approvals/{record['id']}/execute", headers=admin_headers).status_code == 409


def test_execute_consumes_and_writes(app_client, admin_headers) -> None:
    """通过后执行：真实写入缺陷草稿，状态变已消费，不可重复消费。"""
    _fresh()
    record = _create_approval(app_client, admin_headers)
    app_client.post(f"/api/v1/approvals/{record['id']}/approve", headers=admin_headers)
    resp = app_client.post(f"/api/v1/approvals/{record['id']}/execute", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["status"] == "已消费"
    drafts = app_client.get("/api/v1/defect-drafts", headers=admin_headers).json()["data"]
    assert any(d.get("title") == "审批验收缺陷" for d in drafts)
    assert app_client.post(f"/api/v1/approvals/{record['id']}/execute", headers=admin_headers).status_code == 409


def test_write_tool_intercepted_by_registry(app_client, admin_headers) -> None:
    """ReAct 注册表：写工具调用只生成审批项，不产生实际写入。"""
    _fresh()
    from app.react_runtime import registry_from_agent_tools
    registry = registry_from_agent_tools("ecommerce", "测试者")
    result = registry.execute("create_defect_draft", {"title": "拦截验收", "detail": "x", "source": "API 测试"})
    assert result["status"] == "已提交审批"
    assert result["approvalId"]
    drafts = app_client.get("/api/v1/defect-drafts", headers=admin_headers).json()["data"]
    assert not any(d.get("title") == "拦截验收" for d in drafts), "写工具不应实际写入"
    items = app_client.get("/api/v1/approvals", headers=admin_headers).json()["data"]
    assert any(i["id"] == result["approvalId"] for i in items)


def test_read_tool_not_intercepted(app_client, admin_headers) -> None:
    from app.react_runtime import registry_from_agent_tools
    registry = registry_from_agent_tools("ecommerce", "测试者")
    result = registry.execute("query_defect_stats", {})
    assert isinstance(result, (dict, list))
    assert "approvalId" not in (result if isinstance(result, dict) else {})
