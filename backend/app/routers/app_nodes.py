"""Maestro 本地节点与设备面板 API。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from .. import app_nodes
from ..auth import project_editor_scope, project_scope
from ..response import ok
from ..store import store

router = APIRouter(prefix="/app")


class PairCodeBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class PairBody(BaseModel):
    code: str = Field(min_length=4, max_length=16)
    name: str = ""
    udid: str = ""
    os: str = "Android"
    platform: str = "Android"
    resolution: str = ""
    kind: str = "真机"
    capabilities: list[str] = Field(default_factory=list)


class HeartbeatBody(BaseModel):
    os: str = ""
    resolution: str = ""
    capabilities: list[str] = Field(default_factory=list)
    remark: str = ""


class CommandBody(BaseModel):
    type: str
    payload: dict[str, Any] = Field(default_factory=dict)


class CommandResultBody(BaseModel):
    status: str = "通过"
    error: str = ""
    artifacts: dict[str, Any] = Field(default_factory=dict)


def _node(node_id: str, authorization: str = Header(default="")) -> dict[str, Any]:
    token = authorization.removeprefix("Bearer ").strip()
    node = store.get("appNodes", node_id)
    if not node or not app_nodes.token_matches(token, node.get("tokenHash", "")):
        raise HTTPException(401, "本地节点令牌无效")
    return node


def _device_for_project(device_id: str, project_id: str) -> dict[str, Any]:
    device = store.get("devices", device_id, project_id)
    if not device or not device.get("nodeId"):
        raise HTTPException(404, "本地 Maestro 设备不存在")
    node = store.get("appNodes", str(device.get("nodeId") or ""))
    if not node or node.get("projectId") != project_id:
        raise HTTPException(403, "设备不属于当前项目")
    return device


@router.get("/nodes")
def list_nodes(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(app_nodes.list_nodes(pid))


class PriorityBody(BaseModel):
    priority: int = Field(ge=-1000, le=1000)


@router.patch("/nodes/{node_id}/priority")
def set_node_priority(node_id: str, body: PriorityBody, _: str = Depends(project_editor_scope)) -> dict[str, Any]:
    try:
        node = app_nodes.set_priority(node_id, body.priority)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return ok({"id": node["id"], "priority": node.get("priority", 0)})


@router.delete("/nodes/{node_id}")
def delete_node(node_id: str, _: str = Depends(project_editor_scope)) -> dict[str, Any]:
    try:
        app_nodes.delete_node(node_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return ok(True)


@router.post("/nodes/pair-codes")
def create_pair_code(body: PairCodeBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    app_nodes.stale_nodes_offline()
    return ok(app_nodes.create_pairing_code(pid, body.name.strip()))


@router.post("/nodes/pair")
def pair(body: PairBody) -> dict[str, Any]:
    try:
        result = app_nodes.pair_node(body.code, body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok(result)


@router.post("/nodes/{node_id}/heartbeat")
def heartbeat(node_id: str, body: HeartbeatBody, node: dict[str, Any] = Depends(_node)) -> dict[str, Any]:
    try:
        return ok(app_nodes.heartbeat(node_id, body.model_dump()))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/nodes/{node_id}/commands")
def next_command(node: dict[str, Any] = Depends(_node)) -> dict[str, Any]:
    command = app_nodes.claim_command(node["id"])
    return ok(command)


@router.post("/nodes/{node_id}/commands/{command_id}/result")
def command_result(node_id: str, command_id: str, body: CommandResultBody,
                   node: dict[str, Any] = Depends(_node)) -> dict[str, Any]:
    if len(str(body.model_dump())) > 15 * 1024 * 1024:
        raise HTTPException(413, "命令结果超过 15MB，请减少截图或日志")
    try:
        return ok(app_nodes.finish_command(node_id, command_id, body.model_dump(), body.error))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/devices/{device_id}/panel/commands")
def panel_command(device_id: str, body: CommandBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    if body.type not in {"screenshot", "hierarchy", "click", "input", "assert"}:
        raise HTTPException(400, "设备面板不支持该命令")
    device = _device_for_project(device_id, pid)
    if device.get("status") != "在线":
        raise HTTPException(409, "设备离线，请先检查本地助手与 USB 连接")
    if device.get("occupancy") == "执行中":
        raise HTTPException(409, "设备正在执行用例，请等待执行结束")
    try:
        return ok(app_nodes.create_command(str(device["nodeId"]), body.type, body.payload))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/devices/{device_id}/panel/commands/{command_id}")
def panel_command_result(device_id: str, command_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    _device_for_project(device_id, pid)
    command = store.get("appNodeCommands", command_id, pid)
    if not command or command.get("deviceId") != device_id:
        raise HTTPException(404, "设备面板命令不存在")
    return ok(command)
