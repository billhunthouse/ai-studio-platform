"""需求补全辅助：基于需求质量评估的问题清单，用 LLM 补全业务规则与验收标准。

背景：App 功能扫描器挖掘出的需求粒度粗、缺业务规则与验收标准，评估分普遍偏低。
本模块把评估结果里每条 issue 的 suggestion（整改建议）聚合后交给 LLM，生成结构化：
- 业务规则（businessRules）：清晰、一致、可执行，每条带证据来源；
- 验收标准（acceptance）：GWT（Given/When/Then）格式，可量化、可测试。

写回 `requirement_prd` 表的 doc.sections.businessRules / acceptance（与 PRD 文档结构一致），
不新增关系表字段。幂等：重复补全覆盖更新（以 requirement_id 为业务键）。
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


def _build_prompt(title: str, text: str, suggestions: list[str]) -> tuple[str, str]:
    system = (
        "你是资深产品经理，负责把一份粗糙的需求补充为可评审、可测试的规范需求。"
        "针对给定的需求与整改建议，产出两项内容，只输出 JSON，结构固定为：\n"
        '{"businessRules": [{"text": "<业务规则描述>"}], '
        '"acceptance": [{"given": "<前置条件>", "when": "<触发动作>", '
        '"then": ["<可验证的预期结果1>", "<可验证的预期结果2>"]}]}。\n'
        "要求：\n"
        "1. businessRules 3~8 条，每条一句话，明确、无歧义、可执行，覆盖约束条件、边界、异常与权限；\n"
        "2. acceptance 3~8 条，用 Given/When/Then，Then 必须可量化、可测试（有明确可观察结果），"
        "与业务规则一一对应；\n"
        "3. 不要编造需求原文没有的功能，只做规范化补全；\n"
        "4. 不要输出 JSON 以外的任何文字。"
    )
    suggestion_text = "\n".join(f"- {s}" for s in suggestions) if suggestions else "（无整改建议，基于需求内容补全）"
    user = (
        f"需求标题：{title}\n\n需求内容：\n{text[:4000]}\n\n"
        f"待改进点（评估整改建议）：\n{suggestion_text}\n\n"
        "请补全业务规则与验收标准。"
    )
    return system, user


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def enrich_requirement(
    title: str,
    text: str,
    requirement_id: str,
    project_id: str,
) -> dict[str, Any]:
    """补全单条需求的业务规则与验收标准，返回结构化结果（不写库，纯函数）。"""
    suggestions = _suggestion_pool(requirement_id, project_id)
    system, user = _build_prompt(title, text, suggestions)
    raw = chat_json(system, user)

    business_rules: list[dict[str, Any]] = []
    for item in raw.get("businessRules") or []:
        if not isinstance(item, dict):
            continue
        t = _clean_text(str(item.get("text") or ""))
        if t:
            business_rules.append({"text": t})

    acceptance: list[dict[str, Any]] = []
    for idx, item in enumerate(raw.get("acceptance") or [], start=1):
        if not isinstance(item, dict):
            continue
        given = _clean_text(str(item.get("given") or ""))
        when = _clean_text(str(item.get("when") or ""))
        then_list = [_clean_text(str(t)) for t in (item.get("then") or []) if _clean_text(str(t))]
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

    return {"businessRules": business_rules, "acceptance": acceptance, "suggestionsUsed": len(suggestions)}


def apply_enrichment(
    requirement_id: str,
    project_id: str,
    enriched: dict[str, Any],
    db: Any,
) -> dict[str, Any]:
    """把补全结果写回 requirement_prd.doc.sections（覆盖 businessRules/acceptance）。"""
    import json as _json

    from sqlalchemy import text as _text

    row = db.execute(
        _text("SELECT doc FROM requirement_prd WHERE requirement_id = :rid AND project_id = :pid"),
        {"rid": requirement_id, "pid": project_id},
    ).fetchone()
    if not row:
        return {"requirementId": requirement_id, "status": "no_prd", "businessRules": 0, "acceptance": 0}

    doc = row[0]
    sections = doc.setdefault("sections", {})
    sections["businessRules"] = enriched.get("businessRules") or []
    sections["acceptance"] = enriched.get("acceptance") or []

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
