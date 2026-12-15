"""内网短期文件共享。

平台内临时传文件给同事：上传后生成提取码，支持设置有效期（TTL），
到期自动清理；文件落在 UPLOAD_DIR/fileshare 下，不动业务数据。
"""
from __future__ import annotations

import secrets
import shutil
import time
from pathlib import Path
from typing import Any

from .config import settings
from .store import store

ROOT = Path(settings.upload_dir).resolve() / "fileshare"
ROOT.mkdir(parents=True, exist_ok=True)

MAX_TTL_HOURS = 72
DEFAULT_TTL_HOURS = 24


def _public(item: dict[str, Any]) -> dict[str, Any]:
    """对外不暴露磁盘路径。"""
    return {k: v for k, v in item.items() if k not in {"storedPath", "path"}}


def _purge_expired() -> int:
    now = time.time()
    removed = 0
    for item in store.all("fileShares"):
        if float(item.get("expiresAtTs") or 0) <= now:
            path = Path(item.get("storedPath") or "")
            if path.exists():
                path.unlink(missing_ok=True)
            store.delete("fileShares", str(item["id"]))
            removed += 1
    return removed


def upload(file_name: str, content: bytes, *, ttl_hours: int = DEFAULT_TTL_HOURS,
           uploaded_by: str = "", note: str = "", project_id: str = "") -> dict[str, Any]:
    _purge_expired()
    ttl_hours = max(1, min(int(ttl_hours or DEFAULT_TTL_HOURS), MAX_TTL_HOURS))
    code = secrets.token_urlsafe(9)  # 12 位左右提取码
    safe_name = Path(file_name).name or "file"
    stored = ROOT / f"{code}_{safe_name}"
    stored.write_bytes(content)
    now = time.time()
    item = {
        "id": code,
        "code": code,
        "fileName": safe_name,
        "size": len(content),
        "note": note or "",
        "uploadedBy": uploaded_by,
        "projectId": project_id,
        "createdAtTs": now,
        "expiresAtTs": now + ttl_hours * 3600,
        "storedPath": str(stored),
    }
    store.put("fileShares", code, item)
    return _public(item)


def list_files(project_id: str = "") -> list[dict[str, Any]]:
    _purge_expired()
    items = store.all("fileShares")
    if project_id:
        items = [i for i in items if not i.get("projectId") or i.get("projectId") == project_id]
    return [_public(i) for i in sorted(items, key=lambda x: x.get("createdAtTs", 0), reverse=True)]


def get_file(code: str) -> tuple[dict[str, Any], Path] | None:
    _purge_expired()
    item = store.get("fileShares", code)
    if not item:
        return None
    path = Path(item.get("storedPath") or "")
    if not path.exists():
        store.delete("fileShares", code)
        return None
    return item, path


def remove(code: str) -> bool:
    item = store.get("fileShares", code)
    if not item:
        return False
    path = Path(item.get("storedPath") or "")
    if path.exists():
        path.unlink(missing_ok=True)
    store.delete("fileShares", code)
    return True


def cleanup_dir() -> None:
    """启动时清理目录里没有 store 记录的孤儿文件。"""
    known = {Path(i.get("storedPath") or "").name for i in store.all("fileShares")}
    for path in ROOT.iterdir():
        if path.is_file() and path.name not in known:
            path.unlink(missing_ok=True)
