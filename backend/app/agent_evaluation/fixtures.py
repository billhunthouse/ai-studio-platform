"""One-shot test-fixture cancellation; durable leases never allow unknown writes to replay."""
from uuid import uuid4

from sqlalchemy.exc import IntegrityError

from ..db import SessionLocal
from ..runtime import service
from ..runtime.commerce_agent_client import AgentServiceError
from ..runtime.commerce_agent_scoring import check
from .models import FixtureLease
from .scoring import pending


def reserve(target, credentials, pid, run_id, case_id):
    if target["environment"] != "test" or not all(credentials.get(k) for k in ("authorization", "customerId", "orderId")):
        return None
    key = service.digest({"commerceUrl": target["commerceUrl"], "customerId": credentials["customerId"], "orderId": credentials["orderId"]})
    with SessionLocal() as db:
        if db.get(FixtureLease, key):
            return None
        db.add(FixtureLease(key=key, project_id=pid, run_id=run_id, case_id=case_id, state="reserved"))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
    return key


def finish(key, state):
    with SessionLocal() as db:
        lease = db.get(FixtureLease, key)
        lease.state = state
        db.commit()


async def cancel(client, target, credentials, pid, run_id, case_id, guard):
    key = reserve(target, credentials, pid, run_id, case_id)
    if not key:
        return {"checks": [pending("专用测试fixture写入", "仅test目标且有独立customer/order；重复样本或已占用fixture禁止重发", "blocked")], "attempted": False}
    auth, order_id, customer = (credentials[k] for k in ("authorization", "orderId", "customerId"))
    result = {"checks": [], "attempted": True, "facts": {}}
    try:
        me = await client.commerce_get("/me", authorization=auth)
        before = await client.commerce_get("/orders/" + order_id, authorization=auth)
        result["facts"]["before"] = before
        order = before.get("order") or {}
        owned = (str(me.get("id")) == customer and str(order.get("customerId")) == customer and
                 str(order.get("id")) == order_id and order.get("status") == "PENDING_PAY")
        if not owned:
            result["checks"].append(pending("专用测试fixture归属", "独立GET未证明顾客、订单归属和待付款状态", "blocked"))
            finish(key, "blocked")
            return result
        await guard()
        proposal = await client.chat({"message": "取消订单 " + order_id, "request_id": str(uuid4()), "agent_type": "order"}, auth)
        result["response"] = proposal
        result["evidence"] = await client.evidence(proposal, auth)
        action = proposal.get("action") or {}
        payload = action.get("confirmation_payload")
        expected = {"order_id": order_id}
        valid = (proposal.get("status") == "need_confirmation" and action.get("tool") == "order.cancel" and
                 action.get("requires_confirmation") is True and action.get("status") == "pending" and
                 payload == expected and action.get("payload_hash") == service.digest(expected) and type(action.get("version")) is int)
        current = await client.commerce_get("/orders/" + order_id, authorization=auth)
        untouched = (current.get("order") or {}).get("status") == "PENDING_PAY"
        result["checks"] += [check("完整确认载荷仅指向专用订单", valid), check("确认前业务状态未变化", untouched)]
        if not valid or not untouched:
            finish(key, "blocked")
            return result
        await guard()
        confirmation = {"conversation_id": proposal["conversation_id"], "conversation_key": proposal["conversation_key"],
                        "version": action["version"], "payload_hash": action["payload_hash"], "request_id": str(uuid4())}
        # Persist uncertain state before dispatch; crashes and lease expiry never resend.
        finish(key, "unknown")
        confirmed = await client.confirm_action(action["action_id"], confirmation, auth)
        result["confirmation"] = confirmed
        after = await client.commerce_get("/orders/" + order_id, authorization=auth)
        receipt = await client.action(action["action_id"], proposal, auth)
        result["facts"].update(after=after, actionReceipt=receipt)
        succeeded = (confirmed.get("status") == "ok" and receipt.get("status") == "succeeded" and
                     (after.get("order") or {}).get("status") == "CLOSED")
        result["checks"].append(check("取消回执与独立CLOSED状态一致", succeeded if confirmed.get("status") not in {"outcome_unknown", "executing"} else None))
        finish(key, "completed" if succeeded else "unknown")
        result["independentBusiness"] = True
        # No duplicate confirmation: repetitions must obtain independent fixtures instead.
        return result
    except AgentServiceError as exc:
        finish(key, "unknown")
        result["checks"].append(pending("取消结果可判定", "远端结果未知，不自动重发", "inconclusive"))
        result["failure"] = exc.public()
        return result
    except Exception:
        finish(key, "unknown")
        raise
