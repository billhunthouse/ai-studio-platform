"""Current Commerce Agent protocol. Destinations come exclusively from server settings."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from ..config import settings

_SECRET_KEYS = re.compile(r"authorization|cookie|password|secret|(?:^|_)token$|api.?key|conversation.?key|credential", re.I)
_PRIVATE_KEYS = {"customerName", "customerPhoneMask", "phone", "mobile", "email", "address", "addressSnapshot", "receiverName", "receiverPhone", "trackingNo", "owner_id"}


def redact(value: Any, secrets: tuple[str, ...] = ()) -> Any:
    if isinstance(value, dict):
        return {str(k): "[REDACTED]" if _SECRET_KEYS.search(str(k)) or k in _PRIVATE_KEYS else redact(v, secrets)
                for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[REDACTED]")
        value = re.sub(r"(?i)Bearer\s+[^\s\"'<>]+", "Bearer [REDACTED]", value)
        value = re.sub(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b", "[REDACTED]", value)
        value = re.sub(r"(?i)(conversation_key|authorization|api_key|password|access_token)([\s\"':=]+)[^\s,;\"'<>]+", r"\1\2[REDACTED]", value)
        return value
    return value


class AgentServiceError(RuntimeError):
    def __init__(self, reason: str, http_status: int | None = None, code: int | None = None):
        # Never retain response bodies, request headers or provider exception text.
        super().__init__(reason)
        self.reason, self.http_status, self.code = reason, http_status, code

    def public(self):
        return {"reason": self.reason, "httpStatus": self.http_status, "code": self.code}


class CommerceAgentClient:
    def __init__(self):
        self.http = httpx.AsyncClient(timeout=settings.agent_service_timeout_seconds,
                                      trust_env=False, follow_redirects=False)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.http.aclose()

    async def _request(self, base: str, method: str, path: str, **kwargs):
        try:
            response = await self.http.request(method, base.rstrip("/") + path, **kwargs)
        except httpx.HTTPError:
            raise AgentServiceError("transport_unavailable") from None
        if response.status_code >= 300:
            raise AgentServiceError("http_rejected", response.status_code)
        try:
            body = response.json()
        except ValueError:
            raise AgentServiceError("invalid_json", response.status_code) from None
        if not isinstance(body, dict) or type(body.get("code")) is not int:
            raise AgentServiceError("invalid_envelope", response.status_code)
        if body["code"] != 0:
            raise AgentServiceError("business_rejected", response.status_code, body["code"])
        if "data" not in body:
            raise AgentServiceError("invalid_envelope", response.status_code)
        return body["data"]

    async def health(self):
        return await self._request(settings.agent_service_url, "GET", "/health")

    async def chat(self, payload, authorization=None):
        data = await self._request(settings.agent_service_url, "POST", "/agent/chat", json=payload,
                                   headers={"Authorization": authorization} if authorization else {})
        if not isinstance(data, dict):
            raise AgentServiceError("invalid_chat_response")
        return data

    async def owned(self, kind: str, identifier: str, response: dict, authorization=None):
        if kind not in {"traces", "runs"}:
            raise ValueError("unsupported evidence resource")
        if not all(response.get(k) for k in ("conversation_id", "conversation_key")):
            raise AgentServiceError("missing_conversation_credentials")
        headers = {"X-Conversation-Key": response["conversation_key"]}
        if authorization:
            headers["Authorization"] = authorization
        return await self._request(settings.agent_service_url, "GET",
                                   f"/agent/{kind}/{quote(str(identifier), safe='')}",
                                   params={"conversation_id": response["conversation_id"]}, headers=headers)

    async def evidence(self, response, authorization=None):
        trace = {"trace_id": response.get("trace_id"), "events": []}
        run = None
        errors = []
        for kind, field in (("traces", "trace_id"), ("runs", "run_id")):
            if not response.get(field):
                errors.append({"resource": kind, "reason": "missing_" + field})
                continue
            try:
                item = await self.owned(kind, response[field], response, authorization)
                if not isinstance(item, dict):
                    raise AgentServiceError("invalid_evidence")
                if kind == "traces":
                    trace = item
                else:
                    run = item
            except AgentServiceError as exc:
                errors.append({"resource": kind, **exc.public()})
        return {"trace": trace, "run": run, "errors": errors}

    async def confirm_action(self, action_id, payload, authorization):
        return await self._request(settings.agent_service_url, "POST",
                                   f"/agent/actions/{quote(str(action_id), safe='')}/confirm",
                                   json=payload, headers={"Authorization": authorization})

    async def action(self, action_id, response, authorization):
        return await self._request(settings.agent_service_url, "GET",
                                   f"/agent/actions/{quote(str(action_id), safe='')}",
                                   params={"conversation_id": response["conversation_id"]},
                                   headers={"Authorization": authorization, "X-Conversation-Key": response["conversation_key"]})

    async def commerce_get(self, path: str, *, params=None, authorization=None):
        # Explicit read allowlist; values derived from Agent output cannot select a host/path.
        if not re.fullmatch(r"/(?:search|products(?:/[0-9]{1,20})?|orders(?:/[0-9]{1,20})?|me)", path):
            raise ValueError("unsupported Commerce fact endpoint")
        return await self._request(settings.commerce_service_url, "GET", path, params=params,
                                   headers={"Authorization": authorization} if authorization else {})
