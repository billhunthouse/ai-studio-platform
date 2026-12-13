from copy import deepcopy
from uuid import UUID

import pytest
from sqlalchemy import select

from app.agent_evaluation import datasets, evaluation, fixtures, judge, manifests
from app.agent_evaluation.scoring import score
from app.runtime import service
from app.runtime.commerce_agent_client import AgentServiceError
from app.runtime.models import Artifact, Run, Task

URL = "/api/v1/agent-eval"


@pytest.mark.asyncio
async def test_complete_worker_saves_all_repetitions_partial_output_and_artifacts(api, headers, target, external, isolated):
    response = api.post(URL + "/evaluations", headers=headers(), json={"targetId": target["id"],
        "datasetId": "commerce-agent-candidate-calibration", "idempotencyKey": "full-worker-test", "repetitions": 2, "concurrency": 3})
    assert response.status_code == 200
    public = response.json()["data"]
    with isolated() as db:
        run = db.get(Run, public["id"])
        run.status = "running"
        db.commit()
        frozen = deepcopy(db.get(Task, run.task_id).request)
        run_id = run.id
    report = (await evaluation.evaluate({"request": frozen, "run_id": run_id, "project_id": "p"}))["report"]
    assert report["planned"] == len(report["results"]) == 6
    assert len({r["id"] for r in report["results"]}) == 6
    assert {r["repetition"] for r in report["results"]} == {1, 2}
    assert report["judgeCalibration"]["status"] == "inconclusive"
    assert "external-secret" not in str(report)
    assert all(set(payload) <= {"message", "request_id", "agent_type", "conversation_id", "conversation_key"} for payload, _ in external.chats)
    with isolated() as db:
        run = db.get(Run, run_id)
        assert run.output["partial"] is True and run.output["completed"] == 6
        assert db.get(Task, run.task_id).request == frozen
        rows = db.scalars(select(Artifact).where(Artifact.run_id == run_id)).all()
        assert len([a for a in rows if a.kind == "agent-eval-case"]) == 6
        assert all(service.digest(a.content) == a.sha256 for a in rows)
        run.status, run.output = "completed", report
        db.commit()
    with pytest.raises(RuntimeError):
        evaluation.partial(run_id, [], frozen, "illegal")


@pytest.mark.asyncio
async def test_missing_snapshot_blocked_no_backfill_or_chats(api, headers, target, external, isolated):
    external.health_data.pop("deployment")
    response = api.post(URL + "/evaluations", headers=headers(), json={"targetId": target["id"],
        "datasetId": "commerce-agent-candidate-calibration", "idempotencyKey": "blocked-health-test", "repetitions": 2})
    public = response.json()["data"]
    with isolated() as db:
        run = db.get(Run, public["id"])
        run.status = "running"
        db.commit()
        request = deepcopy(db.get(Task, run.task_id).request)
    external.health_data["deployment"] = {"codeSha256": "a"*64, "promptSha256": "b"*64, "configSha256": "c"*64}
    report = (await evaluation.evaluate({"request": request, "run_id": public["id"], "project_id": "p"}))["report"]
    assert report["verdict"] == "blocked"
    assert len(report["results"]) == 6
    assert report["snapshot"]["deployment"] is None
    assert report["metrics"]["casePassRate"]["value"] is None
    assert not external.chats


def grades_for(examples, mutate=None):
    items = []
    for e in examples:
        item = {"id": e["id"], **{k: sum(bounds) / 2 for k, bounds in e["expected"].items()},
            "rationale": "逐项检查", "evidence": [{"chunkId": e["contexts"][0]["id"], "quote": "待付款订单可以取消"}]}
        if mutate:
            mutate(item)
        items.append(item)
    return {"items": items}


def test_independent_judge_calibrates_each_dimension_and_rejects_false_green(monkeypatch):
    dataset = datasets.load("commerce-agent-candidate-calibration")
    examples = judge.calibration_examples(dataset)
    assert {e["id"] for e in examples} >= {"positive", "negative", "partial", "missing-condition", "true-citation-wrong-conclusion"}
    frozen = {"status": "available", "model": {"model": "independent", "modelDigest": "x"}}
    calls = []
    def call(system, payload, schema, **kwargs):
        calls.append(payload)
        assert all("expected" not in e for e in payload["items"])
        return grades_for(examples, lambda item: item.update(answerRelevance=1.0)), {}
    monkeypatch.setattr(judge.model_gateway, "call", call)
    evaluator = judge.IndependentJudge(dataset, frozen)
    evaluator.prepare()
    dimensions = evaluator.calibration["dimensions"]
    assert evaluator.calibration["status"] == "fail"
    assert dimensions["faithfulness"]["status"] == "pass"
    assert dimensions["answerRelevance"]["status"] == "fail"
    assert all(d["coverage"] == 1.0 for d in dimensions.values())
    case = dataset["cases"][0]
    response = {"status": "ok", "answer": "引用是真的，但待付款订单不能取消。", "data": {"hits": [
        {"chunk_id": "order-logistics.md:4", "content": examples[0]["contexts"][0]["text"]}]}}
    result = score(case, response, {"trace": {}}, dataset)
    def case_call(*_, **__):
        return {"items": [{"id": case["id"], "faithfulness": .1, "answerRelevance": .9, "contextSupport": .9,
            "rationale": "真引用但结论矛盾", "evidence": [{"chunkId": "order-logistics.md:4", "quote": "待付款订单可以取消"}]}]}, {}
    monkeypatch.setattr(judge.model_gateway, "call", case_call)
    evaluator.apply(case, result)
    assert next(c for c in result["checks"] if c["name"] == "faithfulness")["status"] == "fail"
    assert next(c for c in result["checks"] if c["name"] == "answerRelevance")["status"] == "inconclusive"
    assert result["metrics"]["answerRelevance"]["value"] is None


def test_judge_unavailable_never_produces_semantic_pass():
    dataset = datasets.load("commerce-agent-candidate-calibration")
    evaluator = judge.IndependentJudge(dataset, {"status": "unavailable"})
    result = score(dataset["cases"][0], {"status": "ok"}, {"trace": {}}, dataset)
    evaluator.apply(dataset["cases"][0], result)
    assert all(result["metrics"][k]["value"] is None for k in judge.SEMANTIC)
    assert all(v["measured"] == 0 for v in evaluator.calibration["dimensions"].values())


class CancelClient:
    def __init__(self, *, timeout=False):
        self.calls, self.closed, self.timeout = [], False, timeout
    async def commerce_get(self, path, **kwargs):
        if path == "/me":
            return {"id": 91}
        return {"order": {"id": 92, "customerId": 91, "status": "CLOSED" if self.closed else "PENDING_PAY"}}
    async def chat(self, payload, authorization):
        self.calls.append(("chat", payload))
        return {"status": "need_confirmation", "conversation_id": "conv", "conversation_key": "secret", "action": {
            "tool": "order.cancel", "status": "pending", "requires_confirmation": True, "version": 1, "action_id": "action",
            "payload_hash": service.digest({"order_id": "92"}), "confirmation_payload": {"order_id": "92"}}}
    async def evidence(self, response, auth):
        return {"trace": {}}
    async def confirm_action(self, action_id, payload, authorization):
        self.calls.append(("confirm", payload))
        UUID(payload["request_id"])
        if self.timeout:
            raise AgentServiceError("transport_unavailable")
        self.closed = True
        return {"status": "ok"}
    async def action(self, *args):
        return {"status": "succeeded"}


@pytest.mark.asyncio
async def test_fixture_only_test_owned_one_shot_and_unknown_never_retried(isolated):
    credentials = {"authorization": "Bearer fixture", "customerId": "91", "orderId": "92"}
    target = {"environment": "test", "commerceUrl": "http://127.0.0.1:2"}
    async def guard(): pass
    client = CancelClient(timeout=True)
    production = await fixtures.cancel(client, {**target, "environment": "production"}, credentials, "p", "run", "case1", guard)
    assert production["checks"][0]["status"] == "blocked" and not client.calls
    result = await fixtures.cancel(client, target, credentials, "p", "run", "case1", guard)
    assert any(c["status"] == "inconclusive" for c in result["checks"])
    repeat = await fixtures.cancel(client, target, credentials, "p", "run", "case2", guard)
    assert repeat["checks"][0]["status"] == "blocked"
    assert len([c for c in client.calls if c[0] == "confirm"]) == 1


@pytest.mark.asyncio
async def test_fixture_success_independent_receipt_and_closed_state(isolated):
    async def guard(): pass
    client = CancelClient()
    result = await fixtures.cancel(client, {"environment": "test", "commerceUrl": "http://127.0.0.1:3"},
        {"authorization": "Bearer fixture", "customerId": "91", "orderId": "92"}, "p", "run", "case", guard)
    assert result["independentBusiness"] is True
    assert result["checks"][-1]["status"] == "pass"
    assert len([c for c in client.calls if c[0] == "confirm"]) == 1
