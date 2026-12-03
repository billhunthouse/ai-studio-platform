"""Maestro 本地节点：一次性接入码、心跳、设备命令队列。

节点由用户电脑上的助手主动外连平台，平台不接触 USB 设备。节点令牌只保存 SHA-256
摘要；接入码一次性使用。命令结果允许携带少量证据（截图/层级/日志），由平台落盘。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import UTC, datetime
from typing import Any

from .store import store

PAIR_CODE_TTL = 10 * 60
HEARTBEAT_TTL = 45
COMMAND_TIMEOUT = 180


def _now() -> str:
    return datetime.now(UTC).isoformat()


def token_digest(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def token_matches(token: str, digest: str) -> bool:
    return bool(token and digest) and hmac.compare_digest(token_digest(token), str(digest or ""))


def create_pairing_code(project_id: str, name: str) -> dict[str, Any]:
    code = secrets.token_hex(3).upper()
    code_id = f"PC-{secrets.token_hex(6)}"
    record = {
        "id": code_id, "projectId": project_id, "name": name,
        "codeHash": token_digest(code), "expiresAt": time.time() + PAIR_CODE_TTL,
        "createdAt": _now(),
    }
    store.put("appNodePairCodes", code_id, record)
    return {"code": code, "expiresInSeconds": PAIR_CODE_TTL, "name": name}


def pair_node(code: str, device: dict[str, Any]) -> dict[str, Any]:
    raw_code = str(code or "").strip().upper()
    matched = next((item for item in store.all("appNodePairCodes")
                    if token_matches(raw_code, item.get("codeHash", ""))), None)
    if not matched or float(matched.get("expiresAt") or 0) < time.time():
        raise ValueError("接入码无效或已过期")
    store.delete("appNodePairCodes", matched["id"])
    node_id = f"NODE-{secrets.token_hex(6)}"
    token = f"mnt_{secrets.token_urlsafe(36)}"
    device_id = f"D-NODE-{secrets.token_hex(4).upper()}"
    node = {
        "id": node_id, "projectId": matched["projectId"], "name": matched["name"],
        "tokenHash": token_digest(token), "deviceId": device_id,
        "platform": device.get("platform") or "Android", "os": device.get("os") or "Android",
        "udid": device.get("udid") or "", "resolution": device.get("resolution") or "",
        "status": "在线", "lastHeartbeat": _now(), "lastHeartbeatEpoch": time.time(),
        "capabilities": device.get("capabilities") or [],
    }
    store.put("appNodes", node_id, node)
    device_record = {
        "id": device_id, "projectId": matched["projectId"], "name": matched["name"],
        "os": node["os"], "resolution": node["resolution"], "kind": device.get("kind") or "真机",
        "group": "本地节点", "platformName": node["platform"], "automationName": "Maestro",
        "executor": "maestro-local", "nodeId": node_id, "udid": node["udid"],
        "status": "在线", "occupancy": "空闲", "lastHeartbeat": _now(),
        "remark": "由本机 Maestro 助手接入；设备与 App 不上云",
    }
    store.put("devices", device_id, device_record)
    return {"nodeId": node_id, "token": token, "device": device_record}


def heartbeat(node_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    node = store.get("appNodes", node_id)
    if not node:
        raise ValueError("节点不存在")
    node.update({
        "status": "在线", "lastHeartbeat": _now(), "lastHeartbeatEpoch": time.time(),
        "os": str(payload.get("os") or node.get("os") or "Android"),
        "resolution": str(payload.get("resolution") or node.get("resolution") or ""),
        "capabilities": payload.get("capabilities") or node.get("capabilities") or [],
    })
    store.put("appNodes", node_id, node)
    device = store.get("devices", str(node.get("deviceId") or ""))
    if device:
        device.update({"status": "在线", "os": node["os"], "resolution": node["resolution"],
                       "lastHeartbeat": node["lastHeartbeat"], "remark": payload.get("remark") or device.get("remark") or ""})
        if device.get("occupancy") != "执行中":
            device["occupancy"] = "空闲"
        store.put("devices", device["id"], device)
    return node


def stale_nodes_offline() -> None:
    cutoff = time.time() - HEARTBEAT_TTL
    # ISO 时间不适合直接做 epoch 比较；节点同时保存 epoch 字段。
    for node in store.all("appNodes"):
        if float(node.get("lastHeartbeatEpoch") or 0) >= cutoff:
            continue
        if node.get("status") == "在线":
            node["status"] = "离线"
            store.put("appNodes", node["id"], node)
            device = store.get("devices", str(node.get("deviceId") or ""))
            if device:
                device.update({"status": "离线", "occupancy": "-"})
                store.put("devices", device["id"], device)


def create_command(node_id: str, command_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    node = store.get("appNodes", node_id)
    if not node or node.get("status") != "在线":
        raise ValueError("本地节点不在线")
    command_id = f"CMD-{secrets.token_hex(8)}"
    command = {
        "id": command_id, "nodeId": node_id, "deviceId": node.get("deviceId"),
        "projectId": node.get("projectId"), "type": command_type, "payload": payload or {},
        "status": "排队中", "result": None, "error": "", "createdAt": _now(),
    }
    store.put("appNodeCommands", command_id, command)
    return command


def claim_command(node_id: str) -> dict[str, Any] | None:
    pending = [c for c in store.all("appNodeCommands")
               if c.get("nodeId") == node_id and c.get("status") == "排队中"]
    if not pending:
        return None
    command = pending[0]
    command["status"] = "执行中"
    command["startedAt"] = _now()
    store.put("appNodeCommands", command["id"], command)
    return command


def finish_command(node_id: str, command_id: str, result: dict[str, Any], error: str = "") -> dict[str, Any]:
    command = store.get("appNodeCommands", command_id)
    if not command or command.get("nodeId") != node_id:
        raise ValueError("命令不存在")
    if command.get("status") == "已完成":
        return command
    command.update({"status": "已完成", "result": result or {}, "error": error, "completedAt": _now()})
    store.put("appNodeCommands", command_id, command)
    return command


def wait_command(command_id: str, timeout: int = COMMAND_TIMEOUT) -> dict[str, Any]:
    deadline = time.time() + max(1, timeout)
    while time.time() < deadline:
        command = store.get("appNodeCommands", command_id)
        if not command:
            raise ValueError("命令不存在")
        if command.get("status") == "已完成":
            return command
        time.sleep(0.5)
    command = store.get("appNodeCommands", command_id) or {}
    if command.get("status") != "已完成":
        command["status"] = "超时"
        command["error"] = "本地节点执行超时"
        store.put("appNodeCommands", command_id, command)
    return command


def execute(node_id: str, command_type: str, payload: dict[str, Any], timeout: int = COMMAND_TIMEOUT) -> dict[str, Any]:
    return wait_command(create_command(node_id, command_type, payload)["id"], timeout=timeout)
