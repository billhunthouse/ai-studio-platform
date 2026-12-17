"""Root 模式：探测、预检、shell 步骤、编译契约。

锁住 2026-12-16 的改动：
1. probe：su -c id 返回 uid=0 才算可用；不可用时带原因
2. preflight：逐项返回（关动画/常亮/解锁/禁 OTA 弹窗/补 Appium 权限）
3. IR 新增 shell 关键字：Maestro/Appium 草稿都渲染成平台侧执行的注释
4. execute：shell 步骤由平台走 adb（Root 模式 su -c），不交给 Maestro/Appium
5. start_run：root 标志写进 payload 与 run.rootMode
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from app import app_executor, app_root, app_step_compiler
from app.routers import app_runner as router


# ---------------- probe ----------------
def test_probe_unavailable_when_no_su(monkeypatch):
    monkeypatch.setattr(app_root, "_adb", lambda *a, **k: (1, "su: not found"))
    info = app_root.probe("UDID-X", force=True)
    assert info["available"] is False
    assert "su" in info["reason"]


def test_probe_available_parses_context(monkeypatch):
    def fake_adb(udid, args, timeout=15.0):
        joined = " ".join(args)
        if "su -c id" in joined:
            return 0, "uid=0(root) gid=0(root) groups=0(root) context=u:r:ksu:s0"
        if "tcpdump" in joined:
            return 0, "/system/bin/tcpdump"
        return 1, ""

    monkeypatch.setattr(app_root, "_adb", fake_adb)
    info = app_root.probe("UDID-R", force=True)
    assert info["available"] is True
    assert info["uid"] == "uid=0(root)"
    assert info["context"] == "u:r:ksu:s0"
    assert info["tcpdump"] is True


def test_probe_caches_result(monkeypatch):
    calls = []

    def fake_adb(udid, args, timeout=15.0):
        calls.append(udid)
        return 0, "uid=0(root) context=u:r:ksu:s0"

    monkeypatch.setattr(app_root, "_adb", fake_adb)
    app_root.probe("UDID-C", force=True)
    first = len(calls)
    app_root.probe("UDID-C")
    assert len(calls) == first


# ---------------- 连接 + root 综合状态 ----------------
def test_root_state_unknown_without_udid():
    state = app_root.root_state("")
    assert state["state"] == "unknown"
    assert state["available"] is False


def test_root_state_disconnected():
    state = app_root.root_state("UDID-X", connected=False)
    assert state["state"] == "disconnected"
    assert state["available"] is False
    assert "adb" in state["reason"]


def test_root_state_no_root(monkeypatch):
    monkeypatch.setattr(app_root, "probe",
                        lambda udid, force=False: {"available": False, "reason": "su 未授权"})
    state = app_root.root_state("UDID-X", connected=True)
    assert state["state"] == "no-root"
    assert state["available"] is False
    assert "su" in state["reason"]


def test_root_state_available(monkeypatch):
    monkeypatch.setattr(app_root, "probe", lambda udid, force=False: {
        "available": True, "uid": "uid=0(root)", "context": "u:r:ksu:s0", "tcpdump": True, "reason": "",
    })
    state = app_root.root_state("UDID-X", connected=True)
    assert state["state"] == "available"
    assert state["available"] is True
    assert state["context"] == "u:r:ksu:s0"


# ---------------- preflight ----------------
def test_preflight_reports_each_action(monkeypatch):
    seen = []

    def fake_root_shell(udid, command, timeout=20.0):
        seen.append(command)
        return 0, ""

    monkeypatch.setattr(app_root, "root_shell", fake_root_shell)
    actions = app_root.preflight("UDID-R")
    names = [a["action"] for a in actions]
    assert all(a["ok"] for a in actions)
    assert any("关窗口动画" in n for n in names)
    assert any("com.oplus.ota" in n for n in names)
    assert any("io.appium.settings" in n for n in names)
    assert any("window_animation_scale 0" in c for c in seen)


def test_preflight_marks_failed_action(monkeypatch):
    monkeypatch.setattr(app_root, "root_shell", lambda udid, command, timeout=20.0: (1, "Error: permission denied"))
    actions = app_root.preflight("UDID-R")
    assert actions and all(a["ok"] is False for a in actions)
    assert actions[0]["rc"] == 1


# ---------------- IR 契约 ----------------
def test_compiler_accepts_shell_keyword():
    steps, warnings = app_step_compiler.normalize_steps([
        {"keyword": "shell", "args": {"command": "pm clear com.dejavocab.app"}, "raw": "清空 App 数据"},
    ])
    assert warnings == []
    assert steps[0]["keyword"] == "shell"
    assert steps[0]["args"]["command"] == "pm clear com.dejavocab.app"


def test_maestro_and_appium_drafts_render_shell_as_platform_comment():
    steps = [{"keyword": "shell", "args": {"command": "id"}, "raw": "看 uid"}]
    maestro = app_step_compiler.compile_case({"title": "t"}, steps, "Maestro", allow_manual=True)
    assert "# [root shell] id" in maestro["script"]
    appium = app_step_compiler.compile_case({"title": "t"}, steps, "Appium", allow_manual=True)
    assert "# [root shell] 平台侧执行：id" in appium["script"]


def test_ir_schema_lists_shell():
    schema = app_step_compiler.ir_schema()
    assert "shell" in schema["allowedKeywords"]
    assert "command" in schema["args"]["shell"]


# ---------------- execute：shell 步骤 ----------------
class FakeStore:
    def __init__(self, data):
        self.data = dict(data)

    def get(self, collection, doc_id, project_id=None):
        return self.data.get((collection, doc_id))

    def put(self, collection, doc_id, value):
        self.data[(collection, doc_id)] = value
        return value

    def all(self, collection, project_id=None):
        return [v for (c, _), v in self.data.items() if c == collection]


def _run_shell_case(monkeypatch, *, root: bool, root_available: bool = True):
    from app import app_events, app_governance, app_media, task_runner

    tmp = Path(tempfile.mkdtemp(prefix="app-root-"))
    monkeypatch.setattr(app_media, "MEDIA_ROOT", tmp)
    fake = FakeStore({
        ("devices", "D-NODE-1"): {
            "id": "D-NODE-1", "name": "一加", "status": "在线", "occupancy": "空闲",
            "executor": "maestro-local", "nodeId": "N-1", "udid": "3a227748",
        },
        ("appRuns", "AR-ROOT"): {"id": "AR-ROOT", "flow": "root 冒烟", "status": "排队中", "evidence": {}},
    })
    monkeypatch.setattr(app_executor, "store", fake)
    monkeypatch.setattr(app_executor, "adb_udids", lambda timeout=4.0: {"3a227748"})
    monkeypatch.setattr(task_runner, "is_cancelled", lambda _id: False)
    monkeypatch.setattr(app_events, "publish", lambda *a, **k: None)
    monkeypatch.setattr(app_governance, "update_flaky", lambda *a, **k: {"isolated": False})
    monkeypatch.setattr(app_executor.app_root, "probe",
                        lambda udid, force=False: {"available": root_available, "uid": "uid=0(root)",
                                                   "context": "u:r:ksu:s0", "tcpdump": True, "reason": "无 su"})
    monkeypatch.setattr(app_executor.app_root, "preflight",
                        lambda udid: [{"action": "关窗口动画", "ok": True, "rc": 0, "detail": ""}])
    monkeypatch.setattr(app_executor.app_root, "root_shell", lambda udid, command, timeout=20.0: (0, "uid=0(root)"))
    monkeypatch.setattr(app_executor.app_root, "shell", lambda udid, command, timeout=20.0: (0, "uid=2000(shell)"))
    task = {"id": "T-ROOT", "payload": {
        "runId": "AR-ROOT", "deviceId": "D-NODE-1", "mode": "Maestro", "root": root,
        "irSteps": [{"keyword": "shell", "args": {"command": "id"}, "raw": "看 uid"}],
    }}
    app_executor.execute(task, lambda *a: None)
    return fake.get("appRuns", "AR-ROOT")


def test_execute_shell_step_with_root(monkeypatch):
    run = _run_shell_case(monkeypatch, root=True)
    assert run["status"] == "已完成"
    assert run["steps"][0]["status"] == "通过"
    assert run["rootMode"] is True
    assert run["evidence"]["root"]["effective"] is True
    assert run["evidence"]["root"]["preflight"][0]["action"] == "关窗口动画"
    assert "step_01_shell.log" in (run["steps"][0]["logUrl"] or "")


def test_execute_root_requested_but_device_has_no_root(monkeypatch):
    run = _run_shell_case(monkeypatch, root=True, root_available=False)
    assert run["status"] == "已完成"
    assert run["rootMode"] is False
    assert run["evidence"]["root"]["requested"] is True
    assert run["evidence"]["root"]["effective"] is False
    assert "无 su" in run["evidence"]["root"]["reason"]


def test_execute_shell_step_without_root_uses_plain_shell(monkeypatch):
    run = _run_shell_case(monkeypatch, root=False)
    assert run["status"] == "已完成"
    assert run["rootMode"] is False


# ---------------- start_run：root 标志 ----------------
def test_start_run_passes_root_flag(monkeypatch):
    fake = FakeStore({
        ("devices", "D-NODE-1"): {
            "id": "D-NODE-1", "name": "一加", "status": "在线", "occupancy": "空闲",
            "executor": "maestro-local", "nodeId": "N-1", "udid": "3a227748", "projectId": "P-1",
        },
        ("appCases", "AC-1"): {
            "id": "AC-1", "projectId": "P-1", "title": "root 用例",
            "irSteps": [{"keyword": "shell", "args": {"command": "id"}, "raw": "看 uid"}],
        },
    })
    monkeypatch.setattr(router, "store", fake)
    monkeypatch.setattr(router.app_executor, "device_ready", lambda device, mode: (True, ""))
    monkeypatch.setattr(router.task_service, "list_tasks", lambda pid: [])
    monkeypatch.setattr(router.app_events, "publish", lambda *a, **k: None)
    dispatched: dict = {}
    monkeypatch.setattr(router.task_runner, "dispatch",
                        lambda *a, **k: (dispatched.update(k), {"id": "T-1"})[1])
    result = router.start_run(router.StartBody(caseId="AC-1", deviceId="D-NODE-1", mode="Maestro", root=True), "P-1")
    assert result["data"]["run"]["rootMode"] is True
    assert dispatched["payload"]["root"] is True
