"""接口自动化报告内核：BDD 归组、证据记录、统计、JUnit 导出、历史对比与保留。"""
from __future__ import annotations

import json
import math
import time
from typing import Any, Iterable
from xml.sax.saxutils import escape, quoteattr

from . import failure_cluster
from .logic import now_label, uid
from .store import store

PASS_VERDICTS = {"通过"}
SKIP_VERDICTS = {"跳过", "不支持", "已执行"}
FAIL_VERDICTS = {"不符", "无法执行", "失败"}
REPORT_KEEP = 50
EVIDENCE_LIMIT = 4000
SECRET_KEYS = {"authorization", "cookie", "set-cookie", "token", "password", "secret", "api_key", "apikey"}


# ---------- BDD 与证据 ----------

def derive_bdd(case: dict[str, Any]) -> dict[str, str]:
    """Feature=业务模块，Story=被验证接口/需求，Scenario=用例标题；显式字段优先。"""
    feature = str(case.get("feature") or case.get("module") or "").strip() or "未分类"
    story = str(case.get("story") or case.get("relatedApi") or case.get("requirementId") or "").strip() or "未关联"
    scenario = str(case.get("title") or case.get("id") or "").strip() or "未命名场景"
    return {"feature": feature, "story": story, "scenario": scenario}


def _clean(value: Any, limit: int = EVIDENCE_LIMIT, depth: int = 0) -> Any:
    """报告只保存审计所需证据，并对密钥类字段与超长内容做兜底脱敏。"""
    if depth > 6:
        return "…"
    if isinstance(value, dict):
        result = {}
        for key, item in list(value.items())[:80]:
            result[key] = "***" if str(key).lower() in SECRET_KEYS else _clean(item, limit, depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [_clean(item, limit, depth + 1) for item in list(value)[:100]]
    if isinstance(value, str):
        return value[:limit]
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def build_result(case: dict[str, Any], outcome: dict[str, Any], *, attempts: int = 1,
                 started: float | None = None) -> dict[str, Any]:
    bdd = derive_bdd(case)
    assertions = outcome.get("assertionResults") or []
    request = outcome.get("request")
    response = outcome.get("response")
    evidence = "full" if request and response and assertions else (
        "partial" if request or response or assertions else "summary")
    return {
        "caseId": case.get("id", ""),
        "title": case.get("title", ""),
        **bdd,
        "module": case.get("module", ""),
        "priority": case.get("priority", ""),
        "type": case.get("type", ""),
        "tags": list(case.get("tags") or []),
        "relatedApi": case.get("relatedApi", ""),
        "endpoint": case.get("relatedApi") or case.get("target") or "",
        "protocol": case.get("protocol") or "http",
        "elapsedMs": outcome.get("elapsedMs") or 0,
        "middlewareResults": _clean(outcome.get("middlewareResults") or []),
        "dbResult": _clean(outcome.get("dbResult")),
        "requirementId": case.get("requirementId") or case.get("sourceRequirementId") or "",
        "verdict": str(outcome.get("verdict") or "无法执行"),
        "detail": str(outcome.get("detail") or "")[:2000],
        "durationMs": int(outcome.get("elapsedMs") or (round((time.perf_counter() - started) * 1000) if started else 0)),
        "attempts": max(1, int(attempts)),
        "request": _clean(request),
        "response": _clean(response),
        "assertions": _clean(assertions),
        "expectation": _clean(outcome.get("expectation") or {}),
        "expectedText": str(case.get("expected") or "")[:500],
        "execLog": _clean(outcome.get("execLog") or []),
        "traceId": outcome.get("traceId", ""),
        "http": (outcome.get("actual") or {}).get("http", (response or {}).get("http")),
        "code": (outcome.get("actual") or {}).get("code", (response or {}).get("code")),
        "evidenceLevel": evidence,
        "review": _clean(outcome.get("review")),
    }


# ---------- 统计 ----------

def _percentile(values: Iterable[float], pct: float) -> float | None:
    data = sorted(float(v) for v in values if v is not None and v >= 0)
    if not data:
        return None
    index = max(0, min(len(data) - 1, math.ceil(pct / 100 * len(data)) - 1))
    return round(data[index], 1)


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    passed = sum(1 for r in results if r.get("verdict") in PASS_VERDICTS)
    skipped = sum(1 for r in results if r.get("verdict") in SKIP_VERDICTS)
    failed = len(results) - passed - skipped
    assertion_total = sum(len(r.get("assertions") or []) for r in results)
    assertion_passed = sum(sum(1 for a in (r.get("assertions") or []) if a.get("pass")) for r in results)
    durations = [r.get("durationMs") for r in results if r.get("durationMs") is not None]
    return {
        "passed": passed, "failed": failed, "skipped": skipped, "total": len(results),
        "assertions": {"total": assertion_total, "passed": assertion_passed, "failed": assertion_total - assertion_passed},
        "latency": {"p50Ms": _percentile(durations, 50), "p95Ms": _percentile(durations, 95)},
    }


def _verdict_map(report: dict[str, Any]) -> dict[str, str]:
    rows = report.get("results") or report.get("details") or []
    return {str(r.get("caseId")): str(r.get("verdict")) for r in rows if r.get("caseId")}


def compare_with_previous(pid: str, current: dict[str, Any]) -> dict[str, Any]:
    previous = None
    for doc in sorted(store.all("reports", pid), key=lambda r: str(r.get("createdAt") or ""), reverse=True):
        if doc.get("id") == current.get("id"):
            continue
        if str(doc.get("createdAt") or "") < str(current.get("createdAt") or ""):
            previous = doc
            break
    if not previous:
        return {"previousId": "", "newFailures": [], "fixed": []}
    before, after = _verdict_map(previous), _verdict_map(current)
    titles = {str(r.get("caseId")): r.get("title", "") for r in (current.get("results") or [])}
    new_failures = [{"caseId": cid, "title": titles.get(cid, "")} for cid, verdict in after.items()
                    if verdict in FAIL_VERDICTS and before.get(cid) in PASS_VERDICTS]
    fixed = [{"caseId": cid, "title": r.get("title", "")} for cid, verdict in after.items()
             if verdict in PASS_VERDICTS and before.get(cid) in FAIL_VERDICTS
             for r in (current.get("results") or []) if str(r.get("caseId")) == cid]
    return {"previousId": previous.get("id", ""), "newFailures": new_failures, "fixed": fixed}


def flaky_cases(pid: str, current: dict[str, Any], limit: int = 5) -> list[dict[str, Any]]:
    """同一用例在近 N 次执行中同时出现通过与失败，即为抖动；仅描述性标记。"""
    history: dict[str, list[str]] = {}
    reports = sorted(store.all("reports", pid), key=lambda r: str(r.get("createdAt") or ""), reverse=True)[:20]
    for doc in [current, *reports]:
        if doc.get("id") == current.get("id") and doc is not current:
            continue
        for case_id, verdict in _verdict_map(doc).items():
            history.setdefault(case_id, [])
            if len(history[case_id]) < limit:
                history[case_id].append(verdict)
    titles = {str(r.get("caseId")): r.get("title", "") for r in (current.get("results") or [])}
    result = []
    for case_id, verdicts in history.items():
        if any(v in PASS_VERDICTS for v in verdicts) and any(v in FAIL_VERDICTS for v in verdicts):
            result.append({"caseId": case_id, "title": titles.get(case_id, ""), "verdicts": verdicts})
    return result


# ---------- 报告构建 ----------

def create_report(pid: str, *, name: str, trigger: str, operator: str,
                  environment: dict[str, Any] | None, filter_spec: dict[str, Any] | None,
                  results: list[dict[str, Any]], suite_id: str | None = None,
                  task_id: str | None = None, started: float | None = None,
                  result_override: str | None = None, planned: int | None = None,
                  execution: dict[str, Any] | None = None) -> dict[str, Any]:
    clusters = failure_cluster.summarize(results)  # 原地补充 category/triage，保持既有归因契约
    stats = summarize(results)
    elapsed_ms = int((time.perf_counter() - started) * 1000) if started else sum(r.get("durationMs") or 0 for r in results)
    duration = f"{elapsed_ms // 60000}m{int(elapsed_ms % 60000 / 1000):02d}s" if elapsed_ms >= 60000 else f"{max(1, int(elapsed_ms / 1000))}s"
    report_doc = {
        "id": uid("R"), "projectId": pid, "schemaVersion": 2, "kind": "api-run",
        "name": name, "trigger": trigger, "operator": operator,
        "environment": {"name": (environment or {}).get("name", ""), "baseUrl": (environment or {}).get("baseUrl", "")},
        "filter": filter_spec or {}, "suiteId": suite_id, "taskId": task_id,
        "createdAt": now_label(), "time": time.strftime("%H:%M"),
        "duration": duration, "durationMs": elapsed_ms,
        "result": result_override or ("失败" if stats["failed"] else ("无判定" if stats["passed"] == 0 and stats["skipped"] else "成功")),
        "planned": planned if planned is not None else len(results),
        **stats,
        "failures": [
            {"case": r.get("title") or r.get("caseId"), "error": r.get("detail") or f"判定 {r.get('verdict')}",
             "category": r.get("category", ""), "triage": r.get("triage", ""),
             "caseId": r.get("caseId", ""), "triageBy": r.get("triageBy", "")}
            for r in results if r.get("verdict") in FAIL_VERDICTS
        ],
        "clusters": clusters,
        "details": [
            {key: r.get(key) for key in ("caseId", "title", "verdict", "detail", "durationMs",
                                         "feature", "story", "scenario", "priority", "type")}
            | {"http": ((r.get("response") or {}).get("http")), "code": ((r.get("response") or {}).get("code"))}
            for r in results
        ],
        "results": results,
    }
    if execution:
        report_doc.update(execution)
        report_doc["reportTrigger"] = trigger
        report_doc["startedAt"] = report_doc["createdAt"]
        report_doc.setdefault("status", "通过" if report_doc["result"] == "成功" else "失败")
        report_doc["details"] = results
    report_doc["comparison"] = compare_with_previous(pid, report_doc)
    report_doc["flaky"] = flaky_cases(pid, report_doc)
    store.put("reports", report_doc["id"], report_doc)
    prune_reports(pid)
    return report_doc


def backfill_report_bdd(doc: dict[str, Any], cases_by_id: dict[str, dict[str, Any]]) -> bool:
    """兼容旧报告：为缺少 feature/story/scenario 的明细按用例台账补齐。

    只补空值，不覆盖已存在的显式 BDD 字段；同时处理 details 与 results。
    """
    known: dict[str, dict[str, str]] = {}
    for key in ("results", "details"):
        for row in doc.get(key) or []:
            if not isinstance(row, dict):
                continue
            case_id = str(row.get("caseId") or "")
            existing = known.setdefault(case_id, {})
            for field in ("feature", "story", "scenario"):
                value = str(row.get(field) or "").strip()
                if value and field not in existing:
                    existing[field] = value
    changed = False
    for key in ("results", "details"):
        rows = doc.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            case_id = str(row.get("caseId") or "")
            case = cases_by_id.get(case_id) or {}
            shared = known.get(case_id) or {}
            fallback = {
                "feature": (case.get("feature") or case.get("module") or row.get("module")
                            or shared.get("feature") or "未分类"),
                "story": (case.get("story") or case.get("relatedApi") or case.get("requirementId")
                          or row.get("relatedApi") or row.get("requirementId")
                          or shared.get("story") or "未关联"),
                "scenario": (case.get("title") or row.get("title") or case.get("id")
                             or row.get("caseId") or shared.get("scenario") or "未命名场景"),
            }
            for field in ("feature", "story", "scenario"):
                if str(row.get(field) or "").strip():
                    continue
                value = str(fallback.get(field) or "").strip()
                if value:
                    row[field] = value
                    changed = True
    return changed


def backfill_historical_reports(pid: str = "") -> dict[str, int]:
    """批量回填历史报告 BDD 字段；返回处理统计。"""
    reports = store.all("reports", pid or None)
    if pid:
        cases_by_pid = {pid: {str(c.get("id")): c for c in store.all("testCases", pid)}}
    else:
        cases_by_pid = {}
        for case in store.all("testCases"):
            project_id = str(case.get("projectId") or "")
            if project_id:
                cases_by_pid.setdefault(project_id, {})[str(case.get("id"))] = case
    updated = 0
    for doc in reports:
        project_id = str(doc.get("projectId") or pid or "")
        cases = cases_by_pid.get(project_id, {})
        if backfill_report_bdd(doc, cases):
            store.put("reports", str(doc.get("id")), doc)
            updated += 1
    return {"total": len(reports), "updated": updated}


def report_summary(doc: dict[str, Any]) -> dict[str, Any]:
    """列表只返回统计与紧凑明细，避免把逐条请求/响应发到浏览器。"""
    summary = {key: value for key, value in doc.items() if key != "results"}
    if doc.get("results"):
        summary["details"] = [
            {key: row[key] for key in ("caseId", "title", "verdict", "detail", "durationMs", "feature",
                                        "story", "scenario", "priority", "type", "http", "code", "endpoint",
                                        "protocol", "elapsedMs", "scenarioId", "attempts") if key in row}
            for row in doc.get("details") or []
        ]
    summary["results"] = []
    summary["hasEvidence"] = bool(doc.get("results"))
    return summary


def prune_reports(pid: str, keep: int = REPORT_KEEP) -> int:
    """仅裁剪带证据的新报告；历史汇总报告保持只读不动。"""
    docs = [r for r in store.all("reports", pid) if r.get("schemaVersion") == 2]
    docs.sort(key=lambda r: str(r.get("createdAt") or ""), reverse=True)
    removed = 0
    for doc in docs[keep:]:
        store.delete("reports", doc["id"])
        removed += 1
    return removed


# ---------- JUnit ----------

def junit_xml(report: dict[str, Any]) -> str:
    rows = report.get("results") or report.get("details") or []
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        feature = row.get("feature") or "未分类"
        groups.setdefault(feature, []).append(row)
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<testsuites name={quoteattr(str(report.get("name", "api-run")))} tests="{len(rows)}" '
             f'failures="{sum(1 for r in rows if r.get("verdict") in FAIL_VERDICTS)}" '
             f'errors="0" skipped="{sum(1 for r in rows if r.get("verdict") in SKIP_VERDICTS)}" '
             f'time="{round((report.get("durationMs") or 0) / 1000, 3)}">']
    for feature, items in groups.items():
        failures = sum(1 for r in items if r.get("verdict") in FAIL_VERDICTS)
        skipped = sum(1 for r in items if r.get("verdict") in SKIP_VERDICTS)
        total_ms = sum(r.get("durationMs") or 0 for r in items)
        parts.append(f'  <testsuite name={quoteattr(feature)} tests="{len(items)}" failures="{failures}" errors="0" '
                     f'skipped="{skipped}" time="{round(total_ms / 1000, 3)}">')
        parts.append("    <properties>")
        for key, value in (("trigger", report.get("trigger")), ("operator", report.get("operator")),
                           ("environment", (report.get("environment") or {}).get("baseUrl")),
                           ("reportId", report.get("id"))):
            parts.append(f'      <property name="{escape(str(key))}" value={quoteattr(str(value or ""))}/>')
        parts.append("    </properties>")
        for row in items:
            classname = f'{feature}.{row.get("story") or ""}'
            name = row.get("scenario") or row.get("title") or row.get("caseId")
            parts.append(f'    <testcase classname={quoteattr(classname)} name={quoteattr(str(name))} '
                         f'time="{round((row.get("durationMs") or 0) / 1000, 3)}">')
            verdict = row.get("verdict")
            if verdict in FAIL_VERDICTS:
                assertions = "\n".join(
                    f'{a.get("type")}: {a.get("expression")} 期望 {a.get("expected")} 实际 {a.get("actual")} '
                    f'{"PASS" if a.get("pass") else "FAIL"}' for a in (row.get("assertions") or []))
                body = "\n".join(filter(None, [str(row.get("detail") or ""), assertions]))
                parts.append(f'      <failure type={quoteattr(str(verdict))} '
                             f'message={quoteattr(str(row.get("detail") or "断言未通过"))[:400]}>{escape(body[:4000])}</failure>')
            elif verdict in SKIP_VERDICTS:
                parts.append(f'      <skipped message={quoteattr(str(row.get("detail") or verdict))}/>')
            log = "\n".join(str(line) for line in (row.get("execLog") or []))
            if log:
                parts.append(f"      <system-out>{escape(log[:4000])}</system-out>")
            parts.append("    </testcase>")
        parts.append("  </testsuite>")
    parts.append("</testsuites>")
    return "\n".join(parts)


# ---------- 能力自检 ----------

def capabilities(pid: str) -> dict[str, Any]:
    from . import environments
    from .executors import registry

    items: list[dict[str, Any]] = []
    try:
        env = environments.get_env(pid)
        items.append({"key": "environment", "label": "目标环境", "ok": bool(env.base_url),
                      "detail": env.base_url or "未配置"})
        items.append({"key": "credentials", "label": "环境凭证", "ok": not env.credential_error,
                      "detail": env.credential_error or "可解密"})
        items.append({"key": "dbCheck", "label": "落库校验", "ok": bool(env.db_url),
                      "detail": "已配置数据库连接" if env.db_url else "未配置，仅协议层校验"})
    except Exception as exc:  # noqa: BLE001 —— 自检本身不能阻断页面
        items.append({"key": "environment", "label": "目标环境", "ok": False, "detail": f"解析失败：{type(exc).__name__}"})
    try:
        plugins = registry.list_plugins()
        available = [p for p in plugins if p.get("available")]
        items.append({"key": "executors", "label": "执行器插件", "ok": bool(available),
                      "detail": f"{len(available)}/{len(plugins)} 可用" if plugins else "内置 API 执行器"})
    except Exception as exc:  # noqa: BLE001
        items.append({"key": "executors", "label": "执行器插件", "ok": False, "detail": type(exc).__name__})
    items.append({"key": "assertions", "label": "断言引擎", "ok": True,
                  "detail": "状态码、JSONPath、响应字段存在、响应头包含、被拒绝、响应体包含、响应时间"})
    items.append({"key": "reports", "label": "报告存储", "ok": True,
                  "detail": f"已保存 {store.count('reports', pid)} 份报告"})
    items.append({"key": "junit", "label": "JUnit 导出", "ok": True, "detail": "按 Feature 生成 testsuite"})
    return {"items": items, "ready": all(item["ok"] for item in items),
            "note": "自检仅检查本地配置与代码能力，不发起网络探测；环境/凭证是否真实可用以执行结果为准。"}
