"""压测执行编排：就绪检查、启动、实时指标、优雅停止、终态落库。

进程生命周期：每次执行独占工作目录与端口；停止发 SIGINT 让 k6 正常收尾并写汇总，
超时（持续时长 + 60s 宽限）才 SIGKILL，结束后清理临时脚本。
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
from typing import Any

from fastapi import HTTPException

from .. import task_runner
from ..logic import now_label
from ..store import store
from . import engine, k6_script, models as m, sla as sla_mod
from .metrics import RunMetrics

KIND = "perf_run"
GRACE_SECONDS = 60
MAX_PERSISTED_POINTS = 300  # 落库的图表点数上限（超出按步长抽样）

_RUNS: dict[str, "_Running"] = {}
_LOCK = threading.Lock()


class _Running:
    """一次正在进行的执行：进程、指标聚合、工作目录。"""

    def __init__(self, execution_id: str, workdir: str, proc: subprocess.Popen, metrics: RunMetrics,
                 stop_reason: list[str]) -> None:
        self.execution_id = execution_id
        self.workdir = workdir
        self.proc = proc
        self.metrics = metrics
        self.stop_requested = False
        self.stop_reason = stop_reason

    def stop(self, reason: str = "用户停止") -> None:
        self.stop_requested = True
        self.stop_reason.append(reason)
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGINT)
        except (OSError, ProcessLookupError):
            pass

    def kill(self) -> None:
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# ---------------------------------------------------------------- 数据集辅助
def _dataset_for(pid: str, scenario: dict[str, Any]) -> dict[str, Any] | None:
    dataset_id = scenario.get("datasetId")
    if not dataset_id:
        return None
    return store.get(m.DATASETS, dataset_id, pid)


def _substitute(text: str, variables: list[dict[str, Any]]) -> str:
    mapping = {pair.get("name"): pair.get("value", "") for pair in variables or []}
    out = str(text or "")
    for name, value in mapping.items():
        if not name:
            continue
        out = out.replace("${" + name + "}", str(value))
    return out


def _probe_target(url: str, timeout: float = 3.0) -> bool:
    """探测目标是否可达：连得上就算可达，不看状态码（4xx/5xx 也说明服务在）。"""
    try:
        import httpx

        with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
            client.request("HEAD", url)
        return True
    except Exception:  # noqa: BLE001 —— 连接失败、超时、DNS 失败都算不可达
        try:
            import httpx

            with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                client.get(url)
            return True
        except Exception:  # noqa: BLE001
            return False


def _is_loopback(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if host in ("localhost", "0.0.0.0", "::1", "[::1]"):
        return True
    if host.startswith("127."):
        return True
    return False


# ---------------------------------------------------------------- 就绪检查
def readiness(pid: str, scenario: dict[str, Any]) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    warnings: list[str] = []

    ok, detail = engine.PerfEngine().available()
    if not ok:
        issues.append({"key": "k6", "message": detail})

    steps = scenario.get("steps") or []
    if not steps:
        issues.append({"key": "steps", "message": "场景还没有压测步骤，请先添加或从接口导入"})

    thread = scenario.get("thread") or {}
    vus = int(thread.get("vus") or 0)
    if vus < 1:
        issues.append({"key": "vus", "message": "并发数至少为 1"})
    if vus > m.MAX_VUS:
        issues.append({"key": "vus", "message": f"当前执行能力上限为 {m.MAX_VUS}，请降低并发"})
    if int(thread.get("durationSeconds") or 0) <= 0 and int(thread.get("loops") or 0) <= 0:
        issues.append({"key": "duration", "message": "需设置持续时长或循环次数"})
    if int(thread.get("rampUpSeconds") or 0) > int(thread.get("durationSeconds") or 0) > 0:
        issues.append({"key": "rampUp", "message": "ramp-up 时长不能超过持续时长"})

    variables = scenario.get("variables") or []
    loopback_found = None
    for step in steps:
        url = _substitute(step.get("url", ""), variables)
        if not url:
            issues.append({"key": "url", "message": f"步骤「{step.get('name')}」缺少 URL"})
            continue
        if _is_loopback(url):
            loopback_found = url
            break
    if loopback_found:
        issues.append({
            "key": "loopback",
            "message": f"目标地址 {loopback_found} 为回环地址，请填写被测服务的真实地址",
        })
    elif steps:
        first_url = _substitute(steps[0].get("url", ""), variables)
        if first_url.startswith(("http://", "https://")) and not _probe_target(first_url):
            issues.append({
                "key": "target",
                "message": f"目标地址不可达：{first_url}（请确认服务已启动且网络可达）",
            })

    if not os.getenv("PERF_PROMETHEUS_URL"):
        warnings.append("未配置 Prometheus（PERF_PROMETHEUS_URL），历史指标仅保留本次执行汇总")

    return {"ok": not issues, "issues": issues, "warnings": warnings}


# ---------------------------------------------------------------- 执行
def create_execution(pid: str, scenario: dict[str, Any], trigger: str) -> dict[str, Any]:
    doc = {
        "id": m.next_id(m.EXECUTIONS, "PFE"),
        "projectId": pid,
        "scenarioId": scenario.get("id", ""),
        "scenarioName": scenario.get("name", ""),
        "status": "排队中",
        "samples": 0,
        "errorRate": 0.0,
        "p90": 0.0,
        "p95": 0.0,
        "p99": 0.0,
        "tps": 0.0,
        "trigger": trigger,
        "startedAt": now_label(),
        "finalized": False,
    }
    store.put(m.EXECUTIONS, doc["id"], doc)
    return doc


def start(pid: str, scenario: dict[str, Any], trigger: str) -> dict[str, Any]:
    """就绪检查 → 建执行记录 → 派发后台任务。返回执行记录与任务 id。"""
    check = readiness(pid, scenario)
    if not check["ok"]:
        raise HTTPException(400, "；".join(item["message"] for item in check["issues"]))

    execution = create_execution(pid, scenario, trigger)
    task = task_runner.dispatch(
        pid,
        f"压测 · {scenario.get('name', '')}",
        "性能测试",
        trigger,
        kind=KIND,
        payload={
            "executionId": execution["id"],
            "scenarioId": scenario.get("id", ""),
            "link": f"/project/{pid}/perf/runs/{execution['id']}",
        },
    )
    execution["taskId"] = task["id"]
    store.put(m.EXECUTIONS, execution["id"], execution)
    return {"execution": execution, "taskId": task["id"]}


def stop(pid: str, execution_id: str) -> dict[str, Any]:
    execution = get_execution(pid, execution_id)
    if execution.get("status") != "运行中":
        raise HTTPException(409, "该执行不在运行中")
    with _LOCK:
        running = _RUNS.get(execution_id)
    if not running:
        # 进程已退出但状态尚未回写：直接标记停止
        execution.update({"status": "已停止", "finishedAt": now_label(), "finalized": True})
        store.put(m.EXECUTIONS, execution_id, execution)
        return execution
    running.stop("用户停止")
    return get_execution(pid, execution_id)


def get_execution(pid: str, execution_id: str) -> dict[str, Any]:
    doc = store.get(m.EXECUTIONS, execution_id, pid)
    if not doc:
        raise HTTPException(404, "执行记录不存在")
    return doc


def list_executions(pid: str) -> list[dict[str, Any]]:
    return list(reversed(store.all(m.EXECUTIONS, pid)))


def remove_execution(pid: str, execution_id: str) -> None:
    doc = get_execution(pid, execution_id)
    if doc.get("status") == "运行中":
        raise HTTPException(409, "运行中的执行不能删除，请先停止")
    store.delete(m.EXECUTIONS, execution_id)


def live_metrics(pid: str, execution_id: str) -> dict[str, Any]:
    """跑测中取内存聚合；已结束取落库的降采样序列。"""
    with _LOCK:
        running = _RUNS.get(execution_id)
    if running:
        snapshot = running.metrics.snapshot()
        return snapshot
    execution = get_execution(pid, execution_id)
    points = execution.get("points") or []
    return {
        "running": False,
        "source": "history" if points else "none",
        "points": points,
        "transactions": execution.get("transactions") or [],
        "note": execution.get("metricsNote"),
    }


def _downsample(points: list[dict[str, Any]], limit: int = MAX_PERSISTED_POINTS) -> list[dict[str, Any]]:
    if len(points) <= limit:
        return points
    step = max(1, len(points) // limit)
    return points[::step][:limit]


def _finalize(pid: str, execution_id: str, scenario: dict[str, Any], summary: dict[str, Any] | None,
              metrics: RunMetrics, error: str | None) -> None:
    execution = store.get(m.EXECUTIONS, execution_id, pid) or {}
    snapshot = metrics.snapshot()
    points = _downsample(snapshot["points"])
    update: dict[str, Any] = {
        "points": points,
        "transactions": snapshot["transactions"],
        "finalized": True,
        "finishedAt": now_label(),
    }
    if summary:
        result = sla_mod.evaluate(summary, scenario.get("sla") or {})
        # 统一从 sla._metric_values 取，兼容 k6 0.x/1.x 两种 summary 结构
        duration_values = sla_mod._metric_values(summary, "http_req_duration")
        failed_values = sla_mod._metric_values(summary, "http_req_failed")
        reqs_values = sla_mod._metric_values(summary, "http_reqs")
        update.update({
            "samples": int(reqs_values.get("count") or result["samples"]),
            "errorRate": round(float(failed_values.get("rate") or 0.0) * 100.0, 2),
            "p90": round(float(duration_values.get("p(90)") or 0.0), 1),
            "p95": round(float(duration_values.get("p(95)") or 0.0), 1),
            "p99": round(float(duration_values.get("p(99)") or 0.0), 1),
            "tps": round(float(reqs_values.get("rate") or 0.0), 2),
            "sla": result,
        })
    if not os.getenv("PERF_PROMETHEUS_URL"):
        update["metricsNote"] = "未配置 Prometheus：图表为本次执行的降采样快照，长期留存与跨执行对比需接入 Prometheus"
    if error:
        update["error"] = error
    execution.update(update)
    if error and execution.get("status") in ("排队中", "运行中"):
        execution["status"] = "失败"
    elif execution.get("status") == "运行中":
        execution["status"] = "已完成" if not error else "失败"
    store.put(m.EXECUTIONS, execution_id, execution)
    metrics.mark_finished()


def execute(task: dict[str, Any], report) -> str:
    """task_runner 执行器：跑一次压测并回写结果。"""
    payload = task.get("payload") or {}
    pid = task.get("projectId", "")
    execution_id = payload.get("executionId", "")
    scenario = store.get(m.SCENARIOS, payload.get("scenarioId", ""), pid)
    if not scenario:
        raise RuntimeError("压测场景不存在或已被删除")

    dataset = _dataset_for(pid, scenario)
    workdir = tempfile.mkdtemp(prefix="perf-run-")
    summary_path = os.path.join(workdir, "summary.json")
    metrics_path = os.path.join(workdir, "metrics.jsonl")
    script_path = os.path.join(workdir, "script.js")
    log_path = os.path.join(workdir, "k6.log")

    try:
        with open(script_path, "w", encoding="utf-8") as handle:
            handle.write(k6_script.build_script(scenario, dataset))
        if dataset:
            with open(os.path.join(workdir, "dataset.csv"), "w", encoding="utf-8", newline="") as handle:
                handle.write(k6_script.dataset_csv(dataset))

        port = _free_port()
        prom_url = os.getenv("PERF_PROMETHEUS_URL", "").strip()
        prometheus = bool(prom_url)
        args = engine.build_args(script_path, port, summary_path, metrics_path, prometheus)
        metrics = RunMetrics()
        stop_reason: list[str] = []

        child_env = dict(os.environ)
        if prometheus:
            # k6 的 remote-write 目标默认是 localhost:9090；把平台配置的地址传给子进程，
            # 否则配置了 PERF_PROMETHEUS_URL 也推不到正确的地方。
            write_url = prom_url if prom_url.rstrip("/").endswith("/api/v1/write") else prom_url.rstrip("/") + "/api/v1/write"
            child_env["K6_PROMETHEUS_RW_SERVER_URL"] = write_url

        with open(log_path, "w", encoding="utf-8") as log_handle:
            proc = subprocess.Popen(
                args, cwd=workdir, stdout=log_handle, stderr=subprocess.STDOUT,
                start_new_session=True, env=child_env,
            )
        running = _Running(execution_id, workdir, proc, metrics, stop_reason)
        with _LOCK:
            _RUNS[execution_id] = running

        execution = store.get(m.EXECUTIONS, execution_id, pid) or {}
        execution["status"] = "运行中"
        execution["pid"] = proc.pid
        store.put(m.EXECUTIONS, execution_id, execution)

        thread = scenario.get("thread") or {}
        planned = int(thread.get("durationSeconds") or 0) or 60
        deadline = time.time() + planned + GRACE_SECONDS
        last_persist = 0.0
        cancelled = False

        while True:
            if proc.poll() is not None:
                break
            metrics.feed_from_file(metrics_path)
            elapsed = time.time() - (deadline - planned - GRACE_SECONDS)
            progress = 10 + int(min(85, max(0.0, elapsed / planned * 85)))
            try:
                report(progress, f"压测进行中 · {int(elapsed)}s / {planned}s")
            except task_runner.TaskCancelled:
                cancelled = True
                running.stop("用户暂停")
                break
            now = time.time()
            if now - last_persist >= 2:
                last_persist = now
                snapshot = metrics.snapshot()
                latest = store.get(m.EXECUTIONS, execution_id, pid)
                if latest:
                    latest["live"] = snapshot
                    store.put(m.EXECUTIONS, execution_id, latest)
                # row36：把实时快照推到 InfluxDB 持久化（失败不影响主流程）
                try:
                    from . import influx as influx_mod

                    if influx_mod.enabled():
                        status_code = int(str(snapshot.get("status") or "200").split()[0]) \
                            if str(snapshot.get("status") or "")[:1].isdigit() else 200
                        influx_mod.write_metrics([{
                            "route": str(scenario.get("name") or execution_id),
                            "method": "GET",
                            "status": status_code,
                            "duration_ms": float(snapshot.get("p95") or 0),
                            "error": bool(snapshot.get("errorRate") or 0),
                        }], scenario=str(scenario.get("name") or ""), run_id=str(execution_id))
                except Exception:  # noqa: BLE001 - 采集失败不能中断压测
                    pass
            if now > deadline:
                running.kill()
                stop_reason.append("执行超时被强制结束")
                break
            time.sleep(1)

        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            running.kill()
        # 收尾：把剩下的采样读完
        for _ in range(3):
            metrics.feed_from_file(metrics_path)
            time.sleep(0.2)

        summary = None
        if os.path.exists(summary_path):
            try:
                with open(summary_path, "r", encoding="utf-8") as handle:
                    summary = json.load(handle)
            except (OSError, json.JSONDecodeError):
                summary = None

        log_tail = ""
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as handle:
                log_tail = "".join(handle.readlines()[-20:]).strip()[-4000:]
        except OSError:
            log_tail = ""

        error = None
        if proc.returncode not in (0, None) and not stop_reason:
            error = f"k6 退出码 {proc.returncode}" + (f"：{log_tail}" if log_tail else "")
        # 停止/超时必须在落库前把状态定下来：_finalize 只在「运行中」时改写状态，
        # 否则会被覆盖成「已完成」，把用户主动停止误报成成功。
        if stop_reason or cancelled:
            current = store.get(m.EXECUTIONS, execution_id, pid) or {}
            if current.get("status") in ("排队中", "运行中"):
                current["status"] = "已停止"
                current["stopReason"] = "；".join(stop_reason) or "用户暂停"
                store.put(m.EXECUTIONS, execution_id, current)
        _finalize(pid, execution_id, scenario, summary, metrics, error)

        final = store.get(m.EXECUTIONS, execution_id, pid) or {}
        if cancelled:
            raise task_runner.TaskCancelled("用户请求暂停")
        if error:
            raise RuntimeError(error)
        verdict = (final.get("sla") or {}).get("verdict", "无结论")
        return f"压测完成 · 判定 {verdict} · 样本 {final.get('samples', 0)}"
    finally:
        with _LOCK:
            _RUNS.pop(execution_id, None)
        shutil.rmtree(workdir, ignore_errors=True)


def mark_interrupted() -> int:
    """服务重启对账：进程内执行线程无法跨重启存活，把残留「运行中」如实标记为失败。

    与 task_runner.mark_interrupted 同一思路：不假装还在跑，避免页面永远停在运行中。
    """
    count = 0
    for execution in store.all(m.EXECUTIONS):
        if execution.get("status") != "运行中":
            continue
        execution_id = execution.get("id", "")
        with _LOCK:
            if execution_id in _RUNS:
                continue
        execution.update({
            "status": "失败",
            "error": "服务重启中断：压测进程已随服务停止",
            "finishedAt": now_label(),
            "finalized": True,
        })
        store.put(m.EXECUTIONS, execution_id, execution)
        count += 1
    return count


def register() -> None:
    task_runner.register(KIND, execute)
