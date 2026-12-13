from copy import deepcopy
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.agent_evaluation import conversations, datasets, evaluation, manifests, reviews, targets
from app.agent_evaluation.client import TargetClient, safe
from app.agent_evaluation.contracts import ChatInput, ReviewInput, TargetInput
from app.agent_evaluation.models import ChatOperation, EvaluationBase, ProjectConversation, ProjectTarget, Review, Secret
from app.agent_evaluation.scoring import measurement, score, summarize
from app.runtime import service
from app.runtime.models import Artifact, Run, Task

URL = "/api/v1/agent-eval"


def test_permissions_target_revision_and_credential_storage(api, headers, target, isolated):
    for role in ("editor", "reviewer", "reader"):
        assert api.post(URL + "/targets", headers=headers(role), json={"name": "x", "agentUrl": target["agentUrl"],
            "commerceUrl": target["commerceUrl"], "environment": "test"}).status_code == 403
    for role in ("reader", "reviewer"):
        assert api.post(URL + "/chat", headers=headers(role), json={"targetId": target["id"], "message": "hi"}).status_code == 403
        assert api.post(URL + "/evaluations", headers=headers(role), json={"targetId": target["id"], "datasetId": "commerce-agent-v1", "idempotencyKey": "not-allowed"}).status_code == 403
    assert api.get(URL + "/targets", headers=headers("reader")).status_code == 200
    body = {"id": target["id"], "expectedRevision": 1, "name": "新版本", "agentUrl": target["agentUrl"], "commerceUrl": target["commerceUrl"], "environment": "test"}
    assert api.post(URL + "/targets", headers=headers(), json=body).json()["data"]["revision"] == 2
    assert api.post(URL + "/targets", headers=headers(), json=body).status_code == 409
    with isolated() as db:
        assert len(db.scalars(select(ProjectTarget)).all()) == 2
        secret = db.scalar(select(Secret))
        assert "fixture-token" not in secret.ciphertext
        assert targets.secret_value(db, "p", secret.id)["authorization"] == "Bearer fixture-token"
        with pytest.raises(HTTPException):
            targets.secret_value(db, "other", secret.id)
        row = db.get(ProjectTarget, (target["id"], 1))
        row.name = "illegal"
        with pytest.raises(ValueError):
            db.flush()
        db.rollback()
    assert api.get(URL + "/targets", headers=headers("admin", "other")).json()["data"]["items"] == []


def test_actor_project_session_binding_and_replay(api, headers, target, external, isolated):
    request = {"targetId": target["id"], "message": "hello", "request_id": str(uuid4())}
    first = api.post(URL + "/chat", headers=headers("editor"), json=request)
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert "conversation_key" not in first.text and "external-secret" not in first.text and "fixture-token" not in first.text
    assert api.post(URL + "/chat", headers=headers("editor"), json=request).json()["data"] == data
    assert len(external.chats) == 1
    follow = {"targetId": target["id"], "sessionId": data["sessionId"], "message": "next"}
    assert api.post(URL + "/chat", headers=headers("editor2"), json=follow).status_code == 404
    assert api.post(URL + "/chat", headers=headers("admin", "other"), json=follow).status_code == 404
    assert api.post(URL + "/chat", headers=headers("editor"), json={**follow, "conversation_key": "external-secret"}).status_code == 422
    assert api.post(URL + "/chat", headers=headers("editor"), json=follow).status_code == 200
    assert external.chats[-1][0]["conversation_key"] == "external-secret"
    assert external.chats[-1][1] == "Bearer fixture-token"
    body = {k: target[k] for k in ("id", "name", "agentUrl", "commerceUrl", "environment")}
    api.post(URL + "/targets", headers=headers(), json={**body, "expectedRevision": 1})
    assert api.post(URL + "/chat", headers=headers("editor"), json=follow).status_code == 409


def test_first_request_reservation_unknown_never_replays(isolated, target):
    body = ChatInput(targetId=target["id"], message="hello", request_id=uuid4())
    with isolated() as first, isolated() as second:
        t = targets.current(first, "p", target["id"])
        op, session = conversations.reserve(first, "p", "editor", t, body)
        with pytest.raises(HTTPException) as error:
            conversations.reserve(second, "p", "editor", targets.current(second, "p", t.id), body)
        assert error.value.status_code == 409
        assert len(second.scalars(select(ChatOperation)).all()) == 1
        assert len(second.scalars(select(ProjectConversation)).all()) == 1
        op.state = "unknown"
        first.commit()
        with pytest.raises(HTTPException):
            conversations.reserve(second, "p", "editor", t, body)


@pytest.mark.parametrize("url", ["http://u:p@127.0.0.1", "http://169.254.169.254", "http://127.0.0.1?token=x", "http://100.100.100.200"])
def test_ssrf_blocked_urls(url):
    with pytest.raises(HTTPException):
        targets.validate_url(url)


def test_dns_metadata_blocked_even_private_allowed(monkeypatch):
    monkeypatch.setattr(targets.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("169.254.169.254", 80))])
    with pytest.raises(HTTPException):
        targets.validate_url("http://safe-looking.example")


@pytest.mark.asyncio
async def test_no_redirect_is_followed():
    client = TargetClient({"agentUrl": "http://127.0.0.1:8901", "commerceUrl": "http://127.0.0.1:8902"})
    await client.http.aclose()
    calls = []
    def redirect(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://169.254.169.254"})
    client.http = httpx.AsyncClient(transport=httpx.MockTransport(redirect), follow_redirects=False)
    async with client:
        with pytest.raises(Exception):
            await client.health()
    assert len(calls) == 1


def test_provider_522_preserves_intent_and_excludes_unexecuted_tools():
    dataset = datasets.load("commerce-agent-candidate-development")
    case = {"id": "x", "title": "x", "level": "L1", "expect": {"agent": "product", "tools": ["product.search"]}}
    response = {"status": "error", "agent_type": "auto", "data": {}, "tools": []}
    evidence = {"trace": {"events": [{"event": "plan", "tasks": [{"agent": "product"}]},
        {"event": "classify", "agent_type": "product"}, {"event": "llm", "status": "error", "http_status": 522}]}}
    result = score(case, response, evidence, dataset)
    checks = {c["name"]: c["status"] for c in result["checks"]}
    assert result["status"] == "fail" and checks["意图路由"] == "pass"
    assert checks["工具选择与顺序"] == "not_evaluated"
    assert any(c["category"] == "provider" for c in result["rootCauses"])
    assert result["providerConfirmation"] == "unknown"
    assert result["metrics"]["tokens"]["value"] is None


def test_zero_measured_is_null_with_explicit_missing():
    metric = measurement([], 3, "definition", [{"caseId": "x", "reason": "missing"}])
    assert metric["value"] is None and metric["measured"] == metric["denominator"] == 0
    assert metric["missing"] == 3 and metric["coverage"] == 0
    report = summarize([{"id": "x::r1", "baseCaseId": "x", "status": "blocked", "attempted": False}], 1)
    assert report["metrics"]["casePassRate"]["value"] is None
    assert report["metrics"]["latencyP99Ms"]["value"] is None
    assert report["repetitionStats"][0]["confidenceInterval95"] is None


def test_review_append_conflict_and_raw_history_unchanged(isolated, api, headers):
    raw = {"kind": "commerce-agent-evaluation", "verdict": "fail", "results": [{"id": "case::r1", "status": "fail",
        "checks": [{"name": "faithfulness", "status": "inconclusive"}]}]}
    content = deepcopy(raw["results"][0])
    with isolated() as db:
        task = Task(id="task", project_id="p", idempotency_key="history-key", request_hash="0"*64,
            request={"kind": "commerce-agent-evaluation"}, created_by="admin")
        db.add(task)
        db.add(Run(id="run", task_id="task", project_id="p", status="completed", stage="done", graph_version="0"*64, environment={}, output=raw))
        db.add(Artifact(id="artifact", run_id="run", project_id="p", name="old.json", kind="commerce-agent-case", content=content, sha256=service.digest(content), provenance={}))
        db.commit()
    body = {"caseId": "case::r1", "checkName": "faithfulness", "decision": "pass", "reason": "人工逐项核验", "evidenceSha256": service.digest(content), "expectedRevision": 0}
    assert api.post(URL + "/runs/run/reviews", headers=headers("editor"), json=body).status_code == 403
    assert api.post(URL + "/runs/run/reviews", headers=headers("reader"), json=body).status_code == 403
    accepted = api.post(URL + "/runs/run/reviews", headers=headers("reviewer"), json=body)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["data"]["effectiveReview"]["verdict"] == "pass"
    assert api.post(URL + "/runs/run/reviews", headers=headers("reviewer"), json=body).status_code == 409
    assert api.post(URL + "/runs/run/reviews", headers=headers("admin", "other"), json=body).status_code == 404
    assert api.post(URL + "/runs/run/reviews", headers=headers(), json={**body, "expectedRevision": 1, "evidenceSha256": "0"*64}).status_code == 409
    detail = api.get(URL + "/runs/run", headers=headers("reader")).json()["data"]
    assert detail["output"] == raw and detail["revision"] == 1
    with isolated() as db:
        assert db.get(Run, "run").output == raw
        assert db.get(Artifact, "artifact").sha256 == service.digest(content)
        assert db.get(Artifact, "artifact").content == content
        row = db.scalar(select(Review))
        row.decision = "fail"
        with pytest.raises(ValueError):
            db.flush()


def test_candidate_family_splits_and_legacy_hash_unchanged():
    from app.runtime.commerce_agent_dataset import DATASET_SHA256, load
    seen = set()
    for split in datasets.FAMILIES:
        data = datasets.load("commerce-agent-candidate-" + split)
        assert data["status"] == "candidate" and data["reviewStatus"] == "unreviewed"
        assert not (seen & set(data["families"]))
        seen.update(data["families"])
    assert load()["sha256"] == DATASET_SHA256


@pytest.mark.asyncio
async def test_first_parallel_is_cold_and_false_green_rejected():
    class Double:
        def __init__(self): self.payloads = []
        async def chat(self, payload, auth):
            self.payloads.append(payload)
            return {"run_id": str(len(self.payloads)), "trace_id": "trace", "conversation_id": "conv", "conversation_key": "secret"}
        async def evidence(self, response, auth): return {"trace": {}}
    client = Double()
    _, _, checks, _ = await evaluation.first_parallel(client, {"message": "hi"}, None)
    assert len(client.payloads) == 2
    assert client.payloads[0]["request_id"] == client.payloads[1]["request_id"]
    assert all("conversation_id" not in p and "expect" not in p for p in client.payloads)
    assert checks[0]["status"] == "fail"


def test_submission_freezes_snapshots_and_idempotency(api, headers, target, external, isolated):
    body = {"targetId": target["id"], "datasetId": "commerce-agent-candidate-holdout", "idempotencyKey": "submit-fixed-key", "repetitions": 3, "concurrency": 2}
    response = api.post(URL + "/evaluations", headers=headers("editor"), json=body)
    assert response.status_code == 200, response.text
    run = response.json()["data"]
    assert api.post(URL + "/evaluations", headers=headers("editor"), json=body).json()["data"]["id"] == run["id"]
    assert api.post(URL + "/evaluations", headers=headers("editor"), json={**body, "repetitions": 2}).status_code == 409
    with isolated() as db:
        task = db.get(Task, run["taskId"])
        frozen = deepcopy(task.request)
        assert frozen["snapshot"]["deployment"] == external.health_data["deployment"]
        assert frozen["snapshot"]["strategy"] == {"repetitions": 3, "concurrency": 2}
        assert "fixture-token" not in str(frozen) and "external-secret" not in str(frozen)
        assert frozen["snapshot"]["target"]["secretRef"]
        assert manifests.assert_local("p", frozen)["orderId"] == "92"
        target_body = TargetInput(id=target["id"], expectedRevision=1, name="changed", agentUrl=target["agentUrl"], commerceUrl=target["commerceUrl"], environment="test")
        targets.create(db, "p", "admin", target_body)
        with pytest.raises(manifests.DriftError):
            manifests.assert_local("p", frozen)
        assert db.get(Task, run["taskId"]).request == frozen


@pytest.mark.asyncio
async def test_remote_drift_and_missing_health_rejected(external):
    frozen = {k: deepcopy(external.health_data[k]) for k in ("deployment", "knowledgeSnapshot")}
    client = external({})
    await manifests.assert_remote(client, frozen)
    external.health_data["knowledgeSnapshot"]["id"] = "new-knowledge"
    with pytest.raises(manifests.DriftError):
        await manifests.assert_remote(client, frozen)
    with pytest.raises(manifests.DriftError):
        manifests.observed_health({"ready": True, "status": "up"})


def test_schema_separate_and_safe_redaction():
    from app.db import Base
    assert not (set(EvaluationBase.metadata.tables) & set(Base.metadata.tables))
    cleaned = safe({"answer": "external-secret Bearer fixture-token", "conversation_key": "external-secret", "customerName": "real", "secretRef": "AES-id"}, ["external-secret", "Bearer fixture-token"])
    assert cleaned == {"answer": "[REDACTED] [REDACTED]", "customerName": "[REDACTED]", "secretRef": "AES-id"}
