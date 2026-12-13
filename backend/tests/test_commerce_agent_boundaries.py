from __future__ import annotations

from copy import deepcopy
import hashlib

import httpx
import pytest

from app.config import settings
from app.runtime.commerce_agent_client import AgentServiceError, CommerceAgentClient, redact
from app.runtime.commerce_agent_dataset import DATASET_SHA256, load
from app.runtime.commerce_agent_scoring import _rag_checks, payload_hash, score, verdict


def _event(sequence, event, **payload):
    return {"trace_id": "TRACE-1", "run_id": "RUN-1", "metadata": {"conversation_id": "CONV-1"},
            "sequence": sequence, "event": event, **payload}


def product_evidence(llm=True):
    case = {"id": "product", "title": "商品搜索", "level": "L1", "message": "搜索手机",
            "expect": {"agent": "product", "status": ["ok"], "tools": ["product.search"],
                       "params": {"product.search": {"category_id": "10"}}}}
    events = [_event(1, "start")]
    if llm:
        events.append(_event(2, "llm", status="success", success=True, model="test-model",
            prompt="tool.select", prompt_version="v1", http_status=200, protocol="openai_tools",
            validation_status="valid", request_tools=[{"function": {"name": "product__search"}}],
            response_tool_calls=[{"function": {"name": "product__search", "arguments": '{"category_id":"10"}'}}],
            prompt_tokens=10, completion_tokens=5, usage_available=True))
    tool = {"tool_call_id": "CALL-1", "name": "product.search", "input": {"category_id": "10", "size": 20}, "status": "success"}
    events.append(_event(len(events) + 1, "tool", input_sha256=payload_hash(tool["input"]), **deepcopy(tool)))
    events.append(_event(len(events) + 1, "finish", status="ok"))
    response = {"run_id": "RUN-1", "trace_id": "TRACE-1", "conversation_id": "CONV-1",
                "agent_type": "product", "status": "ok", "answer": "商品结果", "tools": [tool], "data": {}}
    evidence = {"trace": {"trace_id": "TRACE-1", "events": events},
                "run": {key: response[key] for key in ("run_id", "trace_id", "conversation_id", "status")}, "errors": []}
    return case, response, evidence, {"limits": {"toolCalls": 8, "tokensPerCase": 8192}}


@pytest.mark.asyncio
async def test_http_200_nonzero_business_code_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "commerce_service_url", "http://commerce.test/api")
    client = CommerceAgentClient()
    await client.http.aclose()
    client.http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request:
        httpx.Response(200, json={"code": 40400, "msg": "订单不存在"})))
    async with client:
        with pytest.raises(AgentServiceError) as error:
            await client.commerce_get("/orders/123", authorization="Bearer synthetic")
        assert error.value.reason == "business_rejected" and error.value.code == 40400


def test_complete_observed_evidence_passes():
    assert score(*product_evidence())["status"] == "pass"


def test_missing_model_or_trace_never_passes():
    assert score(*product_evidence(llm=False))["status"] == "inconclusive"
    case, response, evidence, dataset = product_evidence()
    evidence["trace"]["events"].pop()
    assert score(case, response, evidence, dataset)["status"] != "pass"


@pytest.mark.parametrize("tamper", ["route", "argument", "hash", "tool", "model-protocol"])
def test_false_green_counterexamples(tamper):
    case, response, evidence, dataset = product_evidence()
    if tamper == "route":
        response["agent_type"] = "order"
    elif tamper == "argument":
        response["tools"][0]["input"]["category_id"] = "999"
    elif tamper == "hash":
        evidence["trace"]["events"][-2]["input_sha256"] = "0" * 64
    elif tamper == "tool":
        response["tools"][0]["name"] = "order.cancel"
    else:
        evidence["trace"]["events"][1]["response_tool_calls"] = []
    assert score(case, response, evidence, dataset)["status"] == "fail"


def rag_evidence():
    text = "待付款订单可以取消，取消后会释放库存。"
    chunk = {"chunk_id": "policy.md:1", "doc": "policy.md", "content": text}
    case = {"expect": {"relevantChunks": {"policy.md:1": 1}}}
    dataset = {"topK": 5, "documents": [{"id": "policy.md", "chunks": [
        {"id": "policy.md:1", "text": text, "sha256": hashlib.sha256(text.encode()).hexdigest()}]}]}
    trace = {"events": [{"event": "retrieval", "before_rank": [chunk],
                         "backend": {"vector": "VectorKnowledgeStore", "vector_hits": 1}},
                        {"event": "rerank", "mode": "model", "status": "success", "after_rank": ["policy.md:1"]}]}
    response = {"data": {"hits": [deepcopy(chunk)], "citations": ["policy.md:1"], "answer_meta": {
        "claims": [{"text": text, "evidence": [{"chunk_id": "policy.md:1", "quote": text}]}]}}}
    return case, response, trace, dataset


def test_hybrid_rag_is_verified_from_retrieval_evidence():
    checks, metrics = _rag_checks(*rag_evidence())
    assert all(item["status"] == "pass" for item in checks if item["method"] == "rule")
    assert metrics["recallAtK"] == metrics["mrr"] == metrics["ndcgAtK"] == 1
    assert metrics["faithfulness"] is None
    assert verdict(checks) == "inconclusive"


@pytest.mark.parametrize("tamper", ["quote", "citation", "chunk", "vector"])
def test_rag_invalid_evidence_is_rejected(tamper):
    case, response, trace, dataset = rag_evidence()
    if tamper == "quote":
        response["data"]["answer_meta"]["claims"][0]["evidence"][0]["quote"] = "虚构退款规则"
    elif tamper == "citation":
        response["data"]["citations"] = ["forged.md:1"]
    elif tamper == "chunk":
        trace["events"][0]["before_rank"][0]["content"] = "篡改后的条款"
    else:
        trace["events"][0]["backend"]["vector_hits"] = 0
    checks, _ = _rag_checks(case, response, trace, dataset)
    assert verdict(checks) == "fail"


def test_dataset_frozen_and_all_layers_covered():
    dataset = load()
    assert dataset["sha256"] == DATASET_SHA256
    assert dataset["cases"][0]["scenario"] == "order_cancel"
    assert {case["level"] for case in dataset["cases"]} == set(dataset["levels"])
    assert verdict([{"status": "blocked"}]) == "blocked"


def test_sensitive_material_is_not_stored_in_report():
    clean = redact({"conversation_key": "private-key", "token": "private-token",
                    "addressSnapshot": {"name": "private-name", "detail": "private-address"},
                    "customerPhoneMask": "private-phone", "tools": [{"name": "product.search"}]})
    assert "private-" not in str(clean)
    assert clean["tools"][0]["name"] == "product.search"
