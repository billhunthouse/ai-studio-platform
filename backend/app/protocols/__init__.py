"""多协议适配层。"""
from .base import ProtocolAdapter, normalize_outcome, protocol_of
from .registry import for_case, get, invoke, list_protocols, protocol_of_case, register

__all__ = [
    "ProtocolAdapter", "normalize_outcome", "protocol_of",
    "for_case", "get", "invoke", "list_protocols", "protocol_of_case", "register",
]
