"""数据工厂（地基三）：模板化造数 + 数据分级 + run 级隔离 + TTL 回收。

三种产出形态（按落地风险从低到高）：
1. ``dataset``     参数化数据集：纯本地生成，不触碰任何外部系统；可导出 CSV、绑定接口用例执行；
2. ``env-instance`` 目标环境实例：按模板步骤真实调用接口造数，产出 manifest（造了什么、ID 是什么），
   打 runId 标签并带 TTL，到期按 manifest 反向清理，删不掉的进残留清单；
3. ``inline-fn``    变量函数：本期未实现（需要全平台字段级内联引用，另行设计）。

数据分级（对应 QA 文档 §4.6）：``factory`` 工厂构造 / ``masked`` 脱敏生产 / ``baseline`` 共享基线。
本期只允许 factory——脱敏生产数据导入依赖合规流程，直连业务 DB 造数有多租户凭证风险，均明确不做。
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from . import task_runner
from .logic import now_label
from .store import store

TEMPLATES = "dataTemplates"
DATASETS = "dataSets"

KINDS = ["dataset", "env-instance"]
GRADES = ["factory", "masked", "baseline"]


def _next_id(collection: str, prefix: str) -> str:
    numbers = []
    for item in store.all(collection):
        raw = str(item.get("id", ""))
        if raw.startswith(f"{prefix}-") and raw[len(prefix) + 1:].isdigit():
            numbers.append(int(raw[len(prefix) + 1:]))
    return f"{prefix}-{max(numbers) + 1 if numbers else 1}"


# ---------------------------------------------------------------- 模板
def list_templates(pid: str) -> list[dict[str, Any]]:
    return list(reversed(store.all(TEMPLATES, pid)))


def get_template(pid: str, template_id: str) -> dict[str, Any]:
    doc = store.get(TEMPLATES, template_id, pid)
    if not doc:
        raise HTTPException(404, f"造数模板不存在: {template_id}")
    return doc


def save_template(pid: str, body: dict[str, Any], template_id: str | None = None) -> dict[str, Any]:
    """新建/更新模板。校验形态、分级与步骤/字段结构。"""
    kind = body.get("kind", "dataset")
    if kind not in KINDS:
        raise HTTPException(400, f"模板形态必须是 {' / '.join(KINDS)}")
    grade = body.get("grade", "factory")
    if grade not in GRADES:
        raise HTTPException(400, f"数据分级必须是 {' / '.join(GRADES)}")
    if grade != "factory":
        raise HTTPException(400, "本期仅支持 factory 级数据：脱敏生产数据导入需走合规流程")
    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "模板名称不能为空")

    steps = body.get("steps") or []
    fields = body.get("fields") or []
    json_schema = body.get("jsonSchema") or {}
    if json_schema:
        json_schema = validate_json_schema(json_schema)
    if kind == "dataset" and not fields and not json_schema:
        raise HTTPException(400, "数据集模板至少需要一个字段，或提供 JSON Schema")
    if kind == "env-instance" and not steps:
        raise HTTPException(400, "环境实例模板至少需要一个造数步骤")
    for step in steps:
        if not str(step.get("path") or "").startswith("/"):
            raise HTTPException(400, f"步骤「{step.get('name', '')}」的接口路径必须以 / 开头")
        if str(step.get("method") or "POST").upper() not in ("GET", "POST", "PUT", "PATCH"):
            raise HTTPException(400, "造数步骤只允许 GET/POST/PUT/PATCH（DELETE 不用于造数）")

    doc: dict[str, Any] = {
        "id": template_id or _next_id(TEMPLATES, "DFTM"),
        "projectId": pid,
        "name": name,
        "description": str(body.get("description") or ""),
        "kind": kind,
        "grade": grade,
        "envId": str(body.get("envId") or ""),
        "count": max(1, min(1000, int(body.get("count") or 20))),
        "ttlHours": max(1, min(720, int(body.get("ttlHours") or 24))),
        "fields": fields,
        "jsonSchema": json_schema,
        # JSONB 不保留键顺序：单独记录 schema 属性顺序，导出列与行键按作者输入排列
        "schemaColumns": list((json_schema or {}).get("properties", {}).keys()),
        "steps": steps,
        "updatedAt": now_label(),
    }
    if template_id:
        existing = get_template(pid, template_id)
        doc["createdAt"] = existing.get("createdAt", now_label())
    else:
        doc["createdAt"] = now_label()
    store.put(TEMPLATES, doc["id"], doc)
    return doc


def delete_template(pid: str, template_id: str) -> None:
    get_template(pid, template_id)
    store.delete(TEMPLATES, template_id)

# ---------------------------------------------------------------- 数据集（形态一：纯本地，零外部风险）
def _field_value(field: dict[str, Any], seq: int, row: dict[str, Any],
                 project_id: str | None = None) -> Any:
    ftype = field.get("type", "const")
    if ftype == "seq":
        return seq
    if ftype == "name":
        raw: Any = f"{field.get('prefix') or '测试用户'}{seq:03d}"
    elif ftype == "phone":
        raw = f"139{seq:08d}"[-11:]
    elif ftype == "email":
        raw = f"user{seq:03d}@example.com"
    elif ftype == "uuid":
        raw = f"{seq:08d}-test-{seq * 7:06d}"
    elif ftype == "template":
        raw = str(field.get("value") or "")
    else:
        raw = field.get("value", "")
    # 字段值支持 ${函数名(参数)} 与 ${变量}：每行各自求值，同一表达式多次引用也各自求值
    if isinstance(raw, str) and ("${" in raw or "{{" in raw):
        from .data_tools import variable_resolver

        raw = variable_resolver.resolve(raw, {"seq": seq, **row}, project_id)
    return raw


def build_dataset_rows(fields: list[dict[str, Any]], count: int,
                       project_id: str | None = None,
                       errors: list[str] | None = None) -> list[dict[str, Any]]:
    """逐行生成；字段可引用本行已生成字段（行内关联一致）。

    变量解析失败只让当前行失败（记录进 errors），不阻断其余行。
    """
    from .data_tools.variable_resolver import VariableError

    rows: list[dict[str, Any]] = []
    for seq in range(1, count + 1):
        row: dict[str, Any] = {}
        failed = False
        for field in fields:
            try:
                row[str(field.get("name"))] = _field_value(field, seq, row, project_id)
            except VariableError as exc:
                failed = True
                if errors is not None:
                    errors.append(f"第 {seq} 行字段「{field.get('name')}」：{exc}")
                break
        if failed:
            continue
        rows.append(row)
    return rows


# ---------------------------------------------------------------- JSON Schema 造数（形态一增强）
SCHEMA_TYPES = {"string", "integer", "number", "boolean", "array", "object"}
MAX_SCHEMA_BYTES = 64 * 1024
MAX_SCHEMA_DEPTH = 4


def validate_json_schema(schema: Any) -> dict[str, Any]:
    """校验并归一化 JSON Schema（只支持生成所需的子集）。

    要求：type=object 且 properties 非空；子属性 type 必须属于支持集合；
    嵌套深度 ≤4、序列化体积 ≤64KB。不认识的约束（pattern/$ref 等）忽略而非报错。
    """
    import json as _json

    if not isinstance(schema, dict):
        raise HTTPException(400, "JSON Schema 必须是对象")
    if len(_json.dumps(schema, ensure_ascii=False).encode("utf-8")) > MAX_SCHEMA_BYTES:
        raise HTTPException(400, "JSON Schema 过大（≤64KB）")
    if schema.get("type") != "object":
        raise HTTPException(400, "JSON Schema 根节点 type 必须为 object")
    properties = schema.get("properties")
    if not isinstance(properties, dict) or not properties:
        raise HTTPException(400, "JSON Schema 至少需要一个 properties 字段")

    def check(spec: Any, path: str, depth: int) -> None:
        if not isinstance(spec, dict):
            raise HTTPException(400, f"{path} 的 schema 必须是对象")
        if depth > MAX_SCHEMA_DEPTH:
            raise HTTPException(400, f"{path} 嵌套过深（≤{MAX_SCHEMA_DEPTH} 层）")
        stype = spec.get("type")
        if stype is not None and stype not in SCHEMA_TYPES:
            raise HTTPException(400, f"{path} 的 type={stype} 不支持（支持 {'/'.join(sorted(SCHEMA_TYPES))}）")
        if stype == "object":
            for key, child in (spec.get("properties") or {}).items():
                check(child, f"{path}.{key}", depth + 1)
        elif stype == "array":
            items = spec.get("items")
            if isinstance(items, dict):
                check(items, f"{path}[]", depth + 1)

    for name, spec in properties.items():
        check(spec, str(name), 1)
    return schema


def _schema_value(spec: dict[str, Any], seq: int, name: str, depth: int = 0) -> Any:
    """按 JSON Schema 生成确定性值：同序号同输入永远得到同一行（可复现）。"""
    enum = spec.get("enum")
    if isinstance(enum, list) and enum:
        return enum[(seq - 1) % len(enum)]
    stype = spec.get("type", "string")
    if stype == "integer":
        low = int(spec.get("minimum", 1))
        high = int(spec.get("maximum", low + 999))
        span = max(1, high - low + 1)
        return low + (seq - 1) % span
    if stype == "number":
        low = float(spec.get("minimum", 1))
        return round(low + (seq - 1), 2)
    if stype == "boolean":
        return seq % 2 == 0
    if stype == "array":
        items = spec.get("items") if isinstance(spec.get("items"), dict) else {"type": "string"}
        length = max(1, min(int(spec.get("minItems", 1)) or 1, 3))
        return [_schema_value(items, seq * 10 + i, name, depth + 1) for i in range(length)]
    if stype == "object":
        return {
            key: _schema_value(child, seq, key, depth + 1)
            for key, child in (spec.get("properties") or {}).items()
        }
    fmt = spec.get("format", "")
    if fmt == "email":
        value = f"user{seq:03d}@example.com"
    elif fmt == "uuid":
        value = f"{seq:08d}-test-{seq * 7:06d}"
    elif fmt == "date":
        value = f"2026-01-{(seq - 1) % 28 + 1:02d}"
    elif fmt == "date-time":
        value = f"2026-01-{(seq - 1) % 28 + 1:02d}T10:{seq % 60:02d}:00+08:00"
    elif fmt == "uri":
        value = f"https://example.com/item/{seq}"
    else:
        value = f"{name}{seq:03d}"
    max_len = spec.get("maxLength")
    if isinstance(max_len, int) and max_len > 0:
        value = value[:max_len]
    min_len = spec.get("minLength")
    if isinstance(min_len, int) and len(value) < min_len:
        value = (value + "x" * min_len)[:min_len]
    return value


def build_rows_from_schema(schema: dict[str, Any], count: int) -> tuple[list[dict[str, Any]], list[str]]:
    properties = schema.get("properties") or {}
    rows = [
        {str(name): _schema_value(spec, seq, str(name)) for name, spec in properties.items()}
        for seq in range(1, count + 1)
    ]
    return rows, [str(name) for name in properties]


def create_dataset(
    pid: str,
    *,
    name: str,
    fields: list[dict[str, Any]],
    count: int,
    schema: dict[str, Any] | None = None,
    schema_columns: list[str] | None = None,
    row_errors: list[str] | None = None,
    template_id: str = "",
    run_id: str = "",
    task_id: str = "",
) -> dict[str, Any]:
    if schema:
        rows, columns = build_rows_from_schema(schema, count)
        if schema_columns:
            columns = [c for c in schema_columns if c in columns] + [c for c in columns if c not in schema_columns]
            rows = [{c: row.get(c) for c in columns} for row in rows]
    else:
        rows = build_dataset_rows(fields, count, project_id=pid, errors=row_errors)
        columns = [str(f.get("name")) for f in fields]
    doc: dict[str, Any] = {
        "id": _next_id(DATASETS, "DS"),
        "projectId": pid,
        "kind": "dataset",
        "name": name,
        "grade": "factory",
        "templateId": template_id,
        "runId": run_id,
        "taskId": task_id,
        "rowCount": len(rows),
        "columns": columns,
        "rows": rows,
        "createdAt": now_label(),
        "ttlAt": "",  # 本地数据集无外部副作用，不需要回收
    }
    store.put(DATASETS, doc["id"], doc)
    return doc


def list_datasets(pid: str, kind: str | None = None) -> list[dict[str, Any]]:
    items = list(reversed(store.all(DATASETS, pid)))
    if kind:
        items = [d for d in items if d.get("kind") == kind]
    return items


def get_dataset(pid: str, dataset_id: str) -> dict[str, Any]:
    doc = store.get(DATASETS, dataset_id, pid)
    if not doc:
        raise HTTPException(404, f"数据产出不存在: {dataset_id}")
    return doc


def dataset_csv(doc: dict[str, Any]) -> str:
    """导出 CSV：列取 columns，值做最小转义（含逗号/引号/换行时加引号）。"""
    columns = doc.get("columns") or []

    def cell(value: Any) -> str:
        text = "" if value is None else str(value)
        if any(ch in text for ch in [",", '"', "\n"]):
            return '"' + text.replace('"', '""') + '"'
        return text

    lines = [",".join(columns)]
    for row in doc.get("rows") or []:
        lines.append(",".join(cell(row.get(col)) for col in columns))
    return "\n".join(lines)


# ---------------------------------------------------------------- 环境实例（形态三：真实造数 + manifest + TTL）
def _http(method: str, url: str, body: Any, token: str, timeout: float = 10.0) -> tuple[int, str]:
    import httpx

    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.request(method.upper(), url, json=body, headers=headers)
            return resp.status_code, resp.text
    except httpx.HTTPError as exc:
        return -1, str(exc)


def create_instance_set(
    pid: str,
    *,
    name: str,
    manifest: list[dict[str, Any]],
    variables: dict[str, Any],
    template_id: str = "",
    run_id: str = "",
    task_id: str = "",
    ttl_hours: int = 24,
) -> dict[str, Any]:
    from datetime import datetime, timedelta

    doc: dict[str, Any] = {
        "id": _next_id(DATASETS, "DS"),
        "projectId": pid,
        "kind": "env-instance",
        "name": name,
        "grade": "factory",
        "templateId": template_id,
        "runId": run_id,
        "taskId": task_id,
        "rowCount": len(manifest),
        "columns": [],
        "rows": [variables],
        "manifest": manifest,  # [{step, method, resourceId, deletePath}]
        "residual": [],
        "reclaimed": False,
        "createdAt": now_label(),
        "ttlAt": (datetime.now() + timedelta(hours=ttl_hours)).strftime("%Y-%m-%d %H:%M:%S"),
    }
    store.put(DATASETS, doc["id"], doc)
    return doc


def plant(pid: str, template: dict[str, Any], env, count: int, report) -> dict[str, Any]:
    """按模板步骤真实造数（executor 主体）。每轮产生一组变量与 manifest 条目。"""
    from . import case_runner
    from .templating import json_path, substitute

    steps = template.get("steps") or []
    total_rounds = max(1, count)
    all_manifest: list[dict[str, Any]] = []
    last_vars: dict[str, Any] = {}
    for round_no in range(1, total_rounds + 1):
        variables: dict[str, Any] = {"seq": round_no}
        for index, step in enumerate(steps, start=1):
            method = str(step.get("method") or "POST").upper()
            path = str(substitute(step.get("path") or "", variables))
            body = substitute(step.get("body") or None, variables) if method != "GET" else None
            token = case_runner.TOKENS.for_path(path, env)
            status, text = _http(method, f"{env.base_url}{path}", body, token)
            if status < 200 or status >= 300:
                raise RuntimeError(f"第 {round_no} 轮步骤「{step.get('name') or index}」失败：HTTP {status} {text[:200]}")
            variables[f"step{index}_status"] = status
            for extract in step.get("extract") or []:
                try:
                    variables[str(extract["name"])] = json_path(text, str(extract["path"]))
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(f"步骤「{step.get('name') or index}」提取 {extract.get('name')} 失败：{exc}") from exc
            for save in step.get("save") or []:
                try:
                    resource_id = json_path(text, str(save["path"]))
                except Exception:  # noqa: BLE001
                    resource_id = ""
                all_manifest.append({
                    "round": round_no,
                    "step": str(step.get("name") or index),
                    "method": method,
                    "path": path,
                    "resourceId": resource_id,
                    "deletePath": str(substitute(save.get("deletePath") or "", variables)),
                })
            report(10 + int(80 * (round_no - 1 + index / max(1, len(steps))) / total_rounds),
                   f"第 {round_no}/{total_rounds} 轮 · {step.get('name') or index}")
        last_vars = variables
    doc = create_instance_set(
        pid,
        name=f"{template.get('name', '造数')} · {total_rounds} 轮",
        manifest=all_manifest,
        variables=last_vars,
        template_id=template["id"],
        run_id=template["id"],
        ttl_hours=int(template.get("ttlHours") or 24),
    )
    return doc


def reclaim(pid: str, dataset: dict[str, Any], env) -> dict[str, Any]:
    """按 manifest 反向清理；清理失败的进残留清单（对应质量债务思想）。"""
    from . import case_runner

    reclaimed = 0
    residual: list[dict[str, Any]] = []
    for item in dataset.get("manifest") or []:
        delete_path = item.get("deletePath") or ""
        if not delete_path:
            residual.append({**item, "reason": "模板未声明删除路径（deletePath），需人工清理"})
            continue
        token = case_runner.TOKENS.for_path(delete_path, env)
        status, text = _http("DELETE", f"{env.base_url}{delete_path}", None, token)
        if 200 <= status < 300 or status == 404:
            reclaimed += 1
        else:
            residual.append({**item, "reason": f"HTTP {status} {text[:120]}"})
    dataset["reclaimed"] = True
    dataset["residual"] = residual
    dataset["reclaimedAt"] = now_label()
    dataset["reclaimedCount"] = reclaimed
    store.put(DATASETS, dataset["id"], dataset)
    return {**dataset, "reclaimedCount": reclaimed}


# ---------------------------------------------------------------- AI 生成 DSL 草稿（两段式：先草稿，人确认再保存）
AI_FIELD_TYPES = {"name", "phone", "email", "seq", "uuid", "template", "const"}
AI_SYSTEM = """你是测试数据设计助手。根据用户描述生成造数模板草稿，只输出 JSON：
{"name": "模板名", "kind": "dataset", "fields": [{"name": "字段名", "type": "name|phone|email|seq|uuid|template|const", "value": "template 或 const 时必填"}], "count": 20}
要求：字段类型只能从给定枚举中选；需要行内一致的字段（如同一个人的姓名与邮箱）用 template 类型并引用 ${seq} 或其他字段名。"""


def ai_draft(prompt: str) -> dict[str, Any]:
    """调用模型生成模板草稿（不落库）。调用方负责处理 LLMUnavailable / LLMError。"""
    from .llm import chat_json

    raw = chat_json(AI_SYSTEM, prompt)
    conflicts: list[str] = []
    fields: list[dict[str, Any]] = []
    for item in raw.get("fields") or []:
        if not isinstance(item, dict):
            conflicts.append("字段条目结构非法，已剔除")
            continue
        name = str(item.get("name") or "").strip()
        ftype = str(item.get("type") or "")
        if not name:
            conflicts.append("字段缺少名称，已剔除")
            continue
        if ftype not in AI_FIELD_TYPES:
            conflicts.append(f"字段「{name}」类型 {ftype or '(空)'} 不在白名单，已剔除")
            continue
        field: dict[str, Any] = {"name": name, "type": ftype}
        if ftype in ("template", "const"):
            field["value"] = str(item.get("value") or "")
        fields.append(field)
    if not fields:
        raise ValueError("模型未产出可用的字段定义")

    kind = str(raw.get("kind") or "dataset")
    if kind not in KINDS:
        conflicts.append(f"模型输出的模板形态 {kind} 不支持，已回落 dataset")
        kind = "dataset"
    try:
        count = int(raw.get("count") or 20)
    except (TypeError, ValueError):
        count = 20
        conflicts.append("count 非数字，已回落 20")
    return {
        "name": str(raw.get("name") or "AI 造数模板")[:60],
        "kind": kind,
        "grade": "factory",
        "count": max(1, min(1000, count)),
        "fields": fields,
        "steps": [],
        "conflicts": conflicts,
    }


# ---------------------------------------------------------------- 任务执行器（复用地基一任务框架）
def run_executor(task: dict, report) -> str:
    from . import environments

    pid = task["projectId"]
    payload = task.get("payload") or {}
    template = get_template(pid, str(payload.get("templateId")))
    count = int(payload.get("count") or template.get("count") or 20)
    report(10, f"模板「{template['name']}」，目标 {count} 条")
    if template["kind"] == "dataset":
        row_errors: list[str] = []
        doc = create_dataset(
            pid, name=f"{template['name']} · {count} 行", fields=template.get("fields") or [],
            count=count, schema=template.get("jsonSchema") or None,
            schema_columns=template.get("schemaColumns") or None,
            template_id=template["id"], task_id=task["id"], row_errors=row_errors,
        )
        suffix = f"，{len(row_errors)} 行因变量解析失败被跳过" if row_errors else ""
        return f"已生成数据集 {doc['id']}（{doc['rowCount']} 行，零外部副作用{suffix}）"

    env = (environments.get_env_by_id(pid, template.get("envId") or "")
           or environments.get_env(pid))
    doc = plant(pid, template, env, count, report)
    doc["runId"] = task["id"]
    doc["taskId"] = task["id"]
    store.put(DATASETS, doc["id"], doc)
    return f"已造数 {doc['rowCount']} 项（实例集 {doc['id']}，TTL {doc['ttlAt']}）"


task_runner.register("data_factory_run", run_executor)


def reclaim_executor(task: dict, report) -> str:
    from . import environments

    pid = task["projectId"]
    dataset = get_dataset(pid, str((task.get("payload") or {}).get("datasetId")))
    if dataset.get("kind") != "env-instance":
        return "该数据产出无外部副作用，无需回收"
    if dataset.get("reclaimed"):
        return "已回收过，无需重复执行"
    template = store.get(TEMPLATES, dataset.get("templateId") or "", pid) or {}
    env = (environments.get_env_by_id(pid, template.get("envId") or "")
           or environments.get_env(pid))
    report(30, f"按 manifest 回收 {len(dataset.get('manifest') or [])} 项")
    result = reclaim(pid, dataset, env)
    residual = result.get("residual") or []
    if residual:
        return f"回收 {result['reclaimedCount']} 项，残留 {len(residual)} 项（已入残留清单）"
    return f"回收 {result['reclaimedCount']} 项，无残留"


task_runner.register("data_reclaim", reclaim_executor)
