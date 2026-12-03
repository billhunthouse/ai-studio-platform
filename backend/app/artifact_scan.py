"""平台产物安全扫描（C3）：AI 生成脚本与平台内脚本落库前的轻量检查。

范围（与仓库安全扫描互补：这里扫的是平台产出的脚本，不是被测仓库代码）：
- 高危执行：os.system / subprocess(shell=True) / eval / exec / 反序列化 / 远程管道执行；
- 凭据泄露：常见 AK/SK、私钥、硬编码密码/令牌；
- 越界写：删除系统目录、修改 /etc、chmod 777 等。

策略：命中 high → 阻断落库；medium → 放行并返回警告（前端提示）。
规则为启发式，不追求全覆盖；目的在防止 AI 生成脚本夹带高危操作。
"""
from __future__ import annotations

import re
from typing import Any

RULES: list[tuple[str, str, str, str]] = [
    # (规则 id, 级别, 正则, 说明)
    ("danger.rm_rf", "high", r"\brm\s+-rf\s+(/|~|\$HOME|\*)", "递归删除根/家目录"),
    ("danger.os_system", "high", r"\bos\.system\s*\(", "通过 os.system 执行系统命令"),
    ("danger.subprocess_shell", "high", r"subprocess\.(run|call|Popen)\([^)]*shell\s*=\s*True", "subprocess 开启 shell"),
    ("danger.eval_exec", "high", r"\b(eval|exec)\s*\(", "动态执行代码"),
    ("danger.pickle", "high", r"\bpickle\.loads?\s*\(|yaml\.load\s*\([^)]*Loader\s*=\s*yaml\.Loader", "不安全的反序列化"),
    ("danger.curl_pipe", "high", r"curl[^\n|]*\|\s*(ba)?sh", "远程脚本管道执行"),
    ("danger.chmod", "medium", r"chmod\s+777", "权限过宽",),
    ("danger.etc_write", "medium", r"open\(\s*['\"]/etc/", "写系统目录"),
    ("secret.aws", "high", r"\bAKIA[0-9A-Z]{16}\b", "疑似 AWS AccessKey"),
    ("secret.github", "high", r"\bgh[pousr]_[A-Za-z0-9]{20,}\b", "疑似 GitHub Token"),
    ("secret.private_key", "high", r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----", "私钥明文"),
    ("secret.password", "medium", r"(password|passwd|secret|token)\s*=\s*['\"][^'\"]{6,}['\"]", "硬编码口令/令牌"),
]


def scan_text(name: str, content: str) -> dict[str, Any]:
    """扫描一段文本，返回 {verdict: passed|warned|blocked, findings}。"""
    findings = []
    for rule_id, severity, pattern, message in RULES:
        for m in re.finditer(pattern, content, re.I):
            line = content.count("\n", 0, m.start()) + 1
            findings.append({
                "rule": rule_id, "severity": severity, "line": line,
                "message": message, "excerpt": content[max(0, m.start() - 20):m.end() + 20].replace("\n", " ")[:120],
            })
    high = [f for f in findings if f["severity"] == "high"]
    verdict = "blocked" if high else ("warned" if findings else "passed")
    return {"name": name, "verdict": verdict, "findings": findings[:50],
            "stats": {"high": len(high), "medium": len(findings) - len(high)}}


def assert_safe(name: str, content: str) -> dict[str, Any]:
    """落库前卡点：high 级命中抛 ValueError（由调用方转 400）。"""
    report = scan_text(name, content)
    if report["verdict"] == "blocked":
        first = report["findings"][0]
        raise ValueError(f"脚本命中高危规则（{first['message']}，第 {first['line']} 行），已阻断保存")
    return report
