"""出站访问策略（SSRF 防护）——所有访问「用户登记的外部地址」的调用点统一走这里。

背景（2026-12-05 评审整改 Q-13）：平台多处会访问用户登记的 URL（MCP 服务 endpoint、
市场注册中心 baseUrl、安全扫描探测、API 测试目标）。此前只有 API 测试入口做了内网
拦截，且各处都 ``follow_redirects=True``（可被重定向绕过）、``verify=False``（关闭 TLS 校验）。

规则：
- 只允许 http/https，且不允许 ``{{变量}}`` 未替换的地址；
- **始终拒绝**：链路本地（含云元数据 169.254.169.254）、未指定、多播、保留地址；
- ``settings.allow_private_targets=False`` 时额外拒绝：私网、回环（需解析 DNS 后逐个 IP 核对）；
- ``allow_private_targets=True``（单机/内网被测环境的默认值）时仅对「字面 IP」做校验，不做
  DNS 解析，避免对不可解析的占位域名误报；
- 跟随重定向时逐跳重新校验（``checked_get``），不使用 httpx 的自动重定向；
- TLS 校验默认开启；仅在 ``TESTFORGE_INSECURE_TLS=1`` 时显式关闭（用于自签名内网服务）。
"""
from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException

MAX_REDIRECTS = 5


def insecure_tls_enabled() -> bool:
    return os.environ.get("TESTFORGE_INSECURE_TLS", "").strip().lower() in {"1", "true", "yes", "on"}


def tls_verify() -> bool:
    """httpx ``verify`` 参数：默认校验证书，环境变量显式关闭。"""
    return not insecure_tls_enabled()


def _blocked(address: ipaddress.IPv4Address | ipaddress.IPv6Address, allow_private: bool) -> str | None:
    if address.is_link_local:
        return "链路本地/云元数据地址"
    if address.is_unspecified or address.is_multicast or address.is_reserved:
        return "未指定、多播或保留地址"
    if not allow_private and (address.is_private or address.is_loopback):
        return "内网或回环地址"
    return None


def ensure_target_allowed(url: str, *, allow_private: bool | None = None) -> None:
    """校验用户登记的 URL；不通过时抛 400。"""
    from .config import settings  # 延迟导入，避免循环依赖

    if allow_private is None:
        allow_private = settings.allow_private_targets
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(400, "地址必须是以 http:// 或 https:// 开头的完整 URL")
    if "{{" in url:
        raise HTTPException(400, "URL 仍包含 {{变量}}，请填写可访问的真实地址")
    try:
        literal = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        literal = None
    if literal is not None:
        reason = _blocked(literal, allow_private)
        if reason:
            raise HTTPException(400, f"目标地址属于禁止访问的范围（{reason}）")
        return
    if not allow_private:
        try:
            infos = socket.getaddrinfo(parsed.hostname, None)
        except socket.gaierror as exc:
            raise HTTPException(400, "无法解析目标主机") from exc
        for info in infos:
            reason = _blocked(ipaddress.ip_address(info[4][0]), allow_private)
            if reason:
                raise HTTPException(400, f"当前环境不允许访问{reason}")


def checked_get(url: str, *, max_redirects: int = MAX_REDIRECTS, **kwargs):
    """``httpx.get`` 的受控版本：每一跳都重新校验目标地址，不自动跟随重定向。"""
    kwargs.setdefault("verify", tls_verify())
    current = url
    for _ in range(max_redirects + 1):
        ensure_target_allowed(current)
        response = httpx.get(current, follow_redirects=False, **kwargs)
        location = response.headers.get("location")
        if not location or response.status_code not in (301, 302, 303, 307, 308):
            return response
        current = urljoin(current, location)
    raise HTTPException(400, f"重定向次数超过 {max_redirects}，已拒绝继续访问")


def checked_post(url: str, **kwargs):
    """``httpx.post`` 的受控版本：不跟随重定向，只校验起始地址。"""
    kwargs.setdefault("verify", tls_verify())
    ensure_target_allowed(url)
    return httpx.post(url, follow_redirects=False, **kwargs)
