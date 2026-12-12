"""row35 压测节点：接入码、配对、心跳、命令领取/回传、分片合并。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

from ..auth import ROLE_ADMIN, require_roles
from ..perf import nodes as perf_nodes
from ..response import ok

router = APIRouter(prefix="/perf/nodes")


# ---------------- 管理端（需管理员） ----------------

class PairCodeBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    maxVus: int = Field(default=100, ge=1, le=100000)


@router.post("/pair-codes", dependencies=[Depends(require_roles(ROLE_ADMIN))])
def create_pair_code(body: PairCodeBody, pid: str = Query("")) -> dict[str, Any]:
    """生成一次性接入码，交给待接入机器上的压测助手。"""
    return ok(perf_nodes.create_pairing_code(pid, body.name, body.maxVus))


@router.get("", dependencies=[Depends(require_roles(ROLE_ADMIN))])
def list_perf_nodes(pid: str = Query("")) -> dict[str, Any]:
    """节点列表（含实时在线判定）+ 总览统计。"""
    return ok({
        "nodes": perf_nodes.list_nodes(pid or None),
        "stats": perf_nodes.node_stats(pid or None),
    })


@router.delete("/{node_id}", dependencies=[Depends(require_roles(ROLE_ADMIN))])
def remove_perf_node(node_id: str) -> dict[str, Any]:
    if not perf_nodes.remove_node(node_id):
        raise HTTPException(404, "节点不存在")
    return ok({"deleted": node_id})


@router.get("/{node_id}/shards", dependencies=[Depends(require_roles(ROLE_ADMIN))])
def node_shards(node_id: str) -> dict[str, Any]:
    """该节点参与过的分片记录。"""
    from ..store import store

    rows = [s for s in store.all(perf_nodes.SHARDS) if s.get("nodeId") == node_id]
    return ok({"nodeId": node_id, "shards": rows, "count": len(rows)})


@router.post("/plan", dependencies=[Depends(require_roles(ROLE_ADMIN))])
def plan_shards(body: dict[str, Any], pid: str = Query("")) -> dict[str, Any]:
    """预演分片：给定并发，看在当前在线节点上会怎么切（不真下发）。"""
    vus = int(body.get("vus") or 0)
    if vus <= 0:
        raise HTTPException(400, "vus 必须大于 0")
    engine = str(body.get("engine") or "k6")
    shards = perf_nodes.plan_shards(vus, pid, engine=engine)
    return ok({
        "vus": vus,
        "engine": engine,
        "shards": shards,
        "grantedVus": sum(s["vus"] for s in shards),
        "feasible": bool(shards),
    })


# ---------------- 节点端（令牌认证，不走管理员角色） ----------------

class PairBody(BaseModel):
    code: str = Field(min_length=1)
    name: str = ""
    host: str = ""
    os: str = ""
    arch: str = ""
    k6Version: str = ""
    engines: list[str] = Field(default_factory=lambda: ["k6"])
    maxVus: int = Field(default=100, ge=1, le=100000)


@router.post("/pair")
def pair(body: PairBody) -> dict[str, Any]:
    """用接入码换节点令牌。接入码一次性。"""
    try:
        return ok(perf_nodes.pair_node(body.code, body.model_dump()))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _node_auth(node_id: str, x_node_token: str) -> dict[str, Any]:
    """节点令牌校验。失败统一 401，不区分「不存在」与「令牌错」，避免枚举节点。"""
    from ..store import store

    node = store.get(perf_nodes.NODES, node_id)
    if not node or not perf_nodes.token_matches(x_node_token, node.get("tokenHash", "")):
        raise HTTPException(401, "节点令牌无效")
    return node


class HeartbeatBody(BaseModel):
    maxVus: int | None = None
    k6Version: str = ""
    engines: list[str] | None = None
    os: str = ""
    arch: str = ""
    host: str = ""
    busy: bool | None = None


@router.post("/{node_id}/heartbeat")
def heartbeat(
    node_id: str,
    body: HeartbeatBody,
    x_node_token: str = Header(default="", alias="X-Node-Token"),
) -> dict[str, Any]:
    _node_auth(node_id, x_node_token)
    try:
        return ok(perf_nodes.heartbeat(node_id, body.model_dump(exclude_none=True)))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/{node_id}/commands")
def claim_command(
    node_id: str,
    x_node_token: str = Header(default="", alias="X-Node-Token"),
) -> dict[str, Any]:
    """领取一条待执行命令；没有待执行时返回 command=null（节点据此决定轮询间隔）。"""
    _node_auth(node_id, x_node_token)
    return ok({"command": perf_nodes.claim_command(node_id)})


@router.post("/{node_id}/commands/{command_id}/result")
def finish_command(
    node_id: str,
    command_id: str,
    body: dict[str, Any],
    x_node_token: str = Header(default="", alias="X-Node-Token"),
) -> dict[str, Any]:
    """回传命令执行结果（含 summary，供合并分片）。"""
    _node_auth(node_id, x_node_token)
    try:
        return ok(perf_nodes.finish_command(node_id, command_id, body))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------------- 分片合并（管理端） ----------------

@router.get("/runs/{run_id}/shards", dependencies=[Depends(require_roles(ROLE_ADMIN))])
def run_shards(run_id: str) -> dict[str, Any]:
    """某次压测的全部分片 + 合并结果。"""
    return ok({
        "runId": run_id,
        "shards": perf_nodes.run_shards(run_id),
        "merged": perf_nodes.merge_shards(run_id),
    })


@router.post("/runs/{run_id}/shards", dependencies=[Depends(require_roles(ROLE_ADMIN))])
def create_run_shards(body: dict[str, Any], run_id: str, pid: str = Query("")) -> dict[str, Any]:
    """为一次压测创建分片并下发命令。无可用节点时如实返回 ok=false。"""
    vus = int(body.get("vus") or 0)
    if vus <= 0:
        raise HTTPException(400, "vus 必须大于 0")
    engine = str(body.get("engine") or "k6")
    result = perf_nodes.create_run_shards(run_id, vus, pid, engine=engine)
    if not result.get("ok"):
        raise HTTPException(409, result.get("reason") or "无法创建分片")
    return ok(result)
