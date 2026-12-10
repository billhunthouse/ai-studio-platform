"""写操作审批队列（批次 5）：AI 写工具调用先入队，人工通过后才执行。

状态机：待审批 → 已通过 / 已驳回；已通过 → 已消费（执行后）。
拒绝与消费都保留记录，便于审计「AI 想做什么、谁批的、结果如何」。
"""
from __future__ import annotations

import secrets
import time
from typing import Any

from .logic import now_label
from .store import store

COLLECTION = "approvals"
PENDING = "待审批"
APPROVED = "已通过"
REJECTED = "已驳回"
CONSUMED = "已消费"


def _summary(args: dict[str, Any]) -> str:
    """参数摘要：只保留前几个键值，避免把长参数整段塞进列表页。"""
    parts = []
    for key, value in list((args or {}).items())[:4]:
        text = str(value)
        parts.append(f"{key}={text[:40]}{'…' if len(text) > 40 else ''}")
    return "，".join(parts) or "（无参数）"


def create(pid: str, tool_name: str, args: dict[str, Any], operator: str) -> dict[str, Any]:
    record = {
        "id": f"AP-{secrets.token_hex(5)}",
        "projectId": pid,
        "toolName": tool_name,
        "args": args or {},
        "summary": _summary(args or {}),
        "operator": operator,          # 发起者（AI 代表谁发起）
        "status": PENDING,
        "createdAt": now_label(),
        "createdAtEpoch": time.time(),
        "reviewedBy": "",
        "reviewedAt": "",
        "rejectReason": "",
        "result": None,
    }
    store.put(COLLECTION, record["id"], record)
    return record


def list_approvals(pid: str, status: str | None = None) -> list[dict[str, Any]]:
    items = store.all(COLLECTION, pid)
    if status:
        items = [i for i in items if i.get("status") == status]
    return list(reversed(items))


def _must(approval_id: str, pid: str) -> dict[str, Any]:
    record = store.get(COLLECTION, approval_id, pid)
    if not record:
        from fastapi import HTTPException

        raise HTTPException(404, "审批项不存在")
    return record


def approve(approval_id: str, pid: str, reviewer: str) -> dict[str, Any]:
    from fastapi import HTTPException

    record = _must(approval_id, pid)
    if record.get("status") != PENDING:
        raise HTTPException(409, f"当前状态为「{record.get('status')}」，不能通过")
    record.update({"status": APPROVED, "reviewedBy": reviewer, "reviewedAt": now_label()})
    store.put(COLLECTION, approval_id, record)
    return record


def reject(approval_id: str, pid: str, reviewer: str, reason: str) -> dict[str, Any]:
    from fastapi import HTTPException

    if not (reason or "").strip():
        raise HTTPException(400, "请填写驳回理由")
    record = _must(approval_id, pid)
    if record.get("status") != PENDING:
        raise HTTPException(409, f"当前状态为「{record.get('status')}」，不能驳回")
    record.update({"status": REJECTED, "reviewedBy": reviewer, "reviewedAt": now_label(),
                   "rejectReason": reason.strip()})
    store.put(COLLECTION, approval_id, record)
    return record


def execute(approval_id: str, pid: str, operator: str) -> dict[str, Any]:
    """消费审批：执行被拦下的工具调用，结果写回审批项。"""
    from fastapi import HTTPException

    from . import agent_tools

    record = _must(approval_id, pid)
    if record.get("status") != APPROVED:
        raise HTTPException(409, "仅「已通过」的审批项可以执行")
    tool = agent_tools.TOOLS.get(record.get("toolName", ""))
    if not tool:
        raise HTTPException(404, f"工具不存在：{record.get('toolName')}")
    try:
        result = tool.handler(pid, operator, record.get("args") or {})
        record.update({"status": CONSUMED, "consumedAt": now_label(), "result": result})
    except Exception as exc:  # noqa: BLE001 —— 执行失败保留在已通过态，便于重试
        record.update({"lastError": str(exc)[:300]})
        store.put(COLLECTION, approval_id, record)
        raise HTTPException(400, f"执行失败：{exc}") from exc
    store.put(COLLECTION, approval_id, record)
    return record
