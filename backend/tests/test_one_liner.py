"""一句话生成用例：端无关规划层与草稿发布链路回归。

LLM 全部通过 monkeypatch one_liner.chat_json 注入，不发真实请求。
"""
from __future__ import annotations

import pytest

from app import one_liner


APP_CASES = {
    "cases": [
        {"title": "打开设置并断言标题", "designMethod": "场景法", "priority": "P1", "steps": [
            {"raw": "启动设置", "keyword": "launch", "args": {"package": "com.android.settings"}, "confidence": "high"},
            {"raw": "等待", "keyword": "wait", "args": {"ms": "1000"}, "confidence": "high"},
            {"raw": "断言 Settings", "keyword": "assert", "args": {"expected": "Settings", "layer": "UI"}, "confidence": "high"},
        ]},
        {"title": "边界：滚动设置页", "designMethod": "边界值分析", "priority": "P2", "steps": [
            {"raw": "启动设置", "keyword": "launch", "args": {"package": "com.android.settings"}, "confidence": "high"},
            {"raw": "下滑", "keyword": "swipe", "args": {"from": "540,1900", "to": "540,600"}, "confidence": "medium"},
            {"raw": "断言 Display", "keyword": "assert", "args": {"expected": "Display"}, "confidence": "medium"},
        ]},
    ]
}

WEB_CASES = {
    "cases": [
        {"title": "登录页正常登录", "designMethod": "场景法", "priority": "P1", "steps": [
            {"raw": "打开登录页", "keyword": "nav", "args": {"target": "/login", "locator": "/login"}, "confidence": "high"},
            {"raw": "输入用户名", "keyword": "fill",
             "args": {"target": "用户名", "locator": "input[name='username']", "value": "{{TEST_VALUE}}"}, "confidence": "high"},
            {"raw": "点击登录", "keyword": "click", "args": {"target": "登录按钮", "locator": "button:has-text('登录')"}, "confidence": "high"},
            {"raw": "断言首页", "keyword": "assert", "args": {"expectation": "首页"}, "confidence": "medium"},
        ]},
        {"title": "异常：错误密码", "designMethod": "错误猜测", "priority": "P2", "steps": [
            {"raw": "打开登录页", "keyword": "nav", "args": {"target": "/login"}, "confidence": "high"},
            {"raw": "断言密码错误", "keyword": "assert", "args": {"expectation": "密码错误"}, "confidence": "medium"},
        ]},
    ]
}


def test_targets_registry():
    items = one_liner.targets()
    assert {i["key"] for i in items} == {"app", "webui", "api"}
    enabled = {i["key"] for i in items if i["enabled"]}
    assert enabled == {"app", "webui"}
    assert next(i for i in items if i["key"] == "api")["reason"]


def test_app_multi_case_plan(monkeypatch):
    monkeypatch.setattr(one_liner, "chat_json", lambda *_: APP_CASES)
    result = one_liner.plan("打开设置查看显示项", target="app", package_name="com.android.settings")
    assert result["engine"] == "llm"
    assert result["target"] == "app"
    assert result["contextUsed"] is False
    assert len(result["cases"]) == 2
    for case in result["cases"]:
        assert case["framework"] == "Appium"
        assert case["scan"]["verdict"] == "passed"
        assert "from appium import webdriver" in case["script"]
        assert "driver.activate_app('com.android.settings')" in case["script"]
        assert "driver.find_element" in case["script"]
        assert len(case["irSteps"]) == 3
        assert [s["index"] for s in case["irSteps"]] == [1, 2, 3]


def test_webui_multi_case_plan(monkeypatch):
    monkeypatch.setattr(one_liner, "chat_json", lambda *_: WEB_CASES)
    result = one_liner.plan("测试登录页", target="webui", base_url="http://127.0.0.1:8086")
    assert result["target"] == "webui"
    assert len(result["cases"]) == 2
    for case in result["cases"]:
        assert "Playwright" in case["framework"]
        assert "from playwright.sync_api import sync_playwright" in case["script"]
        assert "BASE = \"http://127.0.0.1:8086\"" in case["script"]
        assert case["scan"]["verdict"] == "passed"
    assert "page.goto(BASE + '/login'" in result["cases"][0]["script"]


def test_whitelist_sanitizes_unknown_keyword(monkeypatch):
    payload = {"cases": [{"title": "含非法关键字", "steps": [
        {"raw": "执行任意 shell", "keyword": "shell_exec", "args": {"cmd": "rm -rf /"}, "confidence": "high"},
        {"raw": "断言 OK", "keyword": "assert", "args": {"expected": "OK"}, "confidence": "high"},
    ]}]}
    monkeypatch.setattr(one_liner, "chat_json", lambda *_: payload)
    result = one_liner.plan("随便一句话", target="app")
    case = result["cases"][0]
    assert case["irSteps"][0]["keyword"] == "design_check"
    assert case["needsReview"] is True
    assert any("人工补全" in w or "人工核对" in w for w in case["warnings"])
    assert "rm -rf" not in case["script"]


def test_max_cases_and_title_dedup(monkeypatch):
    payload = {"cases": [{"title": f"用例 {i}", "steps": [
        {"raw": "断言 OK", "keyword": "assert", "args": {"expected": "OK"}, "confidence": "high"}]}
        for i in range(14)]}
    payload["cases"].append({"title": "用例 0", "steps": [
        {"raw": "断言 OK", "keyword": "assert", "args": {"expected": "OK"}, "confidence": "high"}]})
    monkeypatch.setattr(one_liner, "chat_json", lambda *_: payload)
    result = one_liner.plan("生成很多用例", target="app", limit=8)
    assert len(result["cases"]) == 8
    assert len({c["title"] for c in result["cases"]}) == 8
    assert any("去重" in w for w in result["warnings"])


def test_llm_unavailable_falls_back_to_rules(monkeypatch):
    def boom(*_):
        raise RuntimeError("模拟模型服务不可达")

    monkeypatch.setattr(one_liner, "chat_json", boom)
    for target in ("app", "webui"):
        result = one_liner.plan("打开设置查看显示项", target=target)
        assert result["engine"] == "rules"
        assert len(result["cases"]) == 1
        assert result["cases"][0]["needsReview"] is True
        assert any("回退规则编译" in w for w in result["warnings"])


def test_empty_output_also_falls_back(monkeypatch):
    monkeypatch.setattr(one_liner, "chat_json", lambda *_: {"cases": []})
    result = one_liner.plan("一句话", target="app")
    assert result["engine"] == "rules"


def test_reserved_api_target_is_rejected_explicitly():
    with pytest.raises(ValueError, match="API 端暂未接入"):
        one_liner.plan("生成下单接口用例", target="api")
    with pytest.raises(ValueError, match="不支持的生成目标"):
        one_liner.plan("一句话", target="unknown")


def test_context_only_injected_when_enabled(monkeypatch):
    prompts: list[str] = []
    monkeypatch.setattr(one_liner, "chat_json",
                        lambda system, _user: (prompts.append(system), APP_CASES)[1])
    one_liner.plan("打开设置", target="app", use_context=False, context_text="id=login\ntext=Settings")
    assert "未提供页面定位上下文" in prompts[-1]
    assert "id=login" not in prompts[-1]
    result = one_liner.plan("打开设置", target="app", use_context=True, context_text="\n".join(f"id=x{i}" for i in range(60)))
    assert result["contextUsed"] is True
    assert result["contextLines"] == 40
    assert "id=x39" in prompts[-1]
    assert "id=x40" not in prompts[-1]


def test_invalid_input():
    with pytest.raises(ValueError, match="请输入一句话"):
        one_liner.plan("  ", target="app")


def test_save_recompiles_and_publishes_to_both_assets(monkeypatch):
    from app.store import store

    monkeypatch.setattr(one_liner, "chat_json", lambda *_: APP_CASES)
    plan = one_liner.plan("打开设置", target="app", package_name="com.android.settings")
    # 前端回传的 script 被篡改，服务端必须按 IR 重新编译
    tampered = [{**plan["cases"][0], "script": "# 恶意占位\nimport os\nos.system('x')"}]
    saved = one_liner.save_drafts("P-one-liner-test", "app", "打开设置", tampered)
    assert saved["count"] == 1
    draft_id = saved["created"][0]["id"]
    assert saved["created"][0]["status"] == "草稿"
    assert "os.system" not in saved["created"][0]["script"]
    assert "driver.activate_app('com.android.settings')" in saved["created"][0]["script"]
    assert store.get(one_liner.DRAFTS, draft_id, "P-one-liner-test")

    published = one_liner.publish_draft("P-one-liner-test", draft_id)
    assert published["collection"] == "appCases"
    asset = store.get("appCases", published["assetId"], "P-one-liner-test")
    assert asset["status"] == "已确认"
    assert asset["framework"] == "Appium"
    with pytest.raises(ValueError, match="已发布"):
        one_liner.publish_draft("P-one-liner-test", draft_id)

    monkeypatch.setattr(one_liner, "chat_json", lambda *_: WEB_CASES)
    web_plan = one_liner.plan("测试登录", target="webui", base_url="http://127.0.0.1:8086")
    web_saved = one_liner.save_drafts("P-one-liner-test", "webui", "测试登录",
                                     [web_plan["cases"][0]], base_url="http://127.0.0.1:8086")
    web_id = web_saved["created"][0]["id"]
    web_pub = one_liner.publish_draft("P-one-liner-test", web_id)
    assert web_pub["collection"] == "uiScripts"
    script = store.get("uiScripts", web_pub["assetId"], "P-one-liner-test")
    assert script["status"] == "启用"
    assert script["ir"]["caseId"]
    assert "page.goto(BASE + '/login'" in script["content"]
    assert len(one_liner.list_drafts("P-one-liner-test")) == 2
    store.delete(one_liner.DRAFTS, draft_id)
    store.delete(one_liner.DRAFTS, web_id)
    store.delete("appCases", published["assetId"])
    store.delete("uiScripts", web_pub["assetId"])


def test_delete_rejects_published_draft():
    from app.store import store

    draft_id = "OL-delete-test"
    store.put(one_liner.DRAFTS, draft_id, {"id": draft_id, "projectId": "P-del",
                                          "status": "已发布", "target": "app"})
    with pytest.raises(ValueError, match="已发布草稿不可删除"):
        one_liner.delete_draft("P-del", draft_id)
    store.delete(one_liner.DRAFTS, draft_id)


def test_http_round_trip_plan_save_publish(app_client, admin_headers, monkeypatch):
    """真实 HTTP 链路：targets → plan → save → drafts → publish → 正式资产。"""
    from app.store import store

    monkeypatch.setattr(one_liner, "chat_json", lambda *_: APP_CASES)
    base = "/api/v1/one-liner"

    r = app_client.get(f"{base}/targets", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert {t["key"] for t in r.json()["data"]} == {"app", "webui", "api"}

    r = app_client.post(f"{base}/plan", headers=admin_headers,
                        json={"sentence": "打开设置查看显示项", "target": "app",
                              "packageName": "com.android.settings"})
    assert r.status_code == 200, r.text
    plan = r.json()["data"]
    assert plan["engine"] == "llm" and len(plan["cases"]) == 2

    r = app_client.post(f"{base}/drafts", headers=admin_headers,
                        json={"sentence": "打开设置查看显示项", "target": "app",
                              "packageName": "com.android.settings",
                              "cases": plan["cases"][:1]})
    assert r.status_code == 200, r.text
    saved = r.json()["data"]
    assert saved["count"] == 1
    draft_id = saved["created"][0]["id"]
    assert saved["created"][0]["status"] == "草稿"

    r = app_client.get(f"{base}/drafts", headers=admin_headers)
    assert any(d["id"] == draft_id for d in r.json()["data"])

    r = app_client.post(f"{base}/drafts/{draft_id}/publish", headers=admin_headers, json={})
    assert r.status_code == 200, r.text
    asset_id = r.json()["data"]["assetId"]
    assert r.json()["data"]["collection"] == "appCases"
    assert store.get("appCases", asset_id)["status"] == "已确认"

    # 重复发布被拒；删除已发布草稿被拒；未登录访问被拒
    assert app_client.post(f"{base}/drafts/{draft_id}/publish",
                           headers=admin_headers, json={}).status_code == 400
    assert app_client.delete(f"{base}/drafts/{draft_id}", headers=admin_headers).status_code == 400
    assert app_client.post(f"{base}/plan", json={"sentence": "x", "target": "app"}).status_code in (401, 403)

    store.delete("appCases", asset_id)
    store.delete(one_liner.DRAFTS, draft_id)


def test_http_rejects_reserved_target(app_client, admin_headers):
    r = app_client.post("/api/v1/one-liner/plan", headers=admin_headers,
                         json={"sentence": "生成下单接口用例", "target": "api"})
    assert r.status_code == 400
    assert "API 端暂未接入" in r.text
