"""事件回调（Webhook）与外部缺陷系统推送（批次 4）。

- webhooks：回调登记（URL/订阅事件/HMAC 密钥/启用状态）；
- dispatch：事件触发点（任务完成/失败、缺陷新增）调用，签名 POST，失败不阻断主流程；
- webhookDeliveries：投递记录（最近 200 条），支持手动重投；
- defectSystems + push_defect：缺陷确认转正时按项目映射单向推送摘要。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from typing import Any

import httpx

from .logic import now_label
from .store import store

WEBHOOKS = "webhooks"
DELIVERIES = "webhookDeliveries"
DEFECT_SYSTEMS = "defectSystems"

EVENTS = ["任务完成", "任务失败", "缺陷新增"]
# HTTP 头值必须是 ASCII：头里传事件码，中文事件名放载荷
EVENT_CODES = {"任务完成": "task.completed", "任务失败": "task.failed", "缺陷新增": "defect.created"}
MAX_DELIVERIES = 200


def _sig(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def dispatch(pid: str, event: str, summary: dict[str, Any]) -> None:
    """向订阅该事件的启用回调投递载荷。任何异常都吞掉——回调失败不得影响主流程。"""
    try:
        hooks = [w for w in store.all(WEBHOOKS, pid)
                 if w.get("status") == "启用" and event in (w.get("events") or [])]
        for hook in hooks:
            _deliver(hook, pid, event, summary)
    except Exception:  # noqa: BLE001
        pass


def _deliver(hook: dict[str, Any], pid: str, event: str, summary: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "event": event,
        "projectId": pid,
        "summary": summary,
        "at": now_label(),
    }
    body = json.dumps(payload, ensure_ascii=False).encode()
    record: dict[str, Any] = {
        "id": f"DL-{secrets.token_hex(5)}",
        "projectId": pid,
        "webhookId": hook["id"],
        "webhookName": hook.get("name") or hook.get("url"),
        "event": event,
        "at": now_label(),
    }
    started = time.monotonic()
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(
                hook["url"],
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Hub-Signature-256": _sig(hook.get("secret", ""), body),
                    "X-Hub-Event": EVENT_CODES.get(event, "unknown"),
                },
            )
        record.update({"ok": resp.is_success, "statusCode": resp.status_code,
                       "durationMs": int((time.monotonic() - started) * 1000)})
    except Exception as exc:  # noqa: BLE001
        record.update({"ok": False, "statusCode": 0, "durationMs": int((time.monotonic() - started) * 1000),
                       "error": str(exc)[:200]})
    store.put(DELIVERIES, record["id"], record)
    # 只保留最近 N 条
    all_records = store.all(DELIVERIES, pid)
    for old in all_records[:-MAX_DELIVERIES]:
        store.delete(DELIVERIES, old["id"])
    return record


def retry(delivery_id: str, pid: str) -> dict[str, Any] | None:
    original = store.get(DELIVERIES, delivery_id, pid)
    if not original:
        return None
    hook = store.get(WEBHOOKS, original["webhookId"], pid)
    if not hook:
        return None
    # 从原始载荷重建（不存完整载荷，按事件重发摘要结构）
    return _deliver(hook, pid, original["event"], {"retryOf": delivery_id})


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
