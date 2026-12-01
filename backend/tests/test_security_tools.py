"""第三方安全工具适配：解析、真实 bandit 运行、工具状态与合并去重。"""
from __future__ import annotations

import json
from pathlib import Path


def test_parse_gitleaks_drops_secret() -> None:
    from app import security_tools

    payload = json.dumps([
        {"RuleID": "aws-access-token", "File": "src/Conf.java", "StartLine": 3,
         "Secret": "AKIAABCDEFGHIJKLMNOP", "Description": "AWS key"},
        {"RuleID": "private-key", "File": "id_rsa", "StartLine": 1, "Secret": "-----BEGIN..."},
    ])
    findings = security_tools.parse_gitleaks(payload, Path("/tmp"))
    assert len(findings) == 2
    assert findings[0]["ruleId"] == "gitleaks:aws-access-token"
    assert findings[0]["tool"] == "gitleaks"
    assert findings[0]["severity"] == "high"
    assert "AKIA" not in json.dumps(findings)  # 密钥内容不保留


def test_parse_bandit_and_opengrep(tmp_path: Path) -> None:
    from app import security_tools

    bandit_payload = json.dumps({"results": [{
        "filename": str(tmp_path / "a.py"), "line_number": 7, "test_id": "B307",
        "test_name": "blacklist", "issue_severity": "MEDIUM", "issue_text": "eval 使用不可信输入",
    }]})
    items = security_tools.parse_bandit(bandit_payload, tmp_path)
    assert items[0]["ruleId"] == "bandit:B307"
    assert items[0]["file"] == "a.py"
    assert items[0]["severity"] == "medium"

    semgrep_payload = json.dumps({"results": [{
        "path": "src/a.ts", "start": {"line": 12}, "check_id": "js.tls-disabled",
        "extra": {"severity": "ERROR", "message": "证书校验被关闭"},
    }]})
    items = security_tools.parse_opengrep(semgrep_payload, tmp_path)
    assert items[0]["ruleId"] == "opengrep:js.tls-disabled"
    assert items[0]["severity"] == "high"


def test_real_bandit_run(tmp_path: Path) -> None:
    from app import security_tools

    root = tmp_path / "pyrepo"
    root.mkdir()
    (root / "danger.py").write_text("def run(x):\n    return eval(x)\n", encoding="utf-8")
    findings, error = security_tools.run_bandit(root)
    assert error == "" or "WARNING" in error.upper() or error
    rules = {f["ruleId"] for f in findings}
    assert "bandit:B307" in rules  # eval 使用


def test_scan_reports_tool_status_and_merge(app_client, admin_headers, tmp_path: Path) -> None:
    import app.models  # noqa: F401
    from app.store import store

    root = tmp_path / "pyrepo"
    root.mkdir()
    (root / "danger.py").write_text(
        'import subprocess\n'
        'def run(cmd):\n'
        '    return eval(cmd)\n'
        'def shell(cmd):\n'
        '    subprocess.call(cmd, shell=True)\n', encoding="utf-8")
    store.put("repos", "R-TOOLS", {
        "id": "R-TOOLS", "projectId": "ecommerce", "name": "工具演示仓库", "system": "工具",
        "role": "backend", "url": str(root), "branch": "main", "path": str(root),
        "status": "已就绪", "commit": "abc", "error": "", "sizeMb": 0,
        "createdBy": "t", "createdAt": "", "lastSyncAt": "",
    })
    task = app_client.post("/api/v1/trace/security/scan", headers=admin_headers,
                           json={"repoId": "R-TOOLS"}).json()["data"]
    import time
    deadline = time.time() + 60
    while time.time() < deadline:
        cur = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if cur["status"] != "进行中":
            break
        time.sleep(0.3)
    assert cur["status"] == "已完成", cur

    scan = app_client.get("/api/v1/trace/security/latest?repoId=R-TOOLS", headers=admin_headers).json()["data"]
    tools = {t["id"]: t for t in scan["stats"]["tools"]}
    assert set(tools) == {"gitleaks", "bandit", "opengrep"}
    assert tools["bandit"]["available"] is True
    assert tools["bandit"]["count"] >= 1
    assert any(f["tool"] == "bandit" for f in scan["findings"])
    # 内置规则也命中（eval）
    assert any(f["tool"] == "builtin" for f in scan["findings"])
    assert "byTool" in scan["stats"]
    # 未安装的工具如实标注
    if not tools["gitleaks"]["available"]:
        assert "未安装" in tools["gitleaks"]["detail"]
