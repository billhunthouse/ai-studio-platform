"""需求补全辅助：关联项目知识库与评估整改建议，生成可编辑的业务规则/验收标准草稿。

流程分为两步：
1. `enrich_requirement`：按需求业务文本检索项目知识库，调用模型生成草稿，**不写库**；
2. `apply_enrichment`：用户在前端编辑并确认后，才写入 `requirement_prd.doc.sections`。

批量补全仍沿用同一生成逻辑，但单条“一键补全需求”必须先预览、编辑、再确认。
"""
from __future__ import annotations

import re
from typing import Any

from .llm import LLMError, LLMUnavailable, chat_json
from .store import store


def _suggestion_pool(requirement_id: str, project_id: str) -> list[str]:
    """从最新评估记录聚合整改建议，作为补全的输入依据。"""
    records = [
        r for r in store.all("requirement_reviews")
        if r.get("requirementId") == requirement_id and r.get("projectId") == project_id
    ]
    if not records:
        return []
    latest = max(records, key=lambda r: r.get("reviewedAt") or "")
    issues = (latest.get("result") or {}).get("issues") or []
    pool: list[str] = []
    for issue in issues:
        suggestion = (issue.get("suggestion") or "").strip()
        if suggestion and suggestion not in pool:
            pool.append(suggestion)
    return pool


def _knowledge_hits(
    title: str,
    text: str,
    suggestions: list[str],
    project_id: str,
    *,
    kb_id: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """按需求标题、正文、业务点与整改建议检索项目知识库，只返回项目内命中片段。"""
    from . import kb as kb_service

    query = "\n".join([title, title, text[:2500], *(suggestions[:10])]).strip()
    if not query:
        return []
    try:
        hits = kb_service.search(project_id, query, top_k=top_k, kb_id=kb_id)
    except Exception:  # noqa: BLE001 - 知识库检索失败不阻断补全，返回空命中并如实标记
        return []
    libraries = {str(item.get("id")): item for item in store.all("kbs", project_id)}
    result: list[dict[str, Any]] = []
    for hit in hits:
        chunk = store.get("kbChunks", str(hit.get("id") or ""), project_id) or {}
        library_id = str(chunk.get("kbId") or "")
        library = libraries.get(library_id) or {}
        result.append({
            "kbId": library_id,
            "kbName": str(library.get("name") or library_id or "项目知识库"),
            "docId": str(hit.get("docId") or ""),
            "doc": str(hit.get("doc") or ""),
            "chunkIndex": hit.get("chunkIndex", 0),
            "content": str(hit.get("content") or "")[:800],
            "score": hit.get("score", 0),
            "sourceSha256": str(hit.get("sourceSha256") or ""),
        })
    return result


def _build_prompt(
    title: str,
    text: str,
    suggestions: list[str],
    knowledge: list[dict[str, Any]],
) -> tuple[str, str]:
    system = (
        "你是资深产品经理，负责把一份粗糙的需求补充为可评审、可测试的规范需求。"
        "针对给定的需求、整改建议和关联知识库要点，产出两项内容，只输出 JSON，结构固定为：\n"
        '{"businessRules": [{"text": "<业务规则描述>"}], '
        '"acceptance": [{"given": "<前置条件>", "when": "<触发动作>", '
        '"then": ["<可验证的预期结果1>", "<可验证的预期结果2>"]}]}。\n'
        "要求：\n"
        "1. businessRules 3~8 条，每条一句话，明确、无歧义、可执行，覆盖约束条件、边界、异常与权限；\n"
        "2. acceptance 3~8 条，用 Given/When/Then，Then 必须可量化、可测试（有明确可观察结果），"
        "与业务规则一一对应；\n"
        "3. 优先使用关联知识库要点中的业务规则与约束，不得与知识库冲突；知识库未覆盖的地方按需求原文规范化补全；\n"
        "4. 不要编造需求原文和知识库都没有的功能；不要输出 JSON 以外的任何文字。"
    )
    suggestion_text = "\n".join(f"- {s}" for s in suggestions) if suggestions else "（无整改建议，基于需求内容补全）"
    if knowledge:
        knowledge_text = "\n".join(
            f"- [{index}] 知识库：{hit.get('kbName') or '项目知识库'}；文档：{hit.get('doc') or '未命名'}；"
            f"要点：{str(hit.get('content') or '')[:600]}"
            for index, hit in enumerate(knowledge, start=1)
        )
    else:
        knowledge_text = "（未检索到与当前需求业务相关的知识库要点，仅基于需求原文与整改建议补全）"
    user = (
        f"需求标题：{title}\n\n需求内容：\n{text[:4000]}\n\n"
        f"待改进点（评估整改建议）：\n{suggestion_text}\n\n"
        f"关联知识库要点：\n{knowledge_text}\n\n"
        "请补全业务规则与验收标准。"
    )
    return system, user


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def normalize_enrichment(raw: dict[str, Any]) -> dict[str, Any]:
    """统一清洗模型输出或用户编辑稿，供预览展示与确认写回共用。"""
    business_rules: list[dict[str, Any]] = []
    for item in raw.get("businessRules") or []:
        if isinstance(item, str):
            text = _clean_text(item)
        elif isinstance(item, dict):
            text = _clean_text(str(item.get("text") or ""))
        else:
            continue
        if text:
            rule: dict[str, Any] = {"text": text}
            evidence = _clean_text(str(item.get("evidence") or "")) if isinstance(item, dict) else ""
            if evidence:
                rule["evidence"] = evidence
            business_rules.append(rule)

    acceptance: list[dict[str, Any]] = []
    for idx, item in enumerate(raw.get("acceptance") or [], start=1):
        if not isinstance(item, dict):
            continue
        given = _clean_text(str(item.get("given") or ""))
        when = _clean_text(str(item.get("when") or ""))
        then_raw = item.get("then") or []
        if isinstance(then_raw, str):
            then_raw = [line.strip() for line in then_raw.splitlines()]
        then_list = [_clean_text(str(t)) for t in then_raw if _clean_text(str(t))]
        if not (given and when and then_list):
            continue
        acceptance.append(
            {
                "id": f"AC-E{idx:02d}",
                "frId": "FR-ENRICH",
                "type": "checklist",
                "given": given,
                "when": when,
                "then": then_list,
                "text": f"Given {given} When {when} Then {then_list[0]}",
                "checked": False,
                "source": "enrich",
            }
        )
    return {"businessRules": business_rules, "acceptance": acceptance}


def enrich_requirement(
    title: str,
    text: str,
    requirement_id: str,
    project_id: str,
    *,
    kb_id: str | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """生成单条需求补全草稿（不写库），附带关联到的项目知识库要点。"""
    suggestions = _suggestion_pool(requirement_id, project_id)
    knowledge = _knowledge_hits(
        title, text, suggestions, project_id, kb_id=kb_id, top_k=top_k,
    )
    system, user = _build_prompt(title, text, suggestions, knowledge)
    raw = chat_json(system, user)
    normalized = normalize_enrichment(raw)
    return {
        **normalized,
        "suggestionsUsed": len(suggestions),
        "knowledge": knowledge,
        "knowledgeUsed": bool(knowledge),
    }


def apply_enrichment(
    requirement_id: str,
    project_id: str,
    enriched: dict[str, Any],
    db: Any,
) -> dict[str, Any]:
    """把补全结果写回 requirement_prd.doc.sections（覆盖 businessRules/acceptance）。"""
    import json as _json

    from sqlalchemy import text as _text

    normalized = normalize_enrichment(enriched)
    row = db.execute(
        _text("SELECT doc FROM requirement_prd WHERE requirement_id = :rid AND project_id = :pid"),
        {"rid": requirement_id, "pid": project_id},
    ).fetchone()
    if not row:
        return {"requirementId": requirement_id, "status": "no_prd", "businessRules": 0, "acceptance": 0}

    doc = row[0]
    sections = doc.setdefault("sections", {})
    sections["businessRules"] = normalized["businessRules"]
    sections["acceptance"] = normalized["acceptance"]

    db.execute(
        _text(
            "UPDATE requirement_prd SET doc = CAST(:doc AS jsonb), updated_at = now() "
            "WHERE requirement_id = :rid AND project_id = :pid"
        ),
        {"doc": _json.dumps(doc, ensure_ascii=False), "rid": requirement_id, "pid": project_id},
    )
    db.commit()
    return {
        "requirementId": requirement_id,
        "status": "ok",
        "businessRules": len(sections["businessRules"]),
        "acceptance": len(sections["acceptance"]),
    }


def enrich_requirements(
    items: list[tuple[str, str, str]],
    project_id: str,
    db: Any,
    on_item: Any = None,
) -> dict[str, Any]:
    """批量补全（串行，LLM 逐条调用），写回 PRD。"""
    total = len(items)
    results: list[dict[str, Any]] = []
    for idx, (rid, title, text) in enumerate(items, start=1):
        try:
            enriched = enrich_requirement(title, text, rid, project_id)
            applied = apply_enrichment(rid, project_id, enriched, db)
            applied["title"] = title
            results.append(applied)
        except (LLMUnavailable, LLMError) as exc:
            results.append(
                {"requirementId": rid, "title": title, "status": "error", "error": str(exc)}
            )
        if on_item is not None:
            on_item(idx, total, results[-1])
    return {"total": total, "results": results}
