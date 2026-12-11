"""文炫 17 项 · row05 多模型配置：内置供应商幂等补齐 + 真实连接探测。

对应 Excel「支持 DeepSeek、通义千问、硅基流动及其他模型配置 / 支持连接测试」。
核心断言：连接测试必须是真实 HTTP 探测，不许按供应商名字硬编码返回「正常」。
"""
from __future__ import annotations

import json
import urllib.error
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
    def __init__(self, status: int = 200, body: bytes = b'{"data":[]}'):
        self.status = status
        self._body = body

    def read(self, _n: int = -1) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, *a) -> bool:
        return False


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


def test_probe_without_key_reports_not_configured(app_client, admin_headers) -> None:
    """没填真实 key 时如实报「未配置密钥」，不能伪装成正常。"""
    from app.store import store

    provider = store.get("providers", "MP-5") or {}
    provider["apiKey"] = ""
    store.put("providers", "MP-5", provider)

    resp = app_client.post("/api/v1/admin/providers/MP-5/test", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-5")
    assert item["status"] == "未配置密钥"
    assert item["latencyMs"] == 0
    assert "尚未填写真实 API Key" in item["lastTestDetail"]


def test_masked_key_counts_as_unconfigured(app_client, admin_headers) -> None:
    """种子里的掩码 key（sk-****a3f2）不能被当成真实 key 去探测。"""
    from app.store import store

    provider = store.get("providers", "MP-1") or {}
    assert "****" in provider.get("apiKey", ""), "种子数据应保留掩码 key 形态"
    resp = app_client.post("/api/v1/admin/providers/MP-1/test", headers=admin_headers)
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-1")
    assert item["status"] == "未配置密钥"
    assert item["latencyMs"] == 0


def test_probe_missing_base_url(app_client, admin_headers) -> None:
    """缺 Base URL 时给出明确原因，而不是抛 500。"""
    from app.store import store

    provider = store.get("providers", "MP-3") or {}
    provider["baseUrl"] = ""
    provider["apiKey"] = "sk-real-looking-key-0123456789"
    store.put("providers", "MP-3", provider)

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")
    assert item["status"] == "异常"
    assert item["lastTestDetail"] == "未配置 Base URL"


def test_probe_real_http_success(app_client, admin_headers, monkeypatch) -> None:
    """配了真实 key 时打 GET {baseUrl}/models，200 记「正常」+ 延迟 + 真实字节数。"""
    from app.store import store

    provider = store.get("providers", "MP-3") or {}
    provider["baseUrl"] = "https://api.deepseek.com"
    provider["apiKey"] = "sk-live-0123456789abcdef"
    store.put("providers", "MP-3", provider)

    calls: list[dict] = []

    def fake_urlopen(req, timeout=None):  # noqa: ANN001
        calls.append({"url": req.full_url, "method": req.get_method(),
                      "auth": req.get_header("Authorization"), "timeout": timeout})
        return _FakeResp(200, json.dumps({"data": [{"id": "deepseek-chat"}]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")

    assert calls, "必须发出真实 HTTP 请求"
    assert calls[0]["url"] == "https://api.deepseek.com/models"
    assert calls[0]["method"] == "GET"
    assert calls[0]["auth"] == "Bearer sk-live-0123456789abcdef"
    assert item["status"] == "正常"
    assert item["lastTestDetail"].startswith("HTTP 200")
    assert "bytes" in item["lastTestDetail"]
    # lastTestAt 必须是可解析的 ISO 时间
    assert datetime.fromisoformat(item["lastTestAt"]) is not None


def test_probe_http_error_is_recorded_with_code(app_client, admin_headers, monkeypatch) -> None:
    """上游 401/500 要如实落到 lastTestDetail，不能笼统写「异常」。"""
    from app.store import store

    provider = store.get("providers", "MP-3") or {}
    provider["baseUrl"] = "https://api.deepseek.com"
    provider["apiKey"] = "sk-bad-key-000000000000"
    store.put("providers", "MP-3", provider)

    def fake_urlopen(req, timeout=None):  # noqa: ANN001
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")
    assert item["status"] == "异常"
    assert "HTTP 401" in item["lastTestDetail"]


def test_probe_network_error_names_exception(app_client, admin_headers, monkeypatch) -> None:
    """连不上时把异常类型写进 detail，方便判断是 DNS 还是超时。"""
    from app.store import store

    provider = store.get("providers", "MP-3") or {}
    provider["baseUrl"] = "https://api.deepseek.com"
    provider["apiKey"] = "sk-live-0123456789abcdef"
    store.put("providers", "MP-3", provider)

    def fake_urlopen(req, timeout=None):  # noqa: ANN001
        raise TimeoutError("timed out")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    resp = app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)
    item = next(i for i in resp.json()["data"] if i["id"] == "MP-3")
    assert item["status"] == "异常"
    assert "TimeoutError" in item["lastTestDetail"]


def test_provider_crud_roundtrip(app_client, admin_headers) -> None:
    """新增自定义供应商（如本地 Ollama）→ 改 Base URL → 出现在列表里。"""
    created = app_client.post("/api/v1/admin/providers", headers=admin_headers, json={
        "name": "本地 Ollama", "models": "qwen2.5:14b",
        "apiKey": "ollama", "baseUrl": "http://127.0.0.1:11434/v1",
    })
    assert created.status_code == 200, created.text
    provider = created.json()["data"]
    assert provider["status"] == "未检测"
    assert provider["id"].startswith("MP-")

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
    """种子里的「正常 320ms / 异常」都是演示数字，没探测过就不许显示成真状态。"""
    from app.store import store

    # 造一个带假状态、没有 lastTestAt 的供应商
    store.put("providers", "MP-FAKE-PROBE", {
        "id": "MP-FAKE-PROBE", "name": "假状态供应商", "models": "x",
        "apiKey": "sk-****abcd", "baseUrl": "https://example.com/v1",
        "status": "正常", "latencyMs": 320,
    })

    items = app_client.get("/api/v1/admin/providers", headers=admin_headers).json()["data"]
    fake = next(i for i in items if i["id"] == "MP-FAKE-PROBE")
    assert fake["status"] == "未配置密钥", "没探测过 + 掩码 key 应归为未配置密钥"
    assert fake["latencyMs"] == 0, "假延迟必须清零"


def test_tested_provider_keeps_real_status(app_client, admin_headers, monkeypatch) -> None:
    """真实探测过的供应商保留真实结果，不被归一化覆盖。"""
    from app.store import store

    provider = store.get("providers", "MP-3") or {}
    provider["baseUrl"] = "https://api.deepseek.com"
    provider["apiKey"] = "sk-live-0123456789abcdef"
    store.put("providers", "MP-3", provider)

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=None: _FakeResp(200, b'{"data":[]}'))
    app_client.post("/api/v1/admin/providers/MP-3/test", headers=admin_headers)

    items = app_client.get("/api/v1/admin/providers", headers=admin_headers).json()["data"]
    item = next(i for i in items if i["id"] == "MP-3")
    assert item["status"] == "正常"
    assert item["lastTestAt"], "真实探测应留下时间戳"


def test_health_check_no_longer_crashes(app_client, admin_headers) -> None:
    """回归：改版曾丢失 import random，导致 /admin/health/check 直接 500。"""
    resp = app_client.post("/api/v1/admin/health/check", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]
    assert isinstance(items, list) and items
    llm = next((i for i in items if i.get("name") == "LLM 网关"), None)
    if llm:
        assert llm["metric"].endswith("ms")
