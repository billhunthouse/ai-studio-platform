"""性能测试数据模型：JSONB 集合 + 场景结构规范化与校验。

遵循项目惯例（与 data_factory 一致）：域数据走 ``store`` 集合，核心关系表才进 models.py。
集合约定以 ``perf`` 为前缀，所有文档都带 ``projectId`` 以支持项目隔离。
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import HTTPException

from ..logic import now_label
from ..store import store

PROJECTS = "perfProjects"
SCENARIOS = "perfScenarios"
DATASETS = "perfDatasets"
EXECUTIONS = "perfExecutions"
ANALYSES = "perfAnalyses"

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
BODY_TYPES = ("none", "json", "form", "text")
STATUSES = ("草稿", "就绪", "已归档")

# 执行能力上限（可由环境变量覆盖，便于按部署机器调整）
MAX_VUS = int(os.getenv("PERF_MAX_VUS", "2000"))
MAX_DURATION_SECONDS = int(os.getenv("PERF_MAX_DURATION_SECONDS", "7200"))
MAX_STEPS = int(os.getenv("PERF_MAX_STEPS", "100"))
# SLA 判定所需的最小样本数，低于此值结论为「证据不足」
MIN_SAMPLES_FOR_VERDICT = int(os.getenv("PERF_MIN_SAMPLES", "50"))

DEFAULT_THREAD = {"vus": 10, "rampUpSeconds": 5, "durationSeconds": 60, "loops": 0}
DEFAULT_SLA = {"p95Ms": 500, "errorRatePercent": 1.0, "minTps": 0}


def next_id(collection: str, prefix: str) -> str:
    numbers = []
    for item in store.all(collection):
        raw = str(item.get("id", ""))
        if raw.startswith(f"{prefix}-") and raw[len(prefix) + 1:].isdigit():
            numbers.append(int(raw[len(prefix) + 1:]))
    return f"{prefix}-{max(numbers) + 1 if numbers else 1}"


def _text(value: Any, limit: int = 2000) -> str:
    return str(value or "")[:limit]


def _int(value: Any, default: int, low: int = 0, high: int = 10**9) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(low, min(high, parsed))


def _pairs(raw: Any) -> list[dict[str, str]]:
    """键值对数组规范化：丢弃空名项，保留顺序。"""
    out: list[dict[str, str]] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"), 200)
        if not name:
            continue
        out.append({"name": name, "value": _text(item.get("value"), 8000)})
    return out


def normalize_step(raw: dict[str, Any], index: int) -> dict[str, Any]:
    method = str(raw.get("method") or "GET").upper()
    if method not in METHODS:
        raise HTTPException(400, f"第 {index + 1} 个步骤的请求方法不支持：{method}")
    body_type = str(raw.get("bodyType") or "none")
    if body_type not in BODY_TYPES:
        body_type = "none"
    extractors = []
    for ex in raw.get("extractors") or []:
        if not isinstance(ex, dict):
            continue
        ex_type = str(ex.get("type") or "jsonpath")
        if ex_type not in ("jsonpath", "regex", "header"):
            continue
        name = _text(ex.get("name"), 80)
        expr = _text(ex.get("expr"), 400)
        if not name or not expr:
            continue
        extractors.append({
            "name": name,
            "type": ex_type,
            "expr": expr,
            "index": _int(ex.get("index"), 0, 0, 999),
            "defaultValue": _text(ex.get("defaultValue"), 400),
            "required": bool(ex.get("required")),
        })
    assertions = []
    for asrt in raw.get("assertions") or []:
        if not isinstance(asrt, dict):
            continue
        asrt_type = str(asrt.get("type") or "status")
        if asrt_type not in ("status", "rt", "contains", "notContains", "jsonEquals"):
            continue
        assertions.append({
            "type": asrt_type,
            "target": _text(asrt.get("target"), 400),
            "expected": _text(asrt.get("expected"), 8000),
        })
    return {
        "id": _text(raw.get("id"), 60) or f"s{index + 1}",
        "name": _text(raw.get("name"), 120) or f"步骤 {index + 1}",
        "method": method,
        "url": _text(raw.get("url"), 4000),
        "headers": _pairs(raw.get("headers")),
        "params": _pairs(raw.get("params")),
        "bodyType": body_type,
        "body": _text(raw.get("body"), 200000),
        "thinkTime": _int(raw.get("thinkTime"), 0, 0, 60),
        "extractors": extractors,
        "assertions": assertions,
    }


def normalize_thread(raw: Any) -> dict[str, int]:
    data = raw if isinstance(raw, dict) else {}
    thread = {
        "vus": _int(data.get("vus"), DEFAULT_THREAD["vus"], 1, MAX_VUS),
        "rampUpSeconds": _int(data.get("rampUpSeconds"), DEFAULT_THREAD["rampUpSeconds"], 0, MAX_DURATION_SECONDS),
        "durationSeconds": _int(data.get("durationSeconds"), DEFAULT_THREAD["durationSeconds"], 0, MAX_DURATION_SECONDS),
        "loops": _int(data.get("loops"), 0, 0, 10**7),
    }
    if thread["durationSeconds"] == 0 and thread["loops"] == 0:
        thread["durationSeconds"] = DEFAULT_THREAD["durationSeconds"]
    return thread


def normalize_sla(raw: Any) -> dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    return {
        "p95Ms": _int(data.get("p95Ms"), DEFAULT_SLA["p95Ms"], 1, 600000),
        "errorRatePercent": float(data.get("errorRatePercent") or DEFAULT_SLA["errorRatePercent"]),
        "minTps": float(data.get("minTps") or DEFAULT_SLA["minTps"]),
    }


def normalize_scenario(pid: str, raw: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """把前端提交的场景规范化；校验失败抛 HTTPException(400)。"""
    base = dict(existing or {})
    steps_raw = raw.get("steps")
    if steps_raw is None:
        steps = base.get("steps", [])
    else:
        if not isinstance(steps_raw, list):
            raise HTTPException(400, "steps 必须是数组")
        steps = [normalize_step(s, i) for i, s in enumerate(steps_raw) if isinstance(s, dict)]
    if len(steps) > MAX_STEPS:
        raise HTTPException(400, f"单个场景最多 {MAX_STEPS} 个步骤")

    thread = normalize_thread(raw.get("thread") if "thread" in raw else base.get("thread"))
    if thread["rampUpSeconds"] > thread["durationSeconds"] and thread["durationSeconds"] > 0:
        raise HTTPException(400, "ramp-up 时长不能超过持续时长")

    status = str(raw.get("status") or base.get("status") or "草稿")
    if status not in STATUSES:
        status = "草稿"

    doc = {
        "id": base.get("id") or next_id(SCENARIOS, "PFS"),
        "projectId": pid,
        "name": _text(raw.get("name") if "name" in raw else base.get("name"), 120).strip(),
        "description": _text(raw.get("description") if "description" in raw else base.get("description"), 2000),
        "status": status,
        "projectRef": _text(raw.get("projectRef") if "projectRef" in raw else base.get("projectRef"), 80),
        "thread": thread,
        "variables": _pairs(raw.get("variables") if "variables" in raw else base.get("variables")),
        "steps": steps,
        "datasetId": _text(raw.get("datasetId") if "datasetId" in raw else base.get("datasetId"), 60),
        "sla": normalize_sla(raw.get("sla") if "sla" in raw else base.get("sla")),
        "createdAt": base.get("createdAt") or now_label(),
        "updatedAt": now_label(),
    }
    if not doc["name"]:
        raise HTTPException(400, "请填写场景名称")
    return doc
