"""最小 POC：需求 → 接口关联 → 用例 → pytest 脚本 → 执行 → 报告。

不引入新 Agent，全部使用确定性步骤与现有执行器；用于验证“需求-用例-脚本-结果”闭环。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import api_case_script, api_report, case_evidence, environments
from .case_runner import run_case as run_api_case
from .logic import now_label, uid
from .models import Requirement, User
from .store import store
from .trace_models import TraceApi, TraceAuditLog, TraceRelation


def _find_api(db: Session, pid: str, method: str, path: str) -> TraceApi:
    row = db.scalar(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.method == method, TraceApi.path == path))
    if not row:
        raise ValueError(f"接口未在追溯资产中登记：{method} {path}；请先执行代码扫描或接口同步")
    return row


def _ensure_relation(db: Session, pid: str, requirement: Requirement, api: TraceApi) -> TraceRelation:
    row = db.scalar(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.src_type == "requirement",
        TraceRelation.src_id == requirement.id, TraceRelation.rel_type == "TRIGGERS",
        TraceRelation.dst_type == "api", TraceRelation.dst_id == api.id))
    if row:
        return row
    row = TraceRelation(
        project_id=pid, src_type="requirement", src_id=requirement.id, rel_type="TRIGGERS",
        dst_type="api", dst_id=api.id, source="HUMAN", status="confirmed",
        note="最小 POC 自动关联")
    db.add(row)
    return row


def _default_assertions() -> list[dict[str, str]]:
    return [
        {"type": "状态码", "expression": "", "expected": "200"},
        {"type": "JSONPath", "expression": "$.code", "expected": "0"},
    ]


def run(db: Session, pid: str, user: User, body: Any) -> dict[str, Any]:
    method = str(body.method).upper()
    path = str(body.path).strip()
    if path.startswith("http"):
        raise ValueError("path 只填写接口路径，不要带 http(s)://")
    api = _find_api(db, pid, method, path)

    requirement = Requirement(
        id=uid("REQ-POC"), project_id=pid, kind="main",
        title=body.requirementTitle.strip(), priority=body.priority,
        status="已解析", owner_name=user.name, description=body.requirementDescription or "",
        doc_name="POC", points=[], generations=[],
    )
    db.add(requirement)
    db.flush()
    relation = _ensure_relation(db, pid, requirement, api)
    db.commit()
    db.refresh(requirement)

    assertions = body.assertions or _default_assertions()
    case = {
        "id": uid("TC-POC"), "projectId": pid,
        "title": f"{requirement.title} · {method} {path} 契约验证",
        "module": api.service or "POC", "type": "正向", "priority": body.priority,
        "status": "待评审", "version": "v1", "precondition": "环境与凭据可用",
        "steps": [f"调用 {method} {path}", "校验状态码与业务码"],
        "expected": "HTTP 200 且业务码 code=0",
        "source": "最小 POC", "owner": user.name, "updatedAt": now_label(),
        "caseType": "api", "relatedApi": f"{method} {path}",
        "requirementId": requirement.id, "relatedRequirementIds": [requirement.id],
        "relatedRequirementTitles": [requirement.title],
        "designMethod": "契约驱动", "assertions": assertions,
    }
    if body.requestQuery:
        case["requestQuery"] = body.requestQuery.lstrip("?")
    if body.requestBody is not None:
        case["requestBody"] = body.requestBody
    script = api_case_script.to_pytest(case)
    script_error = ""
    if not script:
        script_error = "该接口无法生成独立 pytest 脚本（relatedApi 无法解析）"
    else:
        try:
            compile(script, f"<poc:{case['id']}>", "exec")
        except SyntaxError as exc:
            script_error = f"脚本语法检查失败：{exc}"
    case["script"] = script
    case["scriptSha256"] = hashlib.sha256(script.encode()).hexdigest() if script else ""
    case["scriptError"] = script_error
    store.put("testCases", case["id"], case)

    env = environments.get_env(pid)
    outcome = run_api_case(case, schema_lookup=None, force=False, env=env, project_id=pid)
    case["lastRun"] = case_evidence.last_run(outcome)
    if outcome.get("verdict") in api_report.PASS_VERDICTS:
        case["status"] = "通过"
    store.put("testCases", case["id"], case)

    report = api_report.create_report(
        pid, name=f"最小 POC · {requirement.title}", trigger="case", operator=user.name,
        environment={"baseUrl": env.base_url},
        filter_spec={"poc": True, "requirementId": requirement.id, "api": f"{method} {path}"},
        results=[api_report.build_result(case, outcome)])

    db.add(TraceAuditLog(
        project_id=pid, actor_id=user.id, actor_name=user.name, action="poc.run",
        entity_type=None, entity_id=case["id"],
        after_data={"requirementId": requirement.id, "apiId": api.id, "verdict": outcome.get("verdict"),
                    "reportId": report["id"]},
        reason="最小需求 POC 验证"))
    db.commit()

    return {
        "requirement": {"id": requirement.id, "title": requirement.title, "status": requirement.status},
        "api": {"id": api.id, "method": api.method, "path": api.path, "service": api.service},
        "relation": {"id": str(relation.id), "type": relation.rel_type, "status": relation.status},
        "case": {key: case.get(key) for key in
                 ("id", "title", "status", "requirementId", "relatedApi", "assertions", "scriptSha256")},
        "script": {"sha256": case.get("scriptSha256", ""), "syntaxOk": not script_error,
                   "error": script_error, "lines": script.count("\n") + 1 if script else 0,
                   "content": script},
        "run": {"verdict": outcome.get("verdict"), "detail": outcome.get("detail"),
                "http": (outcome.get("actual") or {}).get("http"),
                "elapsedMs": outcome.get("elapsedMs"),
                "assertions": outcome.get("assertionResults") or [],
                "traceId": outcome.get("traceId", "")},
        "reportId": report["id"],
        "environment": {"baseUrl": env.base_url},
    }
