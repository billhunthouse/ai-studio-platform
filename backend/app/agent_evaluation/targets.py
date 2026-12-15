from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..crypto import decrypt_json, encrypt_json
from ..net_policy import ensure_target_allowed
from ..runtime.service import identifier
from .models import ProjectTarget, Secret


def validate_url(url, *, resolved=False):
    parsed = urlsplit(url)
    if parsed.username is not None or parsed.password is not None:
        raise HTTPException(400, "目标地址禁止 userinfo")
    if parsed.query or parsed.fragment or "\\" in url or any(ord(c) < 33 for c in url):
        raise HTTPException(400, "目标地址禁止查询参数、片段和控制字符")
    ensure_target_allowed(url)
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except (OSError, ValueError):
        raise HTTPException(400, "无法解析目标主机") from None
    if not infos:
        raise HTTPException(400, "无法解析目标主机")
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if address.is_link_local or address.is_unspecified or address.is_multicast or address.is_reserved:
            raise HTTPException(400, "目标解析到禁止访问的元数据或保留地址")
        if str(address) in {"100.100.100.200", "168.63.129.16"}:
            raise HTTPException(400, "禁止访问云元数据地址")
        if not settings.allow_private_targets and (address.is_private or address.is_loopback):
            raise HTTPException(400, "当前环境不允许内网目标")
    normalized = urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))
    return (normalized, infos[0][4][0]) if resolved else normalized


def current(db, pid, target_id, *, lock=False):
    query = select(ProjectTarget).where(ProjectTarget.project_id == pid, ProjectTarget.id == target_id).order_by(ProjectTarget.revision.desc()).limit(1)
    target = db.scalar(query.with_for_update() if lock else query)
    if target is None:
        raise HTTPException(404, "项目内未找到目标")
    return target


def public(target):
    return {"id": target.id, "name": target.name, "revision": target.revision,
            "agentUrl": target.agent_url, "commerceUrl": target.commerce_url,
            "environment": target.environment, "credentialConfigured": bool(target.secret_ref),
            "createdAt": target.created_at}


def snapshot(target):
    return {k: v for k, v in public(target).items() if k != "createdAt"} | {"secretRef": target.secret_ref}


def put_secret(db, pid, value):
    record = Secret(id=identifier("AES"), project_id=pid, ciphertext=encrypt_json(value))
    db.add(record)
    db.flush()
    return record.id


def secret_value(db, pid, ref):
    if not ref:
        return {}
    secret = db.scalar(select(Secret).where(Secret.id == ref, Secret.project_id == pid))
    if not secret:
        raise HTTPException(409, "项目凭据引用无效")
    return decrypt_json(secret.ciphertext)


def create(db, pid, actor, body):
    agent_url, commerce_url = validate_url(body.agentUrl), validate_url(body.commerceUrl)
    previous = current(db, pid, body.id, lock=True) if body.id else None
    if previous and previous.revision != body.expectedRevision:
        raise HTTPException(409, "目标版本已变化，请重新加载")
    ref = previous.secret_ref if previous else None
    if body.credential:
        value = body.credential.model_dump(exclude_none=True)
        token = value["authorization"].strip()
        value["authorization"] = token if token.lower().startswith("bearer ") else "Bearer " + token
        ref = put_secret(db, pid, value)
    record = ProjectTarget(id=previous.id if previous else identifier("AET"),
        revision=previous.revision + 1 if previous else 1, project_id=pid, name=body.name.strip(),
        agent_url=agent_url, commerce_url=commerce_url, environment=body.environment,
        secret_ref=ref, created_by=actor)
    try:
        db.add(record)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "目标版本已变化，请重新加载") from None
    return public(record)


def catalog(db, pid):
    rows = db.scalars(select(ProjectTarget).where(ProjectTarget.project_id == pid).order_by(ProjectTarget.revision.desc())).all()
    latest = {}
    for row in rows:
        latest.setdefault(row.id, public(row))
    return {"items": list(latest.values())}
