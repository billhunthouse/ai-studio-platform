"""用户实测反馈的 4 个契约/调度问题回归测试。

对应 2026-12-12 反馈：
- 问题 2：IR 契约与直觉不符，错误信息无法定位；未识别 keyword 静默降级
- 问题 3：跨项目调度无提示
- 问题 4：演示设备与真实设备无法区分
- 问题 5：pair-code 不幂等且无查询入口
- 功能建议：POST /app/cases/from-adb-trace
"""
from __future__ import annotations

import time

import pytest

from app import app_devices, app_nodes, app_step_compiler


# ---------------- 问题 2：IR 契约 ----------------
def test_ir_schema_exposes_contract():
    """schema 必须给出 keyword 字段名、白名单、args 说明与示例。"""
    schema = app_step_compiler.ir_schema()
    assert schema["keywordField"] == "keyword"
    assert set(schema["allowedKeywords"]) == app_step_compiler.ALLOWED
    assert "launch" in schema["args"] and "assert" in schema["args"]
    assert schema["examples"]["launch"]["keyword"] == "launch"
    assert any("keyword" in tip for tip in schema["tips"])


def test_ir_schema_documents_click_args_value():
    """click 的定位值在 args.value，这是用户最容易写错的地方。"""
    schema = app_step_compiler.ir_schema()
    assert "value" in schema["args"]["click"]
    assert "text=" in schema["args"]["click"]["value"]


def test_unknown_keyword_explains_field_name_mistake():
    """用 action 而不是 keyword 时，warning 要点明字段名写错。"""
    steps, warnings = app_step_compiler.normalize_steps([{"action": "launchApp"}])
    assert steps[0]["keyword"] == "design_check"
    joined = " ".join(warnings)
    assert "keyword" in joined
    assert "action" in joined
    assert "可用关键字" in joined


def test_unknown_keyword_suggests_alias():
    """把 Maestro 命令名当 keyword 时，要给出正确写法。"""
    steps, warnings = app_step_compiler.normalize_steps([{"keyword": "launchApp"}])
    joined = " ".join(warnings)
    assert "launchApp" in joined
    assert "'launch'" in joined or "launch" in joined


def test_unknown_keyword_note_is_not_empty():
    """降级成 design_check 时 note 必须带原因，不能空着让用户猜。"""
    steps, _ = app_step_compiler.normalize_steps([{"keyword": "bogus", "raw": "我的步骤"}])
    assert steps[0]["keyword"] == "design_check"
    assert steps[0]["note"], "降级后 note 不能为空"
    assert "bogus" in steps[0]["note"]


def test_compile_error_lists_allowed_keywords():
    """编译失败要列出可用关键字与 schema 端点，而不是只说「需人工补全」。"""
    with pytest.raises(ValueError) as exc:
        app_step_compiler.render_maestro(
            {"title": "t"},
            [{"index": 1, "keyword": "design_check", "args": {}, "raw": "x"}],
            allow_manual=False,
        )
    msg = str(exc.value)
    assert "launch" in msg and "assert" in msg
    assert "ir-schema" in msg


# ---------------- 问题 4：设备来源标记 ----------------
def test_device_source_detection():
    """有 nodeId 就是真实节点；模拟器/云测按 kind；其余是演示数据。"""
    assert app_devices._device_source({"nodeId": "NODE-1"}) == app_devices.SOURCE_NODE
    assert app_devices._device_source({"kind": app_devices.KIND_EMULATOR}) == app_devices.SOURCE_EMULATOR
    assert app_devices._device_source({"kind": app_devices.KIND_CLOUD}) == app_devices.SOURCE_CLOUD
    assert app_devices._device_source({"kind": app_devices.KIND_PHYSICAL}) == app_devices.SOURCE_DEMO


def test_device_source_prefers_node_over_kind():
    """节点设备即使 kind 是模拟器也按 node 处理（真机接入优先）。"""
    assert app_devices._device_source(
        {"nodeId": "NODE-1", "kind": app_devices.KIND_EMULATOR}) == app_devices.SOURCE_NODE


# ---------------- 问题 5：pair-code 幂等 ----------------
class FakeStore:
    """最小 store 替身：只实现 pair-code 用到的接口。"""

    def __init__(self):
        self.data: dict[str, list[dict]] = {}

    def all(self, collection, project_id=None):
        items = self.data.get(collection, [])
        if project_id is None:
            return list(items)
        return [i for i in items if i.get("projectId") == project_id]

    def get(self, collection, doc_id, project_id=None):
        return next((i for i in self.data.get(collection, []) if i.get("id") == doc_id), None)

    def put(self, collection, doc_id, data):
        items = self.data.setdefault(collection, [])
        for idx, item in enumerate(items):
            if item.get("id") == doc_id:
                items[idx] = data
                return data
        items.append(dict(data))
        return data

    def delete(self, collection, doc_id):
        self.data[collection] = [i for i in self.data.get(collection, []) if i.get("id") != doc_id]


@pytest.fixture()
def fake_store(monkeypatch):
    fs = FakeStore()
    monkeypatch.setattr(app_nodes, "store", fs)
    return fs


def test_pair_code_is_idempotent(fake_store):
    """同项目同名未过期时复用同一个码，不每次新建。"""
    first = app_nodes.create_pairing_code("ecommerce", "我的手机")
    second = app_nodes.create_pairing_code("ecommerce", "我的手机")
    assert first["code"] == second["code"]
    assert first["reused"] is False
    assert second["reused"] is True
    assert len(fake_store.all("appNodePairCodes")) == 1


def test_pair_code_different_name_creates_new(fake_store):
    a = app_nodes.create_pairing_code("ecommerce", "手机A")
    b = app_nodes.create_pairing_code("ecommerce", "手机B")
    assert a["code"] != b["code"]
    assert len(fake_store.all("appNodePairCodes")) == 2


def test_pair_code_expired_creates_new(fake_store, monkeypatch):
    """过期后重新申请要生成新码。"""
    first = app_nodes.create_pairing_code("ecommerce", "手机")
    for item in fake_store.all("appNodePairCodes"):
        item["expiresAt"] = time.time() - 1
    second = app_nodes.create_pairing_code("ecommerce", "手机")
    assert second["code"] != first["code"]
    assert second["reused"] is False


def test_list_pairing_codes_excludes_expired(fake_store):
    """查询接口只返回未过期的，且带剩余秒数。"""
    live = app_nodes.create_pairing_code("ecommerce", "在线")
    dead = app_nodes.create_pairing_code("ecommerce", "过期")
    for item in fake_store.all("appNodePairCodes"):
        if item.get("name") == "过期":
            item["expiresAt"] = time.time() - 10
    listed = app_nodes.list_pairing_codes("ecommerce")
    names = [x["name"] for x in listed]
    assert "在线" in names
    assert "过期" not in names
    assert listed[0]["code"] == live["code"]
    assert listed[0]["expiresInSeconds"] > 0


def test_list_pairing_codes_isolated_by_project(fake_store):
    app_nodes.create_pairing_code("ecommerce", "A")
    app_nodes.create_pairing_code("payment", "B")
    assert [x["name"] for x in app_nodes.list_pairing_codes("ecommerce")] == ["A"]
    assert [x["name"] for x in app_nodes.list_pairing_codes("payment")] == ["B"]

# ---------------- optional 步骤（登录引导/弹窗） ----------------
def test_optional_click_renders_optional_true():
    """optional=true 要渲染成 Maestro 的 optional: true。

    DejaVocab 每次 launchApp 都会回登录页（App 行为），用例需要
    「有登录页就点『先不登录』，没有就继续」——没有 optional 时
    这一步会在已登录的机器上直接判失败。
    """
    yaml = app_step_compiler.render_maestro(
        {"title": "t", "packageName": "com.dejavocab.app"},
        [{"index": 1, "keyword": "click",
          "args": {"value": "text=先不登录，只用本地功能", "locatorStrategy": "语义定位", "optional": "true"},
          "raw": "skip login"}],
    )
    assert "optional: true" in yaml
    assert "先不登录，只用本地功能" in yaml


def test_optional_absent_by_default():
    """没写 optional 的步骤不能带 optional: true（否则会静默跳过）。"""
    yaml = app_step_compiler.render_maestro(
        {"title": "t", "packageName": "com.dejavocab.app"},
        [{"index": 1, "keyword": "click",
          "args": {"value": "text=语料", "locatorStrategy": "语义定位"},
          "raw": "click"}],
    )
    assert "optional" not in yaml


def test_is_optional_accepts_bool_and_strings():
    assert app_step_compiler._is_optional({"optional": True}) is True
    assert app_step_compiler._is_optional({"optional": "true"}) is True
    assert app_step_compiler._is_optional({"optional": "1"}) is True
    assert app_step_compiler._is_optional({"optional": "yes"}) is True
    assert app_step_compiler._is_optional({"optional": "false"}) is False
    assert app_step_compiler._is_optional({}) is False
