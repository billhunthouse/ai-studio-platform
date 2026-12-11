"""row46/47/48 · 禅道缺陷集成：只展示概览，点击跳转禅道。

Excel G 列要求：「在测试平台中，增加和禅道的关联，缺陷管理模块，
只展示概览信息，点击 bug 详情，跳转到禅道系统中」
"""
from __future__ import annotations

import json
import urllib.error

import pytest

from app import zentao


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
    """按禅道 v18+ REST API 形状搭的假服务端。"""

    def __init__(self, *, token="zt-token", products=None, bugs=None, login_ok=True):
        self.token = token
        self.login_ok = login_ok
        self.products = products if products is not None else [{"id": 1, "name": "电商核心系统"}]
        self.bugs = bugs if bugs is not None else [
            {"id": 101, "title": "登录超时未提示", "status": "active", "severity": "1",
             "pri": 1, "openedBy": {"realname": "张伟"}, "assignedTo": {"realname": "李娜"},
             "openedDate": "2026-12-01 10:00:00"},
            {"id": 102, "title": "订单金额四舍五入错误", "status": "resolved", "severity": "2",
             "pri": 2, "openedBy": {"realname": "王磊"}, "assignedTo": {"realname": "陈晨"},
             "openedDate": "2026-12-02 11:00:00"},
            {"id": 103, "title": "优惠券叠加计算错误", "status": "active", "severity": "1",
             "pri": 1, "openedBy": {"realname": "张伟"}, "assignedTo": {"realname": "李娜"},
             "openedDate": "2026-12-03 09:30:00"},
            {"id": 104, "title": "会员积分不刷新", "status": "closed", "severity": "3",
             "pri": 3, "openedBy": {"realname": "赵敏"}, "assignedTo": {"realname": "陈晨"},
             "openedDate": "2026-12-04 15:20:00"},
        ]
        self.calls = []

    def open(self, req, timeout=None):
        url = req.full_url
        method = req.get_method()
        self.calls.append({"url": url, "method": method,
                           "token": req.get_header("Token")})

        if "/api.php/v1/tokens" in url:
            if not self.login_ok:
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
            return _Resp({"token": self.token})

        if req.get_header("Token") != self.token:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)

        if url.endswith("/api.php/v1/products"):
            return _Resp({"data": self.products})
        if "/bugs" in url:
            return _Resp({"data": self.bugs})
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)


class _Opener:
    def __init__(self, fake):
        self._fake = fake

    def open(self, req, timeout=None):
        return self._fake.open(req, timeout)


def _patch(monkeypatch, fake, base="http://zentao.test.internal"):
    """把 HTTP 层和健康探测都打桩，聚焦鉴权与数据逻辑。"""
    monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _Opener(fake))
    # status() 会先探实例健康；这里直接认为实例健康，让测试聚焦鉴权
    monkeypatch.setattr("app.zentao.probe_health", lambda: {
        "reachable": True, "healthy": True, "detail": "", "finalUrl": base + "/index.php?m=bug&f=browse",
    })
    monkeypatch.setenv("ZENTAO_BASE_URL", base)
    monkeypatch.setenv("ZENTAO_ACCOUNT", "qa@corp.com")
    monkeypatch.setenv("ZENTAO_PASSWORD", "test-password-not-real")
    monkeypatch.setenv("ZENTAO_PRODUCT", "")
    return fake


@pytest.fixture
def fake_zentao(monkeypatch):
    return _patch(monkeypatch, FakeZentao())


# ---------------- 连接探测 ----------------

def test_status_connects_with_account(app_client, admin_headers, fake_zentao):
    """连接探测走真实登录接口，返回延迟与账号。"""
    resp = app_client.get("/api/v1/zentao/status", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["connected"] is True
    assert data["baseUrl"] == "http://zentao.test.internal"
    assert data["latencyMs"] >= 0
    assert data["error"] == ""
    assert data["account"] == "qa@corp.com"


def test_status_without_base_url(monkeypatch):
    """没配地址时如实报未配置，不去猜。"""
    # .env 里可能配了真实地址，这里必须连 Settings 一起清掉
    from app.config import settings

    monkeypatch.setattr(settings, "zentao_base_url", "")
    monkeypatch.setenv("ZENTAO_BASE_URL", "")
    st = zentao.status()
    assert st["connected"] is False
    assert "未配置 ZENTAO_BASE_URL" in st["error"]


def test_status_login_failure(monkeypatch):
    """登录失败如实返回 HTTP 401，不抛异常。"""
    _patch(monkeypatch, FakeZentao(login_ok=False))
    st = zentao.status()
    assert st["connected"] is False
    assert "HTTP 401" in st["error"]


def test_status_missing_credentials(monkeypatch):
    """缺账号密码时给出明确原因。"""
    _patch(monkeypatch, FakeZentao())
    monkeypatch.setenv("ZENTAO_ACCOUNT", "")
    monkeypatch.setenv("ZENTAO_PASSWORD", "")
    st = zentao.status()
    assert st["connected"] is False
    assert "ZENTAO_ACCOUNT" in st["error"]


def test_request_bypasses_system_proxy():
    """内网禅道必须绕过系统代理（同 HANDOFF 坑 6）。"""
    import inspect

    assert "ProxyHandler({})" in inspect.getsource(zentao._request)


def test_probe_health_detects_upgrade_loop(monkeypatch):
    """实例卡在 upgrade.php 无限重定向时要能识别，区分「配置错」和「实例坏了」。"""
    class _LoopResp:
        status = 200
        def geturl(self):
            return "http://zentao.test.internal/zentao/upgrade.php"
        def read(self, _n=-1):
            return b""
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    class _Opener:
        def open(self, req, timeout=None):
            return _LoopResp()

    monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _Opener())
    monkeypatch.setenv("ZENTAO_BASE_URL", "http://zentao.test.internal")

    h = zentao.probe_health()
    assert h["reachable"] is True
    assert h["healthy"] is False
    assert "upgrade.php" in h["detail"] or "升级" in h["detail"]


def test_probe_health_unreachable(monkeypatch):
    """连不上时 reachable=False。"""
    def boom(*a, **kw):
        raise OSError("connection refused")

    monkeypatch.setattr("urllib.request.build_opener", boom)
    monkeypatch.setenv("ZENTAO_BASE_URL", "http://zentao.test.internal")
    h = zentao.probe_health()
    assert h["reachable"] is False
    assert "connection refused" in h["detail"]


def test_status_reports_instance_unhealthy(monkeypatch):
    """实例坏掉时 status 返回 connected=false + 明确说明，且仍给兜底跳转地址。"""
    class _LoopResp:
        status = 200
        def geturl(self):
            return "http://zentao.test.internal/zentao/upgrade.php"
        def read(self, _n=-1):
            return b""
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    class _Opener:
        def open(self, req, timeout=None):
            return _LoopResp()

    monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _Opener())
    monkeypatch.setenv("ZENTAO_BASE_URL", "http://zentao.test.internal")

    st = zentao.status()
    assert st["connected"] is False
    assert st["instanceHealthy"] is False
    assert "升级" in st["error"] or "upgrade" in st["error"]
    # 兜底：仍要能给出列表页地址
    assert st["browseUrl"].endswith("/index.php?m=bug&f=browse")


def test_browse_url_format():
    url = zentao.browse_url("http://zentao.test.internal/")
    assert url == "http://zentao.test.internal/index.php?m=bug&f=browse"


def test_browse_url_endpoint(app_client, admin_headers, monkeypatch):
    monkeypatch.setenv("ZENTAO_BASE_URL", "http://zentao.test.internal")
    resp = app_client.get("/api/v1/zentao/browse-url", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["url"].endswith("m=bug&f=browse")


# ---------------- 跳转 URL ----------------

def test_bug_url_format():
    """缺陷跳转地址必须是禅道老版本页面路由，通用性最好。"""
    url = zentao.bug_url("101", "http://zentao.test.internal")
    assert url == "http://zentao.test.internal/index.php?m=bug&f=view&bugID=101"


def test_bug_url_strips_trailing_slash():
    url = zentao.bug_url(202, "http://zentao.test.internal/")
    assert url == "http://zentao.test.internal/index.php?m=bug&f=view&bugID=202"


def test_every_bug_carries_jump_url(app_client, admin_headers, fake_zentao):
    """row46 核心要求：每条缺陷都必须带 zentaoUrl，前端才能点击跳转。"""
    resp = app_client.get("/api/v1/zentao/overview", headers=admin_headers)
    data = resp.json()["data"]
    assert data["connected"] is True
    assert len(data["bugs"]) == 4
    for bug in data["bugs"]:
        assert bug["zentaoUrl"].startswith("http://zentao.test.internal/index.php?m=bug&f=view&bugID=")
        assert bug["id"] in bug["zentaoUrl"]


# ---------------- 概览统计 ----------------

def test_overview_totals(app_client, admin_headers, fake_zentao):
    """概览：总数、未关闭数、按状态/严重级别/指派人聚合。"""
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]

    assert data["total"] == 4
    # active 两条 → 未关闭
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


def test_overview_sorted_by_count(app_client, admin_headers, fake_zentao):
    """聚合结果按数量倒序，方便前端直接渲染。"""
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    counts = [x["count"] for x in data["byStatus"]]
    assert counts == sorted(counts, reverse=True)


def test_overview_has_no_body_text(app_client, admin_headers, fake_zentao):
    """只展示概览：响应里不含缺陷正文/步骤等大字段。"""
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    for bug in data["bugs"]:
        for forbidden in ("steps", "detail", "content", "body", "comment"):
            assert forbidden not in bug, f"概览不应包含 {forbidden}"


def test_overview_when_disconnected(app_client, admin_headers, monkeypatch):
    """连不上时返回空概览 + 错误，不伪造数据。"""
    _patch(monkeypatch, FakeZentao(login_ok=False))
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    assert data["connected"] is False
    assert data["total"] == 0
    assert data["bugs"] == []
    assert "HTTP 401" in data["error"]


def test_overview_auto_picks_first_product(app_client, admin_headers, fake_zentao):
    """不传 productId 时自动取第一个产品。"""
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    assert data["connected"] is True
    assert data["product"] == "1"


def test_overview_uses_configured_product(app_client, admin_headers, fake_zentao, monkeypatch):
    """配了 ZENTAO_PRODUCT 时直接用它。"""
    monkeypatch.setenv("ZENTAO_PRODUCT", "7")
    data = app_client.get("/api/v1/zentao/overview", headers=admin_headers).json()["data"]
    assert data["product"] == "7"


# ---------------- 列表与同步 ----------------

def test_bugs_endpoint(app_client, admin_headers, fake_zentao):
    resp = app_client.get("/api/v1/zentao/bugs", headers=admin_headers)
    bugs = resp.json()["data"]
    assert isinstance(bugs, list)
    assert len(bugs) == 4
    assert all("zentaoUrl" in b for b in bugs)


def test_bugs_endpoint_reports_error(app_client, admin_headers, monkeypatch):
    """拉取失败时返回空列表 + error，不是 500。"""
    _patch(monkeypatch, FakeZentao(login_ok=False))
    data = app_client.get("/api/v1/zentao/bugs", headers=admin_headers).json()["data"]
    assert data["bugs"] == []
    assert "HTTP 401" in data["error"]


def test_sync_writes_overview_into_store(app_client, admin_headers, fake_zentao):
    """同步把概览写进 defects 集合，带 zentaoUrl 和 readonly 标记。"""
    from app.store import store

    for d in store.all("defects"):
        if str(d.get("id", "")).startswith("zentao:"):
            store.delete("defects", str(d["id"]))

    resp = app_client.post("/api/v1/zentao/sync", headers=admin_headers, json={"productId": ""})
    assert resp.status_code == 200, resp.text
    result = resp.json()["data"]
    assert result["synced"] == 4
    assert result["error"] == ""

    doc = store.get("defects", "zentao:101")
    assert doc is not None
    assert doc["source"] == "禅道"
    assert doc["readonly"] is True
    assert doc["zentaoId"] == "101"
    assert "bugID=101" in doc["zentaoUrl"]
    assert doc["title"] == "登录超时未提示"
    assert doc["projectId"] == "ecommerce"


def test_sync_does_not_copy_body(app_client, admin_headers, fake_zentao):
    """同步只存概览字段，不落正文。"""
    from app.store import store

    app_client.post("/api/v1/zentao/sync", headers=admin_headers, json={"productId": ""})
    doc = store.get("defects", "zentao:101")
    for forbidden in ("steps", "detail", "content", "body"):
        assert forbidden not in doc


def test_sync_reports_failure(app_client, admin_headers, monkeypatch):
    """连不上时 synced=0 + error。"""
    _patch(monkeypatch, FakeZentao(login_ok=False))
    result = app_client.post("/api/v1/zentao/sync", headers=admin_headers,
                             json={"productId": ""}).json()["data"]
    assert result["synced"] == 0
    assert "HTTP 401" in result["error"]


# ---------------- 权限 ----------------

def test_zentao_endpoints_require_login(app_client):
    assert app_client.get("/api/v1/zentao/status").status_code == 401
    assert app_client.get("/api/v1/zentao/overview").status_code == 401
    assert app_client.get("/api/v1/zentao/bugs").status_code == 401
