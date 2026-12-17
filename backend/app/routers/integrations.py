"""集成中心（批次 4）：事件回调登记与投递记录、外部缺陷系统登记。"""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import ROLE_ADMIN, User, get_current_user, project_scope, require_roles
from ..response import ok
from ..store import store
from .. import webhooks, zentao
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
    provider: str = ""  # zentao 时启用专用适配器
    account: str = ""
    password: str = ""
    token: str = ""
    productId: str = ""
    zentaoProjectId: str = ""
    zentaoExecutionId: str = ""
    autoPush: bool = True
    autoPushEnvironment: bool = True
    platformBaseUrl: str = ""
    bugUrlTemplate: str = ""


class DefectSystemUpdate(BaseModel):
    name: str | None = None
    type: str | None = None
    baseUrl: str | None = None
    credentialRef: str | None = None
    status: str | None = None
    provider: str | None = None
    account: str | None = None
    password: str | None = None
    token: str | None = None
    productId: str | None = None
    zentaoProjectId: str | None = None
    zentaoExecutionId: str | None = None
    autoPush: bool | None = None
    autoPushEnvironment: bool | None = None
    platformBaseUrl: str | None = None
    bugUrlTemplate: str | None = None


def _system(pid: str, system_id: str) -> dict[str, Any]:
    record = store.get(DEFECT_SYSTEMS, system_id, pid)
    if not record:
        raise HTTPException(404, "缺陷系统不存在")
    return record


@router.get("/integrations/defect-systems")
def list_defect_systems(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok([zentao.public(s) for s in store.all(DEFECT_SYSTEMS, pid)])


@router.post("/integrations/defect-systems")
def create_defect_system(body: DefectSystemCreate, pid: str = Depends(project_scope),
                         _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    data = body.model_dump()
    if not data.get("provider") and "禅道" in data.get("type", ""):
        data["provider"] = "zentao"
    record = {
        "id": f"DS-{secrets.token_hex(5)}",
        "projectId": pid,
        **data,
    }
    store.put(DEFECT_SYSTEMS, record["id"], record)
    return ok(zentao.public(record))


@router.put("/integrations/defect-systems/{system_id}")
def update_defect_system(system_id: str, body: DefectSystemUpdate, pid: str = Depends(project_scope),
                         _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    record = _system(pid, system_id)
    patch = body.model_dump(exclude_unset=True)
    # 空密码/空 Token 表示保留原值，避免编辑配置时误清空。
    for secret in ("password", "token"):
        if secret in patch and not patch[secret]:
            patch.pop(secret)
    record.update(patch)
    if not record.get("provider") and "禅道" in record.get("type", ""):
        record["provider"] = "zentao"
    store.put(DEFECT_SYSTEMS, system_id, record)
    return ok(zentao.public(record))


@router.post("/integrations/defect-systems/{system_id}/test")
def test_defect_system(system_id: str, pid: str = Depends(project_scope),
                       _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    record = _system(pid, system_id)
    if not zentao.is_zentao(record):
        return ok({"ok": False, "error": "仅禅道系统支持连接测试"})
    return ok(zentao.test_connection(record))


@router.post("/integrations/zentao/drafts/{draft_id}/push")
def push_draft_to_zentao(draft_id: str, pid: str = Depends(project_scope),
                         _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    draft = store.get("defect_drafts", draft_id, pid)
    if not draft:
        raise HTTPException(404, "缺陷草稿不存在")
    zentao.annotate_draft(draft)
    systems = zentao.systems(pid)
    if not systems:
        raise HTTPException(400, "没有启用的禅道系统，请先在外部缺陷系统中登记")
    result = zentao.push_draft(pid, draft, systems[0])
    return ok({"draft": draft, "result": result})


@router.post("/integrations/zentao/sync-drafts")
def sync_drafts_to_zentao(limit: int = 20, pid: str = Depends(project_scope),
                          _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    """把当前项目尚未同步的待确认草稿补推到禅道（默认最近 20 条，避免批量刷单）。"""
    systems = zentao.systems(pid)
    if not systems:
        raise HTTPException(400, "没有启用的禅道系统，请先在外部缺陷系统中登记")
    pending = [d for d in store.all("defect_drafts", pid)
               if d.get("status") == "待确认" and not (d.get("externalBug") or {}).get("ok")]
    pending = list(reversed(pending))
    skipped = max(0, len(pending) - max(1, min(limit, 100)))
    submitted = failed = 0
    for draft in pending[:max(1, min(limit, 100))]:
        zentao.annotate_draft(draft)
        result = zentao.push_draft(pid, draft, systems[0])
        submitted += 1 if result.get("ok") else 0
        failed += 0 if result.get("ok") else 1
    return ok({"submitted": submitted, "failed": failed, "skipped": skipped, "remaining": len(pending) - submitted})


@router.delete("/integrations/defect-systems/{system_id}")
def delete_defect_system(system_id: str, pid: str = Depends(project_scope),
                         _: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    _system(pid, system_id)
    store.delete(DEFECT_SYSTEMS, system_id)
    return ok(True)
