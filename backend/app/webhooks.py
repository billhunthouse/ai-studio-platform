"""统一通知体系：渠道、事件回调、投递记录与重投。

- channels：平台级通知渠道（飞书/企业微信 Webhook、邮件、自定义签名 Webhook）；
- webhooks：项目级事件回调登记（兼容既有接口，统一走同一发送引擎）；
- dispatch：任务完成/失败、缺陷新增等事件触发，按订阅匹配渠道，失败不阻断主流程；
- webhookDeliveries：两套机制共用的投递记录（最近 200 条），支持手动重投；
- notificationSettings：全局通知开关（持久化，关闭后所有渠道静默）；
- defectSystems + push_defect：缺陷确认转正时按项目映射单向推送摘要。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import time
from email.message import EmailMessage
from typing import Any

import httpx

from .logic import now_label
from .store import store

WEBHOOKS = "webhooks"
CHANNELS = "channels"
DELIVERIES = "webhookDeliveries"
DEFECT_SYSTEMS = "defectSystems"
SETTINGS = "notificationSettings"

EVENTS = ["任务完成", "任务失败", "缺陷新增", "日报", "Token 告警", "评审邀请"]
# HTTP 头值必须是 ASCII：头里传事件码，中文事件名放载荷
EVENT_CODES = {
    "任务完成": "task.completed",
    "任务失败": "task.failed",
    "缺陷新增": "defect.created",
    "日报": "daily.report",
    "Token 告警": "token.alert",
    "评审邀请": "review.invite",
}
CHANNEL_TYPES = ("飞书 Webhook", "企业微信", "邮件", "自定义 Webhook")
MAX_DELIVERIES = 200


def _sig(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


# ---------------- 统一渠道视图 ----------------

def unified_channels(pid: str | None = None) -> list[dict[str, Any]]:
    """平台渠道 + 项目事件回调合并成同一种结构；pid=None 返回全部。"""
    result: list[dict[str, Any]] = []
    for ch in store.all(CHANNELS):
        scope = ch.get("projectId") or "*"
        if pid and scope not in ("*", pid):
            continue
        item = dict(ch)
        item.setdefault("event", "任务失败")
        item.setdefault("status", "启用")
        item.setdefault("target", "")
        item.update({"source": "channel", "projectId": scope, "secret": ch.get("secret") or ""})
        result.append(item)
    for hook in store.all(WEBHOOKS, pid):
        events = hook.get("events") or []
        result.append({
            "id": hook["id"],
            "name": hook.get("name") or hook.get("url") or hook["id"],
            "type": "自定义 Webhook",
            "event": "、".join(events),
            "events": events,
            "target": hook.get("url", ""),
            "secret": hook.get("secret", ""),
            "status": hook.get("status", "启用"),
            "source": "hook",
            "projectId": hook.get("projectId") or "*",
        })
    return result


def find_channel(channel_id: str, pid: str | None = None) -> dict[str, Any] | None:
    return next((c for c in unified_channels(pid) if c.get("id") == channel_id), None)


def _subscribed(channel: dict[str, Any], event: str) -> bool:
    events = channel.get("events")
    if isinstance(events, list) and events:
        return event in events
    raw = str(channel.get("event") or "")
    parts = [p.strip() for p in re.split(r"[、,，;；]", raw)]
    return event in parts or "全部事件" in parts


# ---------------- 全局开关（持久化） ----------------

def global_enabled() -> bool:
    cfg = store.single(SETTINGS, None)
    if isinstance(cfg, dict):
        return cfg.get("enabled", True) is not False
    if isinstance(cfg, bool):
        return cfg
    return True


def set_global_enabled(enabled: bool) -> bool:
    store.set_single(SETTINGS, {"enabled": bool(enabled)})
    return bool(enabled)


# ---------------- 真实发送 ----------------

def _message(event: str, summary: dict[str, Any], pid: str, test: bool) -> str:
    if test:
        return (f"【测试通知】渠道连通性验证\n事件：{event}\n项目：{pid or '全局'}\n"
                f"时间：{now_label()}\n这是一条由管理员手动触发的测试消息。")
    title = summary.get("name") or summary.get("title") or summary.get("taskId") or ""
    detail = json.dumps(summary, ensure_ascii=False)
    if len(detail) > 400:
        detail = detail[:400] + "…"
    return f"【{event}】{title}\n项目：{pid or '全局'}\n{detail}\n时间：{now_label()}"


def _send_email(to: str, text: str) -> None:
    """用环境变量里的 SMTP 配置发信；缺配置直接抛错，由调用方如实记录投递失败。"""
    host = os.getenv("SMTP_HOST", "")
    port = int(os.getenv("SMTP_PORT", "465") or 465)
    user = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM") or user
    if not host or not user or not password or not sender:
        raise RuntimeError("邮件渠道未配置：需设置 SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD / SMTP_FROM")
    msg = EmailMessage()
    msg["Subject"] = "AI 测试平台通知"
    msg["From"] = sender
    msg["To"] = to
    msg.set_content(text)
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=5) as smtp:
            smtp.login(user, password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=5) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(msg)


def send(
    channel: dict[str, Any],
    event: str,
    summary: dict[str, Any],
    pid: str | None = None,
    *,
    test: bool = False,
    retry_of: str | None = None,
) -> dict[str, Any]:
    """按渠道类型真实发送，并统一写入投递记录。任何异常都记录为失败而不抛出。"""
    target_pid = pid or channel.get("projectId") or ""
    if target_pid == "*":
        target_pid = ""
    text = _message(event, summary, target_pid, test)
    record: dict[str, Any] = {
        "id": f"DL-{secrets.token_hex(5)}",
        "projectId": target_pid,
        "channelId": channel.get("id", ""),
        "channelName": channel.get("name") or channel.get("target") or "",
        "channelType": channel.get("type") or "自定义 Webhook",
        "source": channel.get("source") or "channel",
        "event": event,
        "at": now_label(),
        "test": bool(test),
    }
    if retry_of:
        record["retryOf"] = retry_of
    started = time.monotonic()

    def elapsed() -> int:
        return int((time.monotonic() - started) * 1000)

    target = channel.get("target") or channel.get("url") or ""
    ctype = channel.get("type") or "自定义 Webhook"
    try:
        if ctype == "邮件":
            _send_email(target, text)
            record.update({"ok": True, "statusCode": 0, "durationMs": elapsed()})
        else:
            if ctype == "飞书 Webhook":
                body = json.dumps({"msg_type": "text", "content": {"text": text}}, ensure_ascii=False).encode()
            elif ctype == "企业微信":
                body = json.dumps({"msgtype": "text", "text": {"content": text}}, ensure_ascii=False).encode()
            else:  # 自定义 Webhook / 事件回调：保持 HMAC 签名协议
                payload = {"event": event, "projectId": target_pid, "summary": summary, "at": now_label()}
                body = json.dumps(payload, ensure_ascii=False).encode()
            headers = {"Content-Type": "application/json"}
            if ctype not in ("飞书 Webhook", "企业微信"):
                headers["X-Hub-Signature-256"] = _sig(channel.get("secret", ""), body)
                headers["X-Hub-Event"] = EVENT_CODES.get(event, "unknown")
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(target, content=body, headers=headers)
            record.update({"ok": resp.is_success, "statusCode": resp.status_code, "durationMs": elapsed()})
    except Exception as exc:  # noqa: BLE001
        record.update({"ok": False, "statusCode": 0, "durationMs": elapsed(), "error": str(exc)[:200]})

    store.put(DELIVERIES, record["id"], record)
    # 只保留最近 N 条
    for old in store.all(DELIVERIES, target_pid or None)[:-MAX_DELIVERIES]:
        store.delete(DELIVERIES, old["id"])
    return record


def list_deliveries(pid: str | None = None) -> list[dict[str, Any]]:
    """统一投递记录视图：兼容早期只有 webhookId/webhookName 的历史记录。"""
    rows: list[dict[str, Any]] = []
    for raw in store.all(DELIVERIES, pid):
        record = dict(raw)
        record.setdefault("channelId", record.get("webhookId") or "")
        record.setdefault("channelName", record.get("webhookName") or record.get("channelId") or "")
        record.setdefault("channelType", "自定义 Webhook")
        record.setdefault("source", "hook")
        rows.append(record)
    return list(reversed(rows))


def test_channel(channel_id: str, pid: str | None = None) -> dict[str, Any] | None:
    channel = find_channel(channel_id, pid)
    if not channel:
        return None
    return send(channel, "任务失败", {"name": "发送测试"}, channel.get("projectId") if channel.get("projectId") != "*" else pid, test=True)


def dispatch(pid: str, event: str, summary: dict[str, Any]) -> None:
    """向订阅该事件的启用渠道投递载荷。任何异常都吞掉——通知失败不得影响主流程。"""
    try:
        if not global_enabled():
            return
        for channel in unified_channels(pid):
            if channel.get("status") == "启用" and _subscribed(channel, event):
                send(channel, event, summary, pid)
    except Exception:  # noqa: BLE001
        pass


def _deliver(hook: dict[str, Any], pid: str, event: str, summary: dict[str, Any]) -> dict[str, Any]:
    """兼容既有调用：把项目事件回调记录转成统一渠道后发送。"""
    return send({
        **hook,
        "type": "自定义 Webhook",
        "source": "hook",
        "target": hook.get("url", ""),
        "event": "、".join(hook.get("events") or []),
    }, event, summary, pid)


def retry(delivery_id: str, pid: str | None = None) -> dict[str, Any] | None:
    original = store.get(DELIVERIES, delivery_id, pid)
    if not original:
        return None
    scope = pid or original.get("projectId") or None
    channel = find_channel(original.get("channelId") or original.get("webhookId") or "", scope)
    if not channel:
        return None
    return send(channel, original.get("event") or "任务失败", {"retryOf": delivery_id},
                scope or channel.get("projectId"), retry_of=delivery_id)


# ---------------- 外部缺陷系统 ----------------

def push_defect(pid: str, defect: dict[str, Any]) -> None:
    """缺陷确认转正 → 按项目映射的外部缺陷系统推送摘要。失败不阻断，结果由调用方记录。"""
    systems = [s for s in store.all(DEFECT_SYSTEMS, pid) if s.get("status") == "启用"]
    results = []
    for sys_ in systems:
        payload = {
            "title": defect.get("title"),
            "severity": defect.get("severity"),
            "source": defect.get("source"),
            "id": defect.get("id"),
            "projectId": pid,
            "at": now_label(),
        }
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(sys_["baseUrl"], json=payload)
            results.append({"system": sys_.get("name"), "ok": resp.is_success,
                            "statusCode": resp.status_code, "at": now_label()})
        except Exception as exc:  # noqa: BLE001
            results.append({"system": sys_.get("name"), "ok": False, "error": str(exc)[:200], "at": now_label()})
    if results:
        defect["externalPush"] = results
        store.put("defects", defect["id"], defect)
