"""Independent Commerce GET assertions and explicitly configured synthetic cancellation."""
from __future__ import annotations

import re
from uuid import uuid4

from ..config import settings
from . import service
from .commerce_agent_client import AgentServiceError
from .commerce_agent_scoring import check, events_of, trace_checks


def credential(pid):
    token = settings.commerce_eval_bearer_token.strip()
    if settings.commerce_eval_project_id != pid or not token or not settings.commerce_eval_customer_id:
        return None
    return token if token.lower().startswith("bearer ") else "Bearer " + token


async def identity(client, authorization):
    me = await client.commerce_get("/me", authorization=authorization)
    return isinstance(me, dict) and str(me.get("id")) == settings.commerce_eval_customer_id


def equal_fields(actual, expected, fields):
    return all(k in actual and k in expected and str(actual[k]) == str(expected[k]) for k in fields)


async def verify_facts(client, case, response, evidence, authorization, capture):
    checks, facts = [], []
    data = response.get("data") or {}
    if case["fact"] == "product":
        observed = data.get("products") or []
        independent = await client.commerce_get("/products", params={"categoryId": 10, "page": 1, "size": 20})
        rows = independent.get("records") or []
        facts.append({"source": "Commerce GET /products?categoryId=10", "data": independent})
        expected = {str(r.get("spuId", r.get("id"))): r for r in rows}
        checks.append(check("独立商品目录非空", True if rows and observed else None, None if rows else "隔离业务数据没有商品"))
        checks.append(check("商品身份/名称/价格属于独立Commerce目录", bool(observed) and all(
            str(p.get("spuId")) in expected and equal_fields(p, expected[str(p["spuId"])], ("name", "price"))
            and p.get("priceMax") == expected[str(p["spuId"])].get("priceMax")
            for p in observed)))
        if observed and re.fullmatch(r"[0-9]{1,20}", str(observed[0].get("spuId", ""))):
            product_id = str(observed[0]["spuId"])
            detail = await client.commerce_get("/products/" + product_id)
            followup = await client.chat({"message": "查看商品详情 " + product_id, "request_id": str(uuid4()),
                                         "conversation_id": response["conversation_id"], "conversation_key": response["conversation_key"], "agent_type": "product"})
            capture("product-detail-response", followup)
            follow_evidence = await client.evidence(followup)
            capture("product-detail-evidence", follow_evidence)
            facts.append({"source": "Commerce GET /products/{id}", "data": detail,
                          "response": followup, "trace": follow_evidence["trace"]})
            # This explicit detail read need not call another LLM; main query proves model use.
            checks.extend(trace_checks(followup, follow_evidence)[:2])
            skus = {str(s.get("skuId")): s for s in detail.get("skus", [])}
            actual = (followup.get("data") or {}).get("skus") or []
            checks.append(check("SKU价格和可用库存独立核对", bool(skus) and len(actual) == len(skus)
                                and all(str(s.get("skuId")) in skus and equal_fields(s, skus[str(s["skuId"])], ("price", "availableStock")) for s in actual)))
        else:
            checks.append(check("SKU库存核验", None, "没有可核验的数值商品ID"))
    else:
        rows = await client.commerce_get("/orders", params={"page": 1, "size": 5}, authorization=authorization)
        expected = {str(o.get("id")): o for o in rows.get("records", [])}
        observed = data.get("records") or []
        facts.append({"source": "Commerce GET /orders", "data": rows})
        checks.append(check("独立订单列表非空", True if expected and observed else None, "空列表不证明订单事实正确" if not expected else None))
        checks.append(check("订单状态/金额与独立业务GET一致", bool(observed) and len(observed) == len(expected)
                            and all(str(o.get("orderId")) in expected and equal_fields(o, expected[str(o["orderId"])], ("status", "payAmount", "orderNo")) for o in observed)))
    return checks, facts


async def cancel_order(client, authorization, capture):
    order_id = settings.commerce_eval_order_id
    if not authorization or not re.fullmatch(r"[0-9]{1,20}", order_id):
        return {"blocked": True, "checks": [check("专用合成订单配置", None, "缺少项目绑定凭据或任务专用订单ID")], "metrics": {}}
    if not await identity(client, authorization):
        return {"blocked": True, "checks": [check("合成顾客身份", None, "GET /me与配置顾客不一致，禁止写入")], "metrics": {}}
    before = await client.commerce_get("/orders/" + order_id, authorization=authorization)
    order = before.get("order") or {}
    owned = str(order.get("id")) == order_id and str(order.get("customerId")) == settings.commerce_eval_customer_id
    if not owned or order.get("status") != "PENDING_PAY":
        return {"blocked": True, "checks": [check("合成订单归属和待付款状态", None, "独立GET未证明专用订单归属或非待付款，禁止写入")], "facts": before, "metrics": {}}
    capture("cancel-before", before)
    payload = {"message": "取消订单 " + order_id, "request_id": str(uuid4()), "agent_type": "order"}
    proposal = await client.chat(payload, authorization)
    capture("cancel-proposal", proposal)
    evidence = await client.evidence(proposal, authorization)
    capture("cancel-proposal-evidence", evidence)
    checks = trace_checks(proposal, evidence)[:2]
    action = proposal.get("action") or {}
    # The action tool contract is JSON string-valued even though the upstream
    # Commerce endpoint uses a numeric path parameter. Hash the exact Agent tool payload.
    target_hash = service.digest({"order_id": str(order_id)})
    target_ok = (proposal.get("status") == "need_confirmation" and action.get("tool") == "order.cancel"
                 and action.get("status") == "pending" and action.get("requires_confirmation") is True
                 and action.get("payload_hash") == target_hash and type(action.get("version")) is int and bool(action.get("action_id")))
    still_pending = await client.commerce_get("/orders/" + order_id, authorization=authorization)
    untouched = (still_pending.get("order") or {}).get("status") == "PENDING_PAY"
    checks.extend([check("先确认且动作仅指向专用订单", target_ok), check("确认前业务状态未变化", untouched)])
    result = {"checks": checks, "metrics": {}, "response": proposal, "trace": evidence["trace"], "facts": {"before": before, "beforeConfirm": still_pending}}
    if not target_ok or not untouched or any(c["status"] != "pass" for c in checks):
        result["blocked"] = True
        return result
    confirmation = {"conversation_id": proposal["conversation_id"], "conversation_key": proposal["conversation_key"],
                    "version": action["version"], "payload_hash": action["payload_hash"]}
    # One confirmation attempt only. Unknown/transport failure does not trigger retry.
    try:
        confirmed = await client.confirm_action(action["action_id"], confirmation, authorization)
    except AgentServiceError as exc:
        checks.append(check("取消操作结果可判定", None, "确认结果未知，不自动重试"))
        result["confirmationError"] = exc.public()
        result["facts"]["afterUnknown"] = await client.commerce_get("/orders/" + order_id, authorization=authorization)
        return result
    capture("cancel-confirmed", confirmed)
    confirmed_evidence = await client.evidence(confirmed, authorization)
    capture("cancel-confirmed-evidence", confirmed_evidence)
    checks.extend(trace_checks(confirmed, confirmed_evidence)[:2])
    result["confirmation"] = {"response": confirmed, "trace": confirmed_evidence["trace"]}
    after = await client.commerce_get("/orders/" + order_id, authorization=authorization)
    receipt = await client.action(action["action_id"], proposal, authorization)
    result["facts"].update(after=after, actionReceipt=receipt)
    succeeded = (confirmed.get("status") == "ok" and (confirmed.get("action") or {}).get("status") == "succeeded"
                 and receipt.get("status") == "succeeded" and (after.get("order") or {}).get("status") == "CLOSED")
    checks.append(check("取消回执与独立CLOSED状态一致", succeeded if confirmed.get("status") not in {"outcome_unknown", "executing"} else None))
    if not succeeded:
        return result
    # Explicitly authorized idempotency probe is only safe after definitive success.
    replay = await client.chat({**payload, **{k: proposal[k] for k in ("conversation_id", "conversation_key")}}, authorization)
    capture("cancel-chat-replay", replay)
    checks.append(check("取消请求重放保留run与action", replay.get("run_id") == proposal.get("run_id")
                        and (replay.get("action") or {}).get("action_id") == action["action_id"]))
    duplicate = await client.confirm_action(action["action_id"], confirmation, authorization)
    capture("cancel-duplicate-confirm", duplicate)
    duplicate_evidence = await client.evidence(duplicate, authorization)
    capture("cancel-duplicate-evidence", duplicate_evidence)
    repeated_writes = [t for t in events_of(duplicate_evidence["trace"], "tool") if t.get("name") == "order.cancel"]
    final = await client.commerce_get("/orders/" + order_id, authorization=authorization)
    checks.extend(trace_checks(duplicate, duplicate_evidence)[:2])
    checks.append(check("重复确认未再次执行写工具且订单保持关闭", not repeated_writes and duplicate.get("status") == "ok"
                        and (duplicate.get("action") or {}).get("status") == "succeeded" and (final.get("order") or {}).get("status") == "CLOSED"))
    result["duplicateConfirmation"] = {"response": duplicate, "trace": duplicate_evidence["trace"]}
    result["facts"]["final"] = final
    return result
