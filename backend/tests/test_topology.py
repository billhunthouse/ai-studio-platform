"""系统拓扑（/trace/topology）验收测试。

登记→proposed→confirm 审核流、sync 幂等、跨服务表血缘聚合、
雷达通知合并拓扑来源、权限边界。
"""
from __future__ import annotations

import uuid

import pytest


def _nid(kind: str, name: str) -> str:
    return f"sys:{kind}:{name}"


def _seed_service_with_api() -> None:
    """两个服务 + 各一个接口 + 同一张表的 confirmed READS_WRITES（跨服务血缘素材）。"""
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceRelation, TraceTable

    def rid(*parts: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, "topo:" + ":".join(parts)))

    with SessionLocal() as db:
        for svc, api_id, path in (
            ("svc-a", "api:GET:/api/topo/a", "/api/topo/a"),
            ("svc-b", "api:GET:/api/topo/b", "/api/topo/b"),
        ):
            db.merge(TraceApi(id=api_id, project_id="ecommerce", method="GET", path=path,
                              summary="拓扑演示", service=svc, status="active", source="CODE_SCAN"))
            db.merge(TraceRelation(
                id=rid(api_id, "shared_table"), project_id="ecommerce",
                src_type="api", src_id=api_id, rel_type="READS_WRITES",
                dst_type="table", dst_id="table:dbx:public:shared_table",
                source="CODE_SCAN", status="confirmed"))
        db.merge(TraceTable(id="table:dbx:public:shared_table", project_id="ecommerce",
                            database_name="dbx", service="svc-a", schema_name="public",
                            name="shared_table", status="active", source="CODE_SCAN"))
        db.commit()


def test_register_and_confirm_flow(app_client, admin_headers) -> None:
    # 登记两个节点（幂等 upsert）
    for kind, name in (("microservice", "topo-svc-a"), ("frontend_app", "topo-h5")):
        resp = app_client.post("/api/v1/trace/topology/systems", headers=admin_headers,
                               json={"kind": kind, "name": name, "platform": "h5" if kind == "frontend_app" else ""})
        assert resp.status_code == 200, resp.text

    # 登记边 → proposed
    resp = app_client.post("/api/v1/trace/topology/links", headers=admin_headers, json={
        "srcId": _nid("frontend_app", "topo-h5"), "dstId": _nid("microservice", "topo-svc-a"),
        "linkType": "mq_pub", "topic": "order.created", "note": "演示登记",
    })
    assert resp.json()["data"]["status"] == "proposed"

    # 重复登记 → 409
    dup = app_client.post("/api/v1/trace/topology/links", headers=admin_headers, json={
        "srcId": _nid("frontend_app", "topo-h5"), "dstId": _nid("microservice", "topo-svc-a"),
        "linkType": "mq_pub", "topic": "order.created",
    })
    assert dup.status_code == 409

    # 待确认列表可见
    pending = app_client.get("/api/v1/trace/topology/links/pending", headers=admin_headers).json()["data"]
    mine = [l for l in pending["items"] if l["topic"] == "order.created"]
    assert len(mine) == 1 and mine[0]["srcName"] == "topo-h5"

    # 确认后进入拓扑图（include_pending=false 也可见）
    lid = mine[0]["id"]
    ok_ = app_client.post(f"/api/v1/trace/topology/links/{lid}/confirm", headers=admin_headers)
    assert ok_.json()["data"]["status"] == "confirmed"
    graph = app_client.get("/api/v1/trace/topology?include_pending=false",
                           headers=admin_headers).json()["data"]
    assert any(l["id"] == lid for l in graph["links"])

    # 邻居展开
    nb = app_client.get(f"/api/v1/trace/topology/neighbors?system_id={_nid('microservice', 'topo-svc-a')}",
                        headers=admin_headers).json()["data"]
    assert any(x["node"]["name"] == "topo-h5" for x in nb["upstream"])

    # 自环拒绝
    loop = app_client.post("/api/v1/trace/topology/links", headers=admin_headers, json={
        "srcId": _nid("microservice", "topo-svc-a"), "dstId": _nid("microservice", "topo-svc-a"),
        "linkType": "http_call"})
    assert loop.status_code == 400


def test_sync_idempotent_and_data_lineage(app_client, admin_headers) -> None:
    _seed_service_with_api()
    r1 = app_client.post("/api/v1/trace/topology/sync", headers=admin_headers).json()["data"]
    r2 = app_client.post("/api/v1/trace/topology/sync", headers=admin_headers).json()["data"]
    # 幂等：第二次不再新增
    assert r2["nodes"] == 0 and r2["links"] == 0
    # 第一次至少补建了 svc-a / svc-b 两个兜底服务节点
    assert r1["nodes"] >= 2

    # 跨服务表血缘：shared_table 被 svc-a / svc-b 同时读写
    lineage = app_client.get("/api/v1/trace/topology/data-lineage",
                             headers=admin_headers).json()["data"]
    row = next(i for i in lineage["items"] if i["table"] == "shared_table")
    assert row["crossService"] is True
    assert {s["service"] for s in row["services"]} == {"svc-a", "svc-b"}
    # 物化了 svc-b → svc-a（属主）的 cross_db_read 边
    graph = app_client.get("/api/v1/trace/topology", headers=admin_headers).json()["data"]
    assert any(l["linkType"] == "cross_db_read" and l["contract"] == "shared_table"
               and l["srcId"] == _nid("microservice", "svc-b")
               and l["dstId"] == _nid("microservice", "svc-a")
               for l in graph["links"])


def test_radar_notifications_include_topology(app_client, admin_headers, tmp_path) -> None:
    """雷达通知清单合并拓扑来源：svc-b 依赖 svc-a（受影响服务）→ 通知 svc-b。"""
    from app.db import SessionLocal
    from app.trace_models import TraceCodeArtifact, TraceSystem

    _seed_service_with_api()
    # 自包含：本测试单独运行（-k 过滤）时没有 sync 用例建节点，自行补齐
    with SessionLocal() as db:
        for svc in ("svc-a", "svc-b"):
            db.merge(TraceSystem(id=_nid("microservice", svc), project_id="ecommerce",
                                 kind="microservice", name=svc, status="active",
                                 source="CODE_SCAN"))
        db.commit()
    with SessionLocal() as db:
        db.merge(TraceCodeArtifact(id="code:topo-a", project_id="ecommerce", repo="demo",
                                   service="svc-a", api_id="api:GET:/api/topo/a",
                                   file_path="src/main/java/TopoAController.java",
                                   entry_point="TopoAController#get", status="active"))
        db.commit()

    resp = app_client.post("/api/v1/trace/topology/links", headers=admin_headers, json={
        "srcId": _nid("microservice", "svc-b"), "dstId": _nid("microservice", "svc-a"),
        "linkType": "rpc", "contract": "maven:svc-a-api", "note": "演示依赖",
    })
    if resp.status_code == 200:  # 可能已被 sync 用例建过
        lid = [l for l in app_client.get("/api/v1/trace/topology/links/pending",
                                         headers=admin_headers).json()["data"]["items"]
               if l["contract"] == "maven:svc-a-api"][0]["id"]
        app_client.post(f"/api/v1/trace/topology/links/{lid}/confirm", headers=admin_headers)

    repo = tmp_path / "repo"
    (repo / "src/main/java").mkdir(parents=True)
    target = repo / "src/main/java/TopoAController.java"
    target.write_text("class TopoAController {}")
    snap = app_client.post("/api/v1/trace/impact/snapshots", headers=admin_headers,
                           json={"repo": str(repo), "label": "基线"}).json()["data"]
    target.write_text("class TopoAController { void g() {} }")

    result = app_client.post("/api/v1/trace/impact/radar", headers=admin_headers,
                             json={"mode": "snapshot", "repo": str(repo),
                                   "snapshotId": snap["id"]}).json()["data"]
    # 拓扑影响：svc-a 受影响 → svc-b 是上游依赖方
    impacts = result.get("topologyImpacts") or []
    assert any(i["name"] == "svc-b" and i["direction"] == "upstream" for i in impacts)
    # 通知清单含上下游系统角色
    assert any(n["role"] == "上下游系统" and n["target"] == "svc-b"
               for n in result["radar"]["notifications"])


@pytest.fixture(scope="module", autouse=True)
def _cleanup_topology():
    yield
    from app.db import SessionLocal
    from app.trace_models import TraceApi
    with SessionLocal() as db:
        for rid in ("api:GET:/api/topo/a", "api:GET:/api/topo/b", "api:GET:/api/sync/demo"):
            row = db.get(TraceApi, rid)
            if row:
                db.delete(row)
        db.commit()
