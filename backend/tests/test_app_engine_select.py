"""执行引擎可选（Maestro / Appium）：判定优先级、可用性探测、Appium 侧与 Maestro 语义对齐。

锁住 2026-12-16 的改动：
1. resolve_mode：请求显式指定 > 设备偏好 engine > 自动判定（mode_for_device 老规则）
2. device_ready：Maestro 看节点在线；Appium 看 Server 可达 + adb 看得到 udid
3. Appium 的 _real_step 支持 optional 跳过、断言按正则（与 Maestro 对齐）
4. 文本正则定位取「整串匹配」优先，避免 播客|Podcast 点到说明文案
5. start_run 把选定引擎写进 run.adapter 与任务载荷
"""
from __future__ import annotations

from app import app_executor
from app.routers import app_runner as router


# ---------------- 判定优先级 ----------------
def test_resolve_mode_precedence():
    device = {"id": "D-1", "executor": "maestro-local", "nodeId": "N-1"}
    assert app_executor.resolve_mode(device) == "Maestro"
    device["engine"] = "Appium"
    assert app_executor.resolve_mode(device) == "Appium"
    assert app_executor.resolve_mode(device, "Maestro") == "Maestro"
    assert app_executor.resolve_mode(device, "auto") == "Appium"
    assert app_executor.resolve_mode({"executor": "x"}, "appium") == "Appium"


def test_normalize_mode_accepts_aliases():
    assert app_executor.normalize_mode("maestro-local") == "Maestro"
    assert app_executor.normalize_mode("appium-local") == "Appium"
    assert app_executor.normalize_mode("UiAutomator2") == "Appium"
    assert app_executor.normalize_mode("auto") == ""
    assert app_executor.normalize_mode(None) == ""


# ---------------- 可用性探测 ----------------
class NodeStore:
    def __init__(self, node: dict | None):
        self.node = node

    def get(self, collection, doc_id, project_id=None):
        if collection == "appNodes" and self.node and doc_id == self.node["id"]:
            return self.node
        return None


def test_device_ready_maestro_requires_online_node(monkeypatch):
    monkeypatch.setattr(app_executor, "store", NodeStore({"id": "N-1", "status": "离线"}))
    ok, reason = app_executor.device_ready({"nodeId": "N-1"}, "Maestro")
    assert ok is False and "不在线" in reason
    ok, reason = app_executor.device_ready({}, "Maestro")
    assert ok is False and "配对" in reason
    monkeypatch.setattr(app_executor, "store", NodeStore({"id": "N-1", "status": "在线"}))
    assert app_executor.device_ready({"nodeId": "N-1"}, "Maestro") == (True, "")


def test_device_ready_appium_checks_server_and_adb(monkeypatch):
    monkeypatch.setattr(app_executor, "hub_url", lambda payload=None: "http://127.0.0.1:4723")
    monkeypatch.setattr(app_executor, "server_ready", lambda url, timeout=2.0: True)
    monkeypatch.setattr(app_executor, "adb_udids", lambda timeout=4.0: {"3a227748"})
    assert app_executor.device_ready({"udid": "3a227748"}, "Appium") == (True, "")
    ok, reason = app_executor.device_ready({"udid": "nope"}, "Appium")
    assert ok is False and "adb" in reason
    ok, reason = app_executor.device_ready({}, "Appium")
    assert ok is False and "UDID" in reason
    monkeypatch.setattr(app_executor, "server_ready", lambda url, timeout=2.0: False)
    ok, reason = app_executor.device_ready({"udid": "3a227748"}, "Appium")
    assert ok is False and "Appium Server" in reason
    monkeypatch.setattr(app_executor, "hub_url", lambda payload=None: "")
    ok, reason = app_executor.device_ready({"udid": "3a227748"}, "Appium")
    assert ok is False and "APPIUM_SERVER_URL" in reason


def test_engine_status_lists_both_modes(monkeypatch):
    monkeypatch.setattr(app_executor, "device_ready", lambda device, mode: (mode == "Appium", f"{mode} 原因"))
    status = app_executor.engine_status({"id": "D-1"})
    assert set(status) == {"Maestro", "Appium"}
    assert status["Appium"]["available"] is True
    assert status["Maestro"]["available"] is False and status["Maestro"]["reason"] == "Maestro 原因"


# ---------------- Appium 侧步骤语义 ----------------
class FakeDriver:
    def __init__(self, page: str = ""):
        self.page_source = page
        self.activated = ""
        self.terminated = ""

    def activate_app(self, package):
        self.activated = package

    def terminate_app(self, package):
        self.terminated = package

    def find_element(self, *_args):
        raise RuntimeError("no such element")

    def find_elements(self, *_args):
        return []

    def get_window_size(self):
        return {"width": 1080, "height": 1920}

    def swipe(self, *_args):
        pass


def test_real_step_launch_terminates_before_activate():
    driver = FakeDriver()
    status, _ = app_executor._real_step(driver, {"keyword": "launch", "args": {"package": "com.dejavocab.app", "wait": "1"}})
    assert status == "通过"
    assert driver.terminated == "com.dejavocab.app"
    assert driver.activated == "com.dejavocab.app"


def test_real_step_optional_click_skips_when_missing():
    driver = FakeDriver()
    status, note = app_executor._real_step(
        driver, {"keyword": "click", "args": {"value": "text=先不登录，只用本地功能", "optional": "true"}})
    assert status == "通过" and "可选" in note


def test_real_step_assert_matches_regex():
    driver = FakeDriver('<hierarchy><node text="语料" /></hierarchy>')
    assert app_executor._real_step(driver, {"keyword": "assert", "args": {"expected": "语料|Corpus"}})[0] == "通过"
    status, note = app_executor._real_step(driver, {"keyword": "assert", "args": {"expected": "不存在的文案"}})
    assert status == "失败" and "不存在的文案" in note


def test_real_step_assert_tolerates_bad_regex():
    driver = FakeDriver('<hierarchy><node text="(未闭合" /></hierarchy>')
    assert app_executor._real_step(driver, {"keyword": "assert", "args": {"expected": "(未闭合"}})[0] == "通过"


class FakeElement:
    def __init__(self, text: str):
        self.text = text
        self._attrs = {"content-desc": ""}

    def get_attribute(self, name):
        return self._attrs.get(name, "")


class RegexDriver:
    def __init__(self, texts):
        self.elements = [FakeElement(t) for t in texts]

    def find_elements(self, *_args):
        return self.elements


def test_regex_locator_prefers_full_match():
    driver = RegexDriver(["支持普通网页、B站、抖音、小红书和播客 · TED", "播客", "语料"])
    hit = app_executor._find_by_text(driver, "播客|Podcast", auto_correct=False)
    assert hit.text == "播客"


class OrderedDriver:
    """模拟 find_element 的文档顺序：contains 会先命中说明文案，精确匹配命中底部导航。"""

    def __init__(self, exact: bool, loose: bool):
        self.exact = exact
        self.loose = loose
        self.calls: list[str] = []

    def find_element(self, _by, expr):
        self.calls.append(expr)
        if "contains(" in expr:
            if self.loose:
                return FakeElement("支持普通网页、B站、抖音、小红书和播客 · TED")
            raise RuntimeError("no such element")
        if self.exact:
            return FakeElement("播客")
        raise RuntimeError("no such element")


def test_text_locator_exact_match_wins_over_contains():
    """精确文案存在时必须先命中它，不能点到文档顺序靠前的说明文案。"""
    driver = OrderedDriver(exact=True, loose=True)
    hit = app_executor._find_by_text(driver, "播客", auto_correct=False)
    assert hit.text == "播客"
    assert len(driver.calls) == 1 and "contains(" not in driver.calls[0]


def test_text_locator_falls_back_to_contains_when_no_exact():
    driver = OrderedDriver(exact=False, loose=True)
    hit = app_executor._find_by_text(driver, "播客", auto_correct=False)
    assert "TED" in hit.text
    assert len(driver.calls) == 2


# ---------------- start_run 落库与载荷 ----------------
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


def test_start_run_records_selected_engine(monkeypatch):
    fake = FakeStore({
        ("devices", "D-NODE-1"): {
            "id": "D-NODE-1", "name": "一加", "status": "在线", "occupancy": "空闲",
            "executor": "maestro-local", "nodeId": "N-1", "udid": "3a227748", "projectId": "P-1",
        },
        ("appCases", "AC-1"): {
            "id": "AC-1", "projectId": "P-1", "title": "语料冒烟",
            "irSteps": [{"keyword": "click", "args": {"value": "text=语料"}, "raw": "点击语料"}],
        },
    })
    monkeypatch.setattr(router, "store", fake)
    monkeypatch.setattr(router.app_executor, "device_ready", lambda device, mode: (True, ""))
    monkeypatch.setattr(router.task_service, "list_tasks", lambda pid: [])
    monkeypatch.setattr(router.app_events, "publish", lambda *a, **k: None)
    dispatched: dict = {}

    def fake_dispatch(*args, **kwargs):
        dispatched.update(kwargs)
        return {"id": "T-1"}

    monkeypatch.setattr(router.task_runner, "dispatch", fake_dispatch)

    result = router.start_run(router.StartBody(caseId="AC-1", deviceId="D-NODE-1", mode="Appium"), "P-1")
    assert result["data"]["adapter"] == "Appium"
    assert dispatched["payload"]["mode"] == "Appium"
    run = fake.get("appRuns", result["data"]["run"]["id"])
    assert run["adapter"] == "Appium"
    assert run["evidence"]["adapter"] == "Appium"


def test_start_run_rejects_unavailable_engine(monkeypatch):
    import pytest
    from fastapi import HTTPException

    fake = FakeStore({
        ("devices", "D-NODE-1"): {
            "id": "D-NODE-1", "name": "一加", "status": "在线", "occupancy": "空闲",
            "executor": "maestro-local", "nodeId": "N-1", "udid": "3a227748",
        },
        ("appCases", "AC-1"): {"id": "AC-1", "projectId": "P-1", "title": "x",
                               "irSteps": [{"keyword": "click", "args": {"value": "text=语料"}}]},
    })
    monkeypatch.setattr(router, "store", fake)
    monkeypatch.setattr(router.app_executor, "device_ready",
                        lambda device, mode: (False, f"{mode} 不可用：缺依赖"))
    with pytest.raises(HTTPException) as raised:
        router.start_run(router.StartBody(caseId="AC-1", deviceId="D-NODE-1", mode="Appium"), "P-1")
    assert raised.value.status_code == 409
    assert "Appium 不可用" in raised.value.detail


def test_set_device_engine_persists_preference(monkeypatch):
    fake = FakeStore({("devices", "D-NODE-1"): {"id": "D-NODE-1", "executor": "maestro-local"}})
    monkeypatch.setattr(router, "store", fake)
    monkeypatch.setattr(router.app_executor, "device_ready", lambda device, mode: (True, ""))
    out = router.set_device_engine("D-NODE-1", router.DeviceEngineBody(engine="Appium"), "P-1")["data"]
    assert out["engine"] == "Appium"
    assert out["resolved"] == "Appium"
    assert fake.get("devices", "D-NODE-1")["engine"] == "Appium"
    back = router.set_device_engine("D-NODE-1", router.DeviceEngineBody(engine="auto"), "P-1")["data"]
    assert back["engine"] == "auto"
    assert back["resolved"] == "Maestro"
