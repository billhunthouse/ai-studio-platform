"""row39 消息模板：内置模板、CRUD、变量渲染、按渠道选模板、异常回落。"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import webhooks
from app.main import app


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
        _FakeClient.calls.append({"url": url, "content": content, "headers": headers})
        return _FakeResp()


@pytest.fixture()
def client(admin_headers):
    return TestClient(app, headers=admin_headers)


def _clean_templates():
    """清掉非内置模板，保证用例之间互不影响。"""
    webhooks._ensure_templates()
    for tpl in webhooks.store.all(webhooks.TEMPLATES):
        if not tpl.get("builtin"):
            webhooks.store.delete(webhooks.TEMPLATES, tpl["id"])


# ---------------- 内置模板 ----------------

def test_builtin_templates_seeded_for_every_event():
    """每个事件都应有一条通配渠道的内置模板，不漏事件。"""
    templates = webhooks.list_templates()
    events = {t["event"] for t in templates if t.get("channelType") == "*"}
    for event in webhooks.EVENTS:
        assert event in events, f"事件 {event} 缺内置模板"


def test_ensure_templates_is_idempotent():
    """重复补齐不应产生重复记录。"""
    before = len(webhooks.list_templates())
    webhooks._ensure_templates()
    webhooks._ensure_templates()
    assert len(webhooks.list_templates()) == before


# ---------------- 模板选择优先级 ----------------

def test_pick_template_prefers_exact_channel_match():
    """企业微信 + 任务失败 应命中专门的 markdown 模板，而不是通配模板。"""
    tpl = webhooks.pick_template("任务失败", "企业微信")
    assert tpl is not None
    assert tpl["channelType"] == "企业微信"


def test_pick_template_falls_back_to_wildcard_channel():
    """邮件有专属模板，飞书没有 → 飞书应回落到同事件的通配渠道模板。"""
    tpl = webhooks.pick_template("任务完成", "飞书 Webhook")
    assert tpl is not None
    assert tpl["channelType"] == "*"
    assert tpl["event"] == "任务完成"


def test_pick_template_returns_none_for_unknown_event():
    """未知事件且无通配模板时返回 None（由调用方回落默认文案）。"""
    _clean_templates()
    for tpl in webhooks.list_templates():
        if tpl.get("event") == "*" and tpl.get("channelType") == "*":
            webhooks.store.delete(webhooks.TEMPLATES, tpl["id"])
    assert webhooks.pick_template("不存在的自定义事件", "飞书 Webhook") is None


# ---------------- 渲染 ----------------

def test_render_template_substitutes_all_known_vars():
    tpl = {
        "titleTpl": "$event · $title",
        "bodyTpl": "项目 $project / 状态 $status / $detail / $time",
    }
    title, body = webhooks.render_template(tpl, {
        "event": "任务失败", "title": "回归", "project": "ecommerce",
        "status": "失败", "detail": "3 条断言不通过", "time": "23:00",
    })
    assert title == "任务失败 · 回归"
    assert "ecommerce" in body and "3 条断言不通过" in body
    assert "$" not in body, "已知变量应全部替换"


def test_render_template_keeps_unknown_placeholder():
    """safe_substitute：未知变量原样保留，不抛 KeyError。"""
    tpl = {"titleTpl": "$event", "bodyTpl": "未知变量 $nope 保留"}
    _, body = webhooks.render_template(tpl, {"event": "日报"})
    assert "$nope" in body


def test_render_template_tolerates_none_values():
    tpl = {"titleTpl": "$title", "bodyTpl": "x=$status"}
    title, body = webhooks.render_template(tpl, {"title": None, "status": None})
    assert title == ""
    assert body == "x="


# ---------------- 完整消息 ----------------

def test_build_message_uses_template_and_returns_title():
    title, body = webhooks.build_message(
        "任务失败", {"name": "接口回归", "taskId": "T-9"}, "ecommerce", "飞书 Webhook")
    assert "接口回归" in title
    assert "ecommerce" in body


def test_build_message_truncates_long_detail():
    """detail 超 400 字符要截断，避免刷屏。"""
    big = {"name": "x", "payload": "A" * 900}
    _, body = webhooks.build_message("任务失败", big, "p1", "飞书 Webhook")
    assert "…" in body
    assert len(body) < 1200


def test_build_message_test_flag_uses_test_template():
    title, body = webhooks.build_message("任务失败", {}, "p1", "飞书 Webhook", test=True)
    assert "测试通知" in title or "测试通知" in body
    assert "手动触发" in body


def test_send_records_template_id(monkeypatch):
    """投递记录要带上实际使用的模板 id，便于排查。"""
    _FakeClient.calls = []
    monkeypatch.setattr("app.webhooks.httpx.Client", _FakeClient)
    channel = {"id": "CH-X", "name": "飞书群", "type": "飞书 Webhook",
               "target": "https://open.feishu.cn/x", "source": "channel"}
    record = webhooks.send(channel, "任务失败", {"name": "t"}, "p1")
    assert record["ok"] is True
    assert record["templateId"] == "TPL-TASK-FAILED"
    assert record["title"]


def test_send_wecom_uses_markdown_payload(monkeypatch):
    """企业微信应发 markdown 而不是 text，才能用模板里的加粗。"""
    _FakeClient.calls = []
    monkeypatch.setattr("app.webhooks.httpx.Client", _FakeClient)
    channel = {"id": "CH-W", "name": "企微", "type": "企业微信",
               "target": "https://qyapi.weixin.qq.com/x", "source": "channel"}
    webhooks.send(channel, "任务失败", {"name": "t"}, "p1")
    body = json.loads(_FakeClient.calls[-1]["content"])
    assert body["msgtype"] == "markdown"
    assert "content" in body["markdown"]


# ---------------- 路由 CRUD ----------------

def test_list_templates_endpoint_returns_meta(client):
    r = client.get("/api/v1/admin/templates")
    assert r.status_code == 200
    data = r.json()["data"]
    assert len(data["templates"]) >= len(webhooks.EVENTS)
    assert "任务失败" in data["events"]
    assert "飞书 Webhook" in data["channelTypes"]
    assert "title" in data["vars"]


def test_create_update_delete_custom_template(client):
    _clean_templates()
    created = client.post("/api/v1/admin/templates", json={
        "event": "日报", "channelType": "邮件",
        "titleTpl": "日报 · $title", "bodyTpl": "项目 $project\n$detail",
    })
    assert created.status_code == 200
    tid = created.json()["data"]["id"]

    updated = client.put(f"/api/v1/admin/templates/{tid}", json={
        "event": "日报", "channelType": "邮件",
        "titleTpl": "改后 · $title", "bodyTpl": "新正文",
    })
    assert updated.status_code == 200
    assert updated.json()["data"]["titleTpl"] == "改后 · $title"

    deleted = client.delete(f"/api/v1/admin/templates/{tid}")
    assert deleted.status_code == 200
    assert webhooks.get_template(tid) is None


def test_create_template_rejects_unknown_event(client):
    r = client.post("/api/v1/admin/templates", json={
        "event": "不存在的事件", "channelType": "*", "titleTpl": "t", "bodyTpl": "b"})
    assert r.status_code == 400


def test_create_template_rejects_unknown_channel(client):
    r = client.post("/api/v1/admin/templates", json={
        "event": "日报", "channelType": "钉钉", "titleTpl": "t", "bodyTpl": "b"})
    assert r.status_code == 400


def test_create_template_rejects_both_empty(client):
    r = client.post("/api/v1/admin/templates", json={
        "event": "日报", "channelType": "*", "titleTpl": "", "bodyTpl": ""})
    assert r.status_code == 400


def test_builtin_template_cannot_be_deleted(client):
    r = client.delete("/api/v1/admin/templates/TPL-TASK-FAILED")
    assert r.status_code == 400


def test_builtin_template_text_is_editable(client):
    """内置模板允许改文案，但 builtin 标记保留。"""
    r = client.put("/api/v1/admin/templates/TPL-TASK-FAILED", json={
        "event": "任务失败", "channelType": "*",
        "titleTpl": "自定义标题 $title", "bodyTpl": "自定义正文 $project"})
    assert r.status_code == 200
    assert r.json()["data"]["builtin"] is True
    # 还原，避免污染其他用例
    webhooks.save_template({
        "event": "任务失败", "channelType": "*",
        "titleTpl": "$event · $title", "bodyTpl": webhooks._DEFAULT_BODY,
    }, "TPL-TASK-FAILED")


def test_preview_saved_template(client):
    r = client.post("/api/v1/admin/templates/TPL-TASK-FAILED/preview", json={
        "context": {"event": "任务失败", "title": "冒烟", "project": "p1",
                    "detail": "d", "time": "t"}})
    assert r.status_code == 200
    assert "冒烟" in r.json()["data"]["title"]


def test_preview_unsaved_template(client):
    r = client.post("/api/v1/admin/templates/preview", json={
        "event": "日报", "channelType": "*",
        "titleTpl": "即时预览 $title", "bodyTpl": "正文 $project",
        "context": {"title": "T", "project": "P"}})
    assert r.status_code == 200
    assert r.json()["data"]["title"] == "即时预览 T"


def test_preview_missing_template_404(client):
    r = client.post("/api/v1/admin/templates/TPL-NOT-EXIST/preview", json={"context": {}})
    assert r.status_code == 404


def test_reset_restores_builtin_text(client):
    webhooks.save_template({"event": "任务失败", "channelType": "*",
                            "titleTpl": "脏数据", "bodyTpl": "脏正文"}, "TPL-TASK-FAILED")
    r = client.post("/api/v1/admin/templates/reset")
    assert r.status_code == 200
    tpl = webhooks.get_template("TPL-TASK-FAILED")
    assert tpl["titleTpl"] == "$event · $title"


def test_update_missing_template_404(client):
    r = client.put("/api/v1/admin/templates/TPL-NOPE", json={
        "event": "日报", "channelType": "*", "titleTpl": "t", "bodyTpl": "b"})
    assert r.status_code == 404
