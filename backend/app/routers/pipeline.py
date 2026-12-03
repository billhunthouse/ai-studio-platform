"""导入流水线 API：一键 DAG（克隆→探测→挖掘需求→生成用例→评估需求）。

- POST /pipelines                创建并启动流水线（后台任务）
- GET  /pipelines                项目流水线列表
- GET  /pipelines/{id}           单条流水线详情（含节点状态）
- POST /pipelines/{id}/resume    从失败节点重跑（resumeFrom 指定起点）
- POST /pipelines/{id}/skip      跳过某节点（标记 skipped）
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import pipeline, task_runner
from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok

router = APIRouter()


class PipelineCreate(BaseModel):
    repoUrl: str
    repoName: str
    branch: str = "main"
    role: str = "other"
    system: str = ""
    enabled: list[str] | None = None  # 要启用的节点 key；空 = 全部


class PipelineResume(BaseModel):
    resumeFrom: str | None = None  # 从该节点开始重跑；空 = 从第一个失败节点开始


class PipelineSkip(BaseModel):
    node: str


@router.post("/pipelines")
def create_pipeline(
    body: PipelineCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    doc = pipeline.create_pipeline(
        pid,
        repo_url=body.repoUrl,
        repo_name=body.repoName,
        branch=body.branch,
        actor=user.name,
        role=body.role,
        system=body.system,
        enabled=body.enabled,
    )
    task = task_runner.dispatch(
        pid,
        f"导入流水线 · {body.repoName}",
        "导入",
        user.name,
        kind="import_pipeline",
        payload={"pipelineId": doc["id"]},
    )
    return ok({"pipeline": doc, "task": task})


@router.get("/pipelines")
def list_pipelines(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(pipeline.list_pipelines(pid))


@router.get("/pipelines/{pipeline_id}")
def get_pipeline(pipeline_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = pipeline.get_pipeline(pipeline_id, pid)
    if not doc:
        raise HTTPException(404, "流水线不存在")
    return ok(doc)


@router.post("/pipelines/{pipeline_id}/resume")
def resume_pipeline(
    pipeline_id: str,
    body: PipelineResume,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    doc = pipeline.get_pipeline(pipeline_id, pid)
    if not doc:
        raise HTTPException(404, "流水线不存在")

    resume_from = body.resumeFrom
    if not resume_from:
        # 默认从第一个 failed/pending 节点开始
        for key in pipeline.NODE_KEYS:
            node = doc["nodes"][key]
            if node.get("status") in ("failed", "pending"):
                resume_from = key
                break
    if not resume_from:
        raise HTTPException(400, "流水线已全部完成，无需重跑")
    if resume_from not in pipeline.NODE_KEYS:
        raise HTTPException(400, f"未知节点：{resume_from}")

    # 把 resumeFrom 之前的 skipped/pending 节点重置为 skipped，避免重复执行
    start = pipeline.NODE_KEYS.index(resume_from)
    for key in pipeline.NODE_KEYS[:start]:
        if doc["nodes"][key].get("status") in ("pending", "failed"):
            doc["nodes"][key]["status"] = "skipped"
    for key in pipeline.NODE_KEYS[start:]:
        if doc["nodes"][key].get("status") == "failed":
            doc["nodes"][key]["status"] = "pending"
            doc["nodes"][key]["error"] = ""
    from ..store import store
    store.put(pipeline.PIPELINE_COLLECTION, pipeline_id, doc)

    task = task_runner.dispatch(
        pid,
        f"重跑流水线 · {doc.get('repoName', '')}",
        "导入",
        user.name,
        kind="import_pipeline",
        payload={"pipelineId": pipeline_id, "resumeFrom": resume_from},
    )
    return ok({"pipeline": doc, "task": task, "resumeFrom": resume_from})


@router.post("/pipelines/{pipeline_id}/skip")
def skip_node(
    pipeline_id: str,
    body: PipelineSkip,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    doc = pipeline.get_pipeline(pipeline_id, pid)
    if not doc:
        raise HTTPException(404, "流水线不存在")
    if body.node not in pipeline.NODE_KEYS:
        raise HTTPException(400, f"未知节点：{body.node}")
    if doc.get("status") == "running":
        raise HTTPException(409, "流水线执行中，不能跳过节点")
    doc["nodes"][body.node]["status"] = "skipped"
    from ..store import store
    store.put(pipeline.PIPELINE_COLLECTION, pipeline_id, doc)
    return ok(doc)
