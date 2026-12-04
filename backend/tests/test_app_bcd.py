"""App 自动化阶段 B/C/D 单元测试：脚本编译、安全卡点、治理判定与证据落盘。"""
from __future__ import annotations

import ast

import pytest

from app import app_governance, app_media, app_step_compiler


class FakeStore:
    def __init__(self):
        self.data = {}

    def get(self, collection, doc_id, project_id=None):
        return self.data.get((collection, doc_id))

    def put(self, collection, doc_id, value):
        self.data[(collection, doc_id)] = value
        return value

    def all(self, collection, project_id=None):
        return [v for (c, _), v in self.data.items() if c == collection]


def test_compiler_renders_valid_appium_script_with_image_fallback():
    result = app_step_compiler.compile_case({"id": "AC-1", "title": "登录冒烟"}, [
        {"keyword": "launch", "args": {"package": "com.demo.member"}},
        {"keyword": "image", "args": {"template": "avatar.png"}},
        {"keyword": "click", "args": {"value": "540,2280", "locatorStrategy": "坐标"}},
        {"keyword": "assert", "args": {"expected": "首页", "layer": "UI"}},
    ], framework="Appium")
    ast.parse(result["script"])
    assert result["scan"]["verdict"] == "passed"
    assert "activate_app" in result["script"]
    assert "_tap_image(driver, 'avatar.png')" in result["script"]
    assert "driver.tap" in result["script"]
    assert "step_04_hierarchy.xml" in result["script"]
    assert any("临时" in warning for warning in result["warnings"])


def test_compiler_blocks_dangerous_script():
    with pytest.raises(ValueError, match="高危"):
        app_step_compiler.compile_case({"id": "AC-2", "title": "恶意脚本"}, [
            {"keyword": "assert", "args": {"expected": "AKIA1234567890ABCDEF"}},
        ])


def test_compiler_maps_canvas_nodes():
    steps, warnings = app_step_compiler.normalize_steps([
        {"type": "点击", "label": "点登录", "config": "value=id=login, locatorStrategy=语义定位"},
        {"type": "未知节点", "label": "人工处理"},
    ])
    assert steps[0]["keyword"] == "click"
    assert steps[0]["args"]["value"] == "id=login"
    assert steps[1]["keyword"] == "design_check"
    assert warnings


def test_governance_classify_and_flaky_isolation(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(app_governance, "store", fake)
    assert app_governance.classify_failure({"type": "design_check"}, "") == "脚本问题"
    assert app_governance.classify_failure({}, "device offline") == "设备问题"
    assert app_governance.classify_failure({"type": "assert", "status": "失败"}, "") == "产品缺陷"
    for verdict in ("成功", "失败", "成功", "失败"):
        doc = app_governance.update_flaky("FC-1", "登录冒烟", verdict)
    assert doc["isolated"] is True
    assert doc["flips"] == 3


def test_compat_matrix_and_heal_suggestion():
    cells = app_governance.compat_matrix(
        [{"os": "Android 14", "resolution": "1080x2400"}],
        [{"result": "成功", "evidence": {"compatibility": {"os": "Android 14", "resolution": "1080x2400"}}}],
    )
    assert cells[0]["covered"] is True
    assert cells[0]["passed"] == 1
    suggestion = app_governance.heal_suggest(
        {"index": 1},
        '<node text="登录" resource-id="com.demo:id/login" content-desc="登录按钮" />',
    )
    assert suggestion["applied"] is False
    assert suggestion["candidates"][0]["confidence"] >= 0.9


def test_executor_produces_steps_and_evidence(monkeypatch):
    import tempfile
    from pathlib import Path

    from app import app_events, app_executor

    tmp = Path(tempfile.mkdtemp(prefix="app-exec-test-"))
    monkeypatch.setattr(app_media, "MEDIA_ROOT", tmp)
    fake = FakeStore()
    monkeypatch.setattr(app_executor, "store", fake)
    monkeypatch.setattr(app_governance, "store", fake)
    monkeypatch.setattr(app_executor.task_runner, "is_cancelled", lambda _: False)
    monkeypatch.setattr(app_executor, "adapter_mode", lambda *a, **k: "模拟")
    fake.put("devices", "D-TEST", {"id": "D-TEST", "name": "测试机", "status": "在线", "occupancy": "空闲"})
    fake.put("appRuns", "RUN-TEST", {
        "id": "RUN-TEST", "flow": "登录冒烟", "device": "测试机", "result": "排队中",
        "steps": [], "evidence": {},
    })
    task = {"id": "T-TEST", "payload": {
        "runId": "RUN-TEST", "caseId": "FC-TEST", "deviceId": "D-TEST",
        "irSteps": [
            {"keyword": "click", "args": {"value": "id=login", "locatorStrategy": "语义定位"}, "raw": "点击登录"},
            {"keyword": "assert", "args": {"expected": "首页"}, "raw": "断言首页"},
        ],
    }}
    progress = []
    message = app_executor.execute(task, lambda p, m=None: progress.append(p))
    run = fake.get("appRuns", "RUN-TEST")
    assert "成功" in message
    assert run["result"] == "成功"
    assert len(run["steps"]) == 2
    assert len(run["evidence"]["screenshots"]) == 2
    assert len(run["evidence"]["hierarchy"]) == 2
    assert run["evidence"]["adapter"] == "模拟"
    assert run["evidence"]["compatibility"]["resolution"]
    assert fake.get("devices", "D-TEST")["occupancy"] == "空闲"
    assert progress and max(progress) >= 90
    assert [e["type"] for e in app_events.history("RUN-TEST")][-1] == "done"


def test_real_evidence_uses_driver_payload_not_placeholder(monkeypatch):
    import tempfile
    from pathlib import Path

    from app import app_executor

    tmp = Path(tempfile.mkdtemp(prefix="app-evidence-"))
    monkeypatch.setattr(app_media, "MEDIA_ROOT", tmp)

    class FakeDriver:
        def save_screenshot(self, path):
            Path(path).write_bytes(b"\x89PNG\r\n\x1a\nREAL_SHOT")

        @property
        def page_source(self):
            return "<hierarchy><node text='真实页面'/></hierarchy>"

        def get_log(self, kind):
            if kind == "logcat":
                return [{"timestamp": "12:00", "level": "I", "message": "REAL_LOG"}]
            if kind == "performance":
                return [{"message": "GET /api/real"}]
            return []

    shot, hierarchy, log, trace = app_executor._capture_step_evidence(
        FakeDriver(), "RUN-EVID", 1, "通过", "", {"keyword": "click", "args": {}}, 0.5)
    assert shot and "step_01.png" in shot
    assert b"REAL_SHOT" in app_media.file_path("RUN-EVID", "step_01.png").read_bytes()
    assert "真实页面" in app_media.file_path("RUN-EVID", "step_01_hierarchy.xml").read_text()
    assert "REAL_LOG" in app_media.file_path("RUN-EVID", "step_01_device.log").read_text()
    assert "GET /api/real" in app_media.file_path("RUN-EVID", "step_01_trace.json").read_text()


def test_media_placeholder_png_and_path_traversal(monkeypatch):
    import tempfile
    from pathlib import Path

    tmp_path = Path(tempfile.mkdtemp(prefix="app-media-test-"))
    monkeypatch.setattr(app_media, "MEDIA_ROOT", tmp_path)
    url = app_media.write_bytes("RUN-1", "step_01.png", app_media.placeholder_png(1))
    assert "/api/v1/app/media/RUN-1/step_01.png?k=" in url
    assert app_media.file_path("RUN-1", "../secret") is None
    assert app_media.file_path("RUN-1", "step_01.png").read_bytes().startswith(b"\x89PNG")


def test_app_run_media_urls_are_resigned_on_read():
    from app.routers.testing import _resign_app_run_media

    expired = "/api/v1/app/media/AR-TEST/step_01.png?k=1.invalid"
    run = {
        "id": "AR-TEST",
        "evidence": {"screenshots": [expired], "videoUrl": "/other/path.mp4"},
        "steps": [{"index": 1, "screenshotUrl": expired}],
    }
    out = _resign_app_run_media(run)

    shot = out["evidence"]["screenshots"][0]
    assert app_media.verify("AR-TEST", "step_01.png", shot.split("?k=", 1)[1])
    assert app_media.verify("AR-TEST", "step_01.png", out["steps"][0]["screenshotUrl"].split("?k=", 1)[1])
    assert out["evidence"]["videoUrl"] == "/other/path.mp4"
    assert run["evidence"]["screenshots"][0] == expired

