"""Maestro 编译目标与本地节点最小闭环回归测试。"""
from __future__ import annotations

import base64
import tempfile
from pathlib import Path

import pytest

from app import app_maestro_executor, app_media, app_nodes, app_step_compiler


class FakeStore:
    def __init__(self):
        self.data = {}

    def all(self, collection, project_id=None):
        items = self.data.get(collection, [])
        return [item for item in items if project_id is None or item.get("projectId") == project_id]

    def get(self, collection, doc_id, project_id=None):
        item = next((i for i in self.data.get(collection, []) if i.get("id") == doc_id), None)
        if item is None or (project_id is not None and item.get("projectId") != project_id):
            return None
        return item

    def put(self, collection, doc_id, data):
        items = self.data.setdefault(collection, [])
        for index, item in enumerate(items):
            if item.get("id") == doc_id:
                items[index] = data
                return data
        items.append(dict(data))
        return data

    def delete(self, collection, doc_id):
        self.data[collection] = [i for i in self.data.get(collection, []) if i.get("id") != doc_id]


def test_maestro_compiles_framework_neutral_ir():
    case = {"title": "登录", "packageName": "com.demo.app"}
    steps = [
        {"index": 1, "keyword": "launch", "args": {"package": "com.demo.app"}},
        {"index": 2, "keyword": "click", "args": {"value": "id=login", "locatorStrategy": "语义定位"}},
        {"index": 3, "keyword": "input", "args": {"value": "id=password", "text": "123456", "locatorStrategy": "语义定位"}},
        {"index": 4, "keyword": "assert", "args": {"expected": "首页"}},
    ]
    # Maestro 仍是可选目标：显式指定 framework="Maestro" 才出 Maestro Flow
    result = app_step_compiler.compile_case(case, steps, framework="Maestro")
    assert result["framework"] == "Maestro"
    assert "appId: \"com.demo.app\"" in result["script"]
    assert "- launchApp" in result["script"]
    assert "- tapOn: { id: \"login\" }" in result["script"]
    assert "- inputText: \"123456\"" in result["script"]
    assert "- assertVisible: { text: \"首页\" }" in result["script"]


def test_default_framework_is_appium():
    result = app_step_compiler.compile_case({"title": "默认目标"}, [
        {"index": 1, "keyword": "launch", "args": {"package": "com.demo.app"}},
    ])
    assert result["framework"] == "Appium"
    assert "from appium import webdriver" in result["script"]


def test_maestro_rejects_unsupported_image_instead_of_silent_fallback():
    with pytest.raises(ValueError, match="Maestro 编译目标不支持图像模板定位"):
        app_step_compiler.compile_case({"title": "图像"}, [{
            "index": 1, "keyword": "click", "args": {"value": "template=login.png", "locatorStrategy": "图像识别"},
        }], framework="Maestro")


def test_preview_keeps_unsupported_steps_as_manual_comments():
    script = app_step_compiler.render_maestro({"title": "预览"}, [{
        "index": 1, "keyword": "image", "args": {"template": "avatar.png"},
    }, {
        "index": 2, "keyword": "design_check", "args": {"note": "等待人工补全"},
    }], allow_manual=True)
    assert "[人工核对]" in script
    assert "avatar.png" in script


def test_appium_compatibility_target_still_available():
    result = app_step_compiler.compile_case({"title": "兼容"}, [{
        "index": 1, "keyword": "click", "args": {"value": "id=login"},
    }], framework="Appium")
    assert result["framework"] == "Appium"
    assert "from appium import webdriver" in result["script"]


def test_pairing_code_is_one_time_and_token_is_hashed(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(app_nodes, "store", fake)
    code = app_nodes.create_pairing_code("P-1", "Pixel")
    paired = app_nodes.pair_node(code["code"], {"udid": "emulator-5554", "os": "Android 14"})
    assert paired["token"].startswith("mnt_")
    node = fake.get("appNodes", paired["nodeId"])
    assert node["tokenHash"] != paired["token"]
    assert app_nodes.token_matches(paired["token"], node["tokenHash"])
    with pytest.raises(ValueError, match="无效或已过期"):
        app_nodes.pair_node(code["code"], {})
    assert fake.get("devices", paired["device"]["id"])["executor"] == "maestro-local"


def test_command_queue_round_trip(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(app_nodes, "store", fake)
    paired = app_nodes.pair_node(app_nodes.create_pairing_code("P-1", "Pixel")["code"], {"udid": "device-1"})
    command = app_nodes.create_command(paired["nodeId"], "screenshot", {})
    claimed = app_nodes.claim_command(paired["nodeId"])
    assert claimed["id"] == command["id"]
    assert claimed["status"] == "执行中"
    done = app_nodes.finish_command(paired["nodeId"], command["id"], {
        "status": "通过", "error": "", "artifacts": {"screenshot": {"contentBase64": base64.b64encode(b"png").decode()}},
    })
    assert done["status"] == "已完成"
    assert done["result"]["status"] == "通过"


def test_stale_node_is_marked_offline(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(app_nodes, "store", fake)
    paired = app_nodes.pair_node(app_nodes.create_pairing_code("P-1", "Pixel")["code"], {})
    node = fake.get("appNodes", paired["nodeId"])
    node["lastHeartbeatEpoch"] = 0
    fake.put("appNodes", node["id"], node)
    app_nodes.stale_nodes_offline()
    assert fake.get("appNodes", node["id"])["status"] == "离线"
    assert fake.get("devices", paired["device"]["id"])["status"] == "离线"


def test_maestro_step_adapter_persists_real_node_evidence(monkeypatch):
    media_root = Path(tempfile.mkdtemp(prefix="ast-maestro-test-", dir="/tmp"))
    monkeypatch.setattr(app_media, "MEDIA_ROOT", media_root)
    monkeypatch.setattr(app_nodes, "execute", lambda *args, **kwargs: {
        "id": "CMD-1", "status": "已完成", "error": "", "result": {
            "status": "通过", "durationMs": 12, "artifacts": {
                "screenshot": {"contentBase64": base64.b64encode(b"real-png").decode()},
                "hierarchy": {"text": "<hierarchy><node text=\"首页\" /></hierarchy>"},
                "log": {"text": "maestro ok"},
            },
        },
    })
    status, error, shot, hierarchy, log, trace = app_maestro_executor.execute_step(
        "NODE-1", {"index": 1, "keyword": "click", "args": {"value": "540,960", "locatorStrategy": "坐标"}},
        "AR-1", 1, package="com.demo.app",
    )
    assert (status, error) == ("通过", "")
    assert app_media.file_path("AR-1", "step_01.png").read_bytes() == b"real-png"
    assert "首页" in app_media.file_path("AR-1", "step_01_hierarchy.xml").read_text(encoding="utf-8")
    assert all((shot, hierarchy, log, trace))


def test_executor_maestro_call_uses_adapter_keyword():
    """回归：执行器必须按适配器签名传 package，避免 TypeError 被包装成「执行异常」。"""
    import inspect

    from app import app_executor, app_maestro_executor

    assert "package" in inspect.signature(app_maestro_executor.execute_step).parameters
    assert "package_name=" not in inspect.getsource(app_executor.execute)


def test_node_and_panel_api_round_trip(app_client, admin_headers):
    created = app_client.post("/api/v1/app/nodes/pair-codes", headers=admin_headers,
                              json={"name": "API 测试设备"})
    assert created.status_code == 200, created.text
    code = created.json()["data"]["code"]
    paired_response = app_client.post("/api/v1/app/nodes/pair", json={
        "code": code, "udid": "emulator-5554", "os": "Android 14",
    })
    assert paired_response.status_code == 200, paired_response.text
    paired = paired_response.json()["data"]
    node_headers = {"Authorization": f"Bearer {paired['token']}"}
    heartbeat = app_client.post(f"/api/v1/app/nodes/{paired['nodeId']}/heartbeat", headers=node_headers,
                                json={"os": "Android 14", "resolution": "1080×2400"})
    assert heartbeat.status_code == 200, heartbeat.text
    command = app_client.post(f"/api/v1/app/devices/{paired['device']['id']}/panel/commands",
                              headers=admin_headers, json={"type": "screenshot", "payload": {}})
    assert command.status_code == 200, command.text
    command_id = command.json()["data"]["id"]
    claimed = app_client.get(f"/api/v1/app/nodes/{paired['nodeId']}/commands", headers=node_headers)
    assert claimed.status_code == 200 and claimed.json()["data"]["id"] == command_id
    finished = app_client.post(f"/api/v1/app/nodes/{paired['nodeId']}/commands/{command_id}/result",
                               headers=node_headers, json={"status": "通过", "artifacts": {
                                   "screenshot": {"name": "screenshot.png", "contentBase64": "cG5n"},
                               }})
    assert finished.status_code == 200, finished.text
    result = app_client.get(f"/api/v1/app/devices/{paired['device']['id']}/panel/commands/{command_id}",
                            headers=admin_headers)
    assert result.status_code == 200
    assert result.json()["data"]["result"]["status"] == "通过"
