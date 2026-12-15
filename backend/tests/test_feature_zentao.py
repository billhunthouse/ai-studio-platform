"""row46/47/48 · 禅道缺陷集成：只展示概览，点击跳转禅道。

Excel G 列要求：「在测试平台中，增加和禅道的关联，缺陷管理模块，
只展示概览信息，点击 bug 详情，跳转到禅道系统中」

双通道设计：REST API 优先，失败落 MySQL 直读（开源版 API 常未开放）。
"""
from __future__ import annotations

import base64
import json
import urllib.error

import pytest

from app import zentao


# ---------------- 假服务端 ----------------

class _Resp:
    def __init__(self, payload):
        self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self, _n: int = -1) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeZentao:
    """禅道 REST API 假服务端。"""

    def __init__(self, *, token="zt-token", bugs=None, login_ok=True):
        self.token = token
        self.login_ok = login_ok
        self.bugs = bugs if bugs is not None else [
            {"id": 101, "title": "登录超时未提示", "status": "active", "severity": "1",
             "pri": 1, "openedBy": "张伟", "assignedTo": "李娜", "openedDate": "2026-12-01 10:00:00"},
            {"id": 102, "title": "订单金额四舍五入错误", "status": "resolved", "severity": "2",
             "pri": 2, "openedBy": "王磊", "assignedTo": "陈晨", "openedDate": "2026-12-02 11:00:00"},
            {"id": 103, "title": "优惠券叠加计算错误", "status": "active", "severity": "1",
             "pri": 1, "openedBy": "张伟", "assignedTo": "李娜", "openedDate": "2026-12-03 09:30:00"},
            {"id": 104, "title": "会员积分不刷新", "status": "closed", "severity": "3",
             "pri": 3, "openedBy": "赵敏", "assignedTo": "陈晨", "openedDate": "2026-12-04 15:20:00"},
        ]

    def open(self, req, timeout=None):
        url = req.full_url
        if "/api.php/v1/tokens" in url:
            if not self.login_ok:
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
            return _Resp({"token": self.token})
        if req.get_header("Token") != self.token:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
        if "/bugs" in url:
            return _Resp({"data": self.bugs})
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)


class _Opener:
    def __init__(self, fake):
        self._fake = fake

    def open(self, req, timeout=None):
        return self._fake.open(req, timeout)


def _env(monkeypatch, *, base="http://zentao.test.internal", product="1"):
    monkeypatch.setenv("ZENTAO_BASE_URL", base)
    monkeypatch.setenv("ZENTAO_ACCOUNT", "qa@corp.com")
    monkeypatch.setenv("ZENTAO_PASSWORD", "test-password-not-real")
    monkeypatch.setenv("ZENTAO_PRODUCT", product)
    monkeypatch.setenv("ZENTAO_SSH_HOST", "")
    monkeypatch.setenv("ZENTAO_SSH_USER", "")
    monkeypatch.setenv("ZENTAO_SSH_PASSWORD", "")


def _patch_api(monkeypatch, fake):
    monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _Opener(fake))
    return fake


@pytest.fixture
def api_ok(monkeypatch):
    """REST API 通道可用。"""
    _env(monkeypatch)
    return _patch_api(monkeypatch, FakeZentao())


# ---------------- 跳转 URL（row46 核心） ----------------

def test_bug_url_format():
    url = zentao.bug_url("101", "http://zentao.test.internal")
    assert url == "http://zentao.test.internal/index.php?m=bug&f=view&bugID=101"


def test_bug_url_strips_trailing_slash():
    url = zentao.bug_url(202, "http://zentao.test.internal/")
    assert url == "http://zentao.test.internal/index.php?m=bug&f=view&bugID=202"


def test_browse_url_format():
    url = zentao.browse_url("1", "http://zentao.test.internal/")
    assert url == "http://zentao.test.internal/index.php?m=bug&f=browse&productID=1"


def test_browse_url_without_product():
    url = zentao.browse_url("", "http://zentao.test.internal")
    assert url == "http://zentao.test.internal/index.php?m=bug&f=browse"


def test_every_bug_carries_jump_url(app_client, admin_headers, api_ok):
    """每条缺陷都必须带 zentaoUrl，前端才能点击跳转。"""
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    assert data["connected"] is True
    assert len(data["bugs"]) == 4
    for bug in data["bugs"]:
        assert "bugID=" in bug["zentaoUrl"]
        assert bug["id"] in bug["zentaoUrl"]


# ---------------- REST API 通道 ----------------

def test_status_via_api(app_client, admin_headers, api_ok):
    st = app_client.get("/api/v1/zentao/status", headers=admin_headers).json()["data"]
    assert st["connected"] is True
    assert st["channel"] == "rest-api"
    assert st["bugCount"] == 4
    assert st["latencyMs"] >= 0


def test_overview_totals(app_client, admin_headers, api_ok):
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    assert data["total"] == 4
    assert data["openCount"] == 2

    status = {x["name"]: x["count"] for x in data["byStatus"]}
    assert status["激活"] == 2
    assert status["已解决"] == 1
    assert status["已关闭"] == 1

    sev = {x["name"]: x["count"] for x in data["bySeverity"]}
    assert sev["P0"] == 2
    assert sev["P1"] == 1
    assert sev["P2"] == 1

    assignee = {x["name"]: x["count"] for x in data["byAssignee"]}
    assert assignee["李娜"] == 2
    assert assignee["陈晨"] == 2


def test_overview_sorted_by_count(app_client, admin_headers, api_ok):
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    counts = [x["count"] for x in data["byStatus"]]
    assert counts == sorted(counts, reverse=True)


def test_overview_has_no_body_text(app_client, admin_headers, api_ok):
    """只展示概览：不含缺陷正文/步骤等大字段。"""
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    for bug in data["bugs"]:
        for forbidden in ("steps", "detail", "content", "body", "comment"):
            assert forbidden not in bug, f"概览不应包含 {forbidden}"


def test_status_without_base_url(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "zentao_base_url", "")
    monkeypatch.setenv("ZENTAO_BASE_URL", "")
    st = zentao.status()
    assert st["connected"] is False
    assert "未配置 ZENTAO_BASE_URL" in st["error"]


def test_status_missing_credentials(monkeypatch):
    """REST 通道缺账号 + MySQL 通道缺 SSH，两个都失败时要报错。"""
    from app.config import settings

    _env(monkeypatch)
    # .env 里可能配了真实 SSH，这里连 Settings 一起清掉，确保两个通道都不可用
    for field in ("zentao_ssh_host", "zentao_ssh_user", "zentao_ssh_password",
                  "zentao_account", "zentao_password"):
        monkeypatch.setattr(settings, field, "")
    monkeypatch.setenv("ZENTAO_ACCOUNT", "")
    monkeypatch.setenv("ZENTAO_PASSWORD", "")
    st = zentao.status()
    assert st["connected"] is False
    assert st["error"]


def test_request_bypasses_system_proxy():
    """内网禅道必须绕过系统代理（同 HANDOFF 坑 6）。"""
    import inspect
    assert "ProxyHandler({})" in inspect.getsource(zentao._request)


# ---------------- MySQL 直读通道 ----------------

def test_mysql_fallback_when_api_fails(app_client, admin_headers, monkeypatch):
    """REST API 不可用时自动落 MySQL 直读。"""
    _env(monkeypatch)
    _patch_api(monkeypatch, FakeZentao(login_ok=False))

    rows = [
        ["8", "购物车数量上限提示文案错别字", "closed", "4", "4", "admin", "admin", "2026-12-08 15:10:00"],
        ["7", "搜索关键词含特殊字符返回 500", "closed", "3", "3", "admin", "admin", "2026-12-07 13:25:00"],
        ["6", "批量导出 Excel 超过 5000 行超时", "active", "2", "2", "admin", "admin", "2026-12-06 09:50:00"],
    ]
    monkeypatch.setattr("app.zentao._mysql_query", lambda cfg, sql: rows)

    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    assert data["connected"] is True
    assert data["channel"] == "mysql"
    assert data["total"] == 3
    assert {x["name"]: x["count"] for x in data["byStatus"]} == {"已关闭": 2, "激活": 1}


def test_mysql_channel_maps_severity(monkeypatch):
    """MySQL 通道要把 severity 1-4 映射成 P0-P3。"""
    _env(monkeypatch)
    _patch_api(monkeypatch, FakeZentao(login_ok=False))
    rows = [["1", "t", "active", "1", "1", "a", "b", "2026-12-01"]]
    monkeypatch.setattr("app.zentao._mysql_query", lambda cfg, sql: rows)

    bugs = zentao.list_bugs()
    assert bugs[0]["severity"] == "P0"
    assert bugs[0]["statusLabel"] == "激活"


def test_mysql_channel_maps_status(monkeypatch):
    _env(monkeypatch)
    _patch_api(monkeypatch, FakeZentao(login_ok=False))
    rows = [
        ["1", "a", "active", "1", "1", "u", "u", "2026-12-01"],
        ["2", "b", "resolved", "2", "2", "u", "u", "2026-12-02"],
        ["3", "c", "closed", "3", "3", "u", "u", "2026-12-03"],
    ]
    monkeypatch.setattr("app.zentao._mysql_query", lambda cfg, sql: rows)

    bugs = zentao.list_bugs()
    labels = {b["statusLabel"] for b in bugs}
    assert labels == {"激活", "已解决", "已关闭"}


def test_mysql_query_uses_base64_transport(monkeypatch):
    """SQL 必须 base64 传输，否则引号嵌套会被 sh -c 吃掉。"""
    import inspect
    src = inspect.getsource(zentao._mysql_query)
    assert "base64" in src
    assert "base64 -d" in src


def test_both_channels_fail(app_client, admin_headers, monkeypatch):
    """两个通道都失败时如实报错，不伪造数据。"""
    _env(monkeypatch)
    _patch_api(monkeypatch, FakeZentao(login_ok=False))

    def boom(cfg, sql):
        raise zentao.ZentaoError("未配置 ZENTAO_SSH_*（MySQL 直读通道需要）")

    monkeypatch.setattr("app.zentao._mysql_query", boom)

    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    assert data["connected"] is False
    assert data["total"] == 0
    assert data["bugs"] == []
    assert "ZENTAO_SSH" in data["error"]


# ---------------- 同步 ----------------

def test_sync_writes_overview_into_store(app_client, admin_headers, api_ok):
    from app.store import store

    for d in store.all("defects"):
        if str(d.get("id", "")).startswith("zentao:"):
            store.delete("defects", str(d["id"]))

    result = app_client.post("/api/v1/zentao/sync", headers=admin_headers,
                             json={"productId": ""}).json()["data"]
    assert result["synced"] == 4

    doc = store.get("defects", "zentao:101")
    assert doc["source"] == "禅道"
    assert doc["readonly"] is True
    assert "bugID=101" in doc["zentaoUrl"]
    assert doc["projectId"] == "ecommerce"


def test_sync_does_not_copy_body(app_client, admin_headers, api_ok):
    from app.store import store
    app_client.post("/api/v1/zentao/sync", headers=admin_headers, json={"productId": ""})
    doc = store.get("defects", "zentao:101")
    for forbidden in ("steps", "detail", "content", "body"):
        assert forbidden not in doc


def test_sync_reports_failure(app_client, admin_headers, monkeypatch):
    _env(monkeypatch)
    _patch_api(monkeypatch, FakeZentao(login_ok=False))
    monkeypatch.setattr("app.zentao._mysql_query",
                        lambda cfg, sql: (_ for _ in ()).throw(zentao.ZentaoError("no channel")))
    result = app_client.post("/api/v1/zentao/sync", headers=admin_headers,
                             json={"productId": ""}).json()["data"]
    assert result["synced"] == 0
    assert result["error"]


# ---------------- 权限 ----------------

def test_zentao_endpoints_require_login(app_client):
    assert app_client.get("/api/v1/zentao/status").status_code == 401
    assert app_client.get("/api/v1/zentao/overview").status_code == 401
    assert app_client.get("/api/v1/zentao/bugs").status_code == 401
