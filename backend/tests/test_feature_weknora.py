"""文炫 17 项 · row06 AI 智能浏览器模式（WeKnora 结合）：连接探测 / 检索 / 同步 / 回退。

对应 Excel「仍然基于 PO 模式生成测试用例，或者让 AI / 基于 Browser-use / 将 weknora 结合到现在的项目中」。
断言重点：真连 WeKnora REST；未配置 embedding 时落本地词面召回而不是空结果；同步把正文与切片写进 kbDocs/kbChunks。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse

import pytest

from app import weknora


class _Resp:
    def __init__(self, payload: dict | list, status: int = 200):
        self.status = status
        self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self, _n: int = -1) -> bytes:
        return self._raw

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *a) -> bool:
        return False


class FakeWeKnora:
    """按 WeKnora v0.9.x 真实响应形状搭的假服务端。"""

    def __init__(self, *, token: str = "wk-token-abc", kbs: list | None = None,
                 docs: dict[str, list] | None = None, bodies: dict[str, str] | None = None,
                 hits: list | None = None, login_ok: bool = True):
        self.token = token
        self.login_ok = login_ok
        self.kbs = kbs if kbs is not None else [
            {"id": "kb-0001-uuid", "name": "TestHub 知识库", "type": "document"},
        ]
        self.docs = docs if docs is not None else {
            "kb-0001-uuid": [
                {"id": "doc-a", "title": "缺陷规范.md", "parse_status": "completed"},
                {"id": "doc-b", "title": "用例规范.md", "parse_status": "completed"},
            ],
        }
        self.bodies = bodies if bodies is not None else {
            "doc-a": "缺陷严重级别分为致命、严重、一般、轻微四级。",
            "doc-b": "用例必须包含前置条件、操作步骤和预期结果。\n\n评审通过后方可执行。",
        }
        self.hits = hits
        self.calls: list[dict] = []

    def __call__(self, req, timeout=None):  # noqa: ANN001
        url = req.full_url
        path = urllib.parse.urlparse(url).path
        method = req.get_method()
        self.calls.append({"url": url, "path": path, "method": method,
                           "auth": req.get_header("Authorization"), "timeout": timeout})

        if path == "/api/v1/auth/login":
            if not self.login_ok:
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
            return _Resp({"token": self.token})
        if req.get_header("Authorization") != f"Bearer {self.token}":
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)

        if path == "/api/v1/knowledge-bases":
            return _Resp({"data": {"items": self.kbs, "total": len(self.kbs)}})
        if path.startswith("/api/v1/knowledge-bases/") and path.endswith("/knowledge"):
            kb = urllib.parse.unquote(path.split("/")[4])
            return _Resp({"data": {"items": self.docs.get(kb, [])}})
        if path.startswith("/api/v1/knowledge/"):
            doc_id = urllib.parse.unquote(path.split("/")[4])
            return _Resp({"data": {"title": doc_id, "markdown_content": self.bodies.get(doc_id, ""),
                                   "parse_status": "completed"}})
        if path == "/api/v1/knowledge-search":
            body = json.loads(req.data.decode("utf-8")) if req.data else {}
            self.calls[-1]["body"] = body
            if self.hits is None:
                return _Resp({"data": {"items": []}})
            return _Resp({"data": {"items": self.hits}})
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)


class _FakeOpener:
    """weknora._request 用 build_opener(ProxyHandler({})).open()，不是 urlopen。"""

    def __init__(self, fake: "FakeWeKnora"):
        self._fake = fake

    def open(self, req, timeout=None):  # noqa: ANN001
        return self._fake(req, timeout)


def _patch_weknora_transport(monkeypatch, fake: "FakeWeKnora") -> "FakeWeKnora":
    monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _FakeOpener(fake))
    monkeypatch.setenv("WEKNORA_BASE_URL", "http://weknora.test.internal")
    monkeypatch.setenv("WEKNORA_EMAIL", "weknora-test@example.com")
    monkeypatch.setenv("WEKNORA_PASSWORD", "test-password-not-real")
    monkeypatch.setenv("WEKNORA_API_KEY", "")
    return fake


@pytest.fixture
def fake_weknora(monkeypatch):
    """把 urllib 的 opener 换成本地假 WeKnora，并清空缓存文档。"""
    from app.store import store

    for doc in store.all("kbDocs"):
        if doc.get("source") == "weknora":
            store.delete("kbDocs", str(doc["id"]))
    for chunk in store.all("kbChunks"):
        if str(chunk.get("docId", "")).startswith("weknora:"):
            store.delete("kbChunks", str(chunk["id"]))

    return _patch_weknora_transport(monkeypatch, FakeWeKnora())


def test_status_connects_and_lists_knowledge_bases(app_client, admin_headers, fake_weknora) -> None:
    """连接探测走真实 REST：登录 → 列知识库 → 返回延迟与库列表。"""
    resp = app_client.get("/api/v1/weknora/status", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["connected"] is True
    assert data["baseUrl"] == "http://weknora.test.internal"
    assert data["latencyMs"] >= 0
    assert data["error"] == ""
    assert [k["name"] for k in data["knowledgeBases"]] == ["TestHub 知识库"]
    assert data["knowledgeBases"][0]["id"] == "kb-0001-uuid"

    paths = [c["path"] for c in fake_weknora.calls]
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/knowledge-bases" in paths
    login = next(c for c in fake_weknora.calls if c["path"] == "/api/v1/auth/login")
    assert login["method"] == "POST"


def test_status_bypasses_system_proxy(fake_weknora) -> None:
    """内网服务必须显式绕过系统代理（HANDOFF 坑 6），否则 502 误判。"""
    import inspect

    src = inspect.getsource(weknora._request)
    assert "ProxyHandler({})" in src, "请求必须显式绕过系统代理"


def test_status_reports_login_failure(app_client, admin_headers, monkeypatch) -> None:
    """登录失败要如实报 connected=false + 具体原因，不能抛 500。"""
    _patch_weknora_transport(monkeypatch, FakeWeKnora(login_ok=False))
    monkeypatch.setenv("WEKNORA_PASSWORD", "wrong-password")
    monkeypatch.setenv("WEKNORA_API_KEY", "")

    resp = app_client.get("/api/v1/weknora/status", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["connected"] is False
    assert data["knowledgeBases"] == []
    assert "HTTP 401" in data["error"]


def test_api_key_short_circuits_login(monkeypatch) -> None:
    """配了 WEKNORA_API_KEY 时直接用，不再走账号登录。"""
    fake = _patch_weknora_transport(monkeypatch, FakeWeKnora(token="wk-api-key-direct"))
    monkeypatch.setenv("WEKNORA_API_KEY", "wk-api-key-direct")
    monkeypatch.setenv("WEKNORA_PASSWORD", "")

    st = weknora.status()
    assert st["connected"] is True
    assert not any(c["path"] == "/api/v1/auth/login" for c in fake.calls)


def test_search_hits_real_weknora(app_client, admin_headers, fake_weknora) -> None:
    """WeKnora 有命中时直接返回其正文与 score，source 标记 weknora。"""
    fake_weknora.hits = [
        {"title": "缺陷规范.md", "content": "缺陷严重级别分为致命、严重、一般、轻微四级。", "score": 0.87},
        {"title": "用例规范.md", "content": "用例必须包含前置条件、操作步骤和预期结果。", "score": 0.61},
    ]

    resp = app_client.post("/api/v1/weknora/search", headers=admin_headers,
                           json={"query": "缺陷严重级别", "topK": 5})
    assert resp.status_code == 200, resp.text
    hits = resp.json()["data"]
    assert len(hits) == 2
    assert hits[0]["source"] == "weknora"
    assert "致命" in hits[0]["content"]
    assert hits[0]["score"] == 0.87

    search_call = next(c for c in fake_weknora.calls if c["path"] == "/api/v1/knowledge-search")
    assert search_call["method"] == "POST"
    # HANDOFF 坑 8：知识搜索必须带 knowledge_base_id，否则 400
    assert search_call["body"]["knowledge_base_id"] == "kb-0001-uuid"
    assert search_call["body"]["query"] == "缺陷严重级别"


def test_search_auto_picks_first_kb_when_not_given(fake_weknora) -> None:
    """不传 kbId 时自动取第一个知识库，避免 400 At least one knowledge_base_id。"""
    fake_weknora.hits = [{"title": "t", "content": "c", "score": 1}]
    weknora.search("缺陷", 5)
    call = next(c for c in fake_weknora.calls if c["path"] == "/api/v1/knowledge-search")
    assert call["body"]["knowledge_base_id"] == "kb-0001-uuid"


def test_search_falls_back_to_local_when_no_embedding(app_client, admin_headers, fake_weknora) -> None:
    """WeKnora 未配 embedding → 检索为空 → 落本地已同步文档的词面召回（HANDOFF 4.1）。"""
    from app.store import store

    store.put("kbDocs", "weknora:doc-a", {
        "id": "weknora:doc-a", "title": "[TestHub 知识库] 缺陷规范.md",
        "content": "缺陷严重级别分为致命、严重、一般、轻微四级。",
        "source": "weknora", "sourceId": "doc-a", "kbId": "kb-0001-uuid",
        "projectId": "", "parseStatus": "completed",
    })

    fake_weknora.hits = None  # 服务端返回空结果
    resp = app_client.post("/api/v1/weknora/search", headers=admin_headers,
                           json={"query": "缺陷严重级别", "topK": 5})
    hits = resp.json()["data"]
    assert hits, "空向量结果时必须回退本地召回"
    assert hits[0]["source"] == "weknora-cached"
    assert "致命" in hits[0]["content"]
    assert hits[0]["score"] > 0


def test_search_falls_back_when_service_down(monkeypatch) -> None:
    """WeKnora 整站连不上时同样回退本地，不把异常抛给前端。"""
    from app.store import store

    store.put("kbDocs", "weknora:doc-x", {
        "id": "weknora:doc-x", "title": "[KB] 性能规范.md",
        "content": "压测节点至少 2 台，单节点并发不超过 500。",
        "source": "weknora", "sourceId": "doc-x", "kbId": "kb-1",
    })

    def boom(req, timeout=None):  # noqa: ANN001
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _FakeOpener(_Boom(boom)))
    monkeypatch.setenv("WEKNORA_API_KEY", "")
    monkeypatch.setenv("WEKNORA_PASSWORD", "test-password-not-real")
    hits = weknora.search("压测节点", 3)
    assert hits and hits[0]["source"] == "weknora-cached"


class _Boom:
    def __init__(self, fn):
        self._fn = fn

    def __call__(self, req, timeout=None):  # noqa: ANN001
        return self._fn(req, timeout)


def test_local_fallback_scores_bigrams(monkeypatch) -> None:
    """二元组计分：整词命中 +10，避免单字误命中把无关文档排到前面。"""
    from app.store import store

    for doc in store.all("kbDocs"):
        if doc.get("source") == "weknora":
            store.delete("kbDocs", str(doc["id"]))

    for i, text in enumerate([
        "缺陷严重级别分为致命、严重、一般、轻微。",
        "订单超时后自动关闭。",
    ]):
        store.put("kbDocs", f"weknora:score-{i}", {
            "id": f"weknora:score-{i}", "title": f"doc{i}",
            "content": text, "source": "weknora",
        })

    out = weknora._local_fallback("缺陷严重级别", 5)
    assert out[0]["title"] == "doc0"
    assert out[0]["score"] > (out[1]["score"] if len(out) > 1 else 0)


def test_sync_writes_docs_and_chunks(app_client, admin_headers, fake_weknora) -> None:
    """同步把正文写进 kbDocs、按空行切片写进 kbChunks，并带上 projectId。"""
    from app.store import store

    resp = app_client.post("/api/v1/weknora/sync", headers=admin_headers,
                           json={"kbId": "", "projectId": "ecommerce"})
    assert resp.status_code == 200, resp.text
    result = resp.json()["data"]
    assert result["knowledgeBases"] == 1
    assert result["docs"] == 2
    assert result["chunks"] >= 3, "doc-b 有两段，doc-a 一段，合计至少 3"

    doc = store.get("kbDocs", "weknora:doc-a")
    assert doc is not None
    assert doc["source"] == "weknora"
    assert doc["projectId"] == "ecommerce"
    assert doc["title"] == "[TestHub 知识库] 缺陷规范.md"
    assert "致命" in doc["content"]

    chunks = [c for c in store.all("kbChunks") if str(c.get("docId", "")).startswith("weknora:")]
    assert chunks
    assert all(c.get("projectId") == "ecommerce" for c in chunks)
    assert any("评审通过后方可执行" in c["content"] for c in chunks)


def test_sync_single_kb_filter(app_client, admin_headers, fake_weknora) -> None:
    """指定 kbId 时只同步那一个库。"""
    fake_weknora.kbs = [
        {"id": "kb-0001-uuid", "name": "TestHub 知识库", "type": "document"},
        {"id": "kb-0002-uuid", "name": "另一个库", "type": "document"},
    ]
    fake_weknora.docs = {
        "kb-0001-uuid": [{"id": "doc-a", "title": "A.md", "parse_status": "completed"}],
        "kb-0002-uuid": [{"id": "doc-z", "title": "Z.md", "parse_status": "completed"}],
    }
    fake_weknora.bodies = {"doc-a": "A 正文", "doc-z": "Z 正文"}

    resp = app_client.post("/api/v1/weknora/sync", headers=admin_headers,
                           json={"kbId": "kb-0002-uuid", "projectId": "ecommerce"})
    result = resp.json()["data"]
    assert result["knowledgeBases"] == 1
    assert result["docs"] == 1

    from app.store import store

    assert store.get("kbDocs", "weknora:doc-z") is not None
    assert store.get("kbDocs", "weknora:doc-a") is None


def test_sync_skips_empty_body(fake_weknora) -> None:
    """解析失败/正文为空的文档跳过，不写空壳记录。"""
    fake_weknora.bodies = {"doc-a": "", "doc-b": "有用正文"}
    result = weknora.sync_into_platform("", "ecommerce")
    assert result["docs"] == 1

    from app.store import store

    assert store.get("kbDocs", "weknora:doc-a") is None
    assert store.get("kbDocs", "weknora:doc-b") is not None


def test_document_endpoint_is_not_nested(app_client, admin_headers, fake_weknora) -> None:
    """HANDOFF 坑 9：详情端点是 /api/v1/knowledge/{id}，嵌套路径会 404。"""
    weknora.fetch_document("doc-a")
    paths = [c["path"] for c in fake_weknora.calls]
    assert "/api/v1/knowledge/doc-a" in paths
    assert not any(p.count("/knowledge-bases/") and p.endswith("/doc-a") for p in paths)


def test_knowledge_bases_endpoint(app_client, admin_headers, fake_weknora) -> None:
    """前端知识源下拉读 /weknora/knowledge-bases，形状为数组。"""
    resp = app_client.get("/api/v1/weknora/knowledge-bases", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]
    assert isinstance(items, list) and items[0]["id"] == "kb-0001-uuid"


def test_weknora_requires_login(app_client) -> None:
    """未登录不暴露内网知识源地址。"""
    assert app_client.get("/api/v1/weknora/status").status_code == 401
