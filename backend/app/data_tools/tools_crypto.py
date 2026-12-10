"""加密类工具：哈希、比对、AES 加解密、密码强度、随机盐。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from typing import Any

from .registry import Param, tool

AES_REQUIRES = ("cryptography",)


def _digest(algo: str, text: str, upper: bool) -> str:
    value = hashlib.new(algo, text.encode("utf-8")).hexdigest()
    return value.upper() if upper else value


@tool(
    key="hash_md5", name="MD5", category="crypto",
    description="计算 MD5 摘要（非安全用途，仅校验/兼容）",
    params=(Param("text", "文本", "text", required=True),
            Param("upper", "大写", "bool", default=False)),
)
def hash_md5(text: str, upper: bool = False) -> str:
    return _digest("md5", text, upper)


@tool(
    key="hash_sha1", name="SHA1", category="crypto",
    description="计算 SHA1 摘要", sensitive=True,
    params=(Param("text", "文本", "text", required=True),
            Param("upper", "大写", "bool", default=False)),
)
def hash_sha1(text: str, upper: bool = False) -> str:
    return _digest("sha1", text, upper)


@tool(
    key="hash_sha256", name="SHA256", category="crypto",
    description="计算 SHA256 摘要", sensitive=True,
    params=(Param("text", "文本", "text", required=True),
            Param("upper", "大写", "bool", default=False)),
)
def hash_sha256(text: str, upper: bool = False) -> str:
    return _digest("sha256", text, upper)


@tool(
    key="hash_sha512", name="SHA512", category="crypto",
    description="计算 SHA512 摘要",
    params=(Param("text", "文本", "text", required=True),
            Param("upper", "大写", "bool", default=False)),
)
def hash_sha512(text: str, upper: bool = False) -> str:
    return _digest("sha512", text, upper)


@tool(
    key="hash_compare", name="哈希值比对", category="crypto",
    description="常量时间比对哈希，防时序侧信道",
    params=(
        Param("left", "哈希 A", "string", required=True),
        Param("right", "哈希 B", "string", required=True),
    ),
)
def hash_compare(left: str, right: str) -> bool:
    return hmac.compare_digest(left.strip().lower(), right.strip().lower())


def _aes_key(raw: str) -> bytes:
    """把任意长度的口令派生为 32 字节密钥（不足补零，超长取 SHA256）。"""
    data = raw.encode("utf-8")
    if len(data) in (16, 24, 32):
        return data
    if len(data) > 32:
        return hashlib.sha256(data).digest()
    return data.ljust(32, b"\0")


@tool(
    key="aes_encrypt", name="AES 加密", category="crypto",
    description="AES-GCM 加密，输出 base64(nonce+密文)，密钥不落历史", requires=AES_REQUIRES, sensitive=True,
    params=(
        Param("text", "明文", "text", required=True),
        Param("key", "密钥", "string", required=True, description="16/24/32 字节，其他长度自动派生"),
    ),
)
def aes_encrypt(text: str, key: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    cipher = AESGCM(_aes_key(key)).encrypt(nonce, text.encode("utf-8"), None)
    return base64.b64encode(nonce + cipher).decode("ascii")


@tool(
    key="aes_decrypt", name="AES 解密", category="crypto",
    description="解密 AES-GCM 的 base64(nonce+密文)", requires=AES_REQUIRES, sensitive=True,
    params=(
        Param("cipher", "密文", "text", required=True),
        Param("key", "密钥", "string", required=True),
    ),
)
def aes_decrypt(cipher: str, key: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = base64.b64decode(cipher.strip())
    if len(raw) <= 12:
        raise ValueError("密文格式不正确")
    return AESGCM(_aes_key(key)).decrypt(raw[:12], raw[12:], None).decode("utf-8")


@tool(
    key="password_strength", name="密码强度分析", category="crypto",
    description="按长度与字符种类评估密码强度并给出建议",
    params=(Param("password", "密码", "string", required=True),),
)
def password_strength(password: str) -> dict[str, Any]:
    score = 0
    tips: list[str] = []
    if len(password) >= 8:
        score += 1
    else:
        tips.append("长度至少 8 位")
    if len(password) >= 12:
        score += 1
    if re.search(r"[a-z]", password) and re.search(r"[A-Z]", password):
        score += 1
    else:
        tips.append("混合大小写")
    if re.search(r"\d", password):
        score += 1
    else:
        tips.append("包含数字")
    if re.search(r"[^A-Za-z0-9]", password):
        score += 1
    else:
        tips.append("包含符号")
    level = "弱" if score <= 2 else "中" if score <= 3 else "强" if score == 4 else "很强"
    return {"level": level, "score": score, "max": 5, "tips": tips}


@tool(
    key="random_salt", name="随机盐值", category="crypto",
    description="生成加密随机盐（默认 16 字节 HEX）", sensitive=True,
    params=(Param("bytes", "字节数", "int", default=16),
            Param("encoding", "编码", "string", default="hex", description="hex|base64")),
)
def random_salt(bytes: int = 16, encoding: str = "hex") -> str:
    size = max(4, min(int(bytes), 128))
    raw = os.urandom(size)
    return base64.b64encode(raw).decode("ascii") if encoding == "base64" else raw.hex()
