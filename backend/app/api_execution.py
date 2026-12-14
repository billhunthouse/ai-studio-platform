"""共享 API 用例执行器：套件执行与覆盖率运行共用同一套真实请求/重试/判定逻辑。"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from sqlalchemy import select

from . import protocols
from .case_runner import attach_db_field_limits, run_case as run_api_case
from .db import SessionLocal
from .logic import now_label
from .store import store
from .trace_models import TraceApi


def refresh_stale_db_check(pid: str, case: dict[str, Any], db) -> dict[str, Any]:
    """旧版列表 DB 校验依赖 {{response.*}} 时，按当前契约刷新为表结构+入参校验。"""
    sql = str(case.get("dbCheck") or "")
    if "{{response." not in sql:
        return case
    match = re.match(r"(GET|POST|PUT|DELETE|PATCH)\s+(\S+)", str(case.get("relatedApi") or ""))
    if not match:
        return case
    from . import api_case_gen

    method, path = match.group(1).upper(), match.group(2)
    api = db.scalar(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.method == method, TraceApi.path == path))
    if not api:
        return case
    tables = api_case_gen.tables_of_api(db, pid, api.id)
    if method == "GET":
        new_sql, verify = api_case_gen._consistency_db(api, tables)
    else:
        body_fields = (api.request_schema or {}).get("bodyFields") or []
        new_sql, verify = api_case_gen._write_db(True, tables, body_fields)
    if new_sql:
        case["dbCheck"] = new_sql
        case["verifyDb"] = verify
        case["updatedAt"] = now_label()
        store.put("testCases", str(case.get("id")), case)
    return case


def execute_api_cases(
    pid: str,
    cases: list[dict[str, Any]],
    env: Any,
    *,
    timeout_seconds: int | None = None,
    retries: int = 0,
    on_progress: Callable[[int, int, dict[str, Any], dict[str, Any]], None] | None = None,
    on_retry: Callable[[int, int, dict[str, Any], int], None] | None = None,
) -> dict[str, Any]:
    """执行 API 用例，返回 results/计数/耗时；不处理场景用例。"""
    from .executors import registry

    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    passed = failed = skipped = 0
    total = len(cases)
    with SessionLocal() as db:
        def schema_lookup(path: str, method: str) -> dict[str, Any] | None:
            try:
                row = db.scalar(
                    select(TraceApi).where(
                        TraceApi.project_id == pid, TraceApi.path == path, TraceApi.method == method)
                )
                return attach_db_field_limits((row.request_schema or None) if row else None, pid, db)
            except Exception:  # noqa: BLE001 —— 契约缺失不应让整批执行失败
                db.rollback()
                return None

        for index, case in enumerate(cases, start=1):
            case = refresh_stale_db_check(pid, case, db)
            protocol = str(case.get("protocol") or "http").lower()
            plugin = registry.for_case(case) if protocol == "http" else None
            outcome: dict[str, Any] = {}
            attempts = 0
            for attempt in range(1 + max(0, retries)):
                attempts = attempt + 1
                if protocol != "http":
                    outcome = protocols.invoke(case, env=env, timeout=timeout_seconds)
                elif plugin and plugin.key != "api":
                    try:
                        outcome = plugin.run(case, env=env)
                    except Exception as exc:  # noqa: BLE001
                        outcome = {"verdict": "无法执行", "detail": f"{plugin.label}执行异常：{exc}"}
                else:
                    outcome = run_api_case(
                        case, schema_lookup=schema_lookup, force=False, env=env,
                        timeout=timeout_seconds,
                    )
                if str(outcome.get("verdict", "")) in ("通过", "已执行", "跳过", "不支持"):
                    break
                if attempt < retries and on_retry:
                    on_retry(index, total, case, attempts)
            verdict = str(outcome.get("verdict", ""))
            if verdict in ("通过", "已执行"):
                passed += 1
            elif verdict in ("跳过", "不支持"):
                skipped += 1
            else:
                failed += 1
            http_status = (outcome.get("actual") or {}).get("http")
            results.append({
                "caseId": case["id"], "title": case.get("title", ""), "verdict": verdict,
                "endpoint": case.get("relatedApi") or case.get("target") or "",
                "protocol": case.get("protocol") or "http",
                "detail": outcome.get("detail", ""), "http": http_status,
                "code": (outcome.get("actual") or {}).get("code"),
                "attempts": attempts,
                "request": outcome.get("request"), "response": outcome.get("response"),
                "assertions": outcome.get("assertionResults") or [],
                "execLog": outcome.get("execLog") or [],
                "elapsedMs": int(outcome.get("elapsedMs") or 0),
                "review": outcome.get("review"),
                "middlewareResults": outcome.get("middlewareResults") or [],
                "dbResult": outcome.get("dbResult"),
            })
            case["lastRun"] = {
                "at": now_label(), "mode": protocol, "verdict": verdict,
                "detail": outcome.get("detail", ""), "http": http_status,
                "review": outcome.get("review"),
            }
            store.put("testCases", case["id"], case)
            if on_progress:
                on_progress(index, total, case, results[-1])
    return {
        "results": results, "passed": passed, "failed": failed, "skipped": skipped,
        "elapsedMs": int((time.perf_counter() - started) * 1000),
    }
