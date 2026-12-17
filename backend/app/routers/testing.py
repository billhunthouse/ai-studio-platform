from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import secrets
import socket
import time
from copy import deepcopy
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .. import api_assets, api_scenario, api_versions, app_media, case_automation, case_experience, case_origin, case_sections, defect_service, environments, git_context, protocols, scenario_authoring, scenario_repair, scenario_runner, ui_page_objects, failure_analysis, failure_cluster, failure_cause, task_runner, tasks as task_service
from ..api_execution import execute_api_cases, normalize_execution_mode, normalize_task_concurrency, refresh_stale_db_check
from .. import api_report, automation_reports, case_evidence
from ..auth import (
    ROLE_ADMIN, ROLE_REVIEWER,
    get_current_user, project_editor_scope, project_reviewer_scope, project_role, project_scope,
)
from ..config import settings
from ..db import SessionLocal, get_db
from ..excel import export_testcases, import_testcases
from ..llm import LLMError, LLMUnavailable, extract_headings, generate_testcases, heading_alignment, local_split_requirements, relevance_coverage, split_requirements
from ..logic import generate_artifact, next_numeric_id, now_label, parse_openapi, uid
from ..case_engine_local import STRATEGY_CN, generate as local_generate
from ..case_runner import (
    TOKENS as case_runner_tokens, attach_db_field_limits,
    probe_sample, run_case as run_api_case,
)
from ..models import (
    Project, Requirement, RequirementApproval, RequirementApprovalEvent, RequirementFile, User,
)
from ..parsing import SUPPORTED_EXTENSIONS, extract_text, safe_filename
from ..response import ok
from ..schemas import (
    AgentCaseGenerateRequest, ApiBatchRunRequest, ApiDefCreate, ApiSampleRequest, ApiSend, AppRunRequest, CaseRunRequest, ElementCreate, FlowSave, GenerateCasesRequest, GenerateRequest,
    ImportYaml, RecorderStepIn, ReviewDecision, ReviewSubmit, RunRequest, ScriptCreate, ScriptUpdate, SplitConfirm,
    SuiteCreate, SuiteUpdate, TestCaseCreate, TestCaseUpdate,     ToolRun, YamlSave, RequirementCreate, RequirementUpdate,     UiBatchRequest, UiCompileRequest, UiRunOneRequest, UiRunRequest, UiRunStartRequest,
)
from .. import ui_media
from ..store import store
from ..trace_models import TraceApi
from ..trusted_case_generation import generate_from_version, persist_drafts

router = APIRouter()

UPLOAD_ROOT = Path(settings.upload_dir).resolve()


def project(db: Session, pid: str) -> Project:
    item = db.get(Project, pid)
    if not item:
        raise HTTPException(404, "项目不存在")
    return item


def must_doc(collection: str, doc_id: str, pid: str) -> dict[str, Any]:
    item = store.get(collection, doc_id, pid)
    if not item:
        raise HTTPException(404, f"{collection} 不存在: {doc_id}")
    return item


def iso(value: Any) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else ""


def new_requirement_id(db: Session) -> str:
    items = db.scalars(select(Requirement.id)).all()
    return f"REQ-{next_numeric_id([{'id': item} for item in items], 'id', 'REQ'):03d}"


def requirement_public(requirement: Requirement, db: Session) -> dict[str, Any]:
    files = db.scalars(
        select(RequirementFile).where(RequirementFile.requirement_id == requirement.id).order_by(RequirementFile.created_at)
    ).all()
    return {
        "id": requirement.id,
        "projectId": requirement.project_id,
        "parentId": requirement.parent_id,
        "kind": requirement.kind,
        "title": requirement.title,
        "priority": requirement.priority,
        "status": requirement.status,
        "owner": requirement.owner_name,
        "version": requirement.version,
        "description": requirement.description,
        "docName": requirement.doc_name,
        "domain": _domain_of(requirement, db),
        "system": _system_of(requirement),
        "points": requirement.points or [],
        "prototype": requirement.prototype,
        "apiYaml": requirement.api_yaml,
        "generations": requirement.generations or [],
        "splitStatus": requirement.split_status,
        "splitProposal": requirement.split_proposal,
        "createdAt": iso(requirement.created_at),
        "updatedAt": iso(requirement.updated_at),
        "files": [
            {
                "id": file.id,
                "filename": file.filename,
                "size": file.size,
                "parseStatus": file.parse_status,
                "createdAt": iso(file.created_at),
            }
            for file in files
        ],
    }


def _system_of(requirement: Requirement) -> str:
    """所属系统/服务：挖掘需求从 doc_name 标记取（代码挖掘：{service}/{module}），文档需求留空。"""
    import re as _re
    m = _re.match(r"代码挖掘：([^/]+)/", requirement.doc_name or "")
    return m.group(1) if m else ""


def _domain_of(requirement: Requirement, db: Session) -> str:
    """业务域：已还原 PRD 的 domain 列；未还原为空（前端显示未分组）。"""
    from sqlalchemy import text as _text
    row = db.execute(
        _text("SELECT domain FROM requirement_prd WHERE requirement_id = :rid"),
        {"rid": requirement.id},
    ).fetchone()
    return (row[0] or "") if row else ""


def requirement_text(requirement: Requirement, db: Session) -> str:
    files = db.scalars(
        select(RequirementFile).where(RequirementFile.requirement_id == requirement.id)
    ).all()
    parts = [requirement.title, requirement.description, *[file.parsed_text for file in files]]
    parts.extend(str(point) for point in (requirement.points or []))
    return "\n\n".join(part for part in parts if part).strip()


def _requirement_in_project(db: Session, pid: str, requirement_id: str, *, lock: bool = False) -> Requirement:
    query = select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    requirement = db.scalar(query.with_for_update() if lock else query)
    if not requirement:
        raise HTTPException(404, "需求不存在")
    return requirement


def _approval_public(approval: RequirementApproval | None, requirement_id: str) -> dict[str, Any]:
    if not approval:
        return {
            "id": None, "requirementId": requirement_id, "status": "未提交", "round": 0,
            "submittedBy": "", "submittedAt": "", "decidedBy": "", "decidedAt": "",
            "decisionComment": "", "events": [],
        }
    return {
        "id": approval.id,
        "requirementId": approval.requirement_id,
        "status": approval.status,
        "round": approval.round,
        "submittedBy": approval.submitted_by_name,
        "submittedAt": iso(approval.submitted_at),
        "decidedBy": approval.decided_by_name,
        "decidedAt": iso(approval.decided_at),
        "decisionComment": approval.decision_comment,
        "events": [
            {
                "id": event.id, "round": event.round, "action": event.action,
                "fromStatus": event.from_status, "toStatus": event.to_status,
                "content": event.content, "actor": event.actor_name, "createdAt": iso(event.created_at),
            }
            for event in approval.events
        ],
    }


def _approval_event(
    db: Session, approval: RequirementApproval, user: User, action: str,
    from_status: str, to_status: str, content: str,
) -> None:
    db.add(RequirementApprovalEvent(
        id=uid("RAE"), approval_id=approval.id, project_id=approval.project_id,
        requirement_id=approval.requirement_id, round=approval.round, action=action,
        from_status=from_status, to_status=to_status, content=content.strip(),
        actor_id=user.id, actor_name=user.name,
    ))


def _approval_audit(
    db: Session, approval: RequirementApproval, user: User, action: str,
    before: dict[str, Any], reason: str = "",
) -> None:
    from ..trace_models import TraceAuditLog
    db.add(TraceAuditLog(
        project_id=approval.project_id, actor_id=user.id, actor_name=user.name,
        action=action, entity_type="requirement", entity_id=approval.requirement_id,
        before_data=before, after_data={"status": approval.status, "round": approval.round},
        reason=reason.strip(),
    ))


class RequirementApprovalInput(BaseModel):
    comment: str = ""


class RequirementApprovalDecision(BaseModel):
    action: str
    comment: str = ""


# ---------------- requirements ----------------
@router.get("/requirements")
def list_requirements(
    pid: str = Depends(project_scope), db: Session = Depends(get_db)
) -> dict[str, Any]:
    items = db.scalars(
        select(Requirement).where(Requirement.project_id == pid).order_by(Requirement.id)
    ).all()
    # 来源徽标（仅文档/仅代码/文档+代码）：批量聚合一次，避免 N+1
    from .. import doc_fusion
    badges = doc_fusion.requirement_source_badges(db, pid)
    impl_states = doc_fusion.requirement_impl_states(db, pid)
    return ok([{**requirement_public(item, db),
                "sourceBadge": badges.get(item.id, "未标注"),
                "implState": impl_states.get(item.id, "未实现")}
               for item in items])


@router.get("/requirements/changes")
def list_requirement_changes(requirementId: str = "", limit: int = 20,
                             pid: str = Depends(project_scope)) -> dict[str, Any]:
    """需求变更记录（轻量留痕，供影响分析/审计回看）。

    注意：必须声明在 /requirements/{requirement_id} 之前，否则 "changes" 被路径参数吞掉。
    """
    from .. import requirement_changes
    return ok(requirement_changes.list_changes(pid, requirementId, min(limit, 100)))


@router.get("/requirements/{requirement_id}/approval")
def get_requirement_approval(
    requirement_id: str,
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _requirement_in_project(db, pid, requirement_id)
    approval = db.scalar(select(RequirementApproval).where(
        RequirementApproval.requirement_id == requirement_id,
        RequirementApproval.project_id == pid,
    ))
    return ok(_approval_public(approval, requirement_id))


@router.post("/requirements/{requirement_id}/approval/submit")
def submit_requirement_approval(
    requirement_id: str,
    body: RequirementApprovalInput,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _requirement_in_project(db, pid, requirement_id, lock=True)
    approval = db.scalar(select(RequirementApproval).where(
        RequirementApproval.requirement_id == requirement_id,
        RequirementApproval.project_id == pid,
    ))
    if not approval:
        approval = RequirementApproval(
            id=uid("RA"), project_id=pid, requirement_id=requirement_id, status="未提交",
        )
        db.add(approval)
        db.flush()
    if approval.status not in {"未提交", "驳回"}:
        raise HTTPException(409, f"当前状态「{approval.status}」不能提交评审")
    before = {"status": approval.status, "round": approval.round}
    previous = approval.status
    approval.status = "待评审"
    approval.round += 1
    approval.submitted_by = user.id
    approval.submitted_by_name = user.name
    approval.submitted_at = datetime.now().astimezone()
    approval.decided_by = None
    approval.decided_by_name = ""
    approval.decided_at = None
    approval.decision_comment = ""
    action = "重新提交" if previous == "驳回" else "提交评审"
    _approval_event(db, approval, user, action, previous, approval.status, body.comment or action)
    _approval_audit(db, approval, user, "requirement_approval_submit", before, body.comment)
    db.commit()
    db.refresh(approval)
    return ok(_approval_public(approval, requirement_id))


@router.post("/requirements/{requirement_id}/approval/decision")
def decide_requirement_approval(
    requirement_id: str,
    body: RequirementApprovalDecision,
    pid: str = Depends(project_reviewer_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _requirement_in_project(db, pid, requirement_id, lock=True)
    if project_role(pid, user, db) not in {ROLE_ADMIN, ROLE_REVIEWER} and user.role != ROLE_ADMIN:
        raise HTTPException(403, "仅评审者或管理员可通过/驳回需求")
    if body.action not in {"通过", "驳回"}:
        raise HTTPException(400, "评审结论仅支持通过或驳回")
    if body.action == "驳回" and not body.comment.strip():
        raise HTTPException(400, "驳回需求时必须填写原因")
    approval = db.scalar(select(RequirementApproval).where(
        RequirementApproval.requirement_id == requirement_id,
        RequirementApproval.project_id == pid,
    ))
    if not approval or approval.status != "待评审":
        current = approval.status if approval else "未提交"
        raise HTTPException(409, f"当前状态「{current}」不能评审（需先提交评审）")
    before = {"status": approval.status, "round": approval.round}
    previous = approval.status
    approval.status = body.action
    approval.decided_by = user.id
    approval.decided_by_name = user.name
    approval.decided_at = datetime.now().astimezone()
    approval.decision_comment = body.comment.strip()
    _approval_event(
        db, approval, user, body.action, previous, approval.status,
        body.comment or ("评审通过" if body.action == "通过" else "评审驳回"),
    )
    _approval_audit(db, approval, user, "requirement_approval_decision", before, body.comment)
    db.commit()
    db.refresh(approval)
    return ok(_approval_public(approval, requirement_id))


@router.post("/requirements/{requirement_id}/approval/comments")
def comment_requirement_approval(
    requirement_id: str,
    body: RequirementApprovalInput,
    pid: str = Depends(project_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _requirement_in_project(db, pid, requirement_id, lock=True)
    if not body.comment.strip():
        raise HTTPException(400, "评审意见不能为空")
    approval = db.scalar(select(RequirementApproval).where(
        RequirementApproval.requirement_id == requirement_id,
        RequirementApproval.project_id == pid,
    ))
    if not approval:
        approval = RequirementApproval(
            id=uid("RA"), project_id=pid, requirement_id=requirement_id, status="未提交",
        )
        db.add(approval)
        db.flush()
    _approval_event(db, approval, user, "评审意见", approval.status, approval.status, body.comment)
    _approval_audit(
        db, approval, user, "requirement_approval_comment",
        {"status": approval.status, "round": approval.round}, body.comment,
    )
    db.commit()
    db.refresh(approval)
    return ok(_approval_public(approval, requirement_id))


@router.get("/requirements/{requirement_id}")
def get_requirement(
    requirement_id: str, pid: str = Depends(project_scope), db: Session = Depends(get_db)
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    return ok(requirement_public(requirement, db))


# ---------------- 需求挖掘器（代码逆向需求骨架） ----------------
class MineApplyRequest(BaseModel):
    """要落库的模块（"service/module" 或 module key）；空 = 全部。空数组显式传表示不落任何。"""

    moduleKeys: list[str] | None = None
    # 是否同步生成用例（默认开）：按工程类型矩阵生成 功能/API/UI/单元/小程序/App 草稿
    generateCases: bool = True
    caseTypes: list[str] | None = None
    limitPerType: int = 50


@router.get("/requirements/mine/detect")
def mine_detect(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """工程类型探测：返回项目内各仓库平台（backend/web/h5/mp/app）与可生成的用例类型。"""
    from .. import project_detect
    return ok(project_detect.detect_project(pid))


@router.post("/requirements/mine/preview")
def mine_preview(pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    """需求挖掘预览：从已扫描接口聚类出 系统→业务模块→功能点 草案树（不落库）。"""
    from .. import req_miner, repos as repos_service
    return ok(req_miner.mine(db, pid,
                             resource_names=repos_service.resource_names_for(pid)))


def _app_repo_path(pid: str) -> str | None:
    """取项目内第一个「已就绪且探测为 app 平台」的仓库本地路径；无则返回 None。"""
    from .. import project_detect
    from ..store import store as _store
    for r in _store.all("repos", pid):
        if r.get("status") != "已就绪" or not r.get("path"):
            continue
        path = str(r["path"])
        try:
            plats = project_detect.detect(path)
        except Exception:  # noqa: BLE001
            continue
        if "app" in plats:
            return path
    return None


@router.post("/requirements/mine-app/preview")
def mine_app_preview(pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    """App 需求挖掘预览：从 App 仓库（手动/文档/features）逆向 功能模块→功能点 草案树（不落库）。"""
    from .. import req_miner
    path = _app_repo_path(pid)
    if not path:
        raise HTTPException(404, "未找到已就绪的 App 仓库（请先克隆并确认工程类型探测为 app）")
    return ok(req_miner.mine_app(db, pid, path))


@router.post("/requirements/mine-app/apply")
def mine_app_apply(
    body: MineApplyRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """App 挖掘落库：功能模块→主需求（待评审）、功能点→子需求。幂等、走审核流。"""
    from .. import req_miner
    path = _app_repo_path(pid)
    if not path:
        raise HTTPException(404, "未找到已就绪的 App 仓库（请先克隆并确认工程类型探测为 app）")
    result = req_miner.apply_app(db, pid, path, body.moduleKeys)
    result["actor"] = user.name

    # 同步生成用例（可选）：与 mine_apply 一致，按工程类型矩阵生成功能/App 用例草稿
    if body.generateCases:
        from sqlalchemy import select as _sel
        wanted = set(body.moduleKeys or [])
        mined = db.scalars(_sel(Requirement).where(
            Requirement.project_id == pid,
            Requirement.parent_id.is_(None),
            Requirement.doc_name.like("功能挖掘：%"),
        )).all()

        def _match(doc: str, k: str) -> bool:
            body_ = (doc or "").removeprefix("功能挖掘：")
            return body_ == k or body_.split("/")[-1] == k

        target_ids = [
            r.id for r in mined
            if not wanted or any(_match(r.doc_name or "", k) for k in wanted)
        ]
        try:
            from .. import requirement_case_gen
            result["caseGen"] = requirement_case_gen.generate_for_requirements(
                db, pid, target_ids, body.caseTypes, max(1, min(body.limitPerType, 200)))
            result["caseGen"]["requirements"] = len(target_ids)
        except Exception as exc:  # noqa: BLE001
            result["caseGen"] = {"error": str(exc)[:300], "created": 0}
    return ok(result)



@router.post("/requirements/mine/apply")
def mine_apply(
    body: MineApplyRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """挖掘落库：模块→主需求（待评审）、功能点→子需求、需求→接口 proposed 关系（待确认）。

    幂等：以 doc_name 标记业务键，重跑只同步功能点清单、补缺关系，不重复建需求。
    """
    from .. import req_miner, requirement_case_gen, repos as repos_service
    result = req_miner.apply(db, pid, body.moduleKeys,
                             resource_names=repos_service.resource_names_for(pid))
    result["actor"] = user.name

    # 同步生成用例：只对本次涉及的挖掘需求（moduleKeys 指定的模块）
    if body.generateCases:
        from sqlalchemy import select as _sel
        wanted = set(body.moduleKeys or [])
        mined = db.scalars(_sel(Requirement).where(
            Requirement.project_id == pid,
            Requirement.parent_id.is_(None),
            Requirement.doc_name.like("代码挖掘：%"),
        )).all()
        def _match(doc: str, k: str) -> bool:
            # moduleKeys 支持 "service/module" 与纯 module 两种写法
            body_ = (doc or "").removeprefix("代码挖掘：")
            return body_ == k or body_.split("/")[-1] == k

        target_ids = [
            r.id for r in mined
            if not wanted or any(_match(r.doc_name or "", k) for k in wanted)
        ]
        try:
            result["caseGen"] = requirement_case_gen.generate_for_requirements(
                db, pid, target_ids, body.caseTypes, max(1, min(body.limitPerType, 200)))
            result["caseGen"]["requirements"] = len(target_ids)
        except Exception as exc:  # noqa: BLE001 —— 用例生成失败不回滚需求落库
            result["caseGen"] = {"error": str(exc)[:300], "created": 0}
    return ok(result)


@router.post("/requirements")
def create_requirement(
    body: RequirementCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = Requirement(
        id=new_requirement_id(db),
        project_id=pid,
        kind="main",
        title=body.title,
        priority=body.priority,
        status="待解析",
        owner_name=body.owner or user.name,
        description=body.description,
        doc_name=body.docName,
        points=[],
        generations=[],
    )
    db.add(requirement)
    db.commit()
    return ok(requirement_public(requirement, db))


@router.put("/requirements/{requirement_id}")
def update_requirement(
    requirement_id: str,
    body: RequirementUpdate,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    # 变更轻量记录（E3）：before 快照，提交后比对留痕
    from .. import requirement_changes
    before = {f: getattr(requirement, f, None) for f in requirement_changes.TRACKED_FIELDS}
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(400, "需求名称不能为空")
        requirement.title = body.title.strip()
    if body.priority is not None:
        requirement.priority = body.priority
    if body.status is not None:
        requirement.status = body.status
    if body.owner is not None:
        requirement.owner_name = body.owner
    if body.description is not None:
        requirement.description = body.description
    db.commit()
    after = {f: getattr(requirement, f, None) for f in requirement_changes.TRACKED_FIELDS}
    requirement_changes.record(pid, requirement_id, before, after)
    return ok(requirement_public(requirement, db))


@router.post("/requirements/upload")
def upload_requirements(
    files: list[UploadFile] = File(...),
    title: str = Form(""),
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not files:
        raise HTTPException(400, "请选择至少一个文件")
    requirement = Requirement(
        id=new_requirement_id(db),
        project_id=pid,
        kind="main",
        title=title.strip() or Path(files[0].filename or "需求").stem,
        priority="P1",
        status="解析中",
        owner_name=user.name,
        description="",
        points=[],
        generations=[],
        split_status="待拆分",
    )
    db.add(requirement)
    db.flush()
    folder = UPLOAD_ROOT / pid / requirement.id
    folder.mkdir(parents=True, exist_ok=True)
    total_bytes = 0
    parsed_parts = []
    for upload in files:
        filename = safe_filename(upload.filename or "document")
        suffix = Path(filename).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise HTTPException(400, f"不支持的文件类型：{filename}")
        content = upload.file.read()
        total_bytes += len(content)
        if total_bytes > settings.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"文件总大小超过 {settings.max_upload_mb}MB")
        stored = folder / f"{secrets.token_hex(8)}{suffix}"
        stored.write_bytes(content)
        try:
            parsed = extract_text(stored, filename)
            status = "已解析"
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - parser failures must be visible
            parsed = ""
            status = "解析失败"
            print(f"[parse] {filename}: {exc}")
        parsed_parts.append(parsed)
        db.add(RequirementFile(
            id=f"RF-{secrets.token_hex(6)}",
            requirement_id=requirement.id,
            filename=filename,
            stored_path=str(stored.relative_to(UPLOAD_ROOT)),
            mime=upload.content_type or "",
            size=len(content),
            parsed_text=parsed,
            parse_status=status,
        ))
    requirement.doc_name = files[0].filename
    requirement.description = "\n\n".join(part for part in parsed_parts if part)[:20000]
    requirement.status = "已解析"
    # 同名冲突检测：不自动合并，标注待人工确认（方案 1.2：不覆盖、不串数据）
    from .. import doc_fusion
    conflict = doc_fusion.find_title_conflict(db, pid, requirement.title, exclude_id=requirement.id)
    if conflict:
        requirement.description = (
            f"⚠ 与 {conflict} 同名，未自动合并，请人工确认后处理。\n\n" + requirement.description
        )
    db.commit()
    # 文档↔代码融合：解析文本里的接口字面量 → proposed 关系（异步不阻塞上传响应）
    try:
        fusion = doc_fusion.fuse_requirement(db, pid, requirement.id)
    except Exception:  # noqa: BLE001 —— 融合失败不影响上传主流程
        fusion = {"literals": 0, "matched": 0, "proposed": 0}
    result = requirement_public(requirement, db)
    result["fusion"] = fusion
    if conflict:
        result["titleConflict"] = conflict
    return ok(result)


@router.post("/requirements/{requirement_id}/fuse-docs")
def fuse_requirement_docs(
    requirement_id: str,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """文档↔代码融合：从需求文档抽取接口字面量，匹配扫描接口生成 proposed 关系。"""
    from .. import doc_fusion
    requirement = db.get(Requirement, requirement_id)
    if not requirement or requirement.project_id != pid:
        raise HTTPException(404, "需求不存在")
    result = doc_fusion.fuse_requirement(db, pid, requirement_id)
    result["message"] = (
        f"抽取接口字面量 {result['literals']} 个，命中扫描接口 {result['matched']} 处，"
        f"新增待确认关系 {result['proposed']} 条"
    )
    return ok(result)


@router.get("/requirements/{requirement_id}/files/{file_id}")
def download_requirement_file(
    requirement_id: str,
    file_id: str,
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    file = db.scalar(select(RequirementFile).where(
        RequirementFile.id == file_id, RequirementFile.requirement_id == requirement_id
    ))
    if not file:
        raise HTTPException(404, "文件不存在")
    requirement = db.get(Requirement, requirement_id)
    if not requirement or requirement.project_id != pid:
        raise HTTPException(404, "文件不存在")
    path = (UPLOAD_ROOT / file.stored_path).resolve()
    if UPLOAD_ROOT not in path.parents or not path.exists():
        raise HTTPException(404, "文件已丢失")
    return StreamingResponse(
        BytesIO(path.read_bytes()),
        media_type=file.mime or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{file.filename}"'},
    )


@router.get("/requirements/{requirement_id}/files/{file_id}/text")
def requirement_file_text(
    requirement_id: str,
    file_id: str,
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    file = db.scalar(
        select(RequirementFile).where(RequirementFile.id == file_id, RequirementFile.requirement_id == requirement_id)
    )
    if not requirement or not file:
        raise HTTPException(404, "文件不存在")
    return ok({"filename": file.filename, "text": file.parsed_text[:50000], "parseStatus": file.parse_status})


@router.delete("/requirements/{requirement_id}")
def delete_requirement(
    requirement_id: str,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    db.delete(requirement)
    db.commit()
    return ok(None)


@router.post("/requirements/{requirement_id}/generate")
def generate_requirement(
    requirement_id: str,
    body: GenerateRequest,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    current = {
        "id": requirement.id,
        "version": requirement.version,
        "title": requirement.title,
        "description": requirement.description,
        "points": requirement.points,
        "prototype": requirement.prototype,
        "apiYaml": requirement.api_yaml,
        "generations": requirement.generations or [],
    }
    result = generate_artifact(current, body.kind)
    requirement.version = current["version"]
    requirement.prototype = current["prototype"]
    requirement.api_yaml = current["apiYaml"]
    requirement.generations = current["generations"]
    db.commit()
    return ok(result)


@router.put("/requirements/{requirement_id}/prototype")
def save_prototype(
    requirement_id: str,
    prototype: dict[str, Any],
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    requirement.prototype = prototype
    db.commit()
    return ok(requirement_public(requirement, db))


@router.put("/requirements/{requirement_id}/yaml")
def save_yaml(
    requirement_id: str,
    body: YamlSave,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    requirement.api_yaml = body.yaml
    db.commit()
    return ok(requirement_public(requirement, db))


def _split_impl(requirement_id: str, pid: str, db: Session) -> dict[str, Any]:
    """需求拆分核心逻辑（任务记录包装见 split_requirement 端点）。"""
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    text = requirement_text(requirement, db)
    if len(text) < 40:
        raise HTTPException(400, "需求内容太少，无法拆分")
    local_children = local_split_requirements(requirement.title, text)
    headings = extract_headings(text, requirement.title)
    mode = "local"
    try:
        children = split_requirements(requirement.title, text)
        mode = "ai"
        if local_children and relevance_coverage(children, text) < 0.45:
            children = local_children
            mode = "local"
        elif headings and heading_alignment(children, headings) < max(1, len(children) // 2):
            children = local_children
            mode = "local"
    except (LLMUnavailable, LLMError):
        if not local_children:
            requirement.split_status = "拆分失败"
            db.commit()
            raise HTTPException(502, "模型不可用，且文档没有可提取的章节")
        children = local_children
        mode = "local"
    requirement.split_status = "待确认"
    requirement.split_proposal = {"children": children, "mode": mode}
    db.commit()
    from ..agent_registry import record_agent_run
    record_agent_run(
        agent_id="agent-requirementreview",
        skill_id="requirement-ambiguity",
        tool_ids=["doc_parse"],
        model_info={"mode": mode},
        input_summary=f"需求拆分 {requirement_id}",
        result_summary=f"提出 {len(children)} 个子需求（{mode}）",
        status="ok",
        human_review_status="pending",
    )
    return requirement_public(requirement, db)


@router.post("/requirements/{requirement_id}/split")
def split_requirement(
    requirement_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requirement = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    result = task_service.record(
        pid,
        f"需求拆分 · {requirement.title}",
        "生成",
        user.name,
        lambda _task: _split_impl(requirement_id, pid, db),
        kind="split_requirement",
        payload={"requirementId": requirement_id},
        describe=lambda r: (
            f"提出 {len((r.get('splitProposal') or {}).get('children', []))} 个子需求"
            f"（{(r.get('splitProposal') or {}).get('mode', '?')}）"
        ),
    )
    return ok(result)


@router.post("/requirements/{requirement_id}/split/confirm")
def confirm_split(
    requirement_id: str,
    body: SplitConfirm,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    parent = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not parent:
        raise HTTPException(404, "需求不存在")
    if not body.children:
        raise HTTPException(400, "没有可创建的子需求")
    existing = db.scalars(
        select(Requirement).where(Requirement.parent_id == requirement_id)
    ).all()
    for item in existing:
        db.delete(item)
    db.flush()
    created = []
    for child in body.children:
        requirement = Requirement(
            id=new_requirement_id(db),
            project_id=pid,
            parent_id=parent.id,
            kind="sub",
            title=child.title,
            priority=child.priority,
            status="待解析",
            owner_name=parent.owner_name,
            description=child.description,
            points=child.points,
            generations=[],
        )
        db.add(requirement)
        db.flush()
        created.append(requirement_public(requirement, db))
    parent.split_status = "已拆分"
    parent.split_proposal = {"children": [child.model_dump() for child in body.children]}
    db.commit()
    from ..agent_registry import latest_agent_run, update_agent_run_review
    run = latest_agent_run("agent-requirementreview", skill_id="requirement-ambiguity", requirement_id=requirement_id)
    if run:
        update_agent_run_review(run["id"], "approved")
    return ok(created)


@router.get("/requirements/{requirement_id}/children")
def list_children(
    requirement_id: str,
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    parent = db.scalar(
        select(Requirement).where(Requirement.id == requirement_id, Requirement.project_id == pid)
    )
    if not parent:
        raise HTTPException(404, "需求不存在")
    children = db.scalars(select(Requirement).where(Requirement.parent_id == requirement_id)).all()
    return ok([requirement_public(item, db) for item in children])


# ---------------- 需求质量评估（RequirementReview Agent） ----------------
class ReviewScope(BaseModel):
    """要评估的需求范围：单条 requirementId，或批量（空 = 评估项目全部 main 需求）。"""

    requirementId: str | None = None
    requirementIds: list[str] | None = None


class EnrichDraftRequest(BaseModel):
    requirementId: str
    kbId: str | None = None
    topK: int = 5


class EnrichApplyRequest(BaseModel):
    requirementId: str
    businessRules: list[dict[str, Any]] = Field(default_factory=list)
    acceptance: list[dict[str, Any]] = Field(default_factory=list)


# 项目级评估互斥锁：同一项目同时只允许一个评估任务在跑，防止重复点击堆叠并发
import threading as _threading
_review_locks: dict[str, _threading.Lock] = {}
_review_locks_guard = _threading.Lock()


def _review_lock(pid: str) -> _threading.Lock:
    with _review_locks_guard:
        return _review_locks.setdefault(pid, _threading.Lock())


def _review_executor(task: dict[str, Any], report) -> str:
    """后台执行器：并发评估项目全部 main 需求，逐条推进任务进度。"""
    from .. import requirement_review
    from ..agent_registry import record_agent_run
    from ..llm_config import current_user_id

    pid = task["projectId"]
    # 后台线程无请求上下文，需从 payload 恢复 user_id 注入 contextvar，否则 LLM 配置丢失
    user_id = (task.get("payload") or {}).get("userId")
    token = current_user_id.set(user_id) if user_id else None
    lock = _review_lock(pid)
    try:
        with SessionLocal() as db:
            reqs = db.scalars(
                select(Requirement).where(Requirement.project_id == pid, Requirement.kind == "main")
            ).all()
            items: list[tuple[str, str, str]] = []
            for r in reqs:
                text = requirement_text(r, db)
                items.append((r.id, r.title, text))

        total = len(items)

        def on_item(done: int, _total: int, item: dict[str, Any]) -> None:
            report(
                10 + int(89 * done / max(1, total)),
                None,
                runtime={
                    "index": done,
                    "total": total,
                    "current": item.get("requirementId") or "",
                },
            )

        # should_stop：用户暂停后，未开始的条目不再发起模型调用（真正停后台，而非只改状态）
        outcome = requirement_review.evaluate_requirements(
            items, pid, on_item=on_item,
            should_stop=lambda: task_runner.is_cancelled(task["id"]),
        )
        results = outcome["results"]

        ok_count = sum(1 for r in results if r.get("status") == "ok")
        error_count = sum(1 for r in results if r.get("status") == "error")
        short_count = sum(1 for r in results if r.get("status") == "too_short")

        # 留痕一条汇总 agent_run（与单条评估的逐条留痕并存）
        try:
            record_agent_run(
                agent_id="agent-requirementreview",
                skill_id=",".join(d["skillId"] for d in requirement_review.REVIEW_DIMENSIONS),
                tool_ids=["model_call", "rule_check"],
                model_info={"mode": "ai"},
                input_summary=f"需求评审（批量 {total} 条）",
                result_summary=f"成功 {ok_count} / 失败 {error_count} / 过短 {short_count}",
                status="ok" if error_count == 0 else "error",
                human_review_status="pending",
            )
        except Exception:  # noqa: BLE001 —— 留痕失败不影响主流程
            pass

        task["output"] = {"total": total, "ok": ok_count, "error": error_count, "short": short_count}
        return f"评估完成：成功 {ok_count} / 失败 {error_count} / 过短 {short_count} / 共 {total} 条"
    finally:
        lock.release()
        if token is not None:
            current_user_id.reset(token)


task_runner.register("requirement_review", _review_executor)


def _review_tool_ids(result: dict[str, Any]) -> list[str]:
    """根据评估结果，生成反映真实执行的工具留痕列表。

    - engine 规则（本地确定性）→ rule_check（规则引擎）
    - ai 规则（LLM 语义）→ model_call（模型调用）
    - ReAct 上下文搜集阶段实际调用的只读工具 → 具体工具名（如 search_kb）
    """
    tools: list[str] = []
    has_engine = any(d.get("engineIssues", 0) > 0 for d in result.get("dimensions", []))
    has_ai = any(d.get("aiIssues", 0) > 0 for d in result.get("dimensions", []))
    # ReAct 上下文搜集阶段调用的工具（真实留痕）
    for trace in (result.get("context") or {}).get("toolTraces") or []:
        name = trace.get("name")
        if name and name not in tools:
            tools.append(name)
    # 维度 status 为 ok 即 ai 规则执行过；engineIssues>0 即 engine 规则命中
    if any(d.get("status") == "ok" for d in result.get("dimensions", [])):
        if "model_call" not in tools:
            tools.append("model_call")
    if has_engine or any(d.get("engineIssues", 0) >= 0 for d in result.get("dimensions", [])):
        if "rule_check" not in tools:
            tools.append("rule_check")
    return tools or ["doc_parse"]


def _enrich_executor(task: dict[str, Any], report) -> str:
    """后台执行器：批量补全业务规则与验收标准，逐条推进进度。"""
    from .. import requirement_enrich
    from ..llm_config import current_user_id

    pid = task["projectId"]
    # 后台线程无请求上下文，需从 payload 恢复 user_id 注入 contextvar，否则 LLM 配置丢失
    user_id = (task.get("payload") or {}).get("userId")
    token = current_user_id.set(user_id) if user_id else None
    try:
        with SessionLocal() as db:
            reqs = db.scalars(
                select(Requirement).where(Requirement.project_id == pid, Requirement.kind == "main")
            ).all()
            items: list[tuple[str, str, str]] = []
            for r in reqs:
                text = requirement_text(r, db)
                items.append((r.id, r.title, text))

        total = len(items)

        def on_item(done: int, _total: int, item: dict[str, Any]) -> None:
            report(
                10 + int(89 * done / max(1, total)),
                None,
                runtime={
                    "index": done,
                    "total": total,
                    "current": item.get("requirementId") or "",
                },
            )

        with SessionLocal() as db:
            outcome = requirement_enrich.enrich_requirements(items, pid, db, on_item=on_item)

        results = outcome["results"]
        ok_count = sum(1 for r in results if r.get("status") == "ok")
        error_count = sum(1 for r in results if r.get("status") == "error")
        no_prd_count = sum(1 for r in results if r.get("status") == "no_prd")

        task["output"] = {
            "total": total, "ok": ok_count, "error": error_count, "noPrd": no_prd_count,
        }
        return f"补全完成：成功 {ok_count} / 无 PRD {no_prd_count} / 失败 {error_count} / 共 {total} 条"
    finally:
        if token is not None:
            current_user_id.reset(token)


task_runner.register("requirement_enrich", _enrich_executor)


@router.post("/requirements/enrich")
def enrich_requirements_route(
    body: ReviewScope,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """需求补全入口：基于评估整改建议，批量补全业务规则与验收标准。

    默认补全项目全部 main 需求（后台任务异步）；单条 requirementId 同步返回。
    """
    from .. import requirement_enrich
    from ..llm_config import current_user_id

    # 同步路由在 worker 线程运行，需手动注入 contextvar（见 review 路由注释）
    current_user_id.set(user.id)

    ids: list[str] = []
    if body.requirementIds:
        ids = list(body.requirementIds)
    elif body.requirementId:
        ids = [body.requirementId]
    else:
        ids = [
            r.id
            for r in db.scalars(
                select(Requirement).where(Requirement.project_id == pid, Requirement.kind == "main")
            ).all()
        ]

    # 单条：同步补全
    if len(ids) == 1:
        rid = ids[0]
        requirement = db.scalar(
            select(Requirement).where(Requirement.id == rid, Requirement.project_id == pid)
        )
        if not requirement:
            raise HTTPException(404, "需求不存在")
        text = requirement_text(requirement, db)
        enriched = requirement_enrich.enrich_requirement(requirement.title, text, rid, pid)
        applied = requirement_enrich.apply_enrichment(rid, pid, enriched, db)
        return ok({"total": 1, "results": [applied]})

    # 批量：后台任务
    task = task_runner.dispatch(
        pid,
        f"需求补全 · {len(ids)} 条主需求",
        "补全",
        "系统",
        kind="requirement_enrich",
        payload={"requirementIds": ids, "userId": user.id},
    )
    return ok({"taskId": task["id"], "total": len(ids), "async": True})


@router.post("/requirements/enrich/draft")
def enrich_requirement_draft(
    body: EnrichDraftRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """生成单条需求补全草稿：关联项目知识库检索业务要点，返回可编辑内容，不写库。"""
    from .. import requirement_enrich
    from ..llm_config import current_user_id

    current_user_id.set(user.id)
    requirement = db.scalar(
        select(Requirement).where(
            Requirement.id == body.requirementId, Requirement.project_id == pid
        )
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    text = requirement_text(requirement, db)
    try:
        enriched = requirement_enrich.enrich_requirement(
            requirement.title,
            text,
            body.requirementId,
            pid,
            kb_id=body.kbId,
            top_k=max(1, min(body.topK, 10)),
        )
    except (LLMUnavailable, LLMError) as exc:
        raise HTTPException(503, str(exc)) from exc
    return ok({"requirementId": body.requirementId, **enriched})


@router.post("/requirements/enrich/apply")
def apply_requirement_enrichment(
    body: EnrichApplyRequest,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """保存用户编辑后的补全内容；只有用户显式点击确认写入才会修改需求文档。"""
    from .. import requirement_enrich

    requirement = db.scalar(
        select(Requirement).where(
            Requirement.id == body.requirementId, Requirement.project_id == pid
        )
    )
    if not requirement:
        raise HTTPException(404, "需求不存在")
    enriched = requirement_enrich.normalize_enrichment(body.model_dump())
    if not enriched["businessRules"] and not enriched["acceptance"]:
        raise HTTPException(400, "补全内容不能为空")
    applied = requirement_enrich.apply_enrichment(body.requirementId, pid, enriched, db)
    return ok(applied)


@router.post("/requirements/review")
def review_requirements(
    body: ReviewScope,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """需求质量评估入口：跑需求评审 Agent 的 4 个 Skill 维度，写回评估记录。

    - 单条（requirementId）：同步评估，立即返回结果（前端「重新评估」按钮）；
    - 批量（requirementIds 多值，或空=全部 main 需求）：后台任务异步执行，
      逐条推进进度（前端任务悬浮窗实时显示百分比），不再阻塞请求。

    同一项目同时只允许一个评估在跑，重复触发返回 409。
    """
    from .. import requirement_review
    from ..agent_registry import record_agent_run
    from ..llm_config import current_user_id

    # 同步路由在 worker 线程运行，async middleware 设置的 contextvar 不会跨线程传播，
    # 需在此（同一线程内）手动注入，供下游 chat_json 按当前用户解析 LLM 配置。
    _ctx_token = current_user_id.set(user.id)

    # 解析目标需求
    ids: list[str] = []
    if body.requirementIds:
        ids = list(body.requirementIds)
    elif body.requirementId:
        ids = [body.requirementId]
    else:
        ids = [
            r.id
            for r in db.scalars(
                select(Requirement).where(Requirement.project_id == pid, Requirement.kind == "main")
            ).all()
        ]

    is_batch = len(ids) != 1

    lock = _review_lock(pid)
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "该项目已有评估任务在进行中，请等待完成后再试")
    try:
        if is_batch:
            # 批量：派发后台任务，立即返回任务 id；锁由后台 executor 在 finally 释放
            task = task_runner.dispatch(
                pid,
                f"需求质量评估 · {len(ids)} 条主需求",
                "评估",
                "系统",
                kind="requirement_review",
                payload={"requirementIds": ids, "userId": user.id},
            )
            return ok({"taskId": task["id"], "total": len(ids), "async": True})

        # ---- 单条：同步评估，保持原行为（快速返回）----
        results: list[dict[str, Any]] = []
        for rid in ids:
            requirement = db.scalar(
                select(Requirement).where(Requirement.id == rid, Requirement.project_id == pid)
            )
            if not requirement:
                results.append({"requirementId": rid, "status": "not_found"})
                continue
            text = requirement_text(requirement, db)
            if len(text) < 20:
                results.append(
                    {"requirementId": rid, "title": requirement.title, "status": "too_short"}
                )
                continue

            try:
                result = requirement_review.evaluate_requirement(requirement.title, text, pid=pid)
                record = requirement_review.save_review(rid, pid, requirement.title, result)
                # 工具留痕：反映真实执行——engine 规则走 rule_check，ai 规则走 model_call
                _tools = _review_tool_ids(result)
                record_agent_run(
                    agent_id="agent-requirementreview",
                    skill_id=",".join(d["skillId"] for d in requirement_review.REVIEW_DIMENSIONS),
                    tool_ids=_tools,
                    model_info={"mode": "ai"},
                    input_summary=f"需求评审 {rid}",
                    result_summary=(
                        f"综合 {result['score']} 分（{result['grade']}），"
                        f"问题 {result['stats']['total']} 项"
                    ),
                    status="ok",
                    human_review_status="pending",
                )
                results.append(
                    {
                        "requirementId": rid,
                        "title": requirement.title,
                        "status": "ok",
                        "review": requirement_review.to_compact(record),
                    }
                )
            except (LLMUnavailable, LLMError) as exc:
                record_agent_run(
                    agent_id="agent-requirementreview",
                    skill_id=None,
                    tool_ids=["doc_parse", "rule_check"],
                    model_info={"mode": "ai"},
                    input_summary=f"需求评审 {rid}",
                    result_summary=f"评估失败：{exc}",
                    status="error",
                    human_review_status="pending",
                )
                results.append(
                    {"requirementId": rid, "title": requirement.title, "status": "error", "error": str(exc)}
                )

        return ok({"total": len(ids), "results": results})
    finally:
        # 单条路径在此释放锁；批量路径已 return，锁由 executor finally 释放，这里不会重复执行
        if not is_batch:
            lock.release()


@router.get("/requirements/review/results")
def review_results(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """查询项目下所有需求评估记录（最新在前，摘要不含完整维度明细）。"""
    from .. import requirement_review

    records = requirement_review.list_reviews(pid)
    return ok([requirement_review.to_compact(r) for r in records])


@router.get("/requirements/review/overview")
def review_overview_route(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """项目级质量评估概览：整体评分、等级/判定分布、四维度健康度、问题分布、待整改清单。"""
    from .. import requirement_review

    return ok(requirement_review.review_overview(pid))


@router.get("/requirements/{requirement_id}/review")
def requirement_review_result(
    requirement_id: str,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """查询单条需求最新一次评估的完整结果。"""
    from .. import requirement_review

    record = requirement_review.latest_review(requirement_id, pid)
    if not record:
        raise HTTPException(404, "该需求暂无评估记录")
    return ok(record)


# ---------------- testcases ----------------
_CASE_SUMMARY_FIELDS = (
    "id", "projectId", "title", "module", "type", "priority", "status", "version",
    "caseType", "requirementId", "relatedRequirementIds", "relatedApi", "designMethod",
    "sourceSection", "feature", "source", "owner", "updatedAt", "archived",
    "automationImplementation", "automationVerification", "automationFeasibility",
)


def _case_summary(item: dict[str, Any]) -> dict[str, Any]:
    """列表摘要：不返回脚本/请求响应/断言全文，避免列表一次传输数 MB。"""
    row = {key: item.get(key) for key in _CASE_SUMMARY_FIELDS}
    last = item.get("lastRun")
    if isinstance(last, dict):
        row["lastRun"] = {key: last.get(key) for key in (
            "at", "verdict", "mode", "http", "durationMs", "detail",
            "assertionsPassed", "uiAssertionCount",
        ) if last.get(key) is not None}
    else:
        row["lastRun"] = None
    row["hasScript"] = bool(item.get("script"))
    if row.get("caseType") == "api":
        case_automation.sync_api_automation(row)
    return row


@router.get("/testcases")
def list_testcases(
    requirementId: str | None = None,
    section: str | None = None,
    includeArchived: bool = False,
    requirementScope: str = "current",
    view: str = "full",
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """用例列表。默认只返回在册用例。

    去重合并把 294 条副本标了 `archived`，它们仍然留在库里（可回滚、可溯源），
    但列表/导出默认不展示——否则人一打开还是 363 条，去重等于白做。
    需要看全量时传 includeArchived=true。

    requirementId + section 为「本需求 + 本章节」的精准过滤：需求维度和章节维度
    同时生效，不会混进其他需求的用例，也不会混进同需求其他章节的用例。
    """
    items = store.all("testCases", pid)
    # 摘要视图只读：不回填、不生成脚本，避免列表请求产生写放大。
    if view != "summary":
        # 惰性回填用例来源证据与指纹（幂等）；旧数据首次读取后即具备来源字段
        for index, item in enumerate(items):
            doc = case_origin.backfill_case(item)
            if doc.get("caseType") == "api" and str(doc.get("relatedApi") or "").strip() and not doc.get("script"):
                try:
                    from .. import api_case_script
                    doc["script"] = api_case_script.to_pytest(doc)
                except Exception:  # noqa: BLE001 —— 脚本生成失败不影响列表
                    pass
            doc = case_automation.sync_api_automation(doc)
            if doc != item:
                store.put("testCases", doc["id"], doc)
                items[index] = doc
    if not includeArchived:
        items = [item for item in items if not item.get("archived")]
    if requirementId:
        from ..trusted_case_generation import requirement_scope_ids
        # 主需求默认包含后代；子需求仍可通过 current 保持精确范围。
        root = db.scalar(select(Requirement).where(
            Requirement.id == requirementId, Requirement.project_id == pid
        ))
        if not root:
            raise HTTPException(404, "需求不存在")
        try:
            effective_scope = "descendants" if requirementScope == "current" and root.kind == "main" else requirementScope
            scope_ids = requirement_scope_ids(db, pid, requirementId, effective_scope)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        items = [
            item for item in items
            if item.get("requirementId") in scope_ids
            or item.get("sourceRequirementId") in scope_ids
            or bool(set(item.get("relatedRequirementIds") or []) & scope_ids)
        ]
    if section:
        if section not in case_sections.SECTION_CN:
            raise HTTPException(400, f"未知的章节: {section}")
        items = [item for item in items if item.get("sourceSection") == section]
    if view == "summary":
        rows = [_case_summary(item) for item in items]
        return ok({"items": rows, "total": len(rows), "view": "summary"})
    return ok(items)


@router.get("/testcases/detail/{case_id}")
def get_testcase_detail(case_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """用例详情：列表摘要不携带脚本与完整证据，编辑/详情按需读取完整文档。"""
    return ok(must_doc("testCases", case_id, pid))


@router.post("/testcases")
def create_testcase(
    body: TestCaseCreate,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    items = store.all("testCases", pid)
    case = {
        "id": f"TC-{next_numeric_id(items, 'id', 'TC')}",
        "projectId": pid,
        **body.model_dump(),
        "status": "草稿",
        "version": "v1",
        "updatedAt": now_label(),
    }
    if not case.get("sourceSection"):
        inferred = case_sections.infer_section(case)
        if inferred:
            case["sourceSection"] = inferred
    case = case_origin.derive_request_from_steps(case)
    case = case_origin.backfill_case(case)
    if case.get("caseType") == "api" and str(case.get("relatedApi") or "").strip():
        try:
            from .. import api_case_script
            case["script"] = api_case_script.to_pytest(case)
        except Exception:  # noqa: BLE001 —— 脚本生成失败不应阻断用例保存
            pass
    case = case_automation.sync_api_automation(case)
    store.put("testCases", case["id"], case)
    return ok(case)


@router.put("/testcases/{case_id}")
def update_testcase(
    case_id: str,
    body: TestCaseUpdate,
    pid: str = Depends(project_reviewer_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    case = must_doc("testCases", case_id, pid)
    old_expected = str(case.get("expected") or "")
    patch = body.model_dump(exclude_unset=True)
    # expectedNote 只用于沉淀经验，不写入用例字段。
    expected_note = str(patch.pop("expectedNote", "") or "")
    case.update({key: value for key, value in patch.items() if value is not None})
    case["projectId"] = pid
    case["updatedAt"] = now_label()
    if any(key in patch for key in ("assertions", "relatedApi", "expected", "type", "designMethod", "title")):
        case["fingerprint"] = case_origin.fingerprint(case)
        case["manualEdited"] = True
    case = case_origin.derive_request_from_steps(case)
    case = case_origin.backfill_case(case)
    if case.get("caseType") == "api" and str(case.get("relatedApi") or "").strip():
        try:
            from .. import api_case_script
            case["script"] = api_case_script.to_pytest(case)
        except Exception:  # noqa: BLE001 —— 脚本生成失败不应阻断用例保存
            pass
    case = case_automation.sync_api_automation(case)
    store.put("testCases", case_id, case)
    # 人工修正预期结果后沉淀为经验，供后续生成用例参考（同值重复保存不重复记录）。
    lesson = None
    if "expected" in patch and str(case.get("expected") or "") != old_expected:
        lesson = case_experience.record_correction(
            pid, case, old_expected, str(case.get("expected") or ""),
            note=expected_note, actor=user.name,
        )
    return ok({**case, "expectedLesson": lesson} if lesson else case)


@router.get("/testcases/experience")
def list_case_experience(
    requirementId: str = "",
    module: str = "",
    relatedApi: str = "",
    limit: int = 20,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """预期修正经验列表：供用例详情/生成页展示，按接口 > 需求 > 模块排序。"""
    return ok(case_experience.query(
        pid, requirement_id=requirementId, module=module,
        related_api=relatedApi, limit=limit,
    ))


@router.delete("/testcases/{case_id}")
def delete_testcase(case_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    must_doc("testCases", case_id, pid)
    store.delete("testCases", case_id)
    return ok(None)


def _execution_status(verdict: str) -> str:
    return {
        "通过": "通过", "已执行": "通过", "不符": "失败", "失败": "失败",
        "无法执行": "错误", "跳过": "已停止", "不支持": "已停止", "阻塞": "已停止",
    }.get(str(verdict or ""), "错误")


def _record_execution(
    pid: str,
    case: dict[str, Any],
    *,
    execution_type: str,
    trigger: str,
    verdict: str,
    detail: str = "",
    request: Any = None,
    response: Any = None,
    assertions: Any = None,
    exec_log: Any = None,
    elapsed_ms: int = 0,
    http: Any = None,
    code: Any = None,
    review: Any = None,
    middleware_results: Any = None,
    db_result: Any = None,
) -> dict[str, Any]:
    """单次执行落一条执行记录（单用例/场景/套件共用字段）。"""
    status = _execution_status(verdict)
    passed = 1 if status == "通过" else 0
    skipped = 1 if status == "已停止" else 0
    title = str(case.get("title") or case.get("id") or "")
    record = {
        "id": uid("R"), "projectId": pid,
        "name": f"{execution_type} · {title}", "executionType": execution_type,
        "trigger": trigger, "status": status, "targetName": title,
        "passed": passed, "total": 1, "skipped": skipped,
        "duration": f"{max(1, int((elapsed_ms or 0) / 1000))}s",
        "durationMs": int(elapsed_ms or 0),
        "time": datetime.now().strftime("%H:%M"), "createdAt": now_label(),
        "startedAt": now_label(),
        "result": "成功" if status == "通过" else ("已停止" if status == "已停止" else "失败"),
        "failures": [] if status == "通过" else [{
            "case": title, "error": detail, "caseId": case.get("id"), "category": "",
        }],
        "clusters": {},
        "details": [{
            "caseId": case.get("id"), "title": title, "verdict": verdict,
            "endpoint": case.get("relatedApi") or case.get("target") or "",
            "protocol": case.get("protocol") or "http",
            "scenarioId": case.get("id") if execution_type == "场景" else "",
            "detail": detail, "http": http, "code": code,
            "request": request, "response": response,
            "assertions": assertions or [], "execLog": exec_log or [],
            "elapsedMs": elapsed_ms, "review": review,
            "middlewareResults": middleware_results or [],
            "dbResult": db_result,
        }],
    }
    store.put("reports", record["id"], record)
    return record


@router.post("/testcases/{case_id}/refresh-db-check")
def refresh_db_check(
    case_id: str,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """按当前接口契约重新生成 DB 校验 SQL/模式（列表接口改为 COUNT 数量校验）。"""
    from .. import api_case_gen

    case = must_doc("testCases", case_id, pid)
    related = str(case.get("relatedApi") or "")
    match = re.match(r"(GET|POST|PUT|DELETE|PATCH)\s+(\S+)", related)
    if not match:
        raise HTTPException(400, "用例没有可解析的被测接口")
    method, path = match.group(1).upper(), match.group(2)
    api = db.scalar(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.method == method, TraceApi.path == path))
    if not api:
        raise HTTPException(404, "接口未在扫描资产中登记")
    tables = api_case_gen.tables_of_api(db, pid, api.id)
    if method == "GET":
        sql, verify = api_case_gen._consistency_db(api, tables)
    else:
        body_fields = (api.request_schema or {}).get("bodyFields") or []
        sql, verify = api_case_gen._write_db(True, tables, body_fields)
    if not sql:
        raise HTTPException(400, "该接口没有关联表，无法生成数据库校验")
    case["dbCheck"] = sql
    case["verifyDb"] = verify
    case["updatedAt"] = now_label()
    store.put("testCases", case_id, case)
    return ok({"dbCheck": sql, "verifyDb": verify, "message": "已按接口契约刷新数据库校验"})


def _case_last_run(outcome: dict[str, Any]) -> dict[str, Any]:
    """统一单次/批量/suite 的 lastRun 证据形状，避免批量执行丢失断言与响应。"""
    return case_evidence.last_run(outcome)


def _execute_case(case: dict[str, Any], *, pid: str, env, schema_lookup, force: bool = False) -> dict[str, Any]:
    """执行单条用例：优先匹配执行器插件，缺省走内置 API 引擎。"""
    from ..executors import registry
    protocol = str(case.get("protocol") or "http").lower()
    if protocol != "http":
        adapter = protocols.get(protocol)
        if adapter is None or not adapter.available():
            report = {"verdict": "无法执行", "detail": f"协议 {protocol} 适配器不可用"}
            report["mode"] = protocol
            report["executor"] = {"key": protocol, "label": protocol, "framework": protocol}
        else:
            report = protocols.invoke(case, env=env, force=force)
            report["mode"] = protocol
            report["executor"] = {"key": protocol, "label": adapter.label, "framework": protocol}
    else:
        plugin = registry.for_case(case)
        if plugin and plugin.key != "api":
            try:
                report = plugin.run(case, env=env, force=force, delay_ms=300, project_id=pid)
            except Exception as exc:  # noqa: BLE001 —— 插件异常转为执行失败，不 500
                report = {"verdict": "无法执行", "detail": f"{plugin.label}执行异常：{exc}"}
            report["mode"] = plugin.key
            report["executor"] = {"key": plugin.key, "label": plugin.label, "framework": plugin.framework}
        else:
            report = run_api_case(case, schema_lookup=schema_lookup, force=force, env=env, project_id=pid)
            report["mode"] = "api"
            report["executor"] = {"key": "api", "label": "API 接口执行", "framework": "httpx"}
    failure_cause.annotate([report], source=report.get("mode") or "api")
    return report


def _read_only(case: dict[str, Any]) -> bool:
    method = str(case.get("relatedApi") or "").strip().split(" ")[0].upper()
    return method in {"GET", "HEAD"}


def _filter_cases(cases: list[dict[str, Any]], filters: dict[str, Any] | None) -> list[dict[str, Any]]:
    """按模块/优先级/类型/最近结果/关键字/接口/需求/显式 ID 筛选可执行 API 用例。"""
    spec = filters or {}
    wanted = set(spec.get("caseIds") or [])
    keyword = str(spec.get("keyword") or "").strip().lower()
    selected = []
    for case in cases:
        if case.get("archived"):
            continue
        if not (case.get("caseType") == "api" or (case.get("relatedApi") or "").strip()):
            continue
        if wanted and case.get("id") not in wanted:
            continue
        if spec.get("module") and spec["module"] not in {case.get("module"), case.get("feature")}:
            continue
        if spec.get("priority") and case.get("priority") != spec["priority"]:
            continue
        if spec.get("type") and case.get("type") != spec["type"]:
            continue
        if spec.get("relatedApi") and case.get("relatedApi") != spec["relatedApi"]:
            continue
        if spec.get("requirementId") and spec["requirementId"] not in {
                case.get("requirementId"), case.get("sourceRequirementId"), *(case.get("relatedRequirementIds") or [])}:
            continue
        if spec.get("lastVerdict"):
            verdict = (case.get("lastRun") or {}).get("verdict", "")
            if spec["lastVerdict"] == "未运行":
                if case.get("lastRun"):
                    continue
            elif verdict != spec["lastVerdict"]:
                continue
        if keyword:
            haystack = " ".join(str(case.get(key) or "") for key in
                                ("id", "title", "module", "feature", "story", "relatedApi", "designMethod"))
            if keyword not in haystack.lower():
                continue
        selected.append(case)
    return selected


@router.post("/testcases/{case_id}/run")
def run_testcase(
    case_id: str,
    body: CaseRunRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """运行用例。API 用例打到真实 shang-pivot 后端执行；功能用例记录人工执行结果。"""
    case = must_doc("testCases", case_id, pid)
    case_type = case.get("caseType") or ("api" if case.get("relatedApi") else "functional")

    def schema_lookup(path: str, method: str) -> dict[str, Any] | None:
        """按契约查请求体结构；追溯表未创建时降级为无契约（不阻断执行）。"""
        try:
            row = db.scalar(
                select(TraceApi).where(
                    TraceApi.project_id == pid, TraceApi.path == path, TraceApi.method == method)
            )
            schema = (row.request_schema or None) if row else None
            return attach_db_field_limits(schema, pid, db)
        except Exception:  # noqa: BLE001 —— 契约缺失不应让整批执行失败
            db.rollback()
            return None

    if case_type == "functional":
        # 功能测试用例：人工按步骤执行，记录结论
        if not body.manualVerdict:
            return ok({"mode": "manual", "case": case,
                       "message": "功能测试用例需人工按步骤执行，请在执行面板记录结果"})
        case["lastRun"] = {
            "at": now_label(), "mode": "manual", "verdict": body.manualVerdict,
            "note": body.manualNote or "", "executor": user.name,
        }
        store.put("testCases", case_id, case)
        _record_execution(
            pid, case, execution_type="单用例", trigger="手动",
            verdict=body.manualVerdict, detail=body.manualNote or "",
        )
        return ok({"mode": "manual", "lastRun": case["lastRun"], "case": case})

    # API 测试用例：真实执行（目标环境按项目解析，见 environments.get_env）
    # 旧版生成的列表 DB 校验先按当前契约刷新，避免 {{response.*}} 渲染 NULL 造成假失败
    case = refresh_stale_db_check(pid, case, db)
    # 经执行器 SPI 选取插件（api/webui/pytest 可插拔），缺省回退内置 api 执行
    env = (environments.get_env_by_id(pid, body.envId) if body.envId else None) or environments.get_env(pid)
    report = _execute_case(case, pid=pid, env=env, schema_lookup=schema_lookup, force=body.force)
    # 执行失败自动提缺陷草稿（地基二两阶段提交：人工确认才转正，同因去重）
    if report.get("verdict") in ("不符", "无法执行"):
        draft = defect_service.create_draft(
            pid,
            title=f"{case.get('title', case_id)} 执行失败",
            source="执行失败",
            trigger=user.name,
            case_id=case_id,
            requirement_id=case.get("requirementId", ""),
            environment=env.base_url,
            detail=report.get("detail", ""),
            evidence={
                "verdict": report.get("verdict"),
                "http": (report.get("actual") or {}).get("http"),
                "code": (report.get("actual") or {}).get("code"),
                "traceId": report.get("traceId", ""),
                "execLog": report.get("execLog") or [],
                # B3：git 分支/提交/作者 + 失败方法代码片段（敏感项目可通过配置关闭）
                **git_context.failure_context(pid, case),
            },
        )
        report["draftId"] = draft.get("id", "")
        if draft.get("externalBug"):
            report["externalBug"] = draft["externalBug"]
    case["lastRun"] = _case_last_run(report)
    case = case_automation.sync_api_automation(case)
    store.put("testCases", case_id, case)
    # 单次运行也进入报告历史，保证证据可追溯（此前只有套件执行写报告）
    doc = api_report.create_report(
        pid, name=f"单用例 · {case.get('title', case_id)}", trigger="case", operator=user.name,
        environment={"baseUrl": env.base_url}, filter_spec={"caseId": case_id},
        results=[api_report.build_result(case, report)],
        execution={"executionType": "单用例", "trigger": "手动", "targetName": case.get("title", case_id),
                   "status": _execution_status(str(report.get("verdict", "")))})
    report["reportId"] = doc["id"]
    report["lastRun"] = case["lastRun"]
    return ok(report)


@router.get("/testcases/engines")
def available_engines(_: User = Depends(get_current_user)) -> dict[str, Any]:
    """返回用例生成引擎及可用性，供前端决定默认引擎与提示。"""
    key = settings.llm_api_key or ""
    placeholder = (not key) or len(key) < 20 or "xxx" in key.lower() or key in {"sk-", "your-key", "test-key"}
    return ok({
        "engines": [
            {
                "value": "internal", "label": "系统内部逻辑",
                "available": True,
                "desc": "基于 PRD 业务规则、负面清单与追溯链本地生成，无需外部 API",
            },
            {
                "value": "external", "label": "外部 AI API",
                "available": not placeholder,
                "desc": f"调用外部大模型（{settings.llm_model}）生成" if not placeholder
                        else "未配置有效的 LLM_API_KEY，当前不可用",
            },
            {
                "value": "agent", "label": "测试工程师 AGENT",
                "available": True,
                "desc": "资深测试工程师方法论驱动：等价类/边界值/状态迁移/并发幂等/安全/数据一致性七类设计，基于 PRD 与真实接口契约建模",
            },
        ],
        "externalReady": not placeholder,
        "model": settings.llm_model,
    })


def _load_skill_context(pid: str, requirement_id: str) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """读取需求、证据与已有用例；只做证据采集，不调用任何历史生成引擎。"""
    import psycopg

    from agents import case_agent, prd_agent

    old_case, old_prd = case_agent.PROJECT, prd_agent.PROJECT
    try:
        with psycopg.connect(prd_agent.dsn()) as conn:
            cur = conn.cursor()
            case_agent.PROJECT = prd_agent.PROJECT = pid
            reqs = prd_agent.load_requirements(cur, requirement_id)
            if not reqs:
                raise HTTPException(404, f"需求不存在: {requirement_id}")
            analysis = case_agent.SeniorTestEngineerAgent(cur, project_id=pid).analyze(reqs[0])
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"用例生成材料读取失败：{exc}") from exc
    finally:
        case_agent.PROJECT, prd_agent.PROJECT = old_case, old_prd

    from ..trusted_case_generation import requirement_scope_ids

    with SessionLocal() as session:
        root = session.scalar(select(Requirement).where(
            Requirement.id == requirement_id, Requirement.project_id == pid
        ))
        scope = "descendants" if root and root.kind == "main" else "current"
        scope_ids = requirement_scope_ids(session, pid, requirement_id, scope)
    existing = [
        case for case in store.all("testCases", pid)
        if not case.get("archived") and (
            case.get("requirementId") in scope_ids
            or case.get("sourceRequirementId") in scope_ids
            or bool(set(case.get("relatedRequirementIds") or []) & scope_ids)
        )
    ]
    return reqs[0], analysis, existing


def _reject_agent_version(body: AgentCaseGenerateRequest) -> None:
    if body.requirementVersionId is not None:
        raise HTTPException(400, "Agent 生成/预览不支持固定需求版本，请使用 /testcases/generate")


@router.post("/testcases/agent/generate")
def agent_generate_cases(
    body: AgentCaseGenerateRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """统一由平台内置 test-case-designer 生成测试用例草稿。"""
    _reject_agent_version(body)
    from ..skills.registry import SkillUnavailable
    from ..testcase_design.service import generate_drafts

    def _run(_task: dict[str, Any]) -> dict[str, Any]:
        if not body.requirementId:
            raise HTTPException(400, "生成用例需要指定需求")
        req, analysis, existing = _load_skill_context(pid, body.requirementId)
        try:
            result = generate_drafts(
                req, analysis, existing, pid, body.includeTitles)
        except SkillUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if body.dryRun:
            return {
                "message": f"预览完成（未落库）：可新增 {result['generated']} 条",
                "totalCases": result["generated"],
                "skillVersion": result["skillVersion"],
                "qualityReport": result["qualityReport"],
            }
        return _persist_skill_drafts(pid, result)

    result = task_service.record(
        pid,
        "AI 生成用例 · 测试用例设计器",
        "生成",
        user.name,
        _run,
        kind="agent_generate_cases",
        payload={"requirementId": body.requirementId, "includeTitles": body.includeTitles,
                 "dryRun": body.dryRun},
        describe=lambda r: r["message"],
    )
    return ok(result)


def _persist_skill_drafts(pid: str, result: dict[str, Any]) -> dict[str, Any]:
    """Write generated drafts with deterministic TC- ids and platform scope."""
    import psycopg

    from agents import case_agent, prd_agent

    drafts = result.get("drafts") or []
    if not drafts:
        return {
            "message": result.get("message") or "没有可新增的用例",
            "output": "",
            "totalCases": 0,
            "skillVersion": result.get("skillVersion"),
            "qualityReport": result.get("qualityReport"),
        }
    with psycopg.connect(prd_agent.dsn()) as conn:
        cur = conn.cursor()
        seq = case_agent.next_case_number(cur)
        ids = []
        for draft in drafts:
            case_id = f"TC-{seq}"
            seq += 1
            record = {**draft, "id": case_id, "updatedAt": None}
            cur.execute(
                """INSERT INTO documents (collection, doc_id, seq, data)
                   VALUES ('testCases', %s,
                           (SELECT coalesce(max(seq),0)+1 FROM documents WHERE collection='testCases'),
                           %s::jsonb)""",
                (case_id, json.dumps(record, ensure_ascii=False, default=str)),
            )
            ids.append(case_id)
        conn.commit()
    return {
        "message": result.get("message") or "用例草稿已生成",
        "output": "",
        "totalCases": len(ids),
        "draftIds": ids,
        "skillVersion": result.get("skillVersion"),
        "skillSha256": result.get("skillSha256"),
        "sourceLevel": result.get("sourceLevel"),
        "qualityReport": result.get("qualityReport"),
    }


@router.post("/testcases/agent/preview")
def agent_preview_cases(
    body: AgentCaseGenerateRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """补充生成前的 dry-run 去重预览：统一调用平台内置 Skill。"""
    _reject_agent_version(body)
    from ..skills.registry import SkillUnavailable
    from ..testcase_design.service import build_preview

    if not body.requirementId:
        raise HTTPException(400, "补充生成需要指定需求")
    req, analysis, existing = _load_skill_context(pid, body.requirementId)
    try:
        preview = build_preview(req, analysis, existing, pid, body.includeTitles)
    except SkillUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"用例去重预览失败：{exc}") from exc
    preview.pop("fresh", None)
    return ok(preview)


@router.post("/testcases/generate")
def generate_cases(
    body: GenerateCasesRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    engine_name = "内部逻辑" if body.engine == "internal" else f"外部AI·{body.model or '默认'}"
    if body.requirementVersionId is not None:
        engine_name = "已批准需求版本"
    drafts = task_service.record(
        pid,
        f"AI 生成用例 · {engine_name}",
        "生成",
        user.name,
        lambda _task: _dispatch_case_generation(body, pid, user.name, db),
        kind="generate_cases",
        payload=body.model_dump(),
        describe=_describe_case_generation,
    )
    return ok(drafts)


def _dispatch_case_generation(
    body: GenerateCasesRequest, pid: str, owner: str, db: Session,
) -> dict[str, Any] | list[dict[str, Any]]:
    if body.requirementVersionId is None:
        return _generate_cases_impl(body, pid, owner, db)
    try:
        result = generate_from_version(
            db, pid, body.requirementVersionId, owner, uid("GEN"),
            requirement_id=body.requirementId,
        )
        result.update(persist_drafts(db, pid, result["drafts"]))
        return result
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def _describe_case_generation(result: Any) -> str:
    if isinstance(result, dict):
        return f"新增 {len(result['created'])} 条草稿，复用 {len(result['reused'])} 条，跳过 {len(result['skipped'])} 个测试点"
    return f"生成 {len(result)} 条用例草稿"


def _generate_cases_impl(
    body: GenerateCasesRequest,
    pid: str,
    owner_name: str,
    db: Session,
) -> list[dict[str, Any]]:
    context = body.source
    requirement = None
    if body.requirementId:
        requirement = db.scalar(select(Requirement).where(
            Requirement.id == body.requirementId, Requirement.project_id == pid
        ))
        if not requirement:
            raise HTTPException(404, "需求不存在")
        context = requirement_text(requirement, db)

    # 关联需求（含主需求）：既作为生成上下文，也写入用例的关联字段
    related_ids = list(dict.fromkeys(
        ([body.requirementId] if body.requirementId else []) + list(body.relatedRequirementIds)
    ))
    related_titles: dict[str, str] = {}
    if related_ids:
        rows = db.execute(
            select(Requirement.id, Requirement.title).where(Requirement.id.in_(related_ids))
        ).all()
        related_titles = {r[0]: r[1] for r in rows}
        if related_titles:
            context += "\n\n关联需求：\n" + "\n".join(
                f"- {rid}: {title}" for rid, title in related_titles.items())

    # 追溯图谱增强（P2 检索出口）：接口契约/读写表/代码位置/上下游需求，
    # 断言以此为准，防止模型臆造接口与字段；检索失败降级为无图谱上下文
    if body.trace:
        try:
            from .. import trace_search
            query = (requirement.title if requirement else "") or body.source[:80]
            trace_ctx = trace_search.search_graph(
                db, pid, query, max_tokens=body.traceTokens)
            if trace_ctx["text"]:
                context += (
                    "\n\n追溯图谱（接口契约/读写表/代码位置，断言以此为准，不要臆造）：\n"
                    + trace_ctx["text"])
        except Exception:  # noqa: BLE001
            import logging
            logging.getLogger("testing").warning(
                "追溯图谱检索失败，按无图谱上下文生成", exc_info=True)

    # PRD：内部引擎的核心输入；外部引擎也可作为增强上下文
    prd_doc = None
    if body.requirementId:
        row = db.execute(text(
            "SELECT doc FROM requirement_prd WHERE requirement_id=:rid AND project_id=:pid"
        ), {"rid": body.requirementId, "pid": pid}).fetchone()
        if row:
            prd_doc = row[0]

    lessons_text = case_experience.prompt_block(
        pid, requirement_id=body.requirementId or "",
        module=(requirement.title if requirement else ""))
    if lessons_text:
        context += ("\n\n本项目历史预期修正经验（生成 expected 时必须参考，"
                    "避免重复错误）：\n" + lessons_text)

    if body.engine == "internal":
        drafts = local_generate(
            title=requirement.title if requirement else body.source,
            module_hint=related_titles.get(body.requirementId, ""),
            strategies=body.strategies,
            prd_doc=prd_doc,
            context=context,
        )
        engine_label = "内部逻辑"
    else:
        # 外部 AI：把 PRD 的负面清单与业务规则作为增强上下文注入
        if prd_doc and body.rag:
            s = prd_doc.get("sections", {})
            rules = "\n".join(f"- {r.get('text', '')}" for r in s.get("businessRules", []))
            negs = "\n".join(f"- [{n.get('id')}] {n.get('scenario', '')}"
                             for n in s.get("exceptions", []))
            context += f"\n\n业务规则：\n{rules}\n\n已知负面场景：\n{negs}"
        strategies_cn = "、".join(body.strategies)
        try:
            drafts = generate_testcases(
                f"{body.source}（引擎=外部AI，模型={body.model or 'default'}，策略={strategies_cn}）",
                context,
            )
        except LLMUnavailable as exc:
            raise HTTPException(503, f"外部 AI 不可用：{exc}。可切换到「内部逻辑」引擎。") from exc
        except LLMError as exc:
            raise HTTPException(
                502, f"外部 AI 调用失败（{exc}）。请在生成配置中切换到「系统内部逻辑」引擎。"
            ) from exc
        engine_label = f"外部AI·{body.model or '默认'}"

    # 按策略过滤（外部模型可能不严格遵循，这里强制对齐勾选的策略）
    wanted = {STRATEGY_CN.get(s, s) for s in body.strategies}
    drafts = [d for d in drafts if not wanted or d.get("type") in wanted] or drafts
    # 同接口已有预期修正经验时，生成草稿直接采用修正后的预期。
    case_experience.apply_expected_lessons(pid, drafts)

    start = next_numeric_id(store.all("testCases", pid), "id", "TC")
    from ..agent_registry import record_agent_run
    record_agent_run(
        agent_id="agent-testcasegeneration",
        skill_id="test-case-generation",
        tool_ids=["case_manage"],
        model_info={"engine": engine_label},
        input_summary=f"用例生成 需求 {body.requirementId or '手动输入'}",
        result_summary=f"生成 {len(drafts)} 条用例草稿",
        status="ok",
        human_review_status="pending",
    )
    return [
        {
            "id": f"TC-{start + index}",
            "projectId": pid,
            **draft,
            "source": engine_label,
            "requirementId": body.requirementId or "",
            "relatedRequirementIds": related_ids,
            "relatedRequirementTitles": [related_titles.get(r, r) for r in related_ids],
            "owner": owner_name,
            "status": "草稿",
            "version": "v1",
            "updatedAt": now_label(),
        }
        for index, draft in enumerate(drafts)
    ]


@router.post("/testcases/review")
def submit_review(
    body: ReviewSubmit,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    cases = store.all("testCases", pid)
    for draft in body.cases:
        existing = next(
            (case for case in cases if case.get("module") == draft.get("module") and case.get("title") == draft.get("title")),
            None,
        )
        if existing:
            case_id = existing["id"]
            existing.update({key: value for key, value in draft.items() if key != "id"})
            existing["status"] = "待评审"
            existing["projectId"] = pid
            existing["updatedAt"] = now_label()
            store.put("testCases", case_id, existing)
        else:
            case_id = str(draft.get("id") or uid("TC"))
            store.put("testCases", case_id, {
                **draft, "id": case_id, "projectId": pid, "status": "待评审", "updatedAt": now_label(),
            })
        if not store.get("reviews", case_id, pid):
            store.put("reviews", case_id, {
                "caseId": case_id,
                "projectId": pid,
                "title": draft.get("title", ""),
                "status": "待评审",
                "comments": [{
                    "id": uid("C"), "author": user.name, "content": "AI 生成草稿已提交评审",
                    "time": now_label(), "action": "提交评审",
                }],
            })
    return ok(len(body.cases))


@router.get("/testcases/reviews")
def review_queue(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("reviews", pid))


@router.post("/testcases/reviews/{case_id}")
def review_case(
    case_id: str,
    body: ReviewDecision,
    pid: str = Depends(project_reviewer_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    review = must_doc("reviews", case_id, pid)
    review["status"] = body.action
    review.setdefault("comments", []).append({
        "id": uid("C"), "author": user.name, "content": body.comment or (
            "同意，覆盖完整" if body.action == "通过" else "请补充异常场景"
        ), "time": now_label(), "action": body.action,
    })
    store.put("reviews", case_id, review)
    case = store.get("testCases", case_id, pid)
    if case:
        case["status"] = body.action
        store.put("testCases", case_id, case)
    from ..agent_registry import record_agent_run, latest_agent_run, update_agent_run_review
    # 用例评审本身是 TestAnalysis Agent 的一次调用
    record_agent_run(
        agent_id="agent-testanalysis",
        skill_id="test-scope-analysis",
        tool_ids=["req_parse"],
        model_info={},
        input_summary=f"用例评审 {case_id}",
        result_summary=f"评审结论：{body.action}",
        status="ok",
        human_review_status="approved" if body.action == "通过" else "rejected",
    )
    # 若该用例由 AI 生成，联动把生成记录的审核状态同步（按需求 id 精确匹配）
    if case and str(case.get("source", "")).startswith(("内部逻辑", "外部AI")):
        rid = case.get("requirementId") or ""
        gen_run = latest_agent_run(
            "agent-testcasegeneration", skill_id="test-case-generation",
            requirement_id=rid if rid else None,
        )
        if gen_run and gen_run.get("humanReviewStatus") == "pending":
            update_agent_run_review(gen_run["id"], "approved" if body.action == "通过" else "rejected")
    return ok(store.all("reviews", pid))


class CaseTransition(BaseModel):
    to: str  # 待评审 / 通过 / 驳回
    comment: str = ""


@router.post("/testcases/{case_id}/transition")
def transition_case(
    case_id: str,
    body: CaseTransition,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """用例状态直转（外层一键操作，不走编辑表单）：
    提交评审（草稿/失败/驳回 → 待评审，自动建评审单）；通过/驳回（待评审 → 终态，评审者）。
    """
    case = must_doc("testCases", case_id, pid)
    current = case.get("status", "草稿")
    if body.to == "待评审":
        if current not in ("草稿", "失败", "驳回", "通过"):
            raise HTTPException(409, f"当前状态「{current}」不能提交评审")
        case["status"] = "待评审"
        case["updatedAt"] = now_label()
        store.put("testCases", case_id, case)
        if not store.get("reviews", case_id, pid):
            store.put("reviews", case_id, {
                "caseId": case_id, "projectId": pid, "title": case.get("title", ""),
                "status": "待评审",
                "comments": [{"id": uid("C"), "author": user.name,
                              "content": body.comment or "提交评审", "time": now_label(),
                              "action": "提交评审"}],
            })
        return ok({"status": "待评审"})
    if body.to in ("通过", "驳回"):
        if project_role(pid, user, db) not in (ROLE_ADMIN, ROLE_REVIEWER) and user.role != ROLE_ADMIN:
            raise HTTPException(403, "仅评审者可通过/驳回用例")
        if current != "待评审":
            raise HTTPException(409, f"当前状态「{current}」不能评审（需先提交评审）")
        review = store.get("reviews", case_id, pid) or {
            "caseId": case_id, "projectId": pid, "title": case.get("title", ""),
            "status": "待评审", "comments": [],
        }
        review["status"] = body.to
        review.setdefault("comments", []).append({
            "id": uid("C"), "author": user.name,
            "content": body.comment or ("同意，覆盖完整" if body.to == "通过" else "请补充异常场景"),
            "time": now_label(), "action": body.to,
        })
        store.put("reviews", case_id, review)
        case["status"] = body.to if body.to == "通过" else "失败"
        case["updatedAt"] = now_label()
        store.put("testCases", case_id, case)
        return ok({"status": case["status"]})
    raise HTTPException(400, f"不支持的目标状态：{body.to}")


@router.get("/testcases/export.xlsx")
def export_cases(pid: str = Depends(project_scope)) -> StreamingResponse:
    # 导出只给在册用例：把 294 条副本一起导出，评审方分不清哪条是原始用例
    buffer = export_testcases([c for c in store.all("testCases", pid) if not c.get("archived")])
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="testcases.xlsx"'},
    )


@router.post("/testcases/import.xlsx")
async def import_cases(
    file: UploadFile = File(...),
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"文件超过 {settings.max_upload_mb}MB")
    try:
        items, errors = import_testcases(content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    existing = {case["id"]: case for case in store.all("testCases", pid)}
    created = updated = 0
    for item in items:
        case_id = item.get("id")
        if case_id and case_id in existing:
            existing[case_id].update({**item, "projectId": pid, "updatedAt": now_label()})
            existing[case_id]["id"] = case_id
            store.put("testCases", case_id, existing[case_id])
            updated += 1
        else:
            new_id = case_id if case_id and case_id not in existing else f"TC-{next_numeric_id(store.all('testCases', pid), 'id', 'TC')}"
            store.put("testCases", new_id, {
                **item, "id": new_id, "projectId": pid, "source": "Excel 导入",
                "owner": "", "status": item.get("status") or "待评审", "version": "v1",
                "updatedAt": now_label(),
            })
            created += 1
    return ok({"created": created, "updated": updated, "errors": errors})


# ---------------- api testing ----------------
def _trace_api_evidence(pid: str, db: Session | None = None) -> tuple[dict[str, dict], dict[str, dict]]:
    """加载项目扫描证据：按 trace id 与归一后的 method+path 双索引。"""
    if db is None:
        with SessionLocal() as session:
            return _trace_api_evidence(pid, session)
    rows = db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()
    by_id: dict[str, dict] = {}
    by_key: dict[str, dict] = {}
    for row in rows:
        evidence = {
            "id": row.id, "method": row.method, "path": row.path, "service": row.service,
            "summary": row.summary, "status": row.status,
            "requestSchema": row.request_schema or {}, "responseSchema": row.response_schema or {},
            "authRequirement": row.auth_requirement or "",
            "updatedAt": row.updated_at.strftime("%Y-%m-%d %H:%M") if row.updated_at else "",
        }
        by_id[row.id] = evidence
        by_key[api_assets.endpoint_key(row.method, row.path)] = evidence
    return by_id, by_key


def _lazy_backfill_api_def(item: dict[str, Any], by_id: dict[str, dict], by_key: dict[str, dict]) -> dict[str, Any]:
    """旧记录补齐来源证据；能按 traceId 或 method+path 关联扫描证据时一并回填契约。"""
    trace = by_id.get(str(item.get("traceId") or "")) or by_key.get(
        api_assets.endpoint_key(str(item.get("method") or ""), str(item.get("path") or "")))
    doc = api_assets.backfill_api_def(item, trace)
    if trace and not doc.get("traceId"):
        doc["traceId"] = trace["id"]
    return doc


@router.get("/api-defs")
def list_api_defs(pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    items = store.all("apiDefs", pid)
    by_id, by_key = _trace_api_evidence(pid, db)
    result: list[dict[str, Any]] = []
    for item in items:
        if item.get("mergedInto"):
            continue
        doc = _lazy_backfill_api_def(item, by_id, by_key)
        if doc != item:
            store.put("apiDefs", doc["id"], doc)
        result.append(doc)
    return ok(result)


@router.post("/api-defs")
def create_api_def(body: ApiDefCreate, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    key = api_assets.endpoint_key(body.method, body.path)
    existing = next((doc for doc in store.all("apiDefs", pid)
                     if not doc.get("mergedInto")
                     and api_assets.endpoint_key(str(doc.get("method") or ""), str(doc.get("path") or "")) == key), None)
    if existing:
        item, changes = api_assets.merge_endpoint(existing, {
            "method": body.method, "path": body.path, "summary": body.name, "status": "启用",
            "module": body.module, "service": body.module, "source": "手工", "sourceType": "HUMAN",
            "sources": [api_assets.make_source_ref("HUMAN", ref_id=existing.get("id", ""), label="手工")],
        }, policy="apply_all")
        store.put("apiDefs", item["id"], item)
        api_versions.record_version(pid, item, trigger="manual_edit")
        return ok({**item, "merged": True, "changes": changes})
    api_id = uid("API")
    item, _ = api_assets.merge_endpoint(None, {
        "id": api_id, "projectId": pid, "method": body.method, "path": body.path,
        "summary": body.name, "status": "启用", "source": "手工", "module": body.module,
        "catalogPath": body.module, "service": body.module, "creator": "", "sourceType": "HUMAN",
        "sources": [api_assets.make_source_ref("HUMAN", ref_id=api_id, label="手工")],
    })
    store.put("apiDefs", api_id, item)
    api_versions.record_version(pid, item, trigger="manual_edit")
    return ok({**item, "merged": False, "changes": []})


class CatalogRenameRequest(BaseModel):
    fromPath: str = ""
    toPath: str = ""


class ApiCatalogCreate(BaseModel):
    path: str = ""


class ApiCatalogOrderItem(BaseModel):
    path: str = ""
    order: int = 0


class ApiCatalogOrderRequest(BaseModel):
    items: list[ApiCatalogOrderItem] = []


class DuplicateMergeRequest(BaseModel):
    targetId: str = ""
    sourceId: str = ""


def _normalize_catalog(value: str) -> str:
    parts = [part.strip() for part in str(value or "").replace(" / ", "/").split("/") if part.strip()]
    return "/".join(parts)


def _ensure_catalog(pid: str, path: str) -> dict[str, Any]:
    """确保目录及所有父目录存在，空目录也能在树中展示。"""
    normalized = _normalize_catalog(path)
    if not normalized:
        raise HTTPException(400, "目录不能为空")
    existing = next((item for item in store.all("apiCatalogs", pid)
                     if item.get("path") == normalized), None)
    if existing:
        return existing
    parts = normalized.split("/")
    for index in range(1, len(parts) + 1):
        current = "/".join(parts[:index])
        if not any(item.get("path") == current for item in store.all("apiCatalogs", pid)):
            doc = {"id": uid("CAT"), "projectId": pid, "path": current,
                   "order": index, "createdAt": now_label()}
            store.put("apiCatalogs", doc["id"], doc)
    return next(item for item in store.all("apiCatalogs", pid) if item.get("path") == normalized)


@router.get("/api-catalogs")
def list_api_catalogs(pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = store.all("apiCatalogs", pid)
    items.sort(key=lambda item: (int(item.get("order") or 0), str(item.get("path") or "")))
    return ok(items)


@router.post("/api-catalogs")
def create_api_catalog(body: ApiCatalogCreate, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok(_ensure_catalog(pid, body.path))


@router.post("/api-catalogs/order")
def reorder_api_catalogs(
    body: ApiCatalogOrderRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """保存目录手工顺序；同一层级由前端传入 order。"""
    updated = 0
    for item in body.items:
        if not item.path.strip():
            continue
        doc = _ensure_catalog(pid, item.path)
        doc["order"] = int(item.order)
        store.put("apiCatalogs", doc["id"], doc)
        updated += 1
    return ok({"updated": updated})


@router.post("/api-defs/catalog/rename")
def rename_api_catalog(
    body: CatalogRenameRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """重命名/合并人工目录；同步代码来源不会覆盖 catalogPath。"""
    source = _normalize_catalog(body.fromPath)
    target = _normalize_catalog(body.toPath)
    if not source or not target:
        raise HTTPException(400, "源目录与目标目录不能为空")
    if source == target:
        return ok({"updated": 0, "from": source, "to": target})
    updated = 0
    for item in store.all("apiDefs", pid):
        if item.get("mergedInto"):
            continue
        catalog = _normalize_catalog(str(item.get("catalogPath") or item.get("module") or "未归类"))
        if catalog != source and not catalog.startswith(source + "/"):
            continue
        item["catalogPath"] = target + catalog[len(source):]
        item.setdefault("fieldSources", {})["catalogPath"] = "HUMAN"
        item["updatedAt"] = now_label()
        store.put("apiDefs", item["id"], item)
        updated += 1
    catalog_updated = 0
    for item in store.all("apiCatalogs", pid):
        path = _normalize_catalog(str(item.get("path") or ""))
        if path == source or path.startswith(source + "/"):
            item["path"] = target + path[len(source):]
            store.put("apiCatalogs", item["id"], item)
            catalog_updated += 1
    _ensure_catalog(pid, target)
    return ok({"updated": updated, "catalogUpdated": catalog_updated, "from": source, "to": target})


@router.get("/api-defs/duplicates")
def list_api_duplicates(pid: str = Depends(project_scope)) -> dict[str, Any]:
    docs = [doc for doc in store.all("apiDefs", pid) if not doc.get("mergedInto")]
    groups = api_assets.duplicate_groups(docs)
    items = []
    for group in groups:
        items.append({
            "method": group["method"], "signature": group["signature"],
            "items": [{
                "id": doc.get("id"), "method": doc.get("method"), "path": doc.get("path"),
                "summary": doc.get("summary"), "catalogPath": doc.get("catalogPath") or doc.get("module"),
                "service": doc.get("service"), "sources": doc.get("sources") or [],
            } for doc in group["items"]],
        })
    return ok({"total": len(items), "groups": items})


@router.post("/api-defs/duplicates/merge")
def merge_api_duplicates(
    body: DuplicateMergeRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    if not body.targetId or not body.sourceId or body.targetId == body.sourceId:
        raise HTTPException(400, "请选择两个不同的接口")
    target = must_doc("apiDefs", body.targetId, pid)
    source = must_doc("apiDefs", body.sourceId, pid)
    if target.get("mergedInto") or source.get("mergedInto"):
        raise HTTPException(400, "接口已合并，不能重复操作")
    merged, changes = api_assets.merge_endpoint(target, source, policy="merge_contract")
    merged["sources"] = api_assets.merge_sources(target.get("sources"), source.get("sources"))
    aliases = list(dict.fromkeys([
        *(target.get("aliases") or []), source.get("path"), *(source.get("aliases") or []),
    ]))
    merged["aliases"] = [alias for alias in aliases if alias and alias != merged.get("path")]
    merged["updatedAt"] = now_label()
    store.put("apiDefs", target["id"], merged)
    api_versions.record_version(pid, merged, trigger="merge")
    source["mergedInto"] = target["id"]
    source["status"] = "已合并"
    source["updatedAt"] = now_label()
    store.put("apiDefs", source["id"], source)
    return ok({"target": merged, "sourceId": source["id"], "changes": changes})


@router.post("/api-defs/catalog/auto-preview")
def preview_auto_catalog(pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = []
    for doc in store.all("apiDefs", pid):
        if doc.get("mergedInto"):
            continue
        current = _normalize_catalog(str(doc.get("catalogPath") or doc.get("module") or ""))
        suggested = api_assets.suggest_catalog(doc)
        if suggested and suggested != current:
            items.append({
                "id": doc.get("id"), "method": doc.get("method"), "path": doc.get("path"),
                "summary": doc.get("summary") or "", "from": current, "to": suggested,
            })
    return ok({"total": len(items), "items": items})


@router.post("/api-defs/catalog/auto-apply")
def apply_auto_catalog(pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    updated = 0
    for doc in store.all("apiDefs", pid):
        if doc.get("mergedInto"):
            continue
        current = _normalize_catalog(str(doc.get("catalogPath") or doc.get("module") or ""))
        suggested = api_assets.suggest_catalog(doc)
        if not suggested or suggested == current:
            continue
        doc["catalogPath"] = suggested
        doc.setdefault("fieldSources", {})["catalogPath"] = "AUTO"
        doc["updatedAt"] = now_label()
        store.put("apiDefs", doc["id"], doc)
        _ensure_catalog(pid, suggested)
        updated += 1
    return ok({"updated": updated})


class ApiSyncRequest(BaseModel):
    policy: str = "merge_contract"


class SpecGenerateCasesRequest(BaseModel):
    endpointKeys: list[str] = []
    requirementId: str = ""


def _scan_incoming(row: TraceApi) -> dict[str, Any]:
    """把一条扫描证据转成台账合并输入。"""
    updated = row.updated_at.strftime("%Y-%m-%d %H:%M") if row.updated_at else ""
    stale = row.status == "stale"
    return {
        "method": row.method.upper(), "path": row.path, "summary": row.summary or "",
        "service": row.service or "", "module": row.service or "未分组",
        "requestSchema": row.request_schema or {}, "responseSchema": row.response_schema or {},
        "authRequirement": row.auth_requirement or "",
        "source": "代码扫描", "sourceType": "CODE_SCAN",
        "sources": [api_assets.make_source_ref(
            "CODE_SCAN", ref_id=row.id,
            label=f"代码扫描 · {row.service or ''}".strip(" ·"),
            version=updated, at=updated, status="stale" if stale else "active")],
        "stale": stale, "lastSeenAt": updated,
    }


def _sync_plan(pid: str, db: Session) -> list[dict[str, Any]]:
    """计算扫描证据与台账的差异，不写回。"""
    docs = [doc for doc in store.all("apiDefs", pid) if not doc.get("mergedInto")]
    by_key = {
        api_assets.endpoint_key(str(doc.get("method") or ""), str(doc.get("path") or "")): doc
        for doc in docs
    }
    rows = db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        incoming = _scan_incoming(row)
        key = api_assets.endpoint_key(row.method, row.path)
        existing = by_key.get(key)
        changes: list[dict[str, Any]] = []
        if not existing:
            status = "created"
        else:
            changes = api_assets.diff_endpoint(existing, incoming)
            locked = set(existing.get("lockedFields") or [])
            conflict = any(change.get("field") in locked for change in changes)
            service_source = (existing.get("fieldSources") or {}).get("service") or existing.get("primarySource")
            if (existing.get("service") and incoming.get("service")
                    and existing["service"] != incoming["service"]
                    and api_assets.source_type_of(service_source) == "HUMAN"):
                conflict = True
            if row.status == "stale":
                status = "unchanged" if existing.get("stale") else "stale"
            elif conflict:
                status = "conflict"
            elif changes:
                status = "updated"
            else:
                status = "unchanged"
        items.append({
            "key": key,
            "status": status,
            "changes": changes,
            "existingId": existing.get("id") if existing else None,
            "existing": existing,
            "incoming": incoming,
        })
    return items


def _apply_sync(pid: str, plan: list[dict[str, Any]], policy: str) -> dict[str, Any]:
    counts = {"created": 0, "updated": 0, "stale": 0, "conflict": 0, "unchanged": 0, "skipped": 0}
    applied: list[dict[str, Any]] = []
    for item in plan:
        status = item["status"]
        existing = item.get("existing")
        incoming = item["incoming"]
        if status == "created":
            api_id = uid("API")
            doc, _ = api_assets.merge_endpoint(None, {
                **incoming, "id": api_id, "projectId": pid, "creator": "",
            })
            code_ref = next((ref for ref in doc.get("sources") or [] if ref.get("type") == "CODE_SCAN"), {})
            if code_ref.get("refId"):
                doc["traceId"] = code_ref["refId"]
            store.put("apiDefs", api_id, doc)
            api_versions.record_version(pid, doc, trigger="code_sync")
            counts["created"] += 1
            applied.append({"key": item["key"], "status": status, "id": api_id})
            continue
        if policy == "add_only":
            counts["skipped"] += 1
            applied.append({"key": item["key"], "status": "skipped", "id": item.get("existingId")})
            continue
        if status == "conflict" and policy != "apply_all":
            counts["conflict"] += 1
            applied.append({"key": item["key"], "status": "conflict", "id": item.get("existingId")})
            continue
        merged, _ = api_assets.merge_endpoint(existing, incoming, policy)
        if status == "stale":
            merged["stale"] = True
        code_ref = next((ref for ref in merged.get("sources") or [] if ref.get("type") == "CODE_SCAN"), {})
        if code_ref.get("refId") and not merged.get("traceId"):
            merged["traceId"] = code_ref["refId"]
        if merged != existing:
            store.put("apiDefs", merged["id"], merged)
            api_versions.record_version(pid, merged, trigger="code_sync")
        counts[status if status in counts else "updated"] += 1
        applied.append({"key": item["key"], "status": status, "id": merged.get("id")})
    return {**counts, "total": len(plan), "items": applied}


@router.post("/api-defs/sync-preview")
def preview_api_defs_sync(pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    """同步预览：只计算新增/更新/失效/冲突/未变化，不写回。"""
    plan = _sync_plan(pid, db)
    counts = {"created": 0, "updated": 0, "stale": 0, "conflict": 0, "unchanged": 0}
    for item in plan:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return ok({
        "counts": counts,
        "total": len(plan),
        "items": [{
            "key": item["key"], "status": item["status"], "changes": item["changes"],
            "existingId": item["existingId"],
            "summary": item["incoming"].get("summary") or "",
            "service": item["incoming"].get("service") or "",
            "method": item["incoming"].get("method"),
            "path": item["incoming"].get("path"),
        } for item in plan],
    })


@router.post("/api-defs/sync-apply")
def apply_api_defs_sync(
    body: ApiSyncRequest,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """应用扫描同步：add_only 只补新增，merge_contract 合并字段，apply_all 覆盖全部非锁定字段。"""
    if body.policy not in ("add_only", "merge_contract", "apply_all"):
        raise HTTPException(400, f"未知同步策略：{body.policy}")
    plan = _sync_plan(pid, db)
    return ok(_apply_sync(pid, plan, body.policy))


@router.delete("/api-defs/{api_id}")
def delete_api_def(api_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    doc = must_doc("apiDefs", api_id, pid)
    deleted = {**doc, "status": "已删除"}
    api_versions.record_version(pid, deleted, trigger="delete", force_initial=True)
    store.delete("apiDefs", api_id)
    return ok(None)


@router.post("/api-defs/import")
def import_api_defs(body: ImportYaml, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    parsed = parse_openapi(body.yaml)
    if not parsed:
        raise HTTPException(400, "未从 YAML 中解析到接口定义")
    docs = [doc for doc in store.all("apiDefs", pid) if not doc.get("mergedInto")]
    by_key = {
        api_assets.endpoint_key(str(doc.get("method") or ""), str(doc.get("path") or "")): doc
        for doc in docs
    }
    # 同一份 YAML 重复导入使用同一来源引用，避免来源证据重复
    ref_id = f"openapi-paste:{hashlib.sha1(body.yaml.encode('utf-8')).hexdigest()[:12]}"
    created: list[dict[str, Any]] = []
    merged: list[dict[str, Any]] = []
    for item in parsed:
        incoming = {
            "method": item["method"], "path": item["path"],
            "summary": item["summary"] or "导入接口", "status": "待调试",
            "source": "OpenAPI 导入", "sourceType": "SPEC",
            "module": body.module, "service": body.module,
            "requestSchema": item.get("requestSchema") or item.get("request_schema") or {},
            "responseSchema": item.get("responseSchema") or item.get("response_schema") or {},
            "authRequirement": item.get("authRequirement") or item.get("auth_requirement") or "",
            "sources": [api_assets.make_source_ref(
                "SPEC", ref_id=ref_id, label=f"OpenAPI 粘贴 · {body.module}", version=ref_id)],
        }
        key = api_assets.endpoint_key(item["method"], item["path"])
        existing = by_key.get(key)
        if existing:
            doc, changes = api_assets.merge_endpoint(existing, incoming, "merge_contract")
            store.put("apiDefs", doc["id"], doc)
            api_versions.record_version(pid, doc, trigger="spec_import")
            merged.append({**doc, "changes": changes})
        else:
            record, _ = api_assets.merge_endpoint(None, {
                **incoming, "id": uid("API"), "projectId": pid, "creator": "",
            })
            store.put("apiDefs", record["id"], record)
            api_versions.record_version(pid, record, trigger="spec_import")
            by_key[key] = record
            created.append(record)
    return ok({
        "created": created,
        "merged": merged,
        "createdCount": len(created),
        "mergedCount": len(merged),
    })


@router.post("/api-defs/sync-trace")
def sync_api_defs_from_trace(
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """把代码扫描出的接口（trace_apis）同步进接口管理（兼容入口）。

    - 先计算预览差异，再按默认 `add_only` 应用：只补新增，不覆盖已有字段；
    - 保留旧返回字段 `created/skipped/total`，并新增 `updated/stale/conflict/unchanged` 计数；
    - 需要更新服务归属或契约时，改用 `/api-defs/sync-preview` + `/api-defs/sync-apply`。
    """
    plan = _sync_plan(pid, db)
    result = _apply_sync(pid, plan, "add_only")
    active_total = sum(1 for item in plan if not item["incoming"].get("stale"))
    return ok({
        "created": result["created"],
        "skipped": max(0, active_total - result["created"]),
        "total": active_total,
        "updated": result["updated"],
        "stale": result["stale"],
        "conflict": result["conflict"],
        "unchanged": result["unchanged"],
        "policy": "add_only",
    })


# ---------------- 接口规范资产 ----------------
SPEC_TYPES = ("Swagger/OpenAPI", "Postman Collection", "RAML", "API Blueprint", "其他")
SPEC_MAX_BYTES = 10 * 1024 * 1024
SPEC_SUFFIXES = {".json", ".yaml", ".yml"}


@router.get("/api-specs")
def list_api_specs(pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = store.all("apiSpecs", pid)
    items.sort(key=lambda item: str(item.get("createdAt") or ""), reverse=True)
    return ok(items)


@router.get("/api-specs/{spec_id}")
def get_api_spec(spec_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(must_doc("apiSpecs", spec_id, pid))


def _merge_spec_endpoints(pid: str, spec: dict[str, Any]) -> tuple[int, int]:
    """把规范端点合并进接口台账；同一规范重复解析不产生重复接口。"""
    docs = [doc for doc in store.all("apiDefs", pid) if not doc.get("mergedInto")]
    by_key = {
        api_assets.endpoint_key(str(doc.get("method") or ""), str(doc.get("path") or "")): doc
        for doc in docs
    }
    spec_id = str(spec.get("id") or "")
    version = f"v{spec.get('version') or 1}"
    parsed_at = str(spec.get("parsedAt") or now_label())
    created = merged = 0
    for endpoint in spec.get("endpoints") or []:
        tags = [str(tag) for tag in (endpoint.get("tags") or []) if tag]
        incoming = {
            "method": endpoint.get("method") or "GET",
            "path": endpoint.get("path") or "/",
            "summary": endpoint.get("summary") or "",
            "module": tags[0] if tags else str(spec.get("name") or "规范导入"),
            "service": "",
            "requestSchema": endpoint.get("requestSchema") or {},
            "responseSchema": endpoint.get("responseSchema") or {},
            "authRequirement": endpoint.get("authRequirement") or "",
            "source": "规范", "sourceType": "SPEC",
            "sources": [api_assets.make_source_ref(
                "SPEC", ref_id=spec_id, label=f"规范 · {spec.get('name') or spec_id}",
                version=version, at=parsed_at)],
        }
        key = api_assets.endpoint_key(incoming["method"], incoming["path"])
        existing = by_key.get(key)
        if existing:
            doc, _ = api_assets.merge_endpoint(existing, incoming, "merge_contract")
            doc["specIds"] = list(dict.fromkeys([*(doc.get("specIds") or []), spec_id]))
            store.put("apiDefs", doc["id"], doc)
            api_versions.record_version(pid, doc, trigger="spec_import")
            merged += 1
        else:
            doc, _ = api_assets.merge_endpoint(None, {
                **incoming, "id": uid("API"), "projectId": pid, "creator": "",
            })
            doc["specIds"] = [spec_id]
            store.put("apiDefs", doc["id"], doc)
            api_versions.record_version(pid, doc, trigger="spec_import")
            by_key[key] = doc
            created += 1
    return created, merged


def _parse_api_spec_executor(task: dict[str, Any], report) -> str:
    """规范解析任务：读取文件 → 解析 → 回写状态与端点清单。"""
    pid = task["projectId"]
    spec_id = str((task.get("payload") or {}).get("specId") or "")
    doc = store.get("apiSpecs", spec_id, pid)
    if not doc:
        return "规范不存在或已被删除"
    doc["status"] = "处理中"
    doc["error"] = ""
    store.put("apiSpecs", spec_id, doc)
    report(10, "开始解析规范")
    file_path = UPLOAD_ROOT / str(doc.get("fileRef") or "")
    if not file_path.exists():
        doc.update({"status": "处理失败", "error": "规范文件不存在，请重新上传", "parsedAt": now_label()})
        store.put("apiSpecs", spec_id, doc)
        return "解析失败：规范文件不存在"
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        doc.update({"status": "处理失败", "error": f"读取规范文件失败：{exc}", "parsedAt": now_label()})
        store.put("apiSpecs", spec_id, doc)
        return f"解析失败：{exc}"
    from .. import api_spec_parser

    endpoints, error = api_spec_parser.parse_spec_text(text, str(doc.get("type") or ""))
    if error:
        doc.update({"status": "处理失败", "error": error, "parsedAt": now_label()})
        store.put("apiSpecs", spec_id, doc)
        return f"解析失败：{error}"
    parsed_at = now_label()
    next_version = int(doc.get("version") or 1) + 1
    doc.update({
        "status": "处理完成", "error": "", "endpoints": endpoints,
        "endpointCount": len(endpoints), "parsedAt": parsed_at, "version": next_version,
    })
    created, merged = _merge_spec_endpoints(pid, doc)
    doc.update({"createdCount": created, "mergedCount": merged})
    store.put("apiSpecs", spec_id, doc)
    report(90, f"解析出 {len(endpoints)} 个端点，新增 {created}，合并 {merged}")
    return f"解析完成：{len(endpoints)} 个端点（新增 {created} / 合并 {merged}）"


@router.post("/api-specs")
async def upload_api_spec(
    file: UploadFile = File(...),
    name: str = Form(""),
    description: str = Form(""),
    type: str = Form("Swagger/OpenAPI"),
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """上传规范文件并登记；解析由后台任务完成（2.2）。"""
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in SPEC_SUFFIXES:
        raise HTTPException(400, "仅支持 .json / .yaml / .yml 文件")
    if type not in SPEC_TYPES:
        raise HTTPException(400, f"不支持的规范类型：{type}")
    content = await file.read()
    if len(content) > SPEC_MAX_BYTES:
        raise HTTPException(400, "规范文件不能超过 10MB")
    try:
        content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(400, "规范文件必须是 UTF-8 编码") from exc
    spec_id = uid("SPEC")
    target_dir = UPLOAD_ROOT / "api-specs"
    target_dir.mkdir(parents=True, exist_ok=True)
    file_ref = f"api-specs/{spec_id}{suffix}"
    (UPLOAD_ROOT / file_ref).write_bytes(content)
    doc = {
        "id": spec_id, "projectId": pid,
        "name": (name or Path(filename).stem or "未命名规范").strip(),
        "description": description.strip(), "type": type,
        "fileName": filename, "size": len(content), "fileRef": file_ref,
        "status": "待处理", "error": "", "endpointCount": 0, "endpoints": [],
        "version": 1, "createdAt": now_label(), "parsedAt": "",
    }
    store.put("apiSpecs", spec_id, doc)
    task = task_runner.dispatch(
        pid, f"规范解析 · {doc['name']}", "接口规范", user.name,
        kind="api_spec_parse", payload={"specId": spec_id},
    )
    doc["taskId"] = task["id"]
    store.put("apiSpecs", spec_id, doc)
    return ok(doc)


@router.post("/api-specs/{spec_id}/parse")
def reparse_api_spec(
    spec_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    doc = must_doc("apiSpecs", spec_id, pid)
    doc.update({"status": "待处理", "error": ""})
    store.put("apiSpecs", spec_id, doc)
    task = task_runner.dispatch(
        pid, f"规范解析 · {doc.get('name') or spec_id}", "接口规范", user.name,
        kind="api_spec_parse", payload={"specId": spec_id},
    )
    doc["taskId"] = task["id"]
    store.put("apiSpecs", spec_id, doc)
    return ok(task)


def _select_spec_endpoints(spec: dict[str, Any], endpoint_keys: list[str]) -> list[dict[str, Any]]:
    endpoints = list(spec.get("endpoints") or [])
    wanted = {api_assets.endpoint_key(*key.split(" ", 1)) for key in endpoint_keys if " " in key}
    if wanted:
        endpoints = [
            endpoint for endpoint in endpoints
            if api_assets.endpoint_key(str(endpoint.get("method") or ""), str(endpoint.get("path") or "")) in wanted
        ]
    return endpoints


def _build_spec_case_candidates(
    pid: str,
    spec: dict[str, Any],
    endpoints: list[dict[str, Any]],
    requirement_id: str,
    user_name: str,
    trace_keys: set[str],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    from .. import api_case_gen, api_case_script

    spec_id = str(spec.get("id") or "")
    version = f"v{spec.get('version') or 1}"
    candidates: list[dict[str, Any]] = []
    evidence_counts = {"triangulated": 0, "dual": 0, "single": 0}
    for endpoint in endpoints:
        api = case_origin.spec_endpoint_as_api(spec, endpoint)
        key = api_assets.endpoint_key(api.method, api.path)
        has_code = key in trace_keys
        evidence = case_origin.check_evidence(
            has_requirement=bool(requirement_id), has_code=has_code, has_spec=True)
        drafts = api_case_gen.gen_for_api(api, requirement_id)
        tags = [str(tag) for tag in (endpoint.get("tags") or []) if tag]
        basis = ["api_spec"] + (["code_contract"] if has_code else []) + (["requirement"] if requirement_id else [])
        refs = [{
            "type": "api_spec", "refId": spec_id,
            "label": f"规范 · {spec.get('name') or spec_id}", "version": version,
        }]
        if has_code:
            refs.append({"type": "endpoint", "refId": key, "label": f"{api.method} {api.path}", "version": ""})
        if requirement_id:
            refs.append({"type": "requirement", "refId": requirement_id,
                         "label": f"需求 {requirement_id}", "version": ""})
        for draft in drafts:
            doc = {
                "projectId": pid, "module": tags[0] if tags else str(spec.get("name") or "规范导入"),
                "title": draft["title"], "type": draft["kind"], "priority": draft["priority"],
                "precondition": draft.get("precondition", ""), "steps": draft.get("steps") or [],
                "expected": draft.get("expected", ""), "assertions": draft.get("assertions") or [],
                "verify": f"依据：接口规范 {spec.get('name') or spec_id} {version}",
                "dbCheck": draft.get("dbCheck", ""), "verifyDb": draft.get("verifyDb") or {},
                "caseType": "api", "relatedApi": draft["relatedApi"],
                "designMethod": draft.get("designMethod", ""),
                "source": "接口文档生成", "sourceType": "SPEC", "origin": "api_spec",
                "specIds": [spec_id], "basis": basis, "evidence": evidence["level"],
                "sourceRefs": refs, "sync": {"state": "synced", "changedLayers": [], "sourceVersion": version},
                "status": "草稿", "version": "v1", "owner": user_name, "updatedAt": now_label(),
            }
            if draft.get("needsTestData"):
                doc["needsTestData"] = True
            if draft.get("requestQuery"):
                doc["requestQuery"] = draft["requestQuery"]
            doc["script"] = api_case_script.to_pytest(doc)
            evidence_counts[evidence["level"]] = evidence_counts.get(evidence["level"], 0) + 1
            candidates.append(doc)
    return candidates, evidence_counts


def _spec_generation_result(
    pid: str,
    spec: dict[str, Any],
    endpoint_keys: list[str],
    requirement_id: str,
    user_name: str,
    db: Session,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    endpoints = _select_spec_endpoints(spec, endpoint_keys)
    if not endpoints:
        raise HTTPException(400, "所选端点不存在")
    trace_keys = {
        api_assets.endpoint_key(row.method, row.path)
        for row in db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()
    }
    candidates, evidence_counts = _build_spec_case_candidates(
        pid, spec, endpoints, requirement_id, user_name, trace_keys)
    plan = case_origin.plan_generation(candidates, store.all("testCases", pid))
    created: list[dict[str, Any]] = []
    if not dry_run:
        for item in plan["new"]:
            case_id = f"TC-{next_numeric_id(store.all('testCases', pid), 'id', 'TC')}"
            doc = {**item, "id": case_id}
            store.put("testCases", case_id, doc)
            created.append(doc)
    planned = [{
        "title": item["title"], "relatedApi": item["relatedApi"],
        "evidence": item["evidence"], "module": item.get("module") or "",
    } for item in plan["new"]]
    action = "将新增" if dry_run else "新增"
    return {
        "created": created,
        "planned": planned,
        "createdCount": len(created),
        "plannedCount": len(planned),
        "skipped": plan["skipped"],
        "skippedCount": len(plan["skipped"]),
        "suspects": plan["suspects"],
        "suspectCount": len(plan["suspects"]),
        "evidenceCounts": evidence_counts,
        "message": (
            f"{action} {len(planned)} 条，跳过重复 {len(plan['skipped'])} 条，"
            f"疑似补充 {len(plan['suspects'])} 条"
        ),
    }


@router.post("/api-specs/{spec_id}/generate-cases")
def generate_cases_from_spec(
    spec_id: str,
    body: SpecGenerateCasesRequest | None = None,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """从规范端点生成 API 用例草稿：按指纹去重，标注证据强度。"""
    spec = must_doc("apiSpecs", spec_id, pid)
    if spec.get("status") != "处理完成":
        raise HTTPException(400, "规范尚未解析完成，请先完成解析")
    if not spec.get("endpoints"):
        raise HTTPException(400, "规范中没有可生成用例的端点")
    return ok(_spec_generation_result(
        pid, spec, body.endpointKeys if body else [], (body.requirementId if body else "") or "",
        user.name, db, dry_run=False,
    ))


class GeneratePreviewRequest(BaseModel):
    specId: str = ""
    endpointKeys: list[str] = []
    requirementId: str = ""


class CaseSyncRequest(BaseModel):
    specId: str = ""
    caseIds: list[str] = []
    policy: str = "append_missing"


@router.post("/testcases/generate-preview")
def preview_generated_cases(
    body: GeneratePreviewRequest,
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """生成预检（dry-run）：当前支持接口文档来源，返回将新增/跳过/疑似补充。"""
    if not body.specId:
        raise HTTPException(400, "预览暂只支持接口文档来源，请提供 specId")
    spec = must_doc("apiSpecs", body.specId, pid)
    if spec.get("status") != "处理完成":
        raise HTTPException(400, "规范尚未解析完成，请先完成解析")
    if not spec.get("endpoints"):
        raise HTTPException(400, "规范中没有可生成用例的端点")
    return ok(_spec_generation_result(
        pid, spec, body.endpointKeys, body.requirementId, "", db, dry_run=True,
    ))


def _case_spec_ref(case: dict[str, Any]) -> dict[str, Any] | None:
    for ref in case.get("sourceRefs") or []:
        if ref.get("type") == "api_spec":
            return ref
    return None


def _assertion_signature(assertion: Any) -> str:
    if isinstance(assertion, dict):
        return "|".join(str(assertion.get(key) or "") for key in ("type", "expression", "expected"))
    return str(assertion)


def _case_sync_plan(pid: str, spec_id: str, case_ids: list[str]) -> list[dict[str, Any]]:
    """计算用例与来源规范的差异；只处理带 api_spec 来源证据的用例。"""
    from .. import api_case_gen

    wanted = set(case_ids or [])
    plan: list[dict[str, Any]] = []
    for case in store.all("testCases", pid):
        if wanted and case.get("id") not in wanted:
            continue
        ref = _case_spec_ref(case)
        if not ref:
            continue
        ref_spec_id = str(ref.get("refId") or "")
        if spec_id and ref_spec_id != spec_id:
            continue
        spec = store.get("apiSpecs", ref_spec_id, pid)
        endpoint = None
        if spec:
            key = case_origin.endpoint_of(case)
            endpoint = next((
                item for item in (spec.get("endpoints") or [])
                if api_assets.endpoint_key(str(item.get("method") or ""), str(item.get("path") or "")) == key
            ), None)
        current_version = f"v{spec.get('version') or 1}" if spec else ""
        known_version = str((case.get("sync") or {}).get("sourceVersion") or ref.get("version") or "")
        if not spec or not endpoint:
            plan.append({
                "caseId": case.get("id"), "title": case.get("title") or "",
                "status": "orphaned", "approved": case.get("status") == "通过",
                "manual": bool(case.get("manualEdited") or case.get("lockedFields")),
                "currentVersion": current_version, "knownVersion": known_version,
                "added": [], "removed": [], "proposed": [],
            })
            continue
        target_intent = case_origin.intent_of(case)
        proposed: list[Any] = []
        matched = False
        for draft in api_case_gen.gen_for_api(case_origin.spec_endpoint_as_api(spec, endpoint)):
            probe = {"type": draft.get("kind"), "title": draft.get("title"),
                     "designMethod": draft.get("designMethod")}
            if case_origin.intent_of(probe) == target_intent:
                proposed = draft.get("assertions") or []
                matched = True
                break
        current = case.get("assertions") or []
        current_sigs = {_assertion_signature(item) for item in current}
        proposed_sigs = {_assertion_signature(item) for item in proposed}
        added = [item for item in proposed if _assertion_signature(item) not in current_sigs]
        removed = [item for item in current if _assertion_signature(item) not in proposed_sigs] if matched else []
        changed = matched and bool(added or removed)
        manual = bool(case.get("manualEdited") or case.get("lockedFields"))
        status = "conflict" if changed and manual else ("outdated" if changed else "synced")
        plan.append({
            "caseId": case.get("id"), "title": case.get("title") or "",
            "status": status, "approved": case.get("status") == "通过",
            "manual": manual, "currentVersion": current_version, "knownVersion": known_version,
            "added": added, "removed": removed, "proposed": proposed,
        })
    return plan


def _apply_case_sync(pid: str, plan: list[dict[str, Any]], policy: str) -> dict[str, Any]:
    counts = {"synced": 0, "outdated": 0, "conflict": 0, "orphaned": 0, "skipped": 0, "revisions": 0}
    for item in plan:
        case = store.get("testCases", str(item["caseId"]), pid)
        if not case:
            continue
        if item["status"] == "orphaned":
            case["sync"] = {**(case.get("sync") or {}), "state": "orphaned"}
            store.put("testCases", case["id"], case)
            counts["orphaned"] += 1
            continue
        if item["status"] == "synced" or policy == "skip":
            case["sync"] = {
                **(case.get("sync") or {}),
                "state": "synced" if item["status"] == "synced" else (case.get("sync") or {}).get("state", "synced"),
                "sourceVersion": item["currentVersion"], "syncedAt": now_label(),
            }
            store.put("testCases", case["id"], case)
            counts["skipped" if policy == "skip" else "synced"] += 1
            continue
        if item["status"] == "conflict" and policy != "adopt_source":
            case["sync"] = {**(case.get("sync") or {}), "state": "conflict",
                            "changedLayers": ["api_spec"], "sourceVersion": item["knownVersion"]}
            store.put("testCases", case["id"], case)
            counts["conflict"] += 1
            continue
        merged = (
            list(item["proposed"]) if policy == "adopt_source"
            else list(case.get("assertions") or []) + list(item["added"])
        )
        if not merged:
            merged = list(case.get("assertions") or [])
        if item["approved"]:
            new_id = f"TC-{next_numeric_id(store.all('testCases', pid), 'id', 'TC')}"
            revision = deepcopy(case)
            revision.update({
                "id": new_id, "title": f"{case.get('title') or ''}（变更草案）",
                "status": "草稿", "version": "v1", "revisionOf": case.get("id"),
                "assertions": merged, "manualEdited": False, "updatedAt": now_label(),
                "sync": {"state": "synced", "changedLayers": ["api_spec"],
                         "sourceVersion": item["currentVersion"], "syncedAt": now_label()},
            })
            revision["fingerprint"] = case_origin.fingerprint(revision)
            store.put("testCases", new_id, revision)
            counts["revisions"] += 1
            continue
        case["assertions"] = merged
        if policy == "adopt_source":
            case["manualEdited"] = False
        case["fingerprint"] = case_origin.fingerprint(case)
        case["sync"] = {
            "state": "synced", "changedLayers": ["api_spec"],
            "sourceVersion": item["currentVersion"], "syncedAt": now_label(),
        }
        case["updatedAt"] = now_label()
        store.put("testCases", case["id"], case)
        counts["outdated" if item["status"] == "outdated" else "conflict"] += 1
    return {**counts, "checked": len(plan)}


@router.post("/testcases/sync-preview")
def preview_case_sync(body: CaseSyncRequest, pid: str = Depends(project_scope)) -> dict[str, Any]:
    plan = _case_sync_plan(pid, body.specId, body.caseIds)
    counts = {"synced": 0, "outdated": 0, "conflict": 0, "orphaned": 0}
    for item in plan:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return ok({
        "counts": counts,
        "total": len(plan),
        "items": [{
            "caseId": item["caseId"], "title": item["title"], "status": item["status"],
            "approved": item["approved"], "manual": item["manual"],
            "currentVersion": item["currentVersion"], "knownVersion": item["knownVersion"],
            "added": item["added"], "removed": item["removed"],
        } for item in plan],
    })


@router.post("/testcases/sync-apply")
def apply_case_sync(body: CaseSyncRequest, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    if body.policy not in ("append_missing", "adopt_source", "skip"):
        raise HTTPException(400, f"未知同步策略：{body.policy}")
    plan = _case_sync_plan(pid, body.specId, body.caseIds)
    return ok(_apply_case_sync(pid, plan, body.policy))


@router.delete("/api-specs/{spec_id}")
def delete_api_spec(spec_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    doc = must_doc("apiSpecs", spec_id, pid)
    file_ref = str(doc.get("fileRef") or "")
    if file_ref:
        try:
            (UPLOAD_ROOT / file_ref).unlink(missing_ok=True)
        except OSError:
            pass
    store.delete("apiSpecs", spec_id)
    return ok(None)


# ---------------- 接口用例：契约+需求驱动生成（订单模块试点） ----------------
class ApiCaseGenRequest(BaseModel):
    """生成接口用例：apiId 单个 / method+path 兜底定位 / module 按路径首段批量；run=true 生成后立即自检执行。

    obligationType 非空时走「义务定向生成」：只补该类测试义务缺口（试点 money_precision），
    必须能定位到单个接口（apiId 或 method+path）。
    """

    apiId: str = ""
    method: str = ""
    path: str = ""
    module: str = ""
    requirementId: str = ""
    obligationType: str = ""
    run: bool = True
    # 证据层（阶段一开放 api_spec；其他来源后续 change）
    basis: list[str] = []
    specId: str = ""


@router.post("/api-defs/generate-cases")
def generate_api_cases(
    body: ApiCaseGenRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """契约+需求双驱动生成接口用例（草稿待评审），可立即自检执行。

    断言分层（规范 §5）：状态码+响应头+业务码+结构关键字段，写接口附 DB 校验提示；
    自检经执行器 SPI（api 插件）真实调用目标环境，逐项校验点结果写回用例 lastRun。
    """
    from .. import api_case_gen
    from ..executors import registry

    if body.specId:
        spec = must_doc("apiSpecs", body.specId, pid)
        if spec.get("status") != "处理完成":
            raise HTTPException(400, "规范尚未解析完成，请先完成解析")
        keys = [f"{body.method} {body.path}"] if body.method and body.path else []
        return ok(_spec_generation_result(
            pid, spec, keys, body.requirementId, user.name, db, dry_run=False))

    api = None
    if body.apiId:
        api = db.get(TraceApi, body.apiId)
        if not api or api.project_id != pid:
            raise HTTPException(404, "接口不存在")
    elif body.method and body.path:
        api = db.scalar(select(TraceApi).where(
            TraceApi.project_id == pid, TraceApi.method == body.method.upper(),
            TraceApi.path == body.path, TraceApi.status == "active"))
        if not api:
            raise HTTPException(404, "接口未在扫描资产中登记（先执行代码扫描）")
    if api:
        tables = api_case_gen.tables_of_api(db, pid, api.id)
        if body.obligationType:
            try:
                drafts = api_case_gen.gen_for_obligation(
                    api, body.obligationType,
                    tables=tables, requirement_id=body.requirementId)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        else:
            drafts = api_case_gen.gen_for_api(api, body.requirementId, tables=tables)
    elif body.module:
        drafts = api_case_gen.gen_for_module(db, pid, body.module)
        # 按模块生成时自动挂到对应挖掘需求（doc_name「代码挖掘：{服务}/{模块}」），减少孤儿用例
        if not body.requirementId:
            from sqlalchemy import select as _sel
            mined = db.scalars(_sel(Requirement).where(
                Requirement.project_id == pid,
                Requirement.parent_id.is_(None),
                Requirement.doc_name.like(f"代码挖掘：%/{body.module}"),
            )).all()
            if mined:
                body.requirementId = mined[0].id
    else:
        raise HTTPException(400, "apiId 或 module 必填其一")
    if not drafts:
        raise HTTPException(404, "未找到可生成的接口（检查模块名或扫描数据）"
                             if not body.obligationType else
                             "该接口无可推导的此类义务用例（如金额字段不在契约/表结构中）")

    # 落库：草稿待评审；同接口同标题去重（幂等重跑只补新）
    existing_by_fp: dict[str, dict[str, Any]] = {}
    for case in store.all("testCases", pid):
        fp = str(case.get("fingerprint") or case_origin.fingerprint(case))
        existing_by_fp.setdefault(fp, case)
    created: list[dict[str, Any]] = []
    skipped = 0
    updated = 0
    for draft in drafts:
        fingerprint = case_origin.fingerprint({
            "relatedApi": draft["relatedApi"], "title": draft["title"],
            "type": draft["kind"], "assertions": draft["assertions"],
        })
        if fingerprint in existing_by_fp:
            existing_case = existing_by_fp[fingerprint]
            changed = False
            # 已存在的契约生成用例：补齐后来新增的机器证据（如 dbCheck/verifyDb），
            # 不改人工改过的字段，避免旧用例永远判定为缺口却不重复生成。
            if existing_case.get("source") in ("契约生成", "义务定向生成"):
                for key in ("dbCheck", "verifyDb", "obligationType", "needsTestData", "requestQuery"):
                    if draft.get(key) and not existing_case.get(key):
                        existing_case[key] = draft[key]
                        changed = True
                if changed:
                    existing_case["updatedAt"] = now_label()
                    try:
                        from .. import api_case_script
                        existing_case["script"] = api_case_script.to_pytest(existing_case)
                    except Exception:  # noqa: BLE001
                        pass
                    store.put("testCases", existing_case["id"], existing_case)
                    updated += 1
                    continue
            skipped += 1
            continue
        existing_by_fp[fingerprint] = draft
        case_id = f"TC-{next_numeric_id(store.all('testCases', pid), 'id', 'TC')}"
        doc = {
            "id": case_id, "projectId": pid, "module": draft.get("module") or "",
            "title": draft["title"], "type": draft["kind"], "priority": draft["priority"],
            "precondition": draft["precondition"], "steps": draft["steps"],
            "expected": draft["expected"], "assertions": draft["assertions"],
            "verify": draft.get("verify", ""), "dbCheck": draft.get("dbCheck", ""),
            "verifyDb": draft.get("verifyDb") or {},
            "caseType": "api", "relatedApi": draft["relatedApi"],
            "requirementId": body.requirementId, "designMethod": draft["designMethod"],
            "source": "契约生成", "owner": user.name, "status": "草稿",
            "version": "v1", "updatedAt": now_label(),
        }
        if draft.get("obligationType"):
            doc["obligationType"] = draft["obligationType"]
            doc["source"] = "义务定向生成"
        if draft.get("needsTestData"):
            doc["needsTestData"] = True
        if draft.get("requestQuery"):
            doc["requestQuery"] = draft["requestQuery"]
        doc["fingerprint"] = fingerprint
        if body.basis:
            doc["basis"] = list(body.basis)
        doc = case_origin.backfill_case(doc)
        # 同步产出独立 pytest 脚本（可脱离平台执行，节省 token）
        from .. import api_case_script
        doc["script"] = api_case_script.to_pytest(doc)
        store.put("testCases", case_id, doc)
        created.append(doc)

    # 自检执行（SPI api 插件）：逐项校验点写回 lastRun
    runs: list[dict[str, Any]] = []
    if body.run and created:
        plugin = registry.get("api")
        env = environments.get_env(pid)
        with SessionLocal() as run_db:
            def schema_lookup(path: str, method: str) -> dict[str, Any] | None:
                row = run_db.scalar(select(TraceApi).where(
                    TraceApi.project_id == pid, TraceApi.path == path,
                    TraceApi.method == method.upper()))
                return attach_db_field_limits((row.request_schema or None) if row else None, pid, run_db)

            for case in created:
                outcome = plugin.run(case, schema_lookup=schema_lookup, env=env)
                case["lastRun"] = {
                    "at": now_label(), "mode": "api", "verdict": outcome["verdict"],
                    "detail": outcome.get("detail", ""), "http": (outcome.get("actual") or {}).get("http"),
                    "assertions": outcome.get("assertionResults") or [],
                    "execLog": outcome.get("execLog") or [],
                    "traceId": outcome.get("traceId", ""),
                    "elapsedMs": outcome.get("elapsedMs", 0),
                    "request": outcome.get("request"),
                    "response": outcome.get("response"),
                    "dbResult": outcome.get("dbResult"),
                    "review": outcome.get("review"),
                }
                case = case_automation.sync_api_automation(case)
                store.put("testCases", case["id"], case)
                runs.append({"caseId": case["id"], "title": case["title"],
                             "verdict": outcome["verdict"], "detail": outcome.get("detail", ""),
                             "assertions": outcome.get("assertionResults") or []})

    # 自动评审门禁：强规则直接「通过」；自检失败或高风险进人工复查
    from .. import case_gate
    auto_approved = 0
    for case in created:
        verdict = case_gate.apply_gate(case)
        case["gate"] = {"reasons": verdict["reasons"], "rules": verdict["passedRules"]}
        run = next((r for r in runs if r["caseId"] == case["id"]), None)
        if run and run["verdict"] != "通过":
            case["status"] = "待评审"
            case["reviewNote"] = f"自检未通过（{run['verdict']}），需人工复查"
        if case["status"] == "通过":
            auto_approved += 1
        store.put("testCases", case["id"], case)

    # C2：生成+自检后追加覆盖率趋势点
    if runs:
        try:
            from .. import coverage_trend
            coverage_trend.append_snapshot(pid, trigger="接口用例自检")
        except Exception:  # noqa: BLE001
            pass

    from ..agent_registry import record_agent_run
    record_agent_run(
        agent_id="agent-automationscript",
        skill_id="api-test-generation",
        tool_ids=["pytest_gen"],
        model_info={},
        input_summary=f"API 用例生成 {body.apiId or body.module or ''}",
        result_summary=f"生成 {len(created)} 条接口用例",
        status="ok",
        human_review_status="pending",
    )

    if created:
        message = f"生成 {len(created)} 条接口用例（草稿待评审）"
        if updated:
            message += f"；另有 {updated} 条已有用例补齐了数据库校验等证据"
        if skipped:
            message += f"；另有 {skipped} 条内容和已有用例相同，已跳过，避免重复"
        if runs:
            message += f"，自检：通过 {sum(1 for r in runs if r['verdict'] == '通过')}/{len(runs)}"
    elif updated:
        message = (f"这次没有新增用例，但已为 {updated} 条已有用例补齐数据库校验等证据；"
                   "接口的必测项覆盖已刷新，请查看左侧缺口变化。")
    elif skipped:
        message = (f"这次没有新增用例：系统已经为这个接口生成过 {skipped} 条内容相同的用例，"
                   "所以没有重复创建。这不是失败，请前往接口用例页查看或修改已有用例。")
    else:
        message = "没有可生成的接口用例"
    return ok({
        "created": len(created),
        "skipped": skipped,
        "updated": updated,
        "autoApproved": auto_approved,
        "cases": [{"id": c["id"], "title": c["title"], "type": c["type"], "status": c["status"],
                   "priority": c["priority"], "assertions": c["assertions"]} for c in created],
        "runs": runs,
        "message": message,
    })


@router.get("/api-defs/logs/tail")
def api_platform_logs(lines: int = 80, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """平台侧后端日志 tail（接口执行报错时的排障附件；脱敏由写入侧保证）。"""
    log_dir = Path(__file__).resolve().parents[3] / "logs"
    # 兼容本地 Terminal / screen / LaunchAgent 三种启动方式：合并常见日志文件
    names = ["backend.log", "backend-launchd.out", "backend-launchd.err"]
    collected: list[str] = []
    found: list[str] = []
    for name in names:
        path = log_dir / name
        if not path.exists():
            continue
        found.append(name)
        try:
            collected.extend(path.read_text(encoding="utf-8", errors="ignore").splitlines()[-max(1, min(lines, 500)):])
        except OSError:
            continue
    if not collected:
        return ok({"lines": [], "note": "暂无平台日志文件"})
    return ok({"lines": collected[-max(1, min(lines, 500)):], "file": "、".join(found)})


def json_value(body: str, path: str) -> Any:
    data = json.loads(body)
    current = data
    for part in path.removeprefix("$.").split("."):
        if not part:
            continue
        if isinstance(current, list):
            current = current[int(part)]
        else:
            current = current[part]
    return current


def evaluate_assertions(assertions: list[dict[str, Any]], status: int, body: str, elapsed_ms: int) -> tuple[int, int]:
    passed = 0
    for assertion in assertions:
        kind = str(assertion.get("type", ""))
        expected = str(assertion.get("expected", ""))
        try:
            if kind == "状态码":
                ok_value = str(status) == expected
            elif kind == "JSONPath":
                ok_value = str(json_value(body, str(assertion.get("expression", "")))) == expected
            elif kind == "响应字段存在":
                value = json_value(body, str(assertion.get("expression", "")))
                ok_value = value is not None and (expected != "非空" or value not in (None, "", []))
            elif kind == "响应包含":
                from ..case_runner import json_path_values
                values = json_path_values(json.loads(body), str(assertion.get("expression", "")))
                ok_value = any(expected in (item if isinstance(item, str) else json.dumps(item, ensure_ascii=False))
                               for item in values)
            elif kind == "响应时间":
                limit = int("".join(ch for ch in expected if ch.isdigit()) or "500")
                ok_value = elapsed_ms < limit
            elif kind == "响应体包含":
                ok_value = expected in body
            else:
                ok_value = False
        except Exception:
            ok_value = False
        passed += 1 if ok_value else 0
    return passed, len(assertions)


def validate_target(url: str) -> None:
    """API 测试目标校验：统一走 net_policy（2026-12-05 评审整改 Q-13）。"""
    from ..net_policy import ensure_target_allowed
    ensure_target_allowed(url)
def validate_target(url: str, schemes: tuple[str, ...] = ("http", "https")) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in set(schemes) or not parsed.hostname:
        raise HTTPException(400, f"URL 必须是以 {' / '.join(schemes)}:// 开头的完整地址")
    if "{{" in url:
        raise HTTPException(400, "URL 仍包含 {{变量}}，请填写可访问的真实地址")
    if settings.allow_private_targets:
        return
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as exc:
        raise HTTPException(400, "无法解析目标主机") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local:
            raise HTTPException(400, "当前环境不允许访问内网地址")


@router.post("/api-defs/send")
def send_api_request(body: ApiSend, pid: str = Depends(project_scope)) -> dict[str, Any]:
    if str(body.protocol or "http").lower() == "websocket":
        validate_target(body.url, ("ws", "wss"))
        env = environments.get_env(pid)
        assertions = body.assertions if isinstance(body.assertions, list) else []
        if not assertions:
            assertions = [{"type": "响应时间", "expression": "-", "expected": "< 500ms"}]
        outcome = protocols.invoke({
            "title": "WebSocket 调试", "protocol": "websocket",
            "relatedApi": f"WS {body.url}", "target": body.url,
            "requestBody": body.body, "requestHeaders": body.headers,
            "auth": body.auth, "assertions": assertions, "caseType": "api",
        }, env=env)
        actual = outcome.get("actual") or {}
        response = outcome.get("response") or {}
        body_text = str(response.get("body") or "")
        results = outcome.get("assertionResults") or []
        return ok({
            "protocol": "websocket",
            "status": int(outcome.get("status") or actual.get("http") or 0),
            "statusText": str(outcome.get("statusText") or ""),
            "timeMs": int(outcome.get("elapsedMs") or 0),
            "sizeKb": round(len(body_text.encode("utf-8")) / 1024, 2),
            "body": body_text,
            "assertionsPassed": sum(1 for item in results if item.get("pass")),
            "assertionsTotal": len(results),
            "messages": outcome.get("messages") or [],
            "verdict": outcome.get("verdict"),
            "detail": outcome.get("detail") or "",
        })
    if str(body.protocol or "http").lower() == "grpc":
        raw_target = re.sub(r"^(grpc|grpcs)://", "", body.url.strip(), flags=re.I)
        host, sep, port = raw_target.rpartition(":")
        if not sep or not host or not port.isdigit():
            raise HTTPException(400, "gRPC 目标需为 host:port，例如 127.0.0.1:50051")
        validate_target(f"http://{raw_target}")
        if not body.operation.strip():
            raise HTTPException(400, "gRPC 调用需要填写 package.Service/Method")
        env = environments.get_env(pid)
        assertions = body.assertions if isinstance(body.assertions, list) else []
        if not assertions:
            assertions = [{"type": "gRPC状态", "expression": "-", "expected": "OK"}]
        outcome = protocols.invoke({
            "title": "gRPC 调试", "protocol": "grpc",
            "relatedApi": f"GRPC {raw_target}/{body.operation.strip().lstrip('/')}",
            "target": raw_target, "operation": body.operation.strip().lstrip("/"),
            "grpcProto": body.proto, "requestBody": body.body,
            "requestHeaders": body.headers, "auth": body.auth,
            "assertions": assertions, "caseType": "api",
        }, env=env)
        actual = outcome.get("actual") or {}
        response = outcome.get("response") or {}
        body_text = str(response.get("body") or "")
        results = outcome.get("assertionResults") or []
        return ok({
            "protocol": "grpc",
            "status": int(outcome.get("status") or actual.get("code") or 0),
            "statusText": str(outcome.get("statusText") or ""),
            "timeMs": int(outcome.get("elapsedMs") or 0),
            "sizeKb": round(len(body_text.encode("utf-8")) / 1024, 2),
            "body": body_text,
            "assertionsPassed": sum(1 for item in results if item.get("pass")),
            "assertionsTotal": len(results),
            "messages": outcome.get("messages") or [],
            "verdict": outcome.get("verdict"),
            "detail": outcome.get("detail") or "",
        })
    if str(body.protocol or "http").lower() == "thrift":
        raw_target = re.sub(r"^thrifts?://", "", body.url.strip(), flags=re.I)
        host, sep, port = raw_target.rpartition(":")
        if not sep or not host or not port.isdigit():
            raise HTTPException(400, "Thrift 目标需为 host:port，例如 127.0.0.1:9090")
        validate_target(f"http://{raw_target}")
        if not body.operation.strip():
            raise HTTPException(400, "Thrift 调用需要填写 Service.Method")
        if not body.proto.strip():
            raise HTTPException(400, "Thrift 调用需要上传 .thrift IDL")
        env = environments.get_env(pid)
        assertions = body.assertions if isinstance(body.assertions, list) else []
        if not assertions:
            assertions = [{"type": "Thrift状态", "expression": "-", "expected": "OK"}]
        outcome = protocols.invoke({
            "title": "Thrift 调试", "protocol": "thrift",
            "relatedApi": f"THRIFT {raw_target}/{body.operation.strip().lstrip('/')}",
            "target": raw_target, "operation": body.operation.strip().lstrip("/"),
            "thriftIdl": body.proto, "thriftTransport": body.transport or "framed",
            "thriftProtocol": body.serialization or "binary",
            "requestBody": body.body, "requestHeaders": body.headers, "auth": body.auth,
            "assertions": assertions, "caseType": "api",
        }, env=env)
        actual = outcome.get("actual") or {}
        response = outcome.get("response") or {}
        body_text = str(response.get("body") or "")
        results = outcome.get("assertionResults") or []
        return ok({
            "protocol": "thrift",
            "status": int(outcome.get("status") or actual.get("code") or 0),
            "statusText": str(outcome.get("statusText") or ""),
            "timeMs": int(outcome.get("elapsedMs") or 0),
            "sizeKb": round(len(body_text.encode("utf-8")) / 1024, 2),
            "body": body_text,
            "assertionsPassed": sum(1 for item in results if item.get("pass")),
            "assertionsTotal": len(results),
            "messages": outcome.get("messages") or [],
            "verdict": outcome.get("verdict"),
            "detail": outcome.get("detail") or "",
        })
    if str(body.protocol or "http").lower() == "dubbo":
        validate_target(body.url)
        if not body.dubboInterface.strip() or not body.dubboMethod.strip():
            raise HTTPException(400, "Dubbo 调用需要接口名与方法名")
        assertions = body.assertions if isinstance(body.assertions, list) else []
        if not assertions:
            assertions = [{"type": "Dubbo状态", "expression": "-", "expected": "OK"}]
        env = environments.get_env(pid)
        outcome = protocols.invoke({
            "title": "Dubbo 调试", "protocol": "dubbo",
            "relatedApi": f"DUBBO {body.url}",
            "target": body.url,
            "dubboInterface": body.dubboInterface.strip(),
            "dubboMethod": body.dubboMethod.strip(),
            "dubboParameterTypes": body.dubboParameterTypes,
            "dubboRegistry": body.dubboRegistry,
            "dubboGroup": body.dubboGroup,
            "dubboVersion": body.dubboVersion,
            "dubboToken": body.dubboToken,
            "requestBody": body.body,
            "requestHeaders": body.headers,
            "assertions": assertions, "caseType": "api",
        }, env=env)
        actual = outcome.get("actual") or {}
        response = outcome.get("response") or {}
        body_text = str(response.get("body") or "")
        results = outcome.get("assertionResults") or []
        return ok({
            "protocol": "dubbo",
            "status": int(outcome.get("status") or actual.get("code") or 0),
            "statusText": str(outcome.get("statusText") or ""),
            "timeMs": int(outcome.get("elapsedMs") or 0),
            "sizeKb": round(len(body_text.encode("utf-8")) / 1024, 2),
            "body": body_text,
            "assertionsPassed": sum(1 for item in results if item.get("pass")),
            "assertionsTotal": len(results),
            "messages": outcome.get("messages") or [],
            "verdict": outcome.get("verdict"),
            "detail": outcome.get("detail") or "",
        })
    validate_target(body.url)
    started = time.perf_counter()
    headers = dict(body.headers)
    if body.body:
        headers.setdefault("Content-Type", "application/json")
    env = environments.get_env(pid)
    if body.auth == "admin":
        headers.setdefault("Authorization", f"Bearer {case_runner_tokens.admin(env)}")
    elif body.auth == "customer":
        headers.setdefault("Authorization", f"Bearer {case_runner_tokens.c(env)}")
    try:
        with httpx.Client(timeout=settings.api_test_timeout_seconds, follow_redirects=True) as client:
            response = client.request(
                body.method.upper(),
                body.url,
                content=body.body.encode("utf-8") if body.body else None,
                headers=headers,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"请求失败：{exc}") from exc
    elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
    text = response.text
    if isinstance(body.assertions, list) and body.assertions:
        passed, total = evaluate_assertions(body.assertions, response.status_code, text, elapsed_ms)
    else:
        default = [
            {"type": "状态码", "expression": "-", "expected": "200"},
            {"type": "JSONPath", "expression": "$.code", "expected": "0"},
            {"type": "响应时间", "expression": "-", "expected": "< 500ms"},
        ]
        passed, total = evaluate_assertions(default, response.status_code, text, elapsed_ms)
    return ok({
        "status": response.status_code,
        "statusText": response.reason_phrase or "",
        "timeMs": elapsed_ms,
        "sizeKb": round(len(response.content) / 1024, 2),
        "body": text,
        "assertionsPassed": passed,
        "assertionsTotal": total,
    })


@router.post("/api-defs/sample")
def sample_api_request(body: ApiSampleRequest, pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    """为调试面板探测真实样本：替换路径占位、按契约构造请求体。"""
    template = body.path
    row = db.scalar(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.path == template, TraceApi.method == body.method.upper()))
    schema = (row.request_schema or None) if row else None
    sample = probe_sample(body.method.upper(), template, schema, env=environments.get_env(pid))
    sample["known"] = row is not None
    if row:
        sample["summary"] = row.summary
        sample["service"] = row.service
        sample["requestSchema"] = row.request_schema or {}
        sample["responseSchema"] = row.response_schema or {}
    return ok(sample)


class ScenarioFromCasesRequest(BaseModel):
    caseIds: list[str] = []


class ScenarioGenerateRequest(BaseModel):
    caseIds: list[str] = []
    name: str = ""
    description: str = ""
    sourceType: str = ""


class ScenarioBody(BaseModel):
    name: str = ""
    description: str = ""
    status: str = "草稿"
    sourceType: str = "manual"
    sourceRefs: list[dict[str, Any]] = []
    variables: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []


class ScenarioLinkRequest(BaseModel):
    steps: list[dict[str, Any]] = []
    variables: list[dict[str, Any]] = []


class ScenarioDebugRequest(BaseModel):
    steps: list[dict[str, Any]] = []
    variables: list[dict[str, Any]] = []
    stepId: str = ""
    through: bool = True


class SmartScenarioRequest(BaseModel):
    goal: str = ""
    resource: str = ""
    cleanup: bool = True
    name: str = ""


class ScenarioRepairRequest(BaseModel):
    steps: list[dict[str, Any]] = []
    variables: list[dict[str, Any]] = []
    stepId: str = ""


@router.get("/api-scenarios/resource-candidates")
def scenario_resource_candidates(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(scenario_authoring.resources(pid))


@router.post("/api-scenarios/smart-preview")
def preview_smart_scenario(body: SmartScenarioRequest, pid: str = Depends(project_scope)) -> dict[str, Any]:
    try:
        return ok(scenario_authoring.smart_preview(pid, body.goal, body.resource, body.cleanup))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api-scenarios/smart-generate")
def generate_smart_scenario(
    body: SmartScenarioRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    try:
        return ok(scenario_authoring.smart_generate(pid, body.goal, body.resource, body.cleanup, body.name))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api-scenarios/repair")
def repair_scenario_steps(body: ScenarioRepairRequest, pid: str = Depends(project_scope)) -> dict[str, Any]:
    try:
        return ok(scenario_repair.repair_draft(pid, body.steps, body.variables, body.stepId))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api-scenarios/debug-step")
def debug_scenario_step(
    body: ScenarioDebugRequest,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """单步调试：运行目标步骤（through=true 时先执行前置步骤），不写执行记录。"""
    try:
        return ok(scenario_runner.debug_steps(pid, body.steps, body.variables, body.stepId, body.through))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api-scenarios/link-variables")
def link_scenario_variables(
    body: ScenarioLinkRequest,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """自动关联步骤间变量：创建接口返回值带入后续路径/查询串/请求体。"""
    steps, variables, changes = api_scenario.auto_link_variables(body.steps, body.variables)
    return ok({"steps": steps, "variables": variables, "changes": changes})


def _scenario_cases(pid: str, case_ids: list[str]) -> list[dict[str, Any]]:
    cases = [case for case in (store.get("testCases", case_id, pid) for case_id in case_ids) if case]
    if not cases:
        raise HTTPException(400, "请选择至少一条用例")
    return cases


def _generate_scenario(
    pid: str,
    case_ids: list[str],
    source_type: str,
    name: str = "",
    description: str = "",
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    cases = _scenario_cases(pid, case_ids)
    steps, refs, warnings = api_scenario.build_from_cases(cases, source_type)
    title = name or f"场景 · {cases[0].get('title') or cases[0].get('id') or '未命名'}"
    doc = api_scenario.build_scenario(pid, title, source_type, steps, refs, description=description)
    existing = next((item for item in store.all("apiScenarios", pid)
                     if item.get("fingerprint") == doc["fingerprint"]), None)
    if not dry_run and not existing:
        store.put("apiScenarios", doc["id"], doc)
    scenario = existing or (None if dry_run else doc)
    return {
        "scenario": scenario,
        "id": (scenario or doc).get("id"),
        "name": (scenario or doc).get("name"),
        "steps": doc["steps"],
        "sourceRefs": doc["sourceRefs"],
        "warnings": warnings,
        "fingerprint": doc["fingerprint"],
        "existingId": existing.get("id") if existing else "",
    }


@router.get("/api-scenarios")
def list_scenarios(pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = store.all("apiScenarios", pid)
    items.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
    return ok(items)


@router.get("/api-scenarios/{scenario_id}")
def get_scenario(scenario_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(must_doc("apiScenarios", scenario_id, pid))


@router.post("/api-scenarios")
def create_scenario(body: ScenarioBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    doc = api_scenario.build_scenario(
        pid, body.name or "未命名场景", body.sourceType or "manual",
        body.steps, body.sourceRefs, body.variables, body.description)
    doc["status"] = body.status or "草稿"
    store.put("apiScenarios", doc["id"], doc)
    return ok(doc)


@router.put("/api-scenarios/{scenario_id}")
def update_scenario(
    scenario_id: str,
    body: ScenarioBody,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    doc = must_doc("apiScenarios", scenario_id, pid)
    patch = body.model_dump(exclude_unset=True)
    doc.update({key: value for key, value in patch.items() if value is not None})
    doc["steps"] = [
        {**step, "order": index, "id": step.get("id") or f"st-{index}"}
        for index, step in enumerate(doc.get("steps") or [], start=1)
    ]
    doc["fingerprint"] = api_scenario.scenario_fingerprint(doc["steps"], doc.get("variables") or [])
    doc["updatedAt"] = now_label()
    store.put("apiScenarios", scenario_id, doc)
    return ok(doc)


@router.delete("/api-scenarios/{scenario_id}")
def delete_scenario(scenario_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    must_doc("apiScenarios", scenario_id, pid)
    store.delete("apiScenarios", scenario_id)
    return ok(None)


@router.post("/api-scenarios/preview")
def preview_scenario(body: ScenarioGenerateRequest, pid: str = Depends(project_scope)) -> dict[str, Any]:
    source_type = body.sourceType if body.sourceType in ("functional_case", "api_case") else "functional_case"
    return ok(_generate_scenario(pid, body.caseIds, source_type, body.name, body.description, dry_run=True))


@router.post("/api-scenarios/from-functional-cases")
def create_scenario_from_functional_cases(
    body: ScenarioGenerateRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    return ok(_generate_scenario(pid, body.caseIds, "functional_case", body.name, body.description))


@router.post("/api-scenarios/from-api-cases")
def create_scenario_from_api_cases(
    body: ScenarioGenerateRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    return ok(_generate_scenario(pid, body.caseIds, "api_case", body.name, body.description))


@router.post("/api-scenarios/from-cases")
def create_scenario_from_cases(
    body: ScenarioFromCasesRequest,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """兼容入口：按选中端点用例生成场景，返回场景对象。"""
    result = _generate_scenario(pid, body.caseIds, "api_case")
    return ok(result.get("scenario") or result)


@router.post("/api-scenarios/{scenario_id}/run")
def run_scenario(
    scenario_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    scenario = must_doc("apiScenarios", scenario_id, pid)
    task = task_runner.dispatch(
        pid, f"场景执行 · {scenario.get('name') or scenario_id}", "测试执行", user.name,
        kind="api_scenario_run", payload={"scenarioId": scenario_id},
    )
    return ok(task)



@router.post("/api-cases/run-batch")
def run_api_cases_batch(
    body: ApiBatchRunRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """按筛选条件批量执行接口用例；服务端解析用例，任务化执行并写入证据报告。"""
    filters = body.filters.model_dump(exclude_none=True)
    cases = _filter_cases(store.all("testCases", pid), filters)
    if not cases:
        raise HTTPException(400, "没有匹配的接口用例")
    task = task_runner.dispatch(
        pid, f"接口批量执行 · {len(cases)} 条", "测试执行", user.name,
        kind="api_case_batch_run",
        payload={"filters": filters, "options": body.options.model_dump(), "trigger": body.trigger},
    )
    return ok(task)


@router.get("/api-suites")
def list_suites(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("suites", pid))


@router.post("/api-suites")
def create_suite(body: SuiteCreate, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    suite = {
        "id": uid("S"), "projectId": pid, "name": body.name,
        "count": len(body.caseIds) if body.caseIds else body.count,
        "cron": body.cron, "lastResult": "-", "status": body.status or "启用",
        "description": body.description, "tags": body.tags, "caseIds": body.caseIds,
        "createdAt": now_label(), "updatedAt": now_label(),
    }
    store.put("suites", suite["id"], suite)
    return ok(suite)


@router.patch("/api-suites/{suite_id}")
def update_suite(
    suite_id: str,
    body: SuiteUpdate,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    suite = must_doc("suites", suite_id, pid)
    patch = body.model_dump(exclude_unset=True)
    suite.update({key: value for key, value in patch.items() if value is not None})
    if "caseIds" in patch and patch["caseIds"] is not None:
        suite["count"] = len(patch["caseIds"])
    suite["updatedAt"] = now_label()
    store.put("suites", suite_id, suite)
    return ok(suite)


def _batch_executor(task: dict[str, Any], report) -> str | None:
    """筛选批量执行：服务端解析用例，逐条执行并写入证据完整的报告。"""
    pid = task["projectId"]
    payload = task["payload"]
    filters = payload.get("filters") or {}
    options = payload.get("options") or {}
    retries = int(options.get("retries") or 0)
    stop_on_fail = bool(options.get("stopOnFail"))
    cases = _filter_cases(store.all("testCases", pid), filters)
    if not cases:
        raise ValueError("没有匹配的接口用例")
    total = len(cases)
    env = environments.get_env(pid)
    report(10, f"目标环境 {env.base_url}，筛选命中 {total} 条用例")
    results: list[dict[str, Any]] = []
    started = time.perf_counter()
    with SessionLocal() as db:
        def schema_lookup(path: str, method: str) -> dict[str, Any] | None:
            try:
                row = db.scalar(select(TraceApi).where(
                    TraceApi.project_id == pid, TraceApi.path == path, TraceApi.method == method))
                return attach_db_field_limits((row.request_schema or None) if row else None, pid, db)
            except Exception:  # noqa: BLE001 —— 契约缺失不应让整批执行失败
                db.rollback()
                return None

        for index, case in enumerate(cases, start=1):
            case_started = time.perf_counter()
            attempt = 1
            outcome = _execute_case(case, pid=pid, env=env, schema_lookup=schema_lookup)
            # 只有只读请求的「无法执行」允许一次有界重试；写操作绝不自动重发。
            if outcome.get("verdict") == "无法执行" and retries and _read_only(case):
                attempt = 2
                outcome = _execute_case(case, pid=pid, env=env, schema_lookup=schema_lookup)
            case["lastRun"] = _case_last_run(outcome)
            case = case_automation.sync_api_automation(case)
            store.put("testCases", case["id"], case)
            results.append(api_report.build_result(case, outcome, attempts=attempt, started=case_started))
            report(10 + int(80 * index / total),
                   f"已执行 {index}/{total} · {case['id']} {outcome.get('verdict')}")
            if stop_on_fail and outcome.get("verdict") not in api_report.PASS_VERDICTS:
                report(95, f"遇到失败已停止（{index}/{total}）")
                break

    doc = api_report.create_report(
        pid, name=f"接口批量执行 · {total} 条", trigger=payload.get("trigger") or "batch",
        operator=task.get("trigger") or "系统", environment={"baseUrl": env.base_url},
        filter_spec={**filters, "retries": retries, "stopOnFail": stop_on_fail},
        results=results, task_id=task["id"], started=started, planned=total)
    try:
        from .. import coverage_trend
        coverage_trend.append_snapshot(pid, trigger=f"接口批量执行 {doc['id']}")
    except Exception:  # noqa: BLE001 —— 趋势记录失败不影响执行结果
        pass
    try:
        case_by_id = {c["id"]: c for c in cases}
        for row in results:
            if row.get("verdict") not in api_report.FAIL_VERDICTS:
                continue
            defect_service.create_draft(
                pid, title=f"{row.get('title') or row.get('caseId')} 执行失败", source="执行失败",
                trigger="接口批量执行", case_id=row.get("caseId", ""), run_id=task["id"],
                requirement_id=row.get("requirementId", ""), environment=env.base_url,
                category=row.get("category", ""), detail=row.get("detail") or f"判定 {row.get('verdict')}",
                evidence={"verdict": row.get("verdict"), "http": row.get("http"), "code": row.get("code"),
                          "reportId": doc["id"]},
            )
    except Exception:  # noqa: BLE001 —— 草稿生成失败不影响执行结果
        report(99, "缺陷草稿生成异常（不影响本次执行结果）")
    return f"通过 {doc['passed']}/{doc['total']}，失败 {doc['failed']}，跳过 {doc['skipped']}"


@router.delete("/api-suites/{suite_id}")
def delete_suite(suite_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    must_doc("suites", suite_id, pid)
    store.delete("suites", suite_id)
    return ok(None)


class SuiteBatchDelete(BaseModel):
    ids: list[str] = []


class SuiteRunRequest(BaseModel):
    envId: str = ""
    timeoutSeconds: int = 0
    retries: int = 0
    concurrency: int = 4
    executionMode: str = "native"


@router.post("/api-suites/batch-delete")
def batch_delete_suites(body: SuiteBatchDelete, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    deleted = 0
    for suite_id in body.ids:
        if store.get("suites", suite_id, pid):
            store.delete("suites", suite_id)
            deleted += 1
    return ok({"deleted": deleted})


def _scenario_suite_result(pid: str, scenario_doc: dict[str, Any]) -> dict[str, Any]:
    """在套件中执行一个场景用例，汇总为一条套件明细（不额外生成场景报告）。"""
    steps = list(scenario_doc.get("steps") or [])
    if not steps:
        return {"verdict": "无法执行", "detail": "场景没有可执行步骤", "steps": []}
    debug = scenario_runner.debug_steps(pid, steps, scenario_doc.get("variables") or [], "", True)
    results = debug.get("steps") or []
    failed = [item for item in results if item.get("verdict") not in ("通过", "已执行")]
    passed_steps = len(results) - len(failed)
    if not failed:
        verdict = "通过"
        detail = f"全部 {len(results)} 步通过"
    elif any(item.get("verdict") == "无法执行" for item in failed):
        verdict = "无法执行"
        detail = f"步骤 {passed_steps}/{len(results)} 通过；" + str(failed[0].get("detail") or "无法执行")
    else:
        verdict = "不符"
        detail = f"步骤 {passed_steps}/{len(results)} 通过；" + str(failed[0].get("detail") or "断言不符")
    focus = failed[0] if failed else (results[-1] if results else {})
    return {
        "verdict": verdict, "detail": detail,
        "http": focus.get("http"),
        "code": (focus.get("response") or {}).get("code"),
        "request": focus.get("request"), "response": focus.get("response"),
        "assertions": [item for step in results for item in (step.get("assertions") or [])],
        "execLog": [
            f"步骤 {index + 1} {step.get('name') or ''}：{step.get('verdict')}"
            for index, step in enumerate(results)
        ],
        "elapsedMs": sum(int(step.get("elapsedMs") or 0) for step in results),
        "stepResults": results,
    }


def _suite_executor(task: dict[str, Any], report) -> str | None:
    """套件真实执行（地基一 W2）：遍历套件内 API 用例与场景用例，逐条打到目标环境并判定。

    用例集：suite.caseIds 显式指定（可同时包含测试用例与场景 ID）；未指定时为项目内全部 API 用例。
    产出：逐条回写用例/场景 lastRun；汇总写入 reports 集合；更新套件 lastResult/count/lastRunAt。
    """
    pid = task["projectId"]
    suite_id = task["payload"]["suiteId"]
    suite = store.get("suites", suite_id, pid)
    if not suite:
        raise ValueError(f"套件不存在: {suite_id}")
    started = time.perf_counter()

    cases = [
        c for c in store.all("testCases", pid)
        if not c.get("archived") and (c.get("caseType") == "api" or (c.get("relatedApi") or "").strip())
    ]
    scenarios: list[dict[str, Any]] = []
    if suite.get("caseIds"):
        wanted = set(suite["caseIds"])
        cases = [c for c in cases if c["id"] in wanted]
        scenarios = [s for s in store.all("apiScenarios", pid) if s.get("id") in wanted]
    total = len(cases) + len(scenarios)
    if total == 0:
        return "套件内没有可执行的用例"

    payload = task.get("payload") or {}
    env_id = str(payload.get("envId") or "")
    timeout_seconds = int(payload.get("timeoutSeconds") or 0) or None
    retries = max(0, int(payload.get("retries") or 0))
    concurrency = normalize_task_concurrency(payload)
    execution_mode = normalize_execution_mode(payload)
    mode_text = "pytest-xdist" if execution_mode == "pytest-xdist" else "原生并发"
    env = (environments.get_env_by_id(pid, env_id) if env_id else None) or environments.get_env(pid)
    report(10, f"目标环境 {env.base_url}，共 {total} 条用例，{mode_text}，并发 {concurrency}"
               + (f"；超时 {timeout_seconds}s，重试 {retries} 次" if timeout_seconds or retries else ""))
    execution = execute_api_cases(
        pid, cases, env, timeout_seconds=timeout_seconds, retries=retries,
        concurrency=concurrency, execution_mode=execution_mode,
        on_progress=lambda index, total, case, result: report(
            10 + int(89 * index / total),
            f"已执行 {index}/{total} · {mode_text} · 并发 {concurrency} · {case['id']} {result['verdict']}"),
        on_retry=lambda index, total, case, attempts: report(
            10 + int(89 * index / total), f"用例 {case['id']} 第 {attempts} 次未通过，重试"),
    )
    results = execution["results"]
    passed = execution["passed"]
    failed = execution["failed"]
    skipped = execution["skipped"]

    scenario_runs: list[dict[str, Any]] = []
    for offset, scenario_doc in enumerate(scenarios, start=1):
        index = len(cases) + offset
        scenario_id = str(scenario_doc.get("id") or "")
        report(10 + int(89 * (index - 1) / total),
               f"场景 {index}/{total}：{scenario_doc.get('name') or scenario_id}")
        outcome = _scenario_suite_result(pid, scenario_doc)
        verdict = str(outcome["verdict"])
        if verdict in ("通过", "已执行"):
            passed += 1
        elif verdict in ("跳过", "不支持"):
            skipped += 1
        else:
            failed += 1
        results.append({
            "caseId": scenario_id, "scenarioId": scenario_id,
            "title": f"场景 · {scenario_doc.get('name') or scenario_id}",
            "endpoint": f"SCENE {scenario_doc.get('name') or scenario_id}",
            "protocol": "scene",
            "verdict": verdict, "detail": outcome.get("detail", ""),
            "http": outcome.get("http"), "code": outcome.get("code"), "attempts": 1,
            "request": outcome.get("request"), "response": outcome.get("response"),
            "assertions": outcome.get("assertions") or [],
            "execLog": outcome.get("execLog") or [],
            "elapsedMs": int(outcome.get("elapsedMs") or 0),
            "review": None, "middlewareResults": [], "dbResult": None,
            "stepResults": outcome.get("steps") or [],
        })
        scenario_doc["lastRun"] = {
            "at": now_label(), "status": "通过" if verdict == "通过" else "失败",
            "detail": outcome.get("detail", ""),
        }
        scenario_doc["updatedAt"] = now_label()
        store.put("apiScenarios", scenario_id, scenario_doc)
        scenario_runs.append(scenario_doc)
        report(10 + int(89 * index / total),
               f"已执行 {index}/{total} · 场景 {scenario_doc.get('name') or scenario_id} {verdict}")

    # C2：套件执行后追加覆盖率趋势点（低于阈值时前端可看到告警）
    try:
        from .. import coverage_trend
        coverage_trend.append_snapshot(pid, trigger=f"套件 {suite.get('name', suite_id)}")
    except Exception:  # noqa: BLE001 —— 趋势记录失败不影响执行结果
        pass
    seq = len([r for r in store.all("reports", pid) if r.get("suiteId") == suite_id]) + 1
    for row in results:
        row["durationMs"] = row.get("elapsedMs", 0)
    doc = api_report.create_report(
        pid, name=f"{suite.get('name', suite_id)} #{seq}", trigger="suite",
        operator=task.get("trigger") or "系统", environment={"baseUrl": env.base_url},
        filter_spec={"suiteId": suite_id, "caseIds": suite.get("caseIds") or []},
        results=results, suite_id=suite_id, task_id=task["id"], started=started,
        execution={"executionType": "套件", "trigger": str(payload.get("trigger") or "手动"),
                   "targetName": str(suite.get("name") or suite_id), "executionConcurrency": concurrency,
                   "executionMode": execution_mode})
    for scenario_doc in scenario_runs:
        scenario_doc["lastRun"]["reportId"] = doc["id"]
        store.put("apiScenarios", str(scenario_doc.get("id")), scenario_doc)
    suite["lastResult"] = doc["result"]
    suite["lastRunAt"] = now_label()
    suite["count"] = doc["total"]
    store.put("suites", suite_id, suite)

    # 执行失败自动提缺陷草稿（地基二两阶段提交：人工确认才转正，草稿不进统计；同因去重）
    try:
        for row in results:
            if row.get("verdict") not in api_report.FAIL_VERDICTS:
                continue
            defect_service.create_draft(
                pid,
                title=f"{row.get('title') or row.get('caseId')} 执行失败",
                source="执行失败",
                trigger=f"套件执行 · {suite.get('name', suite_id)}",
                case_id=row.get("caseId", ""),
                run_id=task["id"],
                requirement_id=row.get("requirementId", ""),
                environment=env.base_url,
                category=row.get("category", ""),
                detail=row.get("detail") or f"判定 {row.get('verdict')}",
                evidence={"verdict": row.get("verdict"), "http": row.get("http"), "code": row.get("code"),
                          "reportId": doc["id"]},
            )
    except Exception:  # noqa: BLE001 —— 草稿生成失败不影响执行结果本身
        report(99, "缺陷草稿生成异常（不影响本次执行结果）")

    return f"通过 {doc['passed']}/{doc['total']}，失败 {doc['failed']}，跳过 {doc['skipped']}"


@router.post("/api-suites/{suite_id}/run")
def run_suite(
    suite_id: str,
    body: SuiteRunRequest | None = None,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """真实执行套件（地基一 W2）：后台任务驱动，立即返回任务记录，前端轮询进度。"""
    suite = must_doc("suites", suite_id, pid)
    payload = {"suiteId": suite_id}
    if body:
        payload.update({
            "envId": body.envId,
            "timeoutSeconds": max(0, body.timeoutSeconds),
            "retries": max(0, body.retries),
            "concurrency": normalize_task_concurrency({"concurrency": body.concurrency}),
            "executionMode": normalize_execution_mode({"executionMode": body.executionMode}),
        })
    task = task_runner.dispatch(
        pid,
        f"套件执行 · {suite.get('name', suite_id)}",
        "测试执行",
        user.name,
        kind="api_suite_run",
        payload=payload,
    )
    return ok(task)


def _report_with_defaults(item: dict[str, Any]) -> dict[str, Any]:
    doc = dict(item)
    doc.setdefault("executionType", "套件")
    doc.setdefault("trigger", "手动")
    result = doc.get("result")
    doc.setdefault("status", "通过" if result == "成功" else ("已停止" if result == "已停止" else "失败"))
    doc.setdefault("targetName", doc.get("name") or "")
    doc.setdefault("startedAt", doc.get("createdAt") or "")
    doc.setdefault("durationMs", 0)
    return doc


@router.get("/automation-reports")
def list_automation_reports(source: str = "", result: str = "", trigger: str = "",
                            keyword: str = "", limit: int = 100,
                            pid: str = Depends(project_scope)) -> dict[str, Any]:
    """统一自动化报告：API/回归执行报告 + WebUI 单条/批量执行记录。"""
    return ok(automation_reports.list_reports(
        pid, source=source, result=result, trigger=trigger, keyword=keyword, limit=limit))


@router.get("/automation-reports/{report_id}")
def automation_report_detail(report_id: str, source: str = "api",
                             pid: str = Depends(project_scope)) -> dict[str, Any]:
    try:
        return ok(automation_reports.detail(pid, report_id, source))
    except KeyError:
        raise HTTPException(404, "报告不存在") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.get("/api-reports")
def list_reports(
    executionType: str | None = None,
    status: str | None = None,
    trigger: str | None = None,
    caseId: str | None = None,
    scenarioId: str | None = None,
    suiteId: str | None = None,
    taskId: str | None = None,
    from_: str | None = Query(None, alias="from"),
    to: str | None = None,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    cases_by_id = {str(case.get("id")): case for case in store.all("testCases", pid)}
    for item in store.all("reports", pid):
        doc = _report_with_defaults(item)
        # 历史报告没有 endpoint：按 caseId 回填接口，层级视图才能按接口分组
        for detail in doc.get("details") or []:
            if detail.get("endpoint"):
                continue
            case = cases_by_id.get(str(detail.get("caseId") or ""))
            if case:
                detail["endpoint"] = case.get("relatedApi") or case.get("target") or ""
                detail["protocol"] = case.get("protocol") or detail.get("protocol") or "http"
        if doc != item:
            store.put("reports", doc["id"], doc)
        items.append(doc)
    if executionType:
        items = [item for item in items if item.get("executionType") == executionType]
    if status:
        items = [item for item in items if item.get("status") == status]
    if trigger:
        items = [item for item in items if item.get("trigger") == trigger]
    if caseId:
        items = [item for item in items if any(
            str((detail or {}).get("caseId") or "") == caseId
            for detail in (item.get("details") or []))]
    if scenarioId:
        items = [item for item in items if item.get("scenarioId") == scenarioId or any(
            str((detail or {}).get("scenarioId") or "") == scenarioId
            for detail in (item.get("details") or []))]
    if suiteId:
        items = [item for item in items if item.get("suiteId") == suiteId]
    if taskId:
        items = [item for item in items if item.get("taskId") == taskId]
    if from_:
        items = [item for item in items if str(item.get("startedAt") or item.get("createdAt") or "")[:10] >= from_]
    if to:
        items = [item for item in items if str(item.get("startedAt") or item.get("createdAt") or "")[:10] <= to]
    return ok([api_report.report_summary(item) for item in items])


class ReportBatchDelete(BaseModel):
    ids: list[str] = []


@router.post("/api-reports/batch-delete")
def batch_delete_reports(body: ReportBatchDelete, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    deleted = 0
    for report_id in body.ids:
        if store.get("reports", report_id, pid):
            store.delete("reports", report_id)
            deleted += 1
    return ok({"deleted": deleted})


class ReportMergeRequest(BaseModel):
    reportIds: list[str]
    name: str | None = None


@router.post("/api-reports/merge")
def merge_api_reports(body: ReportMergeRequest, pid: str = Depends(project_editor_scope),
                      user: User = Depends(get_current_user)) -> dict[str, Any]:
    """把一批单用例报告合并成一份批次报告，供批量执行后跳转查看。"""
    if not body.reportIds:
        raise HTTPException(400, "reportIds 不能为空")
    docs = [must_doc("reports", report_id, pid) for report_id in body.reportIds]
    results = []
    for doc in docs:
        results.extend(doc.get("results") or [])
    if not results:
        raise HTTPException(400, "所选报告没有可合并的执行证据")
    case_ids = [str(r.get("caseId")) for r in results if r.get("caseId")]
    report = api_report.create_report(
        pid, name=body.name or f"批量用例执行 · {len(case_ids)} 条", trigger="batch",
        operator=user.name, environment=docs[-1].get("environment") or {},
        filter_spec={"mergedFrom": body.reportIds, "caseIds": case_ids},
        results=results, planned=len(results))
    return ok({"reportId": report["id"], "total": report["total"], "passed": report["passed"],
               "failed": report["failed"], "skipped": report["skipped"]})


@router.get("/api-reports/{report_id}")
def report_detail(report_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = must_doc("reports", report_id, pid)
    return ok({**doc, "trigger": doc.get("reportTrigger", doc.get("trigger"))})


@router.get("/api-reports/{report_id}/junit")
def report_junit(report_id: str, pid: str = Depends(project_scope)) -> Response:
    doc = must_doc("reports", report_id, pid)
    return Response(content=api_report.junit_xml(doc), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{report_id}.xml"'})


@router.get("/api-automation/capabilities")
def automation_capabilities(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """框架能力自检：环境、凭证、落库校验、执行器、断言、报告与导出。"""
    return ok(api_report.capabilities(pid))


# ---------------- row33 Allure 报告产物 ----------------
@router.post("/api-reports/{report_id}/allure")
def build_allure_report(
    report_id: str,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """把一条执行报告转成 Allure 产物（结果目录 + HTML 站点 + zip）。

    CLI 缺失时返回 ``cliMissing=True`` 与安装指引，结果目录仍会生成，
    可用 ``allure serve <resultsDir>`` 本地查看 —— 不伪造成功。
    """
    from .. import allure_report
    from ..config import settings

    report = store.get("reports", report_id, pid)
    if not report:
        raise HTTPException(404, "报告不存在")
    root = Path(settings.upload_dir).resolve() / "allure-reports"
    try:
        result = allure_report.build_from_report(report, root)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Allure 产物生成失败：{exc}") from exc
    # 产物路径回写到报告，前端可直接引用
    store.put("reports", report_id, {
        **report,
        "projectId": report.get("projectId") or pid,
        "allure": {
            "resultsDir": result.get("resultsDir"),
            "reportDir": result.get("reportDir"),
            "ok": bool(result.get("ok")),
            "cliMissing": bool(result.get("cliMissing")),
            "zipPath": result.get("zipPath"),
            "generatedAt": now_label(),
        },
    })
    return ok(result)


@router.get("/api-reports/{report_id}/allure/status")
def allure_report_status(
    report_id: str,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """查 Allure 产物是否已生成、CLI 是否可用。"""
    from .. import allure_report
    from ..config import settings

    report = store.get("reports", report_id, pid)
    if not report:
        raise HTTPException(404, "报告不存在")
    info = report.get("allure") or {}
    root = Path(settings.upload_dir).resolve() / "allure-reports" / report_id
    report_dir = Path(info.get("reportDir") or (root / "allure-report"))
    return ok({
        "reportId": report_id,
        "generated": bool(info.get("ok")) and (report_dir / "index.html").is_file(),
        "cliAvailable": bool(allure_report.find_cli()),
        "cliPath": allure_report.find_cli(),
        "resultsDir": info.get("resultsDir") or str(root / "allure-results"),
        "reportDir": str(report_dir),
        "zipPath": info.get("zipPath"),
        "generatedAt": info.get("generatedAt"),
        "cliMissing": bool(info.get("cliMissing")),
    })


@router.get("/api-reports/{report_id}/allure/file/{path:path}")
def allure_report_file(
    report_id: str,
    path: str,
    pid: str = Depends(project_scope),
):
    """从 Allure 静态站点读文件（含路径穿越校验）。"""
    from fastapi.responses import FileResponse

    from ..config import settings

    report = store.get("reports", report_id, pid)
    if not report:
        raise HTTPException(404, "报告不存在")
    info = report.get("allure") or {}
    base = Path(info.get("reportDir") or
                (Path(settings.upload_dir).resolve() / "allure-reports" / report_id / "allure-report"))
    base = base.resolve()
    if not base.is_dir():
        raise HTTPException(404, "Allure 产物尚未生成")
    target = (base / path).resolve()
    # 越界校验：必须仍在 base 之内
    if base != target and base not in target.parents:
        raise HTTPException(400, "非法路径")
    if not target.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(target)


@router.get("/api-reports/{report_id}/allure/download")
def allure_report_download(
    report_id: str,
    pid: str = Depends(project_scope),
):
    """下载 Allure 报告 zip。"""
    from fastapi.responses import FileResponse

    report = store.get("reports", report_id, pid)
    if not report:
        raise HTTPException(404, "报告不存在")
    zip_path = (report.get("allure") or {}).get("zipPath")
    if not zip_path or not Path(zip_path).is_file():
        raise HTTPException(404, "Allure 报告包尚未生成")
    return FileResponse(zip_path, filename=f"{report_id}-allure.zip",
                        media_type="application/zip")


class TriageBody(BaseModel):
    index: int  # 失败项下标（报告 failures 数组）
    triage: str


@router.patch("/api-reports/{report_id}/triage")
def retriage_failure(
    report_id: str,
    body: TriageBody,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """人工改判业务归因（批次 5 三分法）：覆盖默认映射，技术类别不变（可追溯）。"""
    from ..failure_cluster import TRIAGE_VALUES

    if body.triage not in TRIAGE_VALUES:
        raise HTTPException(400, f"业务归因必须是 {'/'.join(TRIAGE_VALUES)} 之一")
    report = must_doc("reports", report_id, pid)
    failures = report.get("failures") or []
    if not (0 <= body.index < len(failures)):
        raise HTTPException(404, "失败项不存在")
    failures[body.index]["triage"] = body.triage
    failures[body.index]["triageBy"] = user.name
    # details 同步（按 caseId 对齐，保持两处一致）
    case_id = failures[body.index].get("caseId")
    if case_id:
        for item in report.get("details") or []:
            if item.get("caseId") == case_id and item.get("verdict") in ("不符", "无法执行", "失败"):
                item["triage"] = body.triage
                item["triageBy"] = user.name
    store.put("reports", report_id, report)
    return ok(report)


@router.post("/api-reports/{report_id}/ai-analysis")
def analyze_report(
    report_id: str,
    refresh: bool = False,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """AI 失败归因（地基一 W4 可选增强）。

    - 全部通过 → skipped，不调模型（不为「没问题」付 token）；
    - 模型输出白名单清洗，冲突随报告落库；
    - 模型不可用 → unavailable，规则聚类（报告上的 clusters）不受影响；
    - 结果缓存在报告上，refresh=true 时重新生成。
    """
    report = must_doc("reports", report_id, pid)
    cached = report.get("aiAnalysis")
    if cached and cached.get("status") == "ok" and not refresh:
        return ok(cached)
    try:
        result = failure_analysis.analyze_report(report)
    except (LLMUnavailable, LLMError) as exc:
        return ok({"status": "unavailable", "reason": str(exc)})
    report["aiAnalysis"] = result
    store.put("reports", report_id, report)
    return ok(result)


# ---------------- 执行器插件（SPI） ----------------
@router.get("/executors")
def list_executors(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """已注册的执行器插件清单 + 按项目探测平台给出的推荐执行器。

    推荐是「按证据判定」而非硬编码：App 项目→Appium、小程序→mp、Web/H5→Playwright、
    API 用例→httpx。环境未就绪的执行器 available=false，并附 environment 明细，
    前端如实提示依赖，不伪造执行能力。
    """
    from .. import project_detect
    from ..executors import registry
    plugins = registry.list_plugins()
    detection = project_detect.detect_project(pid)
    platforms = detection.get("platforms") or []
    recommendations = {
        case_type: registry.recommend(platforms, case_type)
        for case_type in ("functional", "app", "mp", "api", "pytest", "unit")
    }
    # 当前项目的默认执行器：按探测平台定，功能用例优先
    default_key = registry.recommend(platforms, "functional")
    return ok({
        "items": plugins,
        "platforms": platforms,
        "caseTypes": detection.get("caseTypes") or [],
        "defaultKey": default_key,
        "recommendations": recommendations,
        "stats": {
            "total": len(plugins),
            "available": sum(1 for p in plugins if p["available"]),
        },
        "note": "执行器采用插件 SPI；推荐按项目探测平台（app/web/h5/mp/backend）判定，不硬编码",
    })


# ---------------- webui ----------------
@router.get("/ui/pages")
def list_ui_pages(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("uiPages", pid))


@router.get("/ui/elements")
def list_ui_elements(pageId: str | None = None, pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = store.all("uiElements", pid)
    if pageId:
        items = [item for item in items if item.get("pageId") == pageId]
    return ok(items)


@router.post("/ui/elements")
def create_ui_element(body: ElementCreate, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    page = must_doc("uiPages", body.pageId, pid)
    element = {
        "id": uid("E"), "projectId": pid, "pageId": page["id"], "pageName": page["name"],
        "name": body.name, "selectorType": body.selectorType, "selectorValue": body.selectorValue,
    }
    store.put("uiElements", element["id"], element)
    return ok(element)


@router.delete("/ui/elements/{element_id}")
def delete_ui_element(element_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    must_doc("uiElements", element_id, pid)
    store.delete("uiElements", element_id)
    return ok(None)


@router.get("/ui/scripts")
def list_ui_scripts(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("uiScripts", pid))


@router.post("/ui/scripts")
def create_ui_script(body: ScriptCreate, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    # C3：平台产物安全扫描（AI 生成/自然语言生成的脚本落库前卡点）
    from .. import artifact_scan
    try:
        scan = artifact_scan.assert_safe(body.name, body.content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    script = {
        "id": uid("US"), "projectId": pid, "name": body.name, "framework": body.framework,
        "content": body.content, "updatedAt": now_label(), "status": "启用",
        "scan": scan,
    }
    store.put("uiScripts", script["id"], script)
    return ok(script)


@router.put("/ui/scripts/{script_id}")
def save_ui_script(script_id: str, body: ScriptUpdate, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    from .. import artifact_scan
    script = must_doc("uiScripts", script_id, pid)
    try:
        script["scan"] = artifact_scan.assert_safe(script.get("name", script_id), body.content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    script["content"] = body.content
    script["updatedAt"] = now_label()
    store.put("uiScripts", script_id, script)
    return ok(script)


def _media_payload(run_id: str, media: dict | None) -> dict[str, Any]:
    """把落盘的步骤截图/视频转成可直接访问的签名 URL。"""
    media = media or {}
    shots = []
    for s in media.get("steps") or []:
        name = (s or {}).get("name")
        if name:
            shots.append({"index": s.get("index"), "name": name,
                          "url": ui_media.media_url(run_id, name)})
    video = media.get("video") or ""
    return {
        "steps": shots,
        "video": video,
        "videoUrl": ui_media.media_url(run_id, video) if video else "",
        "bytes": media.get("bytes") or 0,
    }


def _run_item(doc: dict[str, Any]) -> dict[str, Any]:
    """单条执行记录 → 列表项（兼容历史数据：steps 曾是数字、无媒体）。"""
    rid = doc.get("id") or ""
    raw_steps = doc.get("steps")
    steps = raw_steps if isinstance(raw_steps, list) else []
    media = _media_payload(rid, doc.get("media"))
    verdict = doc.get("verdict") or doc.get("result") or ""
    return {
        "id": rid, "kind": "single",
        "title": doc.get("script") or doc.get("caseTitle") or rid,
        "caseId": doc.get("caseId") or "", "browser": doc.get("browser") or "",
        "result": doc.get("result") or verdict, "verdict": verdict,
        "caseCount": 1,
        "passed": 1 if verdict == "通过" else 0,
        "failed": 1 if verdict == "失败" else 0,
        "shots": len(media["steps"]),
        "hasVideo": bool(media["video"]),
        "media": media,
        "mediaPruned": bool(doc.get("mediaPruned")),
        "time": doc.get("time") or "", "duration": doc.get("duration") or "",
        "startedAtMs": int(doc.get("startedAtMs") or 0),
        "steps": steps,
        "finalUrl": doc.get("finalUrl") or "", "pageText": doc.get("pageText") or "",
        "orderNo": doc.get("orderNo") or "",
        "assertions": int(doc.get("assertions") or 0),
        "assertionsPassed": int(doc.get("assertionsPassed") or 0),
    }


def _batch_item(doc: dict[str, Any]) -> dict[str, Any]:
    """批量执行记录 → 列表项（执行记录里只显示一行，点进去看逐条）。"""
    rid = doc.get("id") or ""
    results = doc.get("results") or []
    shots = sum(len((r.get("media") or {}).get("steps") or []) for r in results)
    has_video = any((r.get("media") or {}).get("video") for r in results)
    failed = int(doc.get("failed") or 0)
    executed = int(doc.get("executed") or len(results))
    running = doc.get("status") == "running"
    verdict = "执行中" if running else ("未执行" if executed == 0 else ("失败" if failed else "通过"))
    return {
        "id": rid, "kind": "batch",
        "title": doc.get("title") or f"批量执行 · {len(results)} 条",
        "caseId": "", "browser": doc.get("browser") or "Chromium(批量)",
        "result": verdict, "verdict": verdict,
        "caseCount": int(doc.get("executed") or len(results)),
        "passed": int(doc.get("passed") or 0), "failed": failed,
        "shots": shots, "hasVideo": has_video,
        "media": {"steps": [], "video": "", "videoUrl": "", "bytes": int(doc.get("mediaBytes") or 0)},
        "mediaPruned": bool(doc.get("mediaPruned")),
        "time": doc.get("startedAt") or "", "duration": f"{doc.get('totalSeconds') or 0}s",
        "startedAtMs": int(doc.get("startedAtMs") or 0),
        "status": doc.get("status") or "finished",
        "steps": [], "finalUrl": "", "pageText": "", "orderNo": "",
        "assertions": sum(int(r.get("assertions") or 0) for r in results),
        "assertionsPassed": sum(int(r.get("assertionsPassed") or 0) for r in results),
    }


@router.get("/ui/runs")
def list_ui_runs(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """执行记录：单条 + 批次合并，按开始时间倒序。

    批量执行只出现一条（kind=batch），点进去是 /ui/batches/{id} 的子页面；
    单条记录在本页展开抽屉（含每步截图与视频）。
    """
    singles = [_run_item(d) for d in store.all("uiRuns", pid)]
    batches = [_batch_item(d) for d in store.all("uiBatches", pid)]
    items = singles + batches

    def sort_key(it: dict[str, Any]):
        return (it.get("startedAtMs") or 0, it.get("time") or "")

    items.sort(key=sort_key, reverse=True)
    total = len(items)
    passed = sum(1 for r in items if r.get("verdict") == "通过")
    failed = sum(1 for r in items if r.get("verdict") == "失败")
    seconds = []
    for r in items:
        d = str(r.get("duration") or "")
        if d.endswith("ms"):
            try:
                seconds.append(float(d[:-2]) / 1000)
            except ValueError:
                pass
        elif d.endswith("s"):
            try:
                seconds.append(float(d[:-1]))
            except ValueError:
                pass
    return ok({
        "items": items,
        "stats": {
            "total": total,
            "passed": passed,
            "failed": failed,
            "avgSeconds": round(sum(seconds) / len(seconds), 1) if seconds else 0,
            "batches": len(batches),
            "singles": len(singles),
        },
        "media": ui_media.stats(),
    })


@router.get("/ui/batches/{batch_id}")
def get_ui_batch(batch_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """批次详情：一条批次记录点进去的子页面数据（逐条用例 + 每步截图/视频）。"""
    doc = store.get("uiBatches", batch_id, pid)
    if not doc:
        raise HTTPException(404, "批次不存在或已被清理")
    cases = []
    for r in doc.get("results") or []:
        run_id = f"{batch_id}__{r.get('caseId', '')}"
        cases.append({
            "caseId": r.get("caseId", ""), "caseTitle": r.get("caseTitle", ""),
            "module": r.get("module", ""), "pageObject": r.get("pageObject", ""),
            "writeFlow": bool(r.get("writeFlow")), "verdict": r.get("verdict", ""),
            "assertions": int(r.get("assertions") or 0),
            "assertionsPassed": int(r.get("assertionsPassed") or 0),
            "finalUrl": r.get("finalUrl", ""), "pageText": r.get("pageText", ""),
            "orderNos": r.get("orderNos") or [],
            "seconds": r.get("seconds") or 0,
            "steps": r.get("steps") or [],
            "media": _media_payload(run_id, r.get("media")),
        })
    return ok({
        "id": doc.get("id"), "title": doc.get("title"), "status": doc.get("status"),
        "startedAt": doc.get("startedAt"), "totalSeconds": doc.get("totalSeconds"),
        "total": doc.get("total"), "executed": doc.get("executed"),
        "passed": doc.get("passed"), "failed": doc.get("failed"),
        "partial": doc.get("partial"), "skippedCount": doc.get("skippedCount"),
        "passRate": doc.get("passRate"), "writeExecuted": doc.get("writeExecuted"),
        "mediaBytes": doc.get("mediaBytes"), "mediaPruned": bool(doc.get("mediaPruned")),
        "byPageObject": doc.get("byPageObject") or {},
        "failures": doc.get("failures") or [],
        "skippedCases": doc.get("skippedCases") or [],
        "cases": cases,
    })


@router.get("/ui/media/{run_id}/{name}")
def get_ui_media(run_id: str, name: str, k: str = "") -> FileResponse:
    """步骤截图 / 执行视频（签名 URL，无需 Header，供 <img>/<video> 直接加载）。"""
    if not ui_media.verify(run_id, name, k):
        raise HTTPException(403, "媒体链接已过期，请刷新执行记录")
    path = ui_media.file_path(run_id, name)
    if not path:
        raise HTTPException(404, "媒体文件不存在（可能已按容量策略清理）")
    media_type = "image/png" if name.lower().endswith(".png") else (
        "video/webm" if name.lower().endswith(".webm") else "application/octet-stream")
    return FileResponse(path, media_type=media_type,
                        headers={"Cache-Control": "private, max-age=3600"})


@router.get("/ui/media-stats")
def get_media_stats(_: str = Depends(project_scope)) -> dict[str, Any]:
    """媒体库用量（5GiB 预算 + 现有占用），页面底部展示。"""
    return ok(ui_media.stats())


@router.post("/ui/runs")
def run_ui_script(body: RunRequest, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    script = must_doc("uiScripts", body.scriptId, pid)
    raise HTTPException(409, "该脚本尚未绑定冻结 Test IR、资产版本与断言依据；请从可信自动化入口编译并审批后执行")


@router.get("/ui/recorder")
def list_recorder_steps(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("recorderSteps", pid))


# ---------------- UI 自动化：编译 → 复用脚本 → 共享浏览器池执行 ----------------
def _all_functional_cases(pid: str, include_archived: bool = False) -> list[dict[str, Any]]:
    return [
        c for c in store.all("testCases", pid)
        if (c.get("caseType") or ("api" if c.get("relatedApi") else "functional")) == "functional"
        and (include_archived or not c.get("archived"))
    ]


@router.post("/ui/compile")
def compile_ui_cases(body: UiCompileRequest, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """把功能用例转成 Playwright 资产并同步自动化三轴；本接口不执行脚本。"""
    from ..ui_batch_runner import compile_and_store

    cases = _all_functional_cases(pid)
    if body.caseIds:
        wanted = set(body.caseIds)
        cases = [c for c in cases if c.get("id") in wanted]
    if not cases:
        raise HTTPException(404, "没有可编译的功能测试用例")

    result = compile_and_store(pid, cases, overwrite=body.overwrite)
    return ok({
        "stats": result["stats"], "created": result["created"],
        "skipped": result["skipped"], "details": result["details"],
    })


@router.get("/ui/compile/{case_id}")
def get_compiled_case(case_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """查看单条用例的编译结果（IR + 可复用脚本）。"""
    doc = store.get("uiScripts", f"US-{case_id}", pid)
    if not doc:
        raise HTTPException(404, "该用例尚未编译，请先执行编译")
    return ok(doc)


@router.get("/ui/cases")
def ui_case_index(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """单条执行用例索引：编译一遍拿到 PO/可执行性/是否写操作，供页面选选哪条跑。

    编译是纯字符串处理（363 条约 30ms），不必落库，也就不必先点「编译全部」。
    """
    from ..ui_batch_runner import _functional_cases
    from ..ui_step_compiler import compile_batch

    compiled = compile_batch(_functional_cases(pid))["compiled"]
    items = [{
        "caseId": c["caseId"],
        "title": c["caseTitle"],
        "module": c.get("module", ""),
        "pageObject": c["summary"]["pageObject"],
        "ready": c["summary"]["ready"],
        "uiRunnable": c["summary"].get("uiRunnable", False),
        "writeFlow": c["summary"].get("writeFlow", False),
        "totalSteps": c["summary"]["total"],
        "executable": c["summary"]["executable"],
        "assertions": c["summary"].get("assertions", 0),
        # 绑定信息：来源/页面/风险，供列表显示"这条用例到底测哪个页面"
        "binding": c["summary"].get("binding") or {},
    } for c in compiled]
    return ok({
        "total": len(items),
        "ready": sum(1 for x in items if x["ready"]),
        "writeFlows": sum(1 for x in items if x["writeFlow"]),
        "cases": items,
    })


@router.post("/ui/nl-compile")
def nl_compile(
    body: dict[str, Any],
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """自然语言 → 关键字 IR → Playwright 脚本（B4）。

    LLM 只做翻译（输出受白名单约束）；不可用或输出不合法时回退规则编译。
    生成结果走既有编译/执行链路，不另起执行引擎。
    """
    from .. import nl_ir
    from ..ui_step_compiler import to_playwright_script

    title = str(body.get("title") or "自然语言用例")
    steps = [str(s) for s in (body.get("steps") or [])]
    result = nl_ir.compile_nl(title, steps)
    env = environments.get_env(pid)
    ir_case = {
        "caseId": body.get("caseId") or "NL-DRAFT",
        "caseTitle": title,
        "module": body.get("module") or "",
        "baseUrl": str(body.get("baseUrl") or env.base_url).rstrip("/"),
        "steps": [
            {"keyword": s["keyword"], "args": s["args"], "raw": s["raw"],
             "confidence": s["confidence"], "note": s["note"],
             "executable": s["keyword"] not in ("unknown", "design_check") and s["confidence"] in ("high", "medium")}
            for s in result["irSteps"]
        ],
    }
    try:
        # to_playwright_script 只接受 StepIR 字段（executable 是派生属性，需剔除）
        script_case = {**ir_case,
                       "steps": [{k: v for k, v in s.items() if k != "executable"}
                                 for s in ir_case["steps"]]}
        script = to_playwright_script(script_case)
    except Exception as exc:  # noqa: BLE001
        script = f"# 脚本生成失败：{exc}"
    from ..agent_registry import record_agent_run
    record_agent_run(
        agent_id="agent-automationscript",
        skill_id="playwright-script-generation",
        tool_ids=["playwright_gen"],
        model_info={},
        input_summary=f"自然语言生成脚本 {title}",
        result_summary=f"生成 {len(result['irSteps'])} 步脚本",
        status="ok",
        human_review_status="pending",
    )
    return ok({**result, "irCase": ir_case, "script": script})


# ---------------------------------------------------------------- 用例去重合并
@router.get("/ui/dedup")
def ui_dedup_preview(limit: int = 200, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """去重体检：363 条里有多少是同一件事被登记多次，合并后会剩多少。

    只读。返回分组明细（哪条当主用例、并掉哪些、为什么选它），供人工抽查后再执行。
    """
    from .. import ui_case_dedup

    cases = _all_functional_cases(pid, include_archived=True)
    p = ui_case_dedup.plan(cases)
    items = p.pop("items")
    return ok({**p, "items": items[:max(1, limit)]})


@router.post("/ui/dedup/apply")
def ui_dedup_apply(body: dict[str, Any] | None = None, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """执行合并：保留主用例，副本标记 archived+duplicateOf，需求/模块聚合到主用例。

    可只合并选定的组（body={"primaryIds": [...]}），默认合并全部重复组。
    """
    from .. import ui_case_dedup

    body = body or {}
    primary_ids = body.get("primaryIds") or None
    cases = _all_functional_cases(pid, include_archived=True)
    report, touched = ui_case_dedup.apply(cases, pid, ids=primary_ids)
    for doc in touched:
        store.put("testCases", doc["id"], doc)
    return ok(report)


@router.post("/ui/dedup/restore")
def ui_dedup_restore(pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """回滚去重：清掉归档标记，恢复全部用例为在册状态。"""
    from .. import ui_case_dedup

    cases = _all_functional_cases(pid, include_archived=True)
    report, touched = ui_case_dedup.restore(cases)
    for doc in touched:
        store.put("testCases", doc["id"], doc)
    return ok(report)


@router.get("/ui/dedup/groups/{case_id}")
def ui_dedup_group(case_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """反查：某条被合并的用例归到了哪条主用例；主用例又吸收了哪些副本。"""
    from .. import ui_case_dedup

    cases = _all_functional_cases(pid, include_archived=True)
    by_id = {c.get("id"): c for c in cases}
    case = by_id.get(case_id)
    if not case:
        raise HTTPException(404, "用例不存在")
    primary_id = case.get("duplicateOf") or case_id
    primary = by_id.get(primary_id) or {}
    members = [c for c in cases
               if c.get("id") == primary_id
               or c.get("duplicateOf") == primary_id
               or (case.get("duplicateOf") is None and ui_case_dedup.normalize(c.get("title") or "")
                   == ui_case_dedup.normalize(case.get("title") or ""))]
    return ok({
        "caseId": case_id,
        "isPrimary": primary_id == case_id,
        "primary": {"caseId": primary_id, "title": primary.get("title", ""),
                    "module": primary.get("module", "")},
        "members": [{"caseId": c.get("id"), "module": c.get("module", ""),
                     "requirementId": c.get("requirementId", ""),
                     "archived": bool(c.get("archived"))} for c in members],
        "requirementIds": primary.get("relatedRequirementIds") or [],
        "modules": primary.get("relatedModules") or [],
    })


# ---------------------------------------------------------------- 用例↔页面绑定
@router.get("/ui/bindings")
def ui_bindings_list(kind: str | None = None, q: str | None = None,
                     onlyNeedsReview: bool = False, limit: int = 500, offset: int = 0,
                     pid: str = Depends(project_scope)) -> dict[str, Any]:
    """用例-页面绑定体检：每条用例当前绑在哪、可不可跑、为什么不可跑。

    与 /ui/cases 的区别：这里给的是"绑定视角"，包含建议、置信度、缺口原因，
    供绑定体检页批量确认；/ui/cases 给的是"执行视角"。
    """
    from .. import ui_bindings
    from ..ui_batch_runner import _functional_cases

    pages = [p for p in ui_bindings.load_pages() if p.get("projectId") == pid] or ui_bindings.load_pages()
    cases = _functional_cases(pid)

    rows: list[dict[str, Any]] = []
    by_kind: dict[str, int] = {}
    confirmed = 0
    for c in cases:
        sug = ui_bindings.suggest(c, pages)
        res = ui_bindings.resolve(c, pages)
        # 已有显式绑定时，以生效绑定为准；否则展示规则建议
        effective = res if res.get("source") == ui_bindings.SOURCE_HUMAN else sug
        k = effective.get("kind", ui_bindings.KIND_UNBOUND)
        by_kind[k] = by_kind.get(k, 0) + 1
        if res.get("source") == ui_bindings.SOURCE_HUMAN:
            confirmed += 1
        rows.append({
            "caseId": c.get("id"), "title": c.get("title", ""), "module": c.get("module", ""),
            "priority": c.get("priority", ""), "status": c.get("status", ""),
            "kind": k, "kindLabel": ui_bindings.KIND_LABEL.get(k, k),
            "pageId": effective.get("pageId", ""), "pageName": effective.get("pageName", ""),
            "pagePath": effective.get("pagePath", ""), "poName": effective.get("poName", ""),
            "source": res.get("source", ui_bindings.SOURCE_NONE),
            "confidence": effective.get("confidence", 0),
            "needsReview": res.get("needsReview", True),
            "reason": effective.get("reason", ""),
            "suggestPageId": sug.get("pageId", ""), "suggestPageName": sug.get("pageName", ""),
            "suggestPoName": sug.get("poName", ""),
            "runnable": k == ui_bindings.KIND_UI_PO and bool(effective.get("poName")),
        })

    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    if onlyNeedsReview:
        rows = [r for r in rows if r["needsReview"]]
    if q:
        needle = q.strip().lower()
        rows = [r for r in rows if needle in (r["title"] + r["caseId"] + r["module"]).lower()]
    total = len(rows)
    bindable = sum(1 for r in rows if r["kind"] in (
        ui_bindings.KIND_UI_PO, ui_bindings.KIND_UI_NO_PO, ui_bindings.KIND_UI_AMBIGUOUS))
    page_rows = [{"pageId": p["id"], "name": p["name"], "path": p["path"],
                  "domain": p.get("domain") or "",
                  "pos": ui_bindings.PAGE_POS.get(p["path"], [])} for p in pages]
    page_rows.sort(key=lambda x: (x["domain"], x["path"]))
    return ok({
        "summary": {
            "total": len(cases), "byKind": by_kind, "confirmed": confirmed,
            "bindable": bindable,
            "needsReview": sum(1 for r in rows if r["needsReview"]),
            "runnable": sum(1 for r in rows if r["runnable"]),
        },
        "total": total, "items": rows[offset:offset + limit], "pages": page_rows,
    })


class UiBindingItem(BaseModel):
    caseId: str
    pageId: str | None = None
    # 一页多流程时由人指定；不传则按标题意图推导
    poName: str | None = None


class UiBindingWrite(BaseModel):
    items: list[UiBindingItem]
    clear: bool = False


@router.get("/ui/bindings/options")
def ui_binding_options(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """绑定选择器用的轻量选项：页面清单 + 页面→PO 映射 + PO 全集。"""
    from .. import ui_bindings
    from ..ui_page_objects import po_names

    pages = [p for p in ui_bindings.load_pages() if p.get("projectId") == pid] or ui_bindings.load_pages()
    rows = [{"pageId": p["id"], "name": p["name"], "path": p["path"],
             "domain": p.get("domain") or "", "pos": ui_bindings.PAGE_POS.get(p["path"], [])}
            for p in pages]
    rows.sort(key=lambda x: (x["domain"], x["path"]))
    return ok({"pages": rows, "poNames": po_names()})


@router.post("/ui/bindings")
def ui_bindings_write(body: UiBindingWrite, pid: str = Depends(project_editor_scope),
                      user: User = Depends(get_current_user)) -> dict[str, Any]:
    """人工确认/修改用例-页面绑定。

    写入的是用例文档本身（pageId + bindingSource=human），因此：
    - 下次编译立刻按新绑定推导 PO，不需要重新"生成脚本"；
    - 走的是普通 PUT 同样的 JSONB 存储，需求/用例导出也带着绑定；
    - 绑定变更记 audit，可回答"谁在什么时候改的"。
    """
    from .. import ui_bindings

    pages = ui_bindings.load_pages()
    by_id = {p["id"]: p for p in pages}
    updated, errors = [], []
    for item in body.items:
        case = store.get("testCases", item.caseId, pid)
        if not case:
            errors.append({"caseId": item.caseId, "error": "用例不存在"})
            continue
        if body.clear or not item.pageId:
            case["pageId"] = ""
            case["pagePath"] = ""
            case["pageName"] = ""
            case["poName"] = ""
            case["bindingSource"] = ui_bindings.SOURCE_NONE
            case.pop("bindingConfirmedAt", None)
        else:
            page = by_id.get(item.pageId)
            if not page:
                errors.append({"caseId": item.caseId, "error": f"页面不存在: {item.pageId}"})
                continue
            case["pageId"] = page["id"]
            case["pagePath"] = page["path"]
            case["pageName"] = page["name"]
            if item.poName:
                allowed = ui_bindings.PAGE_POS.get(page["path"], [])
                if item.poName not in allowed:
                    errors.append({"caseId": item.caseId,
                                   "error": f"流程 {item.poName} 不属于页面 {page['name']}"})
                    continue
                case["poName"] = item.poName
            else:
                case["poName"] = ""
            case["bindingSource"] = ui_bindings.SOURCE_HUMAN
            case["bindingConfirmedAt"] = now_label()
            case["bindingConfirmedBy"] = getattr(user, "email", "") or str(getattr(user, "id", ""))
        case["updatedAt"] = now_label()
        store.put("testCases", item.caseId, case)
        updated.append(item.caseId)

    return ok({"updated": len(updated), "caseIds": updated, "errors": errors})


@router.get("/ui/coverage/pages")
def ui_coverage_pages(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """页面视角反查：这个页面被哪些用例覆盖、能不能自动化。"""
    from .. import ui_bindings
    from ..ui_batch_runner import _functional_cases

    pages = [p for p in ui_bindings.load_pages() if p.get("projectId") == pid] or ui_bindings.load_pages()
    cases = _functional_cases(pid)
    rows = ui_bindings.page_coverage(pages, cases)
    return ok({
        "total": len(rows),
        "pagesWithPo": sum(1 for r in rows if r["poNames"]),
        "covered": sum(1 for r in rows if r["total"] > 0),
        "items": rows,
    })


@router.get("/ui/quality")
def ui_quality(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """四层质量指标。回答"这个通过率能不能信"，而不只是给一个百分比。

    L1 有效性（闸门）：绑定确认率、断言密度、样本量——决定结论能不能成立
    L2 结果：原始通过率 / 有效通过率（剔除绑定错误与未执行）
    L3 稳定：flake 率（同用例多次执行结果不一致）
    L4 覆盖：页面覆盖、用例绑定覆盖
    """
    import re as _re
    from collections import Counter, defaultdict

    from .. import ui_bindings
    from ..ui_batch_runner import _functional_cases
    from ..ui_step_compiler import compile_batch

    pages = [p for p in ui_bindings.load_pages() if p.get("projectId") == pid] or ui_bindings.load_pages()
    cases = _functional_cases(pid)
    compiled = compile_batch(cases)["compiled"]
    by_case = {c["caseId"]: c for c in compiled}

    # ---- L1 有效性
    kinds = Counter()
    confirmed = 0
    bindable = 0
    for c in cases:
        sug = ui_bindings.suggest(c, pages)
        res = ui_bindings.resolve(c, pages)
        kind = res.get("kind") if res.get("source") == ui_bindings.SOURCE_HUMAN else sug.get("kind")
        kinds[kind] += 1
        if kind in (ui_bindings.KIND_UI_PO, ui_bindings.KIND_UI_NO_PO, ui_bindings.KIND_UI_AMBIGUOUS):
            bindable += 1
        if res.get("source") == ui_bindings.SOURCE_HUMAN:
            confirmed += 1
    titles = Counter((c.get("title") or "").strip() for c in cases)
    unique_titles = len(titles)
    dup_cases = sum(v for v in titles.values() if v > 1)
    ready_cases = [c for c in compiled if c["summary"]["ready"]]
    assert_total = sum(c["summary"].get("assertions", 0) for c in ready_cases)
    density = round(assert_total / len(ready_cases), 2) if ready_cases else 0
    risks = Counter((c["summary"].get("binding") or {}).get("risk", "none") for c in compiled)

    # ---- 执行记录（单条 + 批次明细），按 caseId 聚合
    runs: list[dict[str, Any]] = [r for r in store.all("uiRuns", pid) if r.get("caseId")]
    for b in store.all("uiBatches", pid):
        for r in (b.get("results") or []):
            runs.append({**r, "batchId": b.get("id")})
    executed = len(runs)
    passed = sum(1 for r in runs if (r.get("verdict") or r.get("result")) == "通过")
    failed_runs = [r for r in runs if (r.get("verdict") or r.get("result")) == "失败"]

    # 有效执行 = 绑定到有 PO 的页面、且不是"规则认为不该走 UI"的
    effective_runs = []
    ineffective_runs = []
    for r in runs:
        c = by_case.get(r.get("caseId"))
        risk = ((c or {}).get("summary", {}).get("binding") or {}).get("risk", "none")
        (ineffective_runs if risk in ("mismatch", "blocked_no_po", "stale_po") else effective_runs).append(r)
    eff_passed = sum(1 for r in effective_runs if (r.get("verdict") or r.get("result")) == "通过")

    # 失败归因
    attr = Counter()
    for r in failed_runs:
        detail = ""
        for s in r.get("steps") or []:
            if s.get("status") == "failed":
                detail = str(s.get("detail") or "")
                break
        if not detail:
            attr["无明细"] += 1
        elif "找不到元素" in detail:
            attr["定位器失效"] += 1
        elif "不可交互" in detail or "遮挡" in detail:
            attr["元素被遮挡"] += 1
        elif _re.search(r"未出现预期文本|不应包含|URL 应|数量|未匹配到正则", detail):
            attr["断言不成立"] += 1
        elif "Timeout" in detail or "timeout" in detail:
            attr["超时"] += 1
        else:
            attr["其他"] += 1

    # ---- L3 稳定：同用例多次执行结果不一致
    per_case: dict[str, list[str]] = defaultdict(list)
    for r in runs:
        per_case[r["caseId"]].append(str(r.get("verdict") or r.get("result")))
    multi = {k: v for k, v in per_case.items() if len(v) > 1}
    flaky = {k: v for k, v in multi.items() if len(set(v)) > 1}
    durations = sorted(int(r.get("durationMs") or 0) for r in runs if r.get("durationMs"))

    def pct(p: float) -> int:
        return durations[min(len(durations) - 1, int(len(durations) * p))] if durations else 0

    # ---- L4 覆盖
    coverage_rows = ui_bindings.page_coverage(pages, cases)
    pages_with_po = sum(1 for r in coverage_rows if r["poNames"])
    covered_pages = sum(1 for r in coverage_rows if r["total"] > 0)

    # ---- 闸门：结论能不能对外说。
    # 分母用 bindable（需要绑页面的用例：ui_po + ui_page_no_po），
    # 接口/人工类用例本来就不该绑页面，算进去会稀释指标。
    confirm_rate = (confirmed / bindable * 100) if bindable else 0
    gates = []
    if executed < 20:
        gates.append(f"样本不足：仅 {executed} 次执行（建议 ≥20）")
    if density < 1:
        gates.append(f"断言密度过低：{density} 个/条（建议 ≥1）")
    if confirm_rate < 80:
        gates.append(
            f"绑定确认率 {confirm_rate:.1f}%（{confirmed}/{bindable}）："
            "多数用例仍按规则猜测的绑定执行，通过率不能作为结论"
        )
    trusted = not gates

    return ok({
        "generatedAt": now_label(),
        "gates": {"trusted": trusted, "reasons": gates},
        "l1Effectiveness": {
            "totalCases": len(cases), "uniqueTitles": unique_titles,
            "duplicateCases": dup_cases,
            "duplicateRate": round(dup_cases / len(cases) * 100, 1) if cases else 0,
            "byKind": {ui_bindings.KIND_LABEL.get(k, k): v for k, v in kinds.items()},
            "bindable": bindable, "confirmed": confirmed,
            "bindingConfirmedRate": round(confirm_rate, 1),
            "readyCases": len(ready_cases), "assertionDensity": density,
            "riskDistribution": dict(risks),
        },
        "l2Outcome": {
            "executed": executed,
            "rawPassRate": round(passed / executed * 100, 1) if executed else 0,
            "effectiveExecuted": len(effective_runs),
            "effectivePassRate": round(eff_passed / len(effective_runs) * 100, 1) if effective_runs else 0,
            "ineffectiveExecuted": len(ineffective_runs),
            "byVerdict": dict(Counter(str(r.get("verdict") or r.get("result")) for r in runs)),
            "failureAttribution": dict(attr),
            "durationP50": pct(0.5), "durationP95": pct(0.95),
        },
        "l3Stability": {
            "casesExecuted": len(per_case), "casesMultiRun": len(multi),
            "flakyCases": len(flaky), "flakeRate": round(len(flaky) / len(multi) * 100, 1) if multi else 0,
            "flakyDetail": [{"caseId": k, "verdicts": dict(Counter(v))} for k, v in list(flaky.items())[:10]],
        },
        "l4Coverage": {
            "pagesTotal": len(coverage_rows), "pagesWithPo": pages_with_po,
            "pagesCoveredByCases": covered_pages,
            "pagePoRate": round(pages_with_po / len(coverage_rows) * 100, 1) if coverage_rows else 0,
            "pageCoveredRate": round(covered_pages / len(coverage_rows) * 100, 1) if coverage_rows else 0,
        },
    })


@router.post("/ui/run-one/start")
def ui_run_one_start(body: UiRunStartRequest, pid: str = Depends(project_editor_scope),
                     user: User = Depends(get_current_user)) -> dict[str, Any]:
    from ..ui_single_runner import start_job
    return ok(start_job(pid, body.caseId, body.delayMs, body.force, body.idempotencyKey, user.name))


@router.get("/ui/run-one/status/{job_id}")
def ui_run_one_status(job_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from ..ui_single_runner import job_status
    result = job_status(job_id, pid)
    if result is None:
        raise HTTPException(404, "项目内未找到单条UI执行任务")
    return ok(result)


@router.get("/ui/run-one/latest/{case_id}")
def ui_run_one_latest(case_id: str, idempotencyKey: str | None = None,
                      pid: str = Depends(project_scope)) -> dict[str, Any]:
    must_doc("testCases", case_id, pid)
    from ..ui_single_runner import latest_job
    return ok(latest_job(case_id, pid, idempotencyKey))


@router.post("/ui/run-one")
def ui_run_one(body: UiRunOneRequest, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """同步调用者与过程弹窗共用同一单条编译/执行/证据实现。"""
    from ..ui_single_runner import run_one
    return ok(run_one(body.caseId, pid, delay_ms=body.delayMs if body.delayMs is not None else 300,
                      force=body.force))


@router.post("/ui/run-cases")
def run_ui_cases(body: UiRunRequest, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """用共享浏览器池真实执行编译后的 UI 自动化用例（步骤间 300ms 节流）。

    注意：单次请求内自建隔离池，避免 FastAPI 线程池换线程导致的 Playwright 线程亲和报错。
    """
    from ..ui_executor import BrowserPool, run_compiled

    scripts = [s for s in store.all("uiScripts", pid) if s.get("caseId") and s.get("ir")]
    if body.caseIds:
        wanted = set(body.caseIds)
        scripts = [s for s in scripts if s.get("caseId") in wanted]
    if not scripts:
        raise HTTPException(404, "没有已编译的 UI 自动化脚本，请先编译")

    results = []
    pool = BrowserPool(isolated=True)
    try:
        for s in scripts:
            report = run_compiled(s["ir"], delay_ms=body.delayMs or 300, pool=pool, project_id=pid)
            report["caseTitle"] = s.get("caseTitle", "")
            results.append(report)
            run = {
                "id": uid("UR"), "projectId": pid, "script": s.get("name", ""),
                "caseId": s.get("caseId", ""), "browser": "Chromium(shared-pool)",
                "result": "成功" if report["verdict"] == "通过" else report["verdict"],
                "verdict": report["verdict"], "steps": report["steps"],
                "screenshot": report.get("screenshot", ""),
                "duration": f"{report['durationMs']}ms", "time": now_label(),
            }
            store.put("uiRuns", run["id"], run)
    finally:
        try:
            pool.close()
        except Exception:  # noqa: BLE001
            pass

    return ok({
        "total": len(results), "passed": sum(1 for r in results if r["verdict"] == "通过"),
        "failed": sum(1 for r in results if r["verdict"] == "失败"),
        "partial": sum(1 for r in results if r["verdict"] == "部分可执行"),
        "results": results,
    })


@router.get("/ui/pool-status")
def ui_pool_status(_: str = Depends(project_scope)) -> dict[str, Any]:
    """查看共享浏览器池资源状态（架构可观测性）。"""
    from ..ui_executor import POOL
    return ok(POOL.status())


# ---------------- UI 自动化：批量真实执行（任务集合持久化 + 轮询） ----------------
@router.post("/ui/run-batch")
def ui_run_batch(
    body: UiBatchRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """启动批量真实执行任务（100+ 条同步执行会 HTTP 超时，故走后台任务）。

    地基一 W3：任务记录持久化到 tasks 集合，进度在任务悬浮窗实时可见，
    服务重启后任务不丢失（进行中的由启动清扫标记为中断）。
    """
    from ..ui_batch_runner import start_job
    job_id = start_job(pid, limit=body.limit, max_write=body.maxWrite,
                       delay_ms=body.delayMs or 300, case_ids=body.caseIds or None,
                       only_confirmed=body.onlyConfirmed, trigger=user.name)
    return ok({"jobId": job_id, "status": "running",
               "note": f"已启动：最多 {body.limit} 条，写操作配额 {body.maxWrite}"
                       + ("，仅已确认绑定" if body.onlyConfirmed else "")})


@router.get("/ui/run-batch/{job_id}")
def ui_run_batch_status(job_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """轮询批量执行进度；完成后返回完整汇总（含每步状态与截图）。"""
    from ..ui_batch_runner import job_status
    job = job_status(job_id, pid)
    if not job:
        raise HTTPException(404, "任务不存在或已被清理")
    return ok(job)


@router.post("/ui/compile-all")
def ui_compile_all(pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """重新编译全部功能用例（v2：PO 真实操作 + 业务断言），落库 uiScripts。"""
    from ..ui_batch_runner import compile_and_store
    result = compile_and_store(pid)
    return ok({"stats": result["stats"]})


@router.post("/ui/recorder")
def add_recorder_step(body: RecorderStepIn, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    steps = store.all("recorderSteps", pid)
    step_id = max([int(step.get("id", 0)) for step in steps] + [0]) + 1
    store.put("recorderSteps", str(step_id), {"id": step_id, "projectId": pid, **body.model_dump()})
    return ok(store.all("recorderSteps", pid))


@router.delete("/ui/recorder")
def clear_recorder_steps(pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    store.replace("recorderSteps", [], project_id=pid)
    return ok([])


# ---------------- 前端代码覆盖率（C4） ----------------
class FeCoverageBody(BaseModel):
    """采集前端覆盖率：routes 为空时取项目已登记页面里匹配该 baseUrl 的路由（最多 10 条）。"""

    baseUrl: str = ""
    routes: list[str] = []
    waitMs: int = 2500


@router.post("/webui/frontend-coverage")
def start_frontend_coverage(
    body: FeCoverageBody,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """启动前端覆盖率采集（后台线程；Playwright sync API 需独立线程）。"""
    from .. import frontend_coverage

    base = (body.baseUrl or ui_page_objects.BASE_URL).rstrip("/")
    routes = [r for r in body.routes if r.strip()][:10]
    if not routes:
        # 默认取页面实体里同端口的 3 个代表性路由
        limit = 3
        routes = [p["path"] for p in _pages_for_base(pid, base)][:limit]
    if not routes:
        raise HTTPException(400, "缺少路由：请填写页面路径（如 /cart）或确认已登记页面实体")
    run_id = frontend_coverage.run_async(pid, base, routes, max(500, min(body.waitMs, 8000)))
    return ok({"runId": run_id, "baseUrl": base, "routes": routes,
               "message": f"已启动前端覆盖率采集（{len(routes)} 个路由），完成后在列表中查看"})


def _pages_for_base(pid: str, base: str) -> list[dict[str, str]]:
    """页面实体 → 路由：id 形如 page:{system}:{route}，system 含 admin 的归管理端。"""
    from ..store import store as _store

    out = []
    for p in _store.all("trace_pages", pid):
        parts = str(p.get("id", "")).split(":", 2)
        if len(parts) < 3:
            continue
        system, route = parts[1], parts[2]
        is_admin = "admin" in system.lower()
        base_is_admin = "5173" in base
        if is_admin == base_is_admin:
            out.append({"system": system, "path": route})
    return out


@router.get("/webui/frontend-coverage/runs")
def list_frontend_coverage(pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import frontend_coverage
    items = frontend_coverage.list_runs(pid)
    return ok({"items": items, "runs": len(items)})


# ---------------- 小程序测试（接入位 + 环境检测） ----------------
@router.get("/mp/status")
def mp_status(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """小程序测试环境：检测到的 mp 工程 + CLI 可用性 + 用例数（不伪造执行能力）。"""
    import shutil

    from .. import project_detect
    from ..executors import registry

    detection = project_detect.detect_project(pid)
    mp_repos = [r for r in detection["byRepo"] if "mp" in r["platforms"]]
    cli_env = __import__("os").environ.get("MINIPROGRAM_CLI", "")
    cli_path = cli_env or shutil.which("miniprogram-ci") or ""
    plugin = registry.get("mp")
    cases = [c for c in store.all("testCases", pid)
             if not c.get("archived") and c.get("caseType") == "mp"]
    return ok({
        "projects": mp_repos,
        "cli": {"configured": bool(cli_path), "path": cli_path,
                "hint": "需安装微信开发者工具（开启服务端口）并配置 MINIPROGRAM_CLI 与 appid"},
        "executor": {"key": "mp", "available": bool(plugin and plugin.available())},
        "cases": {"total": len(cases),
                  "executed": sum(1 for c in cases if (c.get("lastRun") or {}).get("verdict"))},
    })


@router.post("/mp/run/{case_id}")
def mp_run(case_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """小程序用例执行入口：环境未就绪时返回明确指引（不伪造执行结果）。"""
    from ..executors import registry

    case = must_doc("testCases", case_id, pid)
    plugin = registry.get("mp")
    if not plugin:
        raise HTTPException(500, "小程序执行器未注册")
    if not plugin.available():
        return ok({
            "verdict": "无法执行",
            "detail": "小程序自动化环境未就绪：需微信开发者工具 CLI（MINIPROGRAM_CLI）与 appid",
            "hint": [
                "安装微信开发者工具并开启「安全设置 → 服务端口」",
                "设置环境变量 MINIPROGRAM_CLI 指向 cli 可执行文件",
                "在「仓库接入」登记小程序工程的 appid",
            ],
        })
    outcome = plugin.run(case)
    return ok(outcome)


# ---------------- app automation ----------------
@router.get("/app/devices")
def list_devices(_: str = Depends(project_scope)) -> dict[str, Any]:
    # 真机 + 模拟器 + 云测机器；模拟器/云测在线状态按真实现探测刷新（不伪造在线）
    from ..app_devices import ensure_device_catalog
    from .. import app_nodes

    app_nodes.stale_nodes_offline()
    return ok(ensure_device_catalog())


@router.post("/app/devices/{device_id}/toggle")
def toggle_device(device_id: str, _: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = store.get("devices", device_id)
    if not device:
        raise HTTPException(404, "设备不存在")
    if device.get("status") == "在线":
        device["status"] = "离线"
        device["occupancy"] = "-"
    else:
        device["status"] = "在线"
        device["occupancy"] = "空闲"
    store.put("devices", device_id, device)
    return ok(store.all("devices"))


@router.post("/app/devices/{device_id}/release")
def release_device(device_id: str, _: str = Depends(project_editor_scope)) -> dict[str, Any]:
    device = store.get("devices", device_id)
    if not device:
        raise HTTPException(404, "设备不存在")
    device["occupancy"] = "空闲"
    store.put("devices", device_id, device)
    return ok(store.all("devices"))


@router.get("/app/flows")
def list_flows(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("flowNodes", pid))


@router.put("/app/flows")
def save_flows(body: FlowSave, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    store.replace("flowNodes", body.nodes, id_key="id", project_id=pid)
    return ok(store.all("flowNodes", pid))


def _resign_app_run_media(run: dict[str, Any]) -> dict[str, Any]:
    """执行时签发的媒体 URL 12 小时后会过期；列表返回前刷新签名。"""
    item = deepcopy(run)
    run_id = str(item.get("id") or "")
    evidence = item.get("evidence")
    if isinstance(evidence, dict):
        for key in ("screenshots", "hierarchy"):
            if isinstance(evidence.get(key), list):
                evidence[key] = [app_media.resign_url(run_id, u) for u in evidence[key]]
        for key in ("videoUrl", "deviceLog", "trace"):
            if evidence.get(key):
                evidence[key] = app_media.resign_url(run_id, evidence[key])
    for step in item.get("steps") or []:
        for key in ("screenshotUrl", "hierarchyUrl", "logUrl", "traceUrl"):
            if step.get(key):
                step[key] = app_media.resign_url(run_id, step[key])
    return item


@router.get("/app/runs")
def list_app_runs(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok([_resign_app_run_media(r) for r in store.all("appRuns", pid)])


@router.post("/app/runs")
def run_app_flow(body: AppRunRequest, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    run = {
        "id": uid("AR"), "projectId": pid, "flow": body.flow, "device": body.device,
        "result": "成功", "time": now_label(), "duration": "58s",
    }
    store.put("appRuns", run["id"], run)
    return ok(run)


# ---------------- 平台产物安全扫描（C3） ----------------
class ArtifactScanBody(BaseModel):
    kind: str = "script"   # script / package / document
    name: str = ""
    content: str = ""


@router.post("/security/scan-artifact")
def scan_artifact(body: ArtifactScanBody, _: str = Depends(project_scope)) -> dict[str, Any]:
    """扫描平台产物（AI 生成脚本、上传包内文本、文档）：高危阻断 / 中危警告。"""
    from .. import artifact_scan
    report = artifact_scan.scan_text(body.name or body.kind, body.content)
    report["kind"] = body.kind
    return ok(report)


# ---------------- 任务重放注册（地基一 W1：服务端重试入口） ----------------

def _describe_split(result: dict[str, Any]) -> str:
    proposal = result.get("splitProposal") or {}
    return f"提出 {len(proposal.get('children', []))} 个子需求（{proposal.get('mode', '?')}）"


def _rerun_split_requirement(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    requirement_id = str(payload["requirementId"])
    with SessionLocal() as db:
        _result, task = task_service.record_with_task(
            pid,
            src.get("name") or f"需求拆分 · {requirement_id}",
            src.get("type") or "生成",
            user_name,
            lambda _t: _split_impl(requirement_id, pid, db),
            kind="split_requirement",
            payload=payload,
            describe=_describe_split,
        )
        return task


def _rerun_generate_cases(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    body = GenerateCasesRequest(**payload)
    with SessionLocal() as db:
        _result, task = task_service.record_with_task(
            pid,
            src.get("name") or "AI 生成用例",
            src.get("type") or "生成",
            user_name,
            lambda _t: _dispatch_case_generation(body, pid, user_name, db),
            kind="generate_cases",
            payload=payload,
            describe=_describe_case_generation,
        )
        return task


def _rerun_agent_generate(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    """重跑历史生成任务时同样走统一 Skill，不再调用历史生成器。"""
    body = AgentCaseGenerateRequest(**payload)
    _reject_agent_version(body)
    from ..skills.registry import SkillUnavailable
    from ..testcase_design.service import generate_drafts

    def _run(_t: dict[str, Any]) -> dict[str, Any]:
        if not body.requirementId:
            raise HTTPException(400, "生成用例需要指定需求")
        req, analysis, existing = _load_skill_context(pid, body.requirementId)
        try:
            result = generate_drafts(req, analysis, existing, pid, body.includeTitles)
        except SkillUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if body.dryRun:
            return {"message": f"预览完成（未落库）：可新增 {result['generated']} 条",
                    "totalCases": result["generated"]}
        return _persist_skill_drafts(pid, result)

    _result, task = task_service.record_with_task(
        pid,
        src.get("name") or "AI 生成用例 · 测试工程师AGENT",
        src.get("type") or "生成",
        user_name,
        _run,
        kind="agent_generate_cases",
        payload=payload,
        describe=lambda r: r["message"],
    )
    return task


task_service.register_rerunnable("split_requirement", _rerun_split_requirement)
task_service.register_rerunnable("generate_cases", _rerun_generate_cases)
task_service.register_rerunnable("agent_generate_cases", _rerun_agent_generate)


def _rerun_suite(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    suite_id = str(payload["suiteId"])
    suite = store.get("suites", suite_id, pid)
    if not suite:
        raise HTTPException(404, f"套件不存在: {suite_id}")
    return task_runner.dispatch(
        pid,
        src.get("name") or f"套件执行 · {suite.get('name', suite_id)}",
        src.get("type") or "测试执行",
        user_name,
        kind="api_suite_run",
        payload=payload,
    )


def _rerun_api_batch(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    filters = payload.get("filters") or {}
    cases = _filter_cases(store.all("testCases", pid), filters)
    if not cases:
        raise HTTPException(400, "没有匹配的接口用例")
    return task_runner.dispatch(
        pid,
        src.get("name") or f"接口批量执行 · {len(cases)} 条",
        src.get("type") or "测试执行",
        user_name,
        kind="api_case_batch_run",
        payload=payload,
    )


task_runner.register("api_suite_run", _suite_executor)
task_runner.register("api_scenario_run", scenario_runner.execute)
task_runner.register("api_spec_parse", _parse_api_spec_executor)
task_service.register_rerunnable("api_suite_run", _rerun_suite)
task_runner.register("api_case_batch_run", _batch_executor)
task_service.register_rerunnable("api_case_batch_run", _rerun_api_batch)


def _rerun_ui_batch(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    from .. import ui_batch_runner  # noqa: F401 —— 确保 ui_batch_run 执行器已完成注册
    return task_runner.dispatch(
        pid,
        src.get("name") or "WebUI 批量执行",
        src.get("type") or "WebUI",
        user_name,
        kind="ui_batch_run",
        payload=payload,
    )


task_service.register_rerunnable("ui_batch_run", _rerun_ui_batch)
