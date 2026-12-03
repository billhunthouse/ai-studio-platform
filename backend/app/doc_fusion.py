"""文档↔代码实体融合（存量资料与逆向图谱的对齐层）。

解决的问题（方案模块 0/1.2）：需求文档和代码不同步、资料散落。
做法：
1. 从需求文档（上传附件的解析文本 + 描述）里抽取接口路径字面量，与代码扫描出的
   trace_apis 按归一化路径匹配，生成 需求→接口 关系（source=DOC_PARSE，proposed 进待确认）；
   与 CODE_SCAN 建的关系互补，两个来源都命中 = 文档与代码互证。
2. 来源徽标（仅文档/仅代码/文档+代码）按实体的关系来源多样性实时聚合，不落库。
3. 同名需求不自动合并：上传时发现同名已存在，仅在描述里标注待人工确认（不覆盖、不串数据）。
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .linkage import extract_literals, normalize_path
from .models import Requirement, RequirementFile
from .trace_models import TraceApi, TraceRelation

# 需求实体的来源徽标
SOURCE_DOC = "仅文档"
SOURCE_CODE = "仅代码"
SOURCE_BOTH = "文档+代码"


def _doc_text(db: Session, rid: str) -> str:
    parts: list[str] = []
    req = db.get(Requirement, rid)
    if req and req.description:
        parts.append(req.description)
    for f in db.scalars(select(RequirementFile).where(RequirementFile.requirement_id == rid)).all():
        if f.parsed_text:
            parts.append(f.parsed_text)
    return "\n".join(parts)


# 文档里的路径多数不带引号（markdown 表格/正文直写），在 linkage 的引号字面量之外补裸路径
_BARE_PATH = re.compile(r"(?:^|[\s|*`（(：:，,])(/?(?:api|admin)/[A-Za-z0-9_\-/{}.$]+)", re.M)


def _doc_literals(text: str) -> set[str]:
    """引号字面量（linkage 提取器）+ 裸路径（文档正文/表格直写）。"""
    found = set(extract_literals(text))
    for m in _BARE_PATH.finditer(text):
        found.add(normalize_path(m.group(1)))
    return found


def fuse_requirement(db: Session, pid: str, rid: str) -> dict[str, int]:
    """单个需求的文档→代码融合：抽取接口字面量 → 匹配 trace_apis → proposed 关系。"""
    text = _doc_text(db, rid)
    if not text.strip():
        return {"literals": 0, "matched": 0, "proposed": 0}
    literals = _doc_literals(text)
    if not literals:
        return {"literals": 0, "matched": 0, "proposed": 0}

    api_rows = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active")).all()
    by_path: dict[str, list[TraceApi]] = {}
    for a in api_rows:
        by_path.setdefault(normalize_path(a.path), []).append(a)

    matched = proposed = 0
    for lit in literals:
        for api in by_path.get(lit, []):
            matched += 1
            exists = db.scalars(select(TraceRelation).where(
                TraceRelation.project_id == pid,
                TraceRelation.src_type == "requirement", TraceRelation.src_id == rid,
                TraceRelation.rel_type == "TRIGGERS",
                TraceRelation.dst_type == "api", TraceRelation.dst_id == api.id,
            )).first()
            if exists:
                continue
            db.add(TraceRelation(
                id=str(uuid.uuid4()), project_id=pid,
                src_type="requirement", src_id=rid, rel_type="TRIGGERS",
                dst_type="api", dst_id=api.id, source="DOC_PARSE", confidence=85,
                status="proposed", note="需求文档字面量命中（文档↔代码互证，待确认）",
            ))
            proposed += 1
    db.commit()
    return {"literals": len(literals), "matched": matched, "proposed": proposed}


def requirement_source_badges(db: Session, pid: str) -> dict[str, str]:
    """每个需求的来源徽标：仅文档 / 仅代码 / 文档+代码（实时聚合，不落库）。

    - 文档证据：有上传附件或描述非空且非挖掘标记（doc_name 无「代码挖掘」前缀）
    - 代码证据：有 confirmed 的下游关系（接口/页面/代码/表）
    """
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
    code_linked: set[str] = set(
        db.scalars(select(TraceRelation.src_id).where(
            TraceRelation.project_id == pid, TraceRelation.src_type == "requirement",
            TraceRelation.status == "confirmed")).all())

    badges: dict[str, str] = {}
    for r in reqs:
        has_doc = bool(
            (r.doc_name or "") and not (r.doc_name or "").startswith("代码挖掘：")
        ) or bool(r.files)
        has_code = r.id in code_linked
        if has_doc and has_code:
            badges[r.id] = SOURCE_BOTH
        elif has_doc:
            badges[r.id] = SOURCE_DOC
        elif has_code:
            badges[r.id] = SOURCE_CODE
        else:
            badges[r.id] = SOURCE_DOC if (r.doc_name or "") else "未标注"
    return badges


# 实现状态（子需求级）：已实现 / 未实现 / 文档未覆盖
IMPL_DONE = "已实现"
IMPL_MISSING = "未实现"
IMPL_UNCOVERED = "文档未覆盖"


def requirement_impl_states(db: Session, pid: str) -> dict[str, str]:
    """每个需求的实现状态（子需求级），实时聚合不落库。

    口径（confirmed 代码关系为准）：
    - 代码实现证据 = 有 confirmed 的 需求→代码资产 下游关系（接口/页面/代码/表）。
      不论关系 source（AI_INFER/CODE_SCAN 逆向发现，DOC_PARSE 文档字面量命中真实接口，
      HUMAN 人工确认），只要 confirmed 即代表「代码里有对应实现」。
    - 已实现：有文档证据 + 有 confirmed 代码关系
    - 文档未覆盖：无文档证据，但有 confirmed 代码关系（纯代码逆向）
    - 未实现：其余（纯文档未落地，或代码关系尚未 confirmed）

    注：模块级 4 态（已实现/部分实现/未实现/文档未覆盖）由前端按子需求汇总；
    本函数只交付子需求级的权威三态。
    """
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()

    # confirmed 需求→代码资产关系（与 requirement_source_badges 的 has_code 同口径）
    code_linked: set[str] = set(
        db.scalars(select(TraceRelation.src_id).where(
            TraceRelation.project_id == pid,
            TraceRelation.src_type == "requirement",
            TraceRelation.status == "confirmed",
        )).all())

    states: dict[str, str] = {}
    for r in reqs:
        has_doc = bool(
            (r.doc_name or "") and not (r.doc_name or "").startswith("代码挖掘：")
        ) or bool(r.files)
        has_code = r.id in code_linked
        if has_code:
            states[r.id] = IMPL_DONE if has_doc else IMPL_UNCOVERED
        else:
            states[r.id] = IMPL_MISSING
    return states


def entity_sources(db: Session, pid: str, etype: str, eid: str) -> list[str]:
    """实体详情用：该实体所有关系的来源集合（决定「仅代码/文档+代码」徽标）。"""
    rows = db.scalars(select(TraceRelation.source).where(
        TraceRelation.project_id == pid,
        ((TraceRelation.src_type == etype) & (TraceRelation.src_id == eid))
        | ((TraceRelation.dst_type == etype) & (TraceRelation.dst_id == eid)),
    ).distinct()).all()
    return sorted(set(rows))


def find_title_conflict(db: Session, pid: str, title: str, exclude_id: str = "") -> str:
    """同名冲突检测（不合并，只报）：返回已存在的同名需求 id，无则空串。"""
    norm = re.sub(r"\s+", "", title or "")
    if not norm:
        return ""
    for r in db.scalars(select(Requirement).where(Requirement.project_id == pid)).all():
        if r.id != exclude_id and re.sub(r"\s+", "", r.title) == norm:
            return r.id
    return ""
