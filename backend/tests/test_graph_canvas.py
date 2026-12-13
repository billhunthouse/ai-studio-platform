"""图谱画布（GET /trace/graph）与 OTel 接入位（POST /trace/otel/spans）验收测试。"""
from __future__ import annotations

import uuid

import pytest


def _seed() -> None:
    from app.db import SessionLocal
    from app.models import Requirement
    from app.trace_models import TraceApi, TraceRelation

    with SessionLocal() as db:
        db.merge(Requirement(id="REQ-GRAPH-1", project_id="ecommerce", kind="main",
                             title="画布演示需求", status="已解析", owner_name="张伟", points=[]))
        db.merge(TraceApi(id="api:GET:/api/graph/demo", project_id="ecommerce", method="GET",
                          path="/api/graph/demo", summary="画布接口", service="graph-svc",
                          status="active", source="CODE_SCAN"))
        db.merge(TraceRelation(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, "graph-demo")), project_id="ecommerce",
            src_type="requirement", src_id="REQ-GRAPH-1", rel_type="TRIGGERS",
            dst_type="api", dst_id="api:GET:/api/graph/demo",
            source="CODE_SCAN", status="confirmed"))
        db.commit()


def test_graph_endpoint(app_client, admin_headers) -> None:
    _seed()
    data = app_client.get("/api/v1/trace/graph", headers=admin_headers).json()["data"]
    node_ids = {n["id"] for n in data["nodes"]}
    assert "requirement:REQ-GRAPH-1" in node_ids
    assert "api:api:GET:/api/graph/demo" in node_ids
    edge = next(e for e in data["edges"] if e["source"] == "requirement:REQ-GRAPH-1")
    assert edge["target"] == "api:api:GET:/api/graph/demo" and edge["relType"] == "TRIGGERS"
    assert edge["evidence"] == "CODE_SCAN"
    api_node = next(n for n in data["nodes"] if n["id"] == "api:api:GET:/api/graph/demo")
    assert api_node["service"] == "graph-svc" and "CODE_SCAN" in api_node["sources"]


def test_otel_spans_intake(app_client, admin_headers) -> None:
    """OTel span → 服务节点兜底补建 + http_call 拓扑边（OTEL_RUNTIME，proposed 待确认）。"""
    _seed()
    resp = app_client.post("/api/v1/trace/otel/spans", headers=admin_headers, json={
        "spans": [
            {"callerService": "order-gateway", "method": "GET", "path": "/api/graph/demo", "count": 42},
            {"callerService": "nobody", "method": "GET", "path": "/api/nonexistent", "count": 1},
        ],
    })
    data = resp.json()["data"]
    assert data["created"] == 1 and data["skipped"] == 1

    # 拓扑图出现 OTEL_RUNTIME 的 proposed 边
    graph = app_client.get("/api/v1/trace/topology", headers=admin_headers).json()["data"]
    mine = [l for l in graph["links"] if l["source"] == "OTEL_RUNTIME"]
    assert len(mine) == 1
    assert mine[0]["status"] == "proposed"
    assert mine[0]["srcId"] == "sys:ecommerce:microservice:order-gateway"
    assert mine[0]["dstId"] == "sys:ecommerce:microservice:graph-svc"
    assert "运行时观测" in mine[0]["evidence"]

    # 幂等：重发不重复
    again = app_client.post("/api/v1/trace/otel/spans", headers=admin_headers, json={
        "spans": [{"callerService": "order-gateway", "method": "GET", "path": "/api/graph/demo"}],
    }).json()["data"]
    assert again["created"] == 0

    # 清理（拓扑节点/边影响其他测试的 sync 统计）
    from app.db import SessionLocal
    from app.trace_models import TraceSystem, TraceSystemLink
    with SessionLocal() as db:
        for lid in db.scalars(__import__("sqlalchemy").select(TraceSystemLink.id).where(
                TraceSystemLink.source == "OTEL_RUNTIME")).all():
            row = db.get(TraceSystemLink, lid)
            if row:
                db.delete(row)
        for sid in ("sys:ecommerce:microservice:order-gateway", "sys:ecommerce:microservice:graph-svc"):
            row = db.get(TraceSystem, sid)
            if row:
                db.delete(row)
        db.commit()
