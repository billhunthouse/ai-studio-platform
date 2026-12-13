"""Actor/project/target-bound conversations and durable first-request reservations."""
from __future__ import annotations

import time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from ..runtime.commerce_agent_client import AgentServiceError
from ..runtime.service import digest, identifier
from . import targets
from .client import TargetClient, safe
from .models import ChatOperation, ProjectConversation


def _bound(db, pid, actor, target, session_id):
    session = db.scalar(select(ProjectConversation).where(ProjectConversation.id == session_id,
        ProjectConversation.project_id == pid, ProjectConversation.actor_id == actor,
        ProjectConversation.target_id == target.id))
    if not session:
        raise HTTPException(404, "当前项目与用户未找到会话")
    if session.target_revision != target.revision:
        raise HTTPException(409, "目标版本已变化，请新建会话")
    return session


def reserve(db, pid, actor, target, body):
    request_id = str(body.request_id or uuid4())
    fingerprint = digest({"revision": target.revision, "sessionId": body.sessionId,
        "message": body.message, "agent_type": body.agent_type})
    query = select(ChatOperation).where(ChatOperation.project_id == pid, ChatOperation.actor_id == actor,
        ChatOperation.target_id == target.id, ChatOperation.request_id == request_id)
    session = _bound(db, pid, actor, target, body.sessionId) if body.sessionId else None
    old = db.scalar(query)
    if old:
        if old.fingerprint != fingerprint:
            raise HTTPException(409, "request_id 对应的输入或目标版本不同")
        _bound(db, pid, actor, target, old.session_id)
        if old.state != "completed":
            raise HTTPException(409, "请求已保留或结果未知，不会重复发送")
        return old, None
    operation_id = identifier("AEO")
    if session is None:
        session = ProjectConversation(id=identifier("AEC"), project_id=pid, target_id=target.id,
            target_revision=target.revision, actor_id=actor, secret_ref=target.secret_ref)
        db.add(session)
        db.flush()
    claimed = db.execute(update(ProjectConversation).where(ProjectConversation.id == session.id,
        ProjectConversation.busy_operation.is_(None)).values(busy_operation=operation_id))
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "会话已有执行中或结果未知的请求")
    operation = ChatOperation(id=operation_id, project_id=pid, actor_id=actor, target_id=target.id,
        session_id=session.id, request_id=request_id, fingerprint=fingerprint, state="executing")
    try:
        db.add(operation)
        db.commit()
    except IntegrityError:
        db.rollback()
        old = db.scalar(query)
        if old and old.fingerprint == fingerprint and old.state == "completed":
            return old, None
        raise HTTPException(409, "相同请求正在执行或输入冲突，不会重复发送") from None
    return operation, session


async def chat(db, pid, actor, body):
    target = targets.current(db, pid, body.targetId)
    operation, session = reserve(db, pid, actor, target, body)
    if session is None:
        return operation.result
    credentials = targets.secret_value(db, pid, session.secret_ref)
    authorization = credentials.get("authorization")
    payload = {"message": body.message, "request_id": operation.request_id, "agent_type": body.agent_type}
    if session.external_id:
        payload.update(conversation_id=session.external_id, conversation_key=credentials["conversation_key"])
    started = time.perf_counter()
    try:
        async with TargetClient(targets.snapshot(target)) as client:
            response = await client.chat(payload, authorization)
            # A successful response must preserve an existing mapping; never adopt another session.
            if session.external_id and response.get("conversation_id") != session.external_id:
                raise AgentServiceError("conversation_binding_changed")
            if not response.get("conversation_id") or not response.get("conversation_key"):
                raise AgentServiceError("missing_conversation_credentials")
            evidence = await client.evidence(response, authorization)
        if targets.current(db, pid, target.id).revision != target.revision:
            raise HTTPException(409, "调用期间目标版本变化，结果被拒绝")
        new_credentials = {**credentials, "conversation_key": response["conversation_key"]}
        secret_values = tuple(str(v) for k, v in new_credentials.items() if k in {"authorization", "conversation_key"})
        session.secret_ref = targets.put_secret(db, pid, new_credentials)
        session.external_id = response["conversation_id"]
        session.busy_operation = None
        result = {"sessionId": session.id, "response": safe(response, secret_values),
            "trace": safe(evidence.get("trace") or {}, secret_values),
            "latencyMs": round((time.perf_counter() - started) * 1000, 1)}
        operation.state, operation.result = "completed", result
        db.commit()
        return result
    except Exception as exc:
        db.rollback()
        operation = db.get(ChatOperation, operation.id)
        operation.state = "unknown"
        # Keep the session reservation: loss of acknowledgement is not authorization to replay.
        db.commit()
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, AgentServiceError):
            status = exc.http_status if exc.http_status and 400 <= exc.http_status < 500 else 502
            raise HTTPException(status, "Agent请求未完成：" + exc.reason) from None
        raise HTTPException(502, "Agent请求结果未知，不自动重发") from None
