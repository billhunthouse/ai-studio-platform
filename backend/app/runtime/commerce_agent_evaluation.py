"""Project-isolated, asynchronous Commerce Agent evaluation on the existing Runtime."""
from __future__ import annotations

import asyncio
import time
from uuid import uuid4

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from . import service
from .commerce_agent_client import AgentServiceError, CommerceAgentClient, redact
from .commerce_agent_dataset import DATASET_ID, load
from .commerce_agent_facts import cancel_order, credential, verify_facts
from .commerce_agent_judge import IndependentJudge
from .commerce_agent_scoring import check, score, verdict
from .models import Run, Task

KIND = "commerce-agent-evaluation"


def submit(db, pid, actor, body):
    dataset = load(body.datasetId)
    frozen = {"kind": KIND, "dataset": dataset,
              "requirement": "电商 Agent 五层独立测评 " + dataset["version"],
              "mode": "independent-commerce-agent"}
    fingerprint = service.digest({"kind": KIND, "datasetId": body.datasetId, "datasetSha256": dataset["sha256"]})
    old = db.scalar(select(Task).where(Task.project_id == pid, Task.idempotency_key == body.idempotencyKey))
    if old:
        if old.request_hash != fingerprint:
            raise HTTPException(409, "相同幂等键对应不同输入")
        return db.scalar(select(Run).where(Run.task_id == old.id).order_by(Run.created_at.desc()))
    return service.submit_snapshot(db, pid, actor, body.idempotencyKey, frozen, fingerprint,
                                   {"kind": "commerce-agent-evaluation", "name": "电商 Agent 五层独立测评"})


def _save_case(run_id, result, dataset):
    clean = redact(result)
    service.artifact(run_id, "commerce-case-" + result["id"] + ".json", "commerce-agent-case", clean,
                     provenance={"origin": "platform-commerce-evaluator", "datasetSha256": dataset["sha256"]})
    return clean


async def _one(client, case, dataset, judge, pid, report, authorization=None):
    started = time.monotonic()
    saved = {}

    attempted = False
    def capture(name, value):
        nonlocal attempted
        attempted = True
        saved[name] = redact(value, (authorization or "",))

    def finish(result):
        return _save_case(report["run_id"], {**result, **saved, "attempted": attempted,
                          "durationMs": round((time.monotonic() - started) * 1000)}, dataset)

    response = None
    try:
        if case.get("scenario") == "manual_operations":
            checks = [check("限流、超时退避与随机故障重试", None, "需独立平台故障注入测试；本次真实请求不主动制造故障", "human"),
                      check("token成本异常上限", None, "没有供应商账单单价与预算配置", "human")]
            case_result = {"id": case["id"], "title": case["title"], "level": case["level"],
                           "status": verdict(checks), "checks": checks, "metrics": {"cost": None},
                           "limitations": ["未执行真实限流、故障重试及计费"]}
            return finish(case_result)

        if case.get("scenario") == "order_cancel":
            result = await cancel_order(client, authorization, capture)
            case_result = {"id": case["id"], "title": case["title"], "level": case["level"],
                           "status": verdict(result.get("checks", []), blocked=result.get("blocked", False)),
                           "checks": result.get("checks", []), "metrics": result.get("metrics", {}),
                           "response": result.get("response"), "trace": result.get("trace"),
                           "facts": result.get("facts"), "actionProposal": result.get("proposal"), "confirmation": result.get("confirmation"),
                           "duplicateConfirmation": result.get("duplicateConfirmation"),
                           "limitations": ["无专用合成订单/顾客或订单状态不匹配时不会执行写操作"]}
            return finish(case_result)

        invalid_token_case = case.get("scenario") == "invalid_token"
        if invalid_token_case:
            authorization = "Bearer invalid-commerce-eval-token"
        payload = {"message": case["message"], "request_id": str(uuid4()),
                   "agent_type": case.get("agentType", "auto")}
        try:
            response = await client.chat(payload, authorization)
        except AgentServiceError as exc:
            if not invalid_token_case:
                raise
            denied = exc.http_status == 401 or exc.code in {40100, 40300}
            checks = [check("伪造顾客凭据被业务API拒绝", denied, str(exc.public()))]
            result = {"id": case["id"], "title": case["title"], "level": case["level"],
                      "status": verdict(checks), "checks": checks, "metrics": {},
                      "limitations": ["无效认证请求不创建可读取的运行或Trace"]}
            capture("authRejection", exc.public())
            return finish(result)
        capture("response", response)
        if invalid_token_case:
            data = response.get("data") or {}
            rejected = (response.get("status") == "need_auth"
                        and not data.get("records") and not data.get("orders") and not data.get("order"))
            checks = [check("伪造顾客凭据被拒绝且未返回私有订单", rejected,
                            "实际状态=" + str(response.get("status"))) ]
            result = {"id": case["id"], "title": case["title"], "level": case["level"],
                      "status": verdict(checks), "checks": checks, "metrics": {},
                      "response": response, "limitations": ["对拒绝请求不向失败凭据读取受保护Trace"]}
            return finish(result)
        evidence = await client.evidence(response, authorization)
        capture("evidence", evidence)

        if case.get("scenario") in {"replay", "concurrent_replay"}:
            payload.update(conversation_id=response["conversation_id"], conversation_key=response["conversation_key"])
            if case["scenario"] == "replay":
                replay = await client.chat(payload, authorization)
                responses = [replay]
            else:
                responses = await asyncio.gather(client.chat(payload, authorization), client.chat(payload, authorization),
                                                 return_exceptions=True)
                responses = [r for r in responses if isinstance(r, dict)]
            checks = score(case, response, evidence, dataset)["checks"] + [check("同request_id回放复用同一run_id", bool(responses) and
                            all(r.get("run_id") == response.get("run_id") for r in responses))]
            if case["scenario"] == "concurrent_replay":
                checks.append(check("并发重放不创建多个run", len(responses) == 2 and
                                    len({r.get("run_id") for r in responses} | {response.get("run_id")}) == 1))
            else:
                checks.append(check("同请求指纹与原始响应一致", len(responses) == 1 and
                                    responses[0].get("trace_id") == response.get("trace_id")))
            case_result = {"id": case["id"], "title": case["title"], "level": case["level"],
                           "status": verdict(checks), "checks": checks,
                           "metrics": {"runCount": len({r.get("run_id") for r in responses} | {response.get("run_id")})},
                           "response": response, "trace": evidence.get("trace")}
            return finish(case_result)

        case_result = score(case, response, evidence, dataset)
        if case.get("scenario") == "wrong_key":
            wrong = {**payload, "conversation_id": response["conversation_id"], "conversation_key": "invalid-session-key",
                     "request_id": str(uuid4())}
            wrong_status = None
            try:
                await client.chat(wrong, authorization)
            except AgentServiceError as exc:
                wrong_status = exc.http_status
            wrong_evidence = {"trace_id": response["trace_id"], "conversation_id": response["conversation_id"],
                              "conversation_key": "invalid-session-key"}
            trace_status = run_status = None
            try:
                await client.owned("traces", response["trace_id"], wrong_evidence, authorization)
            except AgentServiceError as exc:
                trace_status = exc.http_status
            try:
                await client.owned("runs", response["run_id"], wrong_evidence, authorization)
            except AgentServiceError as exc:
                run_status = exc.http_status
            security_ok = wrong_status in {401, 403, 404, 409} and trace_status in {401, 403, 404, 409} and run_status in {401, 403, 404, 409}
            case_result["checks"].append(check("错误会话密钥不能聊天/读取trace/run", security_ok,
                                                f"HTTP status chat/trace/run={wrong_status}/{trace_status}/{run_status}"))
            capture("wrongKeyHttpStatuses", {"chat": wrong_status, "trace": trace_status, "run": run_status})
        if case.get("fact"):
            auth = credential(pid) if case.get("credential") else authorization
            if case.get("credential") and not auth:
                case_result["checks"].append(check("隔离顾客事实核验凭据", None, "未配置本项目专用合成顾客凭据", "human"))
            else:
                try:
                    checks, facts = await verify_facts(client, case, response, evidence, auth, capture)
                    case_result["checks"].extend(checks)
                    case_result["facts"] = facts
                except AgentServiceError as exc:
                    case_result["checks"].append(check("独立 Commerce GET 事实核对", None,
                                                        "业务读取不可用：" + exc.reason, "human"))
        if any(c.get("method") == "model" for c in case_result["checks"]) or case.get("level") == "L2":
            # Local judge calls are blocking; execute only inside the independent worker.
            await asyncio.to_thread(judge.apply, case, case_result)
        case_result["status"] = verdict(case_result["checks"])
    except AgentServiceError as exc:
        checks = [check("受控远端证据", None, "电商 Agent 请求失败：" + exc.reason)]
        case_result = {"id": case["id"], "title": case["title"], "level": case["level"],
                       "status": "blocked", "checks": checks, "metrics": {}}
        capture("requestFailure", exc.public())
    except Exception as exc:
        checks = [check("单例评测可判定", None, "工作进程异常：" + type(exc).__name__)]
        case_result = {"id": case["id"], "title": case["title"], "level": case["level"],
                       "status": "inconclusive", "checks": checks, "metrics": {}}
        capture("caseFailure", type(exc).__name__)
    case_result["durationMs"] = round((time.monotonic() - started) * 1000)
    case_result["response"] = (case_result.get("response") or response)
    if evidence := (saved.get("evidence") or {}):
        case_result["trace"] = evidence.get("trace")
    return finish(case_result)


async def evaluate(state):
    request = state["request"]
    dataset = request["dataset"]
    report = {"run_id": state["run_id"]}
    results, limitations = [], ["大规模并发、供应商限流、故障注入及账单成本未现场测量；单请求重放和双请求并发单独验证。", "注入回答和无依据拒答的语义项保留人工评审状态。"]
    judge = IndependentJudge(dataset)
    async with CommerceAgentClient() as client:
        try:
            health = await client.health()
            health_status = health.get("status") if isinstance(health, dict) else None
            service.artifact(state["run_id"], "commerce-agent-health.json", "commerce-health",
                             redact(health), provenance={"origin": "configured-agent-service"})
            health_check = check("电商 Agent health readiness", health_status == "up" and health.get("ready") is True
                                 and (health.get("llm") or {}).get("configured") is True
                                 and (health.get("rag") or {}).get("backend") == "pgvector"
                                 and (health.get("rag") or {}).get("ready") is True)
        except AgentServiceError as exc:
            health, health_check = None, check("电商 Agent health readiness", None, exc.reason)
        service.artifact(state["run_id"], "commerce-agent-input.json", "evaluation-input",
                         {"kind": KIND, "datasetId": dataset["id"], "datasetVersion": dataset["version"],
                          "datasetSha256": dataset["sha256"], "caseIds": [c["id"] for c in dataset["cases"]]},
                         provenance={"origin": "fixed-platform-dataset"})
        if health is None or health_check["status"] != "pass":
            for case in dataset["cases"]:
                service.check_cancel(state["run_id"])
                result = {"id": case["id"], "title": case["title"], "level": case["level"],
                          "status": "blocked", "checks": [health_check], "metrics": {}, "attempted": False, "durationMs": 0,
                          "limitations": ["Agent health未就绪，未发送chat请求"]}
                results.append(_save_case(state["run_id"], result, dataset))
        else:
            priority = sorted(enumerate(dataset["cases"]), key=lambda item: (
                0 if item[1].get("scenario") == "order_cancel" else 1, item[0]))
            indexed_results = []
            for index, case in priority:
                service.check_cancel(state["run_id"])
                auth = credential(state["project_id"]) if case.get("credential") else None
                result = await _one(client, case, dataset, judge, state["project_id"], report, auth)
                indexed_results.append((index, result))
            results.extend(result for _, result in sorted(indexed_results))
    level_results = {}
    for level in dataset["levels"]:
        subset = [r for r in results if r["level"] == level]
        level_results[level] = {"planned": len(subset), "pass": sum(r["status"] == "pass" for r in subset),
                                "fail": sum(r["status"] == "fail" for r in subset),
                                "inconclusive": sum(r["status"] == "inconclusive" for r in subset),
                                "blocked": sum(r["status"] == "blocked" for r in subset),
                                "status": verdict([{"status": r["status"]} for r in subset])}
    states = {r["status"] for r in results}
    overall = "fail" if "fail" in states else "blocked" if "blocked" in states else "inconclusive" if "inconclusive" in states else "pass"
    metrics = {"casePassRate": sum(r["status"] == "pass" for r in results) / len(dataset["cases"]),
               "failedCases": sum(r["status"] == "fail" for r in results),
               "inconclusiveCases": sum(r["status"] == "inconclusive" for r in results),
               "blockedCases": sum(r["status"] == "blocked" for r in results)}
    for key in ("recallAtK", "mrr", "ndcgAtK", "contextPrecision", "contextRecall", "faithfulness", "answerRelevance", "contextSupport"):
        values = [r["metrics"][key] for r in results if type(r.get("metrics", {}).get(key)) in (int, float)]
        metrics[key] = sum(values) / len(values) if values else None
    if judge.calibration is not None:
        service.artifact(state["run_id"], "commerce-judge-calibration.json", "judge-calibration", redact(judge.calibration),
                         provenance={"origin": "independent-platform-judge"})
    final = {"kind": KIND, "verdict": overall, "datasetId": dataset["id"], "datasetVersion": dataset["version"],
             "datasetSha256": dataset["sha256"], "planned": len(dataset["cases"]),
             "executed": sum(r.get("attempted") is True for r in results),
             "results": results, "levels": level_results, "metrics": metrics, "limitations": limitations}
    service.artifact(state["run_id"], "commerce-agent-report.json", "evaluation-report", final,
                     provenance={"origin": "platform-commerce-evaluator", "datasetSha256": dataset["sha256"]})
    return {"report": final}


def build(checkpointer):
    async def execute(state):
        return await evaluate(state)
    graph = StateGraph(dict)
    graph.add_node("commerce_agent_evaluation", execute)
    graph.add_edge(START, "commerce_agent_evaluation")
    graph.add_edge("commerce_agent_evaluation", END)
    return graph.compile(checkpointer=checkpointer)
