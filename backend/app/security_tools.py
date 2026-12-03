"""第三方安全工具适配层（对照手册第 5 章：gitleaks / bandit / opengrep）。

原则：
- **可用则运行、不可用如实标注**：工具不存在时不伪造结果，状态里写明「未安装」；
- 只读源码，不执行仓库代码；gitleaks 只保留规则与位置，**丢弃命中的密钥内容**；
- 输出统一为内部 finding 结构，由 security 模块补充「接口可达 / 有无测试 / 优先级」；
- 每个工具有超时与失败原因，失败不拖垮整体扫描。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

TOOL_TIMEOUT = 180
RULES_DIR = Path(__file__).resolve().parent.parent / "security_rules"
SEVERITY_MAP = {"HIGH": "high", "MEDIUM": "medium", "LOW": "low",
                "ERROR": "high", "WARNING": "medium", "INFO": "low"}


def _which(name: str) -> str | None:
    """优先 PATH；其次当前虚拟环境的 bin（semgrep 等 pip 工具装在这里）。"""
    found = shutil.which(name)
    if found:
        return found
    candidate = Path(sys.executable).parent / name
    return str(candidate) if candidate.exists() else None


def available_tools() -> list[dict[str, Any]]:
    """工具可用性探测（bandit 走当前虚拟环境的 python -m bandit）。"""
    from .subprocess_env import broker_free_env

    bandit_ok = False
    try:
        proc = subprocess.run([sys.executable, "-m", "bandit", "--version"],
                              capture_output=True, text=True, timeout=20,
                              env=broker_free_env())
        bandit_ok = proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        bandit_ok = False
    return [
        {"id": "gitleaks", "name": "gitleaks（密钥）", "available": _which("gitleaks") is not None,
         "detail": "检测写死在代码/历史里的密钥" if _which("gitleaks") else "未安装：brew install gitleaks"},
        {"id": "bandit", "name": "bandit（Python 安全）", "available": bandit_ok,
         "detail": "Python 常见不安全写法" if bandit_ok else "未安装：uv pip install bandit"},
        {"id": "opengrep", "name": "opengrep/semgrep（多语言规则）", "available": bool(_which("opengrep") or _which("semgrep")),
         "detail": "多语言安全规则" if (_which("opengrep") or _which("semgrep")) else "未安装：opengrep 官方安装包或 pip install semgrep"},
    ]


def parse_gitleaks(payload: str, root: Path) -> list[dict[str, Any]]:
    """gitleaks JSON（数组）→ 内部 finding。密钥内容不保留。"""
    try:
        data = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return []
    findings: list[dict[str, Any]] = []
    for item in data if isinstance(data, list) else []:
        raw = str(item.get("File") or "")
        rel = raw.lstrip("./")
        try:
            rel = str(Path(raw).resolve().relative_to(root.resolve()))
        except (ValueError, OSError):
            pass
        line = int(item.get("StartLine") or 1)
        findings.append({
            "ruleId": f"gitleaks:{item.get('RuleID') or 'secret'}", "tool": "gitleaks",
            "title": f"疑似密钥泄露（{item.get('RuleID') or 'secret'}）", "severity": "high",
            "category": "密钥泄露", "advice": "作废并更换密钥；只删代码不够，历史中的也算泄露。",
            "file": rel, "line": line, "snippet": "",
        })
    return findings


def parse_bandit(payload: str, root: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(payload or "{}")
    except json.JSONDecodeError:
        return []
    findings: list[dict[str, Any]] = []
    for item in data.get("results") or []:
        filename = str(item.get("filename") or "")
        rel = filename
        try:
            rel = str(Path(filename).resolve().relative_to(root.resolve()))
        except (ValueError, OSError):
            pass
        severity = SEVERITY_MAP.get(str(item.get("issue_severity") or "").upper(), "medium")
        findings.append({
            "ruleId": f"bandit:{item.get('test_id') or 'B000'}", "tool": "bandit",
            "title": str(item.get("test_name") or "Python 安全问题"),
            "severity": severity, "category": "不安全写法",
            "advice": str(item.get("issue_text") or "")[:300],
            "file": rel, "line": int(item.get("line_number") or 1), "snippet": "",
        })
    return findings


def parse_opengrep(payload: str, root: Path) -> list[dict[str, Any]]:
    """semgrep/opengrep JSON → 内部 finding。"""
    try:
        data = json.loads(payload or "{}")
    except json.JSONDecodeError:
        return []
    findings: list[dict[str, Any]] = []
    for item in data.get("results") or []:
        rel = str(item.get("path") or "").lstrip("./")
        line = int(((item.get("start") or {}).get("line")) or 1)
        check = item.get("check_id") or "rule"
        severity = SEVERITY_MAP.get(str((item.get("extra") or {}).get("severity") or "").upper(), "medium")
        findings.append({
            "ruleId": f"opengrep:{check}", "tool": "opengrep",
            "title": str((item.get("extra") or {}).get("message") or check)[:200],
            "severity": severity, "category": "不安全写法",
            "advice": str((item.get("extra") or {}).get("message") or "")[:300],
            "file": rel, "line": line, "snippet": "",
        })
    return findings


def _run(cmd: list[str], root: Path) -> tuple[str, str, int]:
    from .subprocess_env import broker_free_env

    env = broker_free_env()
    env.update({"SEMGREP_SEND_METRICS": "off", "SEMGREP_ENABLE_VERSION_CHECK": "0"})
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TOOL_TIMEOUT,
                          cwd=str(root), env=env)
    return proc.stdout, proc.stderr, proc.returncode


def run_gitleaks(root: Path) -> tuple[list[dict[str, Any]], str]:
    binary = _which("gitleaks")
    if not binary:
        return [], "未安装"
    with tempfile.NamedTemporaryFile("r", suffix=".json", delete=False) as handle:
        report = handle.name
    try:
        # 新版本用 dir 子命令；旧版本用 detect。两种都尝试。
        for cmd in ([binary, "dir", str(root), "--report-format", "json", "--report-path", report, "--no-banner"],
                    [binary, "detect", "--source", str(root), "--report-format", "json",
                     "--report-path", report, "--no-banner", "--no-git"]):
            try:
                stdout, stderr, code = _run(cmd, root)
            except subprocess.TimeoutExpired:
                return [], f"超时（>{TOOL_TIMEOUT}s）"
            text = ""
            try:
                text = Path(report).read_text(encoding="utf-8")
            except OSError:
                text = stdout
            findings = parse_gitleaks(text, root)
            # gitleaks 发现泄露时退出码为 1；只有非 0/1 且无结果才视为失败
            if findings or code in (0, 1):
                return findings, ""
            return [], (stderr.strip() or "命令执行失败")[:200]
        return [], "命令执行失败"
    finally:
        try:
            Path(report).unlink()
        except OSError:
            pass


def run_bandit(root: Path) -> tuple[list[dict[str, Any]], str]:
    try:
        stdout, stderr, code = _run([sys.executable, "-m", "bandit", "-r", str(root), "-f", "json", "-q"], root)
    except subprocess.TimeoutExpired:
        return [], f"超时（>{TOOL_TIMEOUT}s）"
    findings = parse_bandit(stdout, root)
    # bandit 发现问题时退出码为 1
    if findings or code in (0, 1):
        return findings, ""
    return [], (stderr.strip() or "bandit 执行失败")[:200]


def run_opengrep(root: Path) -> tuple[list[dict[str, Any]], str]:
    binary = _which("opengrep") or _which("semgrep")
    if not binary:
        return [], "未安装"
    # 使用仓库内自带的本地规则（不访问规则仓库网络）
    config = RULES_DIR if RULES_DIR.is_dir() else None
    if config is None:
        return [], "缺少本地规则目录 security_rules/"
    try:
        stdout, stderr, code = _run([binary, "scan", "--json", "--quiet", "--config", str(config), str(root)], root)
    except subprocess.TimeoutExpired:
        return [], f"超时（>{TOOL_TIMEOUT}s）"
    findings = parse_opengrep(stdout, root)
    if findings or code == 0:
        return findings, ""
    return [], (stderr.strip() or "opengrep 执行失败")[:200]


RUNNERS: dict[str, Callable[[Path], tuple[list[dict[str, Any]], str]]] = {
    "gitleaks": run_gitleaks,
    "bandit": run_bandit,
    "opengrep": run_opengrep,
}


def run_all(root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """运行所有已安装工具，返回 (findings, 工具状态)。失败原因随状态返回。"""
    findings: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    for tool in available_tools():
        if not tool["available"]:
            statuses.append({**tool, "count": 0, "error": ""})
            continue
        try:
            items, error = RUNNERS[tool["id"]](root)
        except Exception as exc:  # noqa: BLE001 —— 单工具异常不影响其他工具
            items, error = [], f"{type(exc).__name__}: {exc}"[:200]
        findings.extend(items)
        statuses.append({**tool, "count": len(items), "error": error})
    return findings, statuses