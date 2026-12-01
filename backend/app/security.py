"""安全扫描（对照代码分析手册第 5 章）：内置规则 + 可达性/测试标记 + 三维优先级。

范围与边界（随结果返回）：
- **内置规则**（正则）：密钥泄露、SQL 拼接、命令拼接、关闭证书校验、弱加密、危险 eval；
  Java / Python / JS-TS 各一组，规则是可审计的确定性正则，不调用模型；
- **接口可达 / 有无测试**：复用调用图与用例入口（entry_point），对每个问题的所在方法判定；
- **依赖漏洞未启用**：需要访问公开漏洞库（OSV）与依赖清单解析，当前环境不联网检查，
  结果里显式写「依赖漏洞：未检查」，不显示 0 冒充安全；
- **只读源码文本**，不执行仓库代码；扫描器只认已知写法，业务逻辑漏洞（越权、算错金额）扫不出来。
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import callgraph, task_runner
from .logic import now_label
from .store import store
from .trace_models import TraceCodeArtifact

SCANS = "security_scans"
IGNORES = "security_ignores"

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}
EXCLUDE_DIRS = {".git", "node_modules", "target", "build", "dist", "out", ".idea", ".next", "coverage", "venv", ".venv", "__pycache__"}
TEXT_EXTS = {".java", ".kt", ".py", ".js", ".jsx", ".ts", ".tsx", ".vue", ".yml", ".yaml",
             ".properties", ".xml", ".json", ".env", ".sh", ".conf", ".ini"}
MAX_FILE_BYTES = 1024 * 1024
MAX_FILES = 20000

# 规则：id / 标题 / 严重度 / 类别 / 适用扩展名 / 正则 / 建议
RULES: list[dict[str, Any]] = [
    {
        "id": "secret-aws-ak", "title": "疑似 AWS Access Key", "severity": "high", "category": "密钥泄露",
        "exts": None, "regex": r"AKIA[0-9A-Z]{16}",
        "advice": "已提交的密钥视为泄露：先作废，再换新，不要只删代码。",
    },
    {
        "id": "secret-private-key", "title": "私钥文件内容", "severity": "high", "category": "密钥泄露",
        "exts": None, "regex": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
        "advice": "私钥不应进入仓库；作废并改为密钥托管。",
    },
    {
        "id": "secret-generic", "title": "疑似硬编码口令/令牌", "severity": "medium", "category": "密钥泄露",
        "exts": None,
        "regex": r"(?i)(password|passwd|pwd|secret|token|api[_-]?key)\s*[:=]\s*[\"'][^\"'$\\s]{8,}[\"']",
        "advice": "确认是否为真实凭据；改为环境变量或配置中心，并作废旧值。",
    },
    {
        "id": "java-sql-concat", "title": "SQL 语句字符串拼接（注入风险）", "severity": "high", "category": "不安全写法",
        "exts": {".java", ".kt"},
        "regex": r"(?i)(?:execute(?:Query|Update)?|prepareStatement|createQuery)\s*\(\s*(?:\"[^\"]*\"\s*\+|.*\+\s*\")|\"\s*(?:select|insert|update|delete)\s[^\"]*\"\s*\+",
        "advice": "改用参数化查询（PreparedStatement 占位符 / JPA 参数绑定）。",
    },
    {
        "id": "java-tls-disable", "title": "关闭证书校验", "severity": "high", "category": "不安全写法",
        "exts": {".java", ".kt"},
        "regex": r"TrustAllCerts|NoopHostnameVerifier|ALLOW_ALL_HOSTNAME_VERIFIER|setHostnameVerifier\s*\(\s*\(|checkServerTrusted\s*\([^)]*\)\s*\{\s*\}",
        "advice": "恢复标准证书校验；测试环境也不要全局关闭。",
    },
    {
        "id": "java-cmd-concat", "title": "命令执行拼接参数", "severity": "high", "category": "不安全写法",
        "exts": {".java", ".kt"},
        "regex": r"Runtime\.getRuntime\(\)\.exec\s*\([^)]*\+",
        "advice": "改为参数数组形式（如 ProcessBuilder），并对输入做白名单校验。",
    },
    {
        "id": "java-weak-crypto", "title": "使用弱哈希/加密算法", "severity": "medium", "category": "不安全写法",
        "exts": {".java", ".kt"},
        "regex": r"MessageDigest\.getInstance\s*\(\s*[\"'](?:MD5|SHA-?1)[\"']|Cipher\.getInstance\s*\(\s*[\"']DES",
        "advice": "改用 SHA-256 及以上 / AES-GCM。",
    },
    {
        "id": "py-sql-format", "title": "SQL 语句由 f-string 或 % 拼接", "severity": "high", "category": "不安全写法",
        "exts": {".py"},
        "regex": r"execute\s*\(\s*f[\"']|execute\s*\(\s*[\"'][^\"']*[\"']\s*%",
        "advice": "改用参数化查询（cursor.execute(sql, params)）。",
    },
    {
        "id": "py-danger-eval", "title": "使用 eval/exec", "severity": "medium", "category": "不安全写法",
        "exts": {".py"},
        "regex": r"(?<![.\w])(?:eval|exec)\s*\(",
        "advice": "确认输入来源；避免对不可信内容求值。",
    },
    {
        "id": "js-tls-disable", "title": "关闭 Node/前端请求的证书校验", "severity": "high", "category": "不安全写法",
        "exts": {".js", ".jsx", ".ts", ".tsx", ".vue"},
        "regex": r"rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*[\"']?0",
        "advice": "恢复证书校验；测试环境用受信 CA 而非关闭校验。",
    },
    {
        "id": "js-danger-eval", "title": "使用 eval / new Function", "severity": "medium", "category": "不安全写法",
        "exts": {".js", ".jsx", ".ts", ".tsx", ".vue"},
        "regex": r"(?<![.\w])eval\s*\(|new\s+Function\s*\(",
        "advice": "避免对不可信内容求值；改用显式解析。",
    },
]


def _files(root: Path) -> list[Path]:
    out: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file() or any(part in EXCLUDE_DIRS for part in path.parts):
            continue
        if path.suffix.lower() in TEXT_EXTS:
            out.append(path)
            if len(out) >= MAX_FILES:
                break
    return out


def _fingerprint(rule_id: str, rel: str, match: str) -> str:
    return hashlib.sha1(f"{rule_id}|{rel}|{match.strip()}".encode("utf-8")).hexdigest()[:16]


def _method_at(file_methods: list[dict[str, Any]], line: int) -> dict[str, Any] | None:
    """按「当前源码」解析出的方法区间定位，避免调用图滞后导致行号错位。"""
    for method in file_methods:
        if method.get("line", 0) <= line <= (method.get("endLine") or method.get("line", 0)):
            return method
    return None


def _annotate(findings: list[dict[str, Any]], root: Path,
              methods: dict[str, dict[str, Any]], entry_points: dict[str, str]) -> list[dict[str, Any]]:
    """统一补齐：所在方法、接口可达、测试标记、代码片段、指纹。"""
    line_cache: dict[str, list[str]] = {}
    method_cache: dict[str, list[dict[str, Any]]] = {}
    ancestor_cache: dict[str, dict[str, dict[str, Any]]] = {}
    for item in findings:
        rel = item.get("file", "")
        if rel not in line_cache:
            try:
                text = (root / rel).read_text(encoding="utf-8", errors="ignore")
                line_cache[rel] = text.splitlines()
                method_cache[rel] = (callgraph.parse_methods(text, rel)
                                     if rel.endswith((".java", ".kt")) else [])
            except OSError:
                line_cache[rel] = []
                method_cache[rel] = []
        lines = line_cache[rel]
        line = int(item.get("line") or 1)
        if not item.get("snippet") and 0 < line <= len(lines):
            item["snippet"] = lines[line - 1].strip()[:200]

        fresh = _method_at(method_cache[rel], line)
        method = methods.get(fresh["id"]) if fresh else None
        item["method"] = fresh["id"] if fresh else ""
        item["reachable"] = False
        item["testStatus"] = "none"
        if method:
            item["testStatus"] = ("direct" if method.get("directTest")
                                  else "indirect" if method.get("covered") else "none")
            if fresh["id"] in entry_points.values():
                item["reachable"] = True
            else:
                ancestors = ancestor_cache.get(fresh["id"])
                if ancestors is None:
                    ancestors = callgraph.ancestors(methods, [fresh["id"]])
                    ancestor_cache[fresh["id"]] = ancestors
                item["reachable"] = any(a in entry_points.values() for a in ancestors)
        item.setdefault("tool", "builtin")
        item.setdefault("fingerprint", _fingerprint(
            item.get("ruleId", "?"), rel, f"{line}:{item.get('title', '')}"))
    return findings


TOOL_PRIORITY = {"builtin": 0, "gitleaks": 1, "bandit": 2, "opengrep": 3}


def _merge_by_location(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一文件同一行的问题合并：保留优先级最高的一条，其余记入「其他扫描器也报了」。"""
    groups: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for item in findings:
        groups.setdefault((item["file"], item["line"]), []).append(item)
    merged: list[dict[str, Any]] = []
    for items in groups.values():
        items.sort(key=lambda x: TOOL_PRIORITY.get(x.get("tool", "builtin"), 9))
        primary = dict(items[0])
        primary["alsoReportedBy"] = sorted({i.get("ruleId", "") for i in items[1:] if i.get("ruleId")})
        rank = {"low": 1, "medium": 2, "high": 3}
        primary["severity"] = max((i.get("severity", "low") for i in items),
                                  key=lambda sev: rank.get(sev, 0))
        merged.append(primary)
    return merged


def scan_repo(root: Path, methods: dict[str, dict[str, Any]],
              entry_points: dict[str, str], *, include_tools: bool = True) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """扫描并标注：内置规则 + 第三方工具（可用则运行）。返回 (findings, 工具状态)。"""
    raw: list[dict[str, Any]] = []
    for path in _files(root):
        rel = path.relative_to(root).as_posix()
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for rule in RULES:
            exts = rule["exts"]
            if exts and path.suffix.lower() not in exts:
                continue
            pattern = re.compile(rule["regex"])
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                raw.append({
                    "fingerprint": _fingerprint(rule["id"], rel, match.group(0)),
                    "ruleId": rule["id"], "tool": "builtin", "title": rule["title"],
                    "severity": rule["severity"], "category": rule["category"],
                    "advice": rule["advice"], "file": rel, "line": line, "snippet": "",
                })

    tool_status: list[dict[str, Any]] = []
    if include_tools:
        from . import security_tools

        tool_findings, tool_status = security_tools.run_all(root)
        raw.extend(tool_findings)

    annotated = _annotate(raw, root, methods, entry_points)
    merged = _merge_by_location(annotated)
    ranked = sorted(
        merged,
        key=lambda f: (-SEVERITY_RANK.get(f["severity"], 0), -int(f["reachable"]),
                       {"none": 0, "indirect": 1, "direct": 2}[f["testStatus"]], f["file"], f["line"]),
    )
    for item in ranked:
        item["critical"] = item["severity"] == "high" and item["reachable"] and item["testStatus"] == "none"
    return ranked, tool_status


def summarize(findings: list[dict[str, Any]], tool_status: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    by_tool: dict[str, int] = {}
    for item in findings:
        by_tool[item.get("tool", "builtin")] = by_tool.get(item.get("tool", "builtin"), 0) + 1
    return {
        "total": len(findings),
        "byTool": by_tool,
        "tools": tool_status or [],
        "critical": sum(1 for f in findings if f["critical"]),
        "bySeverity": {s: sum(1 for f in findings if f["severity"] == s) for s in ("high", "medium", "low")},
        "reachable": sum(1 for f in findings if f["reachable"]),
        "untested": sum(1 for f in findings if f["testStatus"] == "none"),
        "dependencies": "未检查：依赖漏洞需要访问公开漏洞库并解析依赖清单，当前环境未启用（不显示 0 冒充安全）",
        "note": "内置正则规则（密钥/SQL 拼接/命令拼接/关闭证书校验/弱加密/危险 eval）；只认已知写法，业务逻辑漏洞需靠用例。",
    }


def _ignores(pid: str) -> dict[str, dict[str, Any]]:
    return {item["fingerprint"]: item for item in store.all(IGNORES, pid)}


def save_scan(pid: str, repo: dict[str, Any], findings: list[dict[str, Any]],
              tool_status: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    seq = len(store.all(SCANS, pid)) + 1
    ignores = _ignores(pid)
    active = [f for f in findings if f["fingerprint"] not in ignores]
    doc = {
        "id": f"SEC-{seq}", "projectId": pid, "repoId": repo["id"], "repoName": repo.get("name", ""),
        "generatedAt": now_label(), "findings": active,
        "ignoredCount": len(findings) - len(active),
        "stats": summarize(active, tool_status),
    }
    store.put(SCANS, doc["id"], doc)
    for old in store.all(SCANS, pid)[:-20]:
        store.delete(SCANS, old["id"])
    return doc


def latest(pid: str, repo_id: str = "") -> dict[str, Any] | None:
    docs = list(reversed(store.all(SCANS, pid)))
    if repo_id:
        docs = [d for d in docs if d.get("repoId") == repo_id]
    return docs[0] if docs else None


def ignore_finding(pid: str, scan_id: str, fingerprint: str, *, actor: str, reason: str = "") -> dict[str, Any]:
    scan = store.get(SCANS, scan_id, pid)
    if not scan:
        raise HTTPException(404, "扫描结果不存在")
    finding = next((f for f in scan.get("findings") or [] if f["fingerprint"] == fingerprint), None)
    if not finding:
        raise HTTPException(404, "该问题不存在（可能已被标记）")
    store.put(IGNORES, f"{pid}-{fingerprint}", {
        "id": f"{pid}-{fingerprint}", "projectId": pid, "fingerprint": fingerprint,
        "ruleId": finding["ruleId"], "file": finding["file"], "line": finding["line"],
        "reason": reason, "by": actor, "at": now_label(),
    })
    scan["findings"] = [f for f in scan["findings"] if f["fingerprint"] != fingerprint]
    scan["ignoredCount"] = int(scan.get("ignoredCount", 0)) + 1
    scan["stats"] = summarize(scan["findings"])
    store.put(SCANS, scan_id, scan)
    return scan


def scan_executor(task: dict, report) -> str:
    from . import repos as repos_service
    from .db import SessionLocal

    pid = task["projectId"]
    repo = repos_service.get_repo(pid, str((task.get("payload") or {}).get("repoId")))
    if repo.get("status") != "已就绪":
        raise RuntimeError("仓库未就绪：请先在「仓库接入」完成克隆")
    root = Path(repo["path"])
    if not root.is_dir():
        raise RuntimeError(f"仓库目录不存在：{root}")
    report(15, f"扫描源码：{repo['name']}")

    graph = callgraph.get_graph(pid, repo["id"])
    methods = (graph or {}).get("methods") or {}
    with SessionLocal() as db:
        artifacts = db.scalars(
            select(TraceCodeArtifact).where(
                TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")
        ).all()
        entry_points = {a.entry_point: a.entry_point for a in artifacts
                        if a.entry_point and a.entry_point in methods}
    report(50, f"规则匹配：{len(RULES)} 条规则")
    report(70, "运行已安装的第三方工具（gitleaks / bandit / opengrep）")
    findings, tool_status = scan_repo(root, methods, entry_points)
    doc = save_scan(pid, repo, findings, tool_status)
    stats = doc["stats"]
    tools_ok = [t["id"] for t in tool_status if t.get("available")]
    tools_missing = [t["id"] for t in tool_status if not t.get("available")]
    return (f"{stats['total']} 个问题（最要紧 {stats['critical']}，高危 {stats['bySeverity']['high']}，"
            f"接口可达 {stats['reachable']}，未测试 {stats['untested']}）；"
            f"已用工具 {'/'.join(tools_ok) or '无'}；未安装 {'/'.join(tools_missing) or '无'}；依赖漏洞未检查")


task_runner.register("security_scan", scan_executor)