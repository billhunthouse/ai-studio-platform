"""外部市场注册中心：配置目录源、在线同步、离线回退与同步审计。

- 默认内置 skills.sh（Skill 目录）与 mcpserverhub.com（MCP 目录）两个注册中心
- 目录数据地址可自定义；同步失败（网络/非 JSON/空数据）自动回退平台离线精选目录
- 同步结果写入 marketCatalogCache，被 Skill Hub / MCP 市场的 catalog 接口读取
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import external_market
from ..auth import ROLE_ADMIN, ROLE_DEVELOPER, get_current_user, require_roles
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/market/registries", tags=["外部市场注册中心"])

REGS = "marketRegistries"
CACHE = "marketCatalogCache"
LOGS = "marketSyncLogs"

DEFAULT_REGISTRIES: list[dict[str, Any]] = [
    {"id": "REG-skills-sh", "type": "skill", "name": "skills.sh",
     "baseUrl": "https://www.skills.sh/api/skills", "enabled": True, "syncMode": "manual",
     "builtin": True, "description": "Agent Skills 目录（owner/repo 形态的 SKILL.md）"},
    {"id": "REG-mcpserverhub", "type": "mcp", "name": "mcpserverhub.com",
     "baseUrl": "https://mcpserverhub.com/api/servers", "enabled": True, "syncMode": "manual",
     "builtin": True, "description": "MCP Server 目录（远程 endpoint / stdio 安装命令）"},
]


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def ensure_defaults() -> None:
    """幂等写入默认注册中心（lifespan 与列表接口均调用）。"""
    for item in DEFAULT_REGISTRIES:
        if store.get(REGS, item["id"]):
            continue
        store.put(REGS, item["id"], {
            **item, "lastSyncAt": "", "lastSyncCount": 0,
            "lastSyncMode": "", "lastSyncDetail": "", "createdAt": _now(),
        })


def _normalize(raw: dict[str, Any], kind: str, source: str) -> dict[str, Any]:
    """把外部目录 JSON 归一化为平台统一字段；缺字段用安全默认值兜底。"""
    name = str(raw.get("name") or raw.get("title") or raw.get("slug") or "未命名资源")
    slug = str(raw.get("id") or raw.get("slug") or name).replace(" ", "-")
    if kind == "skill":
        category = str(raw.get("category") or "tool")
        if category not in {"spec", "executor", "tool", "assertion", "case_gen"}:
            category = "tool"
        return {
            "id": slug, "name": name, "description": str(raw.get("description") or ""),
            "repo": str(raw.get("repo") or raw.get("repository") or f"{source}/{slug}"),
            "installs": str(raw.get("installs") or raw.get("downloads") or "—"),
            "category": category, "tags": list(raw.get("tags") or ["外部目录"]),
            "source": source, "rules": list(raw.get("rules") or []),
        }
    return {
        "id": slug, "name": name, "description": str(raw.get("description") or ""),
        "endpoint": str(raw.get("endpoint") or raw.get("url") or f"npx://{slug}"),
        "protocol": str(raw.get("protocol") or "mcp-http"),
        "authType": str(raw.get("authType") or raw.get("auth") or "none"),
        "capabilities": list(raw.get("capabilities") or []),
        "riskTags": list(raw.get("riskTags") or []),
        "official": bool(raw.get("official", False)), "source": source,
    }


def do_sync(reg: dict[str, Any], actor: str) -> dict[str, Any]:
    """同步单个注册中心：在线拉取 → 归一化 → 写缓存；失败回退离线精选目录。"""
    kind = reg["type"]
    items: list[dict[str, Any]] | None = None
    mode = "offline_cache"
    detail = ""
    url = reg["baseUrl"].rstrip("/")
    try:
        from ..net_policy import checked_get
        resp = checked_get(url, timeout=4.0,
                           headers={"Accept": "application/json", "User-Agent": "AI-Test-Platform/1.0"})
        ctype = resp.headers.get("content-type", "")
        if resp.status_code == 200 and "json" in ctype.lower():
            payload = resp.json()
            raw_items = payload.get("data", payload) if isinstance(payload, dict) else payload
            if isinstance(raw_items, list) and raw_items:
                items = [_normalize(x, kind, reg["name"]) for x in raw_items if isinstance(x, dict)]
                mode = "online"
            else:
                detail = "目录数据为空或格式不符，已回退离线精选目录"
        else:
            detail = f"HTTP {resp.status_code} / {ctype or '非 JSON 响应'}，已回退离线精选目录"
    except Exception as exc:  # noqa: BLE001
        detail = f"{type(exc).__name__}: {str(exc)[:80]}，已回退离线精选目录"

    if not items:
        builtin = external_market.EXTERNAL_SKILLS if kind == "skill" else external_market.EXTERNAL_MCPS
        items = [dict(s) for s in builtin]
        mode = "offline_cache"
        detail = detail or "离线精选目录"

    for row in store.all(CACHE):
        if row.get("registryId") == reg["id"] and row.get("active"):
            store.put(CACHE, row["id"], {**row, "active": False})
    for item in items:
        cid = f"{reg['id']}::{item['id']}"
        store.put(CACHE, cid, {
            "id": cid, "registryId": reg["id"], "registryName": reg["name"],
            "type": kind, "item": item, "active": True, "syncedAt": _now(),
        })

    reg.update({"lastSyncAt": _now(), "lastSyncCount": len(items),
                "lastSyncMode": mode, "lastSyncDetail": detail})
    store.put(REGS, reg["id"], reg)
    log = {
        "id": f"SYNC-{secrets.token_hex(5)}", "registryId": reg["id"], "registryName": reg["name"],
        "type": kind, "mode": mode, "itemCount": len(items), "detail": detail,
        "operator": actor, "createdAt": _now(),
    }
    store.put(LOGS, log["id"], log)
    return {"registry": reg, "log": log, "itemCount": len(items)}


class RegistryCreate(BaseModel):
    type: str  # skill | mcp
    name: str
    baseUrl: str
    description: str = ""
    enabled: bool = True
    syncMode: str = "manual"


class RegistryUpdate(BaseModel):
    name: str | None = None
    baseUrl: str | None = None
    description: str | None = None
    enabled: bool | None = None
    syncMode: str | None = None


@router.get("/sync-logs")
def sync_logs(_: User = Depends(get_current_user)) -> dict[str, Any]:
    logs = sorted(store.all(LOGS), key=lambda x: x.get("createdAt", ""), reverse=True)
    return ok(logs[:30])


@router.get("")
def list_registries(_: User = Depends(get_current_user)) -> dict[str, Any]:
    ensure_defaults()
    return ok(sorted(store.all(REGS), key=lambda x: x.get("createdAt", "")))


@router.post("")
def create_registry(body: RegistryCreate,
                    user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    if body.type not in {"skill", "mcp"}:
        raise HTTPException(400, "type 必须是 skill 或 mcp")
    reg = {**body.model_dump(), "id": f"REG-{secrets.token_hex(5)}", "builtin": False,
           "lastSyncAt": "", "lastSyncCount": 0, "lastSyncMode": "", "lastSyncDetail": "",
           "createdBy": user.name, "createdAt": _now()}
    store.put(REGS, reg["id"], reg)
    return ok(reg)


@router.put("/{registry_id}")
def update_registry(registry_id: str, body: RegistryUpdate,
                    user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    reg = store.get(REGS, registry_id)
    if not reg:
        raise HTTPException(404, "注册中心不存在")
    for key, value in body.model_dump(exclude_none=True).items():
        reg[key] = value
    reg["updatedBy"] = user.name
    store.put(REGS, registry_id, reg)
    return ok(reg)


@router.delete("/{registry_id}")
def delete_registry(registry_id: str,
                    _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    reg = store.get(REGS, registry_id)
    if not reg:
        raise HTTPException(404, "注册中心不存在")
    if reg.get("builtin"):
        raise HTTPException(400, "平台内置注册中心不可删除，可停用或改用自定义地址")
    for row in store.all(CACHE):
        if row.get("registryId") == registry_id and row.get("active"):
            store.put(CACHE, row["id"], {**row, "active": False})
    store.put(REGS, registry_id, {**reg, "enabled": False, "deleted": True})
    return ok({"id": registry_id, "deleted": True})


@router.post("/{registry_id}/sync")
def sync_registry(registry_id: str,
                  user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    reg = store.get(REGS, registry_id)
    if not reg:
        raise HTTPException(404, "注册中心不存在")
    if not reg.get("enabled", True):
        raise HTTPException(400, "注册中心已停用，请先启用再同步")
    return ok(do_sync(reg, user.name))
