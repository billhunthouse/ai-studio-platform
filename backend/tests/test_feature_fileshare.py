"""文炫 17 项 · row41 内网文件传输：上传/提取码/TTL/下载/删除/过期清理/孤儿清理。

对应 Excel「在平台中进行短期文件共享和传输 / 运行目录已持久化」。
断言重点：文件真落盘、TTL 真生效、过期真删文件、磁盘路径不外泄。
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest


def _upload(app_client, headers, *, name: str = "验收单.txt", content: bytes = b"hello-fileshare",
            ttl: int = 24, note: str = "", project: str = "ecommerce"):
    return app_client.post(
        "/api/v1/fileshare",
        headers=headers,
        files={"file": (name, content, "text/plain")},
        data={"ttlHours": str(ttl), "note": note, "projectId": project},
    )


def _cleanup(app_client, headers) -> None:
    for item in app_client.get("/api/v1/fileshare", headers=headers).json()["data"]:
        app_client.delete(f"/api/v1/fileshare/{item['code']}", headers=headers)


def test_upload_returns_code_and_metadata(app_client, admin_headers) -> None:
    """上传返回提取码、文件名、大小、上传者、到期时间。"""
    _cleanup(app_client, admin_headers)
    resp = _upload(app_client, admin_headers, content=b"0123456789", note="给测试组")
    assert resp.status_code == 200, resp.text
    item = resp.json()["data"]

    assert item["code"] and len(item["code"]) >= 10, "提取码应足够长"
    assert item["fileName"] == "验收单.txt"
    assert item["size"] == 10
    assert item["note"] == "给测试组"
    assert item["uploadedBy"] == "张伟"
    assert item["projectId"] == "ecommerce"
    assert item["expiresAtTs"] > item["createdAtTs"]


def test_upload_writes_real_file_to_disk(app_client, admin_headers) -> None:
    """文件必须真落盘到 UPLOAD_DIR/fileshare，不是只存元数据。"""
    from app import fileshare

    _cleanup(app_client, admin_headers)
    item = _upload(app_client, admin_headers, name="落盘校验.txt", content="中文内容校验".encode()).json()["data"]

    from app.store import store

    stored = store.get("fileShares", item["code"])
    assert stored is not None
    path = Path(stored["storedPath"])
    assert path.exists(), "磁盘上找不到上传的文件"
    assert path.read_bytes() == "中文内容校验".encode()
    assert path.parent == fileshare.ROOT
    assert fileshare.ROOT.name == "fileshare"


def test_disk_path_is_not_exposed(app_client, admin_headers) -> None:
    """对外响应不能暴露 storedPath（HANDOFF 3.2 的 _public 约定）。"""
    _cleanup(app_client, admin_headers)
    item = _upload(app_client, admin_headers).json()["data"]
    assert "storedPath" not in item
    assert "path" not in item

    listed = app_client.get("/api/v1/fileshare", headers=admin_headers).json()["data"]
    for row in listed:
        assert "storedPath" not in row and "path" not in row


def test_download_returns_exact_bytes(app_client, admin_headers) -> None:
    """按提取码下载拿到原始字节与文件名（中文名按 RFC5987 编码在 content-disposition）。"""
    from urllib.parse import unquote

    _cleanup(app_client, admin_headers)
    payload = "二进制\x00内容\xff测试".encode("utf-8", "surrogateescape")
    item = _upload(app_client, admin_headers, name="下载校验.bin", content=payload).json()["data"]

    resp = app_client.get(f"/api/v1/fileshare/{item['code']}/download", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    assert resp.content == payload
    disposition = unquote(resp.headers.get("content-disposition", ""))
    assert "下载校验.bin" in disposition
    assert disposition.startswith("attachment")


def test_download_unknown_code_404(app_client, admin_headers) -> None:
    resp = app_client.get("/api/v1/fileshare/definitely-not-a-code/download", headers=admin_headers)
    assert resp.status_code == 404
    assert "不存在或已过期" in resp.json()["message"]


def test_delete_removes_record_and_file(app_client, admin_headers) -> None:
    """删除要同时清掉 store 记录和磁盘文件。"""
    from app.store import store

    _cleanup(app_client, admin_headers)
    item = _upload(app_client, admin_headers, name="待删除.txt").json()["data"]
    path = Path(store.get("fileShares", item["code"])["storedPath"])
    assert path.exists()

    resp = app_client.delete(f"/api/v1/fileshare/{item['code']}", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] is True

    assert store.get("fileShares", item["code"]) is None
    assert not path.exists(), "磁盘文件未清理"
    assert app_client.get(f"/api/v1/fileshare/{item['code']}/download",
                          headers=admin_headers).status_code == 404


def test_delete_unknown_code_returns_false(app_client, admin_headers) -> None:
    resp = app_client.delete("/api/v1/fileshare/no-such-code-xyz", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["data"] is False


def test_ttl_is_clamped_to_72h(app_client, admin_headers) -> None:
    """TTL 上限 72 小时，超传按 72 计。"""
    _cleanup(app_client, admin_headers)
    now = time.time()
    item = _upload(app_client, admin_headers, ttl=500).json()["data"]
    span = item["expiresAtTs"] - now
    assert 71 * 3600 < span <= 72 * 3600 + 60, f"TTL 未被夹到 72h：{span}"


def test_ttl_zero_falls_back_to_default(app_client, admin_headers) -> None:
    """ttlHours=0 时回落默认 24 小时。"""
    _cleanup(app_client, admin_headers)
    now = time.time()
    item = _upload(app_client, admin_headers, ttl=0).json()["data"]
    span = item["expiresAtTs"] - now
    assert 23 * 3600 < span <= 24 * 3600 + 60


def test_expired_file_is_purged(app_client, admin_headers) -> None:
    """过期后列表里消失、磁盘文件被删、下载 404。"""
    from app import fileshare
    from app.store import store

    _cleanup(app_client, admin_headers)
    item = _upload(app_client, admin_headers, name="会过期.txt").json()["data"]
    stored = store.get("fileShares", item["code"])
    path = Path(stored["storedPath"])

    # 把到期时间改到过去，触发清理
    stored["expiresAtTs"] = time.time() - 1
    store.put("fileShares", item["code"], stored)

    listed = app_client.get("/api/v1/fileshare", headers=admin_headers).json()["data"]
    assert all(row["code"] != item["code"] for row in listed), "过期文件仍出现在列表"
    assert store.get("fileShares", item["code"]) is None
    assert not path.exists(), "过期文件未从磁盘删除"
    assert fileshare.get_file(item["code"]) is None


def test_purge_expired_returns_count(app_client, admin_headers) -> None:
    """_purge_expired 返回本次清理条数（上传时也会顺手清理，故先造完再数）。"""
    from app import fileshare
    from app.store import store

    _cleanup(app_client, admin_headers)
    codes = []
    for i in range(3):
        item = _upload(app_client, admin_headers, name=f"过期{i}.txt").json()["data"]
        codes.append(item["code"])

    # 全部改成已过期后再一次性清理，避免上传时被提前清掉
    for code in codes:
        stored = store.get("fileShares", code)
        stored["expiresAtTs"] = time.time() - 10
        store.put("fileShares", code, stored)

    removed = fileshare._purge_expired()
    assert removed >= 3, f"应清理 3 条，实际 {removed}"
    for code in codes:
        assert store.get("fileShares", code) is None


def test_project_filter(app_client, admin_headers) -> None:
    """按 projectId 过滤，且无 projectId 的公共文件对所有项目可见。"""
    from app.store import store

    _cleanup(app_client, admin_headers)
    mine = _upload(app_client, admin_headers, name="本项目.txt", project="ecommerce").json()["data"]
    other = _upload(app_client, admin_headers, name="别的项目.txt", project="payment").json()["data"]
    public = _upload(app_client, admin_headers, name="公共.txt", project="").json()["data"]

    scoped = app_client.get("/api/v1/fileshare?project_id=ecommerce", headers=admin_headers).json()["data"]
    codes = {row["code"] for row in scoped}
    assert mine["code"] in codes
    assert other["code"] not in codes
    assert public["code"] in codes, "无项目归属的公共文件应对所有项目可见"

    all_items = app_client.get("/api/v1/fileshare", headers=admin_headers).json()["data"]
    all_codes = {row["code"] for row in all_items}
    assert {mine["code"], other["code"], public["code"]} <= all_codes


def test_list_sorted_newest_first(app_client, admin_headers) -> None:
    """列表按创建时间倒序，最新上传排第一。"""
    _cleanup(app_client, admin_headers)
    first = _upload(app_client, admin_headers, name="先传.txt").json()["data"]
    time.sleep(0.01)
    second = _upload(app_client, admin_headers, name="后传.txt").json()["data"]

    items = app_client.get("/api/v1/fileshare", headers=admin_headers).json()["data"]
    order = [row["code"] for row in items]
    assert order.index(second["code"]) < order.index(first["code"])


def test_filename_path_traversal_is_neutralized(app_client, admin_headers) -> None:
    """文件名带路径时只取 basename，文件不会落到 fileshare 目录之外。"""
    from app import fileshare
    from app.store import store

    _cleanup(app_client, admin_headers)
    item = _upload(app_client, admin_headers, name="../../evil.txt", content=b"x").json()["data"]
    assert item["fileName"] == "evil.txt", "路径前缀必须被剥离"

    stored = store.get("fileShares", item["code"])
    path = Path(stored["storedPath"]).resolve()
    assert path.parent == fileshare.ROOT.resolve(), "文件写到了共享目录之外"


def test_upload_size_limit_enforced(app_client, admin_headers, monkeypatch) -> None:
    """超过 MAX_UPLOAD_MB 时 413，且不留残留记录。"""
    from app.config import settings

    _cleanup(app_client, admin_headers)
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    big = b"x" * (1024 * 1024 + 1024)
    resp = _upload(app_client, admin_headers, name="超大.bin", content=big)
    assert resp.status_code == 413, resp.text
    assert "1MB" in resp.json()["message"]


def test_cleanup_dir_removes_orphans(app_client, admin_headers) -> None:
    """启动时清理没有 store 记录的孤儿文件。"""
    from app import fileshare

    orphan = fileshare.ROOT / "orphan-without-record.bin"
    orphan.write_bytes(b"orphan")
    fileshare.cleanup_dir()
    assert not orphan.exists(), "孤儿文件未被清理"


def test_cleanup_dir_keeps_tracked_files(app_client, admin_headers) -> None:
    """有 store 记录的文件不被 cleanup_dir 误删。"""
    from app import fileshare
    from app.store import store

    _cleanup(app_client, admin_headers)
    item = _upload(app_client, admin_headers, name="受保护.txt").json()["data"]
    path = Path(store.get("fileShares", item["code"])["storedPath"])

    fileshare.cleanup_dir()
    assert path.exists(), "已登记的文件被误删"


def test_get_file_cleans_missing_disk_file(app_client, admin_headers) -> None:
    """磁盘文件被外部删掉时，get_file 顺手清掉 store 记录。"""
    from app import fileshare
    from app.store import store

    _cleanup(app_client, admin_headers)
    item = _upload(app_client, admin_headers, name="外部删除.txt").json()["data"]
    path = Path(store.get("fileShares", item["code"])["storedPath"])
    path.unlink()

    assert fileshare.get_file(item["code"]) is None
    assert store.get("fileShares", item["code"]) is None


def test_fileshare_requires_login(app_client) -> None:
    assert app_client.get("/api/v1/fileshare").status_code == 401
    assert app_client.get("/api/v1/fileshare/abc/download").status_code == 401
    assert app_client.post("/api/v1/fileshare").status_code == 401
