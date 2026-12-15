"""Project-target-only HTTP adapter. No global target fallback or automatic redirects."""
from __future__ import annotations

import re

import httpx

from ..config import settings
from ..net_policy import tls_verify
from ..runtime.commerce_agent_client import AgentServiceError, CommerceAgentClient, _PRIVATE_KEYS, redact
from .targets import validate_url

_SECRET = re.compile(r"authorization|cookie|password|secret|token$|api.?key|conversation.?key|credential", re.I)


def safe(value, secrets=()):
    """Drop credential fields (including redacted keys) before browser/report serialization."""
    if isinstance(value, dict):
        return {str(k): "[REDACTED]" if k in _PRIVATE_KEYS else safe(v, secrets) for k, v in value.items()
                if not _SECRET.search(str(k)) or str(k).endswith("Ref")}
    if isinstance(value, list):
        return [safe(v, secrets) for v in value]
    return redact(value, tuple(secrets))


class TargetClient(CommerceAgentClient):
    def __init__(self, target):
        self.target = target
        self.http = httpx.AsyncClient(timeout=settings.agent_service_timeout_seconds,
            trust_env=False, follow_redirects=False, verify=tls_verify())

    async def _request(self, base, method, path, **kwargs):
        # Connect to the validated IP, preserving Host/TLS SNI. A second DNS lookup
        # between validation and dispatch must not bypass the metadata exclusion.
        from urllib.parse import urlsplit, urlunsplit
        normalized, address = validate_url(base, resolved=True)
        parsed = urlsplit(normalized)
        host = f"[{address}]" if ":" in address else address
        authority = host + (f":{parsed.port}" if parsed.port else "")
        pinned = urlunsplit((parsed.scheme, authority, parsed.path, "", ""))
        kwargs["headers"] = {**kwargs.get("headers", {}), "Host": parsed.netloc}
        kwargs["extensions"] = {"sni_hostname": parsed.hostname}
        return await super()._request(pinned, method, path, **kwargs)

    async def health(self):
        return await self._request(self.target["agentUrl"], "GET", "/health")

    async def chat(self, payload, authorization=None):
        result = await self._request(self.target["agentUrl"], "POST", "/agent/chat", json=payload,
            headers={"Authorization": authorization} if authorization else {})
        if not isinstance(result, dict):
            raise AgentServiceError("invalid_chat_response")
        return result

    async def owned(self, kind, identifier, response, authorization=None):
        from urllib.parse import quote
        if kind not in {"traces", "runs"}:
            raise ValueError("unsupported evidence resource")
        if not response.get("conversation_id") or not response.get("conversation_key"):
            raise AgentServiceError("missing_conversation_credentials")
        headers = {"X-Conversation-Key": response["conversation_key"]}
        if authorization:
            headers["Authorization"] = authorization
        return await self._request(self.target["agentUrl"], "GET", f"/agent/{kind}/{quote(str(identifier), safe='')}",
            params={"conversation_id": response["conversation_id"]}, headers=headers)

    async def confirm_action(self, action_id, payload, authorization):
        from urllib.parse import quote
        return await self._request(self.target["agentUrl"], "POST", f"/agent/actions/{quote(str(action_id), safe='')}/confirm",
            json=payload, headers={"Authorization": authorization})

    async def action(self, action_id, response, authorization):
        from urllib.parse import quote
        return await self._request(self.target["agentUrl"], "GET", f"/agent/actions/{quote(str(action_id), safe='')}",
            params={"conversation_id": response["conversation_id"]},
            headers={"Authorization": authorization, "X-Conversation-Key": response["conversation_key"]})

    async def commerce_get(self, path, *, params=None, authorization=None):
        if not re.fullmatch(r"/(?:search|products(?:/[0-9]{1,20})?|orders(?:/[0-9]{1,20})?|me)", path):
            raise ValueError("unsupported Commerce fact endpoint")
        # commerceUrl 是服务根地址；尚品汇业务接口挂在 /api 下。
        return await self._request(self.target["commerceUrl"], "GET", "/api" + path, params=params,
            headers={"Authorization": authorization} if authorization else {})
