"""统一通知体系：真实发送、统一投递记录、全局开关、重投。"""
from __future__ import annotations

import json


class _FakeResp:
    def __init__(self, code: int = 200):
        self.status_code = code
        self.is_success = 200 <= code < 300


class _FakeClient:
    calls: list[dict] = []

    def __init__(self, *a, **kw): ...
    def __enter__(self): return self
    def __exit__(self, *a): return False

    def post(self, url, content=None, headers=None, json=None):  # noqa: A002
        _FakeClient.calls.append({"url": url, "content": content, "headers": headers, "json": json})
        return _FakeResp()


def _setup(monkeypatch):
    _FakeClient.calls = []
    monkeypatch.setattr("app.webhooks.httpx.Client", _FakeClient)


def _find(channels, name: str):
    return next(c for c in channels if c["name"] == name)


def _create_channel(app_client, admin_headers, *, name="验收飞书群", ctype="飞书 Webhook",
                    target="https://feishu.example.com/hook", event="任务失败"):
    resp = app_client.post("/api/v1/admin/channels", headers=admin_headers,
                           json={"name": name, "type": ctype, "event": event, "target": target})
    assert resp.status_code == 200, resp.text
    return _find(resp.json()["data"], name)


def test_channel_test_really_posts_and_records(app_client, admin_headers, monkeypatch) -> None:
    """发送测试必须真实 POST，并写统一投递记录，而不是只弹前端 toast。"""
    _setup(monkeypatch)
    channel = _create_channel(app_client, admin_headers)
    resp = app_client.post(f"/api/v1/admin/channels/{channel['id']}/test", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    record = resp.json()["data"]
    assert record["ok"] is True and record["test"] is True
    assert record["channelId"] == channel["id"] and record["channelType"] == "飞书 Webhook"

    call = next(c for c in _FakeClient.calls if c["url"] == "https://feishu.example.com/hook")
    body = json.loads(call["content"])
    assert body["msg_type"] == "text" and "测试通知" in body["content"]["text"]

    deliveries = app_client.get("/api/v1/admin/notification-deliveries", headers=admin_headers).json()["data"]
    assert any(d["id"] == record["id"] for d in deliveries)


def test_unified_channels_merges_platform_channels_and_hooks(app_client, admin_headers) -> None:
    hook = app_client.post("/api/v1/integrations/webhooks", headers=admin_headers,
                           json={"name": "CI 回调", "url": "https://ci.example.com/in", "events": ["任务失败"]})
    assert hook.status_code == 200, hook.text
    channels = app_client.get("/api/v1/admin/channels", headers=admin_headers).json()["data"]
    assert any(c["source"] == "channel" for c in channels), "平台渠道应出现"
    merged = _find(channels, "CI 回调")
    assert merged["source"] == "hook"
    assert merged["type"] == "自定义 Webhook"
    assert merged["event"] == "任务失败"


def test_email_without_smtp_reports_failure(app_client, admin_headers, monkeypatch) -> None:
    monkeypatch.delenv("SMTP_HOST", raising=False)
    channel = _create_channel(app_client, admin_headers, name="邮件组", ctype="邮件", target="qa@example.com")
    record = app_client.post(f"/api/v1/admin/channels/{channel['id']}/test",
                             headers=admin_headers).json()["data"]
    assert record["ok"] is False
    assert "SMTP_HOST" in (record.get("error") or "")


def test_global_switch_persists_and_mutes_every_channel(app_client, admin_headers, monkeypatch) -> None:
    _setup(monkeypatch)
    _create_channel(app_client, admin_headers)
    resp = app_client.put("/api/v1/admin/notification-settings", headers=admin_headers, json={"enabled": False})
    assert resp.json()["data"]["enabled"] is False
    assert app_client.get("/api/v1/admin/notification-settings", headers=admin_headers).json()["data"]["enabled"] is False

    app_client.post("/api/v1/tasks", headers=admin_headers, json={"name": "静默验收", "type": "生成"})
    tasks = app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]
    app_client.post(f"/api/v1/tasks/{tasks[0]['id']}/finish", headers=admin_headers, json={"ok": False})
    assert _FakeClient.calls == [], "关闭全局开关后所有渠道都不应投递"

    app_client.put("/api/v1/admin/notification-settings", headers=admin_headers, json={"enabled": True})


def test_retry_reuses_unified_channel_record(app_client, admin_headers, monkeypatch) -> None:
    _setup(monkeypatch)
    channel = _create_channel(app_client, admin_headers, name="重投群")
    record = app_client.post(f"/api/v1/admin/channels/{channel['id']}/test",
                             headers=admin_headers).json()["data"]
    before = len(_FakeClient.calls)
    resp = app_client.post(f"/api/v1/admin/notification-deliveries/{record['id']}/retry", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    retried = resp.json()["data"]
    assert retried["retryOf"] == record["id"]
    assert len(_FakeClient.calls) == before + 1
