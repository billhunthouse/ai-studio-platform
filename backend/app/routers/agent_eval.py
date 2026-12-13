"""Project-bound Agent targets, conversations, evaluations and evidence reviews."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (ROLE_ADMIN, ROLE_REVIEWER, get_current_user, project_editor_scope,
                    project_role, project_scope)
from ..db import get_db
from ..models import User
from ..response import ok
from ..runtime import service
from ..runtime.commerce_agent_client import AgentServiceError
from ..runtime.models import Artifact, Event, Run, Step, Task
from ..agent_evaluation import conversations, datasets, reviews, targets
from ..agent_evaluation.client import TargetClient, safe
from ..agent_evaluation.contracts import ChatInput, EvaluationInput, ReviewInput, TargetInput
from ..agent_evaluation.manifests import KIND, submit

router = APIRouter(prefix="/agent-eval", tags=["agent-eval"])
Read = Depends(project_scope)
Edit = Depends(project_editor_scope)
Actor = Depends(get_current_user)
DB = Depends(get_db)
KINDS = {KIND, "commerce-agent-evaluation"}


def admin_scope(pid: str = Read, user: User = Actor, db: Session = DB):
    if project_role(pid, user, db) != ROLE_ADMIN:
        raise HTTPException(403, "仅项目管理员可配置评测目标")
    return pid


def reviewer_scope(pid: str = Read, user: User = Actor, db: Session = DB):
    if project_role(pid, user, db) not in {ROLE_ADMIN, ROLE_REVIEWER}:
        raise HTTPException(403, "仅项目评审者或管理员可复核")
    return pid


@router.get("/targets")
def target_list(pid: str = Read, db: Session = DB):
    return ok(targets.catalog(db, pid))


@router.post("/targets")
def target_create(body: TargetInput, pid: str = Depends(admin_scope), user: User = Actor, db: Session = DB):
    return ok(targets.create(db, pid, user.id, body))


@router.get("/health")
async def health(targetId: str, pid: str = Read, db: Session = DB):
    target = targets.current(db, pid, targetId)
    try:
        async with TargetClient(targets.snapshot(target)) as client:
            data = await client.health()
    except AgentServiceError as exc:
        raise HTTPException(502, "Agent health不可用：" + exc.reason) from None
    return ok({"targetId": target.id, "targetRevision": target.revision, "health": safe(data)})


@router.post("/chat")
async def chat(body: ChatInput, response: Response, pid: str = Edit, user: User = Actor, db: Session = DB):
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return ok(await conversations.chat(db, pid, user.id, body))


@router.get("/datasets")
def dataset_list(pid: str = Read):
    return ok(datasets.catalog())


@router.post("/evaluations")
async def evaluations(body: EvaluationInput, pid: str = Edit, user: User = Actor, db: Session = DB):
    try:
        run = await submit(db, pid, user.id, body)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return ok(safe(service.public_run(run)))


@router.get("/runs")
def runs(pid: str = Read, db: Session = DB):
    rows = db.execute(select(Run, Task).join(Task, Run.task_id == Task.id).where(Run.project_id == pid)
                      .order_by(Run.created_at.desc())).all()
    return ok([safe(service.public_run(run)) for run, task in rows if task.request.get("kind") in KINDS][:100])


def evaluation_run(db, pid, run_id):
    run = service.scoped(db, Run, run_id, pid)
    task = db.get(Task, run.task_id)
    if not task or task.request.get("kind") not in KINDS:
        raise HTTPException(404, "项目内未找到测评运行")
    return run


@router.get("/runs/{run_id}")
def detail(run_id: str, pid: str = Read, db: Session = DB):
    run = evaluation_run(db, pid, run_id)
    steps = db.scalars(select(Step).where(Step.run_id == run.id).order_by(Step.started_at)).all()
    artifacts = db.scalars(select(Artifact).where(Artifact.run_id == run.id).order_by(Artifact.created_at)).all()
    events = db.scalars(select(Event).where(Event.run_id == run.id).order_by(Event.id).limit(500)).all()
    return ok({**safe(service.public_run(run)),
        "steps": [{"id": s.id, "name": s.name, "version": s.agent_version, "mode": s.mode,
                   "status": s.status, "output": safe(s.output or {}), "startedAt": s.started_at,
                   "finishedAt": s.finished_at} for s in steps],
        "artifacts": [{"id": a.id, "name": a.name, "kind": a.kind, "sha256": a.sha256,
                       "provenance": safe(a.provenance), "content": safe(a.content), "download": bool(a.path)} for a in artifacts],
        "events": [{"id": e.id, "kind": e.kind, "detail": safe(e.detail), "createdAt": e.created_at} for e in events],
        **reviews.view(db, run)})


@router.post("/runs/{run_id}/reviews")
def review(run_id: str, body: ReviewInput, pid: str = Depends(reviewer_scope), user: User = Actor, db: Session = DB):
    evaluation_run(db, pid, run_id)
    return ok(reviews.append(db, pid, user.id, run_id, body))
