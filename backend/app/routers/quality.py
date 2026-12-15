"""Built-in quality workflows and the read-only CI quality gate."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from jsonschema import ValidationError as SchemaError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..auth import (
    ROLE_ADMIN, ROLE_DEVELOPER, ROLE_REVIEWER, get_current_user, get_user_or_apikey,
    project_editor_scope, project_reviewer_scope, project_role, project_scope,
)
from .. import tasks as task_service
from ..db import get_db
from ..models import Document, Project, ProjectMember, Requirement, User
from ..defect_service import OPEN_STATUSES, stats as defect_stats
from ..store import store
from ..quality import advisory
from ..quality.engine import AGENTS, CATALOG, CATALOG_DIGESTS, OUTPUT, OUTPUT_VALIDATOR, execute
from ..quality.imports import junit_quality_input, performance_summary
from ..response import ok

router = APIRouter(prefix="/quality", tags=["quality"])
quality_gate_router = APIRouter(tags=["quality-gate"])
READ = Annotated[str, Depends(project_scope)]
EDIT = Annotated[str, Depends(project_editor_scope)]
REVIEW = Annotated[str, Depends(project_reviewer_scope)]
Actor = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Key = Annotated[str, StringConstraints(min_length=1, max_length=80)]
EVIDENCE = "qualityEvidence"
RUNS = "qualityRuns"
TARGETS = "qualityTargets"
# 职责分离（Q-11）：这些任务的结论会直接决定发布，执行人不得自审；管理员自审必须留痕为 override
HIGH_RISK_SKILLS = frozenset({"release-readiness-check", "quality-report-generation", "defect-risk-analysis"})
# 敏感信息提示（Q-14）：只报告命中的类别，绝不回显命中的内容本身
SENSITIVE_PATTERNS = {
    "私钥": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    "云访问密钥": re.compile(r"(?<![A-Za-z0-9])(?:AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16})"),
    "代码仓库令牌": re.compile(r"(?<![A-Za-z0-9])(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{50,}|glpat-[A-Za-z0-9_\-]{20,})"),
    "模型服务密钥": re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{32,}"),
    "会话令牌": re.compile(r"[?&; ](?:token|access_token|sessionid|sig)=[A-Za-z0-9._\-]{16,}", re.IGNORECASE),
    "Bearer 凭据": re.compile(r"bearer\s+[A-Za-z0-9._\-]{20,}", re.IGNORECASE),
    "数据库连接串": re.compile(r"[a-z][a-z0-9+.\-]*://[^\s:/@]+:[^\s:/@]+@[^\s/]+", re.IGNORECASE),
}


def sensitive_hints(body: str) -> list[str]:
    return [label for label, pattern in SENSITIVE_PATTERNS.items() if pattern.search(body)]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
KINDS = {
    "requirement": "需求", "design": "产品设计", "architecture": "架构",
    "api": "API 契约", "execution": "执行记录", "ai": "AI 样本",
    "security": "安全报告", "performance": "性能报告", "defect": "缺陷记录", "other": "其他证据",
}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Payload):
    kind: Literal["requirement", "design", "architecture", "api", "execution",
                  "ai", "security", "performance", "defect", "other"]
    title: Label
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]


class Target(Payload):
    appUrl: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]

    @field_validator("appUrl")
    @classmethod
    def address(cls, value):
        if value:
            url = urlsplit(value)
            if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
                raise ValueError("输入不含凭据的 HTTP(S) 应用地址")
            _ = url.port
            from ..net_policy import ensure_target_allowed
            ensure_target_allowed(value)
        return value


class Run(Payload):
    skill: Label
    input: dict[str, Any]
    evidenceIds: list[Key] = Field(default_factory=list, max_length=30)
    upstreamIds: list[Key] = Field(default_factory=list, max_length=30)
    useModel: bool = False
    executionRunIds: list[Key] = Field(default_factory=list, max_length=20)

    @field_validator("evidenceIds", "upstreamIds")
    @classmethod
    def unique_links(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("关联编号不能重复")
        return values


class ReviewDecision(Payload):
    decision: Literal["approved", "rejected"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


def now() -> str:
    return datetime.now(UTC).isoformat()


def scoped_document(db, collection, key, pid, *, lock=False):
    query = select(Document).where(
        Document.collection == collection, Document.doc_id == key,
        Document.data["projectId"].as_string() == pid,
    )
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "项目内未找到该记录")
    return row


def scoped_list(db, collection, pid):
    return db.scalars(select(Document.data).where(
        Document.collection == collection, Document.data["projectId"].as_string() == pid,
    ).order_by(Document.created_at.desc(), Document.doc_id.desc())).all()


def append_document(db, collection, data):
    last = db.scalar(select(func.max(Document.seq)).where(Document.collection == collection)) or 0
    db.add(Document(collection=collection, doc_id=data["id"], seq=last + 1, data=data))


def run_summary(item):
    fields = ("id", "skill", "version", "agent", "review", "createdAt", "createdBy")
    return {**{field: item[field] for field in fields},
            "status": item["result"]["status"], "summary": item["result"]["summary"]}


@router.get("/catalog")
def catalog(pid: READ):
    return ok({"agents": AGENTS, "skills": [
        {**skill, "modelEnabled": advisory.enabled(skill)} for skill in CATALOG.values()
    ], "outputSchema": OUTPUT, "evidenceTypes": KINDS})


@router.get("/workspace")
def workspace(pid: READ, user: Actor, db: DB):
    role = project_role(pid, user, db)
    target = db.get(Document, (TARGETS, pid))
    return ok({
        "appUrl": target.data["appUrl"] if target else "",
        "canEdit": role in (ROLE_ADMIN, ROLE_DEVELOPER),
        "canReview": role in (ROLE_ADMIN, ROLE_DEVELOPER, ROLE_REVIEWER),
        "evidence": [{**{k: item[k] for k in ("id", "title", "kind", "createdAt")},
                      "sensitiveHints": item.get("sensitiveHints", [])}
                     for item in scoped_list(db, EVIDENCE, pid)],
        "runs": [run_summary(item) for item in scoped_list(db, RUNS, pid)],
    })


@router.put("/target")
def set_target(body: Target, pid: EDIT, db: DB):
    data = {"projectId": pid, "appUrl": body.appUrl}
    query = insert(Document).values(collection=TARGETS, doc_id=pid, data=data)
    db.execute(query.on_conflict_do_update(index_elements=[Document.collection, Document.doc_id],
                                           set_={"data": query.excluded.data}))
    db.commit()
    return ok(data)


@router.get("/sources")
def requirement_sources(pid: READ, db: DB):
    rows = db.execute(select(
        Requirement.id, Requirement.title, Requirement.version,
        func.coalesce(func.jsonb_typeof(Requirement.prototype) == "object", False),
        func.coalesce(Requirement.api_yaml, "") != "",
    ).where(Requirement.project_id == pid).order_by(Requirement.title, Requirement.id)).all()
    return ok([{"id": identifier, "title": title, "version": version, "design": design, "api": api}
               for identifier, title, version, design, api in rows])


@router.post("/sources/{source_id}")
def snapshot_source(source_id: Key, kind: Literal["requirement", "design", "api"], pid: EDIT, user: Actor, db: DB):
    item = db.scalar(select(Requirement).where(Requirement.id == source_id, Requirement.project_id == pid))
    if item is None:
        raise HTTPException(404, "项目内未找到该需求")
    if kind == "design":
        if not item.prototype:
            raise HTTPException(422, "该需求没有原型数据")
        body = json.dumps(item.prototype, ensure_ascii=False, indent=2)
    elif kind == "api":
        if not item.api_yaml:
            raise HTTPException(422, "该需求没有 API 契约")
        body = item.api_yaml
    else:
        body = "\n".join([item.title, item.description, *map(str, item.points or [])])
    if len(body) > 20000:
        raise HTTPException(422, "资料过长，请从证据库导入相关段落")
    return save_evidence(db, pid, user, {
        "kind": kind, "title": f"{item.title[:100]} · {KINDS[kind]}", "body": body,
        "source": {"id": item.id, "version": item.version, "kind": kind},
    })


def save_evidence(db, pid, user, values):
    body = values["body"]
    hints = sensitive_hints(body)
    # 证据只增不改（无更新/删除接口）；内容哈希供任务提交时固定与事后复核（Q-09）
    item = {**values, "id": f"QE-{uuid4().hex}", "projectId": pid, "createdAt": now(), "createdBy": user.id,
            "sha256": sha256_text(body), "bodyLength": len(body), "sensitiveHints": hints}
    append_document(db, EVIDENCE, item)
    db.commit()
    return ok(item)


@router.post("/evidence")
def add_evidence(body: Evidence, pid: EDIT, user: Actor, db: DB):
    return save_evidence(db, pid, user, body.model_dump())


@router.get("/evidence/{key}")
def get_evidence(key: Key, pid: READ, db: DB):
    data = dict(scoped_document(db, EVIDENCE, key, pid).data)
    if data["kind"] == "performance":
        try:
            data["analysis"] = performance_summary(data["body"])
        except ValueError as exc:
            data["analysisNote"] = str(exc)
    return ok(data)


@router.get("/evidence/{key}/junit")
def convert_junit(key: Key, pid: READ, db: DB):
    data = scoped_document(db, EVIDENCE, key, pid).data
    if data["kind"] != "execution":
        raise HTTPException(422, "选择执行记录类型的 JUnit 证据")
    try:
        return ok(junit_quality_input(data["body"]))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/runs")
def create_run(body: Run, pid: EDIT, user: Actor, db: DB):
    skill = CATALOG.get(body.skill)
    if skill is None:
        raise HTTPException(404, "找不到该质量 Skill")
    if body.useModel and not advisory.enabled(skill):
        raise HTTPException(422, "此 Skill 未启用本地模型")
    provenance = {"origin": "external-submitted", "verified": False}
    effective_input = dict(body.input)
    execution_blocks = []
    if body.executionRunIds:
        if body.skill != "quality-report-generation":
            raise HTTPException(422, "真实执行引用仅适用于质量报告")
        from ..runtime.models import Run as ExecutionRun
        from ..runtime.service import scoped
        rows = []
        for identifier in dict.fromkeys(body.executionRunIds):
            execution = scoped(db, ExecutionRun, identifier, pid)
            if execution.status != "completed" or not execution.output.get("results"):
                raise HTTPException(409, "只能引用已完成且有实际结果的运行")
            if execution.output.get("verdict") != "pass":
                execution_blocks.append(identifier)
            rows.extend({"id": identifier + ":" + r.get("kind", "unknown") + ":" + r["id"], "outcome": r["outcome"]}
                        for r in execution.output["results"])
        effective_input = {"executions": rows}
        provenance = {"origin": "platform-execution", "verified": True, "executionRunIds": body.executionRunIds}
    elif body.skill == "defect-risk-analysis":
        from .. import defect_service
        from ..store import store
        defects = store.all(defect_service.DEFECTS, pid)
        effective_input = {"defects": [{"id": d["id"], "severity": "critical" if d.get("severity") == "P0" else "high",
                           "resolved": d.get("status") in ("已关闭", "已拒绝")} for d in defects]}
        provenance = {"origin": "platform-defects", "verified": True}
    evidence_refs = []
    for identifier in body.evidenceIds:
        item = scoped_document(db, EVIDENCE, identifier, pid).data
        evidence_refs.append({"id": identifier, "sha256": item.get("sha256") or sha256_text(item["body"]),
                              "title": item["title"], "kind": item["kind"]})
    upstream = [scoped_document(db, RUNS, identifier, pid).data for identifier in body.upstreamIds]
    try:
        json.dumps(effective_input, allow_nan=False)
        result = execute(body.skill, effective_input, upstream)
        if body.skill == "defect-draft":
            from .. import defect_service
            draft = defect_service.create_draft(
                pid, title=effective_input["title"], source="评审发现", trigger=user.name,
                case_id=effective_input.get("caseId", ""), requirement_id=effective_input.get("requirementId", ""),
                environment=effective_input.get("environment", ""), category=effective_input.get("category", ""),
                detail=effective_input["detail"], evidence=effective_input.get("evidence") or {},
            )
            result["artifacts"][0]["content"].update(id=draft["id"], status=draft["status"])
            result["summary"] = f"已创建待确认缺陷草稿 {draft['id']}，未转正、未推送外部系统。"
        if execution_blocks:
            result["status"] = "block"
            result["findings"].append({"rule": "execution-integrity", "severity": "critical",
                "evidence": "真实运行存在质量阻断：" + ", ".join(execution_blocks),
                "action": "查看运行完整性检查、未执行项与执行器退出码；修复后创建新运行"})
        if body.skill == "release-readiness-check" and any(not row.get("provenance", {}).get("verified") for row in upstream):
            result["status"] = "block"
            result["findings"].append({"rule": "unverified-source", "severity": "critical",
                "evidence": "上游包含手填或外部导入结果，尚未建立受信执行来源", "action": "从闭环运行登记真实质量报告，并使用平台缺陷台账"})
        if body.useModel:
            result["advisory"] = advisory.review(skill, body.input["text"])
            OUTPUT_VALIDATOR.validate(result)
    except SchemaError as exc:
        location = ".".join(map(str, exc.absolute_path)) or "input"
        raise HTTPException(422, f"{location}：{exc.message[:250]}") from exc
    except advisory.AdvisoryUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, "任务输入必须为有限的 JSON 值") from exc
    run = {
        "id": f"QR-{uuid4().hex}", "projectId": pid, "skill": skill["id"], "agent": skill["agent"],
        "version": skill["version"], "engine": "deterministic+ollama" if body.useModel else "deterministic",
        # 版本锁定（Q-22）：记录执行时的 Skill 版本与内容哈希，Skill 升级后历史任务仍可复核
        "skillSnapshot": {"id": skill["id"], "version": skill["version"], "sha256": CATALOG_DIGESTS[skill["id"]]},
        "input": effective_input, "provenance": provenance, "result": result, "evidenceIds": body.evidenceIds,
        "evidenceRefs": evidence_refs, "upstreamIds": body.upstreamIds,
        "createdAt": now(), "createdBy": user.name, "createdById": user.id, "review": "pending",
    }
    summary = {
        "id": run["id"], "projectId": pid, "name": skill["title"], "type": "质量 Skill",
        "trigger": user.name, "progress": 100, "status": "已完成", "startedAt": run["createdAt"],
        "finishedAt": now(), "logs": [result["summary"]], "result": result["summary"],
    }
    append_document(db, RUNS, run)
    append_document(db, task_service.COLLECTION, summary)
    db.commit()
    return ok(run)


@router.post("/commerce-demo")
def commerce_demo(pid: EDIT, user: Actor, db: DB):
    """执行固定的本地合成场景；只新增质量任务和待确认草稿，不触发真实支付。"""
    from ..quality.commerce_fixture import demo_inputs, verify_order_payment

    fixture = demo_inputs()
    execution = verify_order_payment(inject_sync_failure=True)

    def record(skill: str, data: dict[str, Any], upstream: list[str] | None = None):
        return create_run(Run(skill=skill, input=data, upstreamIds=upstream or []), pid, user, db)["data"]

    review = record("requirements-review", {"text": fixture["requirement"]})
    cases = record("impact-case-generation", fixture["impact"], [review["id"]])
    scripts = record("automation-lifecycle", fixture["automation"], [cases["id"]])
    failed = next(row for row in execution["checks"] if not row["passed"])
    analysis = record("defect-intelligence", {
        "log": failed["error"], "baseline": "模拟支付回调后订单为 PAID",
        "observed": "模拟支付已接受但订单为 PENDING", "first_change": execution["injectedFault"],
    }, [scripts["id"]])
    draft = record("defect-draft", {
        "title": "下单→模拟付款：订单状态未同步",
        "detail": failed["error"], "category": "状态同步", "caseId": "SYNTH-ORDER-PAY",
        "environment": "本地合成环境",
        "evidence": {"fixtureId": execution["order"]["id"], "execution": execution,
                     "analysisRunId": analysis["id"], "realPayment": False},
    }, [analysis["id"]])
    score = review["result"]["artifacts"][1]["content"]
    return ok({
        "mode": execution["mode"], "realPayment": False,
        "score": score, "cases": cases["result"]["artifacts"][0]["content"],
        "execution": execution, "draft": draft["result"]["artifacts"][0]["content"],
        "analysis": analysis["result"]["artifacts"][0]["content"],
        "codeImpact": {"status": "not_run", "entry": "trace/impact",
                       "note": "已在合成场景中验证支付回调漏写状态的影响；真实仓库代码差异仍需在变更影响页执行。"},
        "runIds": [review["id"], cases["id"], scripts["id"], analysis["id"], draft["id"]],
        "note": "五个质量 Skill 已留痕；合成执行失败已生成待确认草稿，不代表真实业务系统存在缺陷。",
    })


@router.get("/runs/{key}")
def get_run(key: Key, pid: READ, db: DB):
    return ok(scoped_document(db, RUNS, key, pid).data)


@router.post("/runs/{key}/review")
def review_run(key: Key, body: ReviewDecision, pid: REVIEW, user: Actor, db: DB):
    row = scoped_document(db, RUNS, key, pid, lock=True)
    if row.data["review"] != "pending":
        raise HTTPException(409, "该任务已有审批结论，请新建任务复验")
    self_review = row.data.get("createdById") == user.id
    mode = "independent"
    if self_review:
        if row.data["skill"] in HIGH_RISK_SKILLS and user.role != ROLE_ADMIN:
            raise HTTPException(403, "高风险质量任务不允许执行人审批自己的结果，请交给其他评审者")
        mode = "admin-self-override" if row.data["skill"] in HIGH_RISK_SKILLS else "self-review"
    row.data = {**row.data, "review": body.decision, "reviewer": user.name, "reviewerId": user.id,
                "reviewNote": body.note, "reviewedAt": now(), "reviewMode": mode,
                "executor": row.data.get("createdBy"), "executorId": row.data.get("createdById")}
    db.commit()
    return ok(row.data)


GATE_DISCLAIMER = "结果为回归范围线索，不直接作为门禁阻断；阻断阈值由项目自行在 CI 中配置"


@quality_gate_router.get("/quality-gate")
def quality_gate(
    x_project_id: str | None = Header(default=None, alias="X-Project-Id"),
    user: User = Depends(get_user_or_apikey),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not x_project_id:
        raise HTTPException(400, "缺少 X-Project-Id")
    project = db.get(Project, x_project_id)
    if not project or project.status == "已归档":
        raise HTTPException(404, "项目不存在或已归档")
    if user.role != ROLE_ADMIN:
        member = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == x_project_id, ProjectMember.user_id == user.id
            )
        )
        if not member:
            raise HTTPException(403, "不是该项目成员")

    pid = x_project_id
    # 最近执行通过率（通过 ÷ 实际执行，跳过不计；与执行报告页一致）
    reports = store.all("reports", pid)
    latest = max(reports, key=lambda r: str(r.get("finishedAt") or r.get("startedAt") or ""), default=None)
    defects = defect_stats(pid)
    open_p0p1 = sum(
        1 for d in store.all("defects", pid)
        if d.get("status") in OPEN_STATUSES and d.get("severity") in ("P0", "P1")
    )
    return ok({
        "projectId": pid,
        "passRate": round(latest["passed"] / latest["total"], 4) if latest and latest.get("total") else None,
        "passed": latest.get("passed") if latest else 0,
        "total": latest.get("total") if latest else 0,
        "lastExecutedAt": (latest.get("finishedAt") or latest.get("startedAt")) if latest else None,
        "openDefects": defects["open"],
        "openP0P1": open_p0p1,
        "disclaimer": GATE_DISCLAIMER,
    })
