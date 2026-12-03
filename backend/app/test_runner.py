"""真实单测运行与行覆盖率（对照代码分析手册 4.2）。

安全边界（默认关闭，项目负责人显式开启）：
- **只在临时副本中运行**：复制仓库源码到临时目录（排除 .git/依赖/构建产物），原仓库零写入；
- **环境变量清洗**：只保留 PATH/HOME/LANG/TMPDIR 等基础变量，**不携带 LLM_API_KEY、数据库口令等平台凭证**；
- **超时与输出上限**：默认 180 秒超时；stdout 写文件后只保留尾部，避免内存与响应体膨胀；
- **仅支持 Python / pytest**（Node 需要隔离安装依赖，当前明确不支持）；运行失败区分「环境缺失」与「代码失败」。

覆盖率为真实执行结果（pytest-cov），与静态估算分开展示，不可混用。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import repos as repos_service
from .logic import now_label
from .store import store

CONFIG = "test_configs"
RUNS = "test_runs"
COPY_IGNORE = {".git", "node_modules", ".venv", "venv", "__pycache__", "target",
               "dist", "build", "out", ".idea", ".next", "coverage", ".pytest_cache"}
KEEP_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP")
ENV_HINTS = ("No module named", "ModuleNotFoundError", "ImportError while loading conftest",
             "command not found", "Connection refused")
OUTPUT_TAIL_CHARS = 8000

# 运行时调用探针：在每条测试执行期间开启 profiler，记录仓库内的真实调用（含动态调用）
PROBE_SOURCE = """import json
import os
import sys
from pathlib import Path

import pytest

_root = Path.cwd().resolve()
_calls = {}


def _rel(name):
    try:
        path = Path(name).resolve()
        if not path.is_file():  # 跳过 <frozen ...> 等虚拟文件
            return ""
        return path.relative_to(_root).as_posix()
    except Exception:
        return ""


def _prof(frame, event, _arg):
    if event != "call":
        return
    callee = frame.f_code
    callee_file = _rel(callee.co_filename)
    if not callee_file:
        return
    caller = frame.f_back
    if caller is None:
        return
    caller_file = _rel(caller.f_code.co_filename)
    if not caller_file:
        return
    key = (caller_file, caller.f_code.co_name, caller.f_lineno,
           callee_file, callee.co_name, callee.co_firstlineno)
    _calls[key] = _calls.get(key, 0) + 1


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    sys.setprofile(_prof)
    try:
        yield
    finally:
        sys.setprofile(None)


def pytest_sessionfinish(session, exitstatus):
    out = os.environ.get("AST_RUNTIME_CALLS")
    if not out:
        return
    data = [
        {"callerFile": k[0], "callerFunc": k[1], "callerLine": k[2],
         "calleeFile": k[3], "calleeFunc": k[4], "calleeLine": k[5], "count": v}
        for k, v in _calls.items()
    ]
    Path(out).write_text(json.dumps(data))
"""


def get_config(pid: str) -> dict[str, Any]:
    doc = store.get(CONFIG, f"tc-{pid}", pid) or {}
    return {
        "enabled": bool(doc.get("enabled", False)),
        "runner": doc.get("runner") or "pytest",
        "timeoutSeconds": int(doc.get("timeoutSeconds") or 180),
        "note": "真实运行会执行仓库里的测试代码；默认关闭，仅对信任仓库开启。当前仅支持 pytest。",
    }


def save_config(pid: str, body: dict[str, Any], actor: str) -> dict[str, Any]:
    runner = str(body.get("runner") or "pytest")
    if runner != "pytest":
        raise HTTPException(400, "当前仅支持 pytest（Node 需隔离安装依赖，暂不支持）")
    timeout = int(body.get("timeoutSeconds") or 180)
    if not 30 <= timeout <= 600:
        raise HTTPException(400, "超时时间需在 30–600 秒之间")
    doc = {
        "id": f"tc-{pid}", "projectId": pid, "enabled": bool(body.get("enabled")),
        "runner": runner, "timeoutSeconds": timeout, "updatedBy": actor, "updatedAt": now_label(),
    }
    store.put(CONFIG, doc["id"], doc)
    return get_config(pid)


def _copy_repo(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*COPY_IGNORE))


def _scrubbed_env() -> dict[str, str]:
    from .subprocess_env import scrubbed_env
    return scrubbed_env(KEEP_ENV)


def _counts(output: str) -> dict[str, int]:
    def grab(pattern: str) -> int:
        found = re.findall(pattern, output)
        return sum(int(n) for n in found)

    return {
        "passed": grab(r"(\d+) passed"),
        "failed": grab(r"(\d+) failed"),
        "errors": grab(r"(\d+) errors?"),
        "skipped": grab(r"(\d+) skipped"),
    }


def _classify(rc: int, counts: dict[str, int], output: str) -> tuple[str, list[str]]:
    if "no tests ran" in output or rc == 5:
        return "no-tests", []
    if counts["failed"] == 0 and counts["errors"] == 0 and rc == 0:
        return "passed", []
    env_issues = [hint for hint in ENV_HINTS if hint.lower() in output.lower()]
    if counts["passed"] == 0 and env_issues:
        return "env-issue", env_issues
    return "failed", []


def _coverage(cov_path: Path) -> dict[str, Any]:
    try:
        data = json.loads(cov_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    totals = data.get("totals") or {}
    files = []
    for rel, item in (data.get("files") or {}).items():
        summary = item.get("summary") or {}
        files.append({
            "file": rel, "percent": round(float(summary.get("percent_covered") or 0), 1),
            "statements": int(summary.get("num_statements") or 0),
            "covered": int(summary.get("covered_lines") or 0),
        })
    files.sort(key=lambda f: f["percent"])
    return {
        "percent": round(float(totals.get("percent_covered") or 0), 1),
        "statements": int(totals.get("num_statements") or 0),
        "coveredLines": int(totals.get("covered_lines") or 0),
        "files": files[:30],
    }


def run_pytest(repo: dict[str, Any], timeout: int, report) -> dict[str, Any]:
    src = Path(repo.get("path") or "")
    if not src.is_dir():
        raise RuntimeError(f"仓库目录不存在：{src}")
    with tempfile.TemporaryDirectory(prefix="ast-test-run-") as temp:
        work = Path(temp) / "repo"
        cov_path = Path(temp) / "coverage.json"
        report(20, "复制仓库到临时目录（不写入原仓库）")
        _copy_repo(src, work)
        # 运行时调用探针放在仓库副本之外（避免进入覆盖率统计），通过 PYTHONPATH 注入
        probe_dir = Path(temp) / "probe"
        probe_dir.mkdir()
        (probe_dir / "ast_runtime_probe.py").write_text(PROBE_SOURCE, encoding="utf-8")
        runtime_path = Path(temp) / "runtime_calls.json"
        report(40, "运行 pytest（环境变量已清洗）")
        started = time.time()
        cmd = [sys.executable, "-m", "pytest", "-q", "--disable-warnings", "--maxfail=100",
               "-p", "ast_runtime_probe",
               f"--cov={work}", f"--cov-report=json:{cov_path}"]
        out_file = Path(temp) / "pytest.log"
        timed_out = False
        env = {**_scrubbed_env(), "PYTHONPATH": f"{probe_dir}:{work}", "AST_RUNTIME_CALLS": str(runtime_path)}
        with out_file.open("w", encoding="utf-8", errors="ignore") as handle:
            try:
                proc = subprocess.run(cmd, cwd=str(work), stdout=handle, stderr=subprocess.STDOUT,
                                      timeout=timeout, env=env)
                rc = proc.returncode
            except subprocess.TimeoutExpired:
                timed_out = True
                rc = -1
        duration = round(time.time() - started, 1)
        output = out_file.read_text(encoding="utf-8", errors="ignore")
        counts = _counts(output)
        status, env_issues = ("timeout", []) if timed_out else _classify(rc, counts, output)
        if timed_out:
            env_issues = [f"超时（>{timeout}s）"]
        runtime_calls: list[dict[str, Any]] = []
        try:
            if runtime_path.exists():
                runtime_calls = json.loads(runtime_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            runtime_calls = []
        report(85, f"解析结果：{status}（{counts['passed']} 通过 / {counts['failed']} 失败），"
                   f"记录运行时调用 {len(runtime_calls)} 条")
        return {
            "status": status, "returnCode": rc, "counts": counts, "envIssues": env_issues,
            "coverage": _coverage(cov_path), "durationSeconds": duration,
            "outputTail": output[-OUTPUT_TAIL_CHARS:],
            "runtimeCalls": runtime_calls,
        }


def run_executor(task: dict, report) -> str:
    from . import task_runner  # noqa: F401

    pid = task["projectId"]
    payload = task.get("payload") or {}
    repo = repos_service.get_repo(pid, str(payload.get("repoId")))
    config = get_config(pid)
    if not config["enabled"]:
        raise RuntimeError("真实单测运行未开启：请项目负责人先在「测试覆盖（真实）」中打开开关")
    if repo.get("status") != "已就绪":
        raise RuntimeError("仓库未就绪：请先在「仓库接入」完成克隆")

    report(10, f"仓库：{repo['name']}")
    result = run_pytest(repo, config["timeoutSeconds"], report)

    # 运行时调用补图：合并进该仓库的调用图（静态看不到的动态调用在图上补齐并标记）
    runtime_calls = result.pop("runtimeCalls", [])
    runtime_summary: dict[str, Any] = {"observed": len(runtime_calls)}
    try:
        from . import callgraph

        merged = callgraph.merge_runtime(pid, repo["id"], runtime_calls)
        runtime_summary.update(merged)
    except Exception as exc:  # noqa: BLE001 —— 补图失败不影响运行结果本身
        runtime_summary["error"] = f"{type(exc).__name__}: {exc}"[:200]
    result["runtime"] = runtime_summary
    seq = len(store.all(RUNS, pid)) + 1
    doc = {
        "id": f"TR-{seq}", "projectId": pid, "repoId": repo["id"], "repoName": repo.get("name", ""),
        "runner": "pytest", "finishedAt": now_label(), **result,
    }
    store.put(RUNS, doc["id"], doc)
    for old in store.all(RUNS, pid)[:-20]:
        store.delete(RUNS, old["id"])
    cov = result.get("coverage") or {}
    runtime = result.get("runtime") or {}
    return (f"{result['status']}：{result['counts']['passed']} 通过 / {result['counts']['failed']} 失败；"
            f"行覆盖率 {cov.get('percent', 0)}%（{result['durationSeconds']}s）；"
            f"运行时调用 {runtime.get('observed', 0)} 条，补图新增边 {runtime.get('addedEdges', 0)} 条")


def latest(pid: str, repo_id: str = "") -> dict[str, Any] | None:
    docs = list(reversed(store.all(RUNS, pid)))
    if repo_id:
        docs = [d for d in docs if d.get("repoId") == repo_id]
    return docs[0] if docs else None


def list_runs(pid: str, repo_id: str = "", limit: int = 20) -> list[dict[str, Any]]:
    docs = list(reversed(store.all(RUNS, pid)))
    if repo_id:
        docs = [d for d in docs if d.get("repoId") == repo_id]
    return [{k: d.get(k) for k in ("id", "repoId", "repoName", "status", "counts", "finishedAt", "durationSeconds")}
            | {"coveragePercent": (d.get("coverage") or {}).get("percent", 0)}
            for d in docs[:limit]]


from . import task_runner  # noqa: E402

task_runner.register("test_run", run_executor)