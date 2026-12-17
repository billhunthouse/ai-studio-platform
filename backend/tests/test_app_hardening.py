"""App 自动化加固（2026-12-17）：重启清扫、看门狗、元素等待、重试、占位符拦截、
断言分层、视觉基线像素比对、危险命令确认、shell 审计、权限闸、JUnit 导出。"""
from __future__ import annotations

import tempfile
import time
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from app import app_executor, app_governance, app_media, app_root, app_step_compiler
from app.routers import app_runner as router


class FakeStore:
    def __init__(self, data: dict | None = None):
        self.data: dict[tuple[str, str], dict] = dict(data or {})

    def get(self, collection, doc_id, project_id=None):
        return self.data.get((collection, doc_id))

    def put(self, collection, doc_id, value):
        self.data[(collection, doc_id)] = value
        return value

    def all(self, collection, project_id=None):
        return [v for (c, _), v in self.data.items() if c == collection]


# ---------------- 重启清扫 / 看门狗 ----------------
def test_reconcile_on_startup_resets_stuck_runs_and_devices(monkeypatch):
    fake = FakeStore({
        ("appRuns", "AR-1"): {"id": "AR-1", "status": "执行中", "result": "执行中", "deviceId": "D-1"},
        ("appRuns", "AR-2"): {"id": "AR-2", "status": "排队中", "result": "排队中"},
        ("appRuns", "AR-3"): {"id": "AR-3", "status": "已完成", "result": "成功"},
        ("devices", "D-1"): {"id": "D-1", "occupancy": "执行中", "currentRun": "x", "remaining": "执行中"},
        ("appNodeCommands", "C-1"): {"id": "C-1", "status": "执行中"},
    })
    monkeypatch.setattr(app_executor, "store", fake)
    count = app_executor.reconcile_on_startup()
    assert count == 2
    assert fake.get("appRuns", "AR-1")["status"] == "失败"
    assert "服务重启" in fake.get("appRuns", "AR-1")["note"]
    assert fake.get("appRuns", "AR-2")["status"] == "失败"
    assert fake.get("appRuns", "AR-3")["status"] == "已完成"
    assert fake.get("devices", "D-1")["occupancy"] == "空闲"
    assert fake.get("appNodeCommands", "C-1")["status"] == "超时"


def test_watch_stale_runs_fails_only_stale(monkeypatch):
    now = time.time()
    fake = FakeStore({
        ("appRuns", "AR-OLD"): {"id": "AR-OLD", "status": "执行中", "deviceId": "D-1",
                                 "updatedAtEpoch": now - app_executor.RUN_STALE_SECONDS - 10},
        ("appRuns", "AR-NEW"): {"id": "AR-NEW", "status": "执行中", "deviceId": "D-1", "updatedAtEpoch": now},
        ("devices", "D-1"): {"id": "D-1", "occupancy": "执行中"},
    })
    monkeypatch.setattr(app_executor, "store", fake)
    assert app_executor.watch_stale_runs(now) == 1
    assert fake.get("appRuns", "AR-OLD")["status"] == "失败"
    assert "看门狗" in fake.get("appRuns", "AR-OLD")["note"]
    assert fake.get("appRuns", "AR-NEW")["status"] == "执行中"
    assert fake.get("devices", "D-1")["occupancy"] == "空闲"


# ---------------- 元素等待 / 重试 ----------------
class FlakyDriver:
    def __init__(self, fail_times: int):
        self.fail_times = fail_times
        self.calls = 0

    def find_element(self, *_args):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("no such element")
        return "HIT"

    def find_elements(self, *_args):
        return []


def test_find_with_wait_polls_until_element_appears():
    driver = FlakyDriver(fail_times=2)
    assert app_executor._find_with_wait(driver, "id=btn", timeout=2.0) == "HIT"
    assert driver.calls == 3


def test_normalize_steps_carries_retry():
    steps, _ = app_step_compiler.normalize_steps([
        {"keyword": "click", "args": {"value": "text=语料"}, "raw": "点语料", "retry": 2},
    ])
    assert steps[0]["retry"] == 2


# ---------------- 占位符 / 断言 ----------------
def test_real_step_blocks_test_value_placeholder():
    class Driver:
        def find_element(self, *_args):
            raise AssertionError("不应触碰设备")

    status, note = app_executor._real_step(
        Driver(), {"keyword": "input", "args": {"value": "id=phone", "text": "{{TEST_VALUE}}"}})
    assert status == "失败" and "占位符" in note


def test_real_step_assert_not_visible():
    class Driver:
        def __init__(self, page):
            self.page_source = page

    ok, _ = app_executor._real_step(Driver("<hierarchy><node text='首页'/></hierarchy>"),
                                    {"keyword": "assert_not_visible", "args": {"expected": "登录"}})
    assert ok == "通过"
    bad, note = app_executor._real_step(Driver("<hierarchy><node text='请登录'/></hierarchy>"),
                                        {"keyword": "assert_not_visible", "args": {"expected": "登录"}})
    assert bad == "失败" and "不应出现" in note


def test_log_layer_assert_uses_logcat(monkeypatch):
    monkeypatch.setattr(app_root, "logcat", lambda udid, lines=500: (0, "I/App: PAGE_VIEW home"))
    status, _ = app_executor._log_assert("UDID", {"layer": "埋点/日志", "expected": "PAGE_VIEW"})
    assert status == "通过"
    status, note = app_executor._log_assert("UDID", {"layer": "埋点/日志", "expected": "NOPE"})
    assert status == "失败" and "logcat" in note
    status, note = app_executor._non_ui_assert("UDID", {"layer": "接口/DB", "expected": "x"})
    assert status == "失败" and ("args.url" in note or "args.command" in note)


def test_maestro_renders_assert_not_visible():
    yaml = app_step_compiler.render_maestro(
        {"title": "t"}, app_step_compiler.normalize_steps([
            {"keyword": "assert_not_visible", "args": {"expected": "登录", "layer": "UI"}},
        ])[0], allow_manual=True)
    assert "- assertNotVisible:" in yaml


# ---------------- 危险命令 / 审计 ----------------
def test_dangerous_command_detection():
    assert app_root.dangerous_command("pm clear com.dejavocab.app") == "pm clear"
    assert app_root.dangerous_command("rm -rf /data/local/tmp/x") == "rm -rf"
    assert app_root.dangerous_command("getprop ro.build.version.release") == ""


def test_shell_audit_recorded(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(app_executor, "store", fake)
    app_executor._audit_shell({"projectId": "P-1", "operatorName": "张伟", "deviceId": "D-1"},
                              "AR-1", "id", 0, "uid=0(root)", True)
    audits = fake.all("appShellAudit")
    assert len(audits) == 1
    assert audits[0]["command"] == "id" and audits[0]["operatorName"] == "张伟"
    assert audits[0]["root"] is True and audits[0]["projectId"] == "P-1"


def test_admin_gate_only_for_admin(monkeypatch):
    assert router._is_project_admin("P-1", SimpleNamespace(), None) is True  # 测试直调：无 id → 放行
    monkeypatch.setattr(router, "project_role", lambda pid, user, db: "管理员")
    assert router._is_project_admin("P-1", SimpleNamespace(id="U-1"), object()) is True
    monkeypatch.setattr(router, "project_role", lambda pid, user, db: "开发者")
    assert router._is_project_admin("P-1", SimpleNamespace(id="U-1"), object()) is False


# ---------------- 视觉基线像素比对 ----------------
def _png(color, size=(40, 30)) -> bytes:
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def test_baseline_pixel_compare(monkeypatch):
    tmp = Path(tempfile.mkdtemp(prefix="app-baseline-"))
    monkeypatch.setattr(app_media, "MEDIA_ROOT", tmp)
    monkeypatch.setattr(app_governance, "store", FakeStore())
    base_bytes = _png((255, 255, 255))
    baseline = app_governance.save_baseline("AC-1", "首页", "一加", "1240×2772", base_bytes, tolerance=2, step_index=1)
    app_media.write_bytes("baseline-AC-1", f"{baseline['id']}.png", base_bytes)
    assert app_governance.find_baseline("AC-1", 1)["id"] == baseline["id"]
    assert app_governance.find_baseline("AC-1", 2) is None

    same = app_governance.compare_baseline_pixels(baseline, base_bytes)
    assert same["matched"] is True and same["diffPercent"] == 0.0

    from PIL import Image

    img = Image.new("RGB", (40, 30), (255, 255, 255))
    for x in range(10):
        for y in range(10):
            img.putpixel((x, y), (0, 0, 0))  # 100/1200 像素变化 ≈ 8.3%，超过 2% 容差
    buf = BytesIO()
    img.save(buf, format="PNG")
    diff = app_governance.compare_baseline_pixels(baseline, buf.getvalue())
    assert diff["matched"] is False
    assert diff["diffPercent"] > 2
    assert diff["diffBytes"]
    assert "超过容差" in diff["note"]


# ---------------- JUnit 导出 ----------------
def test_junit_export(monkeypatch):
    fake = FakeStore({
        ("appRuns", "AR-9"): {
            "id": "AR-9", "flow": "首页冒烟", "duration": "12s", "adapter": "Appium", "rootMode": True,
            "steps": [
                {"index": 1, "name": "启动 App", "type": "launch", "status": "通过", "duration": "2.0s"},
                {"index": 2, "name": "断言标题", "type": "assert", "status": "失败", "duration": "0.3s",
                 "note": "页面未出现 Deja"},
            ],
        },
    })
    monkeypatch.setattr(router, "store", fake)
    resp = router.run_junit("AR-9", "P-1")
    xml = resp.body.decode("utf-8")
    assert 'tests="2"' in xml and 'failures="1"' in xml
    assert "<failure message=\"页面未出现 Deja\"/>" in xml
    assert 'name="rootMode" value="true"' in xml
