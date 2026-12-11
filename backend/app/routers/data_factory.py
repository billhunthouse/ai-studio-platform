"""数据工厂 API（地基三）：环境台账 / 造数模板 / 数据产出。

全部业务逻辑在 app.data_factory 与 app.environments（service 层），本文件只做参数校验与路由。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import data_factory, environments, task_runner, tasks as task_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..llm import LLMError, LLMUnavailable
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter()


class TemplateBody(BaseModel):
    name: str
    kind: str = "dataset"
    grade: str = "factory"
    description: str = ""
    envId: str = ""
    count: int = 20
    ttlHours: int = 24
    fields: list[dict[str, Any]] = Field(default_factory=list)
    jsonSchema: dict[str, Any] = Field(default_factory=dict)
    steps: list[dict[str, Any]] = Field(default_factory=list)


class RunBody(BaseModel):
    count: int | None = None


class AiDraftBody(BaseModel):
    prompt: str


class EnvBody(BaseModel):
    envId: str | None = None
    name: str
    baseUrl: str
    purpose: str = ""
    owner: str = ""
    baselineVersion: str = ""
    adminUser: str | None = None
    adminPass: str | None = None
    cPhone: str | None = None
    cSms: str | None = None
    dbUrl: str | None = None
    redisUrl: str | None = None
    mqType: str | None = None
    mqUrl: str | None = None
    mqUser: str | None = None
    mqPass: str | None = None


# ---------------- 环境台账 ----------------
@router.get("/environments")
def list_environments(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(environments.list_envs(pid))


@router.post("/environments")
def save_environment(
    body: EnvBody,
    pid: str = Depends(project_editor_scope),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    if not body.baseUrl.startswith(("http://", "https://")):
        raise HTTPException(400, "环境地址必须以 http:// 或 https:// 开头")
    credentials = None
    if any(v is not None for v in (
        body.adminUser, body.adminPass, body.cPhone, body.cSms, body.dbUrl,
        body.redisUrl, body.mqType, body.mqUrl, body.mqUser, body.mqPass,
    )):
        credentials = {
            "adminUser": body.adminUser or "",
            "adminPass": body.adminPass or "",
            "cPhone": body.cPhone or "",
            "cSms": body.cSms or "",
            "dbUrl": body.dbUrl or "",
            "redisUrl": body.redisUrl or "",
            "mqType": body.mqType or "",
            "mqUrl": body.mqUrl or "",
            "mqUser": body.mqUser or "",
            "mqPass": body.mqPass or "",
        }
    return ok(environments.save_env_doc(
        pid, name=body.name, base_url=body.baseUrl, env_id=body.envId,
        purpose=body.purpose, owner=body.owner, baseline_version=body.baselineVersion,
        credentials=credentials,
    ))


@router.delete("/environments/{env_id}")
def delete_environment(env_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    environments.delete_env(pid, env_id)
    return ok(None)


# ---------------- 造数模板 ----------------
@router.get("/data-templates")
def list_templates(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(data_factory.list_templates(pid))


@router.post("/data-templates")
def create_template(body: TemplateBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(data_factory.save_template(pid, body.model_dump()))


@router.put("/data-templates/{template_id}")
def update_template(template_id: str, body: TemplateBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(data_factory.save_template(pid, body.model_dump(), template_id=template_id))


@router.delete("/data-templates/{template_id}")
def remove_template(template_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    data_factory.delete_template(pid, template_id)
    return ok(None)


@router.post("/data-templates/ai-draft")
def ai_draft(body: AiDraftBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """AI 生成造数 DSL 草稿（两段式第一阶段）：只返回草稿，不落库，人工编辑确认后才保存。"""
    if not body.prompt.strip():
        raise HTTPException(400, "请描述要造的数据")
    try:
        draft = data_factory.ai_draft(body.prompt.strip())
    except LLMUnavailable as exc:
        raise HTTPException(503, f"AI 造数草稿不可用：{exc}。可手工填写模板。") from exc
    except LLMError as exc:
        raise HTTPException(502, f"AI 造数草稿生成失败：{exc}。可手工填写模板。") from exc
    except ValueError as exc:
        raise HTTPException(502, f"AI 草稿不可用：{exc}") from exc
    return ok(draft)


@router.post("/data-templates/{template_id}/run")
def run_template(
    template_id: str,
    body: RunBody,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """派发造数任务（复用真实任务框架，进度在任务悬浮窗可见）。"""
    template = data_factory.get_template(pid, template_id)
    count = body.count or template.get("count") or 20
    task = task_runner.dispatch(
        pid, f"造数 · {template['name']}", "造数", user.name,
        kind="data_factory_run", payload={"templateId": template_id, "count": count},
    )
    return ok(task)


# ---------------- 数据产出 ----------------
@router.get("/data-sets")
def list_datasets(kind: str | None = None, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(data_factory.list_datasets(pid, kind))


@router.get("/data-sets/{dataset_id}")
def get_dataset(dataset_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(data_factory.get_dataset(pid, dataset_id))


@router.get("/data-sets/{dataset_id}/export.csv")
def export_dataset(dataset_id: str, pid: str = Depends(project_scope)) -> StreamingResponse:
    doc = data_factory.get_dataset(pid, dataset_id)
    if doc.get("kind") != "dataset":
        raise HTTPException(400, "只有参数化数据集支持 CSV 导出")
    text = data_factory.dataset_csv(doc)
    buffer = io.StringIO()
    buffer.write(text)
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="dataset-{dataset_id}.csv"'},
    )


@router.post("/data-sets/{dataset_id}/reclaim")
def reclaim_dataset(
    dataset_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    doc = data_factory.get_dataset(pid, dataset_id)
    if doc.get("kind") != "env-instance":
        raise HTTPException(400, "只有环境实例需要回收")
    if doc.get("reclaimed"):
        raise HTTPException(409, "该数据产出已回收")
    task = task_runner.dispatch(
        pid, f"数据回收 · {doc['name']}", "造数", user.name,
        kind="data_reclaim", payload={"datasetId": dataset_id},
    )
    return ok(task)


@router.post("/api-defs/{api_id}/default-dataset")
def bind_default_dataset(api_id: str, body: dict[str, Any], pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """把参数化数据集设为某个接口用例的默认数据集（为空则解除绑定）。"""
    api = store.get("apiDefs", api_id, pid)
    if not api:
        raise HTTPException(404, f"接口不存在: {api_id}")
    dataset_id = str(body.get("datasetId") or "")
    if dataset_id:
        data_factory.get_dataset(pid, dataset_id)  # 校验存在且属于本项目
    api["defaultDatasetId"] = dataset_id
    store.put("apiDefs", api_id, api)
    return ok(api)


# ---------------- 任务重放注册 ----------------
def _rerun_factory(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    return task_runner.dispatch(
        pid, src.get("name") or "造数", src.get("type") or "造数", user_name,
        kind="data_factory_run", payload=payload,
    )


def _rerun_reclaim(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    return task_runner.dispatch(
        pid, src.get("name") or "数据回收", src.get("type") or "造数", user_name,
        kind="data_reclaim", payload=payload,
    )


task_service.register_rerunnable("data_factory_run", _rerun_factory)
task_service.register_rerunnable("data_reclaim", _rerun_reclaim)