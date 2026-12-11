"""协议适配器接口：执行层按协议分派，不把协议差异写进主流程。"""
from __future__ import annotations

from typing import Any, Protocol


class ProtocolAdapter(Protocol):
    key: str
    label: str

    def available(self) -> bool:
        """协议客户端依赖是否就绪。"""
        ...

    def supports(self, case: dict[str, Any]) -> bool:
        """该用例是否由当前适配器执行。"""
        ...

    def invoke(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        """执行一条用例，返回统一 outcome。"""
        ...


def protocol_of(case: dict[str, Any]) -> str:
    return str(case.get("protocol") or "http").strip().lower() or "http"


def normalize_outcome(outcome: dict[str, Any], protocol: str) -> dict[str, Any]:
    """补齐跨协议统一字段，同时保留 HTTP 既有字段。"""
    doc = dict(outcome)
    actual = doc.get("actual") or {}
    response = doc.get("response") or {}
    doc.setdefault("protocol", protocol)
    doc.setdefault("status", actual.get("http"))
    doc.setdefault("statusText", "")
    doc.setdefault("code", actual.get("code"))
    doc.setdefault("metadata", {})
    doc.setdefault("messages", [])
    doc.setdefault("body", response.get("body"))
    doc.setdefault("raw", response or None)
    return doc
