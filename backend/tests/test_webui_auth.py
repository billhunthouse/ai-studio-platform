"""登录态：校验、摘要、按站点匹配、状态标记与执行侧接线。"""
from __future__ import annotations

import json

import pytest
from fastapi import HTTPException

from app import webui_auth


def _state(origin: str = "https://example.com", cookie: str = "sid") -> str:
    return json.dumps({
        "cookies": [{"name": "session", "value": cookie, "domain": origin.split("://")[-1], "path": "/"}],
        "origins": [{"origin": origin, "localStorage": [{"name": "token", "value": "t"}]}],
    })


def test_validate_rejects_bad_input():
    assert "空" in webui_auth.validate_state("   ")[1]
    assert "合法 JSON" in webui_auth.validate_state("{oops")[1]
    assert "cookies 或 origins" in webui_auth.validate_state('{"a":1}')[1]
    assert "必须是数组" in webui_auth.validate_state('{"cookies":{},"origins":[]}')[1]
    assert "没有任何站点信息" in webui_auth.validate_state('{"cookies":[],"origins":[]}')[1]


def test_validate_rejects_oversize():
    huge = json.dumps({"cookies": [], "origins": [{"origin": "https://a.com"}], "pad": "x" * (1024 * 1024)})
    assert "超过 1MB" in webui_auth.validate_state(huge)[1]


def test_create_returns_summary_without_state(monkeypatch):
    from app.store import store

    monkeypatch.setattr(store, "all", lambda *a, **k: [])
    monkeypatch.setattr(store, "put", lambda *a, **k: None)
    summary = webui_auth.create("p1", "站点登录态", _state(), "张伟")
    assert summary["sites"] == ["https://example.com"]
    assert summary["cookieCount"] == 1
    assert summary["status"] == "有效"
    assert "state" not in summary


def _fake_all(items):
    return lambda collection, project_id=None: items if collection == webui_auth.STATES else []


def test_match_prefers_newest_valid(monkeypatch):
    from app.store import store

    items = [
        {"id": "WAS-1", "projectId": "p1", "sites": ["https://example.com"], "status": "有效",
         "createdAt": "2026/01/01 10:00:00", "state": {}},
        {"id": "WAS-2", "projectId": "p1", "sites": ["https://example.com"], "status": "有效",
         "createdAt": "2026/02/01 10:00:00", "state": {}},
    ]
    monkeypatch.setattr(store, "all", _fake_all(items))
    matched = webui_auth.match_for_url("p1", "https://example.com/orders")
    assert matched["id"] == "WAS-2"


def test_match_skips_expired(monkeypatch):
    from app.store import store

    items = [{"id": "WAS-1", "sites": ["https://example.com"], "status": "已过期",
              "createdAt": "2026/02/01 10:00:00", "state": {}}]
    monkeypatch.setattr(store, "all", _fake_all(items))
    assert webui_auth.match_for_url("p1", "https://example.com/orders") is None


def test_match_tolerates_scheme_difference(monkeypatch):
    from app.store import store

    items = [{"id": "WAS-1", "sites": ["http://example.com"], "status": "有效",
              "createdAt": "2026/02/01 10:00:00", "state": {}}]
    monkeypatch.setattr(store, "all", _fake_all(items))
    assert webui_auth.match_for_url("p1", "https://example.com/x")["id"] == "WAS-1"


def test_match_ignores_other_site(monkeypatch):
    from app.store import store

    items = [{"id": "WAS-1", "sites": ["https://other.com"], "status": "有效",
              "createdAt": "2026/02/01 10:00:00", "state": {}}]
    monkeypatch.setattr(store, "all", _fake_all(items))
    assert webui_auth.match_for_url("p1", "https://example.com/x") is None


def test_origin_of():
    assert webui_auth.origin_of("https://example.com:8443/a/b?c=1") == "https://example.com:8443"
    assert webui_auth.origin_of("not-a-url") == ""


def test_set_status_and_rename(monkeypatch):
    from app.store import store

    doc = {"id": "WAS-1", "projectId": "p1", "name": "旧名", "sites": ["https://example.com"],
           "status": "有效", "createdAt": "2026/01/01 10:00:00", "state": {"cookies": [], "origins": []}}
    monkeypatch.setattr(store, "get", lambda collection, doc_id, pid=None: doc if doc_id == "WAS-1" else None)
    monkeypatch.setattr(store, "put", lambda *a, **k: None)

    renamed = webui_auth.rename("p1", "WAS-1", "新名")
    assert renamed["name"] == "新名"

    expired = webui_auth.set_status("p1", "WAS-1", "已过期")
    assert expired["status"] == "已过期" and expired["expiredAt"]

    with pytest.raises(HTTPException):
        webui_auth.set_status("p1", "WAS-1", "乱写")


def test_mark_expired_updates_record(monkeypatch):
    from app.store import store

    doc = {"id": "WAS-1", "status": "有效", "state": {}}
    stored = {}
    monkeypatch.setattr(store, "get", lambda collection, doc_id, pid=None: doc)
    monkeypatch.setattr(store, "put", lambda collection, doc_id, data: stored.update(data) or data)
    webui_auth.mark_expired("p1", "WAS-1")
    assert stored["status"] == "已过期"


# ---------------------------------------------------------------- 执行侧接线
def test_pool_acquire_accepts_storage_state():
    import inspect

    from app.ui_executor import BrowserPool

    params = inspect.signature(BrowserPool.acquire).parameters
    assert "storage_state" in params


def test_looks_like_login_by_url_and_password_box():
    from app.ui_executor import _looks_like_login

    class FakeLocator:
        def count(self):
            return 1

        @property
        def first(self):
            return self

        def is_visible(self):
            return True

    class FakePage:
        def __init__(self, has_password: bool):
            self._has = has_password

        def locator(self, selector):
            if "password" in selector and self._has:
                return FakeLocator()
            raise AssertionError("selector 不应被查询")

    assert _looks_like_login(FakePage(False), "https://a.com/login?x=1") is True
    assert _looks_like_login(FakePage(True), "https://a.com/home") is True
    assert _looks_like_login(FakePage(False), "https://a.com/home") is False


def test_prepare_auth_storage_writes_temp_file(monkeypatch):
    import os
    import pathlib

    from app import ui_executor

    monkeypatch.setattr("app.webui_auth.match_for_url",
                        lambda pid, url: {"id": "WAS-9", "sites": ["https://example.com"],
                                          "state": {"cookies": [{"name": "a"}], "origins": []}})
    prepared = ui_executor.prepare_auth_storage("p1", "https://example.com/x")
    assert prepared["id"] == "WAS-9" and prepared["site"] == "https://example.com"
    path = pathlib.Path(prepared["path"])
    assert path.exists()
    assert oct(path.stat().st_mode)[-3:] == "600"
    path.unlink()


def test_prepare_auth_storage_returns_empty_without_match(monkeypatch):
    from app import ui_executor

    monkeypatch.setattr("app.webui_auth.match_for_url", lambda pid, url: None)
    assert ui_executor.prepare_auth_storage("p1", "https://example.com") == {}
    assert ui_executor.prepare_auth_storage(None, "https://example.com") == {}
