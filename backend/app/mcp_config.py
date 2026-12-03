"""MCP 服务 → 标准客户端配置（mcpServers JSON）确定性转换器。

设计原则（对标 skillmd.py）：
- 确定性：仅用已登记元信息渲染，不调用 LLM，离线可用、结果可复现。
- 安全：凭证加密存储且只记录键名，配置里一律用环境变量占位符，绝不输出明文。
- 通用：输出 Claude Desktop / Cursor / Cline 等主流客户端通用的 mcpServers 对象格式。

支持三类 endpoint：
- http(s)://…       → { url }（远程 HTTP 服务）
- npx://pkg         → { command: npx, args: [-y, pkg] }（本地 stdio）
- uvx://pkg         → { command: uvx, args: [pkg] }（本地 stdio）
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

# 鉴权类型 → 说明与 header 模板（占位符，不含真实凭证）
_AUTH_HEADER: dict[str, str] = {
    "apikey": "Authorization: Bearer ${ENV_NAME}",
    "oauth2": "Authorization: Bearer ${ENV_NAME}",
}
_AUTH_NOTE: dict[str, str] = {
    "none": "无需鉴权。",
    "apikey": "已生成 Bearer Token 占位符，请设置对应环境变量后使用。",
    "oauth2": "该服务使用 OAuth2，多数客户端需交互式授权；占位符仅作参考，按客户端文档配置。",
    "mtls": "该服务使用 mTLS 双向证书，请按客户端文档配置客户端证书与私钥路径。",
}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _slug(name: str, service_id: str) -> str:
    """生成合法的 mcpServers key（小写字母/数字/连字符），中文名回退到服务 ID。"""
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    if len(s) < 2:
        s = re.sub(r"^mcp-(builtin-)?", "", (service_id or "").lower())
        s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "mcp-service"


def _env_name(slug: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_") + "_API_KEY"


def _parse_endpoint(endpoint: str) -> tuple[str, dict[str, Any], str]:
    """返回 (transport, 配置主体, 备注)。"""
    ep = (endpoint or "").strip()
    if ep.startswith(("http://", "https://")):
        return "http", {"url": ep}, "远程 HTTP MCP 服务，客户端通过 Streamable HTTP / SSE 连接。"

    if ep.startswith("npx://"):
        pkg = ep[len("npx://"):]
        return "stdio", {"command": "npx", "args": ["-y", pkg]}, "本地 stdio 服务，通过 npx 拉起（首次运行会下载包）。"

    if ep.startswith("uvx://"):
        pkg = ep[len("uvx://"):]
        return "stdio", {"command": "uvx", "args": [pkg]}, "本地 stdio 服务，通过 uvx 拉起（需安装 uv）。"

    # 兜底：未知协议原样保留在 url 字段，并给出提示
    return "other", {"url": ep}, "未识别的 endpoint 协议，已原样保留；请按服务文档调整配置。"


def build_mcp_servers(service: dict[str, Any]) -> dict[str, Any]:
    """把 MCP 服务元信息渲染成纯 mcpServers 结构（供 settings.json 合并，无注释）。"""
    sid = service.get("id", "mcp-service")
    name = service.get("name", "MCP 服务")
    slug = _slug(name, sid)
    env = _env_name(slug)
    transport, body, _note = _parse_endpoint(service.get("endpoint", ""))
    auth = service.get("authType", "none")

    if auth in _AUTH_HEADER and transport == "http":
        body = {**body, "headers": {"Authorization": "Bearer ${" + env + "}"}}
    if transport == "stdio" and auth in _AUTH_HEADER:
        body = {**body, "env": {env: "<请填写实际凭证>"}}

    return {"mcpServers": {slug: body}}


def build_mcp_config(service: dict[str, Any]) -> dict[str, Any]:
    """把 MCP 服务元信息渲染成标准 mcpServers 配置文本。

    返回 {filename, content, serverKey, transport, notes, generatedAt}。
    """
    sid = service.get("id", "mcp-service")
    name = service.get("name", "MCP 服务")
    slug = _slug(name, sid)
    env = _env_name(slug)
    transport, body, note = _parse_endpoint(service.get("endpoint", ""))
    auth = service.get("authType", "none")

    notes: list[str] = [note, _AUTH_NOTE.get(auth, "鉴权方式按服务文档配置。")]

    # 鉴权 header（占位符，不含明文）
    if auth in _AUTH_HEADER and transport == "http":
        body = {**body, "headers": {"Authorization": "Bearer ${" + env + "}"}}

    # 凭证键名 → 需要的环境变量提示（只输出键名，不输出值）
    cred_keys = service.get("credentialKeys") or []
    if cred_keys:
        notes.append("登记时声明的凭证键：" + "、".join(str(k) for k in cred_keys) + f"（请设置环境变量 {env} 或按客户端要求注入）。")

    # stdio 型把环境变量占位符写进 env 段，便于客户端直接加载
    if transport == "stdio" and auth in _AUTH_HEADER:
        body = {**body, "env": {env: "<请填写实际凭证>"}}

    config = build_mcp_servers(service)

    content = (
        "# 由 AI 测试开发平台生成 · MCP 标准客户端配置\n"
        f"# 服务：{name}（{sid}）| 协议：{service.get('protocol', '-')} | 传输：{transport}\n"
        "# 复制到 Claude Desktop / Cursor / Cline 等客户端的 MCP 配置文件即可使用。\n"
        "# 凭证以占位符呈现，请在环境变量中填入实际值，切勿明文提交。\n\n"
        + json.dumps(config, ensure_ascii=False, indent=2)
        + "\n\n# 配置说明：\n"
        + "\n".join(f"# - {n}" for n in notes)
        + "\n"
    )

    return {
        "filename": f"mcp-{slug}.json",
        "content": content,
        "serverKey": slug,
        "transport": transport,
        "notes": notes,
        "generatedAt": _now(),
    }
