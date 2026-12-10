"""质量门禁（批次 4）：API Key 只读鉴权 + 门禁只读接口。"""
from __future__ import annotations


def _create_key(app_client, admin_headers, name="CI 门禁") -> str:
    resp = app_client.post("/api/v1/profile/keys", headers=admin_headers, json={"name": name})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["secret"]


def test_apikey_auth_and_gate(app_client, admin_headers) -> None:
    secret = _create_key(app_client, admin_headers)
    resp = app_client.get("/api/v1/quality-gate", headers={"X-Api-Key": secret, "X-Project-Id": "ecommerce"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["projectId"] == "ecommerce"
    assert "openDefects" in data and "openP0P1" in data
    assert "线索" in data["disclaimer"]  # 口径：只作线索不阻断


def test_apikey_revoked_or_fake_rejected(app_client, admin_headers) -> None:
    secret = _create_key(app_client, admin_headers, name="待停用")
    keys = app_client.get("/api/v1/profile/keys", headers=admin_headers).json()["data"]
    key_id = next(k["id"] for k in keys if k.get("prefix") == secret[:13])
    app_client.post(f"/api/v1/profile/keys/{key_id}/revoke", headers=admin_headers)
    resp = app_client.get("/api/v1/quality-gate", headers={"X-Api-Key": secret, "X-Project-Id": "ecommerce"})
    assert resp.status_code == 401
    resp2 = app_client.get("/api/v1/quality-gate", headers={"X-Api-Key": "ast_live_fake_fake_fake", "X-Project-Id": "ecommerce"})
    assert resp2.status_code == 401


def test_apikey_write_forbidden(app_client, admin_headers) -> None:
    secret = _create_key(app_client, admin_headers, name="只读验证")
    resp = app_client.post("/api/v1/tasks", headers={"X-Api-Key": secret, "X-Project-Id": "ecommerce"},
                           json={"name": "x", "type": "生成"})
    assert resp.status_code == 403


def test_gate_jwt_still_works(app_client, admin_headers) -> None:
    resp = app_client.get("/api/v1/quality-gate", headers={**admin_headers, "X-Project-Id": "ecommerce"})
    assert resp.status_code == 200, resp.text
