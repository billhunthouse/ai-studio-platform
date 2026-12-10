"""数据工厂工具箱 API：工具目录、执行、历史、变量函数目录、自定义函数与 AI 造数。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..auth import get_current_user, project_editor_scope, project_scope
from ..data_tools import ai as df_ai
from ..data_tools import custom_functions, executor, history, registry, variable_resolver
from ..models import User
from ..response import ok

router = APIRouter(prefix="/data-tools")


class ExecuteBody(BaseModel):
    key: str
    params: dict[str, Any] = {}
    save: bool = False
    tags: list[str] = []


class BatchBody(BaseModel):
    key: str
    params: dict[str, Any] = {}
    count: int = 5
    save: bool = False
    tags: list[str] = []


class PrecheckBody(BaseModel):
    text: str


class FunctionBody(BaseModel):
    name: str
    category: str = "自定义"
    description: str = ""
    params: list[dict[str, Any]] = []
    script: str = ""
    enabled: bool = True


class ToggleBody(BaseModel):
    enabled: bool


class DebugBody(BaseModel):
    args: dict[str, Any] = {}


class AiCompileBody(BaseModel):
    sourceType: str = "text"
    content: str
    baseDsl: dict[str, Any] | None = None


class AiExecuteBody(BaseModel):
    dsl: dict[str, Any]
    count: int | None = None


class AiSaveBody(BaseModel):
    dsl: dict[str, Any]
    count: int | None = None
    name: str = ""


class AiRegisterBody(BaseModel):
    dsl: dict[str, Any]
    name: str
    description: str = ""


# ---------------------------------------------------------------- 目录与执行
@router.get("/catalog")
def catalog(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(registry.catalog())


@router.get("/variable-catalog")
def variable_catalog(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(registry.variable_catalog())


@router.post("/precheck")
def precheck(body: PrecheckBody, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok({"error": variable_resolver.precheck(body.text)})


@router.post("/execute")
def execute_tool(body: ExecuteBody, pid: str = Depends(project_editor_scope),
                 user: User = Depends(get_current_user)) -> dict[str, Any]:
    try:
        result = executor.execute(body.key, body.params)
    except executor.ToolError as exc:
        raise HTTPException(400, str(exc)) from exc
    if body.save:
        history.save(pid, body.key, body.params, result["value"], body.tags, user.name)
    return ok(result)


@router.post("/batch")
def batch_tool(body: BatchBody, pid: str = Depends(project_editor_scope),
               user: User = Depends(get_current_user)) -> dict[str, Any]:
    try:
        values = executor.batch(body.key, body.params, body.count)
    except executor.ToolError as exc:
        raise HTTPException(400, str(exc)) from exc
    if body.save:
        history.save(pid, body.key, body.params, values, body.tags, user.name)
    return ok({"values": values, "count": len(values)})


@router.get("/records")
def list_records(pid: str = Depends(project_scope), category: str = "", tool: str = "",
                 tag: str = "", q: str = "", limit: int = 100) -> dict[str, Any]:
    return ok(history.list_records(pid, category=category, tool=tool, tag=tag, query=q, limit=limit))


@router.get("/records/{record_id}")
def get_record(record_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = history.get_record(pid, record_id)
    if not doc:
        raise HTTPException(404, "记录不存在")
    return ok(doc)  # 详情返回原值（列表才掩码）


@router.delete("/records/{record_id}")
def remove_record(record_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    if not history.remove(pid, record_id):
        raise HTTPException(404, "记录不存在")
    return ok(None)


@router.get("/stats")
def stats(pid: str = Depends(project_scope)) -> dict[str, Any]:
    data = history.stats(pid)
    data["customFunctions"] = len(custom_functions.list_functions(pid))
    return ok(data)


# ---------------------------------------------------------------- 自定义函数
@router.get("/functions")
def list_functions(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(custom_functions.list_functions(pid))


@router.post("/functions")
def create_function(body: FunctionBody, pid: str = Depends(project_editor_scope),
                    user: User = Depends(get_current_user)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["createdBy"] = user.name
    return ok(custom_functions.create(pid, payload))


@router.put("/functions/{function_id}")
def update_function(function_id: str, body: FunctionBody,
                    pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(custom_functions.update(pid, function_id, body.model_dump()))


@router.post("/functions/{function_id}/toggle")
def toggle_function(function_id: str, body: ToggleBody,
                    pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(custom_functions.toggle(pid, function_id, body.enabled))


@router.delete("/functions/{function_id}")
def remove_function(function_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    custom_functions.remove(pid, function_id)
    return ok(None)


@router.post("/functions/{function_id}/debug")
def debug_function(function_id: str, body: DebugBody,
                   pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(custom_functions.debug(pid, function_id, body.args))


# ---------------------------------------------------------------- AI 造数
@router.post("/ai/compile")
def ai_compile(body: AiCompileBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(df_ai.compile_dsl(pid, body.sourceType, body.content, body.baseDsl))


@router.post("/ai/execute")
def ai_execute(body: AiExecuteBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    rows, columns = df_ai.execute_dsl(body.dsl, body.count)
    return ok({"rows": rows, "columns": columns, "count": len(rows)})


@router.post("/ai/save-as-dataset")
def ai_save_dataset(body: AiSaveBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    rows, columns = df_ai.execute_dsl(body.dsl, body.count)
    return ok(df_ai.save_as_dataset(pid, rows, columns, body.name))


@router.post("/ai/save-as-perf-dataset")
def ai_save_perf_dataset(body: AiSaveBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    rows, columns = df_ai.execute_dsl(body.dsl, body.count)
    return ok(df_ai.save_as_perf_dataset(pid, rows, columns, body.name))


@router.post("/ai/export-csv")
def ai_export_csv(body: AiSaveBody, pid: str = Depends(project_editor_scope)) -> PlainTextResponse:
    rows, columns = df_ai.execute_dsl(body.dsl, body.count)
    csv_text = df_ai.export_csv(rows, columns)
    return PlainTextResponse(csv_text, media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="ai-dataset.csv"'})


@router.post("/ai/register-function")
def ai_register_function(body: AiRegisterBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(custom_functions.create_from_dsl(pid, body.name, body.dsl, body.description))
