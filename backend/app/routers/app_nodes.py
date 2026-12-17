"""Maestro 本地节点与设备面板 API。"""
from __future__ import annotations

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import app_nodes, app_recorder, app_scrcpy, app_screen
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


class TouchBody(BaseModel):
    # 坐标是**原图像素**（设备真实分辨率），前端按显示尺寸反算后再传
    x: int = Field(ge=0, le=20000)
    y: int = Field(ge=0, le=20000)


class InputBody(BaseModel):
    x: int = Field(ge=0, le=20000)
    y: int = Field(ge=0, le=20000)
    text: str = Field(min_length=1, max_length=500)


class SwipeBody(BaseModel):
    fromX: int = Field(ge=0, le=20000)
    fromY: int = Field(ge=0, le=20000)
    toX: int = Field(ge=0, le=20000)
    toY: int = Field(ge=0, le=20000)
    durationMs: int = Field(default=300, ge=50, le=5000)


class KeyBody(BaseModel):
    code: str = Field(min_length=1, max_length=24)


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


@router.get("/nodes/pair-codes")
def list_pair_codes(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """列出未过期接入码：超时后可直接查看剩余时间，不必重新生成。"""
    return ok(app_nodes.list_pairing_codes(pid))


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
def next_command(node: dict[str, Any] = Depends(_node), wait: int = 0) -> dict[str, Any]:
    """领取命令。

    ``wait`` 秒内长轮询：没有命令时挂着等，一有就立刻返回。
    设备面板抓帧时用 wait=2，把「创建命令 / 领命令 / 交结果」三次往返
    压成一次等待，实测帧率从 0.65 fps 提到接近 adb 上限（约 2 fps）。
    """
    command = app_nodes.claim_command(node["id"])
    if command or wait <= 0:
        return ok(command)
    deadline = time.time() + min(max(wait, 0), 10)
    while time.time() < deadline:
        time.sleep(0.05)
        command = app_nodes.claim_command(node["id"])
        if command:
            return ok(command)
    return ok(None)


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


# ---------------- 实时画面（fMP4 + MSE）与触控转发 ----------------
@router.get("/devices/{device_id}/panel/live")
async def panel_live(device_id: str, pid: str = Depends(project_scope)) -> StreamingResponse:
    """fMP4 实时画面（浏览器 MediaSource 播放）。

    走 scrcpy-server 的 MediaCodec 硬编码 H.264，实测 30fps 编码、
    浏览器端 readyState=4 正常播放。相比逐帧 screencap（2.59fps）快一个数量级。

    响应体是连续 fMP4 分片（先 init segment，再 media segment），
    前端用 MediaSource.isTypeSupported 判断 codec 后 appendBuffer。
    """
    device = _device_for_project(device_id, pid)
    if device.get("status") != "在线":
        raise HTTPException(409, "设备离线，请先检查本地助手与 USB 连接")

    udid = str(device.get("udid") or "")

    async def generate():
        import queue

        session = app_scrcpy.ScrcpySession(udid=udid)
        ok = await asyncio.to_thread(session.start)
        if not ok:
            note = json.dumps({"error": session.error}, ensure_ascii=False).encode("utf-8")
            yield note
            return

        # 元信息帧：ASTMETA(7) + 长度(4) + JSON
        # 前端按 offset 7 读长度、offset 11 读 JSON。
        meta = json.dumps(session.header, ensure_ascii=False).encode("utf-8")
        yield b"ASTMETA" + len(meta).to_bytes(4, "big") + meta

        # 生成器在独立线程里跑，主协程从队列取分片。
        # 直接 asyncio.to_thread(next, gen) 每次都会新起线程，且生成器状态
        # 在跨线程 next 时不安全，实测会漏帧。
        chunks: queue.Queue[bytes | None] = queue.Queue(maxsize=32)
        stop = threading.Event()

        def worker() -> None:
            try:
                for chunk in app_scrcpy.live_fmp4(session, stop):
                    if stop.is_set():
                        break
                    while True:
                        try:
                            chunks.put(chunk, timeout=0.5)
                            break
                        except queue.Full:
                            if stop.is_set():
                                return
            finally:
                try:
                    chunks.put_nowait(None)
                except queue.Full:
                    pass

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        try:
            while True:
                try:
                    chunk = await asyncio.to_thread(chunks.get, True, 1.0)
                except queue.Empty:
                    if not thread.is_alive():
                        break
                    continue
                if chunk is None:
                    break
                yield chunk
        finally:
            stop.set()
            session.stop()
            thread.join(timeout=3)

    return StreamingResponse(
        generate(),
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/devices/{device_id}/panel/stream")
async def panel_stream(device_id: str, pid: str = Depends(project_scope)) -> StreamingResponse:
    """MJPEG 实时画面（逐帧 screencap，兜底通道）。

    保留原因：fMP4 需要浏览器支持 MSE + H.264（Chrome/Firefox/Edge 都行，
    但部分内嵌 WebView 不行）。MJPEG 兼容性更好，代价是只有约 1fps。
    """
    device = _device_for_project(device_id, pid)
    if device.get("status") != "在线":
        raise HTTPException(409, "设备离线，请先检查本地助手与 USB 连接")
    node_id = str(device.get("nodeId") or "")
    return StreamingResponse(
        app_screen.mjpeg_stream(node_id),
        media_type=f"multipart/x-mixed-replace; boundary={app_screen.BOUNDARY}",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/devices/{device_id}/panel/touch")
def panel_touch(device_id: str, body: TouchBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = _device_for_project(device_id, pid)
    _assert_panel_idle(device)
    command = app_screen.touch(str(device["nodeId"]), body.x, body.y)
    _record_panel(pid, device, "tap", {"x": body.x, "y": body.y})
    return ok({"commandId": command.get("id"), "status": command.get("status"),
               "error": command.get("error") or ""})


@router.post("/devices/{device_id}/panel/input")
def panel_input(device_id: str, body: InputBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = _device_for_project(device_id, pid)
    _assert_panel_idle(device)
    command = app_screen.input_text(str(device["nodeId"]), body.x, body.y, body.text)
    _record_panel(pid, device, "input", {"x": body.x, "y": body.y, "text": body.text})
    return ok({"commandId": command.get("id"), "status": command.get("status"),
               "error": command.get("error") or ""})


@router.post("/devices/{device_id}/panel/swipe")
def panel_swipe(device_id: str, body: SwipeBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = _device_for_project(device_id, pid)
    _assert_panel_idle(device)
    command = app_screen.swipe(str(device["nodeId"]), body.fromX, body.fromY,
                               body.toX, body.toY, body.durationMs)
    _record_panel(pid, device, "swipe", {"fromX": body.fromX, "fromY": body.fromY,
                                         "toX": body.toX, "toY": body.toY})
    return ok({"commandId": command.get("id"), "status": command.get("status"),
               "error": command.get("error") or ""})


def _record_panel(pid: str, device: dict[str, Any], action: str, payload: dict[str, Any]) -> None:
    """录制开启时把面板操作落进录制；失败不影响面板操作本身。"""
    try:
        app_recorder.record(pid, device, action, payload)
    except Exception:  # noqa: BLE001
        pass


@router.post("/devices/{device_id}/panel/key")
def panel_key(device_id: str, body: KeyBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = _device_for_project(device_id, pid)
    _assert_panel_idle(device)
    command = app_screen.key(str(device["nodeId"]), body.code)
    return ok({"commandId": command.get("id"), "status": command.get("status"),
               "error": command.get("error") or ""})


def _assert_panel_idle(device: dict[str, Any]) -> None:
    """设备正在跑用例时拒绝面板操作，避免人和自动化同时抢设备。"""
    if device.get("status") != "在线":
        raise HTTPException(409, "设备离线，请先检查本地助手与 USB 连接")
    if device.get("occupancy") == "执行中":
        raise HTTPException(409, "设备正在执行用例，请等待执行结束再手动操作")
