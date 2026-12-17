"""App 执行器：注册 / 推荐 / 环境探测 / 草稿预览 / 无环境不伪造通过。"""
from __future__ import annotations

import importlib

import pytest


def test_app_plugin_registered():
    reg = importlib.import_module("app.executors.registry")
    keys = {p["key"] for p in reg.list_plugins()}
    assert "app" in keys
    app = next(p for p in reg.list_plugins() if p["key"] == "app")
    assert app["framework"] == "Appium"
    assert "app" in app["caseTypes"]


def test_recommend_by_platform():
    reg = importlib.import_module("app.executors.registry")
    assert reg.recommend(["app"], "functional") == "app"
    assert reg.recommend(["web", "h5"], "functional") == "webui"
    assert reg.recommend([], "api") == "api"
    assert reg.recommend(["mp"], "functional") == "mp"
    assert reg.recommend(["app"], "pytest") == "pytest"


def test_probe_environment_no_fake():
    runner = importlib.import_module("app.app_runner")
    env = runner.probe_environment()
    assert isinstance(env["ready"], bool)
    assert isinstance(env["checks"], list)
    assert {"java", "maestro", "adb"} == {c["key"] for c in env["checks"]}
    # 缺依赖时必须给出原因，不能假装就绪
    if not env["ready"]:
        assert env["reason"]


def test_build_preview_always_works():
    runner = importlib.import_module("app.app_runner")
    preview = runner.build_preview({
        "id": "TC-APP-1", "title": "书～App流程",
        "steps": ["在App中进入「词书」", "点击开始学习", "校验页面状态"],
    })
    assert preview["caseId"] == "TC-APP-1"
    assert preview["irSteps"]
    # 默认脚本框架已切到 Appium（Python），不再是 Maestro YAML
    assert "from appium import webdriver" in preview["script"]


def test_run_on_device_without_env_returns_unable(monkeypatch):
    runner = importlib.import_module("app.app_runner")
    monkeypatch.setattr(runner, "probe_environment", lambda *_args, **_kwargs: {
        "ready": False, "reason": "测试：无 Maestro 环境", "checks": [], "serverUrl": "", "adbPath": "", "devicesOnline": 0,
    })
    outcome = runner.run_on_device({"irSteps": [{"index": 1, "keyword": "click", "raw": "点击", "args": {}}]})
    assert outcome["verdict"] == "无法执行"
    assert "无 Maestro 环境" in outcome["detail"]
    # 关键：不伪造通过、不伪造步骤
    assert outcome["steps"] == []
    # 执行记录页需要稳定的耗时字段：未执行时明确记为「-」
    assert outcome["duration"] == "-"
