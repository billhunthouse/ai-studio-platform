"""代码覆盖率 API：隔离服务、运行、链路与源码。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import callgraph as cg, case_origin, code_coverage, coverage_runner, task_runner
from ..auth import project_editor_scope, project_scope
from ..logic import next_numeric_id, now_label
from ..response import ok
from ..store import store

router = APIRouter(prefix="/coverage")


class TargetBody(BaseModel):
    name: str
    service: str
    repoId: str
    language: str = "java"
    dockerfile: str = "Dockerfile"
    context: str = "."
    startCommand: list[str] = Field(default_factory=list)
    containerPort: int = 8080
    healthPath: str = "/health"
    readyTimeoutSeconds: int = 300
    buildTimeoutSeconds: int = 600
    sourceRoot: str = ""
    classFilesPath: str = ""
    env: list[dict[str, Any]] = Field(default_factory=list)
    dataDependencies: list[dict[str, Any]] = Field(default_factory=list)
    enabled: bool = False


class TargetPatch(BaseModel):
    enabled: bool


class RunBody(BaseModel):
    targetId: str
    scope: str = "full"
    caseIds: list[str] = Field(default_factory=list)
    envId: str = ""
    timeoutSeconds: int = 0
    retries: int = 0


class SupplementBody(BaseModel):
    apiId: str


@router.get("/runtime")
def runtime(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok({"docker": code_coverage.docker_status(),
               "note": "隔离运行会构建并启动 Docker 容器；默认关闭，仅项目编辑者可触发"})


@router.get("/targets")
def targets(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(code_coverage.list_targets(pid))


@router.post("/targets")
def create_target(body: TargetBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(code_coverage.save_target(pid, body.model_dump()))


@router.put("/targets/{target_id}")
def update_target(target_id: str, body: TargetBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(code_coverage.save_target(pid, body.model_dump(), target_id))


@router.delete("/targets/{target_id}")
def delete_target(target_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(code_coverage.delete_target(pid, target_id))


@router.post("/targets/{target_id}/check")
def check_target(target_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(code_coverage.check_target(pid, target_id))


@router.get("/overview")
def overview(pid: str = Depends(project_scope)) -> dict[str, Any]:
    runs = code_coverage.list_runs(pid, 20)
    baseline = code_coverage.get_baseline(pid)
    latest = dict(runs[0]) if runs else None
    if latest:
        # 调用图可能在上次运行后重新扫描：概览用当前调用图重算接口链路，
        # 避免列表仍显示旧的 1/3、而检查器已显示 1/9 的不一致。
        try:
            target = code_coverage.get_target(pid, latest["targetId"])
            reports = code_coverage._run_reports(latest["id"])
            latest["endpoints"] = code_coverage.endpoint_coverage(pid, target, reports)
            runs[0] = latest
        except Exception:  # noqa: BLE001 —— 目标/报告已被删除时保留运行快照
            pass
    return ok({
        "docker": code_coverage.docker_status(),
        "targets": code_coverage.list_targets(pid),
        "baseline": baseline,
        "latestRun": latest,
        "runs": runs,
        "endpoints": (latest or {}).get("endpoints") or [],
    })


@router.get("/runs")
def list_runs(limit: int = 30, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(code_coverage.list_runs(pid, limit))


@router.get("/runs/{run_id}")
def get_run(run_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(code_coverage.get_run(pid, run_id))


@router.get("/runs/{run_id}/logs")
def run_logs(run_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    run = code_coverage.get_run(pid, run_id)
    return ok({
        "id": run_id,
        "build": (run.get("build") or {}).get("logTail", ""),
        "service": (run.get("runtime") or {}).get("serviceLogTail", ""),
        "error": run.get("error", ""),
        "cleanup": run.get("cleanup") or {},
    })


@router.get("/runs/{run_id}/chain")
def chain(run_id: str, apiId: str = "", pid: str = Depends(project_scope)) -> dict[str, Any]:
    run = code_coverage.get_run(pid, run_id)
    endpoint = next((item for item in run.get("endpoints") or [] if item.get("apiId") == apiId), None)
    if not endpoint:
        raise HTTPException(404, "该接口没有覆盖率快照")
    entry = endpoint.get("entryMethod") or ""
    if not entry:
        raise HTTPException(400, endpoint.get("missingReason") or "接口没有实现入口")
    target = code_coverage.get_target(pid, run["targetId"])
    graph = cg.get_graph(pid, target.get("repoId") or "") or cg.get_graph(pid)
    methods = (graph or {}).get("methods") or {}
    if entry not in methods:
        raise HTTPException(404, "调用图中没有入口方法，请重新扫描调用图")
    result = cg.chain(methods, entry, depth=code_coverage.MAX_CHAIN_DEPTH)
    reports = code_coverage._run_reports(run_id)
    reported: set[str] = set()
    covered: set[str] = set()
    partial: set[str] = set()
    for item in reports:
        r, c, p, _ = code_coverage.map_report_to_callgraph_status(item, methods)
        reported |= r
        covered |= c
        partial |= p
    for node in result.get("nodes") or []:
        node["inReport"] = node["id"] in reported
        line_status = code_coverage._line_based_method_status(
            reports, node.get("file", ""), int(node.get("line") or 0),
            int(methods.get(node["id"], {}).get("endLine") or node.get("line") or 0))
        node["status"] = line_status or ("covered" if node["id"] in covered else
                                         "partial" if node["id"] in partial else "uncovered")
        node["covered"] = node["status"] == "covered"
    nodes = result.get("nodes") or []
    full = sum(1 for node in nodes if node.get("status") == "covered")
    part = sum(1 for node in nodes if node.get("status") == "partial")
    hit = full + part
    result["coverage"] = {"covered": full, "partial": part, "hit": hit, "total": len(nodes),
                          "ratio": round(hit / len(nodes), 4) if nodes else 0.0}
    by_id = {node["id"]: node for node in nodes}

    def tree_node(node_id: str, path: set[str]) -> dict[str, Any] | None:
        node = by_id.get(node_id)
        if not node or node_id in path:
            return None
        item = {**node, "children": []}
        for child in (node.get("allCallees") or [])[:120]:
            built = tree_node(child, path | {node_id})
            if built:
                item["children"].append(built)
        return item

    result["tree"] = tree_node(entry, set())
    return ok({**result, "apiId": apiId, "entry": entry,
               "endpoint": endpoint, "truncated": bool(result.get("truncated"))})


def _endpoint_row(run: dict[str, Any], api_id: str) -> dict[str, Any]:
    row = next((item for item in run.get("endpoints") or [] if item.get("apiId") == api_id), None)
    if not row:
        raise HTTPException(404, "该接口没有覆盖率快照")
    return row


def _existing_method_ids(pid: str, run_id: str, api_id: str) -> set[str]:
    return {str(item.get("coverageMethodId") or "")
            for item in store.all("testCases", pid)
            if item.get("coverageRunId") == run_id
            and str(item.get("relatedApi") or "") != ""
            and item.get("coverageMethodId")
            and str(item.get("coverageApiId") or "") in {"", api_id}}


def _suggestions(run: dict[str, Any], endpoint: dict[str, Any],
                 existing_ids: set[str] | None = None) -> list[dict[str, Any]]:
    entry = endpoint.get("entryMethod") or ""
    existing_ids = existing_ids or set()
    items = []
    for method in endpoint.get("uncoveredMethods") or []:
        method_id = str(method.get("id") or "")
        name = method.get("name") or method_id or ""
        generated = method_id in existing_ids
        items.append({
            "methodId": method_id, "name": name,
            "file": method.get("file", ""), "line": method.get("line", 0),
            "generated": generated,
            "reason": (f"本次运行未覆盖 {name}（{method.get('file', '')}:{method.get('line', 0)}）。"
                       f"建议从入口 {entry or '未知入口'} 补充触发该方法的请求，并覆盖其分支/异常路径。"
                       + ("（已生成补充用例草稿，未重复生成）" if generated else "")),
        })
    if not items:
        items.append({
            "methodId": "", "name": "", "file": "", "line": 0, "generated": False,
            "reason": "当前接口链路已全部覆盖；可继续补充异常参数、边界值和权限场景，验证稳定性。",
        })
    return items


@router.get("/runs/{run_id}/suggestions")
def coverage_suggestions(run_id: str, apiId: str = "", pid: str = Depends(project_scope)) -> dict[str, Any]:
    run = code_coverage.get_run(pid, run_id)
    endpoint = _endpoint_row(run, apiId)
    existing_ids = _existing_method_ids(pid, run_id, apiId)
    suggestions = _suggestions(run, endpoint, existing_ids)
    pending = [item for item in suggestions if item.get("methodId") and not item.get("generated")]
    return ok({"runId": run_id, "apiId": apiId,
               "entryMethod": endpoint.get("entryMethod", ""),
               "suggestions": suggestions,
               "existingCount": len(existing_ids),
               "pendingCount": len(pending),
               "canGenerate": bool(pending)})


@router.post("/runs/{run_id}/supplement-cases")
def supplement_cases(run_id: str, body: SupplementBody,
                     pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    run = code_coverage.get_run(pid, run_id)
    endpoint = _endpoint_row(run, body.apiId)
    uncovered = endpoint.get("uncoveredMethods") or []
    if not uncovered:
        return ok({"created": 0, "cases": [], "message": "当前接口链路没有未覆盖方法"})
    existing = store.all("testCases", pid)
    existing_keys = {(item.get("coverageRunId"), item.get("coverageMethodId"))
                     for item in existing if item.get("coverageRunId")}
    created = []
    skipped = 0
    for method in uncovered[:3]:
        method_id = str(method.get("id") or "")
        if (run_id, method_id) in existing_keys:
            skipped += 1
            continue
        items = store.all("testCases", pid)
        case_id = f"TC-{next_numeric_id(items, 'id', 'TC')}"
        title = f"覆盖率补充 · {method.get('name') or method_id}"
        case = {
            "id": case_id, "projectId": pid, "title": title,
            "module": endpoint.get("service") or endpoint.get("module") or "覆盖率补充",
            "type": "正向", "priority": "P1", "precondition": "",
            "steps": [f"调用 {endpoint.get('method')} {endpoint.get('path')}，触发入口 "
                      f"{endpoint.get('entryMethod') or '接口实现'}"],
            "expected": "HTTP 200 且业务码成功，覆盖目标方法的正常与分支路径",
            "source": "覆盖率建议", "owner": "", "caseType": "api",
            "relatedApi": f"{endpoint.get('method')} {endpoint.get('path')}",
            "designMethod": "coverage", "status": "草稿", "version": "v1",
            "updatedAt": now_label(), "coverageRunId": run_id, "coverageMethodId": method_id,
            "coverageApiId": body.apiId,
            "coverageSuggestion": next((s["reason"] for s in _suggestions(run, endpoint)
                                        if s.get("methodId") == method_id), ""),
        }
        try:
            case = case_origin.derive_request_from_steps(case)
            case = case_origin.backfill_case(case)
            from .. import api_case_script
            case["script"] = api_case_script.to_pytest(case)
        except Exception:  # noqa: BLE001 —— 脚本/请求派生失败不影响草稿创建
            pass
        store.put("testCases", case_id, case)
        created.append(case)
    if created:
        message = f"已生成 {len(created)} 条覆盖率补充草稿，请到接口用例页补充参数后运行"
    elif skipped:
        message = f"对应 {skipped} 个未覆盖方法已生成过补充用例，未重复创建"
    else:
        message = "当前接口没有可生成的未覆盖方法"
    return ok({"created": len(created), "skipped": skipped, "cases": created, "message": message})


@router.get("/runs/{run_id}/source")
def source(run_id: str, file: str = "", methodId: str = "",
           pid: str = Depends(project_scope)) -> dict[str, Any]:
    if not file:
        raise HTTPException(400, "缺少文件路径")
    return ok(code_coverage.run_source(pid, run_id, file, methodId))


@router.post("/run")
def start_run(body: RunBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    target = code_coverage.get_target(pid, body.targetId)
    if not target.get("enabled"):
        raise HTTPException(400, "隔离服务未启用：请先在配置中启用")
    if body.scope not in {"full", "partial"}:
        raise HTTPException(400, "范围仅支持 full / partial")
    if body.scope == "partial" and not body.caseIds:
        raise HTTPException(400, "请选择至少一条 API 用例")
    if not code_coverage.docker_status().get("available"):
        raise HTTPException(400, "Docker 不可用，无法启动隔离服务")
    task = task_runner.dispatch(
        pid, f"覆盖率运行 · {target.get('name', '')}", "测试执行", "手动",
        kind="api_coverage_run",
        payload={"targetId": body.targetId, "scope": body.scope, "caseIds": body.caseIds,
                 "envId": body.envId, "timeoutSeconds": max(0, body.timeoutSeconds),
                 "retries": max(0, body.retries)},
    )
    return ok(task)
