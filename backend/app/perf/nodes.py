"""压测节点管理（row35）：接入码、心跳、能力上报、分片调度。

与 ``app_nodes.py`` 的区别：
- ``app_nodes`` 管的是 **App 设备节点**（Maestro 跑手机），命令类型限定在设备面板语义；
- 本模块管的是 **压测执行节点**（跑 k6 的机器），能力字段是 ``maxVus`` / ``k6Version`` /
  ``engines``，命令是 ``run_k6`` / ``stop_k6``，并且要做**分片调度与结果合并**。

设计要点：
1. 节点由用户机器上的压测助手主动外连，平台不反向连入（与 app_nodes 同构）；
2. 令牌只存 SHA-256 摘要，接入码一次性使用；
3. 心跳超时即视为离线，调度时跳过；
4. 分片按在线节点 ``maxVus`` 加权分配，最后按样本数加权合并分位数 —— 不能简单平均，
   否则小分片的 P95 会被大分片淹没。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import UTC, datetime
from typing import Any

from ..store import store

NODES = "perfNodes"
PAIR_CODES = "perfNodePairCodes"
COMMANDS = "perfNodeCommands"
SHARDS = "perfShards"

PAIR_CODE_TTL = 10 * 60
HEARTBEAT_TTL = 45
COMMAND_TIMEOUT = 3600
DEFAULT_MAX_VUS = 100


def _now() -> str:
    return datetime.now(UTC).isoformat()


def token_digest(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def token_matches(token: str, digest: str) -> bool:
    return bool(token and digest) and hmac.compare_digest(token_digest(token), str(digest or ""))


# ---------------- 接入码 ----------------

def _clamp_vus(value: Any, fallback: int = DEFAULT_MAX_VUS) -> int:
    """把 maxVus 收敛到 [1, 100000]。

    注意不能用 ``value or fallback``：显式传 0 是「用户想设成 0」，
    应被 clamp 到 1，而不是静默变成默认值。只有 None / 空串才走 fallback。
    """
    if value is None or value == "":
        return fallback
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(1, min(number, 100000))


def create_pairing_code(project_id: str, name: str, max_vus: int = DEFAULT_MAX_VUS) -> dict[str, Any]:
    """生成一次性接入码。max_vus 是管理员声明的节点并发上限，配对后可由心跳更新。"""
    code = secrets.token_hex(3).upper()
    code_id = f"PPC-{secrets.token_hex(6)}"
    record = {
        "id": code_id,
        "projectId": project_id,
        "name": name,
        "maxVus": _clamp_vus(max_vus),
        "codeHash": token_digest(code),
        "expiresAt": time.time() + PAIR_CODE_TTL,
        "createdAt": _now(),
    }
    store.put(PAIR_CODES, code_id, record)
    return {"code": code, "expiresInSeconds": PAIR_CODE_TTL, "name": name, "maxVus": record["maxVus"]}


def pair_node(code: str, info: dict[str, Any]) -> dict[str, Any]:
    """用接入码换取节点令牌。接入码一次性，用后即删。"""
    raw = str(code or "").strip().upper()
    matched = next((item for item in store.all(PAIR_CODES)
                    if token_matches(raw, item.get("codeHash", ""))), None)
    if not matched:
        raise ValueError("接入码无效")
    if float(matched.get("expiresAt") or 0) < time.time():
        store.delete(PAIR_CODES, matched["id"])
        raise ValueError("接入码已过期")

    store.delete(PAIR_CODES, matched["id"])
    node_id = f"PNODE-{secrets.token_hex(6)}"
    token = f"pnt_{secrets.token_urlsafe(36)}"
    engines = info.get("engines") or ["k6"]
    if not isinstance(engines, list):
        engines = [str(engines)]
    node = {
        "id": node_id,
        "projectId": matched["projectId"],
        "name": str(info.get("name") or matched["name"]),
        "tokenHash": token_digest(token),
        "host": str(info.get("host") or ""),
        "os": str(info.get("os") or ""),
        "arch": str(info.get("arch") or ""),
        "k6Version": str(info.get("k6Version") or ""),
        "engines": engines,
        "maxVus": _clamp_vus(info.get("maxVus"), int(matched.get("maxVus") or DEFAULT_MAX_VUS)),
        "status": "在线",
        "busy": False,
        "lastHeartbeat": _now(),
        "lastHeartbeatEpoch": time.time(),
        "pairedAt": _now(),
        "totalCommands": 0,
        "failedCommands": 0,
    }
    store.put(NODES, node_id, node)
    return {"nodeId": node_id, "token": token, "node": _public(node)}


# ---------------- 心跳 / 列表 ----------------

def _public(node: dict[str, Any]) -> dict[str, Any]:
    """对外不暴露 tokenHash。"""
    return {k: v for k, v in node.items() if k != "tokenHash"}


def _is_online(node: dict[str, Any], now: float | None = None) -> bool:
    moment = now if now is not None else time.time()
    return (moment - float(node.get("lastHeartbeatEpoch") or 0)) <= HEARTBEAT_TTL


def heartbeat(node_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """节点心跳：刷新在线状态，可按需更新能力（maxVus / k6Version / engines）。"""
    node = store.get(NODES, node_id)
    if not node:
        raise ValueError("节点不存在")
    patch: dict[str, Any] = {
        "lastHeartbeat": _now(),
        "lastHeartbeatEpoch": time.time(),
        "status": "在线",
    }
    if payload.get("maxVus") is not None:
        patch["maxVus"] = _clamp_vus(payload["maxVus"], int(node.get("maxVus") or DEFAULT_MAX_VUS))
    for key in ("k6Version", "engines", "os", "arch", "host"):
        if payload.get(key) not in (None, ""):
            patch[key] = payload[key]
    if payload.get("busy") is not None:
        patch["busy"] = bool(payload["busy"])
    store.put(NODES, node_id, {**node, **patch})
    return {"ok": True, "serverTime": _now(), "heartbeatTtl": HEARTBEAT_TTL}


def list_nodes(project_id: str | None = None) -> list[dict[str, Any]]:
    """节点列表，附带实时在线判定（心跳超时即离线，不依赖库里的 status 字段）。"""
    moment = time.time()
    rows: list[dict[str, Any]] = []
    for raw in store.all(NODES, project_id):
        node = _public(raw)
        online = _is_online(raw, moment)
        node["status"] = "在线" if online else "离线"
        node["idleSeconds"] = int(moment - float(raw.get("lastHeartbeatEpoch") or 0))
        rows.append(node)
    rows.sort(key=lambda n: (n["status"] != "在线", -int(n.get("maxVus") or 0)))
    return rows


def node_stats(project_id: str | None = None) -> dict[str, Any]:
    """节点总览：在线数、总并发上限、引擎分布。"""
    nodes = list_nodes(project_id)
    online = [n for n in nodes if n["status"] == "在线"]
    engines: dict[str, int] = {}
    for node in online:
        for engine in node.get("engines") or []:
            engines[str(engine)] = engines.get(str(engine), 0) + 1
    return {
        "total": len(nodes),
        "online": len(online),
        "offline": len(nodes) - len(online),
        "busy": sum(1 for n in online if n.get("busy")),
        "totalMaxVus": sum(int(n.get("maxVus") or 0) for n in online),
        "engines": engines,
    }


def remove_node(node_id: str) -> bool:
    node = store.get(NODES, node_id)
    if not node:
        return False
    store.delete(NODES, node_id)
    return True


# ---------------- 分片调度 ----------------

def plan_shards(vus: int, project_id: str, *, engine: str = "k6") -> list[dict[str, Any]]:
    """按在线节点 maxVus 加权切分并发。

    返回每片 ``{nodeId, nodeName, vus}``；无可用节点时返回空列表，由调用方如实报错。
    分配算法：按 maxVus 占比分配，余数给容量最大的节点，保证每片至少 1 VU。
    """
    total = max(1, int(vus or 1))
    candidates = [
        n for n in list_nodes(project_id)
        if n["status"] == "在线" and engine in (n.get("engines") or [])
    ]
    if not candidates:
        return []

    capacity = sum(int(n.get("maxVus") or 0) for n in candidates)
    if capacity <= 0:
        return []

    shards: list[dict[str, Any]] = []
    allocated = 0
    for index, node in enumerate(candidates):
        node_max = int(node.get("maxVus") or 0)
        if index == len(candidates) - 1:
            share = total - allocated
        else:
            share = int(total * node_max / capacity)
        # 不能超过节点自身容量
        share = min(max(1, share), node_max)
        if share <= 0:
            continue
        shards.append({
            "nodeId": node["id"],
            "nodeName": node.get("name") or node["id"],
            "vus": share,
            "maxVus": node_max,
        })
        allocated += share

    # 并发超过总容量时按容量封顶，并如实标记 requestedVsGranted
    if allocated < total:
        for shard in shards:
            shard["capped"] = True
    return shards


def create_run_shards(run_id: str, vus: int, project_id: str, *, engine: str = "k6") -> dict[str, Any]:
    """为一次压测执行创建分片记录，并把命令下发到各节点队列。"""
    shards = plan_shards(vus, project_id, engine=engine)
    if not shards:
        return {
            "ok": False,
            "reason": f"没有在线且支持 {engine} 的压测节点，请先接入节点或降低要求",
            "shards": [],
        }
    moment = time.time()
    created: list[dict[str, Any]] = []
    for index, shard in enumerate(shards):
        command_id = f"PC-{secrets.token_hex(6)}"
        command = {
            "id": command_id,
            "nodeId": shard["nodeId"],
            "type": "run_k6",
            "payload": {"runId": run_id, "shardIndex": index, "vus": shard["vus"], "engine": engine},
            "status": "待领取",
            "createdAt": _now(),
            "createdEpoch": moment,
            "expiresAt": moment + COMMAND_TIMEOUT,
        }
        store.put(COMMANDS, command_id, command)
        record = {
            "id": f"SH-{secrets.token_hex(6)}",
            "runId": run_id,
            "projectId": project_id,
            "nodeId": shard["nodeId"],
            "nodeName": shard["nodeName"],
            "vus": shard["vus"],
            "engine": engine,
            "commandId": command_id,
            "status": "已下发",
            "summary": None,
            "createdAt": _now(),
        }
        store.put(SHARDS, record["id"], record)
        created.append(record)
    return {"ok": True, "shards": created, "requestedVus": vus,
            "grantedVus": sum(s["vus"] for s in created)}


def claim_command(node_id: str) -> dict[str, Any] | None:
    """节点领取一条待执行命令（FIFO，跳过已过期的）。"""
    moment = time.time()
    pending = [c for c in store.all(COMMANDS)
               if c.get("nodeId") == node_id and c.get("status") == "待领取"]
    pending.sort(key=lambda c: float(c.get("createdEpoch") or 0))
    for command in pending:
        if float(command.get("expiresAt") or 0) < moment:
            store.put(COMMANDS, command["id"], {**command, "status": "已过期"})
            continue
        store.put(COMMANDS, command["id"], {
            **command, "status": "执行中", "claimedAt": _now(), "claimedEpoch": moment})
        return {"id": command["id"], "type": command["type"], "payload": command.get("payload") or {}}
    return None


def finish_command(node_id: str, command_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """节点回传执行结果：写命令状态、分片 summary，并累加节点统计。"""
    command = store.get(COMMANDS, command_id)
    if not command:
        raise ValueError("命令不存在")
    if command.get("nodeId") != node_id:
        raise ValueError("命令不属于该节点")
    ok = bool(result.get("ok", True))
    store.put(COMMANDS, command_id, {
        **command,
        "status": "完成" if ok else "失败",
        "finishedAt": _now(),
        "result": result,
    })
    # 回写分片 summary
    shard = next((s for s in store.all(SHARDS) if s.get("commandId") == command_id), None)
    if shard:
        store.put(SHARDS, shard["id"], {
            **shard,
            "status": "完成" if ok else "失败",
            "summary": result.get("summary") or {},
            "finishedAt": _now(),
        })
    node = store.get(NODES, node_id)
    if node:
        store.put(NODES, node_id, {
            **node,
            "busy": False,
            "totalCommands": int(node.get("totalCommands") or 0) + 1,
            "failedCommands": int(node.get("failedCommands") or 0) + (0 if ok else 1),
        })
    return {"ok": True, "commandId": command_id, "shardId": shard["id"] if shard else ""}


def run_shards(run_id: str) -> list[dict[str, Any]]:
    return [s for s in store.all(SHARDS) if s.get("runId") == run_id]


def _weighted_percentile(items: list[tuple[int, float]], pct: float) -> float:
    """按样本数加权的分位数。

    ``items`` 是 ``[(samples, p95_value), ...]``。合并多个分片的分位数不能取算术平均，
    否则样本少的分片会被高估。这里按样本数做加权插值，与 Prometheus 的
    histogram_quantile 思路一致（同一分位数跨分片加权）。
    """
    total = sum(samples for samples, _ in items)
    if total <= 0:
        return 0.0
    target = total * (pct / 100.0)
    running = 0.0
    for samples, value in sorted(items, key=lambda x: x[1]):
        running += samples
        if running >= target:
            return float(value)
    return float(items[-1][1]) if items else 0.0


def merge_shards(run_id: str) -> dict[str, Any]:
    """合并一次压测全部分片的结果。

    合并口径：
    - ``samples`` / ``iterations`` / ``http_reqs`` 直接求和；
    - ``p90/p95/p99`` 按样本数加权（不是算术平均）；
    - ``errorRate`` 按总请求数加权；
    - ``tps`` 求和（各分片并行，总吞吐是相加）；
    - 任一分片失败则整体标记 ``partial``，并列出失败分片。
    """
    shards = run_shards(run_id)
    if not shards:
        return {"runId": run_id, "complete": False, "reason": "没有分片记录"}

    done = [s for s in shards if s.get("status") == "完成"]
    failed = [s for s in shards if s.get("status") == "失败"]
    pending = [s for s in shards if s.get("status") not in ("完成", "失败")]

    summaries = [(int((s.get("summary") or {}).get("samples") or 0), s.get("summary") or {})
                 for s in done]
    samples = sum(n for n, _ in summaries)
    iterations = sum(int(sm.get("iterations") or 0) for _, sm in summaries)
    http_reqs = sum(int(sm.get("http_reqs") or 0) for _, sm in summaries)
    tps = sum(float(sm.get("tps") or 0) for _, sm in summaries)
    failed_reqs = sum(float(sm.get("errorRate") or 0) / 100.0 * int(sm.get("http_reqs") or 0)
                      for _, sm in summaries)

    def weighted(key: str) -> float:
        items = [(n, float(sm.get(key) or 0)) for n, sm in summaries if n > 0]
        return round(_weighted_percentile(items, float(key[1:])), 1) if items else 0.0

    return {
        "runId": run_id,
        "complete": not pending,
        "shardCount": len(shards),
        "doneCount": len(done),
        "failedCount": len(failed),
        "pendingCount": len(pending),
        "failedShards": [{"id": s["id"], "nodeName": s.get("nodeName")} for s in failed],
        "samples": samples,
        "iterations": iterations,
        "httpReqs": http_reqs,
        "tps": round(tps, 2),
        "errorRate": round(failed_reqs * 100 / http_reqs, 2) if http_reqs else 0.0,
        "p90": weighted("p90"),
        "p95": weighted("p95"),
        "p99": weighted("p99"),
        "vus": sum(int(s.get("vus") or 0) for s in shards),
        "partial": bool(failed or pending),
    }
