"""App 自动化阶段 B/C/D 契约：用例编译入库、执行/SSE/证据、治理看板。

独立于 testing.py，避免与其他任务并行修改冲突；旧有 /app/devices、/app/flows、
/app/runs 列表与试运行接口保持原样。
"""
from __future__ import annotations

import json
import threading
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from .. import (
    app_events, app_executor, app_governance, app_media, app_nl_ir,
    app_step_compiler, task_runner, tasks as task_service,
)
from ..auth import project_editor_scope, project_scope
from ..logic import now_label
from ..response import ok
from ..store import store

router = APIRouter(prefix="/app")

task_runner.register(app_executor.KIND, app_executor.execute)

# 同一用例的「检查 + 建任务」必须原子，避免连点产生两个任务
_START_LOCK = threading.Lock()


class CompileBody(BaseModel):
    title: str
    irSteps: list[dict[str, Any]] = []
    caseId: str = ""
    framework: str = "Maestro"


class CaseSaveBody(BaseModel):
    title: str
    irSteps: list[dict[str, Any]] = []
    sourceCaseId: str = ""
    note: str = ""
    framework: str = "Maestro"


class BatchBody(BaseModel):
    caseIds: list[str] = []
    # 源用例的步骤已升级（如回填了可执行 appIR）时，允许重建已同步的草稿；
    # 不覆盖用户手工确认/编辑过的用例（status != 草稿）。
    refresh: bool = False


class StartBody(BaseModel):
    # caseId 用 None 兜底：历史执行记录（试运行 / 平台触发回归）没有 caseId，
    # 前端如实回传 null 时 pydantic 会判 422「Input should be a valid string」，
    # 把「缺省值」误报成「请求非法」。这里统一按 None 接收，业务侧再归一成空串。
    caseId: str | None = None
    flow: str = ""
    deviceId: str
    irSteps: list[dict[str, Any]] = []
    appVersion: str = ""
    packageName: str = ""
    rom: str = ""
    language: str = "zh-CN"
    network: str = "Wi-Fi"
    platformName: str = "Android"
    appActivity: str = ""


class BaselineBody(BaseModel):
    caseId: str
    title: str = ""
    runId: str
    stepIndex: int = 1
    tolerance: int = 2
    ignoreRegions: str = ""


class HealBody(BaseModel):
    runId: str
    stepIndex: int


class CategoryBody(BaseModel):
    runId: str
    category: str
    stepIndex: int = 0


def _require_case(case_id: str, pid: str) -> dict[str, Any]:
    case = store.get("appCases", case_id, pid)
    if not case:
        raise HTTPException(404, "App 自动化用例不存在")
    return case


def _active_case_tasks(pid: str, case_id: str) -> list[dict[str, Any]]:
    """以任务状态判断用例是否在执行中（含排队），避免残留 run 状态造成误判。"""
    target = str(case_id or "")
    if not target:
        return []
    out: list[dict[str, Any]] = []
    for task in task_service.list_tasks(pid):
        if task.get("status") != task_service.STATUS_RUNNING or task.get("kind") != app_executor.KIND:
            continue
        if str((task.get("payload") or {}).get("caseId") or "") == target:
            out.append(task)
    return out


# ---------------- 阶段 B：脚本编译与用例入库 ----------------
@router.post("/cases/compile")
def compile_case(body: CompileBody, _: str = Depends(project_scope)) -> dict[str, Any]:
    try:
        result = app_step_compiler.compile_case({"id": body.caseId, "title": body.title}, body.irSteps, body.framework)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok({k: v for k, v in result.items() if k != "steps"})


@router.post("/cases")
def save_case(body: CaseSaveBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    try:
        compiled = app_step_compiler.compile_case({"title": body.title}, body.irSteps, body.framework)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    case_id = f"AC-{int(__import__('time').time() * 1000)}"
    case = {
        "id": case_id, "projectId": pid, "title": body.title,
        "sourceCaseId": body.sourceCaseId, "irSteps": compiled["steps"],
        "script": compiled["script"], "framework": compiled["framework"],
        "scan": compiled["scan"], "status": "草稿", "note": body.note,
        "createdAt": now_label(), "updatedAt": now_label(),
    }
    store.put("appCases", case_id, case)
    return ok(case)


@router.get("/cases")
def list_cases(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("appCases", pid))


@router.get("/cases/running")
def running_cases(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """当前正在排队或执行的用例；前端据此禁用重复执行并定位进度面板。"""
    items: list[dict[str, Any]] = []
    for task in task_service.list_tasks(pid):
        if task.get("status") != task_service.STATUS_RUNNING or task.get("kind") != app_executor.KIND:
            continue
        payload = task.get("payload") or {}
        case_id = str(payload.get("caseId") or "")
        if not case_id:
            continue
        items.append({
            "caseId": case_id,
            "runId": str(payload.get("runId") or ""),
            "taskId": task.get("id", ""),
            "status": task.get("status", ""),
            "name": task.get("name", ""),
        })
    return ok(items)


@router.put("/cases/{case_id}/confirm")
def confirm_case(case_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    case = _require_case(case_id, pid)
    case["status"] = "已确认"
    case["updatedAt"] = now_label()
    store.put("appCases", case_id, case)
    return ok(case)


@router.delete("/cases/{case_id}")
def delete_case(case_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    _require_case(case_id, pid)
    store.delete("appCases", case_id)
    return ok({"deleted": case_id})


# ---------------- 阶段 D：批量生成 ----------------
@router.post("/cases/batch-generate")
def batch_generate(body: BatchBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    created: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for case_id in body.caseIds[:50]:
        source = store.get("testcases", case_id, pid)
        if not source:
            skipped.append({"caseId": case_id, "reason": "功能用例不存在"})
            continue
        steps = [str(s.get("step") or s.get("desc") or s) for s in (source.get("steps") or [])]
        preview = app_nl_ir.compile_nl(
            title=str(source.get("title") or case_id), steps=steps,
            expected=str(source.get("expected") or ""), case_id=case_id,
        )
        try:
            compiled = app_step_compiler.compile_case({"title": source.get("title") or case_id}, preview["irSteps"])
        except ValueError as exc:
            skipped.append({"caseId": case_id, "reason": str(exc)})
            continue
        new_id = f"AC-{int(__import__('time').time() * 1000)}-{len(created)}"
        case = {
            "id": new_id, "projectId": pid, "title": source.get("title") or case_id,
            "sourceCaseId": case_id, "irSteps": compiled["steps"], "script": compiled["script"],
            "framework": compiled["framework"], "scan": compiled["scan"], "status": "草稿",
            "note": "批量生成，需人工确认后入库", "createdAt": now_label(), "updatedAt": now_label(),
        }
        store.put("appCases", new_id, case)
        created.append(case)
    return ok({"created": created, "skipped": skipped, "count": len(created)})


@router.post("/cases/sync-from-testcases")
def sync_cases_from_testcases(body: BatchBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """把项目里已有的 App 测试用例批量转成 App 自动化草稿（不调 LLM）。

    背景：App 项目的 101 条用例 caseType=app，已存在于 testCases，但 appCases 用例库为空，
    页面显示「自动化用例数 0」。这里用确定性规则编译 IR + Appium 脚本草稿，
    生成物全部为草稿，仍需人工确认才可执行——不伪造可执行资产、不伪造通过。
    """
    sources = store.all("testCases", pid)
    existing_all = store.all("appCases", pid)
    existing = {str(c.get("sourceCaseId") or "") for c in existing_all}
    if body.refresh:
        # 只重建仍是「草稿」的同步用例；已确认/已编辑的资产保留，不覆盖用户工作
        existing = {
            str(c.get("sourceCaseId") or "") for c in existing_all
            if str(c.get("status") or "草稿") != "草稿"
        }
    targets = []
    for case in sources:
        if case.get("archived"):
            continue
        case_id = str(case.get("id") or "")
        if body.caseIds and case_id not in body.caseIds:
            continue
        if not body.caseIds and str(case.get("caseType") or "") != "app":
            continue
        if case_id in existing:
            continue
        targets.append(case)

    created: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for source in targets[:200]:
        case_id = str(source.get("id") or "")
        steps = [str(s) for s in (source.get("steps") or []) if str(s).strip()]
        title = str(source.get("title") or case_id)
        if not steps:
            skipped.append({"caseId": case_id, "reason": "用例没有可编译的步骤"})
            continue
        # 优先复用挖掘阶段从手测清单提取的可执行 IR；只有没有才退回中文规则编译。
        # 早期用例的 steps 是「执行核心操作」这类占位文字，重新编译只会再产出 design_check。
        source_ir = source.get("appIR")
        if isinstance(source_ir, list) and source_ir:
            ir, _ = app_step_compiler.normalize_steps(source_ir)
        else:
            ir = app_nl_ir.compile_case(
                title, steps, case_id=case_id, expected=str(source.get("expected") or ""),
            )["steps"]
        try:
            compiled = app_step_compiler.compile_case({"id": case_id, "title": title}, ir, allow_manual=True)
        except ValueError as exc:
            skipped.append({"caseId": case_id, "reason": str(exc)})
            continue
        new_id = f"AC-SYNC-{case_id}"
        case = {
            "id": new_id, "projectId": pid, "title": title, "sourceCaseId": case_id,
            "irSteps": compiled["steps"], "script": compiled["script"],
            "framework": compiled["framework"], "scan": compiled["scan"], "status": "草稿",
            "note": "由 App 测试用例规则编译生成，需人工确认", "createdAt": now_label(), "updatedAt": now_label(),
        }
        store.put("appCases", new_id, case)
        created.append(case)
    return ok({"created": created, "skipped": skipped, "count": len(created)})


# ---------------- 阶段 C：执行、SSE 与证据 ----------------
@router.post("/runs/start")
def start_run(body: StartBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = store.get("devices", body.deviceId)
    if not device:
        raise HTTPException(404, "设备不存在")
    if device.get("status") != "在线":
        raise HTTPException(409, "设备离线，无法执行")
    if device.get("occupancy") == "执行中":
        raise HTTPException(409, "设备正在执行其他任务，请稍后重试")

    if body.caseId:
        case = _require_case(body.caseId, pid)
        ir_steps = case["irSteps"]
        flow = case["title"]
    elif body.irSteps:
        ir_steps = body.irSteps
        flow = body.flow or "临时流程"
    else:
        nodes = store.all("flowNodes", pid)
        if not nodes:
            raise HTTPException(400, "请先编排 UI Flow 或选择自动化用例")
        ir_steps = [{"keyword": n.get("keyword") or n.get("type"), "args": n.get("params") or {},
                     "raw": n.get("label") or "", "label": n.get("type")} for n in nodes]
        flow = body.flow or "UI Flow 试运行"
    normalized, _ = app_step_compiler.normalize_steps(ir_steps)
    if not normalized:
        raise HTTPException(400, "没有可执行的步骤")
    if any(s["keyword"] == "design_check" for s in normalized):
        # 允许执行，但会在结果里如实标为失败，不掩盖未补全步骤
        pass

    with _START_LOCK:
        if body.caseId:
            active = _active_case_tasks(pid, body.caseId)
            if active:
                first = active[0]
                running_run_id = str((first.get("payload") or {}).get("runId") or "")
                hint = f"，执行记录 {running_run_id}" if running_run_id else ""
                raise HTTPException(
                    409,
                    f"该用例正在执行中（任务 {first.get('id', '')}{hint}），请勿重复提交；可在执行进度面板查看",
                )

        if app_executor.mode_for_device(device) not in {"Appium", "Maestro"}:
            raise HTTPException(409, "未配置真实 App 执行器，请配置 Appium 或配对 Maestro 节点")

        run_id = f"AR-{int(__import__('time').time() * 1000)}"
        run = {
            "id": run_id, "projectId": pid, "flow": flow, "device": device.get("name") or body.deviceId,
            "result": "排队中", "status": "排队中", "progress": 0, "time": now_label(), "duration": "-",
            "caseId": body.caseId or None, "deviceId": body.deviceId, "irSteps": normalized,
            "kind": "单条", "caseCount": 1, "operator": "当前用户",
            "steps": [], "evidence": {"adapter": app_executor.mode_for_device(device)},
        }
        store.put("appRuns", run_id, run)
        adapter = app_executor.mode_for_device(device)
        run["adapter"] = adapter
        store.put("appRuns", run_id, run)
        task = task_runner.dispatch(
            pid, f"App 自动化：{flow}", "App 自动化", "手动执行",
            kind=app_executor.KIND,
            payload={
                "runId": run_id, "caseId": body.caseId or "", "flow": flow,
                "deviceId": body.deviceId, "irSteps": normalized,
                "appVersion": body.appVersion, "packageName": body.packageName,
                "rom": body.rom, "language": body.language, "network": body.network,
                "platformName": device.get("platformName") or body.platformName,
                "deviceName": device.get("name") or body.deviceId,
                "deviceServerUrl": device.get("serverUrl") or "",
                "deviceUdid": device.get("udid") or "",
                "deviceAutomation": device.get("automationName") or "",
                "deviceKind": device.get("kind") or "真机",
                "executor": device.get("executor") or "", "nodeId": device.get("nodeId") or "",
                "appActivity": body.appActivity,
            },
        )
        app_events.publish(run_id, {"type": "log", "message": f"任务 {task['id']} 已排队，等待执行槽位"})
        return ok({"run": run, "taskId": task["id"], "adapter": adapter})


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, pid: str = Depends(project_scope)) -> StreamingResponse:
    if not store.get("appRuns", run_id, pid):
        raise HTTPException(404, "项目内未找到执行记录")
    async def generate():
        yield "retry: 3000\n\n"
        async for event in app_events.stream(run_id):
            yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        generate(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/media/{run_id}/{name}")
def get_media(run_id: str, name: str, k: str = "") -> FileResponse:
    if not app_media.verify(run_id, name, k):
        raise HTTPException(403, "媒体链接已过期，请刷新执行记录")
    path = app_media.file_path(run_id, name)
    if not path:
        raise HTTPException(404, "证据文件不存在")
    media_type = "image/png" if name.lower().endswith(".png") else (
        "video/mp4" if name.lower().endswith(".mp4") else "application/octet-stream")
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})


# ---------------- 阶段 D：治理看板 ----------------
@router.get("/governance")
def governance(pid: str = Depends(project_scope)) -> dict[str, Any]:
    devices = store.all("devices")
    runs = store.all("appRuns", pid)
    baselines = store.all("appBaselines")
    for item in baselines:
        item["screenshotUrl"] = item.get("screenshotUrl") or ""
    flaky = [f for f in app_governance.flaky_list() if not f.get("projectId") or f.get("projectId") == pid]
    return ok({
        "matrix": app_governance.compat_matrix(devices, runs),
        "failures": app_governance.failure_stats(runs),
        "flaky": flaky,
        "baselines": baselines,
        "total": {
            "cases": len(store.all("appCases", pid)), "runs": len(runs),
            "passed": sum(1 for r in runs if r.get("result") == "成功"),
            "failed": sum(1 for r in runs if r.get("result") == "失败"),
            "flaky": sum(1 for f in flaky if f.get("isolated")),
        },
    })


@router.post("/governance/baseline")
def save_baseline(body: BaselineBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    run = store.get("appRuns", body.runId, pid)
    if not run:
        raise HTTPException(404, "执行记录不存在")
    steps = run.get("steps") or []
    if body.stepIndex < 1 or body.stepIndex > len(steps):
        raise HTTPException(400, "步骤序号不存在")
    name = str(steps[body.stepIndex - 1].get("screenshotUrl") or "").split("/")[-1].split("?")[0]
    path = app_media.file_path(body.runId, name)
    if not path:
        raise HTTPException(404, "步骤截图不存在")
    device = store.get("devices", str((run.get("evidence") or {}).get("deviceId") or "")) or {}
    baseline = app_governance.save_baseline(
        body.caseId, body.title or run.get("flow") or "", run.get("device") or "",
        str(device.get("resolution") or (run.get("evidence") or {}).get("compatibility", {}).get("resolution") or ""),
        path.read_bytes(), tolerance=body.tolerance, ignore_regions=body.ignoreRegions,
    )
    url = app_media.write_bytes(f"baseline-{body.caseId}", f"{baseline['id']}.png", path.read_bytes())
    baseline["screenshotUrl"] = url
    store.put("appBaselines", baseline["id"], baseline)
    return ok(baseline)


@router.post("/governance/heal")
def heal(body: HealBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    run = store.get("appRuns", body.runId, pid)
    if not run:
        raise HTTPException(404, "执行记录不存在")
    steps = run.get("steps") or []
    if body.stepIndex < 1 or body.stepIndex > len(steps):
        raise HTTPException(400, "步骤序号不存在")
    step = steps[body.stepIndex - 1]
    name = str(step.get("hierarchyUrl") or "").split("/")[-1].split("?")[0]
    path = app_media.file_path(body.runId, name)
    hierarchy = path.read_text(encoding="utf-8") if path else ""
    suggestion = app_governance.heal_suggest(step, hierarchy)
    return ok(suggestion)


@router.post("/governance/failure-category")
def set_category(body: CategoryBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    run = store.get("appRuns", body.runId, pid)
    if not run:
        raise HTTPException(404, "执行记录不存在")
    if body.category not in app_governance.CATEGORY_OWNER:
        raise HTTPException(400, "失败分类不合法")
    run["failureCategory"] = body.category
    if body.stepIndex:
        steps = run.get("steps") or []
        if 1 <= body.stepIndex <= len(steps):
            steps[body.stepIndex - 1]["failureCategory"] = body.category
    store.put("appRuns", body.runId, run)
    return ok(run)
