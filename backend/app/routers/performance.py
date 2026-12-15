"""性能测试 API。"""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok
from ..store import store
from .. import perf as perf_pkg  # noqa: F401 —— 触发 perf 包初始化
from ..perf import ai as perf_ai, models as m, runner, service

router = APIRouter(prefix="/perf")


class ScenarioBody(BaseModel):
    name: str | None = None
    description: str | None = None
    status: str | None = None
    projectRef: str | None = None
    thread: dict[str, Any] | None = None
    variables: list[dict[str, Any]] | None = None
    steps: list[dict[str, Any]] | None = None
    datasetId: str | None = None
    sla: dict[str, Any] | None = None


class DatasetBody(BaseModel):
    name: str = ""
    fileName: str = ""
    content: str
    delimiter: str = ","
    hasHeader: bool = True


class RunBody(BaseModel):
    scenarioId: str
    authorized: bool = False


class ReadinessBody(BaseModel):
    scenarioId: str


class ImportBody(BaseModel):
    scenarioId: str
    apiIds: list[str]


class ProjectBody(BaseModel):
    name: str
    description: str = ""
    baseUrl: str = ""
    owner: str = ""
    status: str = "进行中"


# ---------------------------------------------------------------- 概览
@router.get("/dashboard")
def dashboard(pid: str = Depends(project_scope)) -> dict[str, Any]:
    scenarios = store.all(m.SCENARIOS, pid)
    executions = store.all(m.EXECUTIONS, pid)
    running = [ex for ex in executions if ex.get("status") == "运行中"]
    return ok({
        "projects": len(store.all(m.PROJECTS, pid)),
        "scenarios": len(scenarios),
        "executions": len(executions),
        "running": len(running),
        "recent": list(reversed(executions))[:10],
    })


# ---------------------------------------------------------------- 压测项目
@router.get("/projects")
def list_projects(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(service.list_projects(pid))


@router.post("/projects")
def create_project(body: ProjectBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(service.create_project(pid, body.model_dump()))


@router.delete("/projects/{project_id}")
def remove_project(project_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    service.remove_project(pid, project_id)
    return ok(None)


# ---------------------------------------------------------------- 场景
@router.get("/scenarios")
def list_scenarios(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(service.list_scenarios(pid))


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(service.get_scenario(pid, scenario_id))


@router.post("/scenarios")
def create_scenario(body: ScenarioBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    payload = {k: v for k, v in body.model_dump().items() if v is not None}
    return ok(service.create_scenario(pid, payload))


@router.put("/scenarios/{scenario_id}")
def update_scenario(scenario_id: str, body: ScenarioBody,
                    pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    payload = {k: v for k, v in body.model_dump().items() if v is not None}
    return ok(service.update_scenario(pid, scenario_id, payload))


@router.delete("/scenarios/{scenario_id}")
def remove_scenario(scenario_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    service.remove_scenario(pid, scenario_id)
    return ok(None)


@router.post("/scenarios/{scenario_id}/duplicate")
def duplicate_scenario(scenario_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(service.duplicate_scenario(pid, scenario_id))


# ---------------------------------------------------------------- JMX 导出（row34）
@router.get("/scenarios/{scenario_id}/jmx")
def export_scenario_jmx(
    scenario_id: str,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """把场景导出为 JMeter JMX 文本（预览用，不落盘）。

    生成的 jmx 可直接 ``jmeter -n -t plan.jmx -l result.jtl -e -o report/`` 执行，
    含线程组、HTTP 请求、提取器、断言、CSV 数据集、限速与 SLA 汇总报告。
    """
    from fastapi.responses import Response

    from ..perf import jmx_script

    scenario = service.get_scenario(pid, scenario_id)
    if not scenario:
        raise HTTPException(404, "场景不存在")
    dataset = None
    dataset_id = str(scenario.get("datasetId") or "")
    if dataset_id:
        dataset = service.get_dataset(pid, dataset_id)
    try:
        jmx = jmx_script.build_jmx(scenario, dataset)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"JMX 生成失败：{exc}") from exc
    # HTTP 头必须是 latin-1 —— 中文场景名不能直接用，统一回落到 scenario_id
    ascii_name = re.sub(r"[^\w-]+", "_", str(scenario_id))
    return Response(
        content=jmx,
        media_type="application/xml; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_name}.jmx"',
            "X-Jmeter-Available": "true" if jmx_script.find_jmeter() else "false",
        },
    )


@router.get("/scenarios/{scenario_id}/jmx/status")
def jmx_export_status(scenario_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """查看 JMX 导出能力：JMeter CLI 是否可用、场景是否可导出。"""
    from ..perf import jmx_script

    scenario = service.get_scenario(pid, scenario_id)
    if not scenario:
        raise HTTPException(404, "场景不存在")
    cli = jmx_script.find_cli() if hasattr(jmx_script, "find_cli") else jmx_script.find_jmeter()
    return ok({
        "scenarioId": scenario_id,
        "name": scenario.get("name"),
        "stepCount": len(scenario.get("steps") or []),
        "vus": (scenario.get("thread") or {}).get("vus"),
        "jmeterAvailable": bool(cli),
        "jmeterPath": cli,
        "format": "JMeter 5.6.3 JMX",
    })


# ---------------------------------------------------------------- 数据集
@router.get("/datasets")
def list_datasets(pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = service.list_datasets(pid)
    for item in items:
        item.pop("rows", None)
        item.pop("rawContent", None)
    return ok(items)


@router.post("/datasets")
def create_dataset(body: DatasetBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(service.create_dataset(pid, body.model_dump()))


# ---------------------------------------------------------------- 就绪检查与执行
@router.post("/readiness")
def readiness(body: ReadinessBody, pid: str = Depends(project_scope)) -> dict[str, Any]:
    scenario = service.get_scenario(pid, body.scenarioId)
    return ok(runner.readiness(pid, scenario))


@router.get("/executions")
def list_executions(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(runner.list_executions(pid))


@router.get("/executions/{execution_id}")
def get_execution(execution_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(runner.get_execution(pid, execution_id))


@router.post("/executions")
def start_execution(body: RunBody, pid: str = Depends(project_editor_scope),
                    user: User = Depends(get_current_user)) -> dict[str, Any]:
    if not body.authorized:
        raise HTTPException(400, "请先确认已获得目标环境的压测授权")
    scenario = service.get_scenario(pid, body.scenarioId)
    return ok(runner.start(pid, scenario, user.name))


@router.post("/executions/{execution_id}/stop")
def stop_execution(execution_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(runner.stop(pid, execution_id))


@router.delete("/executions/{execution_id}")
def remove_execution(execution_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    runner.remove_execution(pid, execution_id)
    return ok(None)


@router.get("/executions/{execution_id}/metrics")
def get_metrics(execution_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(runner.live_metrics(pid, execution_id))


# ---------------------------------------------------------------- AI 解读
@router.get("/executions/{execution_id}/ai-analysis")
def get_ai_analysis(execution_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    execution = runner.get_execution(pid, execution_id)
    analysis = execution.get("aiAnalysis")
    if analysis:
        return ok(analysis)
    return ok({"available": False, "message": "尚未生成解读"})


@router.post("/executions/{execution_id}/ai-analysis")
def run_ai_analysis(execution_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    execution = runner.get_execution(pid, execution_id)
    return ok(perf_ai.analyze(pid, execution))


# ---------------------------------------------------------------- 从接口导入
@router.post("/import-apis")
def import_apis(body: ImportBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    scenario = service.get_scenario(pid, body.scenarioId)
    existing = {(step.get("method"), step.get("url")) for step in scenario.get("steps") or []}
    has_base = any(v.get("name") == "base" for v in scenario.get("variables") or [])
    steps = list(scenario.get("steps") or [])
    imported = 0
    skipped = 0
    for api_id in body.apiIds:
        api = store.get("apiDefs", api_id, pid)
        if not api:
            skipped += 1
            continue
        method = str(api.get("method") or "GET").upper()
        path = str(api.get("path") or "")
        url = ("${base}" + path) if has_base else path
        if (method, url) in existing:
            skipped += 1
            continue
        steps.append({
            "id": f"api-{api.get('id', imported)}",
            "name": str(api.get("summary") or path)[:120],
            "method": method,
            "url": url,
            "headers": [],
            "params": [],
            "bodyType": "none",
            "body": "",
            "thinkTime": 0,
            "extractors": [],
            "assertions": [],
        })
        existing.add((method, url))
        imported += 1
    service.update_scenario(pid, body.scenarioId, {"steps": steps})
    return ok({"scenarioId": body.scenarioId, "imported": imported, "skipped": skipped})
