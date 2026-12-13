"""追溯平台 API（v2.1 · MVP）。

挂载于 /api/v1/trace，统一 X-Project-Id 隔离 + RBAC + 审计。
"""
from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth import (
    ROLE_ADMIN, ROLE_DEVELOPER, ROLE_REVIEWER,
    get_current_user, project_editor_scope, project_reviewer_scope, project_scope, project_role,
)
from ..db import get_db
from ..models import Project, Requirement, User
from ..response import ok
from ..release_regression import (
    freeze_repositories, freeze_test_assets, next_release_sequence, repository_choices,
    set_case_applicability, test_asset_diff,
)
from ..trace_models import (
    ReleaseRepositoryRef, TestCaseApplicability, TestCaseRevision,
    TraceApi, TraceAuditLog, TraceCodeArtifact, TracePage, TraceRelation, TraceRelease, TraceTable,
)

router = APIRouter(prefix="/trace")

# 实体类型 -> 模型/表名映射
ENTITY_MAP: dict[str, tuple[Any, str]] = {
    "requirement": (Requirement, "requirements"),
    "page": (TracePage, "trace_pages"),
    "api": (TraceApi, "trace_apis"),
    "code_artifact": (TraceCodeArtifact, "trace_code_artifacts"),
    "table": (TraceTable, "trace_tables"),
}
# 合法关系：src_type -> 允许的 (rel_type, dst_type)
VALID_RELATIONS: dict[str, set[tuple[str, str]]] = {
    "requirement": {("SPLITS_INTO", "page"), ("DERIVED_FROM", "requirement"), ("TRIGGERS", "api")},
    "page": {("TRIGGERS", "api")},
    "api": {("EXPOSED_BY", "code_artifact"), ("READS_WRITES", "table"), ("CROSS_DB_READ", "table")},
    "code_artifact": {("READS_WRITES", "table"), ("CROSS_DB_READ", "table")},
    "table": set(),
}
REVERSE_LABEL = {
    "SPLITS_INTO": "支撑需求", "TRIGGERS": "被触发", "EXPOSED_BY": "实现接口",
    "READS_WRITES": "被读写", "CROSS_DB_READ": "被跨库读", "DERIVED_FROM": "包含子需求",
}

# 关系语义字典：把枚举翻译成人话，并给出类别（用于前端配色/分组）
# category: structure 结构拆解 / call 调用 / implement 实现 / data 数据读写 / derive 派生
RELATION_META: list[dict[str, Any]] = [
    {
        "type": "SPLITS_INTO", "label": "拆分为", "reverseLabel": "支撑需求",
        "category": "structure", "from": "requirement", "to": "page",
        "question": "这条需求由哪几个功能页面承载？",
        "example": "REQ-018 优惠券 → 确认订单页 / 优惠券管理页",
        "note": "需求拆解，是追溯链的起点",
    },
    {
        "type": "TRIGGERS", "label": "调用接口", "reverseLabel": "被页面调用",
        "category": "call", "from": "page", "to": "api",
        "question": "这个页面会发起哪些请求？",
        "example": "确认订单页 → POST /api/orders",
        "note": "页面与接口的调用关系",
    },
    {
        "type": "EXPOSED_BY", "label": "由代码实现", "reverseLabel": "实现该接口",
        "category": "implement", "from": "api", "to": "code_artifact",
        "question": "这个接口最终落在哪个类/方法上？",
        "example": "POST /api/orders → OrderController#create",
        "note": "原名读起来是反的（代码暴露接口），语义上等于 IMPLEMENTS",
    },
    {
        "type": "READS_WRITES", "label": "读写数据表", "reverseLabel": "被读写",
        "category": "data", "from": "api|code_artifact", "to": "table",
        "question": "这段逻辑动了哪些表？",
        "example": "POST /api/orders → order / order_item / coupon",
        "note": "不区分读与写，避免枚举爆炸；读/写明细放 relation.note",
    },
    {
        "type": "CROSS_DB_READ", "label": "跨库读取", "reverseLabel": "被跨库读取",
        "category": "data", "from": "api|code_artifact", "to": "table",
        "question": "是否读了别的库？跨库会让事务与回滚失效",
        "example": "member-service → commerce.order（跨库）",
        "note": "本质是 READS_WRITES + 跨库标记，独立成枚举属于历史设计，建议后续收敛为 flag",
    },
    {
        "type": "DERIVED_FROM", "label": "派生自", "reverseLabel": "包含子需求",
        "category": "derive", "from": "requirement", "to": "requirement",
        "question": "这条子需求来自哪条主需求？",
        "example": "REQ-018-1 → REQ-018",
        "note": "需求拆分时的父子关系",
    },
]


# ---------- Schemas ----------
class RelationCreate(BaseModel):
    src_type: str
    src_id: str
    rel_type: str
    dst_type: str
    dst_id: str
    note: str = ""


class RelationConfirm(BaseModel):
    ids: list[str] = Field(default_factory=list)


class RelationReject(BaseModel):
    reason: str = ""


class ReleaseRepositoryInput(BaseModel):
    repositoryId: str = Field(min_length=1)
    sourceRef: str = Field(min_length=1, max_length=300)
    sourceKind: Literal["branch", "tag", "commit"] = "branch"


class ReleaseCreate(BaseModel):
    version: str = Field(min_length=1, max_length=20)
    name: str | None = None
    description: str = ""
    repositories: list[ReleaseRepositoryInput] = Field(default_factory=list)
    knowledgeFingerprint: str = Field(default="", max_length=64)
    supersedesReleaseId: str | None = None


class CaseApplicabilityInput(BaseModel):
    caseIds: list[str] = Field(min_length=1)
    validFromReleaseId: str
    validUntilReleaseId: str | None = None
    reason: str = ""


class ReleaseDiffQuery(BaseModel):
    from_version: str = Field(min_length=1, max_length=20)
    to_version: str = Field(min_length=1, max_length=20)


class PageCreate(BaseModel):
    name: str = Field(min_length=1)
    feature_domain: str
    code: str | None = None
    route: str | None = None
    prd_section: str | None = None
    prototype_ref: str | None = None
    business_owner: str | None = None
    description: str = ""


class ApiCreate(BaseModel):
    method: str
    path: str
    summary: str = ""
    service: str
    auth_requirement: str = "public"
    internal_calls: str = ""


class TableCreate(BaseModel):
    database_name: str
    service: str
    name: str
    schema_name: str = "public"
    columns: list[dict[str, Any]] = Field(default_factory=list)
    indexes: list[dict[str, Any]] = Field(default_factory=list)
    primary_key: str | None = None


class CodeArtifactCreate(BaseModel):
    repo: str
    service: str
    file_path: str
    entry_point: str | None = None
    commit_sha: str | None = None
    api_id: str | None = None


# ---------- helpers ----------
def _audit(db: Session, pid: str, user: User, action: str, entity_type: str | None = None,
           entity_id: str | None = None, before: dict | None = None, after: dict | None = None,
           reason: str = "") -> None:
    db.add(TraceAuditLog(
        project_id=pid, actor_id=user.id, actor_name=user.name, action=action,
        entity_type=entity_type, entity_id=entity_id,
        before_data=before or {}, after_data=after or {}, reason=reason,
    ))


def _entity_row(db: Session, etype: str, eid: str, pid: str):
    model, _ = ENTITY_MAP.get(etype, (None, ""))
    if model is None:
        raise HTTPException(400, f"未知实体类型: {etype}")
    obj = db.get(model, eid)
    project_field = "project_id"
    if obj is None or getattr(obj, project_field, None) != pid:
        raise HTTPException(404, f"{etype} 不存在: {eid}")
    return obj


def _entity_name(etype: str, obj) -> str:
    for attr in ("title", "name", "entry_point", "summary", "path"):
        v = getattr(obj, attr, None)
        if v:
            return str(v)
    return getattr(obj, "id", "")


def _normalize_index(idx: Any) -> dict[str, Any]:
    """把扫描来的索引元数据统一成 {name, columns[], unique, definition}。

    数据来源有两种形态：代码扫描拿到的是 pg_indexes 里的整条 DDL
    （只有 definition），人工登记的表可能直接给 columns。前端只认 columns 列表，
    这里统一补齐，避免 "Cannot read properties of undefined (reading 'join')"。
    """
    if isinstance(idx, str):
        return {"name": idx, "columns": [], "unique": False, "definition": ""}
    if not isinstance(idx, dict):
        return {"name": str(idx), "columns": [], "unique": False, "definition": ""}

    raw_cols = idx.get("columns")
    if isinstance(raw_cols, str):
        columns = [c.strip() for c in raw_cols.split(",") if c.strip()]
    elif isinstance(raw_cols, (list, tuple)):
        columns = [str(c) for c in raw_cols]
    else:
        columns = []

    definition = str(idx.get("definition") or idx.get("ddl") or "")
    if not columns and definition:
        # CREATE [UNIQUE] INDEX x ON schema.tbl USING btree (col_a, col_b DESC) WHERE ...
        m = re.search(r"USING\s+\w+\s*\(([^)]*)\)", definition, re.IGNORECASE)
        if not m:
            m = re.search(r"\(([^()]*(?:,[^()]*)*)\)\s*(?:WHERE|$)", definition, re.IGNORECASE)
        if m:
            columns = [c.strip().split()[0].strip('"') for c in m.group(1).split(",") if c.strip()]

    unique = idx.get("unique")
    if unique is None and definition:
        unique = "UNIQUE INDEX" in definition.upper()

    return {
        "name": str(idx.get("name") or ""),
        "columns": columns,
        "unique": bool(unique),
        "definition": definition,
    }


def _validate_relation(src_type: str, rel_type: str, dst_type: str) -> None:
    allowed = VALID_RELATIONS.get(src_type, set())
    if (rel_type, dst_type) not in allowed:
        raise HTTPException(400, f"非法关系组合: {src_type} -{rel_type}-> {dst_type}")


# ---------- 实体 CRUD ----------
@router.get("/pages")
def list_pages(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    rows = db.scalars(select(TracePage).where(TracePage.project_id == pid)).all()
    return ok([{"id": r.id, "name": r.name, "featureDomain": r.feature_domain,
                "prdSection": r.prd_section, "status": r.status} for r in rows])


@router.post("/pages")
def create_page(body: PageCreate, pid: str = Depends(project_editor_scope),
                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    exists = db.scalar(select(TracePage).where(
        TracePage.project_id == pid, TracePage.name == body.name,
        TracePage.feature_domain == body.feature_domain))
    if exists:
        raise HTTPException(409, "同名功能页面已存在")
    # ID 规范 page:{proj}:{feature}-{seq}；未给 code 时回退随机串（兼容旧调用）
    if body.code:
        seq = (db.scalar(select(func.count()).select_from(TracePage).where(
            TracePage.project_id == pid,
            TracePage.feature_domain == body.feature_domain)) or 0) + 1
        eid = f"page:{pid}:{body.code}-{seq:03d}"
    else:
        eid = f"page:{pid}:{uuid.uuid4().hex[:8]}"
    payload = body.model_dump(exclude={"code", "route"})
    if body.route and not payload.get("prototype_ref"):
        payload["prototype_ref"] = body.route
    row = TracePage(id=eid, project_id=pid, **payload)
    db.add(row); _audit(db, pid, user, "create", "page", eid, after=payload)
    db.commit()
    return ok({"id": eid})


@router.get("/search")
def trace_search(q: str, maxTokens: int = 3200,
                 entity_type: Literal['requirement', 'page', 'api', 'table'] | None = None,
                 pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """trace 图的 AI 检索出口（P2）：紧凑文本 + 1 跳上下文，按 token 预算截断。

    供 AI 用例生成、AI 助手、雷达解读复用；maxTokens 上限 8000。"""
    from .. import trace_search as search_service

    if not q.strip():
        raise HTTPException(400, "q 不能为空")
    return ok(search_service.search_graph(db, pid, q.strip(),
                                          max_tokens=min(maxTokens, 8000), entity_type=entity_type))


@router.get("/apis")
def list_apis(service: str | None = None, keyword: str | None = None,
              status: str = "active",
              pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    # staging 语义后存在 status='stale' 的失效接口：默认只展示 active，
    # status=all 时全量返回（前端据此标注失效项）
    q = select(TraceApi).where(TraceApi.project_id == pid)
    if status != "all":
        q = q.where(TraceApi.status == status)
    if service:
        q = q.where(TraceApi.service == service)
    if keyword:
        q = q.where(or_(TraceApi.path.contains(keyword), TraceApi.summary.contains(keyword)))
    rows = db.scalars(q).all()
    return ok([_api_public(db, pid, r) for r in rows])


@router.get("/api-contract")
def api_contract(path: str, method: str,
                 pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """单个接口的完整契约（含参数/请求体字段），供 API 调试面板联动。"""
    row = db.scalar(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.path == path,
        TraceApi.method == method.upper()))
    if not row:
        raise HTTPException(404, "接口不在追溯清单中")
    return ok({
        "id": row.id, "method": row.method, "path": row.path,
        "summary": row.summary, "service": row.service,
        "authRequirement": row.auth_requirement,
        "requestSchema": row.request_schema or {},
        "responseSchema": row.response_schema or {},
    })


def _api_public(db: Session, pid: str, r: TraceApi) -> dict[str, Any]:
    def cnt(etype: str, rel_type: str, reverse: bool = False) -> int:
        col = TraceRelation.dst_id if reverse else TraceRelation.src_id
        typecol = TraceRelation.dst_type if reverse else TraceRelation.src_type
        srccol = TraceRelation.src_id if reverse else TraceRelation.dst_id
        return db.scalar(select(func.count()).select_from(TraceRelation).where(
            TraceRelation.project_id == pid,
            TraceRelation.status == "confirmed",
            TraceRelation.rel_type == rel_type,
            col == r.id,
            typecol == etype,
        )) or 0
    return {
        "id": r.id, "method": r.method, "path": r.path, "summary": r.summary,
        "service": r.service, "authRequirement": r.auth_requirement,
        "status": r.status, "source": r.source,
        "upstreamRequirementCount": cnt("requirement", "TRIGGERS", reverse=True),
        "callingPageCount": cnt("page", "TRIGGERS", reverse=True),
        "readTablesCount": cnt("table", "READS_WRITES"),
    }


@router.post("/apis")
def create_api(body: ApiCreate, pid: str = Depends(project_editor_scope),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    eid = f"api:{body.method.upper()}:{body.path}"
    if db.get(TraceApi, eid):
        raise HTTPException(409, "接口已存在")
    row = TraceApi(id=eid, project_id=pid, method=body.method.upper(),
                   **{k: v for k, v in body.model_dump().items() if k != "method"})
    db.add(row); _audit(db, pid, user, "create", "api", eid, after=body.model_dump())
    db.commit()
    return ok({"id": eid})


@router.get("/tables")
def list_tables(service: str | None = None, pid: str = Depends(project_scope),
                db: Session = Depends(get_db)):
    q = select(TraceTable).where(TraceTable.project_id == pid)
    if service:
        q = q.where(TraceTable.service == service)
    rows = db.scalars(q).all()
    result = []
    for r in rows:
        upstream = db.scalar(select(func.count()).select_from(TraceRelation).where(
            TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
            TraceRelation.dst_type == "table", TraceRelation.dst_id == r.id,
        )) or 0
        result.append({
            "id": r.id, "database": r.database_name, "service": r.service,
            "schema": r.schema_name, "name": r.name,
            "columnCount": len(r.columns or []), "primaryKey": r.primary_key,
            "upstreamRequirementCount": upstream, "status": r.status,
        })
    return ok(result)


@router.post("/tables")
def create_table(body: TableCreate, pid: str = Depends(project_editor_scope),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    eid = f"table:{body.database_name}:{body.schema_name}:{body.name}"
    if db.get(TraceTable, eid):
        raise HTTPException(409, "表已存在")
    row = TraceTable(id=eid, project_id=pid, **body.model_dump())
    db.add(row); _audit(db, pid, user, "create", "table", eid, after=body.model_dump())
    db.commit()
    return ok({"id": eid})


# ---------- 代码层实体 ----------
@router.get("/code-artifacts")
def list_code_artifacts(service: str | None = None, pid: str = Depends(project_scope),
                        db: Session = Depends(get_db)):
    q = select(TraceCodeArtifact).where(TraceCodeArtifact.project_id == pid)
    if service:
        q = q.where(TraceCodeArtifact.service == service)
    rows = db.scalars(q).all()
    result = []
    for r in rows:
        upstream = db.scalar(select(func.count()).select_from(TraceRelation).where(
            TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
            TraceRelation.dst_type == "code_artifact", TraceRelation.dst_id == r.id,
        )) or 0
        downstream = db.scalar(select(func.count()).select_from(TraceRelation).where(
            TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
            TraceRelation.src_type == "code_artifact", TraceRelation.src_id == r.id,
        )) or 0
        result.append({
            "id": r.id, "repo": r.repo, "service": r.service, "filePath": r.file_path,
            "entryPoint": r.entry_point, "commitSha": r.commit_sha, "status": r.status,
            "upstreamApiCount": upstream, "downstreamTableCount": downstream,
        })
    return ok(result)


@router.post("/code-artifacts")
def create_code_artifact(body: CodeArtifactCreate, pid: str = Depends(project_editor_scope),
                         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    key = body.entry_point or body.file_path
    eid = f"code:{body.repo}:{body.service}:{key}"
    if db.get(TraceCodeArtifact, eid):
        raise HTTPException(409, "代码实体已存在")
    row = TraceCodeArtifact(id=eid, project_id=pid, **body.model_dump())
    db.add(row); _audit(db, pid, user, "create", "code_artifact", eid, after=body.model_dump())
    db.commit()
    return ok({"id": eid})


# ---------- 实体详情（双向关联） ----------
@router.get("/entity")
def entity_detail(entity_type: str, entity_id: str, pid: str = Depends(project_scope),
                  db: Session = Depends(get_db)):
    # 用查询参数而非路径参数：复合 ID 含 / 和 {} 时路径参数会被 URL 解码导致路由失配
    etype, eid = entity_type, entity_id
    obj = _entity_row(db, etype, eid, pid)
    data = {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
    for k, v in list(data.items()):
        if hasattr(v, "isoformat"):
            data[k] = v.isoformat()

    upstream = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
        TraceRelation.dst_type == etype, TraceRelation.dst_id == eid,
    )).all()
    downstream = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
        TraceRelation.src_type == etype, TraceRelation.src_id == eid,
    )).all()

    def pkg(rels: list[TraceRelation], reverse: bool) -> list[dict[str, Any]]:
        out = []
        for r in rels:
            other_type, other_id = (r.src_type, r.src_id) if reverse else (r.dst_type, r.dst_id)
            other = None
            m, _ = ENTITY_MAP.get(other_type, (None, ""))
            if m:
                other = db.get(m, other_id)
            out.append({
                "relationId": str(r.id), "relType": r.rel_type,
                "directionLabel": REVERSE_LABEL.get(r.rel_type, r.rel_type) if reverse else r.rel_type,
                "type": other_type, "id": other_id,
                "name": _entity_name(other_type, other) if other else other_id,
                "source": r.source, "confidence": r.confidence,
            })
        return out

    return ok({"entity": data, "relations": {"upstream": pkg(upstream, True),
                                              "downstream": pkg(downstream, False)}})


@router.get("/relations/meta")
def relations_meta():
    """关系类型语义字典：把 SPLITS_INTO / TRIGGERS 之类的枚举翻译成人话。"""
    return ok({"items": RELATION_META,
               "categories": {
                   "structure": "结构拆解", "call": "调用",
                   "implement": "实现", "data": "数据读写", "derive": "派生",
               }})


@router.get("/detail")
def entity_detail_full(entity_type: str, entity_id: str,
                       pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """实体详情页聚合接口：实体本身 + 上下游 + 按类型的扩展块。"""
    etype, eid = entity_type, entity_id
    obj = _entity_row(db, etype, eid, pid)
    base = {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
    for k, v in list(base.items()):
        if hasattr(v, "isoformat"):
            base[k] = v.isoformat()
    if isinstance(base.get("indexes"), list):
        base["indexes"] = [_normalize_index(x) for x in base["indexes"]]

    def rel_pkg(rel: TraceRelation, other_type: str, other_id: str, reverse: bool) -> dict[str, Any]:
        m, _ = ENTITY_MAP.get(other_type, (None, ""))
        other = db.get(m, other_id) if m else None
        meta = next((x for x in RELATION_META if x["type"] == rel.rel_type), {})
        return {
            "relationId": str(rel.id), "relType": rel.rel_type,
            "relLabel": meta.get("reverseLabel" if reverse else "label", rel.rel_type),
            "category": meta.get("category", ""),
            "type": other_type, "id": other_id,
            "name": _entity_name(other_type, other) if other else other_id,
            "subtitle": _entity_subtitle(other_type, other),
            "source": rel.source, "confidence": rel.confidence,
        }

    up = [rel_pkg(r, r.src_type, r.src_id, True) for r in db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
        TraceRelation.dst_type == etype, TraceRelation.dst_id == eid)).all()]
    down = [rel_pkg(r, r.dst_type, r.dst_id, False) for r in db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
        TraceRelation.src_type == etype, TraceRelation.src_id == eid)).all()]

    extra: dict[str, Any] = {}

    if etype == "api":
        extra["contract"] = {
            "authRequirement": obj.auth_requirement,
            "service": obj.service,
            "specRef": obj.spec_ref,
            "requestSchema": obj.request_schema or {},
            "responseSchema": obj.response_schema or {},
            "internalCalls": obj.internal_calls or "",
        }
        extra["implementations"] = [
            {"filePath": c.file_path, "entryPoint": c.entry_point, "commitSha": c.commit_sha}
            for c in db.scalars(select(TraceCodeArtifact).where(
                TraceCodeArtifact.project_id == pid,
                or_(TraceCodeArtifact.api_id == eid,
                    TraceCodeArtifact.id.in_([r["id"] for r in down if r["type"] == "code_artifact"] or [""])),
            )).all()
        ]
        extra["tables"] = [{"type": "table", "id": r["id"], "name": r["name"], "subtitle": r["subtitle"]}
                           for r in down if r["type"] == "table"]
        extra["pages"] = [{"type": "page", "id": r["id"], "name": r["name"], "subtitle": r["subtitle"]}
                          for r in up if r["type"] == "page"]
        extra["implemented"] = bool(extra["implementations"])

    elif etype == "table":
        extra["columns"] = obj.columns or []
        extra["indexes"] = [_normalize_index(x) for x in (obj.indexes or [])]
        extra["primaryKey"] = obj.primary_key
        extra["writers"] = [{"type": r["type"], "id": r["id"], "name": r["name"],
                             "relLabel": r["relLabel"]} for r in up]
        back = _walk(db, pid, etype, eid, 4, reverse=True)
        extra["requirements"] = [x for x in back if x["type"] == "requirement"]

    elif etype == "page":
        extra["requirements"] = [{"id": r["id"], "name": r["name"]}
                                 for r in up if r["type"] == "requirement"]
        for r in up:
            if r["type"] == "requirement":
                m, _ = ENTITY_MAP["requirement"]
                req = db.get(m, r["id"])
                if req:
                    extra.setdefault("requirementDetail", {
                        "id": req.id, "title": req.title, "priority": req.priority,
                        "status": req.status, "owner": req.owner_name or "",
                        "description": (req.description or "")[:600],
                    })
        extra["apis"] = [{"type": "api", "id": r["id"], "name": r["name"], "subtitle": r["subtitle"]}
                         for r in down if r["type"] == "api"]
        extra["tables"] = [{"type": "table", "id": r["id"], "name": r["name"]}
                           for r in _walk(db, pid, etype, eid, 3, reverse=False) if r["type"] == "table"]

    elif etype == "code_artifact":
        extra["apis"] = [{"type": "api", "id": r["id"], "name": r["name"], "subtitle": r["subtitle"]}
                         for r in up if r["type"] == "api"]
        extra["tables"] = [{"type": "table", "id": r["id"], "name": r["name"]} for r in down if r["type"] == "table"]
        extra["filePath"] = obj.file_path
        extra["entryPoint"] = obj.entry_point

    elif etype == "requirement":
        extra["pages"] = [{"type": "page", "id": r["id"], "name": r["name"]} for r in down if r["type"] == "page"]
        reach = _reachable_layers(_relation_graph(db, pid), eid, 4)
        extra["layerCounts"] = {k: len(v) for k, v in reach.items()}

    # 来源徽标：该实体所有关系的来源集合（仅代码 / 文档+代码 等）
    from .. import doc_fusion
    sources = doc_fusion.entity_sources(db, pid, etype, eid)
    return ok({"entity": base, "entityType": etype, "sources": sources,
               "relations": {"upstream": up, "downstream": down}, "extra": extra})


def _entity_subtitle(etype: str, obj) -> str:
    if obj is None:
        return ""
    if etype == "api":
        return f"{obj.method} {obj.path}"
    if etype == "table":
        return f"{obj.database_name}.{obj.schema_name}.{obj.name}"
    if etype == "code_artifact":
        return obj.file_path or ""
    if etype == "page":
        return obj.feature_domain or ""
    if etype == "requirement":
        return f"{obj.priority} · {obj.status}"
    return ""


def _read_write_hint(columns: list[dict]) -> dict[str, int]:
    """（保留占位）字段级读写方向待扫描器支持方法体解析后再开放。"""
    return {"columnCount": len(columns)}


# ---------- 关联管理 ----------
@router.get("/relations")
def query_relations(direction: Literal["forward", "backward", "both"] = "both",
                    entity_type: str | None = None, entity_id: str | None = None,
                    rel_type: str | None = None, status: str = "confirmed",
                    release: str | None = None,
                    pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    if not entity_type or not entity_id:
        raise HTTPException(400, "entity_type 与 entity_id 必填")
    q = select(TraceRelation).where(TraceRelation.project_id == pid)
    if status != "all":
        q = q.where(TraceRelation.status == status)
    else:
        q = q.where(TraceRelation.status.in_(["confirmed", "proposed", "stale"]))
    if rel_type:
        q = q.where(TraceRelation.rel_type == rel_type)
    if release:
        q = q.where(or_(TraceRelation.valid_from_release.is_(None),
                        TraceRelation.valid_from_release <= release))
    if direction in ("forward", "both"):
        q = q.where(TraceRelation.src_type == entity_type, TraceRelation.src_id == entity_id)
    rows = list(db.scalars(q).all())
    if direction in ("backward", "both"):
        bq = select(TraceRelation).where(
            TraceRelation.project_id == pid,
            TraceRelation.dst_type == entity_type, TraceRelation.dst_id == entity_id,
        )
        if status != "all":
            bq = bq.where(TraceRelation.status == status)
        rows.extend(db.scalars(bq).all())
    seen: set[str] = set()
    items = []
    for r in rows:
        if str(r.id) in seen:
            continue
        seen.add(str(r.id))
        items.append({
            "relationId": str(r.id), "relType": r.rel_type,
            "src": {"type": r.src_type, "id": r.src_id},
            "dst": {"type": r.dst_type, "id": r.dst_id},
            "source": r.source, "confidence": r.confidence, "status": r.status,
            "validFromRelease": r.valid_from_release, "validToRelease": r.valid_to_release,
        })
    return ok({"total": len(items), "items": items})


@router.post("/relations")
def create_relation(body: RelationCreate, pid: str = Depends(project_editor_scope),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate_relation(body.src_type, body.rel_type, body.dst_type)
    _entity_row(db, body.src_type, body.src_id, pid)
    _entity_row(db, body.dst_type, body.dst_id, pid)
    exists = db.scalar(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.src_type == body.src_type,
        TraceRelation.src_id == body.src_id, TraceRelation.rel_type == body.rel_type,
        TraceRelation.dst_type == body.dst_type, TraceRelation.dst_id == body.dst_id,
    ))
    if exists:
        raise HTTPException(409, "关联已存在")
    rid = str(uuid.uuid4())
    row = TraceRelation(
        id=rid, project_id=pid, src_type=body.src_type, src_id=body.src_id,
        rel_type=body.rel_type, dst_type=body.dst_type, dst_id=body.dst_id,
        source="HUMAN", confidence=100, status="confirmed",
        confirmed_by=user.id, confirmed_at=datetime.now(UTC).replace(tzinfo=None),
        note=body.note,
    )
    db.add(row); _audit(db, pid, user, "create_relation", body.src_type, body.src_id,
                        after=body.model_dump())
    db.commit()
    return ok({"relationId": rid, "status": "confirmed"})


@router.get("/relations/pending")
def pending_relations(status: str = "proposed", pid: str = Depends(project_scope),
                      db: Session = Depends(get_db)):
    rows = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == status,
    ).order_by(TraceRelation.confidence.desc())).all()
    stale_n = db.scalar(select(func.count()).select_from(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "stale")) or 0
    return ok({
        "total": len(rows), "staleCount": stale_n,
        "items": [{
            "relationId": str(r.id), "relType": r.rel_type,
            "src": {"type": r.src_type, "id": r.src_id},
            "dst": {"type": r.dst_type, "id": r.dst_id},
            "source": r.source, "confidence": r.confidence, "status": r.status,
            "note": r.note, "createdAt": r.created_at.isoformat() if r.created_at else None,
        } for r in rows],
    })


@router.post("/relations/{rid}/confirm")
def confirm_relation(rid: str, pid: str = Depends(project_reviewer_scope),
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.get(TraceRelation, rid)
    if not row or row.project_id != pid:
        raise HTTPException(404, "关联不存在")
    if row.status not in ("proposed", "stale"):
        raise HTTPException(400, "只有 proposed/stale 可确认")
    before = {"status": row.status}
    row.status = "confirmed"
    row.confirmed_by = user.id
    row.confirmed_at = datetime.now(UTC).replace(tzinfo=None)
    _audit(db, pid, user, "confirm_relation", row.src_type, row.src_id,
           before=before, after={"status": "confirmed"})
    db.commit()
    return ok({"status": "confirmed"})


@router.post("/relations/batch-confirm")
def batch_confirm(body: RelationConfirm, pid: str = Depends(project_reviewer_scope),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    done = 0
    for rid in body.ids:
        row = db.get(TraceRelation, rid)
        if row and row.project_id == pid and row.status in ("proposed", "stale"):
            row.status = "confirmed"
            row.confirmed_by = user.id
            row.confirmed_at = datetime.now(UTC).replace(tzinfo=None)
            _audit(db, pid, user, "confirm_relation", row.src_type, row.src_id,
                   after={"status": "confirmed", "batch": True})
            done += 1
    db.commit()
    return ok({"confirmed": done})


@router.post("/relations/{rid}/reject")
def reject_relation(rid: str, body: RelationReject, pid: str = Depends(project_reviewer_scope),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.get(TraceRelation, rid)
    if not row or row.project_id != pid:
        raise HTTPException(404, "关联不存在")
    row.status = "rejected"
    _audit(db, pid, user, "reject_relation", row.src_type, row.src_id,
           before={"status": row.status}, reason=body.reason)
    db.commit()
    return ok({"status": "rejected"})


# ---------- 版本快照与差异 ----------
def _release_snapshot(db: Session, pid: str) -> dict[str, Any]:
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
    rels = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
    )).all()
    requirements = [{
        "id": r.id, "title": r.title, "status": r.status,
        "priority": r.priority, "owner": r.owner_name or "",
        "plannedRelease": getattr(r, "planned_release", None),
        "releasedIn": getattr(r, "released_in", None),
    } for r in reqs]
    relations = [{
        "id": str(r.id), "srcType": r.src_type, "srcId": r.src_id,
        "relType": r.rel_type, "dstType": r.dst_type, "dstId": r.dst_id,
        "source": r.source, "confidence": r.confidence,
    } for r in rels]
    linked = {r.src_id for r in rels if r.src_type == "requirement"}
    coverage = {
        "requirementTotal": len(reqs),
        "linkedRequirementCount": len(linked),
        "linkedRate": round(len(linked) / len(reqs), 3) if reqs else 0,
        "confirmedRelationCount": len(rels),
    }
    return {"requirements": requirements, "relations": relations, "coverage": coverage}


def _release_public(row: TraceRelease) -> dict[str, Any]:
    snapshot = row.snapshot or {}
    summary = dict(snapshot.get("coverage", {}))
    summary.update(snapshot.get("testAssetSummary", {}))
    return {
        "id": row.id, "sequence": row.release_sequence, "version": row.version, "name": row.name,
        "description": row.description, "status": row.status,
        "manifest": row.manifest or {}, "knowledgeFingerprint": row.knowledge_fingerprint,
        "changelog": row.changelog or {},
        "releasedAt": row.released_at.isoformat() if row.released_at else None,
        "retiredAt": row.retired_at.isoformat() if row.retired_at else None,
        "createdAt": row.created_at.isoformat() if row.created_at else None,
        "createdBy": row.created_by, "supersedesReleaseId": row.supersedes_release_id,
        "summary": summary,
    }


@router.get("/releases")
def list_releases(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    rows = db.scalars(select(TraceRelease).where(
        TraceRelease.project_id == pid,
    ).order_by(TraceRelease.created_at.desc())).all()
    return ok([_release_public(row) for row in rows])


@router.get("/releases/repositories")
def release_repositories(pid: str = Depends(project_scope)):
    return ok(repository_choices(pid))


@router.post("/releases")
def create_release(body: ReleaseCreate, pid: str = Depends(project_editor_scope),
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    exists = db.scalar(select(TraceRelease).where(
        TraceRelease.project_id == pid, TraceRelease.version == body.version,
    ))
    if exists:
        raise HTTPException(409, "版本已存在")
    if body.supersedesReleaseId:
        superseded = db.scalar(select(TraceRelease).where(
            TraceRelease.id == body.supersedesReleaseId, TraceRelease.project_id == pid,
        ))
        if not superseded:
            raise HTTPException(404, "被替代的发布版本不存在")
    # 锁定项目行后分配单调序号，避免同一项目并发创建草稿时拿到相同 sequence。
    db.scalar(select(Project).where(Project.id == pid).with_for_update())
    row = TraceRelease(
        id=f"REL-{uuid.uuid4().hex[:12].upper()}", project_id=pid,
        release_sequence=next_release_sequence(db, pid),
        version=body.version, name=body.name, description=body.description,
        status="draft", snapshot={}, manifest={}, knowledge_fingerprint=body.knowledgeFingerprint,
        changelog={"added": [], "removed": [], "changed": []},
        supersedes_release_id=body.supersedesReleaseId, created_by=user.id,
    )
    db.add(row)
    db.flush()
    repositories = freeze_repositories(
        db, pid, row.id, [item.model_dump() for item in body.repositories]
    )
    row.manifest = {"repositories": repositories}
    snapshot = _release_snapshot(db, pid)
    snapshot.update(freeze_test_assets(db, pid, row, user.id))
    snapshot["repositories"] = repositories
    snapshot["knowledgeFingerprint"] = body.knowledgeFingerprint
    row.snapshot = snapshot
    _audit(db, pid, user, "create_release_draft", None, row.id,
           after={"version": body.version, "sequence": row.release_sequence,
                  "repositories": repositories, "summary": snapshot.get("coverage", {}),
                  "testAssets": snapshot.get("testAssetSummary", {})})
    db.commit()
    db.refresh(row)
    return ok(_release_public(row))


@router.post("/releases/{release_id}/publish")
def publish_release(release_id: str, pid: str = Depends(project_reviewer_scope),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(TraceRelease).where(
        TraceRelease.id == release_id, TraceRelease.project_id == pid,
    ))
    if not row:
        raise HTTPException(404, "版本不存在")
    if row.status != "draft":
        raise HTTPException(409, "仅草稿版本可以发布")
    refs = db.scalars(select(ReleaseRepositoryRef).where(
        ReleaseRepositoryRef.release_id == release_id, ReleaseRepositoryRef.project_id == pid,
    )).all()
    if not refs or any(len(ref.commit_sha or "") != 40 for ref in refs):
        raise HTTPException(409, "发布快照必须冻结全部仓库的完整 commit SHA")
    row.status = "published"
    row.released_at = datetime.now(UTC)
    _audit(db, pid, user, "publish_release", None, row.id,
           before={"status": "draft"}, after={"status": "published"})
    db.commit()
    db.refresh(row)
    return ok(_release_public(row))


@router.post("/releases/{release_id}/retire")
def retire_release(release_id: str, pid: str = Depends(project_reviewer_scope),
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(TraceRelease).where(
        TraceRelease.id == release_id, TraceRelease.project_id == pid,
    ))
    if not row:
        raise HTTPException(404, "版本不存在")
    if row.status != "published":
        raise HTTPException(409, "仅已发布版本可以废止")
    row.status = "retired"
    row.retired_at = datetime.now(UTC)
    _audit(db, pid, user, "retire_release", None, row.id,
           before={"status": "published"}, after={"status": "retired"})
    db.commit()
    db.refresh(row)
    return ok(_release_public(row))


@router.post("/test-cases/applicability")
def confirm_case_applicability(body: CaseApplicabilityInput,
                               pid: str = Depends(project_reviewer_scope),
                               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..store import Store
    document_store = Store(db)
    created = []
    for case_id in dict.fromkeys(body.caseIds):
        if not document_store.get("testCases", case_id, pid):
            raise HTTPException(404, f"测试用例不存在: {case_id}")
        row = set_case_applicability(
            db, pid, case_id, body.validFromReleaseId, body.validUntilReleaseId,
            body.reason, user.id,
        )
        created.append({
            "id": row.id, "caseId": case_id, "validFromReleaseId": row.valid_from_release_id,
            "validUntilReleaseId": row.valid_until_release_id, "reason": row.reason,
        })
    _audit(db, pid, user, "confirm_test_case_applicability", None, None,
           after={"items": created})
    db.commit()
    return ok(created)


@router.get("/test-cases/{case_id}/applicability")
def get_case_applicability(case_id: str, pid: str = Depends(project_scope),
                           db: Session = Depends(get_db)):
    rows = db.scalars(select(TestCaseApplicability).where(
        TestCaseApplicability.project_id == pid,
        TestCaseApplicability.case_id == case_id,
        TestCaseApplicability.active.is_(True),
    )).all()
    revision = db.scalar(select(TestCaseRevision).where(
        TestCaseRevision.project_id == pid, TestCaseRevision.case_id == case_id,
    ).order_by(TestCaseRevision.revision.desc()))
    return ok({
        "caseId": case_id, "scopeStatus": "scoped" if rows else "unscoped",
        "currentRevision": revision.revision if revision else None,
        "items": [{
            "id": row.id, "validFromReleaseId": row.valid_from_release_id,
            "validUntilReleaseId": row.valid_until_release_id, "reason": row.reason,
        } for row in rows],
    })


def _snapshot_diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    def key(item: dict[str, Any], kind: str) -> str:
        if kind == "requirements":
            return str(item.get("id", ""))
        return "|".join(str(item.get(k, "")) for k in ("srcType", "srcId", "relType", "dstType", "dstId"))

    result: dict[str, Any] = {}
    for kind in ("requirements", "relations"):
        before = {key(item, kind): item for item in old.get(kind, [])}
        after = {key(item, kind): item for item in new.get(kind, [])}
        added = [after[k] for k in sorted(after.keys() - before.keys())]
        removed = [before[k] for k in sorted(before.keys() - after.keys())]
        changed = [{"before": before[k], "after": after[k]} for k in sorted(before.keys() & after.keys()) if before[k] != after[k]]
        result[kind] = {"added": added, "removed": removed, "changed": changed}
    result["coverage"] = {"from": old.get("coverage", {}), "to": new.get("coverage", {})}
    return result


@router.get("/releases/diff")
def diff_releases(from_version: str, to_version: str,
                  pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    rows = db.scalars(select(TraceRelease).where(
        TraceRelease.project_id == pid,
        TraceRelease.version.in_([from_version, to_version]),
    )).all()
    by_version = {row.version: row for row in rows}
    if from_version not in by_version or to_version not in by_version:
        raise HTTPException(404, "对比版本不存在")
    snapshot_diff = _snapshot_diff(
        by_version[from_version].snapshot or {}, by_version[to_version].snapshot or {}
    )
    snapshot_diff["testAssets"] = test_asset_diff(
        db, pid, by_version[from_version].id, by_version[to_version].id,
    )
    return ok({"from": _release_public(by_version[from_version]),
               "to": _release_public(by_version[to_version]),
               "diff": snapshot_diff})


@router.get("/releases/{release_id}")
def get_release(release_id: str, pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    row = db.scalar(select(TraceRelease).where(
        TraceRelease.id == release_id, TraceRelease.project_id == pid,
    ))
    if not row:
        raise HTTPException(404, "版本不存在")
    payload = _release_public(row)
    payload["snapshot"] = row.snapshot or {}
    return ok(payload)


# ---------- 影响分析 ----------
def _walk(db: Session, pid: str, etype: str, eid: str, max_hops: int,
          reverse: bool) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    visited: set[tuple[str, str]] = {(etype, eid)}
    frontier = [(etype, eid)]
    for hop in range(1, max_hops + 1):
        nxt: list[tuple[str, str]] = []
        for cur_type, cur_id in frontier:
            if reverse:
                rels = db.scalars(select(TraceRelation).where(
                    TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
                    TraceRelation.dst_type == cur_type, TraceRelation.dst_id == cur_id)).all()
                pairs = [(r.src_type, r.src_id, r.rel_type) for r in rels]
            else:
                rels = db.scalars(select(TraceRelation).where(
                    TraceRelation.project_id == pid, TraceRelation.status == "confirmed",
                    TraceRelation.src_type == cur_type, TraceRelation.src_id == cur_id)).all()
                pairs = [(r.dst_type, r.dst_id, r.rel_type) for r in rels]
            for t, i, rt in pairs:
                if (t, i) in visited:
                    continue
                visited.add((t, i))
                m, _ = ENTITY_MAP.get(t, (None, ""))
                obj = db.get(m, i) if m else None
                result.append({"hop": hop, "type": t, "id": i,
                               "name": _entity_name(t, obj) if obj else i,
                               "relType": rt})
                nxt.append((t, i))
        frontier = nxt
        if not frontier:
            break
    return result


@router.get("/impact/forward")
def impact_forward(entity_type: str, entity_id: str, max_hops: int = 3,
                   pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    max_hops = min(max(1, max_hops), 5)
    # 先探明真实深度，再按请求上限裁剪：链路只有 3 层时不该给"4 跳"这种空选项
    full = _walk(db, pid, entity_type, entity_id, 5, reverse=False)
    max_depth = max((x["hop"] for x in full), default=0)
    result = [x for x in full if x["hop"] <= max_hops]
    # 跨库判定：链路里可达的数据表分布在多于一个 database 时告警
    db_names: set[str] = set()
    for x in result:
        if x["type"] == "table":
            tbl = db.get(TraceTable, x["id"])
            if tbl:
                db_names.add(tbl.database_name)
    depth_counts: dict[int, int] = {}
    for x in result:
        depth_counts[x["hop"]] = depth_counts.get(x["hop"], 0) + 1
    return ok({"root": {"type": entity_type, "id": entity_id},
               "affectedCount": len(result), "items": result,
               "maxDepth": max_depth, "depthCounts": depth_counts,
               "truncated": max_hops < max_depth,
               "crossDatabaseWarning": len(db_names) > 1,
               "databases": sorted(db_names)})


@router.get("/impact/backward")
def impact_backward(entity_type: str, entity_id: str, max_hops: int = 3,
                    pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    max_hops = min(max(1, max_hops), 5)
    result = _walk(db, pid, entity_type, entity_id, max_hops, reverse=True)
    reqs = [x for x in result if x["type"] == "requirement"]
    return ok({"root": {"type": entity_type, "id": entity_id},
               "upstreamRequirements": reqs, "allAffectedCount": len(result), "items": result})


@router.get("/panorama")
def panorama(requirement_id: str, pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """全景追踪矩阵：需求 → 功能点/规则（PRD）→ 页面 → 接口（契约字段）→ 代码 → 表（字段）→ 用例。"""
    from .. import panorama as pano
    return ok(pano.build(db, pid, requirement_id))


class OtelSpan(BaseModel):
    """OTel 运行时 span（简化版接入位）：调用方服务 + 被调接口。"""
    callerService: str
    method: str = ""
    path: str
    count: int = 1


class OtelSpansIn(BaseModel):
    spans: list[OtelSpan]


@router.post("/otel/spans")
def otel_spans(body: OtelSpansIn, pid: str = Depends(project_editor_scope),
               db: Session = Depends(get_db)):
    """OTel 运行时链路接入位：span → 服务间 http_call 拓扑边（OTEL_RUNTIME，proposed 待确认）。

    补静态分析的盲区（反射/动态代理/异步/MQ 产生的真实调用）。
    被调接口按路径匹配 trace_apis；两端服务节点缺失时兜底补建。
    """
    from .. import topology as topo

    accepted = created = skipped = 0
    api_rows = db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()
    by_path: dict[str, list[TraceApi]] = {}
    for a in api_rows:
        from ..linkage import normalize_path
        by_path.setdefault(normalize_path(a.path), []).append(a)

    for span in body.spans:
        targets = by_path.get(span.path.split("?")[0].rstrip("/")) or []
        if not targets:
            skipped += 1
            continue
        for api in targets:
            accepted += 1
            # 两端服务节点兜底
            src = topo._upsert_node(db, pid, "microservice", span.callerService, "OTEL_RUNTIME",
                                    description="由 OTel span 补建的调用方服务")
            dst = topo._upsert_node(db, pid, "microservice", api.service or "unknown", "OTEL_RUNTIME",
                                    description="由 OTel span 补建的被调方服务")
            db.flush()
            if topo._upsert_link(
                    db, pid, src.id, dst.id, "http_call",
                    f"{(span.method or '').upper()} {api.path}".strip(),
                    f"OTel span（运行时观测 ×{span.count}）", "OTEL_RUNTIME", "proposed",
                    note="运行时链路观测，静态扫描未覆盖的调用，待确认"):
                created += 1
    db.commit()
    return ok({"accepted": accepted, "created": created, "skipped": skipped,
               "message": f"接收 {len(body.spans)} 个 span，新建待确认拓扑边 {created} 条"})


# ---------- 总览 / 矩阵 / 审计 ----------
TRACE_LAYERS = ("page", "api", "code_artifact", "table")


def _relation_graph(db: Session, pid: str) -> dict[tuple[str, str], list[tuple[str, str]]]:
    """项目内 confirmed 关联的邻接表。"""
    rels = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed")).all()
    adj: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for rel in rels:
        adj.setdefault((rel.src_type, rel.src_id), []).append((rel.dst_type, rel.dst_id))
    return adj


def _reachable_layers(adj, root_id: str, max_hop: int = 4) -> dict[str, set[str]]:
    """从需求出发多跳遍历，返回各层可达实体集合。"""
    found: dict[str, set[str]] = {k: set() for k in TRACE_LAYERS}
    seen = {("requirement", root_id)}
    frontier = [("requirement", root_id)]
    for _ in range(max_hop):
        nxt = []
        for node in frontier:
            for dst in adj.get(node, []):
                if dst in seen:
                    continue
                seen.add(dst)
                nxt.append(dst)
                if dst[0] in found:
                    found[dst[0]].add(dst[1])
        frontier = nxt
        if not frontier:
            break
    return found


@router.get("/overview")
def overview(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
    req_total = len(reqs)
    pending = db.scalar(select(func.count()).select_from(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "proposed")) or 0
    stale = db.scalar(select(func.count()).select_from(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "stale")) or 0
    # 覆盖率：四层（页面/接口/代码/表）均有可达实体的需求占比；linked 为至少有一层关联
    adj = _relation_graph(db, pid)
    full = linked = 0
    per_layer: dict[str, int] = {k: 0 for k in TRACE_LAYERS}
    gaps: list[dict[str, Any]] = []
    for r in reqs:
        found = _reachable_layers(adj, r.id)
        has = [k for k, v in found.items() if v]
        if has:
            linked += 1
        for k, v in found.items():
            if v:
                per_layer[k] += 1
        if len(has) == len(TRACE_LAYERS):
            full += 1
        else:
            gaps.append({"id": r.id, "title": r.title,
                         "missing": [k for k in TRACE_LAYERS if not found[k]]})
    return ok({
        "requirementTotal": req_total,
        "coverageRate": round(full / req_total, 3) if req_total else 0,
        "linkedRate": round(linked / req_total, 3) if req_total else 0,
        # 分层覆盖：哪一层断掉一眼可见，比一个总数有用
        "layerCoverage": per_layer,
        "gaps": gaps,
        "pendingRelationCount": pending, "staleRelationCount": stale,
    })


@router.get("/graph")
def graph_view(limit: int = 500, include_pending: bool = False,
               pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """图谱画布数据：全项目一张图（读时组装）。

    两层合一：
    - 实体层：confirmed 追溯关系（需求/页面/接口/代码/表）；
    - 系统层：拓扑节点（微服务/前端应用/网关/系统）+ 拓扑边（http_call/rpc/mq 等）；
    - 跨层归属边（BELONGS_TO，合成）：接口/代码 → 所属微服务，页面 → 所属前端应用。
    limit 为节点上限（超出按度数截断，truncated=true 告知前端）。
    """
    rels = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed")).all()

    degree: dict[tuple[str, str], int] = {}
    sources: dict[tuple[str, str], set[str]] = {}
    for r in rels:
        for key in ((r.src_type, r.src_id), (r.dst_type, r.dst_id)):
            degree[key] = degree.get(key, 0) + 1
            sources.setdefault(key, set()).add(r.source)

    # 系统拓扑层：节点全部纳入（数量小），边按 include_pending 控制
    from ..trace_models import TraceSystem, TraceSystemLink
    sys_nodes = db.scalars(select(TraceSystem).where(
        TraceSystem.project_id == pid, TraceSystem.status == "active")).all()
    link_q = select(TraceSystemLink).where(TraceSystemLink.project_id == pid)
    if not include_pending:
        link_q = link_q.where(TraceSystemLink.status == "confirmed")
    else:
        link_q = link_q.where(TraceSystemLink.status != "rejected")
    sys_links = db.scalars(link_q).all()

    # 度排序截断（实体层）
    keys = sorted(degree, key=lambda k: -degree[k])[: max(1, limit)]
    keep = set(keys)
    truncated = len(degree) > len(keep)

    # 覆盖率着色数据：按接口聚合关联用例的执行结果（relatedApi 双通道：relatedApi 字符串 + codeLinks 不适用）
    from ..store import store as _store
    cases = [c for c in _store.all("testCases", pid) if not c.get("archived")]
    cov_by_api: dict[str, dict[str, int]] = {}
    for c in cases:
        related = str(c.get("relatedApi") or "").strip().upper()
        if not related:
            continue
        last = (c.get("lastRun") or {}).get("verdict")
        slot = cov_by_api.setdefault(related, {"cases": 0, "passed": 0, "executed": 0})
        slot["cases"] += 1
        if last:
            slot["executed"] += 1
            if last in ("通过", "已执行"):
                slot["passed"] += 1

    def api_coverage(obj: Any) -> dict[str, Any] | None:
        if obj is None:
            return None
        key = f"{getattr(obj, 'method', '').upper()} {getattr(obj, 'path', '')}".strip().upper()
        slot = cov_by_api.get(key)
        if not slot:
            return {"status": "uncovered", "cases": 0, "passed": 0}
        if slot["passed"] > 0:
            status = "covered"
        elif slot["executed"] > 0:
            status = "partial"
        else:
            status = "partial"  # 有用例但未执行，同样提示关注
        return {"status": status, **slot}

    nodes = []
    for t, i in keys:
        m, _ = ENTITY_MAP.get(t, (None, ""))
        obj = db.get(m, i) if m else None
        nodes.append({
            "id": f"{t}:{i}", "type": t, "rawId": i,
            "name": _entity_name(t, obj) if obj else i,
            "subtitle": _entity_subtitle(t, obj),
            "service": getattr(obj, "service", "") or "",
            "sources": sorted(sources.get((t, i), set())),
            "degree": degree[(t, i)],
            "coverage": api_coverage(obj) if t == "api" else None,
        })
    # 系统层节点（id 即 sys:{kind}:{name}，天然唯一）
    sys_id_set = set()
    for s in sys_nodes:
        sys_id_set.add(s.id)
        nodes.append({
            "id": s.id, "type": s.kind, "rawId": s.id,
            "name": s.name, "subtitle": s.description or s.module,
            "service": s.name, "sources": [s.source],
            "degree": 0,
        })
    node_ids = {n["id"] for n in nodes}

    edges = [
        {"source": f"{r.src_type}:{r.src_id}", "target": f"{r.dst_type}:{r.dst_id}",
         "relType": r.rel_type, "evidence": r.source, "status": "confirmed"}
        for r in rels
        if f"{r.src_type}:{r.src_id}" in node_ids and f"{r.dst_type}:{r.dst_id}" in node_ids
    ]
    for l in sys_links:
        if l.src_id in node_ids and l.dst_id in node_ids:
            edges.append({"source": l.src_id, "target": l.dst_id, "relType": l.link_type,
                          "evidence": l.source, "status": l.status})

    # 跨层归属边（合成）：接口/代码 → 所属微服务节点；页面 → 所属前端应用节点
    from .. import topology as topo
    for n in list(nodes):
        if n["type"] in ("api", "code_artifact") and n["service"]:
            dst = topo.node_id(pid, "microservice", n["service"])
            if dst in node_ids:
                edges.append({"source": n["id"], "target": dst, "relType": "BELONGS_TO",
                              "evidence": "CODE_SCAN", "status": "confirmed"})
        elif n["type"] == "page":
            meta = topo._page_app_meta(pid, n["rawId"])
            if meta:
                dst = topo.node_id(pid, "frontend_app", meta[0])
                if dst in node_ids:
                    edges.append({"source": n["id"], "target": dst, "relType": "BELONGS_TO",
                                  "evidence": "CODE_SCAN", "status": "confirmed"})

    return ok({"nodes": nodes, "edges": edges, "truncated": truncated,
               "stats": {"nodes": len(nodes), "edges": len(edges),
                         "systemNodes": len(sys_nodes), "systemLinks": len(sys_links)}})


@router.get("/obligations")
def obligations(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """测试义务清单（E1）：从接口/表资产推导「该测什么」+ 用例覆盖判定。

    与孤儿检测的区别：孤儿是「有资产没追溯」；义务是「接口本身欠什么测试」，
    不依赖已有用例即可推导，覆盖判定只认用例里的机器证据。
    """
    from .. import test_obligation
    return ok(test_obligation.derive(db, pid))


@router.get("/orphans")
def orphans(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """孤儿检测：执行过但没有关联任何需求的用例 + 无需求可达的代码资产。

    - 孤儿用例：有 lastRun（跑过）却没有 requirementId / relatedRequirementIds；
    - 孤儿代码：code_artifact 未被任何「有需求可达」的接口实现（孤立实现）；
    - 孤儿接口：active 接口没有任何需求可达（未纳入任何需求的追溯链）。
    """
    from ..store import store as _store

    cases = [c for c in _store.all("testCases", pid) if not c.get("archived")]
    orphan_cases = [
        {"caseId": c["id"], "title": c.get("title", ""), "verdict": (c.get("lastRun") or {}).get("verdict", ""),
         "relatedApi": c.get("relatedApi", "")}
        for c in cases
        if (c.get("lastRun") or {}).get("verdict")
        and not (c.get("requirementId") or (c.get("relatedRequirementIds") or []))
    ]

    # 需求可达集合：需求 → 多跳 BFS
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
    adj = _relation_graph(db, pid)
    reachable_api: set[str] = set()
    reachable_code: set[str] = set()
    for r in reqs:
        found = _reachable_layers(adj, r.id)
        reachable_api |= found.get("api", set())
        reachable_code |= found.get("code_artifact", set())

    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active")).all()
    orphan_apis = [
        {"apiId": a.id, "method": a.method, "path": a.path, "service": a.service}
        for a in apis if a.id not in reachable_api
    ]

    artifacts = db.scalars(select(TraceCodeArtifact).where(
        TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")).all()
    orphan_code = [
        {"artifactId": a.id, "entryPoint": a.entry_point or "", "filePath": a.file_path,
         "apiId": a.api_id or "", "service": a.service}
        for a in artifacts
        if a.id not in reachable_code and (a.api_id or "") not in reachable_api
    ]

    return ok({
        "orphanCases": orphan_cases,
        "orphanApis": orphan_apis,
        "orphanCode": orphan_code,
        "stats": {
            "orphanCases": len(orphan_cases),
            "orphanApis": len(orphan_apis),
            "orphanCode": len(orphan_code),
            "totalCases": len(cases), "totalApis": len(apis), "totalCode": len(artifacts),
        },
    })


@router.get("/matrix")
def matrix(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    """追踪矩阵：从需求出发按可达性统计各层实体数。

    注意：需求→接口/表 通常是二跳、三跳关系（经页面、代码），
    因此这里做多跳遍历而非只看一跳出边。
    """
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == pid).order_by(Requirement.id)).all()
    adj = _relation_graph(db, pid)
    rows = []
    for r in reqs:
        found = _reachable_layers(adj, r.id)
        counts = {k: len(v) for k, v in found.items()}
        filled = sum(1 for c in counts.values() if c > 0)
        missing = [e for e, c in counts.items() if c == 0]
        rows.append({
            "id": r.id, "title": r.title, "priority": r.priority, "status": r.status,
            **counts, "coverage": int(filled / 4 * 100), "missing": missing,
        })
    return ok({"columns": ["requirement", "page", "api", "code", "table", "coverage"],
               "rows": rows})


@router.get("/audit")
def audit_logs(limit: int = 100, pid: str = Depends(project_scope),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if project_role(pid, user, db) != ROLE_ADMIN and user.role != ROLE_ADMIN:
        raise HTTPException(403, "仅管理员可查看审计")
    rows = db.scalars(select(TraceAuditLog).where(
        TraceAuditLog.project_id == pid).order_by(TraceAuditLog.created_at.desc()).limit(limit)).all()
    return ok([{
        "actorName": r.actor_name, "action": r.action, "entityType": r.entity_type,
        "entityId": r.entity_id, "before": r.before_data, "after": r.after_data,
        "reason": r.reason, "createdAt": r.created_at.isoformat() if r.created_at else None,
    } for r in rows])
