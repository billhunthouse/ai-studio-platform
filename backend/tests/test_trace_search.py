"""trace 图 AI 检索出口（P2）验收：分词、命中、1 跳上下文、token 预算截断。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app import trace_search
from app.db import SessionLocal
from app.models import Project, Requirement
from app.trace_models import (TraceApi, TraceCodeArtifact, TraceRelation,
                              TraceTable)

PID = "P-SEARCH"


@pytest.fixture()
def seeded():
    with SessionLocal() as db:
        db.merge(Project(id=PID, name="检索验收"))
        db.merge(TraceApi(
            id="api:GET:/api/orders", project_id=PID, method="GET", path="/api/orders",
            summary="分页查询订单", service="order-service", status="active",
            source="CODE_SCAN"))
        db.merge(TraceTable(
            id="table:mall:commerce:order_info", project_id=PID, database_name="mall",
            schema_name="commerce", name="order_info", service="order-service",
            status="active", source="CODE_SCAN",
            columns=[{"name": "id"}, {"name": "order_no"}, {"name": "total_amount"}]))
        db.merge(TraceCodeArtifact(
            id="OrderController#page", project_id=PID, repo="r", service="order-service",
            api_id="api:GET:/api/orders", file_path="src/order/OrderController.java",
            entry_point="OrderController#page", status="active"))
        db.merge(Requirement(
            id="REQ-S1", project_id=PID, title="订单管理", priority="P0",
            status="已确认", doc_name="代码挖掘：order-service/orders"))
        for src, dst, rel in (
            ("api:GET:/api/orders", "table:mall:commerce:order_info", "READS_WRITES"),
            ("api:GET:/api/orders", "OrderController#page", "EXPOSED_BY"),
            ("REQ-S1", "api:GET:/api/orders", "TRIGGERS"),
        ):
            db.merge(TraceRelation(
                id=str(uuid.uuid4()), project_id=PID,
                src_type="requirement" if rel == "TRIGGERS" else "api",
                src_id=src, rel_type=rel,
                dst_type="api" if rel == "TRIGGERS" else (
                    "table" if rel == "READS_WRITES" else "code_artifact"),
                dst_id=dst, source="CODE_SCAN", confidence=90,
                status="confirmed", note=""))
        db.commit()
    yield
    with SessionLocal() as db:
        for stmt in (
            text("DELETE FROM trace_relations WHERE project_id=:p"),
            text("DELETE FROM trace_code_artifacts WHERE project_id=:p"),
            text("DELETE FROM trace_apis WHERE project_id=:p"),
            text("DELETE FROM trace_tables WHERE project_id=:p"),
            text("DELETE FROM requirements WHERE project_id=:p"),
            text("DELETE FROM projects WHERE id=:p"),
        ):
            db.execute(stmt, {"p": PID})
        db.commit()


def test_terms_camel_snake_path() -> None:
    assert trace_search.terms("orderNo") == {"order", "no"}
    assert trace_search.terms("order_info/totalAmount") == {"order", "info", "total", "amount"}
    # 中文不切词（整段保留），中文命中靠 _score 的原文子串匹配
    assert "分页查询订单" in trace_search.terms("分页查询订单")


def test_search_by_chinese_summary(seeded) -> None:
    with SessionLocal() as db:
        result = trace_search.search_graph(db, PID, "订单")
    assert result["hitCount"] > 0 and not result["truncated"]
    api_hit = next(h for h in result["hits"] if h["type"] == "api")
    assert api_hit["name"] == "GET /api/orders"


def test_search_by_symbol_terms(seeded) -> None:
    with SessionLocal() as db:
        result = trace_search.search_graph(db, PID, "order info")
    assert any(h["type"] == "table" for h in result["hits"])


def test_one_hop_context_in_text(seeded) -> None:
    with SessionLocal() as db:
        result = trace_search.search_graph(db, PID, "订单")
    text = result["text"]
    assert "order_info" in text                       # 读写表
    assert "OrderController.java" in text             # 代码位置
    assert "订单管理" in text                          # 上游需求


def test_token_budget_truncates_at_line_boundary(seeded) -> None:
    with SessionLocal() as db:
        full = trace_search.search_graph(db, PID, "订单", max_tokens=3200)
        tiny = trace_search.search_graph(db, PID, "订单", max_tokens=12)
    assert tiny["truncated"] is True
    assert len(tiny["text"].encode()) <= 12 * 4
    assert len(tiny["text"]) < len(full["text"])
    # 不截半行：每行都是完整语义单元
    assert all(line in full["text"] for line in tiny["text"].splitlines() if line)


def test_empty_query(seeded) -> None:
    with SessionLocal() as db:
        result = trace_search.search_graph(db, PID, "  ")
    assert result["hitCount"] == 0 and result["text"] == ""
