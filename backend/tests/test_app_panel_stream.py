"""设备面板实时画面（MJPEG）与触控转发的回归测试。

覆盖 2026-12-12 实测踩到的真实问题：

1. backend venv 缺 Pillow 时 ``_jpeg_from_png`` 静默退回原 PNG，
   单帧 540KB 把帧率打到 0.4fps —— 必须有压缩生效的断言。
2. 节点固定 sleep 2s 轮询，面板命令每帧多等 1~2s；改成长轮询 +
   自适应退避后帧率接近 adb 上限。
3. ``swipe`` / ``key`` 是新增命令，按键必须走白名单，
   否则任意 keyevent 都能注入。
4. 触控坐标是设备原图像素，实时流是 0.5 缩放，前端必须按 naturalWidth 反算。
"""
from __future__ import annotations

import importlib.util
import io
from pathlib import Path

import pytest

from app import app_screen


def _node_module():
    node_py = Path(__file__).resolve().parents[1] / "tools" / "maestro_node.py"
    spec = importlib.util.spec_from_file_location("maestro_node_screen_test", node_py)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


# ---------------- 帧压缩 ----------------
def _png_bytes(width: int = 400, height: int = 900) -> bytes:
    from PIL import Image

    image = Image.new("RGB", (width, height), (40, 120, 200))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def test_frame_is_compressed_to_jpeg():
    """PNG 必须被转成 JPEG 并缩放，否则每帧 540KB 帧率上不去。"""
    png = _png_bytes()
    out = app_screen._jpeg_from_png(png)
    assert out.startswith(b"\xff\xd8"), "输出应是 JPEG（SOI 标记）"
    assert len(out) < len(png), "压缩后应比原 PNG 小"


def test_frame_scaled_to_half():
    """SCALE=0.5：1240x2772 -> 620x1386，前端按这个尺寸显示。"""
    from PIL import Image

    out = app_screen._jpeg_from_png(_png_bytes(400, 900))
    image = Image.open(io.BytesIO(out))
    assert image.width == 200
    assert image.height == 450


def test_scale_and_quality_constants():
    """参数是性能取舍，改动要有意识：再大就压不住延迟。"""
    assert 0 < app_screen.SCALE <= 1.0
    assert 50 <= app_screen.JPEG_QUALITY <= 95
    assert app_screen.FRAME_INTERVAL > 0


def test_bad_png_falls_back_to_original():
    """解不出来的数据原样返回，不抛异常打断整条流。"""
    junk = b"not-an-image"
    assert app_screen._jpeg_from_png(junk) == junk


# ---------------- 抓帧失败要如实说明 ----------------
def test_grab_frame_reports_offline_node(monkeypatch):
    """节点异常时返回错误说明，不返回空帧冒充在线。"""
    def boom(*_a, **_k):
        raise RuntimeError("本地节点不在线")

    monkeypatch.setattr(app_screen.app_nodes, "execute", boom)
    frame, error = app_screen.grab_frame("NODE-X")
    assert frame == b""
    assert "本地节点不在线" in error


def test_grab_frame_reports_timeout_status(monkeypatch):
    monkeypatch.setattr(app_screen.app_nodes, "execute",
                        lambda *a, **k: {"status": "超时", "error": "本地节点执行超时"})
    frame, error = app_screen.grab_frame("NODE-X")
    assert frame == b""
    assert "超时" in error


def test_grab_frame_reports_missing_screenshot(monkeypatch):
    monkeypatch.setattr(app_screen.app_nodes, "execute",
                        lambda *a, **k: {"status": "已完成", "result": {"artifacts": {}}})
    frame, error = app_screen.grab_frame("NODE-X")
    assert frame == b""
    assert "截图" in error


def test_grab_frame_returns_jpeg_on_success(monkeypatch):
    import base64

    png = _png_bytes()
    monkeypatch.setattr(app_screen.app_nodes, "execute", lambda *a, **k: {
        "status": "已完成",
        "result": {"artifacts": {"screenshot": {"contentBase64": base64.b64encode(png).decode()}}},
    })
    frame, error = app_screen.grab_frame("NODE-X")
    assert error == ""
    assert frame.startswith(b"\xff\xd8")


# ---------------- 节点命令：swipe / key ----------------
def test_node_swipe_uses_adb_input_swipe(monkeypatch):
    module = _node_module()
    calls: list[list[str]] = []
    monkeypatch.setattr(module, "adb_path", lambda: "adb")
    monkeypatch.setattr(module, "run_cmd", lambda args, timeout=30: calls.append(args) or None)
    module.execute({"udid": "U1"}, {"type": "swipe", "payload": {
        "from": "620,1800", "to": "620,700", "duration": 300}})
    flat = " ".join(calls[-1])
    assert "swipe" in flat and "620" in flat and "700" in flat


def test_node_key_whitelist_accepts_back(monkeypatch):
    module = _node_module()
    calls: list[list[str]] = []
    monkeypatch.setattr(module, "adb_path", lambda: "adb")
    monkeypatch.setattr(module, "run_cmd", lambda args, timeout=30: calls.append(args) or None)
    module.execute({"udid": "U1"}, {"type": "key", "payload": {"code": "back"}})
    assert "KEYCODE_BACK" in " ".join(calls[-1])


def test_node_key_whitelist_rejects_injection(monkeypatch):
    """任意 keyevent / shell 片段必须被拒，不能透传到 adb。"""
    module = _node_module()
    monkeypatch.setattr(module, "adb_path", lambda: "adb")
    monkeypatch.setattr(module, "run_cmd", lambda args, timeout=30: None)
    with pytest.raises(ValueError, match="不支持的按键"):
        module.execute({"udid": "U1"}, {"type": "key", "payload": {"code": "rm -rf /"}})


def test_node_run_node_uses_long_poll():
    """节点必须用 wait=2 长轮询，否则每帧多等 1~2s。"""
    node_py = Path(__file__).resolve().parents[1] / "tools" / "maestro_node.py"
    source = node_py.read_text(encoding="utf-8")
    assert "/commands?wait=2" in source
    # 固定 sleep 2 的老实现必须已经不在
    assert "time.sleep(2)\n" not in source.split("def run_node", 1)[1].split("def main", 1)[0]


# ---------------- 面板路由契约 ----------------
def test_panel_routes_registered():
    """流 / 触控 / 滑动 / 按键四条路由都要挂上。"""
    from app.routers import app_nodes as router_mod

    paths = {route.path for route in router_mod.router.routes}
    for suffix in ("panel/stream", "panel/touch", "panel/input", "panel/swipe", "panel/key"):
        assert any(p.endswith(suffix) for p in paths), f"缺少路由 {suffix}"


def test_touch_body_rejects_out_of_range():
    """坐标越界要在入参校验就拦掉，别下发到设备再报错。"""
    from app.routers import app_nodes as router_mod

    with pytest.raises(Exception):
        router_mod.TouchBody(x=-1, y=100)
    with pytest.raises(Exception):
        router_mod.TouchBody(x=100, y=999999)


def test_key_body_requires_value():
    from app.routers import app_nodes as router_mod

    with pytest.raises(Exception):
        router_mod.KeyBody(code="")
