"""登录态持久化：refresh token 轮换的并发宽限。

回归背景：React StrictMode 下 AuthProvider 的 effect 会跑两遍，
两个并发 /auth/refresh 抢同一个 cookie。严格轮换让后到的请求 401 并踢人下线，
表现为「整页刷新后 admin 页被重定向到工作台」。
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest


def _login(client, email: str = "zhangwei@corp.com", password: str = "Admin@12345"):
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _cookie_token(client) -> str:
    token = client.cookies.get("ast_refresh")
    assert token, "登录后应下发 ast_refresh cookie"
    return token


def test_refresh_rotates_token(app_client) -> None:
    """正常单次刷新：换发新 refresh cookie 与 access token。"""
    _login(app_client)
    old = _cookie_token(app_client)

    resp = app_client.post("/api/v1/auth/refresh")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["accessToken"]
    assert data["user"]["role"] == "管理员"

    new = _cookie_token(app_client)
    assert new != old, "刷新后应轮换 refresh token"


def test_concurrent_refresh_does_not_logout(app_client) -> None:
    """并发刷新（StrictMode 双跑）：第二次用旧 token 也要能拿到 access token，不能 401。"""
    _login(app_client)
    old_token = _cookie_token(app_client)

    first = app_client.post("/api/v1/auth/refresh")
    assert first.status_code == 200, first.text

    # 模拟第二个并发请求仍携带旧 cookie
    second = app_client.post("/api/v1/auth/refresh", cookies={"ast_refresh": old_token})
    assert second.status_code == 200, f"并发刷新不应被踢：{second.text}"
    assert second.json()["data"]["accessToken"]
    assert second.json()["data"]["user"]["id"] == "U-001"


def test_stale_token_outside_grace_is_rejected(app_client) -> None:
    """超出宽限窗口的旧 token 仍然拒绝，安全语义不被削弱。"""
    from app.auth import REFRESH_GRACE_SECONDS
    from app.db import SessionLocal
    from app.models import RefreshToken
    from app.auth import hash_token
    from sqlalchemy import select

    _login(app_client)
    old_token = _cookie_token(app_client)
    assert app_client.post("/api/v1/auth/refresh").status_code == 200

    # 把新签发的那个 token 的创建时间挪到宽限窗口之外
    with SessionLocal() as db:
        rows = db.scalars(
            select(RefreshToken).where(
                RefreshToken.token_hash != hash_token(old_token),
                RefreshToken.revoked.is_(False),
            )
        ).all()
        for row in rows:
            row.created_at = datetime.now(UTC) - timedelta(seconds=REFRESH_GRACE_SECONDS + 120)
        db.commit()

    resp = app_client.post("/api/v1/auth/refresh", cookies={"ast_refresh": old_token})
    assert resp.status_code == 401, "宽限窗口外必须拒绝，否则 token 可被无限复用"


def test_refresh_without_cookie_is_401(app_client) -> None:
    resp = app_client.post("/api/v1/auth/refresh", cookies={"ast_refresh": ""})
    assert resp.status_code == 401


def test_access_token_from_refresh_is_usable(app_client) -> None:
    """并发补发的 access token 必须能正常调用受保护接口。"""
    _login(app_client)
    old_token = _cookie_token(app_client)
    app_client.post("/api/v1/auth/refresh")
    second = app_client.post("/api/v1/auth/refresh", cookies={"ast_refresh": old_token})
    access = second.json()["data"]["accessToken"]

    payload = jwt.decode(access, options={"verify_signature": False})
    assert payload["type"] == "access"
    assert payload["sub"] == "U-001"

    resp = app_client.get("/api/v1/profile", headers={"Authorization": f"Bearer {access}"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["email"] == "zhangwei@corp.com"


def test_revoked_token_of_other_user_is_rejected(app_client) -> None:
    """宽限补发只对同用户生效，不能跨用户串号。"""
    from app.db import SessionLocal
    from app.models import RefreshToken
    from app.auth import hash_token
    from sqlalchemy import select

    _login(app_client)
    old_token = _cookie_token(app_client)
    app_client.post("/api/v1/auth/refresh")

    # 把该用户所有活跃 token 都改到别的用户名下，模拟异常态
    with SessionLocal() as db:
        rows = db.scalars(
            select(RefreshToken).where(RefreshToken.token_hash != hash_token(old_token))
        ).all()
        for row in rows:
            row.user_id = "U-002"
        db.commit()

    resp = app_client.post("/api/v1/auth/refresh", cookies={"ast_refresh": old_token})
    assert resp.status_code == 401
