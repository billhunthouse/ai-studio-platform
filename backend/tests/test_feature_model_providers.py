"""文炫 24 项 · row05 多模型配置：内置供应商幂等补齐 + 真实连接探测。

对应 Excel「支持 DeepSeek、通义千问、硅基流动及其他模型配置 / 支持连接测试」。
核心断言：连接测试必须是真实 HTTP 探测，不许按供应商名字硬编码返回「正常」。

合并 main 后的口径变化（本文件已对齐）：
- 探测实现从自建 urllib 改为 ``app/provider_health.py`` 的 ``probe``，
  底层走 ``net_policy.checked_get``（httpx），所以 mock 打在 httpx.get 上；
- 结果字段从 ``lastTestDetail`` 改为 ``httpStatus`` + ``lastError``；
- apiKey 改存 ``credentials``（加密），对外只给 ``hasApiKey`` 布尔；
- 「没探测过就归零」由 ``public_provider`` 依据 ``checkedAt`` 判定。
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.routers.admin import BUILTIN_PROVIDERS


def _headers_for(user_id: str, role: str = "开发者") -> dict[str, str]:
    """直接签一个 access token，绕开只有管理员有密码的种子数据限制。"""
    from app.config import settings

    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": user_id, "role": role, "type": "access", "iat": now,
         "exp": now + timedelta(minutes=10)},
        settings.app_secret, algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}", "X-Project-Id": "ecommerce"}


class _FakeResp:
    """模拟 httpx.Response 的最小面：status_code / json() / headers。"""

    def __init__(self, status: int = 200, payload: dict | None = None,
                 headers: dict | None = None):
        self.status_code = status
        self._payload = payload if payload is not None else {"data": []}
        self.headers = headers or {}

    def json(self) -> dict:
        return self._payload


def _set_credentials(provider_id: str, api_key: str, base_url: str = "") -> dict:
    """按 main 的口径写入供应商：apiKey 走 credentials 加密，baseUrl 明文。"""
    from app.crypto import encrypt_json
    from app.store import store

    provider = store.get("providers", provider_id) or {}
    if base_url:
        provider["baseUrl"] = base_url
    provider["credentials"] = encrypt_json({"apiKey": api_key})
    provider["apiKey"] = ""  # main 的 public_provider 会强制清空
    store.put("providers", provider_id, provider)
    return provider


def _patch_get(monkeypatch, handler) -> list[dict]:
    """把 provider_health 依赖的 net_policy.checked_get 换成 handler，返回调用记录。

    注意：``provider_health`` 里是 ``from .net_policy import checked_get``（模块级名字绑定），
    所以要 patch ``app.provider_health.checked_get``，而不是 httpx.get。
    """
    calls: list[dict] = []

    def fake_checked_get(url, **kwargs):  # noqa: ANN001
        calls.append({"url": url, "kwargs": kwargs})
        return handler(url, kwargs)

    monkeypatch.setattr("app.provider_health.checked_get", fake_checked_get)
    return calls


def test_builtin_providers_cover_qwen_and_siliconflow(app_client, admin_headers) -> None:
    """平台必须内置通义千问与硅基流动，且 id/名称/Base URL 与需求一致。"""
    resp = app_client.get("/api/v1/admin/providers", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]
    by_name = {i["name"]: i for i in items}
    assert "通义千问" in by_name and "硅基流动" in by_name
    assert by_name["通义千问"]["baseUrl"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert by_name["硅基流动"]["baseUrl"] == "https://api.siliconflow.cn/v1"
    assert "qwen-plus" in by_name["通义千问"]["models"]
    # DeepSeek 走种子数据，四项需求里的三家都必须能列出
    assert "DeepSeek" in by_name


def test_builtin_providers_are_idempotent(app_client, admin_headers) -> None:
    """旧库升级时幂等补齐：删掉内置项后再次拉取会被补回，且不产生重复记录。"""
    from app.store import store

    store.delete("providers", "MP-6")
    assert store.get("providers", "MP-6") is None

    first = app_client.get("/api/v1/admin/providers", headers=admin_headers).json()["data"]
    second = app_client.get("/api/v1/admin/providers", headers=admin_headers).json()["data"]

    assert any(i["id"] == "MP-6" for i in first), "被删的内置供应商应自动补回"
    assert [i["id"] for i in first] == [i["id"] for i in second], "重复调用不应产生重复记录"
    ids = [i["id"] for i in second]
    assert len(ids) == len(set(ids))
    for item in BUILTIN_PROVIDERS:
        assert item["id"] in ids


def test_probe_without_key_reports_failure(app_client, admin_headers) -> None:
    """没填真实 key 时探测必须失败并给出原因，不能伪装成正常。"""
    from app.store import store

    provider = store.get("providers", "MP-5") or {}
    provider["credentials"] = {}
    provider["apiKey"] = ""
    store.put("providers", "MP-5", provider)

    resp = app_client.post("/api/v1/admin/providers/MP-5/test", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-5")
    assert item["status"] == "异常", "无 key 不能报正常"
    assert item["hasApiKey"] is False
    assert item["lastError"], "必须给出失败原因"


def test_masked_key_is_not_treated_as_real(app_client, admin_headers, monkeypatch) -> None:
    """种子里的掩码 key（sk-****a3f2）不能被当成真实 key 拿去探测成功。"""
    from app.store import store

    provider = store.get("providers", "MP-1") or {}
    # main 口径下 apiKey 对外为空；这里模拟「掩码字符串被误存成真实凭据」的历史数据
    from app.crypto import encrypt_json

    provider["credentials"] = encrypt_json({"apiKey": "sk-****a3f2"})
    store.put("providers", "MP-1", provider)

    _patch_get(monkeypatch, lambda url, kw: _FakeResp(401, {"error": "invalid key"}))
    resp = app_client.post("/api/v1/admin/providers/MP-1/test", headers=admin_headers)
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-1")
    assert item["status"] == "异常", "掩码 key 探测必须失败"
    assert "401" in (item["lastError"] or "")


def test_probe_missing_base_url(app_client, admin_headers) -> None:
    """缺 Base URL 时给出明确原因，而不是抛 500。"""
    from app.store import store

    provider = store.get("providers", "MP-3") or {}
    provider["baseUrl"] = ""
    store.put("providers", "MP-3", provider)
    _set_credentials("MP-3", "sk-real-looking-key-0123456789")

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")
    assert item["status"] == "异常"
    assert item["lastError"], "必须说明缺 Base URL"


def test_probe_real_http_success(app_client, admin_headers, monkeypatch) -> None:
    """配了真实 key 时打 GET {baseUrl}/models，200 且 data 是数组才记「正常」。"""
    _set_credentials("MP-3", "sk-live-0123456789abcdef", "https://api.deepseek.com")

    calls = _patch_get(monkeypatch, lambda url, kw: _FakeResp(
        200, {"data": [{"id": "deepseek-chat"}]}))

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")

    assert calls, "必须发出真实 HTTP 请求"
    assert calls[0]["url"] == "https://api.deepseek.com/models"
    assert calls[0]["kwargs"]["headers"]["Authorization"] == "Bearer sk-live-0123456789abcdef"
    assert item["status"] == "正常"
    assert item["httpStatus"] == 200
    assert item["lastError"] == ""
    assert item["latencyMs"] >= 0
    assert item["checkedAt"], "真实探测必须留下 checkedAt 时间戳"


def test_probe_http_error_is_recorded_with_code(app_client, admin_headers, monkeypatch) -> None:
    """上游 401/500 要如实落到 httpStatus 与 lastError。"""
    _set_credentials("MP-3", "sk-bad-key-000000000000", "https://api.deepseek.com")
    _patch_get(monkeypatch, lambda url, kw: _FakeResp(401, {"error": "Unauthorized"}))

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")
    assert item["status"] == "异常"
    assert item["httpStatus"] == 401
    assert "401" in (item["lastError"] or "")


def test_probe_non_catalog_response_is_rejected(app_client, admin_headers, monkeypatch) -> None:
    """200 但返回不是模型目录（无 data 数组）时不能算正常。"""
    _set_credentials("MP-3", "sk-live-0123456789abcdef", "https://api.deepseek.com")
    _patch_get(monkeypatch, lambda url, kw: _FakeResp(200, {"object": "list"}))

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")
    assert item["status"] == "异常"
    assert "模型目录" in (item["lastError"] or "")


def test_probe_network_error_names_exception(app_client, admin_headers, monkeypatch) -> None:
    """连不上时把异常类型写进 lastError，方便判断是 DNS 还是超时。"""
    _set_credentials("MP-3", "sk-live-0123456789abcdef", "https://api.deepseek.com")

    def boom(url, kw):  # noqa: ANN001
        raise TimeoutError("timed out")

    _patch_get(monkeypatch, boom)

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")
    assert item["status"] == "异常"
    assert "TimeoutError" in (item["lastError"] or "")


def test_provider_crud_roundtrip(app_client, admin_headers) -> None:
    """新增自定义供应商（如本地 Ollama）→ 改 models → 出现在列表里。"""
    created = app_client.post("/api/v1/admin/providers", headers=admin_headers, json={
        "name": "本地 Ollama", "models": "qwen2.5:14b",
        "apiKey": "ollama", "baseUrl": "http://127.0.0.1:11434/v1",
    })
    assert created.status_code == 200, created.text
    provider = created.json()["data"]
    assert provider["status"] == "未检测"
    assert provider["id"].startswith("MP-")
    assert provider["apiKey"] == "", "apiKey 不能明文回传"
    assert provider["hasApiKey"] is True

    updated = app_client.put(f"/api/v1/admin/providers/{provider['id']}", headers=admin_headers,
                             json={"models": "qwen2.5:14b,llama3.1:8b"})
    assert updated.status_code == 200, updated.text
    item = next(i for i in updated.json()["data"] if i["id"] == provider["id"])
    assert "llama3.1:8b" in item["models"]
    assert item["baseUrl"] == "http://127.0.0.1:11434/v1", "未传的字段不应被清空"


def test_providers_require_admin(app_client) -> None:
    """非管理员看不到全局模型配置。"""
    resp = app_client.get("/api/v1/admin/providers", headers=_headers_for("U-002"))
    assert resp.status_code == 403


def test_untested_providers_do_not_show_fake_status(app_client, admin_headers) -> None:
    """种子里的「正常 320ms / 异常」都是演示数字，没 checkedAt 就不许显示成真状态。"""
    from app.store import store

    store.put("providers", "MP-FAKE-PROBE", {
        "id": "MP-FAKE-PROBE", "name": "假状态供应商", "models": "x",
        "apiKey": "sk-****abcd", "baseUrl": "https://example.com/v1",
        "status": "正常", "latencyMs": 320,
    })

    items = app_client.get("/api/v1/admin/providers", headers=admin_headers).json()["data"]
    fake = next(i for i in items if i["id"] == "MP-FAKE-PROBE")
    assert fake["status"] == "未检测", "没探测过必须归为未检测"
    assert fake["latencyMs"] == 0, "假延迟必须清零"


def test_tested_provider_keeps_real_status(app_client, admin_headers, monkeypatch) -> None:
    """真实探测过的供应商保留真实结果，不被归一化覆盖。"""
    _set_credentials("MP-3", "sk-live-0123456789abcdef", "https://api.deepseek.com")
    _patch_get(monkeypatch, lambda url, kw: _FakeResp(200, {"data": []}))
    app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)

    items = app_client.get("/api/v1/admin/providers", headers=admin_headers).json()["data"]
    item = next(i for i in items if i["id"] == "MP-3")
    assert item["status"] == "正常"
    assert item["checkedAt"], "真实探测应留下时间戳"


def test_health_check_no_longer_crashes(app_client, admin_headers) -> None:
    """回归：改版曾丢失 import random，导致 /admin/health/check 直接 500。"""
    resp = app_client.post("/api/v1/admin/health/check", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]
    assert isinstance(items, list) and items
    llm = next((i for i in items if i.get("name") == "LLM 网关"), None)
    if llm:
        assert llm["metric"].endswith("ms")
