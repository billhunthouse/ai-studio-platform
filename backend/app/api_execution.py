"""共享 API 用例执行器：套件执行与覆盖率运行共用同一套真实请求/重试/判定逻辑。"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from sqlalchemy import select

from . import api_report, case_evidence, protocols
from .case_runner import Env, attach_db_field_limits, run_case as run_api_case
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


DEFAULT_CONCURRENCY = 4
MAX_CONCURRENCY = 8
DEFAULT_EXECUTION_MODE = "native"
EXECUTION_MODES = ("native", "pytest-xdist")


def normalize_execution_mode(payload: dict[str, Any] | None) -> str:
    raw = str((payload or {}).get("executionMode") or DEFAULT_EXECUTION_MODE).strip().lower()
    return raw if raw in EXECUTION_MODES else DEFAULT_EXECUTION_MODE


def normalize_task_concurrency(payload: dict[str, Any] | None) -> int:
    """任务 payload 的并发数：缺省 4，限制在 1..8。"""
    raw = (payload or {}).get("concurrency")
    if raw in (None, ""):
        return DEFAULT_CONCURRENCY
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_CONCURRENCY
    return max(1, min(MAX_CONCURRENCY, value))


def _worker_count(concurrency: int | None, total: int) -> int:
    try:
        value = int(concurrency or 1)
    except (TypeError, ValueError):
        value = 1
    value = max(1, min(MAX_CONCURRENCY, value))
    return min(value, max(1, total))


def execute_one_case(
    pid: str,
    case: dict[str, Any],
    env: Any,
    *,
    timeout_seconds: int | None = None,
    retries: int = 0,
    on_retry: Callable[[dict[str, Any], int], None] | None = None,
) -> dict[str, Any]:
    """执行单条 API 用例（共享给原生并发与 pytest-xdist worker）。"""
    from .executors import registry
    from .task_runner import TaskCancelled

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

        case = refresh_stale_db_check(pid, case, db)
        protocol = str(case.get("protocol") or "http").lower()
        plugin = registry.for_case(case) if protocol == "http" else None
        outcome: dict[str, Any] = {}
        attempts = 0
        try:
            for attempt in range(1 + max(0, retries)):
                attempts = attempt + 1
                if protocol != "http":
                    outcome = protocols.invoke(case, env=env, timeout=timeout_seconds)
                elif plugin and plugin.key != "api":
                    try:
                        outcome = plugin.run(case, env=env, project_id=pid)
                    except Exception as exc:  # noqa: BLE001
                        outcome = {"verdict": "无法执行", "detail": f"{plugin.label}执行异常：{exc}"}
                else:
                    outcome = run_api_case(
                        case, schema_lookup=schema_lookup, force=False, env=env, project_id=pid,
                        timeout=timeout_seconds,
                    )
                if str(outcome.get("verdict", "")) in ("通过", "已执行", "跳过", "不支持"):
                    break
                if attempt < retries and on_retry:
                    on_retry(case, attempts)
        except TaskCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 —— 单条异常隔离为无法执行，不中断其他 worker
            outcome = {"verdict": "无法执行", "detail": f"{type(exc).__name__}: {exc}"}
        verdict = str(outcome.get("verdict", ""))
        http_status = (outcome.get("actual") or {}).get("http")
        result = {
            **api_report.build_result(case, outcome, attempts=attempts),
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
        }
        case["lastRun"] = {
            **case_evidence.last_run(outcome),
            "at": now_label(), "mode": protocol, "verdict": verdict,
            "detail": outcome.get("detail", ""), "http": http_status,
            "review": outcome.get("review"),
        }
        store.put("testCases", case["id"], case)
        return result


def run_case_for_pytest(pid: str, case: dict[str, Any], env_payload: dict[str, Any],
                        *, timeout_seconds: int | None = None, retries: int = 0) -> dict[str, Any]:
    """pytest-xdist worker 入口：从序列化环境重建 Env 并执行单条用例。"""
    env = Env(**{key: value for key, value in (env_payload or {}).items()
                 if key in Env.__dataclass_fields__})
    return execute_one_case(pid, case, env, timeout_seconds=timeout_seconds, retries=retries)


def execute_api_cases(
    pid: str,
    cases: list[dict[str, Any]],
    env: Any,
    *,
    timeout_seconds: int | None = None,
    retries: int = 0,
    concurrency: int = 1,
    execution_mode: str = DEFAULT_EXECUTION_MODE,
    on_progress: Callable[[int, int, dict[str, Any], dict[str, Any]], None] | None = None,
    on_retry: Callable[[int, int, dict[str, Any], int], None] | None = None,
) -> dict[str, Any]:
    """执行 API 用例；支持原生线程池并发与 pytest-xdist 可选执行模式。

    pytest-xdist 模式通过临时 pytest 用例文件（每条用例独立文件，loadscope 分发）
    在独立进程执行，结果通过每用例 JSON + JUnit XML 回收，仍保持原用例顺序。
    """
    from .task_runner import TaskCancelled

    mode = str(execution_mode or DEFAULT_EXECUTION_MODE).strip().lower()
    if mode not in EXECUTION_MODES:
        mode = DEFAULT_EXECUTION_MODE
    if mode == "pytest-xdist":
        from . import pytest_xdist_runner
        return pytest_xdist_runner.execute_api_cases_xdist(
            pid, cases, env, timeout_seconds=timeout_seconds, retries=retries,
            concurrency=concurrency, on_progress=on_progress, on_retry=on_retry,
        )

    started = time.perf_counter()
    total = len(cases)
    workers = _worker_count(concurrency, total)
    callback_lock = threading.Lock()

    def run_one(index: int, case: dict[str, Any]) -> dict[str, Any]:
        def retry_cb(target_case: dict[str, Any], attempts: int) -> None:
            if on_retry:
                with callback_lock:
                    on_retry(index, total, target_case, attempts)
        return execute_one_case(
            pid, case, env, timeout_seconds=timeout_seconds, retries=retries,
            on_retry=retry_cb if on_retry else None,
        )

    def count_results(results: list[dict[str, Any]]) -> tuple[int, int, int]:
        passed = failed = skipped = 0
        for item in results:
            verdict = str(item.get("verdict", ""))
            if verdict in ("通过", "已执行"):
                passed += 1
            elif verdict in ("跳过", "不支持"):
                skipped += 1
            else:
                failed += 1
        return passed, failed, skipped

    results: list[dict[str, Any]] = []
    if total and workers > 1:
        by_pos: dict[int, dict[str, Any]] = {}
        case_by_pos = {index: case for index, case in enumerate(cases, start=1)}
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="api-case")
        futures = {pool.submit(run_one, index, case): index
                   for index, case in enumerate(cases, start=1)}
        try:
            done = 0
            for future in as_completed(futures):
                index = futures[future]
                result = future.result()
                by_pos[index] = result
                done += 1
                if on_progress:
                    on_progress(done, total, case_by_pos[index], result)
            results = [by_pos[index] for index in range(1, total + 1)]
        except BaseException:
            for future in futures:
                future.cancel()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    else:
        for index, case in enumerate(cases, start=1):
            result = run_one(index, case)
            results.append(result)
            if on_progress:
                on_progress(index, total, case, result)

    passed, failed, skipped = count_results(results)
    return {
        "results": results, "passed": passed, "failed": failed, "skipped": skipped,
        "elapsedMs": int((time.perf_counter() - started) * 1000),
        "concurrency": workers, "executionMode": "native",
    }
