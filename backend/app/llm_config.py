"""用户级 LLM 配置：每个用户可独立填写自己的模型与 API key，避免共用 token。

配置优先级（从高到低）：
1. 用户级（user_llm_configs 集合，key=user_id）：用户自己在个人中心填写的 api_key + model
2. 全局兜底（.env 的 LLM_API_KEY / LLM_MODEL）：管理员统一配置，可选

安全设计：
- API key 用 AES-GCM 加密后落库，绝不存明文；
- 读取回显时脱敏（只保留前后各 4 位），完整 key 只在前端提交时写入；
- 通过 contextvar 在当前请求上下文中传递 user_id，供 llm.py 按用户解析配置。
"""

from __future__ import annotations

import base64
import hashlib
import os
from contextvars import ContextVar
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import settings
from .store import store

# 集合名：用户级 LLM 配置
CONFIG_COLLECTION = "user_llm_configs"

# 当前请求的用户 ID（由认证中间件/依赖注入）
current_user_id: ContextVar[str | None] = ContextVar("llm_current_user_id", default=None)
# 当前请求所属项目（中间件按 X-Project-Id 注入），供用量记账归类
current_project_id: ContextVar[str | None] = ContextVar("llm_current_project_id", default=None)


def _cipher() -> AESGCM:
    # 用 app_secret 派生 256-bit 密钥（app_secret 是平台级密钥，不外泄）
    key = hashlib.sha256(settings.app_secret.encode("utf-8")).digest()
    return AESGCM(key)


def encrypt_secret(plain: str) -> str:
    """加密 API key，返回 base64(nonce + ciphertext)。"""
    if not plain:
        return ""
    nonce = os.urandom(12)
    ciphertext = _cipher().encrypt(nonce, plain.encode("utf-8"), None)
    return base64.b64encode(nonce + ciphertext).decode("utf-8")


def decrypt_secret(encoded: str) -> str:
    """解密 API key。空值/损坏值返回空串。"""
    if not encoded:
        return ""
    try:
        raw = base64.b64decode(encoded.encode("utf-8"))
        nonce, ciphertext = raw[:12], raw[12:]
        return _cipher().decrypt(nonce, ciphertext, None).decode("utf-8")
    except Exception:  # noqa: BLE001 - 解密失败按未配置处理
        return ""


def _mask(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}****{secret[-4:]}"


def get_user_config(user_id: str | None) -> dict[str, Any] | None:
    """读取用户级 LLM 配置（解密后的明文，仅后端内部使用）。"""
    if not user_id:
        return None
    stored = store.get(CONFIG_COLLECTION, str(user_id))
    if not stored:
        return None
    return {"userId": stored["userId"], "model": stored.get("model", ""), "baseUrl": stored.get("baseUrl", ""),
            "apiKey": decrypt_secret(stored.get("apiKeyEncrypted", ""))}


def get_user_config_public(user_id: str | None) -> dict[str, Any] | None:
    """读取用户级配置的公开视图（API key 脱敏），供前端回显。

    注意：绝不返回明文 apiKey，只返回脱敏后的 apiKeyMasked。
    """
    cfg = get_user_config(user_id)
    if not cfg:
        return None
    key = cfg.get("apiKey") or ""
    return {
        "userId": cfg.get("userId", user_id),
        "model": cfg.get("model", ""),
        "baseUrl": cfg.get("baseUrl", ""),
        "apiKeyMasked": _mask(key),
        "hasApiKey": bool(key),
    }


def save_user_config(
    user_id: str,
    *,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """保存用户级 LLM 配置。

    - 各字段为 None 表示不修改；api_key 传空串表示清除已保存的 key。
    """
    cfg = get_user_config(user_id) or {"userId": user_id}
    if model is not None:
        cfg["model"] = model.strip()
    if api_key is not None:
        cfg["apiKey"] = api_key.strip()
    if base_url is not None:
        cfg["baseUrl"] = base_url.strip()
    # 只保留需要持久化的字段，避免把脱敏字段写回
    cfg = {
        "userId": user_id,
        "model": cfg.get("model", ""),
        "apiKeyEncrypted": encrypt_secret(cfg.get("apiKey", "")),
        "baseUrl": cfg.get("baseUrl", ""),
    }
    store.put(CONFIG_COLLECTION, str(user_id), cfg)
    return cfg


def resolve_llm_config(user_id: str | None) -> tuple[str, str, str]:
    """解析最终生效的 LLM 配置，返回 (base_url, api_key, model)。

    优先级：用户级 base_url/api_key/model（非空）> 全局 .env 兜底。
    """
    base_url = settings.llm_base_url
    api_key = settings.llm_api_key
    model = settings.llm_model
    if user_id:
        cfg = get_user_config(user_id)
        if cfg:
            if cfg.get("baseUrl"):
                base_url = cfg["baseUrl"]
            if cfg.get("apiKey"):
                api_key = cfg["apiKey"]
            if cfg.get("model"):
                model = cfg["model"]
    return base_url, api_key, model
