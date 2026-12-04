"""阶段 A：功能用例 → App 自动化草稿预览契约。

只生成 IR 与 Appium 脚本文本草稿，不接真机、不执行、不写库。
真实执行器与证据落盘留到阶段 C。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import app_nl_ir
from ..auth import project_scope
from ..response import ok

router = APIRouter(prefix="/app")


class AppNlCompileRequest(BaseModel):
    caseId: str = ""
    title: str
    steps: list[str] = []
    precondition: str = ""
    expected: str = ""


@router.post("/nl-compile")
def app_nl_compile(body: AppNlCompileRequest, _: str = Depends(project_scope)) -> dict[str, Any]:
    result = app_nl_ir.compile_nl(
        title=body.title,
        steps=body.steps,
        expected=body.expected,
        case_id=body.caseId,
    )
    return ok({
        "caseId": body.caseId or None,
        "title": body.title,
        **result,
    })


class AppCaseRunRequest(BaseModel):
    # 用例 ID 以路径参数为准；保留可选字段仅为兼容旧调用方
    caseId: str = ""
    executeOnDevice: bool = False   # True=真机执行；False=只生成草稿预览
    deviceId: str = ""              # 设备 id（空=默认）
    delayMs: int = 300


def _load_case(pid: str, case_id: str) -> dict[str, Any]:
    """从项目用例集读取用例；不存在则 404（不伪造数据）。"""
    from fastapi import HTTPException

    from ..store import store
    case = store.get("testCases", case_id, pid)
    if not case:
        raise HTTPException(404, f"用例不存在：{case_id}")
    return case


@router.post("/cases/{case_id}/run")
def app_case_run(case_id: str, body: AppCaseRunRequest, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """App 用例执行：默认生成 Appium 草稿预览；executeOnDevice=true 时真机执行。

    - 草稿预览始终可用（纯编译，不接真机）；
    - 真机执行先探测 Appium 客户端/Server/设备，缺依赖如实返回「无法执行」+ 原因，
      绝不伪造通过（与 API/UI 执行口径一致）；
    - 真机执行结果写入 appRuns 与用例 lastRun，前端可持久查看证据。
    """
    from .. import app_runner
    from ..logic import now_label, uid
    from ..store import store

    case = _load_case(pid, case_id)
    preview = app_runner.build_preview(case)

    if not body.executeOnDevice:
        return ok({
            "caseId": case_id, "verdict": "草稿", "preview": preview,
            "environment": app_runner.probe_environment(),
            "detail": f"已生成 {len(preview.get('irSteps') or [])} 步 Appium 脚本草稿（未接真机）",
        })

    # 设备池是全局资源（真机/模拟器/云测机器不归属单个项目），按 ID 直接取
    device = store.get("devices", body.deviceId) if body.deviceId else None

    outcome = app_runner.run_on_device(preview, device=device, delay_ms=body.delayMs)
    run_id = uid("AR")
    store.put("appRuns", run_id, {
        "id": run_id, "projectId": pid, "caseId": case_id,
        "flow": case.get("title", case_id),
        "device": (device or {}).get("name", "默认设备"),
        "result": outcome["verdict"], "verdict": outcome["verdict"],
        "detail": outcome.get("detail", ""), "time": now_label(),
        # 环境未就绪时没有真实执行，耗时记为「-」；真实执行由执行器回传实测耗时。
        "duration": outcome.get("duration") or "-",
        "steps": outcome.get("steps") or [],
        "environment": outcome.get("environment") or {},
        "preview": preview,
    })
    if outcome["verdict"] in ("通过", "失败", "无法执行"):
        case["lastRun"] = {
            "at": now_label(), "mode": "app", "verdict": outcome["verdict"],
            "detail": outcome.get("detail", ""),
            # 执行器按实际通道标注：Maestro 本地节点 / Appium
            "executor": "Maestro" if "Maestro" in str(outcome.get("detail") or "") else "Appium",
        }
        store.put("testCases", case_id, case)
    return ok({"caseId": case_id, "runId": run_id, "preview": preview, **outcome})
