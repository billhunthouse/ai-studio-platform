"""压测执行编排的集成测试：用假 k6 可执行文件验证三条生命周期路径。

真实 k6 不要求在 CI 环境安装——这里用一个写 metrics/summary 的假二进制替代，
验证的是平台侧编排：参数拼装、增量取数、停止、超时强杀与终态落库。
"""
from __future__ import annotations

import os
import stat
import sys
import threading
import time

import pytest

from app.perf import runner, service

FAKE_K6 = '''#!/usr/bin/env python3
import json, sys, time, os, signal

args = sys.argv[1:]
if args and args[0] == "version":
    print("k6 v0.54.0 (fake)")
    sys.exit(0)

summary_path = None
metrics_path = None
sleep_seconds = float(os.environ.get("FAKE_K6_SLEEP", "0.9"))
stopped = {"flag": False}

for i, arg in enumerate(args):
    if arg == "--summary-export" and i + 1 < len(args):
        summary_path = args[i + 1]
    if arg == "--out" and i + 1 < len(args) and args[i + 1].startswith("json="):
        metrics_path = args[i + 1][5:]

def on_int(*_):
    stopped["flag"] = True

signal.signal(signal.SIGINT, on_int)

started = time.time()
iteration = 0
while time.time() - started < sleep_seconds:
    if stopped["flag"]:
        break
    if metrics_path:
        with open(metrics_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"type": "Point", "metric": "http_req_duration",
                                     "data": {"value": 100 + iteration, "time": time.time(),
                                              "tags": {"name": "登录"}}}) + "\\n")
            handle.write(json.dumps({"type": "Point", "metric": "http_reqs",
                                     "data": {"value": 1, "time": time.time(),
                                              "tags": {"name": "登录"}}}) + "\\n")
    iteration += 1
    time.sleep(0.2)

if summary_path:
    with open(summary_path, "w", encoding="utf-8") as handle:
        json.dump({"metrics": {
            "http_req_duration": {"values": {"p(90)": 110.0, "p(95)": 115.0, "p(99)": 118.0}},
            "http_req_failed": {"values": {"rate": 0.0}},
            "http_reqs": {"values": {"count": iteration, "rate": float(iteration) / max(1.0, time.time() - started)}},
        }}, handle)
sys.exit(0 if not stopped["flag"] else 0)
'''


@pytest.fixture()
def fake_k6(tmp_path, monkeypatch):
    binary = tmp_path / "k6"
    binary.write_text(FAKE_K6, encoding="utf-8")
    binary.chmod(binary.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PERF_K6_BIN", str(binary))
    monkeypatch.setenv("PERF_PROMETHEUS_URL", "http://127.0.0.1:9/prom")
    monkeypatch.delenv("FAKE_K6_SLEEP", raising=False)
    return binary


def _scenario(pid: str, duration: int = 3):
    return service.create_scenario(pid, {
        "name": "编排放烟",
        "thread": {"vus": 2, "rampUpSeconds": 0, "durationSeconds": duration, "loops": 0},
        "variables": [{"name": "base", "value": "https://example.com"}],
        "sla": {"p95Ms": 500, "errorRatePercent": 1, "minTps": 0},
        "steps": [{
            "name": "登录", "method": "GET", "url": "${base}/ping",
            "headers": [], "params": [], "bodyType": "none", "body": "", "thinkTime": 0,
            "extractors": [], "assertions": [],
        }],
    })


def _task(pid: str, scenario: dict, execution: dict):
    return {
        "id": "T-test",
        "projectId": pid,
        "payload": {"executionId": execution["id"], "scenarioId": scenario["id"]},
    }


def _noop_report(*_args, **_kwargs):
    return None


def test_execute_completes_and_persists_metrics(fake_k6):
    pid = "proj-perf-complete"
    scenario = _scenario(pid, duration=3)
    execution = runner.create_execution(pid, scenario, "pytest")

    message = runner.execute(_task(pid, scenario, execution), _noop_report)

    final = runner.get_execution(pid, execution["id"])
    assert final["status"] == "已完成", message
    assert final["samples"] > 0
    # 假 k6 只产生个位数样本，低于判定门槛 50：如实给「证据不足」而不是硬给结论
    assert final["sla"]["verdict"] == "证据不足"
    assert len(final["points"]) > 0
    assert final["transactions"][0]["name"] == "登录"
    # 工作目录已清理
    assert runner._RUNS == {}


def test_stop_marks_execution_stopped(fake_k6, monkeypatch):
    monkeypatch.setenv("FAKE_K6_SLEEP", "20")
    pid = "proj-perf-stop"
    scenario = _scenario(pid, duration=20)
    execution = runner.create_execution(pid, scenario, "pytest")

    done = threading.Event()

    def run():
        try:
            runner.execute(_task(pid, scenario, execution), _noop_report)
        except Exception:  # 停止路径会抛 TaskCancelled，测试只关心落库状态
            pass
        finally:
            done.set()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    # 必须等到状态回写为「运行中」再停止：否则会撞上 409（执行尚未开始）
    deadline = time.time() + 10
    while time.time() < deadline:
        if runner.get_execution(pid, execution["id"]).get("status") == "运行中":
            break
        time.sleep(0.05)
    assert runner.get_execution(pid, execution["id"]).get("status") == "运行中"
    assert execution["id"] in runner._RUNS

    runner.stop(pid, execution["id"])
    assert done.wait(15)
    final = runner.get_execution(pid, execution["id"])
    assert final["status"] == "已停止"


def test_timeout_kills_process(fake_k6, monkeypatch):
    monkeypatch.setenv("FAKE_K6_SLEEP", "30")
    monkeypatch.setattr(runner, "GRACE_SECONDS", 0)
    pid = "proj-perf-timeout"
    scenario = _scenario(pid, duration=1)
    execution = runner.create_execution(pid, scenario, "pytest")

    runner.execute(_task(pid, scenario, execution), _noop_report)
    final = runner.get_execution(pid, execution["id"])
    assert final["status"] in ("已停止", "失败")
    assert final.get("finishedAt")


def test_nonzero_exit_marks_failed(tmp_path, monkeypatch):
    binary = tmp_path / "k6"
    binary.write_text("#!/bin/sh\necho 'boom' 1>&2\nexit 3\n", encoding="utf-8")
    binary.chmod(binary.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PERF_K6_BIN", str(binary))
    monkeypatch.setenv("PERF_PROMETHEUS_URL", "http://127.0.0.1:9/prom")

    pid = "proj-perf-fail"
    scenario = _scenario(pid, duration=1)
    execution = runner.create_execution(pid, scenario, "pytest")

    with pytest.raises(RuntimeError):
        runner.execute(_task(pid, scenario, execution), _noop_report)
    final = runner.get_execution(pid, execution["id"])
    assert final["status"] == "失败"
    assert "退出码 3" in final["error"]


def test_mark_interrupted_reconciles_running_executions(fake_k6):
    pid = "proj-perf-orphan"
    scenario = _scenario(pid, duration=3)
    execution = runner.create_execution(pid, scenario, "pytest")
    execution["status"] = "运行中"
    from app.store import store as doc_store
    from app.perf import models as m

    doc_store.put(m.EXECUTIONS, execution["id"], execution)

    count = runner.mark_interrupted()
    assert count >= 1
    final = runner.get_execution(pid, execution["id"])
    assert final["status"] == "失败"
    assert "服务重启中断" in final["error"]
    assert final["finalized"] is True
