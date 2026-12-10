"""性能测试场景 / 压测项目 / 数据集的服务层。"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import HTTPException

from ..logic import now_label
from ..store import store
from . import models as m


# ---------------------------------------------------------------- 压测项目（场景的分组）
def list_projects(pid: str) -> list[dict[str, Any]]:
    return list(reversed(store.all(m.PROJECTS, pid)))


def create_project(pid: str, body: dict[str, Any]) -> dict[str, Any]:
    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "请填写压测项目名称")
    doc = {
        "id": m.next_id(m.PROJECTS, "PFP"),
        "projectId": pid,
        "name": name[:120],
        "description": str(body.get("description") or "")[:2000],
        "baseUrl": str(body.get("baseUrl") or "")[:400],
        "owner": str(body.get("owner") or "")[:80],
        "status": str(body.get("status") or "进行中")[:20],
        "createdAt": now_label(),
    }
    store.put(m.PROJECTS, doc["id"], doc)
    return doc


def remove_project(pid: str, project_id: str) -> None:
    existing = store.get(m.PROJECTS, project_id, pid)
    if not existing:
        raise HTTPException(404, "压测项目不存在")
    store.delete(m.PROJECTS, project_id)


# ---------------------------------------------------------------- 场景
def list_scenarios(pid: str) -> list[dict[str, Any]]:
    items = list(reversed(store.all(m.SCENARIOS, pid)))
    executions = store.all(m.EXECUTIONS, pid)
    latest: dict[str, dict[str, Any]] = {}
    for ex in executions:  # all() 按插入序，后写覆盖前写，得到每个场景最近一次执行
        latest[ex.get("scenarioId", "")] = ex
    for item in items:
        ex = latest.get(item["id"])
        item["stepCount"] = len(item.get("steps") or [])
        item["lastRun"] = (
            {
                "id": ex["id"],
                "status": ex.get("status"),
                "startedAt": ex.get("startedAt"),
                "verdict": (ex.get("sla") or {}).get("verdict"),
            }
            if ex
            else None
        )
    return items


def get_scenario(pid: str, scenario_id: str) -> dict[str, Any]:
    doc = store.get(m.SCENARIOS, scenario_id, pid)
    if not doc:
        raise HTTPException(404, "压测场景不存在")
    return doc


def create_scenario(pid: str, body: dict[str, Any]) -> dict[str, Any]:
    doc = m.normalize_scenario(pid, body)
    store.put(m.SCENARIOS, doc["id"], doc)
    return doc


def update_scenario(pid: str, scenario_id: str, body: dict[str, Any]) -> dict[str, Any]:
    existing = get_scenario(pid, scenario_id)
    doc = m.normalize_scenario(pid, body, existing=existing)
    store.put(m.SCENARIOS, doc["id"], doc)
    return doc


def _running_execution(pid: str, scenario_id: str) -> dict[str, Any] | None:
    for ex in store.all(m.EXECUTIONS, pid):
        if ex.get("scenarioId") == scenario_id and ex.get("status") == "运行中":
            return ex
    return None


def remove_scenario(pid: str, scenario_id: str) -> None:
    get_scenario(pid, scenario_id)
    if _running_execution(pid, scenario_id):
        raise HTTPException(409, "该场景正在执行中，请先停止")
    store.delete(m.SCENARIOS, scenario_id)


def duplicate_scenario(pid: str, scenario_id: str) -> dict[str, Any]:
    src = get_scenario(pid, scenario_id)
    doc = dict(src)
    doc.pop("lastRun", None)
    doc.pop("stepCount", None)
    doc["id"] = m.next_id(m.SCENARIOS, "PFS")
    doc["name"] = f"{src.get('name', '场景')}（副本）"[:120]
    doc["status"] = "草稿"
    doc["createdAt"] = now_label()
    doc["updatedAt"] = now_label()
    store.put(m.SCENARIOS, doc["id"], doc)
    return doc


# ---------------------------------------------------------------- 参数化数据集
def list_datasets(pid: str) -> list[dict[str, Any]]:
    return list(reversed(store.all(m.DATASETS, pid)))


def get_dataset(pid: str, dataset_id: str) -> dict[str, Any]:
    doc = store.get(m.DATASETS, dataset_id, pid)
    if not doc:
        raise HTTPException(404, "数据集不存在")
    return doc


def parse_csv(content: str, delimiter: str = ",", has_header: bool = True) -> tuple[list[str], list[dict[str, str]]]:
    """解析上传的 CSV：返回列名与行数据；空文件报错。"""
    reader = csv.reader(io.StringIO(content), delimiter=delimiter or ",")
    raw_rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not raw_rows:
        raise HTTPException(400, "CSV 内容为空")
    if has_header:
        columns = [cell.strip() or f"col{i + 1}" for i, cell in enumerate(raw_rows[0])]
        data_rows = raw_rows[1:]
    else:
        columns = [f"col{i + 1}" for i in range(len(raw_rows[0]))]
        data_rows = raw_rows
    rows = []
    for row in data_rows:
        rows.append({columns[i]: (row[i] if i < len(row) else "") for i in range(len(columns))})
    if not rows:
        raise HTTPException(400, "CSV 除表头外没有数据行")
    return columns, rows


def create_dataset(pid: str, body: dict[str, Any]) -> dict[str, Any]:
    content = str(body.get("content") or "")
    if not content.strip():
        raise HTTPException(400, "请上传 CSV 内容")
    delimiter = str(body.get("delimiter") or ",")[:2]
    has_header = bool(body.get("hasHeader", True))
    columns, rows = parse_csv(content, delimiter, has_header)
    doc = {
        "id": m.next_id(m.DATASETS, "PFD"),
        "projectId": pid,
        "name": str(body.get("name") or body.get("fileName") or "未命名数据集")[:120],
        "fileName": str(body.get("fileName") or "")[:200],
        "delimiter": delimiter,
        "hasHeader": has_header,
        "columns": columns,
        "rowCount": len(rows),
        "rows": rows,
        "createdAt": now_label(),
    }
    store.put(m.DATASETS, doc["id"], doc)
    return doc
