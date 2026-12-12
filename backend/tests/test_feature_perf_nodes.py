"""row35 压测节点：接入码、令牌、心跳、分片调度、命令回传、加权合并。"""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.perf import nodes


@pytest.fixture(autouse=True)
def _clean():
    from app.store import store

    for collection in (nodes.NODES, nodes.PAIR_CODES, nodes.COMMANDS, nodes.SHARDS):
        for row in store.all(collection):
            store.delete(collection, row["id"])
    yield


@pytest.fixture()
def client(admin_headers):
    return TestClient(app, headers=admin_headers)


def _pair(name: str = "压测机A", max_vus: int = 500, engines: list[str] | None = None,
          project: str = "ecommerce") -> dict:
    """走完整流程接入一个节点，返回 {nodeId, token}。"""
    code = nodes.create_pairing_code(project, name, max_vus)
    return nodes.pair_node(code["code"], {
        "name": name, "maxVus": max_vus,
        "engines": engines or ["k6"], "k6Version": "0.54.0",
        "os": "Windows", "arch": "amd64", "host": "10.0.0.8",
    })


# ---------------- 接入码 ----------------

def test_pair_code_is_one_time():
    code = nodes.create_pairing_code("ecommerce", "机A", 100)
    nodes.pair_node(code["code"], {"name": "机A"})
    with pytest.raises(ValueError, match="无效"):
        nodes.pair_node(code["code"], {"name": "机A"})


def test_pair_code_expires(monkeypatch):
    code = nodes.create_pairing_code("ecommerce", "机A", 100)
    monkeypatch.setattr(time, "time", lambda: 9_999_999_999)
    with pytest.raises(ValueError, match="过期"):
        nodes.pair_node(code["code"], {"name": "机A"})


def test_pair_rejects_wrong_code():
    nodes.create_pairing_code("ecommerce", "机A", 100)
    with pytest.raises(ValueError, match="无效"):
        nodes.pair_node("WRONG1", {"name": "x"})


def test_pair_code_clamps_max_vus():
    low = nodes.create_pairing_code("p", "n", 0)
    assert low["maxVus"] == 1
    high = nodes.create_pairing_code("p", "n", 999_999)
    assert high["maxVus"] == 100_000


def test_pair_returns_token_and_public_node():
    result = _pair(max_vus=300)
    assert result["token"].startswith("pnt_")
    assert result["node"]["maxVus"] == 300
    assert "tokenHash" not in result["node"], "对外不能暴露令牌摘要"


def test_token_not_stored_in_plaintext():
    from app.store import store

    result = _pair()
    raw = store.get(nodes.NODES, result["nodeId"])
    assert raw["tokenHash"] != result["token"]
    assert len(raw["tokenHash"]) == 64


# ---------------- 心跳 / 在线判定 ----------------

def test_heartbeat_updates_capabilities():
    result = _pair(max_vus=100)
    nodes.heartbeat(result["nodeId"], {"maxVus": 800, "k6Version": "0.55.0", "busy": True})
    node = next(n for n in nodes.list_nodes() if n["id"] == result["nodeId"])
    assert node["maxVus"] == 800
    assert node["k6Version"] == "0.55.0"
    assert node["busy"] is True


def test_node_goes_offline_after_heartbeat_ttl(monkeypatch):
    result = _pair()
    later = time.time() + nodes.HEARTBEAT_TTL + 10
    monkeypatch.setattr(time, "time", lambda: later)
    node = next(n for n in nodes.list_nodes() if n["id"] == result["nodeId"])
    assert node["status"] == "离线"


def test_node_stats_counts_online_and_capacity():
    _pair("机A", 300)
    _pair("机B", 200)
    stats = nodes.node_stats()
    assert stats["total"] == 2
    assert stats["online"] == 2
    assert stats["totalMaxVus"] == 500
    assert stats["engines"] == {"k6": 2}


def test_remove_node():
    result = _pair()
    assert nodes.remove_node(result["nodeId"]) is True
    assert nodes.remove_node(result["nodeId"]) is False


# ---------------- 分片调度 ----------------

def test_plan_shards_splits_by_capacity():
    _pair("机A", 300)
    _pair("机B", 100)
    shards = nodes.plan_shards(400, "ecommerce")
    assert len(shards) == 2
    assert sum(s["vus"] for s in shards) == 400
    # 容量大的分到更多
    by_cap = {s["maxVus"]: s["vus"] for s in shards}
    assert by_cap[300] > by_cap[100]


def test_plan_shards_respects_node_capacity():
    """并发超过单节点容量时，不能给超过 maxVus 的份额。"""
    _pair("机A", 100)
    shards = nodes.plan_shards(500, "ecommerce")
    assert shards[0]["vus"] <= 100
    assert shards[0].get("capped") is True


def test_plan_shards_empty_without_online_nodes():
    assert nodes.plan_shards(100, "ecommerce") == []


def test_plan_shards_skips_node_without_engine():
    _pair("机A", 300, engines=["jmeter"])
    assert nodes.plan_shards(100, "ecommerce", engine="k6") == []
    assert len(nodes.plan_shards(100, "ecommerce", engine="jmeter")) == 1


def test_plan_shards_only_online_nodes(monkeypatch):
    _pair("机A", 300)
    later = time.time() + nodes.HEARTBEAT_TTL + 10
    monkeypatch.setattr(time, "time", lambda: later)
    assert nodes.plan_shards(100, "ecommerce") == []


def test_create_run_shards_issues_commands():
    _pair("机A", 500)
    result = nodes.create_run_shards("RUN-1", 200, "ecommerce")
    assert result["ok"] is True
    assert result["requestedVus"] == 200
    assert result["grantedVus"] == 200
    assert len(result["shards"]) == 1
    shard = result["shards"][0]
    assert shard["runId"] == "RUN-1"
    assert shard["status"] == "已下发"
    assert shard["commandId"]


def test_create_run_shards_fails_honestly_without_nodes():
    result = nodes.create_run_shards("RUN-X", 100, "ecommerce")
    assert result["ok"] is False
    assert "没有在线" in result["reason"]


# ---------------- 命令领取 / 回传 ----------------

def test_claim_command_returns_payload():
    result = _pair("机A", 500)
    nodes.create_run_shards("RUN-2", 100, "ecommerce")
    command = nodes.claim_command(result["nodeId"])
    assert command is not None
    assert command["type"] == "run_k6"
    assert command["payload"]["runId"] == "RUN-2"
    assert command["payload"]["vus"] == 100


def test_claim_command_marks_in_progress():
    result = _pair("机A", 500)
    nodes.create_run_shards("RUN-3", 100, "ecommerce")
    nodes.claim_command(result["nodeId"])
    assert nodes.claim_command(result["nodeId"]) is None, "同一命令不能被领两次"


def test_claim_command_none_when_empty():
    result = _pair()
    assert nodes.claim_command(result["nodeId"]) is None


def test_claim_command_skips_expired(monkeypatch):
    result = _pair("机A", 500)
    nodes.create_run_shards("RUN-4", 100, "ecommerce")
    later = time.time() + nodes.COMMAND_TIMEOUT + 100
    monkeypatch.setattr(time, "time", lambda: later)
    assert nodes.claim_command(result["nodeId"]) is None


def test_finish_command_updates_shard_summary():
    result = _pair("机A", 500)
    created = nodes.create_run_shards("RUN-5", 100, "ecommerce")
    command = nodes.claim_command(result["nodeId"])
    nodes.finish_command(result["nodeId"], command["id"], {
        "ok": True,
        "summary": {"samples": 1000, "http_reqs": 1000, "iterations": 1000,
                    "tps": 120.5, "errorRate": 1.0, "p90": 100, "p95": 150, "p99": 200},
    })
    shards = nodes.run_shards("RUN-5")
    assert shards[0]["status"] == "完成"
    assert shards[0]["summary"]["p95"] == 150


def test_finish_command_rejects_wrong_node():
    a = _pair("机A", 500)
    b = _pair("机B", 500)
    nodes.create_run_shards("RUN-6", 100, "ecommerce")
    command = nodes.claim_command(a["nodeId"])
    with pytest.raises(ValueError, match="不属于"):
        nodes.finish_command(b["nodeId"], command["id"], {"ok": True})


def test_finish_command_increments_node_stats():
    result = _pair("机A", 500)
    nodes.create_run_shards("RUN-7", 100, "ecommerce")
    command = nodes.claim_command(result["nodeId"])
    nodes.finish_command(result["nodeId"], command["id"], {"ok": False})
    node = next(n for n in nodes.list_nodes() if n["id"] == result["nodeId"])
    assert node["totalCommands"] == 1
    assert node["failedCommands"] == 1
    assert node["busy"] is False


# ---------------- 分片合并 ----------------

def _seed_shards(run_id: str, shards: list[dict]) -> None:
    from app.store import store

    for index, shard in enumerate(shards):
        sid = f"SH-{run_id}-{index}"
        store.put(nodes.SHARDS, sid, {
            "id": sid, "runId": run_id, "nodeId": f"N{index}", "nodeName": f"机{index}",
            "vus": shard.get("vus", 100), "engine": "k6", "commandId": f"CMD-{index}",
            "status": shard.get("status", "完成"), "summary": shard.get("summary"),
            "createdAt": "2026-12-12T00:00:00Z",
        })


def test_merge_shards_sums_counts():
    _seed_shards("R-M1", [
        {"summary": {"samples": 1000, "http_reqs": 1000, "iterations": 1000, "tps": 100,
                     "errorRate": 0, "p90": 100, "p95": 150, "p99": 200}},
        {"summary": {"samples": 500, "http_reqs": 500, "iterations": 500, "tps": 50,
                     "errorRate": 0, "p90": 120, "p95": 180, "p99": 240}},
    ])
    merged = nodes.merge_shards("R-M1")
    assert merged["samples"] == 1500
    assert merged["httpReqs"] == 1500
    assert merged["tps"] == 150
    assert merged["vus"] == 200
    assert merged["complete"] is True


def test_merge_shards_weighted_percentile_not_average():
    """分位数必须按样本数加权，不能取算术平均。"""
    _seed_shards("R-M2", [
        # 大分片：1000 样本，p95=100
        {"summary": {"samples": 1000, "http_reqs": 1000, "tps": 10, "errorRate": 0,
                     "p90": 80, "p95": 100, "p99": 120}},
        # 小分片：10 样本，p95=9000
        {"summary": {"samples": 10, "http_reqs": 10, "tps": 1, "errorRate": 0,
                     "p90": 8000, "p95": 9000, "p99": 9500}},
    ])
    merged = nodes.merge_shards("R-M2")
    # 加权后应接近大分片的 100，而不是 (100+9000)/2=4550
    assert merged["p95"] < 200, f"加权失败，得到 {merged['p95']}"
    assert merged["p95"] >= 100


def test_merge_shards_error_rate_weighted_by_requests():
    _seed_shards("R-M3", [
        {"summary": {"samples": 1000, "http_reqs": 1000, "tps": 10, "errorRate": 0,
                     "p90": 1, "p95": 1, "p99": 1}},
        {"summary": {"samples": 1000, "http_reqs": 1000, "tps": 10, "errorRate": 10,
                     "p90": 1, "p95": 1, "p99": 1}},
    ])
    merged = nodes.merge_shards("R-M3")
    assert merged["errorRate"] == pytest.approx(5.0, abs=0.1)


def test_merge_shards_marks_partial_on_failure():
    _seed_shards("R-M4", [
        {"summary": {"samples": 100, "http_reqs": 100, "tps": 1, "errorRate": 0,
                     "p90": 1, "p95": 1, "p99": 1}},
        {"status": "失败", "summary": None},
    ])
    merged = nodes.merge_shards("R-M4")
    assert merged["partial"] is True
    assert merged["failedCount"] == 1
    assert merged["failedShards"][0]["nodeName"] == "机1"


def test_merge_shards_marks_incomplete_on_pending():
    _seed_shards("R-M5", [
        {"summary": {"samples": 100, "http_reqs": 100, "tps": 1, "errorRate": 0,
                     "p90": 1, "p95": 1, "p99": 1}},
        {"status": "已下发", "summary": None},
    ])
    merged = nodes.merge_shards("R-M5")
    assert merged["complete"] is False
    assert merged["pendingCount"] == 1


def test_merge_shards_empty_run():
    merged = nodes.merge_shards("R-NONE")
    assert merged["complete"] is False
    assert "没有分片" in merged["reason"]


# ---------------- HTTP 路由 ----------------

def test_pair_code_endpoint(client):
    r = client.post("/api/v1/perf/nodes/pair-codes?pid=ecommerce",
                    json={"name": "机A", "maxVus": 500})
    assert r.status_code == 200
    data = r.json()["data"]
    assert len(data["code"]) == 6
    assert data["maxVus"] == 500


def test_pair_endpoint_and_heartbeat(client):
    code = client.post("/api/v1/perf/nodes/pair-codes?pid=ecommerce",
                       json={"name": "机A", "maxVus": 300}).json()["data"]["code"]
    r = client.post("/api/v1/perf/nodes/pair", json={
        "code": code, "name": "机A", "maxVus": 300, "engines": ["k6"], "k6Version": "0.54.0"})
    assert r.status_code == 200
    node_id = r.json()["data"]["nodeId"]
    token = r.json()["data"]["token"]

    r = client.post(f"/api/v1/perf/nodes/{node_id}/heartbeat",
                    json={"maxVus": 600}, headers={"X-Node-Token": token})
    assert r.status_code == 200
    assert r.json()["data"]["ok"] is True


def test_heartbeat_rejects_bad_token(client):
    code = client.post("/api/v1/perf/nodes/pair-codes?pid=ecommerce",
                       json={"name": "机A", "maxVus": 100}).json()["data"]["code"]
    node_id = client.post("/api/v1/perf/nodes/pair",
                          json={"code": code, "name": "机A"}).json()["data"]["nodeId"]
    r = client.post(f"/api/v1/perf/nodes/{node_id}/heartbeat",
                    json={"maxVus": 100}, headers={"X-Node-Token": "pnt_wrong"})
    assert r.status_code == 401


def test_list_nodes_endpoint(client):
    _pair("机A", 300)
    _pair("机B", 200)
    r = client.get("/api/v1/perf/nodes?pid=ecommerce")
    assert r.status_code == 200
    data = r.json()["data"]
    assert len(data["nodes"]) == 2
    assert data["stats"]["totalMaxVus"] == 500


def test_plan_endpoint(client):
    _pair("机A", 400)
    r = client.post("/api/v1/perf/nodes/plan?pid=ecommerce", json={"vus": 200})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["feasible"] is True
    assert data["grantedVus"] == 200


def test_plan_endpoint_rejects_zero_vus(client):
    r = client.post("/api/v1/perf/nodes/plan?pid=ecommerce", json={"vus": 0})
    assert r.status_code == 400


def test_full_command_flow_over_http(client):
    """完整链路：接入 -> 建分片 -> 领命令 -> 回传 -> 合并。"""
    code = client.post("/api/v1/perf/nodes/pair-codes?pid=ecommerce",
                       json={"name": "机A", "maxVus": 500}).json()["data"]["code"]
    paired = client.post("/api/v1/perf/nodes/pair", json={
        "code": code, "name": "机A", "maxVus": 500, "engines": ["k6"]}).json()["data"]
    node_id, token = paired["nodeId"], paired["token"]
    headers = {"X-Node-Token": token}

    r = client.post("/api/v1/perf/nodes/runs/RUN-H1/shards?pid=ecommerce", json={"vus": 100})
    assert r.status_code == 200
    assert r.json()["data"]["grantedVus"] == 100

    r = client.get(f"/api/v1/perf/nodes/{node_id}/commands", headers=headers)
    command = r.json()["data"]["command"]
    assert command["payload"]["runId"] == "RUN-H1"

    r = client.post(f"/api/v1/perf/nodes/{node_id}/commands/{command['id']}/result",
                    json={"ok": True, "summary": {
                        "samples": 500, "http_reqs": 500, "iterations": 500,
                        "tps": 80, "errorRate": 0, "p90": 50, "p95": 80, "p99": 120}},
                    headers=headers)
    assert r.status_code == 200

    r = client.get("/api/v1/perf/nodes/runs/RUN-H1/shards")
    data = r.json()["data"]
    assert data["merged"]["samples"] == 500
    assert data["merged"]["p95"] == 80
    assert data["merged"]["complete"] is True


def test_create_shards_409_without_nodes(client):
    r = client.post("/api/v1/perf/nodes/runs/RUN-NONE/shards?pid=ecommerce", json={"vus": 100})
    assert r.status_code == 409


def test_remove_node_endpoint(client):
    _pair("机A", 100)
    node_id = nodes.list_nodes()[0]["id"]
    assert client.delete(f"/api/v1/perf/nodes/{node_id}").status_code == 200
    assert client.delete(f"/api/v1/perf/nodes/{node_id}").status_code == 404


def test_admin_endpoints_require_role():
    anon = TestClient(app)
    assert anon.get("/api/v1/perf/nodes").status_code in (401, 403)
    assert anon.post("/api/v1/perf/nodes/pair-codes", json={"name": "x"}).status_code in (401, 403)
