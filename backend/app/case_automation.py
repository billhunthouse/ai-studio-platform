"""用例自动化状态（三轴）同步。

API 用例与 UI 用例共用 automationFeasibility / automationImplementation /
automationVerification 三个字段；此前只有 UI 编译链会写入，导致 716 条可执行
API 用例在列表里显示“自动化：否”。这里把 API 执行器的确定性能力作为事实来源：
有 METHOD /path 即可由平台 API 执行器真实执行，脚本只用于脱离平台运行。
"""
from __future__ import annotations

from typing import Any


def sync_api_automation(case: dict[str, Any]) -> dict[str, Any]:
    """只为 API 用例补齐自动化三轴；功能/UI 用例保持原编译链结论。"""
    case_type = str(case.get("caseType") or ("api" if case.get("relatedApi") else "functional"))
    related_api = str(case.get("relatedApi") or "").strip()
    if case_type != "api" or not related_api:
        return case

    last = case.get("lastRun") or {}
    verdict = str(last.get("verdict") or "")
    if verdict in ("通过", "已执行"):
        verification = "passed"
    elif verdict in ("不符", "失败"):
        verification = "failed"
    elif verdict in ("无法执行", "阻塞"):
        verification = "blocked"
    elif verdict:
        verification = str(case.get("automationVerification") or "never_run")
    else:
        verification = str(case.get("automationVerification") or "never_run")

    case["automationFeasibility"] = "feasible"
    case["automationImplementation"] = "executable"
    case["automationVerification"] = verification
    case["automationScriptId"] = case.get("automationScriptId") or f"API-{case.get('id', '')}"
    case["automationBlockers"] = []
    return case
