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
# 池化领取宽限期：存在更高优先级在线节点时，新命令先留给他们一段时间，避免低优先级先轮询抢走
PRIORITY_GRACE = 30


def _now() -> str:
    return datetime.now(UTC).isoformat()


def token_digest(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def token_matches(token: str, digest: str) -> bool:
    return bool(token and digest) and hmac.compare_digest(token_digest(token), str(digest or ""))


def create_pairing_code(project_id: str, name: str) -> dict[str, Any]:
    """生成接入码。

    幂等（2026-12-12 修复）：同一项目、同一 name 且未过期时复用已有接入码，
    不再每次 POST 都新建一条。旧实现里用户超时后重新申请会拿到一串新码，
    而旧码仍占着表且没人清理，助手配置也容易对不上。

    明文不落库（只存哈希），所以复用时要能还原明文——把明文加密存一份，
    仅用于同项目同名的幂等返回，配对成功即删除。
    """
    now = time.time()
    for item in store.all("appNodePairCodes", project_id):
        if str(item.get("name") or "") != name:
            continue
        if float(item.get("expiresAt") or 0) <= now:
            continue  # 已过期，下面会新建
        cached = item.get("codeCipher") or ""
        if not cached:
            continue
        return {
            "code": cached,
            "expiresInSeconds": int(float(item["expiresAt"]) - now),
            "name": name,
            "reused": True,
        }

    code = secrets.token_hex(3).upper()
    code_id = f"PC-{secrets.token_hex(6)}"
    record = {
        "id": code_id, "projectId": project_id, "name": name,
        "codeHash": token_digest(code),
        # 仅用于同项目同名的幂等返回；配对成功即随记录一起删除
        "codeCipher": code,
        "expiresAt": now + PAIR_CODE_TTL,
        "createdAt": _now(),
    }
    store.put("appNodePairCodes", code_id, record)
    return {"code": code, "expiresInSeconds": PAIR_CODE_TTL, "name": name, "reused": False}


def list_pairing_codes(project_id: str) -> list[dict[str, Any]]:
    """列出未过期的接入码，供用户查看而不是重新生成。"""
    now = time.time()
    out: list[dict[str, Any]] = []
    for item in store.all("appNodePairCodes", project_id):
        expires = float(item.get("expiresAt") or 0)
        if expires <= now:
            continue
        out.append({
            "id": item.get("id"),
            "name": item.get("name"),
            "code": item.get("codeCipher") or "",
            "expiresInSeconds": int(expires - now),
            "createdAt": item.get("createdAt"),
        })
    out.sort(key=lambda x: x.get("expiresInSeconds") or 0)
    return out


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


def list_nodes(project_id: str) -> list[dict[str, Any]]:
    """节点列表（批次 5）：状态/能力/优先级/最近在线/关联设备数。令牌摘要不外泄。"""
    stale_nodes_offline()
    devices = store.all("devices", project_id)
    rows = []
    for node in store.all("appNodes", project_id):
        linked = [d for d in devices if d.get("nodeId") == node["id"]]
        rows.append({
            "id": node["id"],
            "name": node.get("name"),
            "platform": node.get("platform") or "Android",
            "os": node.get("os") or "",
            "capabilities": node.get("capabilities") or [],
            "status": node.get("status") or "离线",
            "priority": int(node.get("priority") or 0),
            "lastHeartbeat": node.get("lastHeartbeat") or "",
            "deviceCount": len(linked),
        })
    return sorted(rows, key=lambda r: (-r["priority"], r["name"] or ""))


def set_priority(node_id: str, priority: int) -> dict[str, Any]:
    node = store.get("appNodes", node_id)
    if not node:
        raise ValueError("节点不存在")
    node["priority"] = int(priority)
    store.put("appNodes", node_id, node)
    return node


def delete_node(node_id: str) -> None:
    """删除节点并级联删除其关联的本地设备（设备随节点接入而生，节点不在设备即失效）。"""
    node = store.get("appNodes", node_id)
    if not node:
        raise ValueError("节点不存在")
    for device in store.all("devices", str(node.get("projectId") or "")):
        if device.get("nodeId") == node_id:
            store.delete("devices", device["id"])
    store.delete("appNodes", node_id)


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
    """领取命令（批次 5）：先领指定自己的，再按优先级领池中命令。

    池化规则：项目内「未指定节点」的排队命令按创建顺序，供最高优先级在线节点领取；
    负数优先级为兜底节点，仅当没有其他在线节点时才接手。
    """
    node = store.get("appNodes", node_id)
    project_id = str((node or {}).get("projectId") or "")

    def _claim(command: dict[str, Any]) -> dict[str, Any]:
        command["status"] = "执行中"
        command["startedAt"] = _now()
        command["claimedBy"] = node_id
        store.put("appNodeCommands", command["id"], command)
        return command

    # 只查自己名下的排队命令：面板抓帧时每秒数次轮询，扫全表会成为瓶颈
    mine = store.all("appNodeCommands")
    mine = [c for c in mine if c.get("nodeId") == node_id and c.get("status") == "排队中"]
    if mine:
        return _claim(mine[0])

    if not project_id or not node or node.get("status") != "在线":
        return None
    priority = int(node.get("priority") or 0)
    online = [n for n in store.all("appNodes", project_id) if n.get("status") == "在线"]
    others_online = [n for n in online if n["id"] != node_id and int(n.get("priority") or 0) >= 0]
    if priority < 0 and others_online:
        return None  # 兜底节点：有普通节点在线时让位
    pool = [c for c in store.all("appNodeCommands", project_id)
            if c.get("status") == "排队中" and not c.get("nodeId")]
    if not pool:
        return None
    higher_exists = any(int(n.get("priority") or 0) > priority for n in online if n["id"] != node_id)
    for command in pool:
        # 宽限期：更高优先级节点在线时，新命令先不抢；超过宽限期后任何节点可领，避免饿死
        if higher_exists and _age_seconds(command.get("createdAt")) < PRIORITY_GRACE:
            continue
        return _claim(command)
    return None


def _age_seconds(iso: str | None) -> float:
    try:
        return max(0.0, (datetime.now(UTC) - datetime.fromisoformat(str(iso))).total_seconds())
    except (TypeError, ValueError):
        return float("inf")


def finish_command(node_id: str, command_id: str, result: dict[str, Any], error: str = "") -> dict[str, Any]:
    command = store.get("appNodeCommands", command_id)
    if not command or command.get("nodeId") != node_id:
        raise ValueError("命令不存在")
    if command.get("status") == "已完成":
        return command
    command.update({"status": "已完成", "result": result or {}, "error": error, "completedAt": _now()})
    store.put("appNodeCommands", command_id, command)
    return command


def wait_command(command_id: str, timeout: int = COMMAND_TIMEOUT, poll: float = 0.5) -> dict[str, Any]:
    """等节点回结果。

    ``poll`` 默认 0.5s；设备面板实时画面需要更低延迟，调用方传 0.1。
    注意节点侧还有一个轮询周期（助手默认 sleep 2s），这里只能减少平台侧等待，
    真正决定端到端延迟的是节点轮询间隔 —— 面板命令在节点侧也走快速通道。
    """
    deadline = time.time() + max(1, timeout)
    interval = max(0.02, min(float(poll), 1.0))
    while time.time() < deadline:
        command = store.get("appNodeCommands", command_id)
        if not command:
            raise ValueError("命令不存在")
        if command.get("status") == "已完成":
            return command
        time.sleep(interval)
    command = store.get("appNodeCommands", command_id) or {}
    if command.get("status") != "已完成":
        command["status"] = "超时"
        command["error"] = "本地节点执行超时"
        store.put("appNodeCommands", command_id, command)
    return command


def execute(node_id: str, command_type: str, payload: dict[str, Any], timeout: int = COMMAND_TIMEOUT,
            poll: float = 0.5) -> dict[str, Any]:
    return wait_command(create_command(node_id, command_type, payload)["id"], timeout=timeout, poll=poll)
