"""场景一键修复（P0 规则版）：补前置步骤、修变量、修写死 id、补请求体、补清理。"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from sqlalchemy import select

from . import api_scenario, case_runner, environments, scenario_authoring, scenario_runner
from .db import SessionLocal
from .trace_models import TraceApi

_NUMERIC_SEGMENT = re.compile(r"/(\d+)(?=/|$)")


def _parse(endpoint: str) -> tuple[str, str]:
    method, _, path = str(endpoint or "").partition(" ")
    return method.strip().upper(), path.strip()


def _action(kind: str, description: str, step_id: str = "") -> dict[str, Any]:
    return {"kind": kind, "description": description, "stepId": step_id}


def _unique_id(steps: list[dict[str, Any]]) -> str:
    used = {str(step.get("id")) for step in steps}
    index = len(steps) + 1
    while f"st-auto-{index}" in used:
        index += 1
    return f"st-auto-{index}"


def _renumber(steps: list[dict[str, Any]]) -> None:
    for index, step in enumerate(steps, start=1):
        step["order"] = index


def _prior_create(steps: list[dict[str, Any]], index: int, prefix: str) -> dict[str, Any] | None:
    for step in reversed(steps[:index]):
        method, path = _parse(step.get("endpoint") or "")
        if method == "POST" and scenario_authoring._resource_path(path) == prefix:
            return step
    return None


def _create_extraction(step: dict[str, Any]) -> str:
    for extraction in step.get("extractions") or []:
        if extraction.get("name"):
            return str(extraction["name"])
    return ""


def _db_endpoint(pid: str, prefix: str, method: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        rows = db.scalars(select(TraceApi).where(
            TraceApi.project_id == pid, TraceApi.method == method,
            TraceApi.status == "active")).all()
    for row in rows:
        if str(row.path or "").rstrip("/") == prefix:
            return {"method": method, "path": str(row.path), "summary": str(row.summary or "")}
    return None


def _insert_create(pid: str, steps: list[dict[str, Any]], target_index: int,
                   prefix: str, variable: str) -> dict[str, Any] | None:
    endpoint = _db_endpoint(pid, prefix, "POST")
    if not endpoint:
        return None
    step = {
        "id": _unique_id(steps), "order": target_index, "name": endpoint["summary"] or "创建前置数据",
        "endpoint": f"POST {endpoint['path']}", "requestQuery": "", "requestHeaders": {},
        "requestBody": None,
        "extractions": [{"name": variable, "expression": "$.data.id|$.id|$.data"}],
        "assertions": [
            {"type": "状态码", "expression": "-", "expected": "200"},
            {"type": "JSONPath", "expression": "$.code", "expected": "0"},
        ],
        "continueOnFailure": False, "teardown": False, "sourceStep": "一键修复", "unmapped": False,
    }
    steps.insert(target_index, step)
    return step


def _delete_endpoint(pid: str, prefix: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        rows = db.scalars(select(TraceApi).where(
            TraceApi.project_id == pid, TraceApi.method == "DELETE",
            TraceApi.status == "active")).all()
    for row in rows:
        path = str(row.path or "").rstrip("/")
        if re.fullmatch(re.escape(prefix) + r"/\{[^/{}]+\}", path):
            return {"method": "DELETE", "path": path, "summary": str(row.summary or "")}
    return None


def repair_draft(pid: str, steps: list[dict[str, Any]], variables: list[dict[str, Any]] | None = None,
                 step_id: str = "") -> dict[str, Any]:
    """返回修复后的步骤与动作列表；不修改入参，不触碰断言判定。"""
    work = deepcopy(steps or [])
    result_vars = deepcopy(variables or [])
    actions: list[dict[str, Any]] = []
    if not work:
        raise ValueError("场景没有可修复的步骤")
    target_index = next((index for index, step in enumerate(work) if step.get("id") == step_id), len(work) - 1)
    target = work[target_index]
    method, path = _parse(target.get("endpoint") or "")
    prefix = scenario_authoring._resource_path(path)

    # 1) 写死数字 id：前序有创建步骤则改为变量
    if _NUMERIC_SEGMENT.search(path):
        create = _prior_create(work, target_index, prefix)
        variable = _create_extraction(create) if create else ""
        if create and not variable:
            variable = api_scenario._variable_name(prefix, "id")
            create.setdefault("extractions", []).append(
                {"name": variable, "expression": "$.data.id|$.id|$.data"})
            actions.append(_action("fix_extraction", f"为前置创建步骤补充提取 {variable}",
                                   str(create.get("id") or "")))
        if not variable:
            variable = api_scenario._variable_name(prefix, "id")
            inserted = _insert_create(pid, work, target_index, prefix, variable)
            if inserted:
                actions.append(_action("insert_create", f"插入前置创建步骤 {inserted['endpoint']}，提取 {variable}"))
                target_index += 1
                target = work[target_index]
        if variable:
            target["endpoint"] = f"{method} " + _NUMERIC_SEGMENT.sub("/${" + variable + "}", path, count=1)
            actions.append(_action("fix_hardcoded_id",
                                   f"路径中的固定 id 改为 ${{{variable}}}", str(target.get("id") or "")))

    # 2) 未解析变量：优先复用前序提取器，否则补创建步骤
    missing = scenario_runner.unresolved_variables({
        "endpoint": target.get("endpoint"), "query": target.get("requestQuery"),
        "body": target.get("requestBody"), "assertions": target.get("assertions"),
    })
    for name in dict.fromkeys(missing):
        prior = next((step for step in work[:target_index]
                      if any(item.get("name") == name for item in step.get("extractions") or [])), None)
        if prior:
            continue
        if name.startswith("step"):
            actions.append(_action("run_prerequisite",
                                   f"变量 {name} 来自前序步骤，请先运行前置步骤（或使用「运行到本步」）",
                                   str(target.get("id") or "")))
            continue
        lowered = name.lower()
        if "id" not in lowered:
            actions.append(_action("manual", f"变量 {name} 无法自动推断来源，请手动补充提取或默认值",
                                   str(target.get("id") or "")))
            continue
        create = _prior_create(work, target_index, prefix)
        if create:
            create.setdefault("extractions", []).append(
                {"name": name, "expression": "$.data.id|$.id|$.data"})
            actions.append(_action("fix_extraction", f"为前置创建步骤补充提取 {name}",
                                   str(create.get("id") or "")))
            continue
        inserted = _insert_create(pid, work, target_index, prefix, name)
        if inserted:
            target_index += 1
            target = work[target_index]
            actions.append(_action("insert_create", f"插入前置创建步骤 {inserted['endpoint']}，提取 {name}"))
        else:
            actions.append(_action("manual", f"未找到 {prefix} 的创建接口，无法自动生成变量 {name}",
                                   str(target.get("id") or "")))

    # 3) 写操作请求体为空：按契约补全
    if method in ("POST", "PUT", "PATCH") and not target.get("requestBody"):
        schema = scenario_runner._schema_lookup(pid)(path, method)
        body = case_runner.build_body(schema, False, environments.get_env(pid)) if schema else {}
        if body:
            target["requestBody"] = body
            actions.append(_action("fill_body", f"按接口契约补全请求体（{', '.join(body)}）",
                                   str(target.get("id") or "")))
        else:
            actions.append(_action("manual", "接口契约未声明必填请求体字段，请手动填写测试数据",
                                   str(target.get("id") or "")))

    # 4) 缺清理步骤：有创建、有删除接口、且尚无 teardown
    if not any(step.get("teardown") for step in work):
        create = next((step for step in work if _parse(step.get("endpoint") or "")[0] == "POST"
                       and scenario_authoring._resource_path(_parse(step.get("endpoint") or "")[1]) == prefix), None)
        variable = _create_extraction(create) if create else ""
        delete = _delete_endpoint(pid, prefix) if create and variable else None
        if delete:
            endpoint = re.sub(r"\{[^/{}]+\}", "${" + variable + "}", delete["path"])
            work.append({
                "id": _unique_id(work), "order": len(work) + 1,
                "name": delete["summary"] or "清理测试数据", "endpoint": f"DELETE {endpoint}",
                "requestQuery": "", "requestHeaders": {}, "requestBody": None,
                "extractions": [], "assertions": [], "continueOnFailure": True,
                "teardown": True, "sourceStep": "一键修复", "unmapped": False,
            })
            actions.append(_action("add_teardown", f"追加清理步骤 DELETE {endpoint}"))

    work, result_vars, _changes = api_scenario.auto_link_variables(work, result_vars)
    _renumber(work)
    if not actions:
        actions.append(_action("manual", "未识别到可自动修复的问题，请查看请求/响应后调整参数或断言"))
    return {"steps": work, "variables": result_vars, "actions": actions}
