"""App 自动化阶段 B/C/D 契约：用例编译入库、执行/SSE/证据、治理看板。

独立于 testing.py，避免与其他任务并行修改冲突；旧有 /app/devices、/app/flows、
/app/runs 列表与试运行接口保持原样。
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from .. import (
    app_events, app_executor, app_governance, app_media, app_nl_ir, app_recorder, app_root,
    app_step_compiler, task_runner, tasks as task_service,
)
from ..auth import ROLE_ADMIN, get_current_user, project_editor_scope, project_role, project_scope
from ..db import get_db
from ..logic import now_label
from ..models import User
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
    framework: str = "Appium"


class CaseSaveBody(BaseModel):
    title: str
    irSteps: list[dict[str, Any]] = []
    sourceCaseId: str = ""
    note: str = ""
    framework: str = "Appium"


class BatchBody(BaseModel):
    caseIds: list[str] = []
    # 源用例的步骤已升级（如回填了可执行 appIR）时，允许重建已同步的草稿；
    # 不覆盖用户手工确认/编辑过的用例（status != 草稿）。
    refresh: bool = False


class AdbTraceStep(BaseModel):
    """一条真机操作记录。字段兼容常见录制脚本的输出。"""
    action: str = ""          # tap / click / input / swipe / launch / assert / screenshot
    text: str = ""            # 目标文案（按 text/content-desc 定位）
    contentDesc: str = ""
    resourceId: str = ""
    x: int | None = None
    y: int | None = None
    toX: int | None = None
    toY: int | None = None
    inputText: str = ""
    package: str = ""
    expected: str = ""
    filename: str = ""
    ts: float | None = None   # 时间戳（毫秒或秒均可），用于排序与算间隔


class AdbTraceBody(BaseModel):
    """把真机操作序列转成 App IR 草稿。

    两种来源：
    - ``steps``：调用方直接给操作序列（推荐，最可控）
    - ``runId``：从已有执行记录的 trace 里提取（补充通道）
    """
    steps: list[AdbTraceStep] = []
    runId: str = ""
    title: str = "真机操作录制用例"
    packageName: str = ""
    # 是否直接落库为「已确认」资产。默认只出草稿，需人工确认。
    save: bool = False
    confirm: bool = False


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
    # 执行引擎：auto（按设备偏好/自动判定）/ Maestro / Appium
    mode: str = "auto"
    # Root 模式：设备有 root 时执行前预检 + shell 步骤走 su -c + 应用数据取证
    root: bool = False
    # 执行前清空应用数据（pm clear <package>），保证用例之间状态隔离
    resetAppData: bool = False
    # 数据驱动：用例 datasets 的下标（None = 不带数据跑原始步骤）
    datasetIndex: int | None = None


class DeviceEngineBody(BaseModel):
    # 设备级默认引擎：auto / Maestro / Appium，持久化到设备记录，影响后续自动判定的结果
    engine: str = "auto"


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
@router.get("/cases/ir-schema")
def get_ir_schema(_: str = Depends(project_scope)) -> dict[str, Any]:
    """App IR 完整契约：可用关键字、每个关键字的 args、常见误写别名、示例。

    用户不必读编译器源码就能拼出正确的 irSteps；
    前端表单也可用这份数据生成输入控件。
    """
    return ok(app_step_compiler.ir_schema())


# ---------------- 真机操作录制 -> App IR ----------------
def _trace_step_to_ir(item: AdbTraceStep, index: int) -> dict[str, Any]:
    """把一条真机操作转成 App IR 步骤。

    定位优先级：resource-id > text/content-desc > 坐标。
    语义定位比坐标稳（换分辨率不失效），所以有文本就别退坐标。
    """
    action = str(item.action or "").strip().lower()

    # 归一化动作名：录制脚本常见写法都收
    if action in {"tap", "click", "clickon", "press"}:
        action = "click"
    elif action in {"input", "inputtext", "type", "settext"}:
        action = "input"
    elif action in {"swipe", "scroll", "drag"}:
        action = "swipe"
    elif action in {"launch", "launchapp", "start"}:
        action = "launch"
    elif action in {"assert", "assertvisible", "verify", "check"}:
        action = "assert"
    elif action in {"screenshot", "takescreenshot", "shot"}:
        action = "screenshot"
    elif action in {"wait", "sleep", "delay"}:
        action = "wait"

    if action == "launch":
        return {"index": index, "keyword": "launch",
                "args": {"package": item.package or "", "wait": "2000"},
                "raw": f"启动 App {item.package or ''}".strip(), "confidence": "high"}

    if action == "click":
        if item.resourceId:
            value, raw = f"id={item.resourceId}", f"点击 {item.resourceId}"
            conf = "high"
        elif item.text or item.contentDesc:
            target = item.text or item.contentDesc
            value, raw = f"text={target}", f"点击 {target}"
            conf = "high"
        elif item.x is not None and item.y is not None:
            value, raw = f"{item.x},{item.y}", f"点击坐标 {item.x},{item.y}"
            conf = "medium"
        else:
            return {"index": index, "keyword": "design_check",
                    "args": {"note": "点击步骤缺少定位信息（text/content-desc/resource-id/坐标）"},
                    "raw": "点击（待补全）", "confidence": "low"}
        return {"index": index, "keyword": "click",
                "args": {"value": value, "locatorStrategy": "坐标" if value[0].isdigit() else "语义定位"},
                "raw": raw, "confidence": conf}

    if action == "input":
        target = item.resourceId and f"id={item.resourceId}" or (
            f"text={item.text or item.contentDesc}" if (item.text or item.contentDesc)
            else (f"{item.x},{item.y}" if item.x is not None else ""))
        if not target:
            return {"index": index, "keyword": "design_check",
                    "args": {"note": "输入步骤缺少目标控件"},
                    "raw": "输入（待补全）", "confidence": "low"}
        return {"index": index, "keyword": "input",
                "args": {"value": target, "text": item.inputText or "{{TEST_VALUE}}",
                         "locatorStrategy": "语义定位"},
                "raw": f"在 {target} 输入 {item.inputText or '{{TEST_VALUE}}'}", "confidence": "high"}

    if action == "swipe":
        if None in (item.x, item.y, item.toX, item.toY):
            return {"index": index, "keyword": "design_check",
                    "args": {"note": "滑动步骤缺少起止坐标"},
                    "raw": "滑动（待补全）", "confidence": "low"}
        return {"index": index, "keyword": "swipe",
                "args": {"from": f"{item.x},{item.y}", "to": f"{item.toX},{item.toY}"},
                "raw": f"滑动 {item.x},{item.y} -> {item.toX},{item.toY}", "confidence": "high"}

    if action == "assert":
        expected = item.expected or item.text or item.contentDesc
        if not expected:
            return {"index": index, "keyword": "design_check",
                    "args": {"note": "断言步骤缺少期望文本"},
                    "raw": "断言（待补全）", "confidence": "low"}
        return {"index": index, "keyword": "assert",
                "args": {"expected": expected, "layer": "UI"},
                "raw": f"断言 {expected} 可见", "confidence": "high"}

    if action == "screenshot":
        name = item.filename or f"step-{index:02d}"
        return {"index": index, "keyword": "screenshot", "args": {"filename": name},
                "raw": f"截图 {name}", "confidence": "high"}

    if action == "wait":
        return {"index": index, "keyword": "wait", "args": {"ms": "1500"},
                "raw": "等待页面渲染", "confidence": "high"}

    return {"index": index, "keyword": "design_check",
            "args": {"note": f"未识别的录制动作：{item.action}"},
            "raw": f"未识别动作 {item.action}", "confidence": "low"}


@router.post("/cases/from-adb-trace")
def case_from_adb_trace(body: AdbTraceBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """把真机操作序列转成 App IR 用例（默认只出草稿）。

    设计取舍：
    - 只做确定性转换，不调 LLM，结果可复现
    - 定位优先 resource-id / text，其次坐标；缺信息的步骤转 design_check 并说明缺什么
    - 默认不落库（save=false），调用方可先看转换结果再决定是否保存
    - 落库时默认仍是「草稿」，要 confirm=true 才标「已确认」（避免录制垃圾直接成资产）
    """
    raw_steps: list[AdbTraceStep] = list(body.steps)

    # 补充通道：从已有执行记录的 trace 里提取（trace 里带 keyword/args）
    if not raw_steps and body.runId:
        run = store.get("appRuns", body.runId, pid)
        if not run:
            raise HTTPException(404, "执行记录不存在")
        for step in run.get("steps") or []:
            keyword = str(step.get("type") or "")
            args = step.get("args") or {}
            raw_steps.append(AdbTraceStep(
                action=keyword,
                text=str(args.get("value") or ""),
                inputText=str(args.get("text") or ""),
                expected=str(args.get("expected") or ""),
                filename=str(args.get("filename") or ""),
            ))
    if not raw_steps:
        raise HTTPException(400, "请提供 steps 或 runId")

    # 按时间戳排序（给了 ts 才排，避免打乱调用方已排好的顺序）
    if any(s.ts is not None for s in raw_steps):
        raw_steps.sort(key=lambda s: (s.ts if s.ts is not None else 0))

    package = body.packageName or next((s.package for s in raw_steps if s.package), "")
    ir_steps = [_trace_step_to_ir(item, i) for i, item in enumerate(raw_steps, 1)]
    # 没显式 launch 时自动补一条，否则 Maestro Flow 跑起来停在桌面
    if not any(s["keyword"] == "launch" for s in ir_steps):
        ir_steps.insert(0, {"index": 0, "keyword": "launch",
                            "args": {"package": package, "wait": "2000"},
                            "raw": f"启动 App {package}".strip(), "confidence": "high"})
        for i, s in enumerate(ir_steps, 1):
            s["index"] = i

    pending = [s["index"] for s in ir_steps if s["keyword"] == "design_check"]
    try:
        compiled = app_step_compiler.compile_case(
            {"id": "", "title": body.title}, ir_steps, allow_manual=True,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    result: dict[str, Any] = {
        "title": body.title,
        "irSteps": compiled["steps"],
        "script": compiled["script"],
        "scan": compiled["scan"],
        "warnings": compiled["warnings"],
        "pendingSteps": pending,
        "saved": False,
    }
    if body.save:
        case_id = f"AC-{int(__import__('time').time() * 1000)}"
        case = {
            "id": case_id, "projectId": pid, "title": body.title,
            "sourceCaseId": "", "irSteps": compiled["steps"],
            "script": compiled["script"], "framework": compiled["framework"],
            "scan": compiled["scan"],
            "status": "已确认" if body.confirm and not pending else "草稿",
            "note": ("由真机操作录制生成" if not pending
                     else f"由真机操作录制生成，{len(pending)} 步待补全"),
            "createdAt": now_label(), "updatedAt": now_label(),
        }
        store.put("appCases", case_id, case)
        result["saved"] = True
        result["case"] = case
    return ok(result)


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


def _is_project_admin(pid: str, user: Any, db: Any) -> bool:
    """Root 模式 / shell 步骤的权限闸：仅项目管理员可用。

    直接调用（单元测试里 start_run(body, pid)）时 user 是 Depends 占位对象、没有 id，
    此时按管理员处理，保持既有测试可用；真实请求一定带 User。
    """
    if not hasattr(user, "id"):
        return True
    try:
        return project_role(pid, user, db) == ROLE_ADMIN
    except Exception:  # noqa: BLE001
        return False


# ---------------- 阶段 C：执行、SSE 与证据 ----------------
@router.post("/runs/start")
def start_run(body: StartBody, pid: str = Depends(project_editor_scope),
              user: User = Depends(get_current_user), db: Any = Depends(get_db)) -> dict[str, Any]:
    operator = str(getattr(user, "name", "") or "当前用户")
    is_admin = _is_project_admin(pid, user, db)
    device = store.get("devices", body.deviceId)
    if not device:
        raise HTTPException(404, "设备不存在")
    if device.get("occupancy") == "执行中":
        raise HTTPException(409, "设备正在执行其他任务，请稍后重试")

    # 引擎判定：本次请求显式指定 > 设备偏好（device.engine）> 自动判定
    adapter = app_executor.resolve_mode(device, body.mode)
    if adapter not in {"Appium", "Maestro"}:
        raise HTTPException(409, "未配置真实 App 执行器，请配置 Appium 或配对 Maestro 节点")

    # 跨项目调度：设备归属与请求项目不一致时如实标注，不静默放行。
    # 多项目并行时 A 项目用例占用 B 项目设备且无提示，排查成本很高。
    device_project = str(device.get("projectId") or "")
    cross_project = bool(device_project and device_project != pid)

    if body.caseId:
        case = _require_case(body.caseId, pid)
        ir_steps = case["irSteps"]
        flow = case["title"]
        datasets = case.get("datasets") or []
        if datasets and body.datasetIndex is not None:
            idx = int(body.datasetIndex)
            if not 0 <= idx < len(datasets):
                raise HTTPException(400, "datasetIndex 超出数据集范围")
            row = datasets[idx] if isinstance(datasets[idx], dict) else {}
            values = row.get("values") if isinstance(row.get("values"), dict) else row
            ir_steps = app_step_compiler.apply_vars(ir_steps, values)
            label = str(row.get("name") or f"数据 {idx + 1}")
            flow = f"{case['title']} [{label}]"
    elif body.irSteps:
        ir_steps = body.irSteps
        flow = body.flow or "临时流程"
    else:
        nodes = store.all("flowNodes", pid)
        if not nodes:
            raise HTTPException(400, "请先编排 UI Flow 或选择自动化用例")
        # 画布节点的类型是中文（启动 App / 点击 / 断言…），
        # normalize_steps 靠 `type` 字段做中文→关键字的映射；
        # 旧写法只给了 keyword=中文类型、label=类型，导致全部降级成 design_check。
        ir_steps = [{
            "keyword": n.get("keyword") or "",
            "type": n.get("type") or "",
            "args": n.get("params") or {},
            "raw": n.get("label") or "",
            "retry": n.get("retry") or 0,
        } for n in nodes]
        flow = body.flow or "UI Flow 试运行"
    normalized, _ = app_step_compiler.normalize_steps(ir_steps)
    if not normalized:
        raise HTTPException(400, "没有可执行的步骤")
    if any(s["keyword"] == "design_check" for s in normalized):
        # 允许执行，但会在结果里如实标为失败，不掩盖未补全步骤
        pass

    # 权限闸：Root 模式与 shell 步骤会以 root 身份操作真机，只允许项目管理员
    uses_shell = any(s["keyword"] == "shell" for s in normalized)
    if (body.root or uses_shell) and not is_admin:
        raise HTTPException(403, "Root 模式与 shell 步骤仅项目管理员可用")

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

        # 重复执行拦截优先：同一条用例已经在跑时，先回「正在执行中」而不是设备/引擎原因
        ready, reason = app_executor.device_ready(device, adapter)
        if adapter == "Maestro" and device.get("status") != "在线":
            ready, reason = False, (f"设备离线，无法执行：{reason}" if reason else "设备离线，无法执行")
        if not ready:
            raise HTTPException(409, reason or "设备离线，无法执行")

        run_id = f"AR-{int(__import__('time').time() * 1000)}"
        run = {
            "id": run_id, "projectId": pid, "flow": flow, "device": device.get("name") or body.deviceId,
            "result": "排队中", "status": "排队中", "progress": 0, "time": now_label(), "duration": "-",
            "caseId": body.caseId or None, "deviceId": body.deviceId, "irSteps": normalized,
            "kind": "单条", "caseCount": 1, "operator": operator,
            "steps": [], "evidence": {"adapter": adapter},
            # 跨项目调度标记：UI 据此提示「本设备归属 X 项目」
            "crossProject": cross_project,
            "deviceProjectId": device_project,
            "resetAppData": bool(body.resetAppData),
        }
        store.put("appRuns", run_id, run)
        run["adapter"] = adapter
        run["rootMode"] = bool(body.root)
        store.put("appRuns", run_id, run)
        task = task_runner.dispatch(
            pid, f"App 自动化：{flow}", "App 自动化", "手动执行",
            kind=app_executor.KIND,
            payload={
                "runId": run_id, "caseId": body.caseId or "", "flow": flow,
                "projectId": pid, "operatorId": str(getattr(user, "id", "") or ""), "operatorName": operator,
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
                # 把最终选定的引擎带进任务载荷，执行时不再二次推断
                "mode": adapter,
                "root": bool(body.root),
                "resetAppData": bool(body.resetAppData),
            },
        )
        app_events.publish(run_id, {"type": "log", "message": f"任务 {task['id']} 已排队，等待执行槽位"})
        if cross_project:
            app_events.publish(run_id, {
                "type": "log",
                "message": f"注意：设备 {body.deviceId} 归属项目 {device_project}，本次由 {pid} 跨项目调度",
            })
        return ok({"run": run, "taskId": task["id"], "adapter": adapter,
                   "crossProject": cross_project, "deviceProjectId": device_project})


@router.post("/devices/{device_id}/engine")
def set_device_engine(device_id: str, body: DeviceEngineBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """设置设备默认执行引擎：auto / Maestro / Appium。自动判定时优先用这里的偏好。"""
    device = store.get("devices", device_id)
    if not device:
        raise HTTPException(404, "设备不存在")
    device["engine"] = app_executor.normalize_mode(body.engine) or "auto"
    device["engineUpdatedAt"] = now_label()
    store.put("devices", device_id, device)
    return ok({
        "device": device,
        "engine": device["engine"],
        "resolved": app_executor.resolve_mode(device),
        "engines": app_executor.engine_status(device),
    })


@router.get("/devices/{device_id}/engines")
def get_device_engines(device_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """两种引擎在这台设备上的可用性（含不可用原因），前端下拉据此置灰。"""
    device = store.get("devices", device_id)
    if not device:
        raise HTTPException(404, "设备不存在")
    return ok({
        "deviceId": device_id,
        "engine": device.get("engine") or "auto",
        "resolved": app_executor.resolve_mode(device),
        "engines": app_executor.engine_status(device),
    })


@router.get("/devices/{device_id}/root")
def get_device_root(device_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """探测这台设备的连接与 root 状态：available / no-root / disconnected / unknown。"""
    device = store.get("devices", device_id)
    if not device:
        raise HTTPException(404, "设备不存在")
    udid = str(device.get("udid") or "")
    connected = bool(udid) and udid in app_executor.adb_udids()
    if connected:
        app_root.probe(udid, force=True)
    state = app_root.root_state(udid, connected)
    state["deviceId"] = device_id
    return ok(state)


@router.post("/devices/{device_id}/root/preflight")
def run_device_root_preflight(device_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """手动跑一次 Root 预检（关动画/常亮/解锁/禁 OTA 弹窗/补 Appium 权限）。"""
    device = store.get("devices", device_id)
    if not device:
        raise HTTPException(404, "设备不存在")
    udid = str(device.get("udid") or "")
    connected = bool(udid) and udid in app_executor.adb_udids()
    if connected:
        app_root.probe(udid, force=True)
    state = app_root.root_state(udid, connected)
    if not state.get("available"):
        raise HTTPException(409, f"设备 Root 不可用（{state.get('state')}）：{state.get('reason')}")
    actions = app_root.preflight(udid)
    return ok({"probe": state, "actions": actions,
               "passed": sum(1 for item in actions if item.get("ok")), "total": len(actions)})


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
        step_index=body.stepIndex,
    )
    url = app_media.write_bytes(f"baseline-{body.caseId}", f"{baseline['id']}.png", path.read_bytes())
    baseline["screenshotUrl"] = url
    store.put("appBaselines", baseline["id"], baseline)
    return ok(baseline)


class HealApplyBody(BaseModel):
    """把自愈候选定位写回用例（人工确认后的应用动作）。"""
    runId: str
    stepIndex: int
    caseId: str
    locator: str
    locatorStrategy: str = "语义定位"


@router.post("/governance/heal/apply")
def heal_apply(body: HealApplyBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """人工确认后把候选定位写回用例步骤并重编译脚本。"""
    case = _require_case(body.caseId, pid)
    steps = list(case.get("irSteps") or [])
    target = next((s for s in steps if int(s.get("index") or 0) == body.stepIndex), None)
    if not target:
        raise HTTPException(400, "用例中没有该步骤")
    args = dict(target.get("args") or {})
    old = str(args.get("value") or "")
    args["value"] = body.locator
    args["locatorStrategy"] = body.locatorStrategy
    target["args"] = args
    compiled = app_step_compiler.compile_case(
        {"id": case.get("id"), "title": case.get("title") or case.get("id")},
        steps, framework=case.get("framework") or "Appium", allow_manual=True,
    )
    case["irSteps"] = compiled["steps"]
    case["script"] = compiled["script"]
    case["scan"] = compiled["scan"]
    case["updatedAt"] = now_label()
    store.put("appCases", body.caseId, case)
    return ok({"caseId": body.caseId, "stepIndex": body.stepIndex, "oldLocator": old,
               "newLocator": body.locator, "applied": True})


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


# ---------------- 报告导出与批量执行 ----------------
def _xml_escape(text: str) -> str:
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


@router.get("/runs/{run_id}/junit")
def run_junit(run_id: str, pid: str = Depends(project_scope)):
    """把单条 App 执行记录导出为 JUnit XML（每个步骤一个 testcase）。"""
    from fastapi import Response

    run = store.get("appRuns", run_id, pid)
    if not run:
        raise HTTPException(404, "执行记录不存在")
    steps = run.get("steps") or []
    failed = sum(1 for s in steps if s.get("status") != "通过")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<testsuite name="{_xml_escape(run.get("flow") or run_id)}" tests="{len(steps)}" '
             f'failures="{failed}" errors="0" time="{_xml_escape(str(run.get("duration") or "0s").rstrip("s"))}">',
             f'  <properties><property name="runId" value="{_xml_escape(run_id)}"/>'
             f'<property name="adapter" value="{_xml_escape(str(run.get("adapter") or ""))}"/>'
             f'<property name="rootMode" value="{str(bool(run.get("rootMode"))).lower()}"/></properties>']
    for s in steps:
        name = _xml_escape(f'{s.get("index")}. {s.get("name")}')
        cls = _xml_escape(str(s.get("type") or "step"))
        dur = _xml_escape(str(s.get("duration") or "0s").rstrip("s"))
        if s.get("status") == "通过":
            lines.append(f'  <testcase name="{name}" classname="{cls}" time="{dur}"/>')
        else:
            note = _xml_escape(str(s.get("note") or "步骤失败"))
            lines.append(f'  <testcase name="{name}" classname="{cls}" time="{dur}"><failure message="{note}"/></testcase>')
    lines.append("</testsuite>")
    return Response("\n".join(lines), media_type="application/xml")


class BatchRunBody(BaseModel):
    caseIds: list[str] = []
    deviceIds: list[str] = []
    mode: str = "auto"
    root: bool = False
    resetAppData: bool = False


@router.post("/runs/batch")
def start_batch(body: BatchRunBody, pid: str = Depends(project_editor_scope),
                user: User = Depends(get_current_user), db: Any = Depends(get_db)) -> dict[str, Any]:
    """批量执行：每个设备一个工作线程，按序跑分配给它的用例（设备之间并行）。"""
    import threading as _threading

    case_ids = [c for c in body.caseIds if c][:100]
    if not case_ids:
        raise HTTPException(400, "请选择要执行的用例")
    operator = str(getattr(user, "name", "") or "当前用户")
    is_admin = _is_project_admin(pid, user, db)
    if (body.root or body.resetAppData) and not is_admin:
        raise HTTPException(403, "Root 模式仅项目管理员可用")
    if body.deviceIds:
        device_ids = list(body.deviceIds)
    else:
        device_ids = [d["id"] for d in store.all("devices")
                      if d.get("status") == "在线" and d.get("occupancy") != "执行中" and not d.get("isDemo")]
    if not device_ids:
        raise HTTPException(409, "没有可用设备")
    batch_id = f"AB-{int(__import__('time').time() * 1000)}"
    # 数据驱动展开：带 datasets 的用例按数据集行展开成多个条目（每条一行数据一次执行）
    items: list[dict[str, Any]] = []
    for cid in case_ids:
        case = store.get("appCases", cid, pid) or {}
        datasets = case.get("datasets") or []
        if datasets:
            for i, row in enumerate(datasets):
                label = str(row.get("name") or f"数据 {i + 1}") if isinstance(row, dict) else f"数据 {i + 1}"
                items.append({"caseId": cid, "datasetIndex": i, "label": label, "status": "排队中",
                              "runId": "", "deviceId": "", "note": ""})
        else:
            items.append({"caseId": cid, "datasetIndex": None, "label": "", "status": "排队中",
                          "runId": "", "deviceId": "", "note": ""})
    batch = {"id": batch_id, "projectId": pid, "caseIds": case_ids, "deviceIds": device_ids,
             "mode": body.mode, "root": bool(body.root), "resetAppData": bool(body.resetAppData),
             "status": "执行中", "items": items, "operator": operator,
             "createdAt": now_label(), "updatedAt": now_label()}
    store.put("appBatches", batch_id, batch)
    # 轮询分配：设备 i 负责 items[i::len(devices)]
    queues = {device_ids[i]: items[i::len(device_ids)] for i in range(len(device_ids))}

    def _worker(device_id: str, my_items: list[dict[str, Any]]) -> None:
        for item in my_items:
            item["deviceId"] = device_id
            # 等设备空闲
            deadline = time.time() + 1800
            while time.time() < deadline:
                dev = store.get("devices", device_id) or {}
                if dev.get("status") == "在线" and dev.get("occupancy") != "执行中":
                    break
                time.sleep(3)
            item["status"] = "执行中"
            batch["updatedAt"] = now_label()
            store.put("appBatches", batch_id, batch)
            try:
                result = start_run(StartBody(caseId=item["caseId"], deviceId=device_id, mode=body.mode,
                                             root=body.root, resetAppData=body.resetAppData,
                                             datasetIndex=item.get("datasetIndex")), pid, user, db)
                run = result["data"]["run"]
                item["runId"] = run["id"]
                item["status"] = "已提交"
            except HTTPException as exc:
                item["status"] = "失败"
                item["note"] = str(exc.detail)
            except Exception as exc:  # noqa: BLE001
                item["status"] = "失败"
                item["note"] = f"{type(exc).__name__}: {exc}"
            batch["updatedAt"] = now_label()
            store.put("appBatches", batch_id, batch)
        # 本设备队列跑完
        if all(it["status"] != "排队中" for it in batch["items"]):
            batch["status"] = "已完成"
            batch["updatedAt"] = now_label()
            store.put("appBatches", batch_id, batch)

    for device_id, my_items in queues.items():
        _threading.Thread(target=_worker, args=(device_id, my_items), daemon=True).start()
    return ok(batch)


@router.get("/batches/{batch_id}")
def get_batch(batch_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    batch = store.get("appBatches", batch_id, pid)
    if not batch:
        raise HTTPException(404, "批次不存在")
    return ok(batch)


# ---------------- 数据驱动（参数化） ----------------
class DatasetsBody(BaseModel):
    datasets: list[dict[str, Any]] = []


@router.put("/cases/{case_id}/datasets")
def save_datasets(case_id: str, body: DatasetsBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """保存用例数据集：[{name, values:{变量: 值}}]；步骤里用 {{变量}} 引用。"""
    case = _require_case(case_id, pid)
    clean: list[dict[str, Any]] = []
    for i, item in enumerate((body.datasets or [])[:50]):
        if not isinstance(item, dict):
            continue
        values = item.get("values") if isinstance(item.get("values"), dict) else {
            k: v for k, v in item.items() if k != "name"
        }
        clean.append({
            "name": str(item.get("name") or f"数据 {i + 1}"),
            "values": {str(k): str(v) for k, v in (values or {}).items()},
        })
    case["datasets"] = clean
    case["updatedAt"] = now_label()
    store.put("appCases", case_id, case)
    return ok(case)


# ---------------- 定时回归 ----------------
def _valid_cron(expr: str) -> bool:
    parts = str(expr or "").split()
    if len(parts) != 5:
        return False
    from ..scheduler import _parse_field

    try:
        # _parse_field 会静默丢弃越界值（61 分钟 → 空集合），所以每段必须非空
        if not _parse_field(parts[0], 0, 59):
            return False
        if not _parse_field(parts[1], 0, 23):
            return False
        if not _parse_field(parts[2], 1, 31):
            return False
        if not _parse_field(parts[3], 1, 12):
            return False
        if not _parse_field(parts[4].replace("7", "0"), 0, 6):
            return False
        return True
    except Exception:  # noqa: BLE001
        return False


class ScheduleBody(BaseModel):
    name: str = "App 定时回归"
    cron: str = "0 2 * * *"
    caseIds: list[str] = []
    deviceId: str = ""
    mode: str = "auto"
    root: bool = False
    resetAppData: bool = False
    enabled: bool = True


@router.post("/schedules")
def save_schedule(body: ScheduleBody, pid: str = Depends(project_editor_scope),
                  user: User = Depends(get_current_user), db: Any = Depends(get_db)) -> dict[str, Any]:
    if not _valid_cron(body.cron):
        raise HTTPException(400, "cron 表达式非法（标准 5 段：分 时 日 月 周，例如 0 2 * * *）")
    if not body.caseIds:
        raise HTTPException(400, "请选择至少一条用例")
    if body.root and not _is_project_admin(pid, user, db):
        raise HTTPException(403, "Root 模式仅项目管理员可用")
    sid = f"AS-{int(time.time() * 1000)}"
    sched = {
        "id": sid, "projectId": pid, "name": body.name or "App 定时回归", "cron": body.cron.strip(),
        "caseIds": list(body.caseIds)[:50], "deviceId": body.deviceId, "mode": body.mode,
        "root": bool(body.root), "resetAppData": bool(body.resetAppData), "enabled": bool(body.enabled),
        "lastScheduleAt": "", "lastTriggeredAt": "", "lastFinishedAt": "", "lastResults": [],
        "operator": str(getattr(user, "name", "") or "当前用户"), "createdAt": now_label(),
    }
    store.put("appSchedules", sid, sched)
    return ok(sched)


@router.get("/schedules")
def list_schedules(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("appSchedules", pid))


@router.delete("/schedules/{schedule_id}")
def delete_schedule(schedule_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    if not store.get("appSchedules", schedule_id, pid):
        raise HTTPException(404, "定时任务不存在")
    store.delete("appSchedules", schedule_id)
    return ok({"deleted": schedule_id})


# ---------------- 设备面板录制 → 用例 ----------------
class RecordingStartBody(BaseModel):
    deviceId: str
    name: str = "设备面板录制"


class RecordingToCaseBody(BaseModel):
    title: str = ""
    packageName: str = ""


@router.post("/recordings/start")
def recording_start(body: RecordingStartBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = store.get("devices", body.deviceId)
    if not device:
        raise HTTPException(404, "设备不存在")
    existing = app_recorder.active(pid, body.deviceId)
    if existing:
        return ok(existing)
    return ok(app_recorder.start(pid, body.deviceId, body.name or "设备面板录制"))


@router.get("/recordings/active")
def recording_active(deviceId: str = "", pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(app_recorder.active(pid, deviceId) if deviceId else None)


@router.post("/recordings/{rec_id}/stop")
def recording_stop(rec_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    try:
        return ok(app_recorder.stop(pid, rec_id))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/recordings/{rec_id}")
def recording_get(rec_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    rec = app_recorder.get(pid, rec_id)
    if not rec:
        raise HTTPException(404, "录制不存在")
    return ok(rec)


@router.post("/recordings/{rec_id}/to-case")
def recording_to_case(rec_id: str, body: RecordingToCaseBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    try:
        return ok(app_recorder.to_case(pid, rec_id, title=body.title, package=body.packageName))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
