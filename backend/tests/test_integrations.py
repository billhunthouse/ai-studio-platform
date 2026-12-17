"""集成中心（批次 4）：事件回调签名投递、重投、缺陷系统推送。"""
from __future__ import annotations

import hashlib
import hmac
import json


class _FakeResp:
    def __init__(self, code: int = 200):
        self.status_code = code
        self.is_success = 200 <= code < 300


class _FakeClient:
    """拦截 httpx.Client：记录请求体与请求头，返回伪响应。"""
    calls: list[dict] = []

    def __init__(self, *a, **kw): ...
    def __enter__(self): return self
    def __exit__(self, *a): return False

    def post(self, url, content=None, headers=None, json=None):  # noqa: A002
        _FakeClient.calls.append({"url": url, "content": content, "headers": headers, "json": json})
        return _FakeResp(200)


def _setup(monkeypatch):
    _FakeClient.calls = []
    monkeypatch.setattr("app.webhooks.httpx.Client", _FakeClient)


def _call_for(url: str):
    """统一通知后平台渠道也会投递，按 URL 精确定位目标回调的请求。"""
    return next(c for c in _FakeClient.calls if c["url"] == url)


def _delivery_for(deliveries, name: str):
    return next(d for d in deliveries if d.get("channelName") == name or d.get("webhookName") == name)


def _create_hook(app_client, admin_headers, events=("任务失败",)):
    resp = app_client.post("/api/v1/integrations/webhooks", headers=admin_headers,
                           json={"name": "CI 群", "url": "https://hooks.example.com/in", "events": list(events)})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def test_task_failure_triggers_signed_webhook(app_client, admin_headers, monkeypatch) -> None:
    _setup(monkeypatch)
    hook = _create_hook(app_client, admin_headers)
    app_client.post("/api/v1/tasks", headers=admin_headers, json={"name": "验收任务", "type": "生成"})
    tasks = app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]
    app_client.post(f"/api/v1/tasks/{tasks[0]['id']}/finish", headers=admin_headers, json={"ok": False, "result": "挂了"})
    assert _FakeClient.calls, "任务失败应触发回调"
    call = _call_for("https://hooks.example.com/in")
    payload = call["content"]
    # HMAC-SHA256 签名头校验
    expected = "sha256=" + hmac.new(hook["secret"].encode(), payload, hashlib.sha256).hexdigest()
    assert call["headers"]["X-Hub-Signature-256"] == expected
    assert json.loads(payload)["event"] == "任务失败"
    # 投递记录可查
    deliveries = app_client.get("/api/v1/integrations/webhook-deliveries", headers=admin_headers).json()["data"]
    hook_delivery = _delivery_for(deliveries, "CI 群")
    assert hook_delivery["ok"] is True and hook_delivery["statusCode"] == 200


def test_delivery_retry(app_client, admin_headers, monkeypatch) -> None:
    _setup(monkeypatch)
    _create_hook(app_client, admin_headers, events=("任务完成",))
    app_client.post("/api/v1/tasks", headers=admin_headers, json={"name": "验收任务2", "type": "生成"})
    tasks = app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]
    app_client.post(f"/api/v1/tasks/{tasks[0]['id']}/finish", headers=admin_headers, json={"ok": True})
    deliveries = app_client.get("/api/v1/integrations/webhook-deliveries", headers=admin_headers).json()["data"]
    target = _delivery_for(deliveries, "CI 群")
    before = len(_FakeClient.calls)
    resp = app_client.post(f"/api/v1/integrations/webhook-deliveries/{target['id']}/retry", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    assert len(_FakeClient.calls) == before + 1


def test_defect_confirm_pushes_external(app_client, admin_headers, monkeypatch) -> None:
    _setup(monkeypatch)
    # 登记外部缺陷系统
    resp = app_client.post("/api/v1/integrations/defect-systems", headers=admin_headers,
                           json={"name": "外部缺陷系统", "type": "自研 Webhook", "baseUrl": "https://zentao.example.com/api", "credentialRef": "zt-token"})
    assert resp.status_code == 200, resp.text
    # 造一条缺陷草稿并确认转正
    drafts = app_client.get("/api/v1/defect-drafts", headers=admin_headers).json()["data"]
    if drafts:
        draft_id = drafts[0]["id"]
    else:
        created = app_client.post("/api/v1/defect-drafts", headers=admin_headers,
                                  json={"title": "验收缺陷", "detail": "x", "source": "API 测试"})
        assert created.status_code == 200, created.text
        draft_id = created.json()["data"]["id"]
    resp = app_client.post(f"/api/v1/defect-drafts/{draft_id}/confirm", headers=admin_headers,
                           json={"severity": "P1", "assignee": ""})
    assert resp.status_code == 200, resp.text
    assert any(c["url"] == "https://zentao.example.com/api" for c in _FakeClient.calls), "转正应推送外部缺陷系统"


def test_webhook_headers_are_ascii(app_client, admin_headers, monkeypatch) -> None:
    """回归：HTTP 头值必须是 ASCII——中文事件名不能进头（真实投递曾因此失败）。"""
    _setup(monkeypatch)
    _create_hook(app_client, admin_headers)
    app_client.post("/api/v1/tasks", headers=admin_headers, json={"name": "头编码验收", "type": "生成"})
    tasks = app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]
    app_client.post(f"/api/v1/tasks/{tasks[0]['id']}/finish", headers=admin_headers, json={"ok": False})
    call = _call_for("https://hooks.example.com/in")
    for value in call["headers"].values():
        value.encode("ascii")  # 非 ASCII 会抛 UnicodeEncodeError
    assert call["headers"]["X-Hub-Event"] == "task.failed"
    assert json.loads(call["content"])["event"] == "任务失败"  # 中文在载荷里
