"""覆盖率运行执行器：隔离环境 + 全量/部分 API 用例 + 探针报告 + 基线。"""
from __future__ import annotations

import re
import subprocess
import time
from dataclasses import replace
from datetime import datetime
from typing import Any

from . import code_coverage, coverage_runtime, environments, failure_cluster, task_runner, tasks as task_service
from .api_execution import execute_api_cases, normalize_execution_mode, normalize_task_concurrency
from .case_runner import Env
from .logic import now_label, uid
from .store import store


def _repo_commit(target: dict[str, Any]) -> str:
    try:
        _repo, root = code_coverage._repo_root(target["projectId"], target["repoId"], ready=False)
        proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=10)
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        return ""


def _target_snapshot(target: dict[str, Any], pid: str) -> dict[str, Any]:
    return {
        "id": target.get("id"), "name": target.get("name"), "service": target.get("service"),
        "language": target.get("language"), "repoId": target.get("repoId"),
        "repoName": target.get("repoName"), "commit": _repo_commit({**target, "projectId": pid}),
    }


def _public_deps(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for item in items or []:
        result.append({k: item.get(k) for k in ("id", "kind", "container", "hostPort", "database", "user")})
    return result


def _run_env(pid: str, env_id: str, service: dict[str, Any], deps: dict[str, Any]) -> Env:
    base = (environments.get_env_by_id(pid, env_id) if env_id else None) or environments.get_env(pid)
    host = deps.get("hostEnv") or {}
    # 隔离运行绝不回落到项目测试环境的数据连接：只使用本次临时依赖。
    return replace(
        base, base_url=service["baseUrl"],
        db_url=str(host.get("db_url") or ""),
        redis_url=str(host.get("redis_url") or ""),
        mq_type=str(host.get("mq_type") or ""),
        mq_url=str(host.get("mq_url") or ""),
        mq_user=str(host.get("mq_user") or ""),
        mq_pass=str(host.get("mq_pass") or ""),
    )


def _coverage_summary(scope: str, status: str, reports: list[dict[str, Any]],
                      endpoints: list[dict[str, Any]], target: dict[str, Any],
                      probe: dict[str, Any], collected_at: str) -> dict[str, Any]:
    summary = code_coverage.report_summary(reports)
    return {
        "scope": scope, "status": status,
        "linePercent": summary["linePercent"], "methodPercent": summary["methodPercent"],
        "lines": summary["lines"], "methods": summary["methods"],
        "endpointsCovered": sum(1 for item in endpoints if item.get("chainCovered", 0) > 0),
        "endpointsTotal": len([item for item in endpoints if item.get("status") not in
                               {"未绑定实现入口", "尚未生成调用图", "未采集"}]),
        "collectedAt": collected_at, "probeVersion": probe.get("version", ""),
        "targetName": target.get("name", ""), "note": "覆盖来自本次隔离运行；链路拓扑来自静态调用图",
    }


def _create_api_report(pid: str, task: dict[str, Any], run: dict[str, Any],
                       results: list[dict[str, Any]], counts: dict[str, int],
                       endpoints: list[dict[str, Any]], coverage: dict[str, Any],
                       duration_ms: int, env: Env) -> dict[str, Any]:
    total = len(results)
    failed = int(counts.get("failed") or 0)
    result_text = "成功" if failed == 0 else "失败"
    durations = f"{max(1, duration_ms // 1000)}s"
    scope = "全量" if run.get("scope") == "full" else "部分"
    execution_type = "单用例" if run.get("scope") == "partial" and total == 1 else "套件"
    clusters = failure_cluster.summarize(results)
    failures = [
        {"case": r["title"] or r["caseId"], "error": r.get("detail") or f"判定 {r.get('verdict')}",
         "category": r.get("category", ""), "triage": r.get("triage", ""),
         "caseId": r.get("caseId", ""), "triageBy": r.get("triageBy", "")}
        for r in results if r.get("verdict") in ("不符", "无法执行", "失败")
    ]
    doc = {
        "id": uid("R"), "projectId": pid, "taskId": task["id"],
        "createdAt": now_label(), "name": f"覆盖率运行 · {run['targetSnapshot'].get('name', '')}",
        "passed": int(counts.get("passed") or 0), "total": total, "duration": durations,
        "time": datetime.now().strftime("%H:%M"), "result": result_text,
        "failures": failures, "clusters": clusters, "skipped": int(counts.get("skipped") or 0),
        "details": results, "executionType": execution_type, "trigger": "手动",
        "status": "通过" if result_text == "成功" else "失败",
        "targetName": run["targetSnapshot"].get("name", ""), "startedAt": run.get("startedAt") or now_label(),
        "durationMs": duration_ms, "coverageRunId": run["id"], "coverageScope": scope,
        "executionConcurrency": run.get("concurrency", 1),
        "executionMode": run.get("executionMode", "native"),
        "coverage": coverage,
    }
    store.put("reports", doc["id"], doc)
    return doc


def run_coverage(task: dict[str, Any], report) -> str | None:
    pid = task["projectId"]
    payload = task.get("payload") or {}
    target = code_coverage.get_target(pid, str(payload.get("targetId") or ""))
    if not target.get("enabled"):
        raise RuntimeFailure("配置错误", "隔离服务未启用")
    if not code_coverage.docker_status().get("available"):
        raise RuntimeFailure("配置错误", "Docker 不可用，无法启动隔离服务")
    scope = str(payload.get("scope") or "full").lower()
    if scope not in {"full", "partial"}:
        raise RuntimeFailure("配置错误", "覆盖率运行范围仅支持 full / partial")
    all_cases = [
        c for c in store.all("testCases", pid)
        if not c.get("archived") and (c.get("caseType") == "api" or (c.get("relatedApi") or "").strip())
    ]
    if scope == "partial":
        wanted = set(str(x) for x in (payload.get("caseIds") or []))
        cases = [c for c in all_cases if c.get("id") in wanted]
        if not cases:
            raise RuntimeFailure("配置错误", "请选择至少一条 API 用例")
    else:
        cases = all_cases
    if not cases:
        raise RuntimeFailure("配置错误", "项目内没有可执行的 API 用例")
    env_id = str(payload.get("envId") or "")
    timeout_seconds = int(payload.get("timeoutSeconds") or 0) or None
    retries = max(0, int(payload.get("retries") or 0))
    concurrency = normalize_task_concurrency(payload)
    execution_mode = normalize_execution_mode(payload)
    run_id = uid("CVR")
    started = time.perf_counter()
    run: dict[str, Any] = {
        "id": run_id, "projectId": pid, "taskId": task["id"], "targetId": target["id"],
        "targetSnapshot": _target_snapshot(target, pid), "scope": scope,
        "status": "构建中", "phase": "准备隔离环境", "caseIds": [c["id"] for c in cases],
        "caseCount": len(cases), "passed": 0, "failed": 0, "skipped": 0, "envId": env_id,
        "concurrency": concurrency, "executionMode": execution_mode,
        "startedAt": now_label(), "finishedAt": "", "durationMs": 0,
        "build": {}, "runtime": {}, "probe": {}, "overall": {},
        "endpoints": [], "reportId": "", "baselineEligible": False,
        "cleanup": {"status": "pending", "error": ""}, "error": "",
    }
    store.put(code_coverage.RUNS, run_id, run)

    def progress(value: int, message: str | None = None, runtime: dict[str, Any] | None = None) -> None:
        run["phase"] = message or run.get("phase", "")
        run["progress"] = value
        store.put(code_coverage.RUNS, run_id, run)
        report(value, message, runtime)

    image = ""
    network = ""
    volume = ""
    deps: dict[str, Any] = {}
    service: dict[str, Any] = {}
    containers: list[str] = []
    results: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    reports: list[dict[str, Any]] = []
    parsed_reports: list[dict[str, Any]] = []
    collection_error = ""
    service_logs = ""
    def check_cancel() -> None:
        if task_runner.is_cancelled(task["id"]):
            raise task_runner.TaskCancelled("用户请求取消覆盖率运行")

    try:
        progress(15, "构建隔离服务镜像")
        build = coverage_runtime.build_image(pid, target, run_id, progress)
        image = build["image"]
        run["build"] = build
        run["status"] = "依赖启动中"
        progress(25, "创建隔离网络与报告卷")
        network = coverage_runtime.create_network(run_id)
        volume = coverage_runtime.create_report_volume(run_id)
        progress(30, "启动隔离数据依赖")
        deps = coverage_runtime.start_dependencies(pid, target, run_id, network, check_cancel, progress)
        containers.extend(deps.get("containers") or [])
        run["runtime"] = {"network": network, "dependencies": _public_deps(deps.get("items") or [])}
        run["status"] = "服务启动中"
        progress(42, "启动隔离服务并注入探针")
        service = coverage_runtime.start_service(
            pid, target, run_id, image, network, volume, deps, check_cancel, progress)
        containers.append(service["container"])
        run["runtime"].update({"serviceContainer": service["container"], "hostPort": service["hostPort"]})
        run["probe"] = service.get("probe") or {}
        run["status"] = "用例执行中"
        env = _run_env(pid, env_id, service, deps)
        mode_text = "pytest-xdist" if execution_mode == "pytest-xdist" else "原生并发"
        progress(55, f"在隔离环境执行 {len(cases)} 条 API 用例（{mode_text} · 并发 {concurrency}）")
        execution = execute_api_cases(
            pid, cases, env, timeout_seconds=timeout_seconds, retries=retries,
            concurrency=concurrency, execution_mode=execution_mode,
            on_progress=lambda index, total, case, result: progress(
                55 + int(25 * index / max(1, total)),
                f"已执行 {index}/{total} · {mode_text} · 并发 {concurrency} · {case['id']} {result['verdict']}"),
        )
        results = execution["results"]
        counts = {"passed": execution["passed"], "failed": execution["failed"],
                  "skipped": execution["skipped"]}
        run.update(counts)
        progress(82, "停止服务并采集覆盖率报告")
        stopped = coverage_runtime.stop_service(service, target.get("language") or "")
        service_logs = stopped.get("logs") or ""
        try:
            collected = coverage_runtime.collect_report(pid, target, service, run_id, progress)
            reports.append(collected)
            for item in reports:
                parsed = code_coverage.parse_report(item["text"], item["format"], target.get("service") or "")
                parsed["probeVersion"] = (item.get("probe") or {}).get("version", "")
                parsed_reports.append(parsed)
                store.put(code_coverage.REPORTS, f"{run_id}-{target['id']}", {
                    **parsed, "id": f"{run_id}-{target['id']}", "runId": run_id,
                    "targetId": target["id"], "format": item["format"],
                    "probeVersion": (item.get("probe") or {}).get("version", ""),
                })
            run["probe"] = {**(service.get("probe") or {}), "reportPath": (service.get("probe") or {}).get("reportPath", "")}
        except Exception as exc:  # noqa: BLE001 —— 采集失败不吞用例结果
            collection_error = f"{type(exc).__name__}: {exc}"
            run["probe"] = {**(service.get("probe") or {}), "error": collection_error}
        run["overall"] = code_coverage.report_summary(parsed_reports) if parsed_reports else {}
        endpoints = code_coverage.endpoint_coverage(pid, target, parsed_reports)
        run["endpoints"] = endpoints
        overall_status = "已完成" if parsed_reports else ("采集失败" if collection_error else "未采集")
        run["status"] = overall_status
        run["error"] = collection_error
        scope_label = "全量" if scope == "full" else "部分"
        coverage = _coverage_summary(scope_label, overall_status, parsed_reports, endpoints,
                                     target, run.get("probe") or {}, now_label())
        duration_ms = int((time.perf_counter() - started) * 1000)
        api_report = _create_api_report(pid, task, run, results, counts, endpoints, coverage, duration_ms, env)
        run["reportId"] = api_report["id"]
        run["baselineEligible"] = bool(scope == "full" and parsed_reports)
        run["finishedAt"] = now_label()
        run["durationMs"] = duration_ms
        if run["baselineEligible"]:
            baseline = code_coverage.save_baseline(pid, run)
            run["baselineId"] = baseline["id"]
        store.put(code_coverage.RUNS, run_id, run)
        return (f"{overall_status}：通过 {counts.get('passed', 0)}/{len(results)}，"
                f"覆盖方法 {coverage['methodPercent']}%，行 {coverage['linePercent']}%")
    except task_runner.TaskCancelled:
        run["status"] = "已取消"
        run["finishedAt"] = now_label()
        run["durationMs"] = int((time.perf_counter() - started) * 1000)
        store.put(code_coverage.RUNS, run_id, run)
        raise
    except Exception as exc:  # noqa: BLE001
        phase = getattr(exc, "phase", "")
        if phase in {"构建失败", "依赖启动失败", "服务启动失败", "数据初始化失败"}:
            run["status"] = "环境启动失败"
        elif phase == "配置错误":
            run["status"] = "配置错误"
        elif phase == "采集失败":
            run["status"] = "采集失败"
        else:
            run["status"] = "环境启动失败"
        run["phase"] = phase or run.get("phase", "")
        run["error"] = f"{type(exc).__name__}: {exc}"
        run["finishedAt"] = now_label()
        run["durationMs"] = int((time.perf_counter() - started) * 1000)
        store.put(code_coverage.RUNS, run_id, run)
        raise
    finally:
        cleanup = coverage_runtime.cleanup(run_id, containers=containers, network=network, volume=volume)
        run["cleanup"] = cleanup
        if service_logs:
            run["runtime"] = {**(run.get("runtime") or {}), "serviceLogTail": service_logs[-6000:]}
        if image:
            run["build"] = {**(run.get("build") or {}), "image": image}
        store.put(code_coverage.RUNS, run_id, run)
        try:
            target_doc = code_coverage.get_target(pid, target["id"])
            target_doc["lastRun"] = {
                "at": now_label(), "runId": run_id, "status": run.get("status"),
                "phase": run.get("phase"), "error": run.get("error", ""),
                "cleanup": (run.get("cleanup") or {}).get("status", ""),
            }
            store.put(code_coverage.TARGETS, target_doc["id"], target_doc)
        except Exception:  # noqa: BLE001 —— 目标被删除不应影响运行记录落库
            pass


class RuntimeFailure(RuntimeError):
    def __init__(self, phase: str, message: str) -> None:
        super().__init__(message)
        self.phase = phase


def _rerun(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    return task_runner.dispatch(pid, src.get("name") or "覆盖率运行", src.get("type") or "测试执行",
                                user_name, kind="api_coverage_run", payload=payload)


task_runner.register("api_coverage_run", run_coverage)
task_service.register_rerunnable("api_coverage_run", _rerun)
