"""Immutable submission manifests and explicit drift rejection."""
import asyncio
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select

from ..db import SessionLocal
from ..runtime import service
from ..runtime.models import Run, Task
from . import datasets, targets
from .client import TargetClient, safe
from .judge import PROMPT, frozen_snapshot

KIND = "commerce-agent-evaluation-v2"


class DriftError(RuntimeError):
    pass


def scorer_hash():
    root = Path(__file__).parent
    paths = [*root.glob("*.py"), *[root.parent / "runtime" / name for name in
        ("commerce_agent_scoring.py", "commerce_agent_facts.py", "commerce_agent_judge.py", "model_gateway.py")]]
    return service.digest(b"".join(p.name.encode() + p.read_bytes() for p in sorted(paths)))


def observed_health(health):
    if not isinstance(health, dict):
        raise DriftError("health unavailable")
    deployment, knowledge = safe(health.get("deployment") or {}), safe(health.get("knowledgeSnapshot") or {})
    required = [deployment.get(k) for k in ("codeSha256", "promptSha256", "configSha256")]
    if not all(isinstance(v, str) and len(v) == 64 for v in required) or not knowledge.get("id") or not knowledge.get("manifestSha256"):
        raise DriftError("deployment/knowledge snapshot missing; cannot attest readiness")
    if health.get("ready") is not True or health.get("status") != "up":
        raise DriftError("target is not ready")
    return {"deployment": deployment, "knowledgeSnapshot": knowledge}


async def submit(db, pid, actor, body):
    target, dataset = targets.current(db, pid, body.targetId), datasets.load(body.datasetId)
    fingerprint = service.digest({"kind": KIND, "target": targets.snapshot(target), "datasetSha256": dataset["sha256"],
        "strategy": {"repetitions": body.repetitions, "concurrency": body.concurrency}, "sourceRunId": body.sourceRunId})
    old = db.scalar(select(Task).where(Task.project_id == pid, Task.idempotency_key == body.idempotencyKey))
    if old:
        if old.request_hash != fingerprint:
            raise HTTPException(409, "相同幂等键对应不同输入")
        return db.scalar(select(Run).where(Run.task_id == old.id).order_by(Run.created_at.desc()))
    if body.sourceRunId:
        source = service.scoped(db, Run, body.sourceRunId, pid)
        source_task = db.get(Task, source.task_id)
        if source_task.request.get("kind") not in {KIND, "commerce-agent-evaluation"}:
            raise HTTPException(400, "回归来源不是Agent评测")
    frozen_target = targets.snapshot(target)
    try:
        async with TargetClient(frozen_target) as client:
            observed = observed_health(await client.health())
        readiness = {"status": "ready"}
    except Exception as exc:
        observed = {"deployment": None, "knowledgeSnapshot": None}
        readiness = {"status": "blocked", "reason": type(exc).__name__}
    judge = await asyncio.to_thread(frozen_snapshot)
    if targets.current(db, pid, target.id).revision != target.revision:
        raise HTTPException(409, "提交期间目标版本已变化")
    frozen = {"target": frozen_target, "dataset": {"id": dataset["id"], "sha256": dataset["sha256"],
        "split": dataset["split"], "families": dataset["families"], "status": dataset["status"]},
        "scorerHash": scorer_hash(), "promptHash": service.digest(PROMPT), "judge": judge,
        "strategy": {"repetitions": body.repetitions, "concurrency": body.concurrency},
        "readiness": readiness, **observed}
    request = {"kind": KIND, "dataset": dataset, "snapshot": frozen, "sourceRunId": body.sourceRunId,
        "requirement": "Agent 独立评测 " + dataset["version"], "mode": "agent-eval-v2"}
    return service.submit_snapshot(db, pid, actor, body.idempotencyKey, request, fingerprint,
        {"kind": KIND, "targetId": target.id, "targetRevision": target.revision, "name": target.name,
         "environment": target.environment, "datasetSha256": dataset["sha256"]})


def assert_local(pid, request):
    frozen = request["snapshot"]
    with SessionLocal() as db:
        current = targets.current(db, pid, frozen["target"]["id"])
        if targets.snapshot(current) != frozen["target"]:
            raise DriftError("target revision drift")
        credentials = targets.secret_value(db, pid, current.secret_ref)
    if scorer_hash() != frozen["scorerHash"] or service.digest(PROMPT) != frozen["promptHash"]:
        raise DriftError("scorer/prompt drift")
    if datasets.load(frozen["dataset"]["id"])["sha256"] != frozen["dataset"]["sha256"]:
        raise DriftError("dataset drift")
    return credentials


async def assert_remote(client, frozen):
    observed = observed_health(await client.health())
    if any(observed[k] != frozen[k] for k in ("deployment", "knowledgeSnapshot")):
        raise DriftError("deployment/knowledge snapshot drift")
    return observed


async def assert_judge(frozen):
    # An unavailable judge remains explicitly unavailable for this run; never silently replace it.
    if frozen["judge"]["status"] == "available":
        from ..runtime import model_gateway
        try:
            current = await asyncio.to_thread(model_gateway.snapshot)
        except Exception as exc:
            raise DriftError("judge snapshot unavailable during execution") from exc
        if current != frozen["judge"]["model"]:
            raise DriftError("judge model/config drift")
