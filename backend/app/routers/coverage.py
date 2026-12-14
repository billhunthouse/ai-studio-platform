"""代码覆盖率 API：隔离服务、运行、链路与源码。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import api_assets, callgraph as cg, case_origin, code_coverage, coverage_runner, task_runner
from ..api_execution import normalize_execution_mode, normalize_task_concurrency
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
    concurrency: int = 4
    executionMode: str = "native"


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


@router.get("/endpoint-summaries")
def endpoint_summaries(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(code_coverage.endpoint_summaries(pid))


@router.get("/endpoint-summary")
def endpoint_summary(apiId: str = "", method: str = "", path: str = "", runId: str = "",
                     pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(code_coverage.endpoint_workspace(pid, apiId, method, path, runId))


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


def _endpoint_coverage_cases(pid: str, run_id: str, api_id: str,
                             endpoint: dict[str, Any]) -> list[dict[str, Any]]:
    key = api_assets.endpoint_key(str(endpoint.get("method") or ""), str(endpoint.get("path") or ""))
    result = []
    for item in store.all("testCases", pid):
        if item.get("coverageRunId") != run_id or item.get("source") != "覆盖率建议":
            continue
        related = str(item.get("relatedApi") or "")
        parts = related.split(" ", 1)
        related_key = api_assets.endpoint_key(parts[0], parts[1]) if len(parts) == 2 else ""
        if str(item.get("coverageApiId") or "") == api_id or related_key == key:
            result.append(item)
    return result


def _dedupe_coverage_cases(pid: str, run_id: str, api_id: str,
                           endpoint: dict[str, Any]) -> list[dict[str, Any]]:
    """旧逻辑按方法生成可能留下同一接口/运行的重复补充草稿；保留证据最全的一条，
    其余标记 archived（不物理删除，可回溯），避免重复展示与重复生成。"""
    cases = _endpoint_coverage_cases(pid, run_id, api_id, endpoint)
    active = [item for item in cases if not item.get("archived")]
    if len(active) <= 1:
        return active
    keep = sorted(active, key=lambda item: (
        -len(item.get("assertions") or []),
        str(item.get("id") or ""),
    ))[0]
    for item in active:
        if item.get("id") == keep.get("id"):
            continue
        item["archived"] = True
        item["archivedReason"] = "重复的覆盖率补充草稿（按接口/运行合并）"
        store.put("testCases", str(item.get("id")), item)
    return [keep]


def _suggestions(run: dict[str, Any], endpoint: dict[str, Any],
                 existing_cases: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    entry = endpoint.get("entryMethod") or ""
    uncovered = endpoint.get("uncoveredMethods") or []
    generated = bool(existing_cases)
    if uncovered:
        labels = [f"{item.get('name') or item.get('id')}（{item.get('file', '')}:{item.get('line', 0)}）"
                  for item in uncovered[:6]]
        suffix = "（已生成补充用例草稿，未重复生成）" if generated else ""
        return [{
            "methodId": "", "methodIds": [str(item.get("id") or "") for item in uncovered],
            "entryMethod": entry,
            "name": entry or "入口",
            "file": endpoint.get("entryFile", ""), "line": endpoint.get("entryLine", 0),
            "generated": generated,
            "reason": (f"本次运行未覆盖 {len(uncovered)} 个方法："
                       f"{'、'.join(labels)}{' 等' if len(uncovered) > 6 else ''}。"
                       f"建议从入口 {entry or '未知入口'} 补充触发请求，覆盖这些方法及其分支/异常路径。{suffix}"),
        }]
    return [{
        "methodId": "", "methodIds": [], "entryMethod": entry,
        "name": "", "file": "", "line": 0, "generated": False,
        "reason": "当前接口链路已全部覆盖；可继续补充异常参数、边界值和权限场景，验证稳定性。",
    }]


@router.get("/runs/{run_id}/suggestions")
def coverage_suggestions(run_id: str, apiId: str = "", pid: str = Depends(project_scope)) -> dict[str, Any]:
    run = code_coverage.get_run(pid, run_id)
    endpoint = _endpoint_row(run, apiId)
    existing_cases = _dedupe_coverage_cases(pid, run_id, apiId, endpoint)
    suggestions = _suggestions(run, endpoint, existing_cases)
    uncovered = endpoint.get("uncoveredMethods") or []
    pending = bool(uncovered) and not existing_cases
    return ok({"runId": run_id, "apiId": apiId,
               "entryMethod": endpoint.get("entryMethod", ""),
               "suggestions": suggestions,
               "existingCount": len(existing_cases),
               "pendingCount": len(uncovered) if pending else 0,
               "canGenerate": pending})


@router.post("/runs/{run_id}/supplement-cases")
def supplement_cases(run_id: str, body: SupplementBody,
                     pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    run = code_coverage.get_run(pid, run_id)
    endpoint = _endpoint_row(run, body.apiId)
    uncovered = endpoint.get("uncoveredMethods") or []
    if not uncovered:
        return ok({"created": 0, "skipped": 0, "cases": [], "message": "当前接口链路没有未覆盖方法"})
    existing_cases = _dedupe_coverage_cases(pid, run_id, body.apiId, endpoint)
    if existing_cases:
        return ok({
            "created": 0, "skipped": len(uncovered), "cases": [],
            "message": f"该接口已生成过覆盖率补充用例（{len(existing_cases)} 条），本次未重复创建；"
                       "请在接口用例页查看或编辑已有用例",
        })
    entry = str(endpoint.get("entryMethod") or "")
    method_ids = [str(item.get("id") or "") for item in uncovered]
    labels = [f"{item.get('name') or item.get('id')}（{item.get('file', '')}:{item.get('line', 0)}）"
              for item in uncovered[:6]]
    items = store.all("testCases", pid)
    case_id = f"TC-{next_numeric_id(items, 'id', 'TC')}"
    title = f"覆盖率补充 · {entry or str(endpoint.get('path') or '')}"
    suggestion_text = _suggestions(run, endpoint, [])[0]["reason"]
    case = {
        "id": case_id, "projectId": pid, "title": title,
        "module": endpoint.get("service") or endpoint.get("module") or "覆盖率补充",
        "type": "正向", "priority": "P1", "precondition": "",
        "steps": [f"调用 {endpoint.get('method')} {endpoint.get('path')}，从入口 {entry or '接口实现'} 触发，"
                  f"覆盖未命中方法：{'、'.join(labels)}"],
        "expected": "HTTP 200 且业务码成功，覆盖入口链路及未命中的下层方法",
        "assertions": [
            {"type": "状态码", "expression": "-", "expected": "200"},
            {"type": "JSONPath", "expression": "$.code", "expected": "0"},
        ],
        "source": "覆盖率建议", "owner": "", "caseType": "api",
        "relatedApi": f"{endpoint.get('method')} {endpoint.get('path')}",
        "designMethod": "coverage", "status": "草稿", "version": "v1",
        "updatedAt": now_label(), "coverageRunId": run_id,
        "coverageMethodId": method_ids[0] if method_ids else "",
        "coverageMethodIds": method_ids, "coverageEntryMethod": entry,
        "coverageApiId": body.apiId, "coverageSuggestion": suggestion_text,
    }
    try:
        case = case_origin.derive_request_from_steps(case)
        case = case_origin.backfill_case(case)
        from .. import api_case_script
        case["script"] = api_case_script.to_pytest(case)
    except Exception:  # noqa: BLE001 —— 脚本/请求派生失败不影响草稿创建
        pass
    store.put("testCases", case_id, case)
    return ok({
        "created": 1, "skipped": 0, "cases": [case],
        "message": f"已生成 1 条覆盖率补充草稿，覆盖 {len(uncovered)} 个未命中方法；请到接口用例页补充参数后运行",
    })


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
                 "retries": max(0, body.retries),
                 "concurrency": normalize_task_concurrency({"concurrency": body.concurrency}),
                 "executionMode": normalize_execution_mode({"executionMode": body.executionMode})},
    )
    return ok(task)
