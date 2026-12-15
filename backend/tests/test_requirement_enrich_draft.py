"""一键补全需求：先关联业务知识库生成可编辑草稿，确认后才写回 PRD。"""
import json
from uuid import uuid4

from sqlalchemy import text


def test_enrich_draft_uses_project_knowledge_and_waits_for_confirm(app_client, admin_headers, monkeypatch):
    from app import requirement_enrich
    from app.db import SessionLocal
    from app.store import store

    suffix = uuid4().hex[:8]
    requirement = app_client.post("/api/v1/requirements", headers=admin_headers, json={
        "title": f"订单支付补全需求-{suffix}",
        "priority": "P1",
        "description": "订单支付成功后需要同步订单状态，重复回调不得重复记账。",
        "owner": "张伟",
    })
    assert requirement.status_code == 200, requirement.text
    rid = requirement.json()["data"]["id"]
    kb_id = f"KB-ENRICH-{suffix}"
    doc_id = f"DOC-ENRICH-{suffix}"
    chunk_id = f"CH-ENRICH-{suffix}"
    store.put("kbs", kb_id, {"id": kb_id, "projectId": "ecommerce", "name": "订单业务知识库"})
    store.put("kbDocs", doc_id, {
        "id": doc_id, "projectId": "ecommerce", "kbId": kb_id, "filename": "订单支付规则.md",
    })
    store.put("kbChunks", chunk_id, {
        "id": chunk_id, "projectId": "ecommerce", "kbId": kb_id, "docId": doc_id,
        "index": 1, "content": "订单支付成功后必须更新为已支付，重复回调不得重复记账。",
    })
    try:
        with SessionLocal() as db:
            db.execute(text(
                "INSERT INTO requirement_prd (requirement_id, project_id, doc) "
                "VALUES (:rid, 'ecommerce', CAST(:doc AS jsonb)) "
                "ON CONFLICT (requirement_id) DO UPDATE SET doc = CAST(:doc AS jsonb)"
            ), {"rid": rid, "doc": json.dumps({"sections": {
                "businessRules": [{"text": "原有规则"}], "acceptance": [],
            }}, ensure_ascii=False)})
            db.commit()

        captured = {}

        def fake_chat(system, user):
            captured["system"] = system
            captured["user"] = user
            return {
                "businessRules": [{"text": "支付成功后订单状态必须更新为已支付"}],
                "acceptance": [{
                    "given": "订单待支付", "when": "支付回调成功",
                    "then": ["订单状态为已支付", "记账一次"],
                }],
            }

        monkeypatch.setattr(requirement_enrich, "chat_json", fake_chat)
        draft_response = app_client.post(
            "/api/v1/requirements/enrich/draft", headers=admin_headers, json={"requirementId": rid},
        )
        assert draft_response.status_code == 200, draft_response.text
        draft = draft_response.json()["data"]
        assert draft["knowledgeUsed"] is True
        assert draft["knowledge"][0]["kbName"] == "订单业务知识库"
        assert draft["knowledge"][0]["doc"] == "订单支付规则.md"
        assert "重复回调不得重复记账" in captured["user"]
        assert "订单支付规则" not in draft["businessRules"][0]["text"]  # 草稿仍是待确认的生成内容

        with SessionLocal() as db:
            stored = db.execute(
                text("SELECT doc FROM requirement_prd WHERE requirement_id = :rid"), {"rid": rid},
            ).scalar()
        assert stored["sections"]["businessRules"] == [{"text": "原有规则"}]

        edited_rules = [{"text": "支付成功后订单状态必须更新为已支付（人工修订）"}]
        edited_acceptance = [{
            "given": "待支付订单", "when": "支付回调成功",
            "then": ["订单状态为已支付"], "text": "Given 待支付订单 When 支付回调成功 Then 订单状态为已支付",
        }]
        apply_response = app_client.post(
            "/api/v1/requirements/enrich/apply", headers=admin_headers,
            json={"requirementId": rid, "businessRules": edited_rules, "acceptance": edited_acceptance},
        )
        assert apply_response.status_code == 200, apply_response.text
        applied = apply_response.json()["data"]
        assert applied["status"] == "ok" and applied["businessRules"] == 1 and applied["acceptance"] == 1

        with SessionLocal() as db:
            updated = db.execute(
                text("SELECT doc FROM requirement_prd WHERE requirement_id = :rid"), {"rid": rid},
            ).scalar()
        assert updated["sections"]["businessRules"] == edited_rules
        assert updated["sections"]["acceptance"][0]["given"] == "待支付订单"
        assert updated["sections"]["acceptance"][0]["then"] == ["订单状态为已支付"]
    finally:
        for collection, key in (("kbChunks", chunk_id), ("kbDocs", doc_id), ("kbs", kb_id)):
            store.delete(collection, key)
        with SessionLocal() as db:
            db.execute(text("DELETE FROM requirement_prd WHERE requirement_id = :rid"), {"rid": rid})
            db.execute(text("DELETE FROM requirements WHERE id = :rid"), {"rid": rid})
            db.commit()
