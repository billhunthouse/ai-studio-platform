"""义务定向生成（obligationType=money_precision）验收：读接口一致性 / 写接口边界 / 不支持类型报错。"""
from __future__ import annotations


def _seed(pid: str = "ecommerce") -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceRelation, TraceTable
    import uuid

    with SessionLocal() as db:
        db.merge(TraceApi(
            id="api:GET:/api/mob/orders", project_id=pid, method="GET", path="/api/mob/orders",
            summary="分页查询订单", service="mob-svc", auth_requirement="login", status="active",
            source="CODE_SCAN",
            request_schema={"params": [{"name": "pageNum", "in": "query"}]},
            response_schema={"shape": "page", "fields": [{"name": "id"}, {"name": "totalAmount"}]},
        ))
        db.merge(TraceApi(
            id="api:POST:/api/mob/refunds", project_id=pid, method="POST", path="/api/mob/refunds",
            summary="申请退款", service="mob-svc", auth_requirement="login", status="active",
            source="CODE_SCAN",
            request_schema={"bodyFields": [{"name": "orderId", "required": True},
                                           {"name": "refundAmount", "required": True}]},
            response_schema={"shape": "object", "fields": [{"name": "id"}]},
        ))
        db.merge(TraceApi(
            id="api:GET:/api/mob/profile", project_id=pid, method="GET", path="/api/mob/profile",
            summary="个人资料", service="mob-svc", auth_requirement="login", status="active",
            source="CODE_SCAN", response_schema={"shape": "object", "fields": [{"name": "nickname"}]},
        ))
        db.merge(TraceTable(
            id="table:mob:commerce:orders", project_id=pid, database_name="mob",
            schema_name="commerce", name="orders", service="mob-svc", status="active",
            columns=[{"name": "id"}, {"name": "total_amount"}],
        ))
        db.merge(TraceTable(
            id="table:mob:commerce:refunds", project_id=pid, database_name="mob",
            schema_name="commerce", name="refunds", service="mob-svc", status="active",
            columns=[{"name": "id"}, {"name": "refund_amount"}],
        ))
        for src, dst in (("api:GET:/api/mob/orders", "table:mob:commerce:orders"),
                         ("api:POST:/api/mob/refunds", "table:mob:commerce:refunds")):
            db.merge(TraceRelation(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, src + dst)), project_id=pid,
                src_type="api", src_id=src, rel_type="READS_WRITES",
                dst_type="table", dst_id=dst,
                source="CODE_SCAN", confidence=90, status="confirmed", note=""))
        db.commit()


def _gen(app_client, admin_headers, payload: dict):
    return app_client.post("/api/v1/api-defs/generate-cases", headers=admin_headers,
                           json={"run": False, **payload})


def test_money_obligation_read_api(app_client, admin_headers) -> None:
    _seed()
    r = _gen(app_client, admin_headers,
             {"apiId": "api:GET:/api/mob/orders", "obligationType": "money_precision"})
    assert r.status_code == 200, r.text
    cases = r.json()["data"]["cases"]
    assert len(cases) == 1
    assert "金额精度一致" in cases[0]["title"] and cases[0]["priority"] == "P0"

    # 响应是裁剪投影，完整字段从 store 读
    from app.store import store
    c = store.get("testCases", cases[0]["id"])
    assert c["verifyDb"]["mode"] == "consistency"
    assert "totalAmount" in c["verifyDb"]["fields"]
    assert "{{" in c["dbCheck"]  # 按本次响应记录回查，不拿固定样本
    assert c["source"] == "义务定向生成" and c["obligationType"] == "money_precision"
    assert c["script"]  # 独立 pytest 脚本同步产出
    store.delete("testCases", c["id"])


def test_money_obligation_write_api(app_client, admin_headers) -> None:
    _seed()
    r = _gen(app_client, admin_headers,
             {"apiId": "api:POST:/api/mob/refunds", "obligationType": "money_precision"})
    assert r.status_code == 200, r.text
    cases = r.json()["data"]["cases"]
    assert len(cases) == 1
    assert "金额边界" in cases[0]["title"] and "refundAmount" in cases[0]["title"]

    from app.store import store
    c = store.get("testCases", cases[0]["id"])
    assert c["verifyDb"]["mode"] == "landing" and "refund_amount" in c["dbCheck"]
    assert c["needsTestData"] is True  # 其余必填字段人工补，不臆造
    store.delete("testCases", c["id"])


def test_obligation_type_validation(app_client, admin_headers) -> None:
    _seed()
    # 不支持的义务类型 → 400（db_landing 等义务由全量生成承载，定向只做三类）
    r = _gen(app_client, admin_headers,
             {"apiId": "api:GET:/api/mob/orders", "obligationType": "db_landing"})
    assert r.status_code == 400
    # 无资金字段的接口 → 404（不臆造）
    r2 = _gen(app_client, admin_headers,
              {"apiId": "api:GET:/api/mob/profile", "obligationType": "money_precision"})
    assert r2.status_code == 404


def test_page_boundary_gen(app_client, admin_headers) -> None:
    _seed()
    r = _gen(app_client, admin_headers,
             {"apiId": "api:GET:/api/mob/orders", "obligationType": "page_boundary"})
    assert r.status_code == 200, r.text
    cases = r.json()["data"]["cases"]
    assert len(cases) == 3  # 首页最小页 / 超页空页 / 大页上限
    from app.store import store
    queries = set()
    for c in cases:
        doc = store.get("testCases", c["id"])
        assert doc["requestQuery"], "分页用例必须带显式 query"
        assert "pageNum=" in doc["requestQuery"]  # 用契约真实参数名，不是猜的 page=
        assert doc["obligationType"] == "page_boundary"
        assert doc["script"] and doc["requestQuery"] in doc["script"]  # 脚本同步携带 query
        queries.add(doc["requestQuery"])
        store.delete("testCases", c["id"])
    assert any("999999" in q for q in queries) and any(q.endswith("=1") or "&pageSize=1" in q for q in queries)


def test_no_side_effect_gen(app_client, admin_headers) -> None:
    _seed()
    # 有必填字段：缺必填负向 + 行数不变
    r = _gen(app_client, admin_headers,
             {"apiId": "api:POST:/api/mob/refunds", "obligationType": "no_side_effect"})
    assert r.status_code == 200, r.text
    cases = r.json()["data"]["cases"]
    assert len(cases) == 1
    from app.store import store
    c = store.get("testCases", cases[0]["id"])
    assert "缺少必填" in c["title"] and "orderId" in c["title"]
    assert c["verifyDb"]["mode"] == "no_side_effect" and "COUNT" in c["dbCheck"].upper()
    assert c["assertions"][0]["type"] == "被拒绝"
    store.delete("testCases", c["id"])

    # 无必填字段的 POST：空提交+无令牌负向
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceRelation
    import uuid
    with SessionLocal() as db:
        db.merge(TraceApi(
            id="api:POST:/api/mob/ping", project_id="ecommerce", method="POST", path="/api/mob/ping",
            summary="心跳上报", service="mob-svc", auth_requirement="login", status="active",
            source="CODE_SCAN", request_schema={"bodyFields": []}))
        db.merge(TraceRelation(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, "ping-orders")), project_id="ecommerce",
            src_type="api", src_id="api:POST:/api/mob/ping", rel_type="READS_WRITES",
            dst_type="table", dst_id="table:mob:commerce:orders",
            source="CODE_SCAN", confidence=90, status="confirmed", note=""))
        db.commit()
    r2 = _gen(app_client, admin_headers,
              {"apiId": "api:POST:/api/mob/ping", "obligationType": "no_side_effect"})
    assert r2.status_code == 200, r2.text
    c2s = r2.json()["data"]["cases"]
    assert len(c2s) == 1 and "空提交且无令牌" in c2s[0]["title"]
    store.delete("testCases", c2s[0]["id"])

    # GET 接口不支持无副作用义务 → 404（诚实拒绝）
    r3 = _gen(app_client, admin_headers,
              {"apiId": "api:GET:/api/mob/orders", "obligationType": "no_side_effect"})
    assert r3.status_code == 404
