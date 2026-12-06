"""出站访问策略测试（2026-12-05 评审整改 Q-13 SSRF）。"""
from __future__ import annotations

import socket

import pytest
from fastapi import HTTPException

from app import net_policy


def test_literal_addresses_blocked_regardless_of_mode():
    net_policy.ensure_target_allowed("http://127.0.0.1:5173", allow_private=True)
    net_policy.ensure_target_allowed("https://quality.example.invalid", allow_private=True)
    for bad in ("http://169.254.169.254/latest/meta-data/", "http://[fe80::1]/",
                "http://0.0.0.0/", "http://224.0.0.1/", "http://240.0.0.1/"):
        with pytest.raises(HTTPException) as exc:
            net_policy.ensure_target_allowed(bad, allow_private=True)
        assert exc.value.status_code == 400
        assert "禁止访问" in exc.value.detail


def test_private_addresses_blocked_in_strict_mode():
    for bad in ("http://127.0.0.1:8000/docs", "http://10.0.0.5/", "http://192.168.1.1/", "http://[::1]/",
                "http://172.16.0.9/"):
        with pytest.raises(HTTPException) as exc:
            net_policy.ensure_target_allowed(bad, allow_private=False)
        assert exc.value.status_code == 400


def test_malformed_targets_rejected():
    for bad in ("ftp://example.com/x", "http://", "http://{{base}}/x", "example.com"):
        with pytest.raises(HTTPException):
            net_policy.ensure_target_allowed(bad)


def test_strict_mode_resolves_dns(monkeypatch):
    def private(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 0))]
    monkeypatch.setattr(net_policy.socket, "getaddrinfo", private)
    with pytest.raises(HTTPException) as exc:
        net_policy.ensure_target_allowed("https://internal.example.com", allow_private=False)
    assert "内网" in exc.value.detail

    def public(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
    monkeypatch.setattr(net_policy.socket, "getaddrinfo", public)
    net_policy.ensure_target_allowed("https://public.example.com", allow_private=False)

    def unresolvable(*_args, **_kwargs):
        raise socket.gaierror
    monkeypatch.setattr(net_policy.socket, "getaddrinfo", unresolvable)
    with pytest.raises(HTTPException) as exc:
        net_policy.ensure_target_allowed("https://nowhere.example.com", allow_private=False)
    assert "无法解析" in exc.value.detail


class _Response:
    def __init__(self, status, location=None):
        self.status_code = status
        self.headers = {"location": location} if location else {}


def test_checked_get_revalidates_every_redirect_hop(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        assert kwargs["follow_redirects"] is False
        if len(calls) == 1:
            return _Response(302, "http://169.254.169.254/latest/meta-data/")
        return _Response(200)

    monkeypatch.setattr(net_policy.httpx, "get", fake_get)
    with pytest.raises(HTTPException):
        net_policy.checked_get("https://public.example.com/start")
    assert calls == ["https://public.example.com/start"]


def test_checked_get_follows_allowed_hops(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return _Response(301, "/next") if len(calls) == 1 else _Response(200)

    monkeypatch.setattr(net_policy.httpx, "get", fake_get)
    response = net_policy.checked_get("https://public.example.com/start")
    assert response.status_code == 200
    assert calls == ["https://public.example.com/start", "https://public.example.com/next"]


def test_checked_post_rejects_blocked_target_before_request(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("不应发起请求")
    monkeypatch.setattr(net_policy.httpx, "post", boom)
    with pytest.raises(HTTPException):
        net_policy.checked_post("http://169.254.169.254/invoke")


def test_tls_verification_is_on_by_default(monkeypatch):
    monkeypatch.delenv("TESTFORGE_INSECURE_TLS", raising=False)
    assert net_policy.tls_verify() is True
    monkeypatch.setenv("TESTFORGE_INSECURE_TLS", "1")
    assert net_policy.tls_verify() is False


def test_mcp_connectivity_check_blocks_metadata_endpoint():
    from app.routers import mcp_market
    result = mcp_market._connectivity_check({"endpoint": "http://169.254.169.254/latest/meta-data"})
    assert result["reachable"] is False
    assert "禁止访问" in result["detail"]
