"""P1 可选执行模式：用 pytest-xdist 在独立进程执行 API 用例。

- 每条用例生成独立临时 pytest 文件，`--dist loadscope` 可按文件分发到 worker；
- worker 内复用平台执行逻辑（run_case_for_pytest），保留断言、DB 校验、中间件校验与重试；
- 结果通过每用例 JSON + JUnit XML 回收，保持原始用例顺序；
- 覆盖率仍由被运行的隔离服务探针采集，pytest worker 不负责覆盖率探针。
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Callable

from .logic import now_label
from .store import store
from .subprocess_env import broker_free_env

DEFAULT_WORKERS = 4
MAX_WORKERS = 8


class XdistUnavailable(RuntimeError):
    pass


def xdist_available() -> tuple[bool, str]:
    if importlib.util.find_spec("pytest") is None:
        return False, "当前 Python 环境未安装 pytest"
    if importlib.util.find_spec("xdist") is None:
        return False, "当前 Python 环境未安装 pytest-xdist，请先安装依赖：pip install pytest-xdist"
    return True, ""


def _safe_id(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(value or "case"))[:80] or "case"


def _env_payload(env: Any) -> dict[str, Any]:
    if is_dataclass(env):
        data = asdict(env)
    elif isinstance(env, dict):
        data = dict(env)
    else:
        data = {key: getattr(env, key) for key in getattr(env, "__dataclass_fields__", {}) if hasattr(env, key)}
    return {str(k): ("" if v is None else str(v)) for k, v in data.items()}


def _write_case_test(directory: Path, index: int, case: dict[str, Any], env_payload: dict[str, Any],
                     timeout_seconds: int | None, retries: int, pid: str) -> Path:
    case_json = json.dumps(case, ensure_ascii=False, default=str)
    env_json = json.dumps(env_payload, ensure_ascii=False, default=str)
    test_name = f"test_case_{index:04d}"
    result_name = f"result_{index:04d}.json"
    source = f'''import json
from pathlib import Path
import pytest
from app.api_execution import run_case_for_pytest

CASE = json.loads({case_json!r})
ENV_PAYLOAD = json.loads({env_json!r})
RESULT_FILE = Path(__file__).with_name({result_name!r})


def {test_name}():
    result = run_case_for_pytest(
        {pid!r}, CASE, ENV_PAYLOAD,
        timeout_seconds={timeout_seconds!r}, retries={retries!r},
    )
    RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, default=str), encoding="utf-8")
    verdict = result.get("verdict")
    if verdict in ("跳过", "不支持"):
        pytest.skip(result.get("detail") or str(verdict))
    assert verdict in ("通过", "已执行"), result.get("detail") or str(verdict)
'''
    path = directory / f"test_case_{index:04d}_{_safe_id(case.get('id'))}.py"
    path.write_text(source, encoding="utf-8")
    return path


def _parse_junit(path: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return result
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return result
    for node in root.iter("testcase"):
        name = str(node.get("name") or "")
        failure = node.find("failure")
        error = node.find("error")
        skipped = node.find("skipped")
        status = "passed"
        detail = ""
        if failure is not None or error is not None:
            status = "failed"
            target = failure if failure is not None else error
            detail = (target.get("message") or target.text or "").strip()[:500] if target is not None else ""
        elif skipped is not None:
            status = "skipped"
            detail = (skipped.get("message") or skipped.text or "").strip()[:500]
        result[name] = {"status": status, "detail": detail}
    return result


def _fallback_result(case: dict[str, Any], junit: dict[str, Any] | None,
                     output_tail: str, return_code: int) -> dict[str, Any]:
    status = (junit or {}).get("status") or "failed"
    if status == "skipped":
        verdict = "跳过"
    elif status == "passed":
        verdict = "已执行"
    else:
        verdict = "无法执行"
    detail = (junit or {}).get("detail") or output_tail or f"pytest-xdist 退出码 {return_code}"
    return {
        "caseId": case.get("id"), "title": case.get("title", ""), "verdict": verdict,
        "endpoint": case.get("relatedApi") or case.get("target") or "",
        "protocol": case.get("protocol") or "http", "detail": detail,
        "http": None, "code": None, "attempts": 1, "request": None, "response": None,
        "assertions": [], "execLog": [], "elapsedMs": 0, "review": None,
        "middlewareResults": [], "dbResult": None,
    }


def execute_api_cases_xdist(
    pid: str,
    cases: list[dict[str, Any]],
    env: Any,
    *,
    timeout_seconds: int | None = None,
    retries: int = 0,
    concurrency: int = DEFAULT_WORKERS,
    on_progress: Callable[[int, int, dict[str, Any], dict[str, Any]], None] | None = None,
    on_retry: Callable[[int, int, dict[str, Any], int], None] | None = None,
) -> dict[str, Any]:
    """执行 API 用例（pytest-xdist 进程级并行）。最终结果顺序与输入 cases 一致。"""
    ok, reason = xdist_available()
    if not ok:
        raise XdistUnavailable(reason)
    started = time.perf_counter()
    total = len(cases)
    try:
        workers = int(concurrency or DEFAULT_WORKERS)
    except (TypeError, ValueError):
        workers = DEFAULT_WORKERS
    workers = min(max(1, workers), MAX_WORKERS, max(1, total))
    env_payload = _env_payload(env)
    backend_root = Path(__file__).resolve().parents[1]
    result_payload: list[dict[str, Any]] = []
    return_code = -1
    output_tail = ""
    with tempfile.TemporaryDirectory(prefix="ast-xdist-", ignore_cleanup_errors=True) as temp:
        work = Path(temp)
        for index, case in enumerate(cases, start=1):
            _write_case_test(work, index, case, env_payload, timeout_seconds, max(0, retries), pid)
        junit_path = work / "junit.xml"
        cmd = [
            sys.executable, "-m", "pytest", "-q", "--disable-warnings",
            "-p", "no:cacheprovider",
            "-n", str(workers), "--dist", "loadscope",
            f"--junitxml={junit_path}", str(work),
        ]
        env = broker_free_env()
        old_path = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{backend_root}{(':' + old_path) if old_path else ''}"
        overall_timeout = max(120, min(3600, (int(timeout_seconds or 30) * max(1, total)) + 60))
        try:
            proc = subprocess.run(
                cmd, cwd=str(backend_root), env=env, capture_output=True, text=True,
                timeout=overall_timeout,
            )
            return_code = proc.returncode
            output_tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-1000:]
        except subprocess.TimeoutExpired as exc:
            return_code = -1
            raw_out = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", "ignore")
            raw_err = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr or b"").decode("utf-8", "ignore")
            output_tail = (f"pytest-xdist 执行超时（>{overall_timeout}s）\n{raw_out}\n{raw_err}").strip()[-1000:]
        except OSError as exc:
            return_code = -1
            output_tail = f"pytest-xdist 启动失败：{exc}"

        junit = _parse_junit(junit_path)
        for index, case in enumerate(cases, start=1):
            result_file = work / f"result_{index:04d}.json"
            result: dict[str, Any] | None = None
            if result_file.is_file():
                try:
                    result = json.loads(result_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    result = None
            if not isinstance(result, dict):
                result = _fallback_result(case, junit.get(f"test_case_{index:04d}"), output_tail, return_code)
                # 用例没有运行到 worker 时也要写回失败态，避免前端误以为从未执行
                case["lastRun"] = {
                    "at": now_label(), "mode": str(case.get("protocol") or "http"),
                    "verdict": result["verdict"], "detail": result.get("detail", ""),
                    "http": None, "review": None,
                }
                store.put("testCases", case["id"], case)
            else:
                result["caseId"] = case.get("id")
                result.setdefault("title", case.get("title", ""))
                result.setdefault("endpoint", case.get("relatedApi") or "")
                result.setdefault("protocol", case.get("protocol") or "http")
            result_payload.append(result)

    passed = failed = skipped = 0
    for item in result_payload:
        verdict = str(item.get("verdict", ""))
        if verdict in ("通过", "已执行"):
            passed += 1
        elif verdict in ("跳过", "不支持"):
            skipped += 1
        else:
            failed += 1
    if on_progress:
        for index, (case, result) in enumerate(zip(cases, result_payload), start=1):
            on_progress(index, total, case, result)
    return {
        "results": result_payload, "passed": passed, "failed": failed, "skipped": skipped,
        "elapsedMs": int((time.perf_counter() - started) * 1000),
        "concurrency": workers,
        "executionMode": "pytest-xdist",
        "pytest": {"returnCode": return_code, "workers": workers, "outputTail": output_tail[-500:]},
    }
