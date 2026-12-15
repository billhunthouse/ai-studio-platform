"""trace 图的 AI 检索出口（P2 · CBM 上下文工程）。

trace 图建好了，AI 用例生成/AI 助手/雷达解读却还在喂原始文档——本模块是
图的检索出口：一次调用返回「命中实体 + 1 跳上下文」的紧凑文本，可直接进 prompt。

设计要点（对齐 CBM 的上下文工程）：
- camelCase/snake_case/kebab/路径 感知分词，查询与符号双向 term 匹配；
- 命中接口沿 confirmed 关系扩 1 跳（读写表/代码位置/需求），一次给足上下文；
- token 预算：字节上限 = max_tokens*4（确定性近似），整行截断并声明 truncated，
  绝不截半行（语义单元完整）。
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Requirement
from .trace_models import (TraceApi, TraceCodeArtifact, TracePage,
                           TraceRelation, TraceTable)

DEFAULT_MAX_TOKENS = 3200
BYTES_PER_TOKEN = 4
HIT_LIMIT = 20

_TERM_SPLIT = re.compile(r"[^A-Za-z0-9一-龥]+")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def terms(text: str) -> set[str]:
    """camelCase/snake_case/kebab/路径感知分词（小写 term 集合，中文整段保留）。"""
    out: set[str] = set()
    for chunk in _TERM_SPLIT.split(text or ""):
        if not chunk:
            continue
        for piece in _CAMEL.split(chunk):
            piece = piece.strip().lower()
            if piece:
                out.add(piece)
    return out


def _score(q_raw: str, qterms: set[str], *texts: str) -> int:
    hay = " ".join(t for t in texts if t).lower()
    score = 10 if q_raw and q_raw in hay else 0
    score += len(qterms & terms(" ".join(texts))) * 3
    return score


def _cut_budget(lines: list[str], max_tokens: int) -> tuple[str, bool]:
    """按 token 预算拼装：整行截断（不截半行），返回 (text, truncated)。"""
    budget = max_tokens * BYTES_PER_TOKEN
    out: list[str] = []
    used = 0
    for line in lines:
        cost = len(line.encode("utf-8")) + 1
        if used + cost > budget:
            return "\n".join(out), True
        out.append(line)
        used += cost
    return "\n".join(out), False


def search_graph(db: Session, pid: str, query: str, *,
                 max_tokens: int = DEFAULT_MAX_TOKENS,
                 limit: int = HIT_LIMIT, entity_type: str | None = None) -> dict[str, Any]:
    """按自然语言/符号检索 trace 图，返回紧凑文本 + 结构化命中。"""
    q_raw = (query or "").strip().lower()
    qterms = terms(query or "")
    if not q_raw and not qterms:
        return {"query": query, "truncated": False, "hitCount": 0, "text": "", "hits": []}

    scored: list[tuple[int, str, Any]] = []
    for api in db.scalars(select(TraceApi).where(
            TraceApi.project_id == pid, TraceApi.status == "active")).all():
        s = _score(q_raw, qterms, api.method, api.path, api.summary, api.service)
        if s:
            scored.append((s, "api", api))
    for table in db.scalars(select(TraceTable).where(
            TraceTable.project_id == pid, TraceTable.status == "active")).all():
        cols = " ".join(str(c.get("name", "")) for c in (table.columns or [])[:40])
        s = _score(q_raw, qterms, table.name, table.schema_name, table.service, cols)
        if s:
            scored.append((s, "table", table))
    for req in db.scalars(select(Requirement).where(
            Requirement.project_id == pid)).all():
        s = _score(q_raw, qterms, req.title or "", req.doc_name or "")
        if s:
            scored.append((s, "requirement", req))
    for page in db.scalars(select(TracePage).where(
            TracePage.project_id == pid, TracePage.status == "active")).all():
        s = _score(q_raw, qterms, page.name, page.feature_domain or "")
        if s:
            scored.append((s, "page", page))

    if entity_type:
        scored = [item for item in scored if item[1] == entity_type]
    scored.sort(key=lambda item: -item[0])
    top = scored[:limit]

    # 命中接口扩 1 跳：读写表 / 代码位置 / 需求（仅 confirmed，与全景口径一致）
    api_ids = [item.id for s, kind, item in top if kind == "api"]
    rels: list[TraceRelation] = []
    if api_ids:
        rels = db.scalars(select(TraceRelation).where(
            TraceRelation.project_id == pid,
            TraceRelation.status == "confirmed",
            TraceRelation.dst_id.in_(api_ids) | TraceRelation.src_id.in_(api_ids),
        )).all()
    tables_by_api: dict[str, list[str]] = {}
    code_by_api: dict[str, str] = {}
    reqs_by_api: dict[str, list[str]] = {}
    req_titles = {r.id: (r.title or r.id) for r in db.scalars(
        select(Requirement).where(Requirement.project_id == pid)).all()}
    for rel in rels:
        if rel.rel_type == "READS_WRITES" and rel.src_id in api_ids:
            tables_by_api.setdefault(rel.src_id, []).append(rel.dst_id.rsplit(":", 1)[-1])
        elif rel.rel_type == "EXPOSED_BY" and rel.src_id in api_ids:
            artifact = db.get(TraceCodeArtifact, rel.dst_id)
            if artifact:
                line = (artifact.entry_point or "").split("#")[-1]
                spec = artifact.file_path or ""
                code_by_api[rel.src_id] = f"{spec}（{artifact.entry_point}）" if line else spec
        elif rel.rel_type == "TRIGGERS" and rel.dst_id in api_ids and rel.src_type == "requirement":
            reqs_by_api.setdefault(rel.dst_id, []).append(req_titles.get(rel.src_id, rel.src_id))

    lines: list[str] = []
    hits: list[dict[str, str]] = []
    by_kind: dict[str, list[tuple[int, Any]]] = {}
    for s, kind, item in top:
        by_kind.setdefault(kind, []).append((s, item))

    if by_kind.get("api"):
        lines.append(f"## 接口（{len(by_kind['api'])}）")
        for _s, api in by_kind["api"]:
            hits.append({"type": "api", "id": api.id, "name": f"{api.method} {api.path}"})
            lines.append(f"{api.method} {api.path} · {api.summary or '—'} [{api.service}]")
            ctx = []
            if tables_by_api.get(api.id):
                ctx.append("读写表 " + "、".join(sorted(set(tables_by_api[api.id]))))
            if code_by_api.get(api.id):
                ctx.append("代码 " + code_by_api[api.id])
            if reqs_by_api.get(api.id):
                ctx.append("需求 " + "、".join(sorted(set(reqs_by_api[api.id]))))
            if ctx:
                lines.append("  ↳ " + " · ".join(ctx))
    if by_kind.get("table"):
        lines.append(f"## 表（{len(by_kind['table'])}）")
        for _s, table in by_kind["table"]:
            hits.append({"type": "table", "id": table.id, "name": table.name})
            cols = "、".join(str(c.get("name", "")) for c in (table.columns or [])[:12])
            lines.append(f"{table.schema_name}.{table.name} [{table.service}] 字段 {cols}")
    if by_kind.get("requirement"):
        lines.append(f"## 需求（{len(by_kind['requirement'])}）")
        for _s, req in by_kind["requirement"]:
            hits.append({"type": "requirement", "id": req.id, "name": req.title or req.id})
            lines.append(f"{req.title}（{req.priority or '—'} · {req.status or '—'}）")
    if by_kind.get("page"):
        lines.append(f"## 页面（{len(by_kind['page'])}）")
        for _s, page in by_kind["page"]:
            hits.append({"type": "page", "id": page.id, "name": page.name})
            lines.append(f"{page.name}（{page.feature_domain or '—'}）")

    text, truncated = _cut_budget(lines, max_tokens)
    return {"query": query, "truncated": truncated or len(scored) > limit,
            "hitCount": len(hits), "text": text, "hits": hits}
