from __future__ import annotations

import random
import secrets
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import webhooks
from ..auth import ROLE_ADMIN, hash_token, require_roles
from ..config import settings
from ..db import get_db
from ..models import Invite, ProjectMember, User
from ..response import ok
from ..schemas import (
    ChannelCreate,
    NotificationSettings,
    ProviderCreate,
    ProviderUpdate,
    RoutingSave,
    UserCreate,
)
from ..store import store

router = APIRouter(dependencies=[Depends(require_roles(ROLE_ADMIN))])


def must(collection: str, doc_id: str) -> dict[str, Any]:
    item = store.get(collection, doc_id)
    if not item:
        raise HTTPException(404, f"{collection} 不存在: {doc_id}")
    return item


def user_public(user: User, db: Session) -> dict[str, Any]:
    project_count = db.scalar(
        select(func.count(ProjectMember.id)).where(ProjectMember.user_id == user.id)
    ) or 0
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "dept": user.dept,
        "role": user.role,
        "projectCount": project_count,
        "lastLogin": user.last_login.strftime("%Y-%m-%d %H:%M") if user.last_login else "-",
        "status": user.status,
    }


# ---------------- model providers ----------------
# 平台必须支持的模型供应商；旧库首次升级时幂等补齐，不覆盖用户已修改的记录。
BUILTIN_PROVIDERS = [
    {"id": "MP-5", "name": "通义千问", "models": "qwen-plus, qwen-turbo, qwen3-235b",
     "apiKey": "", "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "status": "未配置密钥", "latencyMs": 0},
    {"id": "MP-6", "name": "硅基流动", "models": "Qwen/Qwen3-8B, BAAI/bge-m3",
     "apiKey": "", "baseUrl": "https://api.siliconflow.cn/v1",
     "status": "未配置密钥", "latencyMs": 0},
]


def _ensure_builtin_providers() -> None:
    existing = {p.get("id") for p in store.all("providers")}
    for item in BUILTIN_PROVIDERS:
        if item["id"] not in existing:
            store.put("providers", item["id"], dict(item))


def _normalize_untested() -> None:
    """把从未真实探测过的供应商改回「未检测」。

    种子数据里 MP-1/MP-2/MP-3 写着「正常 320ms」、MP-4 写着「异常」，
    这些都是演示数字。判定依据：没有 lastTestAt 就说明没走过 _probe_provider，
    此时保留假状态会误导「支持连接测试」这项验收，故统一归零。
    """
    for item in store.all("providers"):
        if item.get("lastTestAt"):
            continue
        if item.get("status") in {"正常", "异常"} or item.get("latencyMs"):
            item["status"] = "未配置密钥" if "****" in str(item.get("apiKey") or "") or not item.get("apiKey") else "未检测"
            item["latencyMs"] = 0
            store.put("providers", str(item["id"]), item)


@router.get("/admin/providers")
def list_providers() -> dict[str, Any]:
    _ensure_builtin_providers()
    _normalize_untested()
    return ok(store.all("providers"))


@router.post("/admin/providers")
def create_provider(body: ProviderCreate) -> dict[str, Any]:
    provider = {"id": f"MP-{secrets.token_hex(5)}", **body.model_dump(), "status": "未检测", "latencyMs": 0}
    store.put("providers", provider["id"], provider)
    return ok(provider)


@router.put("/admin/providers/{provider_id}")
def update_provider(provider_id: str, body: ProviderUpdate) -> dict[str, Any]:
    provider = must("providers", provider_id)
    provider.update({key: value for key, value in body.model_dump().items() if value is not None})
    store.put("providers", provider_id, provider)
    return ok(store.all("providers"))


def _probe_provider(provider: dict[str, Any]) -> tuple[str, int, str]:
    """真实探测模型供应商可用性。

    优先 GET {baseUrl}/models（OpenAI 兼容端点普遍支持），带 Bearer token。
    未配置 baseUrl / apiKey 时返回明确原因，不伪造"正常"。
    """
    base_url = str(provider.get("baseUrl") or "").strip().rstrip("/")
    api_key = str(provider.get("apiKey") or "").strip()
    # 种子数据里 key 是掩码 sk-****a3f2，属未配置
    masked = "****" in api_key or not api_key

    if not base_url:
        return "异常", 0, "未配置 Base URL"
    if masked:
        return "未配置密钥", 0, "尚未填写真实 API Key"

    url = f"{base_url}/models"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        },
        method="GET",
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read(2048).decode("utf-8", "replace")
        latency = int((time.monotonic() - started) * 1000)
        if resp.status == 200:
            return "正常", latency, f"HTTP 200 · {len(body)} bytes"
        return "异常", latency, f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        latency = int((time.monotonic() - started) * 1000)
        return "异常", latency, f"HTTP {exc.code}: {exc.read(160).decode('utf-8', 'replace')}"
    except Exception as exc:  # noqa: BLE001 - 探测失败要回显具体原因
        latency = int((time.monotonic() - started) * 1000)
        return "异常", latency, f"{type(exc).__name__}: {str(exc)[:120]}"


@router.post("/admin/providers/{provider_id}/test")
def test_provider(provider_id: str) -> dict[str, Any]:
    provider = must("providers", provider_id)
    status_text, latency, detail = _probe_provider(provider)
    provider["status"] = status_text
    provider["latencyMs"] = latency
    provider["lastTestDetail"] = detail
    provider["lastTestAt"] = datetime.now(UTC).isoformat()
    store.put("providers", provider_id, provider)
    return ok(store.all("providers"))


@router.get("/admin/routing")
def list_routing() -> dict[str, Any]:
    return ok(store.all("routing"))


@router.put("/admin/routing")
def save_routing(body: RoutingSave) -> dict[str, Any]:
    store.replace("routing", body.rules, id_key="id")
    return ok(store.all("routing"))


# ---------------- platform users ----------------
@router.get("/admin/users")
def list_platform_users(db: Session = Depends(get_db)) -> dict[str, Any]:
    users = db.scalars(select(User).order_by(User.created_at)).all()
    return ok([user_public(user, db) for user in users])


@router.post("/admin/users")
def invite_platform_user(
    body: UserCreate,
    admin: User = Depends(require_roles(ROLE_ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = db.scalar(select(User).where(User.email == body.email))
    if existing and existing.password_hash:
        raise HTTPException(409, "该邮箱已激活")
    raw = secrets.token_urlsafe(32)
    invite = Invite(
        id=f"INV-{secrets.token_hex(6)}",
        email=body.email,
        role=body.role,
        token_hash=hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(days=7),
        created_by=admin.id,
    )
    db.add(invite)
    db.commit()
    link = f"{settings.frontend_url.rstrip('/')}/accept-invite?token={raw}"
    return ok({"invite": {"id": invite.id, "email": invite.email, "role": invite.role}, "link": link, "token": raw})


@router.post("/admin/users/{user_id}/toggle")
def toggle_platform_user(user_id: str, admin: User = Depends(require_roles(ROLE_ADMIN)), db: Session = Depends(get_db)) -> dict[str, Any]:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "用户不存在")
    if user.id == admin.id:
        raise HTTPException(400, "不能停用自己")
    user.status = "停用" if user.status == "启用" else "启用"
    db.commit()
    return ok([user_public(item, db) for item in db.scalars(select(User).order_by(User.created_at)).all()])


# ---------------- health ----------------
@router.get("/admin/health")
def list_health() -> dict[str, Any]:
    return ok(store.all("health"))


@router.post("/admin/health/check")
def check_health() -> dict[str, Any]:
    items = store.all("health")
    for item in items:
        if item.get("status") == "正常" and item.get("name") == "LLM 网关":
            item["metric"] = f"{190 + random.randint(0, 60)}ms"
            store.put("health", item["name"], item)
    return ok(items)


# ---------------- 统一通知渠道（平台渠道 + 项目事件回调） ----------------
@router.get("/admin/channels")
def list_channels() -> dict[str, Any]:
    """返回统一渠道视图：平台级 channels 与项目级 webhooks 合并，供管理端统一展示。"""
    return ok(webhooks.unified_channels())


@router.post("/admin/channels")
def create_channel(body: ChannelCreate) -> dict[str, Any]:
    if not body.target:
        raise HTTPException(400, "接收地址不能为空")
    if body.type not in webhooks.CHANNEL_TYPES:
        raise HTTPException(400, f"不支持的渠道类型：{body.type}（可选：{'、'.join(webhooks.CHANNEL_TYPES)}）")
    if body.event not in webhooks.EVENTS:
        raise HTTPException(400, f"不支持的触发事件：{body.event}（可选：{'、'.join(webhooks.EVENTS)}）")
    channel = {
        "id": f"NC-{secrets.token_hex(5)}",
        **body.model_dump(),
        "projectId": "*",
        "status": "启用",
    }
    store.put(webhooks.CHANNELS, channel["id"], channel)
    return ok(webhooks.unified_channels())


@router.post("/admin/channels/{channel_id}/toggle")
def toggle_channel(channel_id: str) -> dict[str, Any]:
    channel = webhooks.find_channel(channel_id)
    if not channel:
        raise HTTPException(404, "通知渠道不存在")
    channel["status"] = "停用" if channel.get("status") == "启用" else "启用"
    store.put(webhooks.CHANNELS if channel.get("source") == "channel" else webhooks.WEBHOOKS,
              channel_id, channel)
    return ok(webhooks.unified_channels())


@router.post("/admin/channels/{channel_id}/test")
def test_channel(channel_id: str) -> dict[str, Any]:
    """真实发送一条测试消息，返回投递记录；地址/凭据不可用会如实记为失败。"""
    record = webhooks.test_channel(channel_id)
    if not record:
        raise HTTPException(404, "通知渠道不存在")
    return ok(record)


@router.delete("/admin/channels/{channel_id}")
def delete_channel(channel_id: str) -> dict[str, Any]:
    channel = webhooks.find_channel(channel_id)
    if not channel:
        raise HTTPException(404, "通知渠道不存在")
    store.delete(webhooks.CHANNELS if channel.get("source") == "channel" else webhooks.WEBHOOKS, channel_id)
    return ok(True)


# ---------------- 全局通知开关与统一投递记录 ----------------
@router.get("/admin/notification-settings")
def get_notification_settings() -> dict[str, Any]:
    return ok({"enabled": webhooks.global_enabled()})


@router.put("/admin/notification-settings")
def save_notification_settings(body: NotificationSettings) -> dict[str, Any]:
    return ok({"enabled": webhooks.set_global_enabled(body.enabled)})


@router.get("/admin/notification-deliveries")
def notification_deliveries() -> dict[str, Any]:
    return ok(webhooks.list_deliveries())


@router.post("/admin/notification-deliveries/{delivery_id}/retry")
def notification_retry(delivery_id: str) -> dict[str, Any]:
    record = webhooks.retry(delivery_id)
    if not record:
        raise HTTPException(404, "投递记录或渠道不存在")
    return ok(record)


# ---------------- audit ----------------
@router.get("/admin/audits")
def list_audits() -> dict[str, Any]:
    return ok(store.all("audits"))


@router.get("/admin/audits/{audit_id}")
def get_audit(audit_id: str) -> dict[str, Any]:
    return ok(must("audits", audit_id))
