"""执行节点（批次 5）：列表、优先级调度、兜底节点、删除级联。"""
from __future__ import annotations

import time

from app import app_nodes


def _pair(app_client, headers, name: str) -> dict:
    code = app_client.post("/api/v1/app/nodes/pair-codes", headers=headers, json={"name": name}).json()["data"]["code"]
    return app_client.post("/api/v1/app/nodes/pair", json={
        "code": code, "name": name, "udid": f"u-{name}", "capabilities": ["web-ui", "api"],
    }).json()["data"]


def _fresh():
    """清空节点与命令，保证用例互不污染。"""
    from app.store import store
    for coll in ("appNodes", "appNodeCommands", "devices", "appNodePairCodes"):
        for item in list(store.all(coll)):
            store.delete(coll, item["id"])


def test_list_and_priority(app_client, admin_headers) -> None:
    _fresh()
    node = _pair(app_client, admin_headers, "本机A")
    nodes = app_client.get("/api/v1/app/nodes", headers=admin_headers).json()["data"]
    assert len(nodes) == 1
    assert nodes[0]["id"] == node["nodeId"]
    assert nodes[0]["status"] == "在线"
    assert nodes[0]["priority"] == 0
    assert "web-ui" in nodes[0]["capabilities"]

    resp = app_client.patch(f"/api/v1/app/nodes/{node['nodeId']}/priority", headers=admin_headers, json={"priority": 10})
    assert resp.status_code == 200
    assert resp.json()["data"]["priority"] == 10


def test_higher_priority_wins_with_grace(app_client, admin_headers) -> None:
    _fresh()
    low = _pair(app_client, admin_headers, "低优先")
    high = _pair(app_client, admin_headers, "高优先")
    app_nodes.set_priority(high["nodeId"], 10)

    # 池化命令（不指定节点）
    from app.store import store
    cmd = {"id": "CMD-POOL-1", "nodeId": None, "projectId": app_nodes.store.get("appNodes", low["nodeId"])["projectId"],
           "type": "collect_hierarchy", "payload": {}, "status": "排队中", "result": None, "error": "",
           "createdAt": app_nodes._now()}
    store.put("appNodeCommands", cmd["id"], cmd)

    # 宽限期内：低优先级不应领取
    assert app_nodes.claim_command(low["nodeId"]) is None
    # 高优先级可以领取
    claimed = app_nodes.claim_command(high["nodeId"])
    assert claimed and claimed["id"] == "CMD-POOL-1"


def test_grace_expiry_allows_anyone(app_client, admin_headers) -> None:
    _fresh()
    low = _pair(app_client, admin_headers, "低优先2")
    high = _pair(app_client, admin_headers, "高优先2")
    app_nodes.set_priority(high["nodeId"], 10)
    from app.store import store
    old = app_nodes._now()
    cmd = {"id": "CMD-POOL-2", "nodeId": None, "projectId": store.get("appNodes", low["nodeId"])["projectId"],
           "type": "collect_hierarchy", "payload": {}, "status": "排队中", "result": None, "error": "",
           # 早于宽限期
           "createdAt": "2020-01-01T00:00:00+00:00"}
    store.put("appNodeCommands", cmd["id"], cmd)
    claimed = app_nodes.claim_command(low["nodeId"])
    assert claimed and claimed["id"] == "CMD-POOL-2"


def test_fallback_node_yields(app_client, admin_headers) -> None:
    _fresh()
    normal = _pair(app_client, admin_headers, "普通节点")
    fallback = _pair(app_client, admin_headers, "兜底节点")
    app_nodes.set_priority(fallback["nodeId"], -10)

    fallback_node = app_nodes.store.get("appNodes", fallback["nodeId"])
    cmd = {"id": "CMD-POOL-3", "nodeId": None, "projectId": fallback_node["projectId"],
           "type": "collect_hierarchy", "payload": {}, "status": "排队中", "result": None, "error": "",
           "createdAt": "2020-01-01T00:00:00+00:00"}
    app_nodes.store.put("appNodeCommands", cmd["id"], cmd)
    # 普通节点在线 → 兜底节点让位
    assert app_nodes.claim_command(fallback["nodeId"]) is None
    # 普通节点可领
    assert app_nodes.claim_command(normal["nodeId"]) is not None


def test_delete_node_cascades_devices(app_client, admin_headers) -> None:
    _fresh()
    node = _pair(app_client, admin_headers, "待删节点")
    devices_before = app_client.get("/api/v1/app/devices", headers=admin_headers).json()["data"]
    assert any(d.get("nodeId") == node["nodeId"] for d in devices_before)
    resp = app_client.delete(f"/api/v1/app/nodes/{node['nodeId']}", headers=admin_headers)
    assert resp.status_code == 200
    assert not app_client.get("/api/v1/app/nodes", headers=admin_headers).json()["data"]
    devices_after = app_client.get("/api/v1/app/devices", headers=admin_headers).json()["data"]
    assert not any(d.get("nodeId") == node["nodeId"] for d in devices_after)
