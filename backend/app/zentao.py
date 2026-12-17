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


# ---------------- 写通道：执行失败自动提单与需求/用例关联 ----------------
# 读取通道（REST/MySQL 双通道）保持不变；以下为「平台 → 禅道」单向提单适配器，
# 所有异常收敛为 externalBug.ok=false，不阻断测试执行。

import html as _html

import httpx

from . import failure_cause
from .logic import now_label
from .store import store
from .webhooks import DEFECT_SYSTEMS

DRAFTS = "defect_drafts"
CASE_MAP = "zentaoCaseMap"
STORY_MAP = "zentaoStoryMap"
_TOKEN_CACHE: dict[str, str] = {}
_WRITE_TIMEOUT = 8.0

_CAUSE_TYPE = {"environment": "config", "script": "automation", "bug": "codeerror", "unknown": "others"}
_CAUSE_SEVERITY = {"environment": 3, "script": 4, "bug": 2, "unknown": 3}
_CAUSE_PRI = {"environment": 2, "script": 3, "bug": 1, "unknown": 2}
_SEVERITY_NUM = {"P0": 1, "P1": 1, "P2": 2, "P3": 3, "P4": 4}
_PRI = {"P0": 1, "P1": 1, "P2": 2, "P3": 3, "P4": 4}


def is_zentao(system: dict[str, Any]) -> bool:
    return (system.get("provider") == "zentao" or "禅道" in str(system.get("type", ""))
            or "zentao" in str(system.get("baseUrl", "")).lower())


def systems(pid: str) -> list[dict[str, Any]]:
    return [s for s in store.all(DEFECT_SYSTEMS, pid) if s.get("status", "启用") == "启用" and is_zentao(s)]


def public(system: dict[str, Any]) -> dict[str, Any]:
    """返回给前端的配置：密码/Token 只显示是否已配置。"""
    return {
        **{k: v for k, v in system.items() if k not in ("password", "token")},
        "hasPassword": bool(system.get("password")),
        "hasToken": bool(system.get("token")),
    }


def _base(system: dict[str, Any]) -> str:
    return str(system.get("baseUrl") or "").rstrip("/")


def _write_token(system: dict[str, Any], *, refresh: bool = False) -> str:
    if system.get("token"):
        return str(system["token"])
    key = f"{system.get('id')}:{_base(system)}:{system.get('account')}"
    if not refresh and _TOKEN_CACHE.get(key):
        return _TOKEN_CACHE[key]
    account, password = str(system.get("account") or ""), str(system.get("password") or "")
    if not account or not password:
        raise RuntimeError("禅道账号或密码未配置")
    resp = httpx.post(f"{_base(system)}/api.php/v1/tokens", json={"account": account, "password": password},
                      timeout=_WRITE_TIMEOUT)
    if resp.status_code >= 400:
        raise RuntimeError(f"禅道登录失败 HTTP {resp.status_code}: {resp.text[:160]}")
    token = (resp.json() or {}).get("token")
    if not token:
        raise RuntimeError("禅道登录成功但未返回 token")
    _TOKEN_CACHE[key] = token
    return token


def _api_call(system: dict[str, Any], method: str, path: str, *, json: Any = None,
              retry_auth: bool = True) -> Any:
    token = _write_token(system)
    headers = {"Token": token, "Content-Type": "application/json"}
    resp = httpx.request(method, f"{_base(system)}{path}", headers=headers, json=json, timeout=_WRITE_TIMEOUT)
    if resp.status_code in (401, 403) and retry_auth and not system.get("token"):
        _TOKEN_CACHE.pop(f"{system.get('id')}:{_base(system)}:{system.get('account')}", None)
        return _api_call(system, method, path, json=json, retry_auth=False)
    if resp.status_code >= 400:
        raise RuntimeError(f"禅道接口 {method} {path} 返回 HTTP {resp.status_code}: {resp.text[:200]}")
    if not resp.content:
        return {}
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text[:500]}


def _write_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("products", "data", "bugs", "items", "stories", "testcases"):
            value = payload.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    return []


def _write_product_id(system: dict[str, Any]) -> int:
    configured = system.get("productId")
    if configured:
        return int(configured)
    products = _write_items(_api_call(system, "GET", "/api.php/v1/products"))
    if not products:
        raise RuntimeError("禅道没有可用产品，请先在禅道创建产品或配置 productId")
    return int(products[0].get("id"))


def _write_bug_url(system: dict[str, Any], bug_id: Any) -> str:
    template = str(system.get("bugUrlTemplate") or "").strip()
    if template:
        return template.replace("{id}", str(bug_id))
    return f"{_base(system)}/bug-view-{bug_id}.html"


def _platform_base(system: dict[str, Any]) -> str:
    return str(system.get("platformBaseUrl") or os.getenv("PLATFORM_BASE_URL") or "http://127.0.0.1:8443").rstrip("/")


def _write_steps(pid: str, draft: dict[str, Any], system: dict[str, Any]) -> str:
    evidence = draft.get("evidence") or {}
    base = _platform_base(system)
    case_id, requirement_id = str(draft.get("caseId") or ""), str(draft.get("requirementId") or "")
    cause = str(draft.get("failureCause") or "unknown")
    cause_label = draft.get("failureCauseLabel") or failure_cause.CAUSE_LABELS.get(cause, "待判定")
    links = []
    if case_id:
        links.append(f'用例：<a href="{_html.escape(base)}/project/{_html.escape(pid)}/testcases/{_html.escape(case_id)}">{_html.escape(case_id)}</a>')
    if requirement_id:
        links.append(f'需求：<a href="{_html.escape(base)}/project/{_html.escape(pid)}/requirements/{_html.escape(requirement_id)}">{_html.escape(requirement_id)}</a>')
    if evidence.get("reportId"):
        links.append(f'执行报告：{_html.escape(str(evidence["reportId"]))}')
    lines = [
        f"<p><b>失败归因：</b>{_html.escape(str(cause_label))}"
        f"（置信度 {_html.escape(str(draft.get('failureConfidence') or 'low'))}）</p>",
        f"<p><b>失败原因：</b>{_html.escape(str(draft.get('failureReason') or ''))}</p>",
        f"<p><b>判定详情：</b>{_html.escape(str(draft.get('detail') or ''))}</p>",
        f"<p><b>环境：</b>{_html.escape(str(draft.get('environment') or ''))}</p>",
        f"<p><b>关联：</b>{'；'.join(links) if links else '无'}</p>",
    ]
    if evidence.get("traceId"):
        lines.append(f"<p><b>TraceId：</b>{_html.escape(str(evidence['traceId']))}</p>")
    if evidence.get("http") not in (None, ""):
        lines.append(f"<p><b>HTTP：</b>{_html.escape(str(evidence.get('http')))}"
                     f" / code={_html.escape(str(evidence.get('code')))}</p>")
    if evidence.get("execLog"):
        log = "\n".join(str(x) for x in evidence["execLog"][-20:])
        lines.append(f"<pre>{_html.escape(log)}</pre>")
    if evidence.get("screenshot"):
        lines.append(f"<p><b>失败截图：</b>{_html.escape(str(evidence['screenshot']))}</p>")
    return "".join(lines)


def _write_bug_payload(pid: str, item: dict[str, Any], system: dict[str, Any]) -> dict[str, Any]:
    cause = str(item.get("failureCause") or "unknown")
    if cause not in _CAUSE_TYPE:
        cause = "unknown"
    severity = _SEVERITY_NUM.get(str(item.get("severity") or ""), _CAUSE_SEVERITY[cause])
    case_id, requirement_id = str(item.get("caseId") or ""), str(item.get("requirementId") or "")
    payload: dict[str, Any] = {
        "title": f"[{failure_cause.CAUSE_LABELS[cause]}] {item.get('title') or '执行失败'}",
        "severity": severity,
        "pri": _CAUSE_PRI[cause],
        "type": _CAUSE_TYPE[cause],
        "steps": _write_steps(pid, item, system),
        "openedBuild": "trunk",
        "keywords": ",".join(x for x in (case_id, requirement_id, failure_cause.CAUSE_LABELS[cause]) if x),
        "product": _write_product_id(system),
    }
    # 仅使用显式映射到禅道原生对象的 ID，避免把平台编号误当成禅道数字主键。
    for source_key, target_key in (("zentaoCaseId", "case"), ("zentaoStoryId", "story")):
        value = item.get(source_key) or (item.get("evidence") or {}).get(source_key)
        if value:
            payload[target_key] = int(value)
    if system.get("zentaoProjectId"):
        payload["project"] = int(system["zentaoProjectId"])
    if system.get("zentaoExecutionId"):
        payload["execution"] = int(system["zentaoExecutionId"])
    return payload


def _requirement(pid: str, requirement_id: str) -> dict[str, Any] | None:
    """读取平台需求，用于生成禅道原生需求（story）。"""
    if not requirement_id:
        return None
    try:
        from sqlalchemy import select

        from .db import SessionLocal
        from .models import Requirement

        with SessionLocal() as db:
            req = db.scalar(select(Requirement).where(
                Requirement.id == requirement_id, Requirement.project_id == pid))
            if not req:
                return None
            return {
                "id": req.id,
                "title": req.title or req.id,
                "description": req.description or "",
                "priority": req.priority or "P1",
            }
    except Exception:  # noqa: BLE001 —— 需求表不可用时不阻断 BUG 创建
        return None


def _ensure_story(pid: str, draft: dict[str, Any], system: dict[str, Any]) -> int:
    """把平台需求映射为禅道需求，供 BUG/用例的「来源需求」原生关联；失败则退回无原生关联。"""
    requirement_id = str(draft.get("requirementId") or "")
    if not requirement_id:
        return 0
    key = f"{pid}:{requirement_id}"
    mapped = store.get(STORY_MAP, key, pid)
    if mapped and str(mapped.get("systemId")) == str(system.get("id")):
        try:
            return int(mapped.get("zentaoStoryId") or 0)
        except (TypeError, ValueError):
            pass
    req = _requirement(pid, requirement_id)
    if not req:
        return 0
    try:
        product_id = _write_product_id(system)
        title = f"[{requirement_id}] {req['title']}"[:120]
        # 先按标题前缀复用禅道中已存在的需求，避免重复映射时生成重复 story。
        existing = _write_items(_api_call(system, "GET", f"/api.php/v1/products/{product_id}/stories?limit=500"))
        story_id = next((x.get("id") for x in existing
                         if x.get("id") and str(x.get("title") or "").startswith(f"[{requirement_id}]")), None)
        if not story_id:
            description = str(req.get("description") or "").strip()
            spec = "".join(f"<p>{_html.escape(line.strip())}</p>"
                           for line in description.splitlines() if line.strip())
            payload = {
                "title": title,
                "spec": spec or f"<p>{_html.escape(str(req['title']))}</p>",
                "verify": "",
                "category": "feature",
                "pri": _PRI.get(str(req.get("priority") or ""), 3),
                "product": product_id,
                "reviewer": [str(system.get("account") or "admin")],
                "status": "active",
            }
            data = _api_call(system, "POST", f"/api.php/v1/products/{product_id}/stories", json=payload)
            story_id = data.get("id") or (data.get("story") or {}).get("id")
        if not story_id:
            return 0
        store.put(STORY_MAP, key, {
            "id": key, "projectId": pid, "requirementId": requirement_id,
            "systemId": system.get("id"), "zentaoStoryId": str(story_id), "at": now_label(),
        })
        return int(story_id)
    except Exception:  # noqa: BLE001 —— 映射失败不影响 BUG 创建
        return 0


def _ensure_case(pid: str, draft: dict[str, Any], system: dict[str, Any], story_id: int = 0) -> int:
    """把平台用例映射为禅道用例，供 BUG 的「来源用例」原生关联；失败则退回无原生关联。"""
    case_id = str(draft.get("caseId") or "")
    if not case_id:
        return 0
    key = f"{pid}:{case_id}"
    mapped = store.get(CASE_MAP, key, pid)
    if mapped and str(mapped.get("systemId")) == str(system.get("id")):
        try:
            zentao_case_id = int(mapped.get("zentaoCaseId") or 0)
        except (TypeError, ValueError):
            zentao_case_id = 0
        if zentao_case_id and story_id:
            try:
                _api_call(system, "PUT", f"/api.php/v1/testcases/{zentao_case_id}",
                          json={"story": story_id})
            except Exception:  # noqa: BLE001 —— 用例关联需求失败不影响 BUG 创建
                pass
        if zentao_case_id:
            return zentao_case_id
    case = store.get("testCases", case_id, pid) or {}
    if not case:
        return 0
    try:
        product_id = _write_product_id(system)
        steps = case.get("steps") or []
        payload = {
            "title": f"[{case_id}] {case.get('title') or case_id}"[:120],
            "steps": [
                {"name": str(index), "step": str(step), "desc": str(step),
                 "expect": str(case.get("expected") or "")[:500], "type": "step", "parent": 0, "grade": 1}
                for index, step in enumerate(steps, start=1)
            ] or [{"name": "1", "step": str(case.get("precondition") or "执行自动化用例"),
                   "desc": str(case.get("precondition") or "执行自动化用例"),
                   "expect": str(case.get("expected") or "")[:500], "type": "step", "parent": 0, "grade": 1}],
            "type": "feature",
            "product": product_id,
            "module": 0,
            "pri": _PRI.get(str(case.get("priority") or ""), 3),
            "stage": "unittest",
            "keywords": case_id,
        }
        if story_id:
            payload["story"] = story_id
        data = _api_call(system, "POST", f"/api.php/v1/products/{product_id}/testcases", json=payload)
        zentao_case_id = data.get("id") or (data.get("case") or {}).get("id")
        if not zentao_case_id:
            return 0
        store.put(CASE_MAP, key, {
            "id": key, "projectId": pid, "caseId": case_id, "systemId": system.get("id"),
            "zentaoCaseId": str(zentao_case_id), "at": now_label(),
        })
        return int(zentao_case_id)
    except Exception:  # noqa: BLE001 —— 映射失败不影响 BUG 创建
        return 0


def push_draft(pid: str, draft: dict[str, Any], system: dict[str, Any],
               *, collection: str = DRAFTS) -> dict[str, Any]:
    """创建一条禅道 BUG；无论成功失败都回写 externalBug，不抛给调用方。"""
    case_id = str(draft.get("caseId") or "")
    result: dict[str, Any] = {"system": system.get("name"), "systemId": system.get("id"), "at": now_label()}
    try:
        payload = _write_bug_payload(pid, draft, system)
        native_story = _ensure_story(pid, draft, system)
        link_story = payload.get("story") or native_story
        if link_story and not payload.get("story"):
            payload["story"] = int(link_story)
        native_case = _ensure_case(pid, draft, system, int(link_story) if link_story else 0)
        if native_case:
            payload["case"] = native_case
            payload["caseVersion"] = 1
        data = _api_call(system, "POST", f"/api.php/v1/products/{payload['product']}/bugs", json=payload)
        bug_id = data.get("id") or data.get("bugId") or (data.get("bug") or {}).get("id")
        if not bug_id:
            raise RuntimeError(f"禅道返回缺少 BUG 编号：{str(data)[:200]}")
        result.update({"ok": True, "bugId": str(bug_id), "url": _write_bug_url(system, bug_id),
                       "title": payload["title"], "type": payload["type"], "severity": payload["severity"]})
        if link_story:
            result["storyId"] = str(link_story)
        if native_case:
            result["caseId"] = str(native_case)
        draft["externalBug"] = result
        draft["externalPushedAt"] = result["at"]
        draft.pop("externalPushError", None)
    except Exception as exc:  # noqa: BLE001 —— 外部系统故障不影响执行与本地草稿
        result.update({"ok": False, "error": str(exc)[:300]})
        draft["externalBug"] = result
        draft["externalPushError"] = result["error"]
    store.put(collection, draft["id"], draft)
    return result


def auto_submit(pid: str, draft: dict[str, Any]) -> None:
    """执行失败后的自动提单入口：同一条草稿只自动提交一次。"""
    if (draft.get("externalBug") or {}).get("ok"):
        return
    annotate_draft(draft)
    cause = str(draft.get("failureCause") or "unknown")
    for system in systems(pid):
        if not system.get("autoPush", True):
            continue
        if cause == "environment" and not system.get("autoPushEnvironment", True):
            continue
        result = push_draft(pid, draft, system)
        if result.get("ok"):
            return


def push_defect(pid: str, defect: dict[str, Any]) -> dict[str, Any] | None:
    """人工确认缺陷时的兜底推送（草稿阶段未自动提单）。"""
    for system in systems(pid):
        item = {
            **defect,
            "failureCause": defect.get("failureCause") or "unknown",
            "failureCauseLabel": defect.get("failureCauseLabel") or failure_cause.CAUSE_LABELS["unknown"],
            "evidence": {"reportId": defect.get("runId") or ""},
        }
        result = push_draft(pid, item, system, collection="defects")
        if result.get("ok"):
            return result
    return None


def test_connection(system: dict[str, Any]) -> dict[str, Any]:
    """校验登录与产品可用性，供集成中心「测试连接」。"""
    try:
        products = _write_items(_api_call(system, "GET", "/api.php/v1/products"))
        product_id = system.get("productId") or (products[0].get("id") if products else None)
        if not product_id:
            return {"ok": False, "error": "登录成功，但没有可用产品或未配置 productId", "products": products[:10]}
        return {"ok": True, "productId": int(product_id), "products": products[:10]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def annotate_draft(draft: dict[str, Any]) -> None:
    """补算失败归因（草稿可能由旧版本创建，没有 cause 字段）。"""
    if draft.get("failureCause"):
        return
    evidence = draft.get("evidence") or {}
    probe = {
        "verdict": "失败", "detail": draft.get("detail"), "category": draft.get("category"),
        "http": evidence.get("http"), "error": evidence.get("error"),
    }
    source = "ui" if evidence.get("screenshot") or "UI" in str(draft.get("trigger") or "") else "api"
    classified = failure_cause.classify(probe, source=source)
    if classified:
        draft.update({
            "failureCause": classified["cause"], "failureCauseLabel": classified["causeLabel"],
            "failureReason": classified["reason"], "failureConfidence": classified["confidence"],
        })
