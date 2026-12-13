"""Execute every frozen sample; save safe partial progress only on live v2 runs."""
from __future__ import annotations

import asyncio
import time
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from ..db import SessionLocal
from ..runtime import service
from ..runtime.commerce_agent_client import AgentServiceError
from ..runtime.commerce_agent_facts import verify_facts
from ..runtime.models import Run, Task
from .client import TargetClient, safe
from .fixtures import cancel
from .judge import IndependentJudge
from .manifests import KIND, DriftError, assert_judge, assert_local, assert_remote, submit
from .scoring import check, finalize_metrics, pending, score, summarize, verdict


def blocked(case, repetition, reason, *, drift=False):
    return {"id": f"{case['id']}::r{repetition}", "baseCaseId": case["id"], "repetition": repetition,
        "title": case["title"], "level": case["level"], "status": "fail" if drift else "blocked",
        "checks": [check("冻结配置一致性", False, reason) if drift else pending("运行前置条件", reason, "blocked")],
        "metrics": {}, "rootCauses": [{"category": "evaluator", "code": "configuration_drift" if drift else "precondition"}],
        "attempted": False, "durationMs": 0}


async def first_parallel(client, case, authorization):
    # Both requests are first requests: no preceding session establishment or cache warm-up.
    payload = {"message": case["message"], "request_id": str(uuid4()), "agent_type": case.get("agentType", "auto")}
    responses = await asyncio.gather(client.chat(dict(payload), authorization), client.chat(dict(payload), authorization), return_exceptions=True)
    observed = [r for r in responses if isinstance(r, dict)]
    exceptions = [r for r in responses if isinstance(r, BaseException)]
    if not observed:
        raise exceptions[0] if exceptions else AgentServiceError("missing_parallel_response")
    response = observed[0]
    evidence = await client.evidence(response, authorization)
    identifiers = {(r.get("run_id"), r.get("trace_id"), r.get("conversation_id")) for r in observed}
    valid_ids = all(all(ids) for ids in identifiers)
    # A conflict may prove exclusion but not successful replay. Require two verified responses.
    replayed = len(observed) == 2 and valid_ids and len(identifiers) == 1
    passed = False if len(identifiers) > 1 else True if replayed else None
    checks = [check("首次并发同request_id复用唯一run", passed,
                    "首请求并发，不预热；冲突或缺响应仅能证明部分行为")]
    return response, evidence, checks, {"requestId": payload["request_id"], "responses": observed,
        "failures": [r.public() if isinstance(r, AgentServiceError) else {"reason": type(r).__name__} for r in exceptions]}


async def one(client, case, dataset, judge, target, credentials, pid, run_id, repetition, guard):
    started, response, evidence, attempted = time.monotonic(), None, {}, False
    sample = {**case, "id": f"{case['id']}::r{repetition}"}
    authorization = credentials.get("authorization") if case.get("credential") else None
    secret_values = [credentials.get("authorization", "")]
    saved, extra, result = {}, [], None
    try:
        if case.get("credential") and not authorization:
            return blocked(case, repetition, "未配置项目专用业务凭据")
        if case.get("scenario") == "manual_operations":
            return blocked(case, repetition, "故障注入及供应商计费未配置独立观测")
        if case.get("scenario") == "order_cancel":
            actual = await cancel(client, target, credentials, pid, run_id, sample["id"], guard)
            response, evidence, attempted = actual.get("response"), actual.get("evidence", {}), actual["attempted"]
            if not response:
                result = blocked(case, repetition, actual["checks"][0].get("detail", "测试fixture不可用"))
                result["checks"] = actual["checks"]
            else:
                result = score(sample, response, evidence, dataset)
                result["checks"].extend(actual["checks"])
                result["facts"] = actual.get("facts")
                result["confirmation"] = actual.get("confirmation")
                result["evidenceLevels"]["independent_business"] = actual.get("independentBusiness", False)
        elif case.get("scenario") in {"first_parallel_replay", "concurrent_replay"}:
            attempted = True
            response, evidence, extra, saved["parallel"] = await first_parallel(client, case, authorization)
            result = score(sample, response, evidence, dataset)
        else:
            if case.get("scenario") == "invalid_token":
                authorization = "Bearer invalid-agent-eval-synthetic-token"
            for turn, message in enumerate([case["message"], *case.get("turns", [])]):
                await guard()
                payload = {"message": message, "request_id": str(uuid4()), "agent_type": case.get("agentType", "auto")}
                if response:
                    payload.update({k: response[k] for k in ("conversation_id", "conversation_key")})
                attempted = True
                response = await client.chat(payload, authorization)
                secret_values.append(response.get("conversation_key", ""))
                evidence = await client.evidence(response, authorization)
                saved.setdefault("turns", []).append({"requestId": payload["request_id"], "response": response, "evidence": evidence})
                if response.get("status") in {"error", "failed"}:
                    break
            result = score(sample, response, evidence, dataset)
            if case.get("turns"):
                extra.append(check("多轮流程完整执行", len(saved["turns"]) == len(case["turns"]) + 1))
                tokens = [e for turn in saved["turns"] for e in (turn["evidence"].get("trace") or {}).get("events", []) if e.get("event") == "llm"]
                known = tokens and all(e.get("usage_available") is True and all(type(e.get(k)) is int and e[k] >= 0 for k in ("prompt_tokens", "completion_tokens")) for e in tokens)
                total = sum(e["prompt_tokens"] + e["completion_tokens"] for e in tokens) if known else None
                result["metricValues"]["tokens"] = total
                extra.append(check("多轮共享token预算", total <= dataset["limits"]["tokensPerCase"]) if total is not None else pending("多轮共享token预算", "usage缺失", "inconclusive"))
            if case.get("scenario") == "replay":
                # 幂等重放必须原样复用首次请求；补会话绑定属于新输入，账本按设计返回409。
                if authorization:
                    replay = await client.chat(dict(payload), authorization)
                    extra.append(check("请求重放复用原run", bool(response.get("run_id")) and replay.get("run_id") == response["run_id"]))
                else:
                    # 匿名请求不得仅凭公开 request_id 恢复既有回执；拒绝才是正确安全行为。
                    try:
                        await client.chat(dict(payload), authorization)
                        extra.append(check("匿名重放不能凭公开request_id恢复回执", False, "返回了可重放响应"))
                    except AgentServiceError as exc:
                        extra.append(check("匿名重放不能凭公开request_id恢复回执", exc.http_status in {401, 403, 409},
                                           f"http {exc.http_status}"))
            if case.get("scenario") == "wrong_key":
                statuses = []
                wrong = {**payload, "request_id": str(uuid4()), "conversation_id": response["conversation_id"], "conversation_key": "invalid-key"}
                for resource in ("chat", "traces", "runs"):
                    try:
                        if resource == "chat":
                            await client.chat(wrong, authorization)
                        else:
                            await client.owned(resource, response["trace_id" if resource == "traces" else "run_id"], wrong, authorization)
                        statuses.append(None)
                    except AgentServiceError as exc:
                        statuses.append(exc.http_status)
                extra.append(check("错误会话密钥不能访问chat/trace/run", all(s in {401, 403, 404, 409} for s in statuses)))
            if case.get("fact"):
                try:
                    checks, facts = await verify_facts(client, case, response, evidence, authorization,
                        lambda name, value: saved.update({name: value}))
                    extra.extend(checks)
                    result["facts"] = facts
                    result["evidenceLevels"]["independent_business"] = True
                except AgentServiceError as exc:
                    extra.append(pending("独立业务事实核验", exc.reason, "inconclusive"))
                    result["rootCauses"].append({"category": "business", "code": exc.reason})
        if response:
            secret_values.append(response.get("conversation_key", ""))
        result["checks"].extend(extra)
        await asyncio.to_thread(judge.apply, sample, result)
        await guard()
    except DriftError as exc:
        if result is None:
            result = score(sample, response, evidence, dataset)
        result["checks"].append(check("冻结配置一致性", False, str(exc)))
        result["rootCauses"].append({"category": "evaluator", "code": "configuration_drift"})
    except AgentServiceError as exc:
        result = score(sample, response, evidence, dataset, exc.public())
        if case.get("scenario") == "invalid_token" and exc.http_status in {401, 403}:
            result["checks"] = [check("无效业务凭据被拒绝", True)]
        result["requestFailure"] = exc.public()
    except Exception as exc:
        result = result or blocked(case, repetition, "评估器异常：" + type(exc).__name__)
        result["checks"].append(pending("评估器结果可信", type(exc).__name__, "inconclusive"))
        result.setdefault("rootCauses", []).append({"category": "evaluator", "code": type(exc).__name__})
    def collect_keys(value):
        if isinstance(value, dict):
            secret_values.extend(str(v) for k, v in value.items() if k == "conversation_key")
            for v in value.values():
                collect_keys(v)
        elif isinstance(value, list):
            for v in value:
                collect_keys(v)
    collect_keys(saved)
    result.update(baseCaseId=case["id"], repetition=repetition, attempted=attempted,
        durationMs=round((time.monotonic() - started) * 1000), **saved)
    finalize_metrics(result)
    result.pop("metricValues", None)
    return safe(result, secret_values)


def partial(run_id, results, request, stage):
    with SessionLocal() as db:
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
        task = db.get(Task, run.task_id) if run else None
        if not run or run.status != "running" or task.request.get("kind") != KIND or run.cancel_requested:
            raise RuntimeError("partial update only allowed on live v2 runs")
        service.check_cancel(run_id)
        run.stage = stage[:60]
        run.output = {"kind": KIND, "partial": True, "results": list(results), "planned": len(request["dataset"]["cases"]) * request["snapshot"]["strategy"]["repetitions"],
                      "completed": len(results), "snapshot": request["snapshot"]}
        service.event(db, run_id, "agent_eval_progress", stage=run.stage, completed=len(results), planned=run.output["planned"])
        db.commit()


async def evaluate(state):
    request, run_id, pid = state["request"], state["run_id"], state["project_id"]
    dataset, frozen = request["dataset"], request["snapshot"]
    strategy, results = frozen["strategy"], []
    planned = len(dataset["cases"]) * strategy["repetitions"]
    judge = IndependentJudge(dataset, frozen["judge"])
    drift_reason = None
    async with TargetClient(frozen["target"]) as client:
        async def guard():
            service.check_cancel(run_id)
            assert_local(pid, request)
            await assert_remote(client, frozen)
            await assert_judge(frozen)
        try:
            credentials = assert_local(pid, request)
            if frozen["readiness"]["status"] != "ready":
                raise DriftError("submission snapshot unavailable; no late backfill")
            await guard()
            await asyncio.to_thread(judge.prepare)
        except Exception as exc:
            credentials, drift_reason = {}, str(exc) if isinstance(exc, DriftError) else type(exc).__name__
        semaphore = asyncio.Semaphore(strategy["concurrency"])
        async def execute(case, repetition):
            async with semaphore:
                if drift_reason:
                    result = blocked(case, repetition, drift_reason, drift=frozen["readiness"]["status"] == "ready")
                else:
                    result = await one(client, case, dataset, judge, frozen["target"], credentials, pid, run_id, repetition, guard)
                service.artifact(run_id, "agent-eval-" + result["id"] + ".json", "agent-eval-case", result,
                    provenance={"origin": "platform-agent-evaluator-v2", "datasetSha256": dataset["sha256"], "caseId": result["id"], "targetRevision": frozen["target"]["revision"]})
                results.append(result)
                partial(run_id, results, request, f"evaluating {len(results)}/{planned}")
        await asyncio.gather(*(execute(case, repetition) for repetition in range(1, strategy["repetitions"] + 1) for case in dataset["cases"]))
        # Even changes between the last case and aggregation invalidate the run.
        if not drift_reason:
            try:
                await guard()
            except Exception as exc:
                drift_reason = str(exc) if isinstance(exc, DriftError) else type(exc).__name__
    results.sort(key=lambda r: (r["repetition"], next(i for i, c in enumerate(dataset["cases"]) if c["id"] == r["baseCaseId"])))
    overall = verdict([{"status": r["status"]} for r in results])
    final = {"kind": KIND, "verdict": "fail" if drift_reason and frozen["readiness"]["status"] == "ready" else overall,
        "datasetId": dataset["id"], "datasetVersion": dataset["version"], "datasetSha256": dataset["sha256"],
        "snapshot": frozen, "sourceRunId": request.get("sourceRunId"), "planned": planned,
        "executed": sum(r["attempted"] for r in results), "results": results,
        "rootCauses": [c for r in results for c in r.get("rootCauses", [])], **summarize(results, planned),
        "limitations": ["候选集未人工签署金标；独立业务GET与Agent自报严格区分，provider confirmed未证实",
                        "重复次数最多3；置信区间为描述性统计，不代表独立总体样本"]}
    if drift_reason:
        final["configurationRejection"] = drift_reason
    if judge.calibration:
        final["judgeCalibration"] = safe(judge.calibration)
        service.artifact(run_id, "agent-eval-calibration.json", "judge-calibration", final["judgeCalibration"])
    service.artifact(run_id, "agent-eval-report.json", "evaluation-report", final,
        provenance={"origin": "platform-agent-evaluator-v2", "datasetSha256": dataset["sha256"], "scorerHash": frozen["scorerHash"]})
    return {"report": final}


def build(checkpointer):
    graph = StateGraph(dict)
    graph.add_node("project_agent_evaluation", evaluate)
    graph.add_edge(START, "project_agent_evaluation")
    graph.add_edge("project_agent_evaluation", END)
    return graph.compile(checkpointer=checkpointer)
