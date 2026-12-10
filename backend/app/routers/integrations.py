"""集成中心（批次 4）：事件回调登记与投递记录、外部缺陷系统登记。"""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import ROLE_ADMIN, User, get_current_user, project_scope, require_roles
from ..response import ok
from ..store import store
from .. import webhooks
from ..webhooks import DEFECT_SYSTEMS, DELIVERIES, EVENTS, WEBHOOKS, retry

router = APIRouter()


class WebhookCreate(BaseModel):
    name: str = ""
    url: str
    events: list[str]
    status: str = "启用"


def _hook_public(hook: dict[str, Any]) -> dict[str, Any]:
    secret = hook.get("secret", "")
    return {**hook, "secret": f"{secret[:4]}****" if secret else ""}


@router.get("/integrations/webhooks")
def list_hooks(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok([_hook_public(h) for h in store.all(WEBHOOKS, pid)])


@router.post("/integrations/webhooks")
def create_hook(body: WebhookCreate, pid: str = Depends(project_scope),
                _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    bad = [e for e in body.events if e not in EVENTS]
    if bad:
        raise HTTPException(400, f"不支持的事件类型：{'、'.join(bad)}（可选：{'、'.join(EVENTS)}）")
    record = {
        "id": f"WH-{secrets.token_hex(5)}",
        "projectId": pid,
        "name": body.name or body.url,
        "url": body.url,
        "events": body.events,
        "secret": secrets.token_hex(16),
        "status": body.status,
    }
    store.put(WEBHOOKS, record["id"], record)
    return ok(record)  # 创建时返回完整密钥一次


@router.delete("/integrations/webhooks/{hook_id}")
def delete_hook(hook_id: str, pid: str = Depends(project_scope),
                _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    if not store.get(WEBHOOKS, hook_id, pid):
        raise HTTPException(404, "回调不存在")
    store.delete(WEBHOOKS, hook_id)
    return ok(True)


@router.get("/integrations/webhook-deliveries")
def deliveries(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(webhooks.list_deliveries(pid))


@router.post("/integrations/webhook-deliveries/{delivery_id}/retry")
def retry_delivery(delivery_id: str, pid: str = Depends(project_scope),
                   _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    record = retry(delivery_id, pid)
    if not record:
        raise HTTPException(404, "投递记录或回调不存在")
    return ok(record)


class DefectSystemCreate(BaseModel):
    name: str
    type: str = "自研 Webhook"  # Jira / 禅道 / 自研 Webhook
    baseUrl: str
    credentialRef: str = ""  # 环境台账凭据名（不存明文）
    status: str = "启用"


@router.get("/integrations/defect-systems")
def list_defect_systems(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all(DEFECT_SYSTEMS, pid))


@router.post("/integrations/defect-systems")
def create_defect_system(body: DefectSystemCreate, pid: str = Depends(project_scope),
                         _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    record = {
        "id": f"DS-{secrets.token_hex(5)}",
        "projectId": pid,
        **body.model_dump(),
    }
    store.put(DEFECT_SYSTEMS, record["id"], record)
    return ok(record)


@router.delete("/integrations/defect-systems/{system_id}")
def delete_defect_system(system_id: str, pid: str = Depends(project_scope),
                         _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    if not store.get(DEFECT_SYSTEMS, system_id, pid):
        raise HTTPException(404, "缺陷系统不存在")
    store.delete(DEFECT_SYSTEMS, system_id)
    return ok(True)
