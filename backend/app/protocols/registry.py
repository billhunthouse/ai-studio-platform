"""协议适配器注册表：按用例 protocol 选择执行器。"""
from __future__ import annotations

from typing import Any

from .base import ProtocolAdapter, protocol_of

_REGISTRY: dict[str, ProtocolAdapter] = {}
_LOADED = False

_BUILTIN = [
    ("app.protocols.http_adapter", "PLUGIN"),
    ("app.protocols.websocket_adapter", "PLUGIN"),
    ("app.protocols.grpc_adapter", "PLUGIN"),
    ("app.protocols.thrift_adapter", "PLUGIN"),
    ("app.protocols.dubbo_adapter", "PLUGIN"),
]


def _ensure_loaded() -> None:
    global _LOADED
    if _LOADED:
        return
    import importlib
    for module_path, attr in _BUILTIN:
        try:
            module = importlib.import_module(module_path)
            register(getattr(module, attr))
        except Exception:  # noqa: BLE001 —— 单协议依赖缺失不影响其它协议
            import logging
            logging.getLogger("protocols").warning("协议适配器加载失败: %s", module_path, exc_info=True)
    _LOADED = True


def register(adapter: ProtocolAdapter) -> None:
    _REGISTRY[adapter.key] = adapter


def get(key: str) -> ProtocolAdapter | None:
    _ensure_loaded()
    return _REGISTRY.get(str(key or "").lower())


def for_case(case: dict[str, Any]) -> ProtocolAdapter | None:
    _ensure_loaded()
    protocol = protocol_of(case)
    adapter = _REGISTRY.get(protocol)
    if adapter is None:
        return None
    try:
        return adapter if adapter.supports(case) else None
    except Exception:  # noqa: BLE001
        return None


def invoke(case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
    adapter = for_case(case)
    if adapter is None:
        raise ValueError(f"没有可用的协议适配器：{protocol_of(case)}")
    if not adapter.available():
        return {
            "protocol": adapter.key, "verdict": "无法执行",
            "detail": f"{adapter.label} 执行依赖未安装或不可用",
            "actual": {"http": 0, "code": None, "msg": "协议依赖不可用"},
            "response": None, "assertionResults": [], "execLog": [],
            "elapsedMs": 0, "messages": [],
        }
    return adapter.invoke(case, **ctx)


def list_protocols() -> list[dict[str, Any]]:
    _ensure_loaded()
    return [{
        "key": adapter.key, "label": adapter.label,
        "available": adapter.available() if hasattr(adapter, "available") else True,
    } for adapter in _REGISTRY.values()]


def protocol_of_case(case: dict[str, Any]) -> str:
    return protocol_of(case)
