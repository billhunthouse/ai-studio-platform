"""数据驱动 / 定时回归 / 设备面板录制 / 接口层断言（2026-12-17）。"""
from __future__ import annotations

from types import SimpleNamespace

from app import app_executor, app_recorder, app_schedule, app_step_compiler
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
        items = [v for (c, _), v in self.data.items() if c == collection]
        if project_id is not None:
            items = [i for i in items if i.get("projectId") == project_id]
        return items

    def delete(self, collection, doc_id):
        self.data.pop((collection, doc_id), None)


# ---------------- 数据驱动 ----------------
def test_apply_vars_replaces_dataset_values_but_keeps_test_value():
    steps = [
        {"keyword": "click", "args": {"value": "text={{分类}}", "locatorStrategy": "语义定位"}},
        {"keyword": "input", "args": {"value": "id=search", "text": "{{TEST_VALUE}}"}},
    ]
    out = app_step_compiler.apply_vars(steps, {"分类": "The Brit", "TEST_VALUE": "nope"})
    assert out[0]["args"]["value"] == "text=The Brit"
    assert out[1]["args"]["text"] == "{{TEST_VALUE}}"
    # 原步骤不被修改
    assert steps[0]["args"]["value"] == "text={{分类}}"


def test_save_datasets_cleans_rows(monkeypatch):
    fake = FakeStore({("appCases", "AC-1"): {"id": "AC-1", "projectId": "P-1", "title": "t", "irSteps": []}})
    monkeypatch.setattr(router, "store", fake)
    out = router.save_datasets("AC-1", router.DatasetsBody(datasets=[
        {"name": "分类A", "values": {"分类": "The Brit", "n": 2}},
        {"分类": "RealLife"},
    ]), "P-1")["data"]
    assert out["datasets"][0] == {"name": "分类A", "values": {"分类": "The Brit", "n": "2"}}
    assert out["datasets"][1]["values"] == {"分类": "RealLife"}
    assert out["datasets"][1]["name"] == "数据 2"


def test_start_run_applies_dataset(monkeypatch):
    fake = FakeStore({
        ("devices", "D-NODE-1"): {
            "id": "D-NODE-1", "name": "一加", "status": "在线", "occupancy": "空闲",
            "executor": "maestro-local", "nodeId": "N-1", "udid": "3a227748", "projectId": "P-1",
        },
        ("appCases", "AC-1"): {
            "id": "AC-1", "projectId": "P-1", "title": "分类页", "status": "已确认",
            "datasets": [{"name": "英式", "values": {"分类": "The Brit"}}, {"name": "美式", "values": {"分类": "RealLife"}}],
            "irSteps": [{"keyword": "click", "args": {"value": "text={{分类}}"}, "raw": "点分类"}],
        },
    })
    monkeypatch.setattr(router, "store", fake)
    monkeypatch.setattr(router.app_executor, "device_ready", lambda device, mode: (True, ""))
    monkeypatch.setattr(router.task_service, "list_tasks", lambda pid: [])
    monkeypatch.setattr(router.app_events, "publish", lambda *a, **k: None)
    dispatched: dict = {}
    monkeypatch.setattr(router.task_runner, "dispatch",
                        lambda *a, **k: (dispatched.update(k), {"id": "T-1"})[1])
    res = router.start_run(router.StartBody(caseId="AC-1", deviceId="D-NODE-1", mode="Maestro", datasetIndex=1), "P-1")
    run = res["data"]["run"]
    assert run["irSteps"][0]["args"]["value"] == "text=RealLife"
    assert "[美式]" in run["flow"]
    assert dispatched["payload"]["irSteps"][0]["args"]["value"] == "text=RealLife"


# ---------------- 定时回归 ----------------
def test_valid_cron():
    assert router._valid_cron("0 2 * * *") is True
    assert router._valid_cron("*/30 9-18 * * 1-5") is True
    assert router._valid_cron("bad cron") is False
    assert router._valid_cron("61 * * * *") is False


def test_schedule_tick_fires_once_per_minute(monkeypatch):
    from datetime import datetime

    fake = FakeStore({
        ("appSchedules", "AS-1"): {
            "id": "AS-1", "projectId": "P-1", "name": "夜间回归", "cron": "* * * * *",
            "caseIds": ["AC-1"], "deviceId": "D-1", "enabled": True, "lastScheduleAt": "",
        },
        ("appSchedules", "AS-2"): {
            "id": "AS-2", "projectId": "P-1", "name": "停用的", "cron": "* * * * *",
            "caseIds": ["AC-1"], "deviceId": "D-1", "enabled": False, "lastScheduleAt": "",
        },
    })
    monkeypatch.setattr(app_schedule, "store", fake)
    fired: list[str] = []
    monkeypatch.setattr(app_schedule, "_run_schedule", lambda sid: fired.append(sid))
    moment = datetime(2026, 12, 17, 2, 0, 5)
    assert app_schedule.tick(moment) == ["AS-1"]
    assert fired == ["AS-1"]
    # 同一分钟不再触发
    assert app_schedule.tick(moment) == []


def test_schedule_requires_valid_cron(monkeypatch):
    import pytest
    from fastapi import HTTPException

    monkeypatch.setattr(router, "store", FakeStore())
    with pytest.raises(HTTPException) as raised:
        router.save_schedule(router.ScheduleBody(cron="not a cron", caseIds=["AC-1"]), "P-1")
    assert raised.value.status_code == 400


# ---------------- 设备面板录制 ----------------
def test_recorder_tap_resolves_target_and_to_case(monkeypatch):
    fake = FakeStore({
        ("devices", "D-1"): {"id": "D-1", "projectId": "P-1", "nodeId": "N-1", "udid": "u"},
        ("flowNodes", "F-1"): {"id": "F-1", "projectId": "P-1", "type": "启动 App", "params": {"package": "com.dejavocab.app"}},
    })
    monkeypatch.setattr(app_recorder, "store", fake)
    rec = app_recorder.start("P-1", "D-1", "冒烟录制")
    assert app_recorder.active("P-1", "D-1")["id"] == rec["id"]
    monkeypatch.setattr(app_recorder, "resolve_target",
                        lambda device, x, y: {"text": "语料", "contentDesc": "", "resourceId": "com.dejavocab.app:id/tab"})
    app_recorder.record("P-1", {"id": "D-1"}, "tap", {"x": 100, "y": 200})
    app_recorder.record("P-1", {"id": "D-1"}, "input", {"x": 10, "y": 20, "text": "hello"})
    app_recorder.record("P-1", {"id": "D-1"}, "swipe", {"fromX": 1, "fromY": 2, "toX": 3, "toY": 4})
    stopped = app_recorder.stop("P-1", rec["id"])
    assert stopped["status"] == "已停止" and stopped["stepCount"] == 3
    steps = stopped["steps"]
    assert steps[0]["action"] == "tap" and steps[0]["resourceId"] == "com.dejavocab.app:id/tab"
    assert steps[1]["inputText"] == "hello"
    assert steps[2]["toX"] == 3

    captured: dict = {}

    def fake_convert(body, pid):
        captured["body"] = body
        return {"data": {"case": {"id": "AC-NEW"}, "irSteps": []}}

    monkeypatch.setattr(router, "case_from_adb_trace", fake_convert)
    out = app_recorder.to_case("P-1", rec["id"], title="录制的用例")
    assert out["case"]["id"] == "AC-NEW"
    assert captured["body"].packageName == "com.dejavocab.app"
    assert len(captured["body"].steps) == 3
    assert fake.get("appRecordings", rec["id"])["caseId"] == "AC-NEW"


def test_recorder_noop_without_active_session(monkeypatch):
    monkeypatch.setattr(app_recorder, "store", FakeStore())
    assert app_recorder.record("P-1", {"id": "D-1"}, "tap", {"x": 1, "y": 2}) is None


# ---------------- 接口层断言 ----------------
class FakeResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


def test_http_assert_checks_status_and_body(monkeypatch):
    import httpx

    calls: dict = {}

    def fake_request(method, url, **kwargs):
        calls.update({"method": method, "url": url, **kwargs})
        return FakeResponse(200, '{"code":0,"data":{"name":"The Brit"}}')

    monkeypatch.setattr(httpx, "request", fake_request)
    status, note = app_executor._http_assert({"url": "http://127.0.0.1:8000/x", "expected": "The Brit"})
    assert status == "通过"
    assert calls["method"] == "GET"

    monkeypatch.setattr(httpx, "request", lambda *a, **k: FakeResponse(500, "boom"))
    status, note = app_executor._http_assert({"url": "http://x", "expected": "ok"})
    assert status == "失败" and "500" in note

    monkeypatch.setattr(httpx, "request", lambda *a, **k: FakeResponse(200, "hello"))
    status, note = app_executor._http_assert({"url": "http://x", "expected": "missing"})
    assert status == "失败" and "missing" in note


def test_non_ui_assert_routes_by_layer(monkeypatch):
    monkeypatch.setattr(app_executor, "_http_assert", lambda args: ("通过", "http"))
    assert app_executor._non_ui_assert("u", {"layer": "接口/DB", "url": "http://x", "expected": "a"}) == ("通过", "http")

    monkeypatch.setattr(app_executor.app_root, "shell", lambda udid, cmd, timeout=20.0: (0, "row: The Brit"))
    status, _ = app_executor._non_ui_assert("u", {"layer": "接口/DB", "command": "sqlite3 x 'select 1'", "expected": "The Brit"})
    assert status == "通过"

    status, note = app_executor._non_ui_assert("u", {"layer": "接口/DB", "expected": "x"})
    assert status == "失败" and "args.url" in note
