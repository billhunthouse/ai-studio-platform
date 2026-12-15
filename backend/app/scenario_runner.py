"""场景用例执行器：顺序执行步骤、变量替换、提取器写回与断言判定。"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from . import case_runner, environments, protocols
from .logic import now_label, uid
from .store import store

_VARIABLE = re.compile(r"\$\{([^}]+)\}")


def substitute(value: Any, variables: dict[str, Any]) -> Any:
    if isinstance(value, str):
        # 整个字符串就是 ${var} 时保留变量原始类型（数字/布尔/对象）
        whole = _VARIABLE.fullmatch(value.strip())
        if whole and whole.group(1).strip() in variables:
            return variables[whole.group(1).strip()]

        def repl(match: re.Match) -> str:
            return str(variables.get(match.group(1).strip(), match.group(0)))
        return _VARIABLE.sub(repl, value)
    if isinstance(value, list):
        return [substitute(item, variables) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, variables) for key, item in value.items()}
    return value


def extract_jsonpath(data: Any, expression: str) -> Any:
    path = (expression or "").strip()
    if path.startswith("$"):
        path = path[1:]
    path = path.lstrip(".")
    if not path:
        return data
    current = data
    for part in re.split(r"\.|\[|\]", path):
        if part == "":
            continue
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
        if current is None:
            return None
    return current


def extract_value(data: Any, expression: str) -> Any:
    """按 `|` 分隔的候选 JSONPath 依次取值，命中第一个非空值。"""
    for candidate in str(expression or "").split("|"):
        path = candidate.strip()
        if not path:
            continue
        value = extract_jsonpath(data, path)
        if value is not None:
            return value
    return None


def unresolved_variables(value: Any) -> list[str]:
    """找出替换后仍未解析的 ${变量}。"""
    found: list[str] = []
    if isinstance(value, str):
        found.extend(match.group(1).strip() for match in _VARIABLE.finditer(value))
    elif isinstance(value, list):
        for item in value:
            found.extend(unresolved_variables(item))
    elif isinstance(value, dict):
        for item in value.values():
            found.extend(unresolved_variables(item))
    return found


def _parse_body(response: Any) -> Any:
    if isinstance(response, dict):
        text = response.get("body")
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
        return response
    if isinstance(response, str):
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            return response
    return response


def _skipped_result(step: dict[str, Any], reason: str) -> dict[str, Any]:
    return {
        "caseId": step.get("id"), "stepId": step.get("id"),
        "name": step.get("name") or "", "endpoint": step.get("endpoint") or "",
        "verdict": "跳过", "detail": reason, "http": None, "elapsedMs": 0,
        "assertions": [], "request": None, "response": None, "execLog": [], "extractions": [],
    }


_TEMPLATE_PARAM = re.compile(r"^(\{[^/{}]+\}|<[^/<>]+>|:[A-Za-z_][\w-]*)$")


def _path_matches(template: str, actual: str) -> bool:
    """把具体路径与契约模板匹配：/admin/warehouses/12 ↔ /admin/warehouses/{id}。"""
    left = [part for part in str(template or "").split("/") if part]
    right = [part for part in str(actual or "").split("/") if part]
    if len(left) != len(right):
        return False
    return all(a == b or _TEMPLATE_PARAM.match(a) for a, b in zip(left, right))


def _schema_lookup(pid: str):
    """场景步骤可能已替换路径参数，契约查询需要回退到模板匹配。"""
    from sqlalchemy import select
    from .db import SessionLocal
    from .trace_models import TraceApi

    cache: dict[str, list[tuple[str, dict | None]]] = {}

    def lookup(path: str, method: str) -> dict | None:
        verb = str(method or "").upper()
        clean = str(path or "").split("?", 1)[0]
        if verb not in cache:
            try:
                with SessionLocal() as db:
                    rows = db.scalars(select(TraceApi).where(
                        TraceApi.project_id == pid, TraceApi.method == verb)).all()
                    cache[verb] = [(str(row.path), row.request_schema or None) for row in rows]
            except Exception:  # noqa: BLE001 —— 契约缺失不应阻断场景执行
                cache[verb] = []
        schema = next((item for template, item in cache[verb] if template == clean), None)
        if schema is None:
            schema = next((item for template, item in cache[verb] if _path_matches(template, clean)), None)
        return case_runner.attach_db_field_limits(schema, pid) if schema else schema

    return lookup


def _initial_variables(variables: list[dict[str, Any]] | None) -> dict[str, Any]:
    """只预置有默认值的变量；空默认值不视为已赋值，避免提取失败后被静默替换为空串。"""
    return {
        str(item.get("name")): item.get("value")
        for item in variables or []
        if item.get("name") and item.get("value") not in (None, "")
    }


def _record_step_inputs(variables: dict[str, Any], index: int, request: dict | None) -> None:
    """把实际入参登记为变量：stepN.requestBody.xxx / stepN.requestQuery.xxx。

    后续步骤的断言可用 `${step1.requestBody.name}` 判断响应是否包含本次入参。
    """
    request = request or {}
    body = request.get("body")
    if isinstance(body, dict):
        for key, value in body.items():
            if isinstance(value, (str, int, float, bool)) and value not in (None, ""):
                variables[f"step{index}.requestBody.{key}"] = value
    query = str(request.get("query") or "").lstrip("?")
    for pair in query.split("&"):
        key, sep, value = pair.partition("=")
        if sep and key and value:
            variables[f"step{index}.requestQuery.{key}"] = value


def _run_step(step: dict[str, Any], index: int, variables: dict[str, Any], env,
              schema_lookup=None, *, project_id: str | None = None) -> dict[str, Any]:
    """执行单个场景步骤：变量替换、请求、断言判定、提取器回写。"""
    if step.get("unmapped") or not step.get("endpoint"):
        result = _skipped_result(step, "步骤未映射接口，无法执行")
        result["verdict"] = "无法执行"
        return result
    endpoint = substitute(str(step.get("endpoint")), variables)
    case = {
        "title": step.get("name") or f"场景步骤 {index}",
        "relatedApi": endpoint,
        "target": step.get("target"),
        "protocol": step.get("protocol") or "http",
        "auth": step.get("auth"),
        "caseType": "api",
        "designMethod": "场景步骤",
        "requestQuery": substitute(step.get("requestQuery") or "", variables),
        "requestHeaders": substitute(step.get("requestHeaders") or {}, variables),
        "requestBody": substitute(step.get("requestBody"), variables),
        "assertions": substitute(step.get("assertions") or [], variables),
        "extractions": substitute(step.get("extractions") or [], variables),
    }
    missing = unresolved_variables({
        "endpoint": endpoint,
        "query": case.get("requestQuery"),
        "headers": case.get("requestHeaders"),
        "body": case.get("requestBody"),
        "assertions": case.get("assertions"),
    })
    if missing:
        names = "、".join(dict.fromkeys(missing))
        result = _skipped_result(step, f"变量未提取到：{names}，无法执行")
        result["verdict"] = "无法执行"
        result["endpoint"] = endpoint
        return result
    protocol = str(case.get("protocol") or "http").lower()
    if protocol != "http":
        outcome = protocols.invoke(case, env=env)
    else:
        # 清理步骤是显式编排的删除动作，不受演示数据保护限制
        outcome = case_runner.run_case(case, schema_lookup=schema_lookup, env=env,
                                       force=bool(step.get("teardown")), project_id=project_id)
    _record_step_inputs(variables, index, outcome.get("request"))
    verdict = str(outcome.get("verdict") or "错误")
    detail = str(outcome.get("detail") or "")
    extraction_error = ""
    extraction_results: list[dict[str, Any]] = []
    response_json = _parse_body(outcome.get("response"))
    for extraction in step.get("extractions") or []:
        name = str(extraction.get("name") or "")
        if not name:
            continue
        expression = str(extraction.get("expression") or "")
        value = extract_value(response_json, expression)
        extraction_results.append({"name": name, "expression": expression,
                                   "value": value, "ok": value is not None})
        if value is None:
            extraction_error = f"提取变量 {name} 失败（{expression}）"
            break
        variables[name] = value
    if extraction_error:
        verdict = "不符"
        detail = (detail + "；" if detail else "") + extraction_error
    return {
        "caseId": step.get("id"), "stepId": step.get("id"),
        "name": step.get("name") or "", "endpoint": endpoint,
        "verdict": verdict, "detail": detail,
        "http": (outcome.get("actual") or {}).get("http"),
        "elapsedMs": outcome.get("elapsedMs", 0),
        "assertions": outcome.get("assertionResults") or [],
        "request": outcome.get("request"), "response": outcome.get("response"),
        "execLog": outcome.get("execLog") or [],
        "review": outcome.get("review"),
        "dbResult": outcome.get("dbResult"),
        "middlewareResults": outcome.get("middlewareResults") or [],
        "extractions": extraction_results,
    }


def debug_steps(
    pid: str,
    steps: list[dict[str, Any]],
    variables: list[dict[str, Any]] | None,
    step_id: str = "",
    through: bool = True,
) -> dict[str, Any]:
    """单步调试：运行目标步骤（可选先执行前置步骤带出变量），不写执行记录。"""
    steps = list(steps or [])
    if not steps:
        raise ValueError("场景没有可执行步骤")
    target = next((index for index, step in enumerate(steps) if step.get("id") == step_id), len(steps) - 1)
    start = 0 if through else target
    env = environments.get_env(pid)
    schema_lookup = _schema_lookup(pid)
    runtime = _initial_variables(variables)
    results: list[dict[str, Any]] = []
    stop_reason = ""
    for index in range(start, target + 1):
        step = steps[index]
        if stop_reason and not step.get("teardown"):
            results.append(_skipped_result(step, f"前序步骤失败：{stop_reason}"))
            continue
        result = _run_step(step, index + 1, runtime, env, schema_lookup, project_id=pid)
        results.append(result)
        if result["verdict"] not in ("通过", "已执行") and not step.get("continueOnFailure"):
            stop_reason = f"步骤 {index + 1} {result['verdict']}"
    return {
        "steps": results, "variables": runtime,
        "targetIndex": target + 1, "startIndex": start + 1, "through": through,
    }


def execute(task: dict[str, Any], report) -> str:
    pid = task["projectId"]
    scenario_id = str((task.get("payload") or {}).get("scenarioId") or "")
    scenario = store.get("apiScenarios", scenario_id, pid)
    if not scenario:
        raise ValueError(f"场景不存在: {scenario_id}")
    steps = list(scenario.get("steps") or [])
    if not steps:
        return "场景没有可执行步骤"
    env = environments.get_env(pid)
    schema_lookup = _schema_lookup(pid)
    variables = _initial_variables(scenario.get("variables"))
    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    passed = failed = skipped = 0
    stop_reason = ""
    for index, step in enumerate(steps, start=1):
        report(5 + int(90 * (index - 1) / len(steps)), f"场景步骤 {index}/{len(steps)}：{step.get('name') or ''}")
        if stop_reason and not step.get("teardown"):
            results.append(_skipped_result(step, f"前序步骤失败：{stop_reason}"))
            skipped += 1
            continue
        result = _run_step(step, index, variables, env, schema_lookup, project_id=pid)
        results.append(result)
        if result["verdict"] in ("通过", "已执行"):
            passed += 1
        else:
            failed += 1
            if not step.get("continueOnFailure"):
                stop_reason = f"步骤 {index} {result['verdict']}"
    elapsed = time.perf_counter() - started
    total = len(steps)
    duration = f"{int(elapsed // 60)}m{int(elapsed % 60):02d}s" if elapsed >= 60 else f"{max(1, int(elapsed))}s"
    status = "通过" if failed == 0 and skipped == 0 else ("已停止" if skipped else "失败")
    execution = {
        "id": uid("R"), "projectId": pid, "scenarioId": scenario_id,
        "name": f"场景 · {scenario.get('name') or scenario_id}",
        "executionType": "场景", "trigger": "手动", "status": status,
        "targetName": scenario.get("name") or scenario_id,
        "passed": passed, "total": total, "skipped": skipped,
        "duration": duration, "durationMs": int(elapsed * 1000),
        "time": time.strftime("%H:%M"), "createdAt": now_label(), "startedAt": now_label(),
        "result": "成功" if status == "通过" else ("已停止" if status == "已停止" else "失败"),
        "failures": [
            {"case": item.get("name"), "error": item.get("detail") or item.get("verdict"), "caseId": item.get("stepId")}
            for item in results if item.get("verdict") not in ("通过", "已执行")
        ],
        "clusters": {},
        "details": results,
    }
    store.put("reports", execution["id"], execution)
    scenario["lastRun"] = {"at": now_label(), "status": status, "reportId": execution["id"]}
    scenario["updatedAt"] = now_label()
    store.put("apiScenarios", scenario_id, scenario)
    return f"通过 {passed}/{total}，失败 {failed}，跳过 {skipped}"
