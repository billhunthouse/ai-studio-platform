"""禅道缺陷读取：双通道（REST API 优先，MySQL 直读兜底）。

为什么需要 MySQL 直读：
实测这套禅道（22.6 开源版）的 /api.php/v1/* 一律 302 到登录页，
即使带 Token 头也不通——开源版 REST API 默认未开放。
但缺陷数据都在 zt_bug 表里，直读 MySQL 是最可靠的方式。

两种通道共用同一份输出结构，前端无感。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import settings

STATUS_MAP = {
    "active": "激活",
    "resolved": "已解决",
    "closed": "已关闭",
    "postponed": "延期",
}
SEVERITY_MAP = {"1": "P0", "2": "P1", "3": "P2", "4": "P3"}


class ZentaoError(RuntimeError):
    pass


def _config() -> dict[str, str]:
    return {
        "baseUrl": (os.environ.get("ZENTAO_BASE_URL") or settings.zentao_base_url).rstrip("/"),
        "account": os.environ.get("ZENTAO_ACCOUNT") or settings.zentao_account,
        "password": os.environ.get("ZENTAO_PASSWORD") or settings.zentao_password,
        "product": os.environ.get("ZENTAO_PRODUCT") or settings.zentao_product,
        "dbHost": os.environ.get("ZENTAO_DB_HOST") or settings.zentao_db_host,
        "dbPort": os.environ.get("ZENTAO_DB_PORT") or settings.zentao_db_port,
        "dbName": os.environ.get("ZENTAO_DB_NAME") or settings.zentao_db_name,
        "dbUser": os.environ.get("ZENTAO_DB_USER") or settings.zentao_db_user,
        "dbPassword": os.environ.get("ZENTAO_DB_PASSWORD") or settings.zentao_db_password,
        "sshHost": os.environ.get("ZENTAO_SSH_HOST") or settings.zentao_ssh_host,
        "sshUser": os.environ.get("ZENTAO_SSH_USER") or settings.zentao_ssh_user,
        "sshPassword": os.environ.get("ZENTAO_SSH_PASSWORD") or settings.zentao_ssh_password,
        "sshContainer": os.environ.get("ZENTAO_SSH_CONTAINER") or settings.zentao_ssh_container,
    }


def _request(method: str, path: str, *, token: str = "", body: dict | None = None,
             base_url: str | None = None, timeout: int = 20) -> Any:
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


def bug_url(bug_id: str | int, base_url: str | None = None) -> str:
    base = (base_url or _config()["baseUrl"]).rstrip("/")
    return f"{base}/index.php?m=bug&f=view&bugID={bug_id}"


def browse_url(product_id: str = "", base_url: str | None = None) -> str:
    base = (base_url or _config()["baseUrl"]).rstrip("/")
    suffix = f"&productID={product_id}" if product_id else ""
    return f"{base}/index.php?m=bug&f=browse{suffix}"


# ---------------- 通道 1：REST API ----------------

def _api_token(cfg: dict[str, str]) -> str:
    if not cfg["account"] or not cfg["password"]:
        raise ZentaoError("未配置 ZENTAO_ACCOUNT / ZENTAO_PASSWORD")
    data = _request("POST", "/api.php/v1/tokens",
                    body={"account": cfg["account"], "password": cfg["password"]},
                    base_url=cfg["baseUrl"])
    token = data.get("token") or (data.get("data") or {}).get("token") or ""
    if not token:
        raise ZentaoError("禅道 API 未返回 token（开源版可能未开放 REST API）")
    return token


def _api_bugs(cfg: dict[str, str], product_id: str) -> list[dict[str, Any]]:
    token = _api_token(cfg)
    raw = _request("GET", f"/api.php/v1/products/{urllib.parse.quote(product_id)}/bugs?limit=200",
                   token=token, base_url=cfg["baseUrl"])
    items = raw if isinstance(raw, list) else (raw.get("data") or raw.get("bugs") or [])
    out = []
    for item in items or []:
        bid = str(item.get("id") or "")
        if not bid:
            continue
        out.append({
            "id": bid,
            "title": item.get("title") or "",
            "status": item.get("status") or "",
            "statusLabel": STATUS_MAP.get(str(item.get("status") or ""), item.get("status") or ""),
            "severity": SEVERITY_MAP.get(str(item.get("severity") or ""), str(item.get("severity") or "")),
            "pri": item.get("pri") or "",
            "openedBy": item.get("openedBy") or "",
            "assignedTo": item.get("assignedTo") or "",
            "openedDate": item.get("openedDate") or "",
            "zentaoUrl": bug_url(bid, cfg["baseUrl"]),
        })
    return out


# ---------------- 通道 2：MySQL 直读（经 SSH + docker exec） ----------------

def _mysql_query(cfg: dict[str, str], sql: str) -> list[list[str]]:
    """通过 SSH 进服务器，再 docker exec 进容器执行 SQL。

    引号嵌套是这里的坑：外层 sh -c '...' 会把内层单引号吃掉。
    解法：SQL 用 base64 编码传输，容器内解码后喂给 mysql，彻底绕开引号问题。
    """
    if not (cfg["sshHost"] and cfg["sshUser"] and cfg["sshPassword"]):
        raise ZentaoError("未配置 ZENTAO_SSH_*（MySQL 直读通道需要）")
    try:
        import base64

        import paramiko
    except ImportError as exc:
        raise ZentaoError("缺少 paramiko 依赖，无法走 MySQL 直读通道") from exc

    b64 = base64.b64encode(sql.encode("utf-8")).decode("ascii")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(cfg["sshHost"], port=22, username=cfg["sshUser"],
                       password=cfg["sshPassword"], timeout=20,
                       allow_agent=False, look_for_keys=False)
        # 容器内：base64 -d 解出 SQL，直接喂给 mysql（-N 去表头，-B 制表符分隔）
        inner = (f"echo {b64} | base64 -d | mysql -u{cfg['dbUser']} "
                 f"-p{cfg['dbPassword']} {cfg['dbName']} -N -B")
        cmd = f"docker exec -i {cfg['sshContainer']} sh -c '{inner}'"
        _in, out, err = client.exec_command(cmd, timeout=60)
        out.channel.recv_exit_status()
        text = out.read().decode("utf-8", "replace")
        errtext = err.read().decode("utf-8", "replace")
        if not text.strip() and errtext.strip():
            raise ZentaoError(f"MySQL 查询失败: {errtext[:200]}")
        return [line.split("\t") for line in text.strip().splitlines() if line.strip()]
    finally:
        client.close()


def _db_bugs(cfg: dict[str, str], product_id: str) -> list[dict[str, Any]]:
    where = f"WHERE b.product = {int(product_id)} AND b.deleted = '0'" if product_id else "WHERE b.deleted = '0'"
    sql = (
        "SELECT b.id, b.title, b.status, b.severity, b.pri, "
        "IFNULL(b.openedBy,''), IFNULL(b.assignedTo,''), IFNULL(b.openedDate,'') "
        f"FROM zt_bug b {where} ORDER BY b.id DESC LIMIT 200"
    )
    rows = _mysql_query(cfg, sql)
    out = []
    for r in rows:
        if len(r) < 8:
            continue
        bid = r[0].strip()
        out.append({
            "id": bid,
            "title": r[1].strip(),
            "status": r[2].strip(),
            "statusLabel": STATUS_MAP.get(r[2].strip(), r[2].strip()),
            "severity": SEVERITY_MAP.get(r[3].strip(), r[3].strip()),
            "pri": r[4].strip(),
            "openedBy": r[5].strip(),
            "assignedTo": r[6].strip(),
            "openedDate": r[7].strip(),
            "zentaoUrl": bug_url(bid, cfg["baseUrl"]),
        })
    return out


# ---------------- 对外统一入口 ----------------

def _fetch_bugs(product_id: str = "") -> tuple[list[dict[str, Any]], str, str]:
    """返回 (bugs, 实际产品id, 数据通道)。API 失败自动落 MySQL。"""
    cfg = _config()
    pid = product_id or cfg["product"] or "1"

    try:
        bugs = _api_bugs(cfg, pid)
        if bugs:
            return bugs, pid, "rest-api"
    except ZentaoError:
        pass

    bugs = _db_bugs(cfg, pid)
    return bugs, pid, "mysql"


def status() -> dict[str, Any]:
    cfg = _config()
    started = time.monotonic()
    if not cfg["baseUrl"]:
        return {"connected": False, "baseUrl": "", "latencyMs": 0, "account": "",
                "error": "未配置 ZENTAO_BASE_URL", "browseUrl": "", "channel": "",
                "instanceHealthy": False}

    try:
        bugs, pid, channel = _fetch_bugs()
        latency = int((time.monotonic() - started) * 1000)
        return {
            "connected": True, "baseUrl": cfg["baseUrl"], "latencyMs": latency,
            "account": cfg["account"], "product": pid, "error": "",
            "browseUrl": browse_url(pid), "channel": channel, "instanceHealthy": True,
            "bugCount": len(bugs),
        }
    except ZentaoError as exc:
        return {
            "connected": False, "baseUrl": cfg["baseUrl"],
            "latencyMs": int((time.monotonic() - started) * 1000),
            "account": cfg["account"], "error": str(exc),
            "browseUrl": browse_url(), "channel": "", "instanceHealthy": False,
        }


def overview(product_id: str = "") -> dict[str, Any]:
    cfg = _config()
    started = time.monotonic()
    try:
        bugs, pid, channel = _fetch_bugs(product_id)
    except ZentaoError as exc:
        return {
            "connected": False, "baseUrl": cfg["baseUrl"],
            "latencyMs": int((time.monotonic() - started) * 1000),
            "product": product_id or cfg["product"] or "",
            "total": 0, "openCount": 0, "byStatus": [], "bySeverity": [], "byAssignee": [],
            "bugs": [], "error": str(exc), "browseUrl": browse_url(product_id),
            "channel": "", "instanceHealthy": False,
        }

    def count(field: str) -> list[dict[str, Any]]:
        bucket: dict[str, int] = {}
        for b in bugs:
            key = str(b.get(field) or "未指定")
            bucket[key] = bucket.get(key, 0) + 1
        return sorted([{"name": k, "count": v} for k, v in bucket.items()],
                      key=lambda x: x["count"], reverse=True)

    open_statuses = {"active", "激活", "新建", "已确认", "修复中"}
    return {
        "connected": True, "baseUrl": cfg["baseUrl"],
        "latencyMs": int((time.monotonic() - started) * 1000),
        "product": pid, "total": len(bugs),
        "openCount": sum(1 for b in bugs if str(b.get("status")) in open_statuses),
        "byStatus": count("statusLabel"), "bySeverity": count("severity"),
        "byAssignee": count("assignedTo"), "bugs": bugs, "error": "",
        "browseUrl": browse_url(pid), "channel": channel, "instanceHealthy": True,
    }


def list_bugs(product_id: str = "", limit: int = 200) -> list[dict[str, Any]]:
    bugs, _pid, _ch = _fetch_bugs(product_id)
    return bugs[:limit]


def sync_into_platform(project_id: str, product_id: str = "") -> dict[str, Any]:
    from .store import store

    data = overview(product_id)
    if not data["connected"]:
        return {"synced": 0, "error": data["error"]}

    count = 0
    for bug in data["bugs"]:
        doc_id = f"zentao:{bug['id']}"
        store.put("defects", doc_id, {
            "id": doc_id, "projectId": project_id,
            "title": bug["title"], "status": bug["statusLabel"],
            "severity": bug["severity"], "assignee": bug["assignedTo"],
            "reporter": bug["openedBy"], "createdAt": bug["openedDate"],
            "source": "禅道", "zentaoId": bug["id"], "zentaoUrl": bug["zentaoUrl"],
            "readonly": True,
        })
        count += 1
    return {"synced": count, "product": data.get("product", ""),
            "byStatus": data["byStatus"], "bySeverity": data["bySeverity"], "error": ""}
