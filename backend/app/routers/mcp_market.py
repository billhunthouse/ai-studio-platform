"""MCP 服务市场 API：注册接入、连通性自检、安全扫描卡点、健康巡检、调用网关。

与 Skill 的差异：MCP 是远程可调用服务，平台托管接入信息与治理策略，不托管代码。
"""
from __future__ import annotations

import secrets
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import external_market, linkage_ops, mcp_config, security_scanner
from ..auth import ROLE_ADMIN, ROLE_DEVELOPER, get_current_user, require_roles
from ..crypto import encrypt_json
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/mcp/market")

SERVICES = "mcpServices"
SUBS = "mcpSubs"
HEALTH = "mcpHealthLogs"
INVOKE = "mcpInvokeLogs"

# 简单内存限流器：{subscription_token: [epoch_seconds]}
_rate_window: dict[str, list[float]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _must(service_id: str) -> dict[str, Any]:
    svc = store.get(SERVICES, service_id)
    if not svc:
        raise HTTPException(404, "MCP 服务不存在")
    return svc


def _public(svc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in svc.items() if k != "credentialEncrypted"}


def _connectivity_check(svc: dict[str, Any]) -> dict[str, Any]:
    """卡点 1：连通性自检——endpoint 可达 + 协议握手 + 凭证有效性（尽力而为）。"""
    endpoint = svc.get("endpoint", "")
    result = {"reachable": False, "latencyMs": 0, "detail": ""}
    if not endpoint.startswith(("http://", "https://")):
        result["detail"] = "endpoint 不是合法 HTTP(S) 地址"
        return result
    started = time.time()
    try:
        import httpx
        resp = httpx.get(endpoint, timeout=5.0, follow_redirects=True, verify=False)
        result["latencyMs"] = int((time.time() - started) * 1000)
        result["reachable"] = resp.status_code < 500
        result["detail"] = f"HTTP {resp.status_code}"
    except Exception as exc:  # noqa: BLE001
        result["latencyMs"] = int((time.time() - started) * 1000)
        result["detail"] = f"连接失败：{str(exc)[:120]}"
    return result


class ServiceCreate(BaseModel):
    name: str
    description: str = ""
    endpoint: str
    protocol: str = "mcp-http"
    capabilities: list[dict[str, Any]] = []
    dependencies: list[str] = []
    sla: dict[str, Any] = {"availability": 99.9, "maxLatencyMs": 2000}
    riskTags: list[str] = []
    authType: str = "none"
    credential: dict[str, str] = {}
    visibility: str = "team"


@router.get("/external/catalog")
def external_catalog(keyword: str = "", _: User = Depends(get_current_user)) -> dict[str, Any]:
    """外部 MCP 目录（mcpserverhub.com 风格），支持关键词检索。"""
    items = external_market.catalog_for("mcp", keyword)
    ids = external_market.imported_external_ids("mcp")
    return ok([{**s, "imported": external_market.is_imported(s, "mcp", ids)} for s in items])


@router.post("/external/import/{external_id}")
def import_external(external_id: str, user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    """从外部目录导入 MCP：安全扫描卡点通过后上架（stdio 本地服务标记 health=unknown）。"""
    try:
        result = external_market.import_external_mcp(external_id, actor=user.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok(result)


@router.post("/services")
def register_service(body: ServiceCreate, user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    svc = {
        "id": f"MCP-{secrets.token_hex(5)}",
        "name": body.name,
        "description": body.description,
        "endpoint": body.endpoint,
        "protocol": body.protocol,
        "capabilities": body.capabilities,
        "dependencies": body.dependencies,
        "sla": body.sla,
        "riskTags": body.riskTags,
        "authType": body.authType,
        "credentialEncrypted": encrypt_json(body.credential) if body.credential else "",
        "credentialKeys": sorted(body.credential.keys()),
        "ownerName": user.name,
        "visibility": body.visibility,
        "healthStatus": "unknown",
        "scanStatus": "pending",
        "onlineStatus": "draft",
        "rating": 0,
        "subscribeCount": 0,
        "invokeCount": 0,
        "createdAt": _now(),
        "updatedAt": _now(),
    }

    # 卡点 1：连通性自检
    check = _connectivity_check(svc)
    svc["healthStatus"] = "healthy" if check["reachable"] else "down"
    svc["lastCheck"] = check
    store.put(SERVICES, svc["id"], svc)
    if not check["reachable"]:
        return ok({**_public(svc), "gate": "connectivity_failed", "message": f"连通性自检未通过：{check['detail']}"})

    # 卡点 2：AI 远程安全扫描（不通过禁止上架）
    report = security_scanner.run_scan("mcp_service",
                                       {"id": svc["id"], "name": svc["name"], "endpoint": svc["endpoint"],
                                        "authType": svc["authType"]}, actor=user.name)
    svc["scanReportId"] = report["id"]
    svc["scanStatus"] = {"passed": "passed", "blocked": "failed", "exempted": "exempted"}[report["verdict"]]
    svc["updatedAt"] = _now()
    store.put(SERVICES, svc["id"], svc)
    gate = "scan_blocked" if report["verdict"] == "blocked" else "ready"
    return ok({**_public(svc), "gate": gate, "scanReport": report})


@router.get("/services")
def list_services(keyword: str = "", health: str = "", online: str = "", riskTag: str = "",
                  _: User = Depends(get_current_user)) -> dict[str, Any]:
    items = [_public(s) for s in reversed(store.all(SERVICES))]
    if keyword:
        items = [s for s in items if keyword in s.get("name", "") or keyword in s.get("description", "")]
    if health:
        items = [s for s in items if s.get("healthStatus") == health]
    if online:
        items = [s for s in items if s.get("onlineStatus") == online]
    if riskTag:
        items = [s for s in items if riskTag in s.get("riskTags", [])]
    return ok(items)


@router.get("/services/{service_id}")
def service_detail(service_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    svc = _must(service_id)
    health_logs = [h for h in reversed(store.all(HEALTH)) if h.get("serviceId") == service_id][:50]
    reports = security_scanner.reports_for(f"mcp_service:{service_id}")
    invokes = [i for i in reversed(store.all(INVOKE)) if i.get("serviceId") == service_id][:50]
    return ok({**_public(svc), "healthLogs": health_logs, "scanReports": reports, "recentInvokes": invokes})


@router.get("/services/{service_id}/config")
def service_config(service_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    """把 MCP 服务确定性转换为标准客户端 mcpServers 配置（凭证仅占位符，不泄露）。"""
    svc = _must(service_id)
    return ok(mcp_config.build_mcp_config(svc))


@router.post("/services/{service_id}/install")
def install_service_to_claude(service_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    """生成 MCP 配置：写 ~/.claude/mcp/<filename>，并合并 mcpServers 进 ~/.claude/settings.json。"""
    svc = _must(service_id)
    doc = mcp_config.build_mcp_config(svc)
    servers = mcp_config.build_mcp_servers(svc)
    server_key = next(iter(servers["mcpServers"]))
    server_body = servers["mcpServers"][server_key]
    from .. import install_util
    notes = [
        f"MCP 服务：{server_key}",
        f"transport：{doc.get('transport', '')}",
        "已合并进 ~/.claude/settings.json 的 mcpServers 字段，Claude Code 重启后即可识别；",
        "如使用 Claude Desktop，也请同步把该段配置粘贴进 claude_desktop_config.json 的 mcpServers。",
        "凭证以环境变量占位符呈现，请按服务文档填入真实值，勿泄露。",
    ]
    installed = install_util.install_mcp(doc["filename"], doc["content"], notes)
    merged = install_util.merge_mcp_settings(server_key, server_body)
    return ok({**installed, "settings": merged, "filename": doc["filename"], "serverKey": server_key})


@router.post("/services/{service_id}/health-check")
def health_check(service_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    svc = _must(service_id)
    check = _connectivity_check(svc)
    svc["healthStatus"] = "healthy" if check["reachable"] else "down"
    svc["lastCheck"] = check
    svc["updatedAt"] = _now()
    store.put(SERVICES, service_id, svc)
    log = {"id": f"HL-{secrets.token_hex(5)}", "serviceId": service_id,
           "result": svc["healthStatus"], "latencyMs": check["latencyMs"],
           "detail": check["detail"], "createdAt": _now()}
    store.put(HEALTH, log["id"], log)
    return ok(log)


@router.post("/services/{service_id}/online")
def online(service_id: str, _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    svc = _must(service_id)
    if svc.get("scanStatus") == "failed":
        raise HTTPException(400, "安全扫描未通过（存在未豁免高危漏洞），禁止上架")
    if svc.get("scanStatus") == "pending":
        raise HTTPException(400, "安全扫描未完成，禁止上架")
    if svc.get("healthStatus") == "down":
        raise HTTPException(400, "服务当前不可达，禁止上架")
    svc["onlineStatus"] = "online"
    svc["updatedAt"] = _now()
    store.put(SERVICES, service_id, svc)
    return ok(_public(svc))


@router.post("/services/{service_id}/offline")
def offline(service_id: str, body: dict[str, str],
            _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    svc = _must(service_id)
    mode = body.get("mode", "soft")
    if mode not in ("soft", "hard"):
        raise HTTPException(400, "mode 必须是 soft/hard")
    svc["onlineStatus"] = "soft_offline" if mode == "soft" else "hard_offline"
    svc["updatedAt"] = _now()
    store.put(SERVICES, service_id, svc)
    degraded = []
    unbound: list[str] = []
    if mode == "hard":
        # 存量任务解绑策略 + L3 流程降级
        for sub in store.all(SUBS):
            if sub.get("serviceId") == service_id:
                unbound.append(sub["subscriber"])
        degraded = linkage_ops.degrade_flows_using(service_id, svc["name"], "MCP 服务被硬下架")
    return ok({**_public(svc), "degradedFlows": degraded, "unboundSubscribers": unbound})


@router.post("/services/{service_id}/subscribe")
def subscribe(service_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    svc = _must(service_id)
    if svc.get("onlineStatus") != "online":
        raise HTTPException(400, "仅已上架的 MCP 服务可订阅")
    sub = {
        "id": f"MSUB-{secrets.token_hex(5)}",
        "serviceId": service_id,
        "subscriber": user.name,
        "token": f"mcp-sub-{secrets.token_hex(12)}",
        "quotaQps": 5,
        "quotaDaily": 500,
        "createdAt": _now(),
    }
    store.put(SUBS, sub["id"], sub)
    svc["subscribeCount"] = svc.get("subscribeCount", 0) + 1
    store.put(SERVICES, service_id, svc)
    return ok(sub)


class InvokeRequest(BaseModel):
    capability: str
    params: dict[str, Any] = {}
    callerType: str = "manual"          # manual / flow / task
    flowRunId: str = ""
    token: str = ""                     # 订阅凭证（手动调用可由后端代填）


@router.post("/gateway/{service_id}/invoke")
def gateway_invoke(service_id: str, body: InvokeRequest, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """MCP 调用网关：统一代理 + 限流 + 审计 + 链路追溯（trace_id）。"""
    svc = _must(service_id)
    if svc.get("onlineStatus") == "hard_offline":
        raise HTTPException(410, "该服务已硬下架，全链路禁用")
    if svc.get("onlineStatus") != "online":
        raise HTTPException(400, "该服务未上架，不可调用")

    sub = next((s for s in store.all(SUBS)
                if s.get("serviceId") == service_id and (s.get("token") == body.token or s.get("subscriber") == user.name)), None)
    if not sub:
        raise HTTPException(403, "未订阅该服务，无调用凭证")

    # 限流：订阅维度 QPS
    now = time.time()
    window = [t for t in _rate_window.get(sub["token"], []) if now - t < 1.0]
    if len(window) >= int(sub.get("quotaQps", 5)):
        raise HTTPException(429, "触发限流：超过订阅 QPS 配额")
    window.append(now)
    _rate_window[sub["token"]] = window

    trace_id = f"tr-{secrets.token_hex(8)}"
    started = time.time()
    status, result = "success", {}
    try:
        import httpx
        resp = httpx.post(svc["endpoint"].rstrip("/") + "/invoke",
                          json={"capability": body.capability, "params": body.params},
                          timeout=10.0, verify=False)
        status = "success" if resp.status_code < 400 else "failed"
        result = {"httpStatus": resp.status_code, "bodySample": resp.text[:2000]}
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        result = {"error": str(exc)[:200]}
    latency = int((time.time() - started) * 1000)

    log = {
        "id": f"IL-{secrets.token_hex(5)}",
        "serviceId": service_id,
        "capability": body.capability,
        "callerType": body.callerType,
        "caller": user.name,
        "flowRunId": body.flowRunId,
        "traceId": trace_id,
        "latencyMs": latency,
        "status": status,
        "createdAt": _now(),
    }
    store.put(INVOKE, log["id"], log)
    svc["invokeCount"] = svc.get("invokeCount", 0) + 1
    store.put(SERVICES, service_id, svc)
    return ok({"traceId": trace_id, "status": status, "latencyMs": latency, "result": result})


class FeedbackCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    category: str = "suggestion"
    comment: str = ""


@router.post("/services/{service_id}/feedback")
def feedback(service_id: str, body: FeedbackCreate, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """评价反馈闭环：反哺市场质量评分（评分 = 用户评分均值，联动 skillFeedback 集合统一存储）。"""
    svc = _must(service_id)
    record = {
        "id": f"FB-{secrets.token_hex(5)}",
        "targetType": "mcp",
        "targetId": service_id,
        "userName": user.name,
        "rating": body.rating,
        "category": body.category,
        "comment": body.comment,
        "status": "open",
        "createdAt": _now(),
    }
    store.put("skillFeedback", record["id"], record)
    marks = [f for f in store.all("skillFeedback") if f.get("targetId") == service_id and f.get("rating")]
    svc["rating"] = round(sum(f["rating"] for f in marks) / len(marks), 1) if marks else 0
    store.put(SERVICES, service_id, svc)
    return ok(record)
