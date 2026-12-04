"""App 自动化证据库：每步截图、页面层级、设备日志、接口 trace 的落盘与签名访问。

与 Web UI 媒体库隔离：根目录 /tmp/app-auto-media，按 runId 分目录；
<img> 无法携带 Authorization 头，因此采用带过期时间的 HMAC 签名 URL。
"""
from __future__ import annotations

import hashlib
import hmac
import struct
import time
import zlib
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from .config import settings

MEDIA_ROOT = Path("/tmp/app-auto-media")
BUDGET_BYTES = 2 * 1024**3
SIGN_TTL_SECONDS = 12 * 3600

_PNG_HEADER = b"\x89PNG\r\n\x1a\n"


def ensure_root() -> Path:
    try:
        MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, OSError):
        pass
    return MEDIA_ROOT


def safe_id(run_id: str) -> str:
    keep = "".join(ch for ch in str(run_id) if ch.isalnum() or ch in "-_.")
    return keep[:96] or "run"


def run_dir(run_id: str) -> Path:
    path = ensure_root() / safe_id(run_id)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, OSError):
        pass
    return path


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def placeholder_png(seed: int = 0, ok: bool = True) -> bytes:
    """生成无需 Pillow 的占位截图（彩色色带），仅用于模拟执行时验证证据链路。"""
    width, height = 240, 480
    base = (36, 132, 255) if ok else (225, 60, 60)
    rows: list[bytes] = []
    for y in range(height):
        shade = (y + seed * 31) % 96
        color = tuple(max(0, min(255, c - shade // 3)) for c in base)
        rows.append(b"\x00" + bytes(color) * width)
    raw = b"".join(rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return _PNG_HEADER + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")


def write_bytes(run_id: str, name: str, content: bytes) -> str:
    name = str(name).replace("/", "_").replace("\\", "_")
    (run_dir(run_id) / name).write_bytes(content)
    return media_url(run_id, name)


def write_text(run_id: str, name: str, content: str) -> str:
    return write_bytes(run_id, name, content.encode("utf-8", errors="replace"))


def _sig(run_id: str, name: str, exp: int) -> str:
    msg = f"{safe_id(run_id)}/{name}:{exp}".encode()
    return hmac.new(settings.app_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:24]


def sign(run_id: str, name: str) -> str:
    exp = int(time.time()) + SIGN_TTL_SECONDS
    return f"{exp}.{_sig(run_id, name, exp)}"


def verify(run_id: str, name: str, key: str) -> bool:
    try:
        exp_s, sig = key.split(".", 1)
        exp = int(exp_s)
    except (ValueError, AttributeError):
        return False
    if exp < int(time.time()):
        return False
    return hmac.compare_digest(sig, _sig(run_id, name, exp))


def media_url(run_id: str, name: str) -> str:
    return f"/api/v1/app/media/{safe_id(run_id)}/{quote(name)}?k={sign(run_id, name)}"


def resign_url(run_id: str, url: str) -> str:
    """读取历史记录时重新签名媒体 URL，避免执行时签发的 12 小时链接过期后前端破图。"""
    if not isinstance(url, str) or not url:
        return url
    prefix = f"/api/v1/app/media/{safe_id(run_id)}/"
    path = urlparse(url).path
    if not path.startswith(prefix):
        return url
    name = unquote(path[len(prefix):])
    return media_url(run_id, name) if name else url


def file_path(run_id: str, name: str) -> Path | None:
    if "/" in name or "\\" in name or name.startswith("."):
        return None
    path = (ensure_root() / safe_id(run_id) / name).resolve()
    root = ensure_root().resolve()
    if root not in path.parents:
        return None
    return path if path.is_file() else None


def stats() -> dict[str, object]:
    root = ensure_root()
    dirs = [p for p in root.iterdir() if p.is_dir()]
    used = sum(f.stat().st_size for p in dirs for f in p.rglob("*") if f.is_file())
    return {"root": str(root), "runs": len(dirs), "usedBytes": used, "budgetBytes": BUDGET_BYTES}
