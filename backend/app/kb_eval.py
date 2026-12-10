"""知识库评测集与召回评测（批次 6）。

- kbEvalsets：评测集（名称 + 关联知识库可选）；
- kbEvalQuestions：题目（问题 / 期望文档 / 答案要点）；
- kbEvalRuns：一次运行的逐题明细与命中率（落库可回看，可与上次比较）。

口径：
- 命中率 = 期望文档出现在 TopK 的题数 ÷ 填写了期望文档的题数（未填的题不参与分母）；
- 要点覆盖率 = 各题「TopK 文本中命中的要点条数 ÷ 该题要点条数」的平均（仅统计填了要点的题）。
"""
from __future__ import annotations

import secrets
import time
from typing import Any

from .kb import search
from .logic import now_label
from .store import store

EVALSETS = "kbEvalsets"
QUESTIONS = "kbEvalQuestions"
RUNS = "kbEvalRuns"


def list_evalsets(pid: str) -> list[dict[str, Any]]:
    sets = store.all(EVALSETS, pid)
    questions = store.all(QUESTIONS, pid)
    runs = store.all(RUNS, pid)
    rows = []
    for item in sets:
        qs = [q for q in questions if q.get("evalsetId") == item["id"]]
        set_runs = sorted((r for r in runs if r.get("evalsetId") == item["id"]),
                          key=lambda r: r.get("createdAtEpoch") or 0)
        latest = set_runs[-1] if set_runs else None
        rows.append({
            **item,
            "questionCount": len(qs),
            "lastRun": {
                "hitRate": latest.get("hitRate"),
                "at": latest.get("createdAt"),
                "total": latest.get("scoredCount"),
            } if latest else None,
        })
    return sorted(rows, key=lambda r: r.get("name") or "")


def create_evalset(pid: str, name: str, kb_id: str | None) -> dict[str, Any]:
    record = {
        "id": f"ES-{secrets.token_hex(5)}",
        "projectId": pid,
        "name": name.strip(),
        "kbId": kb_id or "",
        "createdAt": now_label(),
    }
    store.put(EVALSETS, record["id"], record)
    return record


def delete_evalset(pid: str, evalset_id: str) -> None:
    from fastapi import HTTPException

    if not store.get(EVALSETS, evalset_id, pid):
        raise HTTPException(404, "评测集不存在")
    for q in store.all(QUESTIONS, pid):
        if q.get("evalsetId") == evalset_id:
            store.delete(QUESTIONS, q["id"])
    store.delete(EVALSETS, evalset_id)


def list_questions(pid: str, evalset_id: str) -> list[dict[str, Any]]:
    return [q for q in store.all(QUESTIONS, pid) if q.get("evalsetId") == evalset_id]


def add_question(pid: str, evalset_id: str, question: str, expect_doc: str = "", points: str = "") -> dict[str, Any]:
    from fastapi import HTTPException

    if not store.get(EVALSETS, evalset_id, pid):
        raise HTTPException(404, "评测集不存在")
    if not question.strip():
        raise HTTPException(400, "问题不能为空")
    record = {
        "id": f"EQ-{secrets.token_hex(5)}",
        "projectId": pid,
        "evalsetId": evalset_id,
        "question": question.strip(),
        "expectDoc": expect_doc.strip(),
        "points": [p.strip() for p in points.split("；") if p.strip()],
        "createdAt": now_label(),
    }
    store.put(QUESTIONS, record["id"], record)
    return record


def delete_question(pid: str, question_id: str) -> None:
    from fastapi import HTTPException

    if not store.get(QUESTIONS, question_id, pid):
        raise HTTPException(404, "题目不存在")
    store.delete(QUESTIONS, question_id)


def import_questions(pid: str, evalset_id: str, text: str) -> dict[str, Any]:
    """批量导入：每行「问题 | 期望文档」，分隔符可选 | 或 ｜。"""
    added = 0
    skipped = 0
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.replace("｜", "|").split("|")]
        question = parts[0] if parts else ""
        if not question:
            skipped += 1
            continue
        expect_doc = parts[1] if len(parts) > 1 else ""
        add_question(pid, evalset_id, question, expect_doc)
        added += 1
    return {"added": added, "skipped": skipped}


def run_eval(pid: str, evalset_id: str, top_k: int = 5) -> dict[str, Any]:
    from fastapi import HTTPException

    evalset = store.get(EVALSETS, evalset_id, pid)
    if not evalset:
        raise HTTPException(404, "评测集不存在")
    questions = list_questions(pid, evalset_id)
    if not questions:
        raise HTTPException(400, "评测集没有题目，请先添加")

    details: list[dict[str, Any]] = []
    scored = hit = 0
    coverage_values: list[float] = []
    for q in questions:
        started = time.monotonic()
        hits = search(pid, q["question"], top_k, evalset.get("kbId") or None)
        cost_ms = int((time.monotonic() - started) * 1000)
        docs = [h.get("doc", "") for h in hits]
        expect_doc = (q.get("expectDoc") or "").strip()
        is_hit: bool | None = None
        if expect_doc:
            scored += 1
            is_hit = any(expect_doc.lower() in d.lower() for d in docs)
            hit += 1 if is_hit else 0
        points = q.get("points") or []
        coverage: float | None = None
        if points:
            blob = "\n".join(h.get("content", "") for h in hits)
            matched = sum(1 for p in points if p and p in blob)
            coverage = round(matched / len(points), 3)
            coverage_values.append(coverage)
        details.append({
            "questionId": q["id"],
            "question": q["question"],
            "expectDoc": expect_doc,
            "hit": is_hit,
            "topDocs": docs[:top_k],
            "pointCoverage": coverage,
            "costMs": cost_ms,
        })

    hit_rate = round(hit / scored, 3) if scored else None
    previous = sorted((r for r in store.all(RUNS, pid) if r.get("evalsetId") == evalset_id),
                      key=lambda r: r.get("createdAtEpoch") or 0)
    prev_rate = previous[-1].get("hitRate") if previous else None
    delta = None
    if hit_rate is not None and prev_rate is not None:
        delta = round(hit_rate - prev_rate, 3)

    record = {
        "id": f"ER-{secrets.token_hex(5)}",
        "projectId": pid,
        "evalsetId": evalset_id,
        "createdAt": now_label(),
        "createdAtEpoch": time.time(),
        "topK": top_k,
        "hitRate": hit_rate,
        "hitDelta": delta,
        "scoredCount": scored,
        "totalCount": len(questions),
        "pointCoverage": round(sum(coverage_values) / len(coverage_values), 3) if coverage_values else None,
        "details": details,
    }
    store.put(RUNS, record["id"], record)
    return record


def list_runs(pid: str, evalset_id: str) -> list[dict[str, Any]]:
    rows = [r for r in store.all(RUNS, pid) if r.get("evalsetId") == evalset_id]
    return list(reversed(sorted(rows, key=lambda r: r.get("createdAtEpoch") or 0)))
