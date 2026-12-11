"""登录态（Playwright storage_state）的登记、摘要、按站点匹配与状态标记。

安全约定：正文只在执行时内部读取；对外接口一律只返回摘要，避免会话凭据经 API 外泄。
"""
from __future__ import annotations

import json
import urllib.parse
from typing import Any

from fastapi import HTTPException

from .logic import now_label
from .store import store

STATES = "webuiAuthStates"
MAX_BYTES = 1024 * 1024
STATUS_VALID = "有效"
STATUS_EXPIRED = "已过期"


def _next_id() -> str:
    numbers = []
    for item in store.all(STATES):
        raw = str(item.get("id", ""))
        if raw.startswith("WAS-") and raw[4:].isdigit():
            numbers.append(int(raw[4:]))
    return f"WAS-{max(numbers) + 1 if numbers else 1}"


def _sites(state: dict[str, Any]) -> list[str]:
    sites: set[str] = set()
    for origin in state.get("origins") or []:
        if isinstance(origin, dict) and origin.get("origin"):
            sites.add(str(origin["origin"]).rstrip("/"))
    for cookie in state.get("cookies") or []:
        if not isinstance(cookie, dict):
            continue
        domain = str(cookie.get("domain") or "").lstrip(".")
        if not domain:
            continue
        scheme = "https" if domain.endswith(":443") else "https"
        sites.add(f"{scheme}://{domain}".rstrip("/"))
    return sorted(sites)


def validate_state(raw: str) -> tuple[dict[str, Any] | None, str]:
    """校验上传的 storage_state；返回 (state, 错误信息)。"""
    if not raw.strip():
        return None, "上传内容为空"
    if len(raw.encode("utf-8")) > MAX_BYTES:
        return None, "登录态文件超过 1MB"
    try:
        state = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"不是合法 JSON：第 {exc.lineno} 行第 {exc.colno} 列"
    if not isinstance(state, dict):
        return None, "登录态应为 JSON 对象"
    if "cookies" not in state or "origins" not in state:
        return None, "缺少 cookies 或 origins 字段（应为 Playwright storage_state 格式）"
    if not isinstance(state.get("cookies"), list) or not isinstance(state.get("origins"), list):
        return None, "cookies 与 origins 必须是数组"
    if not _sites(state):
        return None, "登录态里没有任何站点信息"
    return state, ""


def _summary(doc: dict[str, Any]) -> dict[str, Any]:
    state = doc.get("state") or {}
    return {
        "id": doc["id"],
        "projectId": doc.get("projectId", ""),
        "name": doc.get("name", ""),
        "sites": doc.get("sites") or [],
        "cookieCount": len(state.get("cookies") or []),
        "status": doc.get("status", STATUS_VALID),
        "createdBy": doc.get("createdBy", ""),
        "createdAt": doc.get("createdAt", ""),
        "expiredAt": doc.get("expiredAt", ""),
    }


def list_states(pid: str) -> list[dict[str, Any]]:
    items = list(reversed(store.all(STATES, pid)))
    return [_summary(item) for item in items]


def create(pid: str, name: str, raw: str, created_by: str = "") -> dict[str, Any]:
    state, error = validate_state(raw)
    if error:
        raise HTTPException(400, error)
    doc = {
        "id": _next_id(),
        "projectId": pid,
        "name": (name or "未命名登录态")[:120],
        "state": state,
        "sites": _sites(state or {}),
        "status": STATUS_VALID,
        "createdBy": created_by,
        "createdAt": now_label(),
        "expiredAt": "",
    }
    store.put(STATES, doc["id"], doc)
    return _summary(doc)


def _must(pid: str, state_id: str) -> dict[str, Any]:
    doc = store.get(STATES, state_id, pid)
    if not doc:
        raise HTTPException(404, "登录态不存在")
    return doc


def rename(pid: str, state_id: str, name: str) -> dict[str, Any]:
    doc = _must(pid, state_id)
    doc["name"] = (name or doc.get("name"))[:120]
    store.put(STATES, doc["id"], doc)
    return _summary(doc)


def set_status(pid: str, state_id: str, status: str) -> dict[str, Any]:
    if status not in (STATUS_VALID, STATUS_EXPIRED):
        raise HTTPException(400, f"不支持的状态：{status}")
    doc = _must(pid, state_id)
    doc["status"] = status
    doc["expiredAt"] = now_label() if status == STATUS_EXPIRED else ""
    store.put(STATES, doc["id"], doc)
    return _summary(doc)


def remove(pid: str, state_id: str) -> None:
    _must(pid, state_id)
    store.delete(STATES, state_id)


def origin_of(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return ""
    if not parsed.scheme or not parsed.hostname:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def match_for_url(pid: str, url: str) -> dict[str, Any] | None:
    """按 origin 精确匹配最近一次保存且仍然有效的登录态。"""
    origin = origin_of(url)
    if not origin:
        return None
    candidates = [
        item for item in store.all(STATES, pid)
        if item.get("status", STATUS_VALID) == STATUS_VALID and origin in (item.get("sites") or [])
    ]
    if not candidates:
        # 支持同域不同 scheme 的宽松匹配（http/https 各一份是常见情况）
        candidates = [
            item for item in store.all(STATES, pid)
            if item.get("status", STATUS_VALID) == STATUS_VALID
            and any(site.split("://")[-1] == origin.split("://")[-1] for site in (item.get("sites") or []))
        ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item.get("createdAt", ""))


def mark_expired(pid: str, state_id: str) -> None:
    doc = store.get(STATES, state_id, pid)
    if not doc:
        return
    doc["status"] = STATUS_EXPIRED
    doc["expiredAt"] = now_label()
    store.put(STATES, doc["id"], doc)
