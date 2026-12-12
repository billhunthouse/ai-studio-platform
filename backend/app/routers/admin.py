from __future__ import annotations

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
    TemplatePreview,
    TemplateSave,
    UserCreate,
)
from ..store import store
from ..crypto import encrypt_json
from ..provider_health import probe, public_provider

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


@router.get("/admin/providers")
def list_providers() -> dict[str, Any]:
    # 合并口径：main 的 public_provider 已做「无 checkedAt 即未检测」归零 + apiKey 脱敏，
    # 我们保留 _ensure_builtin_providers 幂等补齐 7 家内置供应商
    _ensure_builtin_providers()
    return ok([public_provider(p) for p in store.all("providers")])


@router.post("/admin/providers")
def create_provider(body: ProviderCreate) -> dict[str, Any]:
    values = body.model_dump()
    key = values.pop("apiKey")
    provider = {"id": f"MP-{secrets.token_hex(5)}", **values, "credentials": encrypt_json({"apiKey": key}),
                "status": "未检测", "latencyMs": 0}
    store.put("providers", provider["id"], provider)
    return ok(public_provider(provider))


@router.put("/admin/providers/{provider_id}")
def update_provider(provider_id: str, body: ProviderUpdate) -> dict[str, Any]:
    provider = must("providers", provider_id)
    values = body.model_dump(exclude_none=True)
    if "apiKey" in values:
        provider["credentials"] = encrypt_json({"apiKey": values.pop("apiKey")})
    provider.pop("apiKey", None)
    provider.update(values)
    provider.update(status="未检测", latencyMs=0, httpStatus=None, checkedAt=None, lastError="")
    store.put("providers", provider_id, provider)
    return ok([public_provider(p) for p in store.all("providers")])



@router.post("/admin/providers/{provider_id}/test")
def test_provider(provider_id: str) -> dict[str, Any]:
    provider = must("providers", provider_id)
    # 用 main 的 provider_health.probe：真实 GET /models、解密 credentials、记录 httpStatus 与 lastError
    provider.update(probe(provider))
    store.put("providers", provider_id, provider)
    return ok([public_provider(p) for p in store.all("providers")])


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
    import time
    from sqlalchemy import text
    from ..db import SessionLocal
    started = time.perf_counter()
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        database = {"name": "PostgreSQL", "status": "正常",
                    "metric": f"{(time.perf_counter() - started) * 1000:.1f}ms", "detail": "SELECT 1 成功"}
    except Exception as exc:
        database = {"name": "PostgreSQL", "status": "异常", "metric": "-", "detail": type(exc).__name__}
    items = [database]
    for provider in store.all("providers"):
        observed = probe(provider)
        provider.update(observed)
        store.put("providers", provider["id"], provider)
        items.append({"name": provider["name"], "status": observed["status"],
                      "metric": f"{observed['latencyMs']}ms", "detail": observed["lastError"] or "真实模型目录探测成功"})
    store.replace("health", items, id_key="name")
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


# ---------------- 消息模板（row39） ----------------
@router.get("/admin/templates")
def list_templates() -> dict[str, Any]:
    """消息模板列表：内置模板 + 用户自定义模板。"""
    return ok({
        "templates": webhooks.list_templates(),
        "events": webhooks.EVENTS,
        "channelTypes": list(webhooks.CHANNEL_TYPES),
        "vars": list(webhooks.TEMPLATE_VARS),
    })


@router.post("/admin/templates")
def create_template(body: TemplateSave) -> dict[str, Any]:
    try:
        return ok(webhooks.save_template(body.model_dump()))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.put("/admin/templates/{template_id}")
def update_template(template_id: str, body: TemplateSave) -> dict[str, Any]:
    if not webhooks.get_template(template_id):
        raise HTTPException(404, "模板不存在")
    try:
        return ok(webhooks.save_template(body.model_dump(), template_id))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/admin/templates/{template_id}")
def remove_template(template_id: str) -> dict[str, Any]:
    try:
        removed = webhooks.delete_template(template_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not removed:
        raise HTTPException(404, "模板不存在")
    return ok({"deleted": template_id})


@router.post("/admin/templates/{template_id}/preview")
def preview_template(template_id: str, body: TemplatePreview) -> dict[str, Any]:
    """渲染预览：不真发，只回标题与正文。"""
    tpl = webhooks.get_template(template_id)
    if not tpl:
        raise HTTPException(404, "模板不存在")
    title, text = webhooks.render_template(tpl, body.context)
    return ok({"title": title, "body": text, "templateId": template_id})


@router.post("/admin/templates/preview")
def preview_unsaved_template(body: TemplateSave) -> dict[str, Any]:
    """未保存的模板也能预览（编辑态实时预览）。"""
    tpl = {"titleTpl": body.titleTpl, "bodyTpl": body.bodyTpl}
    title, text = webhooks.render_template(tpl, body.context or {})
    return ok({"title": title, "body": text})


@router.post("/admin/templates/reset")
def reset_templates() -> dict[str, Any]:
    """把内置模板恢复成出厂文案（自定义模板不动）。"""
    restored = []
    for tpl in webhooks._DEFAULT_TEMPLATES:  # noqa: SLF001 - 同包内部常量
        store.put(webhooks.TEMPLATES, tpl["id"], dict(tpl))
        restored.append(tpl["id"])
    return ok({"restored": restored})


# ---------------- audit ----------------
@router.get("/admin/audits")
def list_audits() -> dict[str, Any]:
    return ok(store.all("audits"))


@router.get("/admin/audits/{audit_id}")
def get_audit(audit_id: str) -> dict[str, Any]:
    return ok(must("audits", audit_id))
