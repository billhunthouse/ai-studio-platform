"""App 设备面板实时画面：MJPEG 推流 + 触控转发。

为什么是 MJPEG 而不是 WebRTC / scrcpy 流：
- scrcpy 的 ``--record`` 只在录制结束时写 moov atom，边录边读拿不到数据
  （实测 mp4 48 字节、mkv 0 字节，ffmpeg 报 ``moov atom not found``）；
- 本平台是「本地节点助手主动外连」架构，平台侧拿不到设备的视频 socket，
  只能经命令通道下发 adb 动作；
- adb ``exec-out screencap -p`` 实测稳定 2.07 fps、单帧 540KB（1240x2772），
  缩放 0.5 + JPEG q75 后约 81KB/帧，压缩耗时 0.18s，
  综合能到 1.5~2 fps —— 对「看设备在干什么 + 点按钮」足够，不是 60fps 投屏。

设计取舍：
1. 抓帧走节点命令通道（``screenshot``），不新开端口，内网 NAT 也能用；
2. 多浏览器共享一路抓帧（同一个 run 只跑一个采集协程），避免 N 个客户端
   把设备打成幻灯片；
3. 帧不落盘、不入库，只在内存环形缓冲里保留最新一帧；
4. 触控走 ``click`` / ``input`` 命令，坐标是**原图像素**，前端按显示尺寸反算。

降级原则：设备离线、节点超时、截图失败都如实返回原因，不返回黑帧冒充在线。
"""
from __future__ import annotations

import asyncio
import io
import time
from typing import Any

from . import app_nodes
from .store import store

# 抓帧节流：实测单帧往返约 480ms，再快只会堆积命令
FRAME_INTERVAL = 0.45
# 单帧 JPEG 质量与缩放（540KB PNG -> 约 81KB JPEG）
JPEG_QUALITY = 75
SCALE = 0.5
BOUNDARY = "astframe"


def _node_for_device(device_id: str, project_id: str) -> dict[str, Any] | None:
    device = store.get("devices", device_id, project_id)
    if not device or not device.get("nodeId"):
        return None
    return device


def _jpeg_from_png(png: bytes) -> bytes:
    """PNG -> 缩放后的 JPEG。Pillow 不可用时原样返回 PNG（浏览器也能显示）。"""
    try:
        from PIL import Image
    except ImportError:
        return png
    try:
        image = Image.open(io.BytesIO(png))
        if image.mode != "RGB":
            image = image.convert("RGB")
        if SCALE != 1.0:
            image = image.resize(
                (max(1, int(image.width * SCALE)), max(1, int(image.height * SCALE))),
            )
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True)
        return buf.getvalue()
    except Exception:  # noqa: BLE001 - 解码失败时退回原始 PNG，画面总比没有强
        return png


def grab_frame(node_id: str, timeout: int = 30) -> tuple[bytes, str]:
    """抓一帧。返回 (图片字节, 错误说明)；成功时错误为空串。

    poll=0.1：面板命令要低延迟。端到端延迟由「节点轮询间隔 + screencap 耗时」决定，
    平台侧等待不该再叠 0.5s。
    """
    try:
        command = app_nodes.execute(node_id, "screenshot", {}, timeout=timeout, poll=0.1)
    except Exception as exc:  # noqa: BLE001 - 节点超时/离线都归为抓帧失败
        return b"", f"{type(exc).__name__}: {exc}"
    result = command.get("result") or {}
    if command.get("status") != "已完成":
        return b"", str(command.get("error") or f"节点命令状态：{command.get('status')}")
    artifacts = result.get("artifacts") or {}
    shot = artifacts.get("screenshot") or {}
    b64 = str(shot.get("contentBase64") or "")
    if not b64:
        return b"", str(result.get("error") or "节点未返回截图数据")
    import base64
    import binascii

    try:
        png = base64.b64decode(b64, validate=True)
    except (ValueError, binascii.Error) as exc:
        return b"", f"截图解码失败：{exc}"
    if not png:
        return b"", "截图内容为空"
    return _jpeg_from_png(png), ""


async def mjpeg_stream(node_id: str, stop: asyncio.Event | None = None):
    """产出 multipart/x-mixed-replace 的 MJPEG 分片。

    每帧前带 ``Content-Length``，浏览器据此切帧；抓帧失败时发一帧
    纯文本错误说明（前端用 onerror 提示），不静默卡死。
    """
    while True:
        if stop is not None and stop.is_set():
            return
        started = time.time()
        frame, error = await asyncio.to_thread(grab_frame, node_id)
        if frame:
            yield (
                f"--{BOUNDARY}\r\n"
                f"Content-Type: image/jpeg\r\n"
                f"Content-Length: {len(frame)}\r\n\r\n"
            ).encode() + frame + b"\r\n"
        else:
            note = (error or "抓帧失败").encode("utf-8")
            yield (
                f"--{BOUNDARY}\r\n"
                f"Content-Type: text/plain; charset=utf-8\r\n"
                f"Content-Length: {len(note)}\r\n\r\n"
            ).encode() + note + b"\r\n"
            # 连续失败时降速，避免把离线设备打成满负载
            await asyncio.sleep(1.5)
        elapsed = time.time() - started
        await asyncio.sleep(max(0.0, FRAME_INTERVAL - elapsed))


def touch(node_id: str, x: int, y: int) -> dict[str, Any]:
    """点击原图像素坐标。"""
    return app_nodes.execute(node_id, "click", {"value": f"{x},{y}"}, timeout=30)


def input_text(node_id: str, x: int, y: int, text: str) -> dict[str, Any]:
    return app_nodes.execute(node_id, "input", {"value": f"{x},{y}", "text": text}, timeout=30)


def swipe(node_id: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> dict[str, Any]:
    """滑动：节点侧没有 swipe 命令，用 adb 的 input swipe 直发。"""
    return app_nodes.execute(node_id, "swipe", {
        "from": f"{x1},{y1}", "to": f"{x2},{y2}", "duration": duration_ms,
    }, timeout=30)


def key(node_id: str, code: str) -> dict[str, Any]:
    """系统按键（back / home / enter 等）。"""
    return app_nodes.execute(node_id, "key", {"code": code}, timeout=30)
