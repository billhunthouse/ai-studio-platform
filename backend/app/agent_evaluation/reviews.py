"""Append-only evidence-bound reviews. Runtime output and artifacts are never mutated."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..runtime import service
from ..runtime.models import Artifact, Run
from .models import Review


def public(row):
    return {"id": row.id, "revision": row.revision, "caseId": row.case_id, "checkName": row.check_name,
        "decision": row.decision, "reason": row.reason, "evidenceSha256": row.evidence_sha256,
        "actorId": row.actor_id, "createdAt": row.created_at}


def view(db, run):
    rows = db.scalars(select(Review).where(Review.run_id == run.id, Review.project_id == run.project_id)
        .order_by(Review.revision)).all()
    latest = {(r.case_id, r.check_name): r for r in rows}
    checks, pending, states = [], 0, []
    for case in (run.output or {}).get("results", []):
        for check in case.get("checks", []):
            review = latest.get((case["id"], check["name"]))
            state = review.decision if review else check["status"]
            states.append(state)
            pending += state in {"inconclusive", "not_evaluated", "blocked"}
            if review:
                checks.append({"caseId": case["id"], "checkName": check["name"],
                    "decision": state, "reviewId": review.id})
    verdict = ("fail" if "fail" in states else "inconclusive" if pending or not states else "pass")
    return {"reviews": [public(r) for r in rows], "revision": rows[-1].revision if rows else 0,
        "effectiveReview": {"verdict": verdict, "checks": checks, "pending": pending}}


def append(db, pid, actor, run_id, body):
    run = service.scoped(db, Run, run_id, pid, lock=True)
    if run.status not in service.TERMINAL:
        raise HTTPException(409, "运行结束后才能复核")
    case = next((r for r in (run.output or {}).get("results", []) if r.get("id") == body.caseId), None)
    if not case or not any(c.get("name") == body.checkName for c in case.get("checks", [])):
        raise HTTPException(404, "运行中不存在指定用例或检查项")
    artifact = db.scalar(select(Artifact).where(Artifact.run_id == run.id, Artifact.project_id == pid,
        Artifact.sha256 == body.evidenceSha256, Artifact.kind.in_(["agent-eval-case", "commerce-agent-case"])))
    if not artifact or artifact.content.get("id") != body.caseId or service.digest(artifact.content) != artifact.sha256:
        raise HTTPException(409, "证据摘要不属于该用例或内容已变化")
    revision = view(db, run)["revision"]
    if revision != body.expectedRevision:
        raise HTTPException(409, "复核版本冲突，请重新加载")
    record = Review(id=service.identifier("AER"), project_id=pid, run_id=run.id, revision=revision + 1,
        case_id=body.caseId, check_name=body.checkName, decision=body.decision, reason=body.reason.strip(),
        evidence_sha256=body.evidenceSha256, actor_id=actor)
    try:
        db.add(record)
        service.event(db, run.id, "agent_eval_review", reviewId=record.id, revision=record.revision,
            caseId=body.caseId, checkName=body.checkName, decision=body.decision, actorId=actor,
            evidenceSha256=body.evidenceSha256)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "复核版本冲突，请重新加载") from None
    return view(db, run)
