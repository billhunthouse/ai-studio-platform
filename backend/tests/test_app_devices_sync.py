"""App 执行设备目录（模拟器/云测）与 App 用例同步的回归测试。

覆盖两条诚实性约束：
1. 没启动模拟器、没配置云测 Hub 时设备必须显示离线，不能伪造在线；
2. App 测试用例转自动化草稿必须标「草稿」且需要人工确认，不伪造可执行资产。
"""
from __future__ import annotations

from app import app_devices, app_runner
from app.routers import app_runner as app_runner_router


class FakeStore:
    def __init__(self, data: dict[str, list[dict]]) -> None:
        self.data = data

    def all(self, collection: str, project_id: str | None = None) -> list[dict]:
        items = self.data.get(collection, [])
        if project_id is None:
            return items
        return [item for item in items if item.get("projectId") == project_id]

    def put(self, collection: str, doc_id: str, data: dict) -> dict:
        items = self.data.setdefault(collection, [])
        for index, item in enumerate(items):
            if item.get("id") == doc_id:
                items[index] = data
                return data
        items.append(dict(data))
        return data


def test_device_catalog_adds_emulator_and_cloud_without_fake_online(monkeypatch):
    monkeypatch.setattr(app_devices, "_adb_emu_ids", lambda: set())
    monkeypatch.setattr(app_devices, "_ios_simulator_online", lambda: False)
    monkeypatch.setattr(app_devices, "cloud_appium_url", lambda: "")
    fake = FakeStore({"devices": [{"id": "D-1", "name": "Pixel 7", "status": "在线"}]})
    monkeypatch.setattr(app_devices, "store", fake)

    devices = app_devices.ensure_device_catalog()
    by_id = {d["id"]: d for d in devices}
    assert by_id["D-EMU-ANDROID"]["kind"] == "模拟器"
    assert by_id["D-EMU-IOS"]["status"] == "离线"
    assert by_id["D-CLOUD-ANDROID"]["kind"] == "云测机器"
    assert by_id["D-CLOUD-ANDROID"]["status"] == "离线"
    assert "CLOUD_APPIUM_URL" in by_id["D-CLOUD-ANDROID"]["remark"]
    # 真机原有状态不被覆盖
    assert by_id["D-1"]["status"] == "在线"


def test_adb_binary_falls_back_to_android_sdk(monkeypatch):
    """adb 不在 PATH 时，应识别 Android Studio 的 SDK platform-tools/adb。"""
    from pathlib import Path

    monkeypatch.setattr(app_devices.shutil, "which", lambda _name: None)
    monkeypatch.setenv("ADB_PATH", "")
    monkeypatch.delenv("ANDROID_SDK_ROOT", raising=False)
    sdk = Path(__file__).resolve().parent
    real_is_file = Path.is_file
    monkeypatch.setattr(
        Path, "is_file",
        # 路径分隔符在 Windows 是反斜杠：先归一成正斜杠再判断，跨平台都成立
        lambda self: str(self).replace("\\", "/").endswith("platform-tools/adb") or real_is_file(self),
    )
    monkeypatch.setenv("ANDROID_HOME", str(sdk))
    assert app_devices._adb_binary() == str(sdk / "platform-tools" / "adb")


def test_cloud_device_online_when_hub_is_configured(monkeypatch):
    monkeypatch.setattr(app_devices, "_adb_emu_ids", lambda: set())
    monkeypatch.setattr(app_devices, "_ios_simulator_online", lambda: False)
    monkeypatch.setattr(app_devices, "cloud_appium_url", lambda: "https://cloud.example.com/wd/hub")
    fake = FakeStore({"devices": []})
    monkeypatch.setattr(app_devices, "store", fake)

    devices = app_devices.ensure_device_catalog()
    cloud = next(d for d in devices if d["id"] == "D-CLOUD-ANDROID")
    assert cloud["status"] == "在线"
    assert cloud["serverUrl"] == "https://cloud.example.com/wd/hub"
    assert cloud["cloudProvider"] == "自定义云测平台"


def test_cloud_device_reports_blocking_reason_without_hub(monkeypatch):
    env = app_runner.probe_environment({"kind": "云测机器", "name": "云测机器", "serverUrl": "", "status": "在线"})
    assert env["ready"] is False
    assert any(c["key"] == "target" and "CLOUD_APPIUM_URL" in c["hint"] for c in env["checks"])


def test_cloud_device_caps_and_hub_are_transparent(monkeypatch):
    caps = app_runner.build_appium_caps({
        "kind": "云测机器", "name": "云真机", "platformName": "Android",
        "udid": "cloud-123", "cloudOptions": {"vendor": "demo"},
    })
    assert caps["platformName"] == "Android"
    assert caps["udid"] == "cloud-123"
    assert caps["cloud:options"] == {"vendor": "demo"}


def test_sync_app_testcases_creates_draft_only(monkeypatch):
    fake = FakeStore({
        "testCases": [{
            "id": "TC-APP-1", "projectId": "P-demo", "caseType": "app",
            "title": "词书流程", "steps": ["在App中进入「词书」", "点击词书条目", "校验页面状态"],
            "expected": "页面显示词书详情",
        }],
        "appCases": [],
    })
    monkeypatch.setattr(app_runner_router, "store", fake)

    result = app_runner_router.sync_cases_from_testcases(app_runner_router.BatchBody(), "P-demo")["data"]
    assert result["count"] == 1
    created = result["created"][0]
    assert created["id"] == "AC-SYNC-TC-APP-1"
    assert created["status"] == "草稿"
    assert created["sourceCaseId"] == "TC-APP-1"
    # 默认脚本框架已切到 Appium：生成的是 Python 脚本而不是 Maestro YAML
    assert created["framework"] == "Appium"
    assert "from appium import webdriver" in created["script"]

    # 重复同步不再生成副本
    again = app_runner_router.sync_cases_from_testcases(app_runner_router.BatchBody(), "P-demo")["data"]
    assert again["count"] == 0
