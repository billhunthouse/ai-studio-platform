"""一句话生成用例：跨端规划、草稿箱与人工确认发布。

规划层端无关，IR 词表 / 编译器 / 资产发布由 one_liner.ADAPTERS 按 target 分发；
App 发布到 appCases（可走 /app/runs/start），WebUI 发布到 uiScripts（可走 /ui/run-cases）。
执行链路零改动，生成物一律先落草稿，不自动执行。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import one_liner
from ..auth import project_editor_scope, project_scope
from ..response import ok

router = APIRouter(prefix="/one-liner")


class PlanBody(BaseModel):
    sentence: str
    target: str = "app"
    limit: int = one_liner.MAX_CASES
    contextText: str = ""
    useContext: bool = False
    packageName: str = ""
    baseUrl: str = ""


class SaveBody(BaseModel):
    sentence: str = ""
    target: str = "app"
    contextUsed: bool = False
    packageName: str = ""
    baseUrl: str = ""
    cases: list[dict[str, Any]] = []


def _base_url(pid: str, supplied: str) -> str:
    """WebUI 未显式给地址时，复用项目已配置的被测环境，避免生成 BASE="" 的脚本。"""
    if str(supplied or "").strip():
        return str(supplied).strip()
    try:
        from ..environments import get_env

        return get_env(pid).base_url
    except Exception:  # noqa: BLE001 —— 环境台账不可用时保持空值，由脚本注释提示补全
        return ""


@router.get("/targets")
def list_targets(_: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(one_liner.targets())


@router.post("/plan")
def plan_cases(body: PlanBody, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """纯预览：不落库、不执行。"""
    try:
        result = one_liner.plan(
            sentence=body.sentence,
            target=body.target,
            limit=body.limit,
            context_text=body.contextText,
            use_context=body.useContext,
            package_name=body.packageName,
            base_url=_base_url(pid, body.baseUrl),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok(result)


@router.post("/drafts")
def save(body: SaveBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """保存勾选的用例为草稿；服务端按 IR 重新编译并重新扫描。"""
    try:
        result = one_liner.save_drafts(
            pid=pid, target=body.target, sentence=body.sentence, cases=body.cases,
            context_used=body.contextUsed, package_name=body.packageName,
            base_url=_base_url(pid, body.baseUrl),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok(result)


@router.get("/drafts")
def drafts(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(one_liner.list_drafts(pid))


@router.post("/drafts/{draft_id}/publish")
def publish(draft_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """人工确认：按端发布为正式资产；之后各端既有执行链路即可使用。"""
    try:
        result = one_liner.publish_draft(pid, draft_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok(result)


@router.delete("/drafts/{draft_id}")
def remove(draft_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    try:
        one_liner.delete_draft(pid, draft_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return ok({"deleted": draft_id})
