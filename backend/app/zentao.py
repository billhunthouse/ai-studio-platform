"""禅道（ZenTao）缺陷系统集成。

对应 Excel row46/47/48 的 G 列要求：
「在测试平台中，增加和禅道的关联，缺陷管理模块，只展示概览信息，
  点击 bug 详情，跳转到禅道系统中」

设计原则：
1. **只读概览**：本平台不复制禅道缺陷正文，只同步统计口径 + 跳转坐标。
2. **点击跳转**：每条记录带 `zentaoUrl`，前端直接 window.open。
3. **凭据走 .env**：`ZENTAO_BASE_URL` / `ZENTAO_ACCOUNT` / `ZENTAO_PASSWORD`，
   代码里不写死地址与账号。
4. **连不上要如实报**：不做假数据兜底，返回 `connected=false` + 具体原因。

禅道 REST API（v18+ / 开源版）：
- POST /api.php/v1/tokens            账号密码换 token
- GET  /api.php/v1/products          产品列表
- GET  /api.php/v1/products/{id}/bugs 缺陷列表
- GET  /api.php/v1/bugs/{id}         缺陷详情

老版本（<18）走 `index.php?m=bug&f=view&bugID=` 页面跳转，本模块两种都兼容。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import settings

# 禅道状态/严重级别中英文映射（只用于统计归并，不改变原值）
STATUS_MAP = {
    "active": "激活",
    "resolved": "已解决",
    "closed": "已关闭",
    "postponed": "延期",
}
SEVERITY_MAP = {
    "1": "P0", "2": "P1", "3": "P2", "4": "P3",
}


class ZentaoError(RuntimeError):
    pass


def _config() -> dict[str, str]:
    return {
        "baseUrl": (os.environ.get("ZENTAO_BASE_URL") or settings.zentao_base_url).rstrip("/"),
        "account": os.environ.get("ZENTAO_ACCOUNT") or settings.zentao_account,
        "password": os.environ.get("ZENTAO_PASSWORD") or settings.zentao_password,
        "product": os.environ.get("ZENTAO_PRODUCT") or settings.zentao_product,
    }


def _request(
    method: str,
    path: str,
    *,
    token: str = "",
    body: dict[str, Any] | None = None,
    base_url: str | None = None,
    timeout: int = 20,
) -> Any:
    """统一 HTTP 入口。

    禅道多部署在内网/自有服务器，显式绕过系统代理，避免 502 误判
    （与 weknora.py 同一处理，见 HANDOFF 坑 6）。
    """
    url = (base_url or _config()["baseUrl"]) + path
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Token"] = token
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode("utf-8", "replace")
        raise ZentaoError(f"HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ZentaoError(f"{type(exc).__name__}: {exc}") from exc


def _token(cfg: dict[str, str]) -> str:
    """用账号密码换 API token。"""
    if not cfg.get("account") or not cfg.get("password"):
        raise ZentaoError("未配置 ZENTAO_ACCOUNT / ZENTAO_PASSWORD")
    data = _request(
        "POST", "/api.php/v1/tokens",
        body={"account": cfg["account"], "password": cfg["password"]},
        base_url=cfg["baseUrl"],
    )
    token = data.get("token") or (data.get("data") or {}).get("token") or ""
    if not token:
        raise ZentaoError(f"禅道登录未返回 token: {str(data)[:120]}")
    return token


def bug_url(bug_id: str | int, base_url: str | None = None) -> str:
    """缺陷详情跳转地址（老版本页面路由，通用性最好）。"""
    base = (base_url or _config()["baseUrl"]).rstrip("/")
    return f"{base}/index.php?m=bug&f=view&bugID={bug_id}"


def browse_url(base_url: str | None = None) -> str:
    """缺陷列表页跳转地址（概览数据拿不到时的兜底入口）。"""
    base = (base_url or _config()["baseUrl"]).rstrip("/")
    return f"{base}/index.php?m=bug&f=browse"


def probe_health() -> dict[str, Any]:
    """探测禅道实例本身是否可用（不依赖账号密码）。

    有些部署会因版本不匹配卡在 upgrade.php 无限重定向（DB version 与程序版本不一致），
    此时 REST API 与页面都不可用。这个探测让上层能区分「配置错」和「实例本身坏了」。
    """
    cfg = _config()
    if not cfg["baseUrl"]:
        return {"reachable": False, "healthy": False, "detail": "未配置 ZENTAO_BASE_URL"}
    url = f"{cfg['baseUrl']}/index.php?m=bug&f=browse"
    req = urllib.request.Request(url, method="GET", headers={"Accept": "text/html"})
    try:
        # 手动跟随重定向，逐跳检查是否落到 upgrade.php
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=15) as resp:
            final = resp.geturl()
            code = resp.status
        if "upgrade.php" in final:
            return {
                "reachable": True, "healthy": False,
                "detail": "禅道实例卡在升级流程（upgrade.php 重定向），"
                          "通常是数据库版本与程序版本不一致；需在禅道侧完成升级",
                "finalUrl": final,
            }
        if code == 200:
            return {"reachable": True, "healthy": True, "detail": "", "finalUrl": final}
        return {"reachable": True, "healthy": False, "detail": f"HTTP {code}", "finalUrl": final}
    except urllib.error.HTTPError as exc:
        # 未带会话时 302 到登录页属正常；但 302 到 upgrade.php 是坏的
        location = exc.headers.get("Location", "") if exc.headers else ""
        if "upgrade.php" in location:
            return {
                "reachable": True, "healthy": False,
                "detail": "禅道实例卡在升级流程（重定向到 upgrade.php），"
                          "通常是数据库版本与程序版本不一致；需在禅道侧完成升级",
                "finalUrl": location,
            }
        if exc.code in (301, 302, 303, 307, 308):
            return {"reachable": True, "healthy": True, "detail": "", "finalUrl": url}
        return {"reachable": True, "healthy": False, "detail": f"HTTP {exc.code}"}
    except Exception as exc:  # noqa: BLE001
        return {"reachable": False, "healthy": False, "detail": f"{type(exc).__name__}: {exc}"}


def status() -> dict[str, Any]:
    """连接探测：先看实例健康，再验证鉴权。"""
    cfg = _config()
    started = time.monotonic()
    if not cfg["baseUrl"]:
        return {
            "connected": False, "baseUrl": "", "latencyMs": 0,
            "account": "", "error": "未配置 ZENTAO_BASE_URL",
            "browseUrl": "", "instanceHealthy": False,
        }

    health = probe_health()
    if not health["healthy"]:
        return {
            "connected": False,
            "baseUrl": cfg["baseUrl"],
            "latencyMs": int((time.monotonic() - started) * 1000),
            "account": cfg["account"],
            "error": health["detail"],
            "browseUrl": browse_url(),
            "instanceHealthy": False,
        }

    try:
        _token(cfg)
        latency = int((time.monotonic() - started) * 1000)
        return {
            "connected": True,
            "baseUrl": cfg["baseUrl"],
            "latencyMs": latency,
            "account": cfg["account"],
            "error": "",
            "product": cfg["product"],
            "browseUrl": browse_url(),
            "instanceHealthy": True,
        }
    except ZentaoError as exc:
        return {
            "connected": False,
            "baseUrl": cfg["baseUrl"],
            "latencyMs": int((time.monotonic() - started) * 1000),
            "account": cfg["account"],
            "error": str(exc),
            "browseUrl": browse_url(),
            "instanceHealthy": True,
        }


def _items(data: Any) -> list[dict[str, Any]]:
    """禅道分页响应两种形状：数组 / {data: {...}} / {bugs: [...]}。"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "bugs", "products", "items"):
            value = data.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                for inner in ("bugs", "items", "list"):
                    if isinstance(value.get(inner), list):
                        return value[inner]
    return []


def list_bugs(product_id: str = "", limit: int = 200) -> list[dict[str, Any]]:
    """拉取缺陷列表（只取概览字段，不取正文）。"""
    bugs, _pid = _fetch_bugs(product_id, limit)
    return bugs


def _fetch_bugs(product_id: str = "", limit: int = 200) -> tuple[list[dict[str, Any]], str]:
    """拉缺陷列表并回传实际使用的产品 id（自动选中时上层要能拿到）。"""
    cfg = _config()
    token = _token(cfg)
    pid = product_id or cfg.get("product") or ""
    if not pid:
        products = _items(_request("GET", "/api.php/v1/products", token=token, base_url=cfg["baseUrl"]))
        pid = str((products[0] or {}).get("id") or "") if products else ""
    if not pid:
        raise ZentaoError("未指定产品，且禅道未返回任何产品")

    raw = _items(_request(
        "GET",
        f"/api.php/v1/products/{urllib.parse.quote(str(pid))}/bugs?limit={limit}",
        token=token, base_url=cfg["baseUrl"],
    ))
    bugs = []
    for item in raw:
        bug_id = str(item.get("id") or "")
        if not bug_id:
            continue
        bugs.append({
            "id": bug_id,
            "title": item.get("title") or "",
            "status": item.get("status") or "",
            "statusLabel": STATUS_MAP.get(str(item.get("status") or ""), item.get("status") or ""),
            "severity": SEVERITY_MAP.get(str(item.get("severity") or ""), item.get("severity") or ""),
            "pri": item.get("pri") or "",
            "openedBy": (item.get("openedBy") or {}).get("realname") if isinstance(item.get("openedBy"), dict) else item.get("openedBy") or "",
            "assignedTo": (item.get("assignedTo") or {}).get("realname") if isinstance(item.get("assignedTo"), dict) else item.get("assignedTo") or "",
            "openedDate": item.get("openedDate") or "",
            # 关键：跳转坐标，前端点击直接用
            "zentaoUrl": bug_url(bug_id, cfg["baseUrl"]),
        })
    return bugs, str(pid)


def overview(product_id: str = "") -> dict[str, Any]:
    """缺陷概览统计：按状态 / 严重级别 / 指派人聚合。

    这是 row46「按状态和维度查看缺陷总体情况」的数据源。
    """
    cfg = _config()
    started = time.monotonic()
    health = probe_health()
    try:
        bugs, used_pid = _fetch_bugs(product_id)
    except ZentaoError as exc:
        return {
            "connected": False, "baseUrl": cfg["baseUrl"],
            "latencyMs": int((time.monotonic() - started) * 1000),
            "product": product_id or cfg.get("product") or "",
            "total": 0, "openCount": 0, "byStatus": [], "bySeverity": [], "byAssignee": [],
            "bugs": [], "error": str(exc),
            "browseUrl": browse_url(), "instanceHealthy": health["healthy"],
        }

    def count(field: str) -> list[dict[str, Any]]:
        bucket: dict[str, int] = {}
        for b in bugs:
            key = str(b.get(field) or "未指定")
            bucket[key] = bucket.get(key, 0) + 1
        return sorted(
            [{"name": k, "count": v} for k, v in bucket.items()],
            key=lambda x: x["count"], reverse=True,
        )

    open_statuses = {"active", "激活", "新建", "已确认", "修复中"}
    return {
        "connected": True,
        "baseUrl": cfg["baseUrl"],
        "latencyMs": int((time.monotonic() - started) * 1000),
        "product": used_pid,
        "total": len(bugs),
        "openCount": sum(1 for b in bugs if str(b.get("status")) in open_statuses),
        "byStatus": count("statusLabel"),
        "bySeverity": count("severity"),
        "byAssignee": count("assignedTo"),
        "bugs": bugs,
        "error": "",
        "browseUrl": browse_url(), "instanceHealthy": health["healthy"],
    }


def sync_into_platform(project_id: str, product_id: str = "") -> dict[str, Any]:
    """把禅道缺陷概览同步进本平台 store，供缺陷看板离线展示。

    只存概览字段 + 跳转 URL，不存正文——符合「只展示概览信息，点击跳转禅道」。
    """
    from .store import store

    data = overview(product_id)
    if not data["connected"]:
        return {"synced": 0, "error": data["error"]}

    count = 0
    for bug in data["bugs"]:
        doc_id = f"zentao:{bug['id']}"
        store.put("defects", doc_id, {
            "id": doc_id,
            "projectId": project_id,
            "title": bug["title"],
            "status": bug["statusLabel"],
            "severity": bug["severity"],
            "assignee": bug["assignedTo"],
            "reporter": bug["openedBy"],
            "createdAt": bug["openedDate"],
            "source": "禅道",
            "zentaoId": bug["id"],
            "zentaoUrl": bug["zentaoUrl"],
            # 标记为只读概览：本平台不编辑禅道缺陷
            "readonly": True,
        })
        count += 1
    return {
        "synced": count,
        "product": data.get("product", ""),
        "byStatus": data["byStatus"],
        "bySeverity": data["bySeverity"],
        "error": "",
    }
