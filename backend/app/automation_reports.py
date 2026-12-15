"""统一自动化报告：API/回归报告与 WebUI 执行记录归一化。"""
from __future__ import annotations

from typing import Any

from .store import store

PASS = {"通过", "成功", "passed"}
FAIL = {"失败", "不符", "无法执行", "failed", "部分可执行"}


def _api_item(doc: dict[str, Any]) -> dict[str, Any]:
    results = doc.get("results") or doc.get("details") or []
    case_ids = [str(r.get("caseId")) for r in results if r.get("caseId")]
    requirement_ids = sorted({str(r.get("requirementId")) for r in results if r.get("requirementId")})
    stats = doc.get("assertions") or {}
    return {
        "id": doc.get("id", ""), "source": "api", "sourceLabel": "API/回归",
        "kind": "api-report", "name": doc.get("name", ""), "trigger": doc.get("reportTrigger") or doc.get("trigger", "suite"),
        "result": doc.get("result", ""), "passed": int(doc.get("passed") or 0),
        "total": int(doc.get("total") or 0), "failed": int(doc.get("failed") or 0),
        "skipped": int(doc.get("skipped") or 0),
        "assertions": int(stats.get("total") or 0), "assertionsPassed": int(stats.get("passed") or 0),
        "createdAt": doc.get("createdAt", ""), "duration": doc.get("duration", ""),
        "durationMs": int(doc.get("durationMs") or 0), "operator": doc.get("operator", ""),
        "environment": doc.get("environment") or {}, "caseIds": case_ids,
        "requirementIds": requirement_ids, "hasEvidence": bool(doc.get("results")),
        "reportId": doc.get("id", ""),
    }


def _ui_batch_item(doc: dict[str, Any]) -> dict[str, Any]:
    results = doc.get("results") or []
    case_ids = [str(r.get("caseId")) for r in results if r.get("caseId")]
    passed = int(doc.get("passed") or 0)
    failed = int(doc.get("failed") or 0)
    total = int(doc.get("total") or len(results))
    result = "通过" if failed == 0 and total > 0 else ("失败" if failed else "执行中")
    assertions = sum(int(r.get("assertions") or 0) for r in results)
    assertions_passed = sum(int(r.get("assertionsPassed") or 0) for r in results)
    return {
        "id": doc.get("id", ""), "source": "ui", "sourceLabel": "WebUI",
        "kind": "ui-batch", "name": doc.get("title") or f"WebUI 批量 · {total} 条",
        "trigger": "ui-batch", "result": result, "passed": passed, "total": total, "failed": failed,
        "skipped": max(0, total - passed - failed), "assertions": assertions,
        "assertionsPassed": assertions_passed, "createdAt": doc.get("startedAt", ""),
        "duration": f"{doc.get('totalSeconds') or 0}s", "durationMs": int(float(doc.get("totalSeconds") or 0) * 1000),
        "operator": doc.get("operator", ""), "environment": {},
        "caseIds": case_ids or list(doc.get("caseIds") or []), "requirementIds": [],
        "hasEvidence": bool(results), "reportId": doc.get("id", ""),
    }


def _ui_single_item(doc: dict[str, Any]) -> dict[str, Any]:
    result = doc.get("result") or doc.get("verdict") or ""
    passed = 1 if result in PASS else 0
    failed = 1 if result in FAIL else 0
    return {
        "id": doc.get("id", ""), "source": "ui", "sourceLabel": "WebUI",
        "kind": "ui-run", "name": doc.get("script") or doc.get("caseId") or doc.get("id", ""),
        "trigger": "ui", "result": result, "passed": passed, "total": 1, "failed": failed,
        "skipped": 0, "assertions": int(doc.get("assertions") or 0),
        "assertionsPassed": int(doc.get("assertionsPassed") or 0),
        "createdAt": doc.get("time", ""), "duration": doc.get("duration", ""), "durationMs": 0,
        "operator": doc.get("operator", ""), "environment": {},
        "caseIds": [str(doc.get("caseId"))] if doc.get("caseId") else [], "requirementIds": [],
        "hasEvidence": bool(doc.get("steps")), "reportId": doc.get("id", ""),
    }


def _match(item: dict[str, Any], *, source: str, result: str, trigger: str, keyword: str) -> bool:
    if source and item["source"] != source:
        return False
    if result and item["result"] != result:
        return False
    if trigger and item["trigger"] != trigger:
        return False
    if keyword:
        haystack = " ".join([item.get("name", ""), item.get("id", ""), *item.get("caseIds", [])]).lower()
        if keyword.lower() not in haystack:
            return False
    return True


def list_reports(pid: str, *, source: str = "", result: str = "", trigger: str = "",
                 keyword: str = "", limit: int = 100) -> dict[str, Any]:
    api_items = [_api_item(d) for d in store.all("reports", pid)]
    ui_items = [_ui_batch_item(d) for d in store.all("uiBatches", pid)]
    ui_items += [_ui_single_item(d) for d in store.all("uiRuns", pid)]
    items = [i for i in [*api_items, *ui_items]
             if _match(i, source=source, result=result, trigger=trigger, keyword=keyword)]
    items.sort(key=lambda i: str(i.get("createdAt") or ""), reverse=True)
    total = len(items)
    return {
        "items": items[: max(1, min(limit, 300))],
        "stats": {
            "total": total,
            "passed": sum(1 for i in items if i["result"] in PASS),
            "failed": sum(1 for i in items if i["result"] in FAIL),
            "api": sum(1 for i in items if i["source"] == "api"),
            "ui": sum(1 for i in items if i["source"] == "ui"),
        },
    }


def detail(pid: str, report_id: str, source: str) -> dict[str, Any]:
    if source == "api":
        doc = store.get("reports", report_id, pid)
        if not doc:
            raise KeyError(report_id)
        return {"source": "api", "report": doc}
    if source == "ui":
        doc = store.get("uiBatches", report_id, pid) or store.get("uiRuns", report_id, pid)
        if not doc:
            raise KeyError(report_id)
        return {"source": "ui", "report": doc,
                "kind": "ui-batch" if doc.get("results") is not None else "ui-run"}
    raise ValueError("source 必须是 api 或 ui")
