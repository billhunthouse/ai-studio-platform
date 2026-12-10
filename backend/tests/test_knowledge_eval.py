"""知识库评测集与矛盾检测（批次 6）。"""
from __future__ import annotations


def _fresh():
    from app.store import store
    for coll in ("kbEvalsets", "kbEvalQuestions", "kbEvalRuns", "kbConflicts", "kbChunks", "kbDocs", "tasks"):
        for item in list(store.all(coll)):
            store.delete(coll, item["id"])


def _seed_chunks(pid="ecommerce"):
    from app.store import store
    docs = [("DOC-A", "优惠券叠加规则.docx"), ("DOC-B", "活动规则说明.docx")]
    for doc_id, name in docs:
        store.put("kbDocs", doc_id, {"id": doc_id, "projectId": pid, "name": name, "kbId": "KB1"})
    chunks = [
        ("C1", "DOC-A", 0, "优惠券最多叠加 3 张，超出部分不可使用。"),
        ("C2", "DOC-B", 0, "优惠券最多叠加 3 张，超出部分不可使用。"),
        ("C3", "DOC-B", 1, "优惠券最多叠加 5 张，支持与店铺券同时使用。"),
        ("C4", "DOC-A", 1, "会员积分允许抵扣运费。"),
        ("C5", "DOC-B", 2, "会员积分禁止抵扣运费。"),
    ]
    for cid, doc_id, idx, content in chunks:
        store.put("kbChunks", cid, {"id": cid, "projectId": pid, "docId": doc_id, "kbId": "KB1",
                                    "index": idx, "content": content})


# ---------------- 评测集 ----------------

def test_evalset_crud_and_run(app_client, admin_headers) -> None:
    _fresh()
    _seed_chunks()
    created = app_client.post("/api/v1/knowledge/evalsets", headers=admin_headers, json={"name": "回归集", "kbId": "KB1"}).json()["data"]
    assert created["id"]
    q = app_client.post(f"/api/v1/knowledge/evalsets/{created['id']}/questions", headers=admin_headers,
                        json={"question": "优惠券最多叠加几张", "expectDoc": "活动规则说明.docx"}).json()["data"]
    assert q["expectDoc"]
    # 没有期望文档的题：不参与命中率分母
    app_client.post(f"/api/v1/knowledge/evalsets/{created['id']}/questions", headers=admin_headers,
                    json={"question": "积分能不能抵扣运费"})

    run = app_client.post(f"/api/v1/knowledge/evalsets/{created['id']}/run", headers=admin_headers).json()["data"]
    assert run["totalCount"] == 2
    assert run["scoredCount"] == 1, "只有填了期望文档的题计入分母"
    assert run["hitRate"] in (0.0, 1.0)
    assert len(run["details"]) == 2
    details = {d["question"]: d for d in run["details"]}
    assert details["积分能不能抵扣运费"]["hit"] is None  # 不参与统计

    runs = app_client.get(f"/api/v1/knowledge/evalsets/{created['id']}/runs", headers=admin_headers).json()["data"]
    assert len(runs) == 1


def test_evalset_import(app_client, admin_headers) -> None:
    _fresh()
    created = app_client.post("/api/v1/knowledge/evalsets", headers=admin_headers, json={"name": "导入集"}).json()["data"]
    resp = app_client.post(f"/api/v1/knowledge/evalsets/{created['id']}/import", headers=admin_headers,
                           json={"text": "优惠券怎么叠加 | 优惠券叠加规则.docx\n积分能抵运费吗\n\n"})
    data = resp.json()["data"]
    assert data["added"] == 2 and data["skipped"] == 0
    questions = app_client.get(f"/api/v1/knowledge/evalsets/{created['id']}/questions", headers=admin_headers).json()["data"]
    assert len(questions) == 2
    assert next(q for q in questions if q["question"] == "优惠券怎么叠加")["expectDoc"] == "优惠券叠加规则.docx"


def test_run_second_time_reports_delta(app_client, admin_headers) -> None:
    _fresh()
    _seed_chunks()
    created = app_client.post("/api/v1/knowledge/evalsets", headers=admin_headers, json={"name": "两次运行", "kbId": "KB1"}).json()["data"]
    app_client.post(f"/api/v1/knowledge/evalsets/{created['id']}/questions", headers=admin_headers,
                    json={"question": "优惠券最多叠加几张", "expectDoc": "优惠券叠加规则.docx"})
    first = app_client.post(f"/api/v1/knowledge/evalsets/{created['id']}/run", headers=admin_headers).json()["data"]
    second = app_client.post(f"/api/v1/knowledge/evalsets/{created['id']}/run", headers=admin_headers).json()["data"]
    assert first["hitDelta"] is None
    assert second["hitDelta"] is not None


# ---------------- 矛盾检测 ----------------

def test_contradiction_rules(app_client, admin_headers) -> None:
    _fresh()
    _seed_chunks()
    from app import kb_contradiction
    candidates = kb_contradiction.detect("ecommerce", "KB1")
    kinds = {c["kind"] for c in candidates}
    assert kb_contradiction.NUMERIC in kinds, "3 张 vs 5 张 应识别为数值冲突"
    assert kb_contradiction.OPPOSITE in kinds, "允许 vs 禁止 应识别为结论对立"


def test_detect_via_task_and_handle(app_client, admin_headers) -> None:
    _fresh()
    _seed_chunks()
    task = app_client.post("/api/v1/knowledge/contradictions/run", headers=admin_headers, json={"kbId": "KB1"}).json()["data"]
    assert task["id"]
    # 后台任务：等待完成
    for _ in range(30):
        current = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if current["status"] in ("已完成", "失败"):
            break
        import time
        time.sleep(0.2)
    conflicts = app_client.get("/api/v1/knowledge/contradictions", headers=admin_headers, params={"kbId": "KB1"}).json()["data"]
    assert conflicts, "检测应产出冲突项"
    target = conflicts[0]
    # 忽略一条
    handled = app_client.post(f"/api/v1/knowledge/contradictions/{target['id']}/handle", headers=admin_headers,
                              json={"action": "ignore"}).json()["data"]
    assert handled["status"] == "已忽略"
    assert handled["handledBy"]
    # 重新检测：已忽略的不再出现在待确认
    app_client.post("/api/v1/knowledge/contradictions/run", headers=admin_headers, json={"kbId": "KB1"})
    for _ in range(30):
        current = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        import time
        time.sleep(0.2)
        if current["status"] == "已完成":
            break
    pending = app_client.get("/api/v1/knowledge/contradictions", headers=admin_headers,
                             params={"kbId": "KB1", "status": "待确认"}).json()["data"]
    assert all(c["id"] != target["id"] for c in pending)


def test_opposite_detected_across_chunk_order(app_client, admin_headers) -> None:
    """回归：反义表述分处两段且索引顺序不定时也要检出（曾因 i>=j 判断漏检）。"""
    _fresh()
    _seed_chunks()
    from app import kb_contradiction
    candidates = kb_contradiction.detect("ecommerce", "KB1")
    opposite = [c for c in candidates if c["kind"] == kb_contradiction.OPPOSITE]
    assert opposite, "允许/禁止 类表述应检出"
    # 文档名取 filename 字段（name 可能为空）
    assert opposite[0]["left"]["doc"], "冲突项应带文档名"


def test_topic_overlap_not_fulltext_similarity(app_client, admin_headers) -> None:
    """回归：同一主题但用词差异大（全文相似度很低）也应判为对立，不能只用相似度卡阈值。"""
    from app.store import store
    _fresh()
    store.put("kbDocs", "DA", {"id": "DA", "projectId": "ecommerce", "filename": "A.md", "kbId": "KBX"})
    store.put("kbDocs", "DB", {"id": "DB", "projectId": "ecommerce", "filename": "B.md", "kbId": "KBX"})
    store.put("kbChunks", "X1", {"id": "X1", "projectId": "ecommerce", "docId": "DA", "kbId": "KBX",
                                 "index": 1, "content": "同一订单最多叠加 2 张优惠券，超出部分按金额从高到低截断，不可同时使用。"})
    store.put("kbChunks", "X2", {"id": "X2", "projectId": "ecommerce", "docId": "DB", "kbId": "KBX",
                                 "index": 1, "content": "平台券与店铺券可以叠加，同类优惠券不可叠加，过期不可使用。"})
    from app import kb_contradiction
    candidates = kb_contradiction.detect("ecommerce", "KBX")
    assert any(c["kind"] == kb_contradiction.OPPOSITE for c in candidates)


def test_kb_list_counts_are_real(app_client, admin_headers) -> None:
    """回归：知识库列表的文档数/切片数必须按真实数据统计，不能用存量字段（曾显示 846 实际 4）。"""
    from app.store import store
    for coll in ("kbs", "kbDocs", "kbChunks"):
        for item in list(store.all(coll)):
            store.delete(coll, item["id"])
    store.put("kbs", "KBX", {"id": "KBX", "projectId": "ecommerce", "name": "假统计库",
                             "docs": 99, "chunks": 888, "embedding": "bge-m3", "status": "已完成"})
    store.put("kbDocs", "DX", {"id": "DX", "projectId": "ecommerce", "kbId": "KBX", "filename": "a.md"})
    for i in range(3):
        store.put("kbChunks", f"CX{i}", {"id": f"CX{i}", "projectId": "ecommerce", "kbId": "KBX",
                                         "docId": "DX", "index": i, "content": f"片段{i}"})
    rows = app_client.get("/api/v1/knowledge", headers=admin_headers).json()["data"]
    kb = next(r for r in rows if r["id"] == "KBX")
    assert kb["docs"] == 1, "文档数应为真实值"
    assert kb["chunks"] == 3, "切片数应为真实值"
