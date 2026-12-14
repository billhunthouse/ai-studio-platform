"""统一安全扫描能力：平台公共原子能力。

场景：
- skill_package  Skill 包静态扫描（脚本风险/恶意代码/硬编码密钥/依赖漏洞/越权逻辑）
- mcp_service    MCP 远程服务扫描（接口安全/注入/敏感返回/权限控制/证书风险）
- flow_content   流程内容扫描（敏感信息/不合规内容）

漏洞分级：critical(高危) / major(中危) / minor(低危) / info(提示)
准入：高危阻断；中低危可走风险确认豁免（scanExemptions 集合留存审批记录）。
"""
from __future__ import annotations

import hashlib
import re
import secrets
import ssl
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from .store import store

REPORTS = "scanReports"
EXEMPTIONS = "scanExemptions"
SCANNER_VERSION = "1.0.0"

LEVEL_LABEL = {"critical": "高危", "major": "中危", "minor": "低危", "info": "提示"}

# ---------------------------------------------------------------- patterns
SECRET_PATTERNS: list[tuple[str, str, str, str]] = [
    (r"AKIA[0-9A-Z]{16}", "critical", "hardcoded_secret", "疑似硬编码云厂商 AccessKey"),
    (r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", "critical", "hardcoded_secret", "硬编码私钥"),
    (r"sk-[A-Za-z0-9]{20,}", "critical", "hardcoded_secret", "疑似硬编码大模型 API Key"),
    (r"(?i)(api[_-]?key|secret|token|password|passwd)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]",
     "critical", "hardcoded_secret", "疑似硬编码密钥/口令"),
]

DANGEROUS_CALLS: list[tuple[str, str, str, str]] = [
    (r"\bos\.system\s*\(", "critical", "script_risk", "调用 os.system 执行系统命令"),
    (r"\bsubprocess\.(run|call|Popen|check_output)", "major", "script_risk", "调用 subprocess 执行子进程"),
    (r"(?<![\w.])eval\s*\(|(?<![\w.])exec\s*\(", "major", "script_risk", "使用 eval/exec 动态执行代码"),
    (r"\bsocket\.socket\s*\(", "major", "script_risk", "使用原始 socket 网络外联"),
    (r"\brm\s+-rf\s", "major", "script_risk", "存在递归删除命令"),
    (r"\bbase64\.b64decode", "minor", "malicious_code", "存在 base64 解码（可能用于混淆载荷）"),
    (r"(?i)(curl|wget)\s+[^\n]*\|\s*(sh|bash)", "critical", "malicious_code", "下载并直接执行远程脚本"),
]

DEP_CVE: list[tuple[str, str, str, str]] = [
    ("requests==2.19", "major", "CVE-2018-18074", "requests 2.19 存在重定向凭据泄露"),
    ("urllib3==1.24", "major", "CVE-2019-11324", "urllib3 1.24.x 存在证书校验缺陷"),
    ("pyyaml<5.4", "major", "CVE-2020-14343", "PyYAML <5.4 存在反序列化代码执行"),
    ("jinja2<2.11.3", "minor", "CVE-2020-28493", "Jinja2 老版本存在 XSS 缺陷"),
    ("log4j", "major", "CVE-2021-44228", "Log4j2 远程代码执行（Log4Shell）"),
]

AUTH_BYPASS_HINTS: list[tuple[str, str, str]] = [
    (r"(?i)delete[_\s]?(user|all|database)", "major", "越权逻辑风险：存在高危删除操作且未见鉴权说明"),
    (r"/admin/", "minor", "越权逻辑风险：涉及管理端路径，请确认有权限校验"),
]

PII_PATTERNS: list[tuple[str, str, str, str]] = [
    (r"(?<!\d)1[3-9]\d{9}(?!\d)", "major", "pii", "内容包含手机号"),
    (r"(?<!\d)\d{17}[\dXx](?!\d)", "major", "pii", "内容包含身份证号"),
    (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "minor", "pii", "内容包含邮箱地址"),
    (r"(?<!\d)(?:62|4\d{3}|5[1-5]\d{2})\d{12,15}(?!\d)", "major", "pii", "内容包含疑似银行卡号"),
]

COMPLIANCE_WORDS = ["赌博", "博彩", "洗钱", "走私", "枪支", "毒品"]

SENSITIVE_RESPONSE_PATTERNS = SECRET_PATTERNS + PII_PATTERNS[:2]


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _fingerprint(vuln_type: str, title: str, location: str) -> str:
    raw = f"{vuln_type}|{title}|{location}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _finding(level: str, vuln_type: str, title: str, detail: str, suggestion: str, location: str = "") -> dict[str, Any]:
    return {
        "vulnId": f"V-{secrets.token_hex(4)}",
        "level": level,
        "levelLabel": LEVEL_LABEL[level],
        "type": vuln_type,
        "title": title,
        "detail": detail,
        "suggestion": suggestion,
        "location": location,
        "fingerprint": _fingerprint(vuln_type, title, location or detail[:64]),
        "exempted": False,
    }


# ---------------------------------------------------------------- content scanning
def _scan_text(content: str, *, include_code: bool, include_pii: bool) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    lines = content.splitlines()

    def locate(pattern: str) -> str:
        rx = re.compile(pattern)
        for idx, line in enumerate(lines, start=1):
            if rx.search(line):
                return f"第 {idx} 行"
        return ""

    for pattern, level, vtype, title in SECRET_PATTERNS:
        if re.search(pattern, content):
            findings.append(_finding(level, vtype, title, f"命中特征 `{pattern}`", "移除硬编码密钥，改用密管/环境变量注入", locate(pattern)))

    if include_code:
        for pattern, level, vtype, title in DANGEROUS_CALLS:
            if re.search(pattern, content):
                findings.append(_finding(level, vtype, title, f"命中特征 `{pattern}`", "消除危险调用，或加白名单审批并补充安全说明", locate(pattern)))
        lowered = content.lower()
        for dep, level, cve, title in DEP_CVE:
            if dep in lowered:
                findings.append(_finding(level, "dependency_vuln", f"{title}（{cve}）", f"依赖声明命中 `{dep}`", "升级依赖到安全版本", "依赖清单"))
        has_auth_hint = bool(re.search(r"(?i)auth|permission|token|鉴权|权限", content))
        for pattern, level, title in AUTH_BYPASS_HINTS:
            if re.search(pattern, content) and not has_auth_hint:
                findings.append(_finding(level, "privilege_logic", title, f"命中特征 `{pattern}` 且未发现鉴权相关说明", "补充调用方身份与权限校验逻辑"))

    if include_pii:
        for pattern, level, vtype, title in PII_PATTERNS:
            if re.search(pattern, content):
                findings.append(_finding(level, vtype, title, "命中敏感个人信息特征", "脱敏或移除敏感信息后再提交", locate(pattern)))
        for word in COMPLIANCE_WORDS:
            if word in content:
                findings.append(_finding("major", "compliance", f"内容包含不合规词「{word}」", "命中合规词库", "移除或改写不合规内容"))
    return findings


def scan_skill_package(content: str, meta: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Skill 包扫描：脚本风险、恶意代码、硬编码密钥、依赖漏洞、越权逻辑。"""
    findings = _scan_text(content, include_code=True, include_pii=False)
    if meta and meta.get("category") == "spec" and not (meta.get("rules") or meta.get("prompt")):
        findings.append(_finding("minor", "integrity", "规范类 Skill 缺少规则或 prompt 定义",
                                 "规范类 Skill 必须包含 rules 或 prompt 模板", "补充机器可识别规则定义"))
    return findings


def scan_flow_content(content: str) -> list[dict[str, Any]]:
    """流程内容扫描：需求/用例/脚本中的敏感信息与不合规内容。"""
    return _scan_text(content, include_code=False, include_pii=True)


def scan_mcp_service(endpoint: str, auth_type: str = "none") -> list[dict[str, Any]]:
    """MCP 远程服务扫描：接口安全、敏感返回、权限控制、证书风险。探测失败降级为提示项。"""
    findings: list[dict[str, Any]] = []
    if endpoint.startswith(("npx://", "uvx://", "stdio://")):
        # stdio 本地服务：无远程端点可探测，转为依赖供应链静态检查
        package = endpoint.split("://", 1)[1]
        findings.append(_finding("info", "dependency", "stdio 本地服务，跳过远程接口探测", package,
                                 "由平台在沙箱内启动，调用经统一网关代理与审计"))
        if not any(ch.isdigit() for ch in package.rsplit("/", 1)[-1]):
            findings.append(_finding("minor", "dependency", "依赖未固定版本（供应链漂移风险）", package,
                                     "锁定版本号或镜像摘要后再上架"))
        return findings
    if not endpoint.startswith(("http://", "https://")):
        findings.append(_finding("major", "endpoint", "服务地址不是合法 HTTP(S) URL", endpoint, "使用合法的 https 地址"))
        return findings
    if endpoint.startswith("http://"):
        findings.append(_finding("major", "certificate", "服务使用明文 HTTP", endpoint, "改用 HTTPS 并配置有效证书"))

    body_sample = ""
    try:
        from .net_policy import checked_get
        resp = checked_get(endpoint, timeout=5.0)
        body_sample = resp.text[:20000]
        if resp.status_code in (401, 403) and auth_type == "none":
            findings.append(_finding("info", "auth", "服务要求鉴权但未声明凭证类型",
                                     f"HTTP {resp.status_code}", "在注册信息中声明 authType 并配置凭证"))
        elif resp.status_code == 200 and auth_type == "none":
            findings.append(_finding("major", "auth", "服务未鉴权即可访问",
                                     f"GET {endpoint} 返回 200 且 authType=none", "为服务启用鉴权（apikey/oauth2/mtls）"))
    except Exception as exc:  # noqa: BLE001
        findings.append(_finding("info", "reachability", "扫描环境无法连通服务，远程项未完整执行",
                                 str(exc)[:200], "请在可达网络环境重新触发扫描"))

    for pattern, level, vtype, title in SENSITIVE_RESPONSE_PATTERNS:
        if body_sample and re.search(pattern, body_sample):
            findings.append(_finding(level, "sensitive_response", f"响应体{title}", "在服务返回内容中命中敏感特征", "对响应做脱敏过滤"))

    if endpoint.startswith("https://"):
        try:
            host = re.sub(r"^https://", "", endpoint).split("/")[0].split(":")[0]
            ctx = ssl.create_default_context()
            with ctx.wrap_socket(__import__("socket").create_connection((host, 443), timeout=5), server_hostname=host) as sock:
                cert = sock.getpeercert()
                not_after = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z")
                days_left = (not_after - datetime.utcnow()).days
                if days_left < 0:
                    findings.append(_finding("critical", "certificate", "TLS 证书已过期", f"过期 {-days_left} 天", "立即更换证书"))
                elif days_left < 30:
                    findings.append(_finding("minor", "certificate", "TLS 证书即将过期", f"剩余 {days_left} 天", "提前续期证书"))
        except Exception:  # noqa: BLE001
            findings.append(_finding("major", "certificate", "TLS 证书校验失败（可能自签或链不完整）", host if 'host' in dir() else endpoint, "使用受信 CA 签发的证书"))
    return findings


# ---------------------------------------------------------------- verdict & exemption
def summarize(findings: list[dict[str, Any]]) -> dict[str, int]:
    return {level: sum(1 for f in findings if f["level"] == level) for level in ("critical", "major", "minor", "info")}


def active_exemptions() -> list[dict[str, Any]]:
    now = _now()
    return [e for e in store.all(EXEMPTIONS) if e.get("expiresAt", "9999") > now]


def apply_exemptions(findings: list[dict[str, Any]], target_key: str) -> None:
    exempted_fps = {e["fingerprint"] for e in active_exemptions() if e.get("targetKey") == target_key}
    for finding in findings:
        if finding["fingerprint"] in exempted_fps and finding["level"] in ("major", "minor"):
            finding["exempted"] = True


def verdict_of(findings: list[dict[str, Any]]) -> str:
    if any(f["type"] == "reachability" for f in findings):
        return "blocked"
    if any(f["level"] == "critical" and not f["exempted"] for f in findings):
        return "blocked"
    if any(f["exempted"] for f in findings):
        return "exempted"
    return "passed"


def run_scan(scene: str, target_ref: dict[str, Any], content: str = "", meta: dict[str, Any] | None = None,
             actor: str = "system") -> dict[str, Any]:
    """执行一次扫描并落库报告，返回报告文档。"""
    started = time.time()
    if scene == "skill_package":
        findings = scan_skill_package(content, meta)
    elif scene == "mcp_service":
        findings = scan_mcp_service(str(target_ref.get("endpoint", "")), str(target_ref.get("authType", "none")))
    elif scene == "flow_content":
        findings = scan_flow_content(content)
    else:
        raise ValueError(f"未知扫描场景：{scene}")

    target_key = f"{scene}:{target_ref.get('id') or target_ref.get('name') or 'unknown'}"
    apply_exemptions(findings, target_key)
    report = {
        "id": f"SR-{secrets.token_hex(5)}",
        "scene": scene,
        "targetRef": target_ref,
        "targetKey": target_key,
        "verdict": verdict_of(findings),
        "summary": summarize(findings),
        "findings": findings,
        "scannerVersion": SCANNER_VERSION,
        "durationMs": int((time.time() - started) * 1000),
        "createdBy": actor,
        "createdAt": _now(),
    }
    store.put(REPORTS, report["id"], report)
    return report


def add_exemption(fingerprint: str, target_key: str, reason: str, applicant: str, approver: str, days: int = 90) -> dict[str, Any]:
    record = {
        "id": f"EX-{secrets.token_hex(5)}",
        "fingerprint": fingerprint,
        "targetKey": target_key,
        "reason": reason,
        "applicant": applicant,
        "approver": approver,
        "createdAt": _now(),
        "expiresAt": (datetime.now(timezone.utc).astimezone() + timedelta(days=days)).isoformat(timespec="seconds"),
    }
    store.put(EXEMPTIONS, record["id"], record)
    return record


def reports_for(target_key: str) -> list[dict[str, Any]]:
    return [r for r in reversed(store.all(REPORTS)) if r.get("targetKey") == target_key]


def has_new_critical(report: dict[str, Any]) -> bool:
    return any(f["level"] == "critical" and not f.get("exempted") for f in report.get("findings", []))
