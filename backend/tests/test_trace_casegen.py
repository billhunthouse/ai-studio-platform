"""trace_search 接入 AI 用例生成（P2 收尾）验收：

- _generate_cases_impl 把图谱上下文注入生成 prompt（可用 trace=False 关闭）；
- search_trace agent 工具注册并可执行（AI 助手 ReAct 链路）。
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.db import SessionLocal
from app.models import Project
from app.trace_models import TraceApi, TraceCodeArtifact, TraceRelation

PID = "P-CASEGEN"


@pytest.fixture()
def seeded():
    with SessionLocal() as db:
        db.merge(Project(id=PID, name="生成注入验收"))
        db.merge(TraceApi(
            id="api:GET:/api/orders", project_id=PID, method="GET", path="/api/orders",
            summary="分页查询订单", service="order-service", status="active",
            source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(
            id="OrderController#page", project_id=PID, repo="r", service="order-service",
            api_id="api:GET:/api/orders", file_path="src/order/OrderController.java",
            entry_point="OrderController#page", status="active"))
        db.merge(TraceRelation(
            id=str(uuid.uuid4()), project_id=PID, src_type="api",
            src_id="api:GET:/api/orders", rel_type="EXPOSED_BY",
            dst_type="code_artifact", dst_id="OrderController#page",
            source="CODE_SCAN", confidence=95, status="confirmed", note=""))
        db.commit()
    yield
    with SessionLocal() as db:
        for stmt in (
            text("DELETE FROM trace_relations WHERE project_id=:p"),
            text("DELETE FROM trace_code_artifacts WHERE project_id=:p"),
            text("DELETE FROM trace_apis WHERE project_id=:p"),
            text("DELETE FROM projects WHERE id=:p"),
        ):
            db.execute(stmt, {"p": PID})
        db.commit()


def _gen_body(**kw) -> object:
    from app.schemas import GenerateCasesRequest
    return GenerateCasesRequest(source="订单", engine="internal",
                                strategies=["正向流程"], **kw)


def test_generate_injects_trace_context(seeded, monkeypatch) -> None:
    from app.routers import testing as testing_router

    captured: dict[str, str] = {}

    def _fake_local(*, title, module_hint, strategies, prd_doc, context):
        captured["context"] = context
        return [{"title": "订单-正常流程", "type": "正向流程", "priority": "P1",
                 "precondition": "", "steps": ["调用接口"], "expected": "成功"}]

    monkeypatch.setattr(testing_router, "local_generate", _fake_local)
    with SessionLocal() as db:
        testing_router._generate_cases_impl(_gen_body(), PID, "tester", db)
    ctx = captured["context"]
    assert "追溯图谱" in ctx and "/api/orders" in ctx
    assert "OrderController.java" in ctx          # 1 跳代码位置一并注入


def test_generate_trace_disabled(seeded, monkeypatch) -> None:
    from app.routers import testing as testing_router

    captured: dict[str, str] = {}

    def _fake_local(*, title, module_hint, strategies, prd_doc, context):
        captured["context"] = context
        return [{"title": "订单-正常流程", "type": "正向流程", "priority": "P1",
                 "precondition": "", "steps": ["调用接口"], "expected": "成功"}]

    monkeypatch.setattr(testing_router, "local_generate", _fake_local)
    with SessionLocal() as db:
        testing_router._generate_cases_impl(_gen_body(trace=False), PID, "tester", db)
    assert "追溯图谱" not in captured["context"]


def test_search_trace_tool_registered_and_executable(seeded) -> None:
    from app import agent_tools

    assert "search_trace" in agent_tools.TOOLS
    result = agent_tools.execute("search_trace", PID, "tester",
                                 {"query": "订单", "maxTokens": 2000})
    assert result["hitCount"] > 0
    assert "/api/orders" in result["text"]
    # 空 query 返回错误而不是抛异常（工具异常回传模型的约定）
    assert "error" in agent_tools.execute("search_trace", PID, "tester", {"query": " "})
