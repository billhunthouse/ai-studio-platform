"""测试义务引擎（GET /trace/obligations）验收：推导规则 + 覆盖判定 + 汇总统计。"""
from __future__ import annotations


def _seed(pid: str = "ecommerce") -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceRelation, TraceTable
    import uuid

    with SessionLocal() as db:
        db.merge(TraceApi(
            id="api:POST:/api/ob/orders", project_id=pid, method="POST", path="/api/ob/orders",
            summary="创建订单", service="ob-svc", auth_requirement="login", status="active",
            source="CODE_SCAN",
            request_schema={"bodyFields": [{"name": "skuId", "required": True}]},
            response_schema={"shape": "object", "fields": [{"name": "id"}, {"name": "totalAmount"}]},
        ))
        db.merge(TraceApi(
            id="api:GET:/api/ob/orders", project_id=pid, method="GET", path="/api/ob/orders",
            summary="分页查询订单", service="ob-svc", auth_requirement="login", status="active",
            source="CODE_SCAN",
            request_schema={"params": [{"name": "pageNum", "in": "query"},
                                       {"name": "pageSize", "in": "query"}]},
            response_schema={"shape": "page", "fields": [{"name": "id"}]},
        ))
        db.merge(TraceTable(
            id="table:ob:commerce:orders", project_id=pid, database_name="ob",
            schema_name="commerce", name="orders", service="ob-svc", status="active",
            columns=[{"name": "id"}, {"name": "total_amount"}, {"name": "status"}],
        ))
        for src in ("api:POST:/api/ob/orders", "api:GET:/api/ob/orders"):
            db.merge(TraceRelation(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, src)), project_id=pid,
                src_type="api", src_id=src, rel_type="READS_WRITES",
                dst_type="table", dst_id="table:ob:commerce:orders",
                source="CODE_SCAN", confidence=90, status="confirmed", note=""))
        db.commit()


def _cleanup_cases(pid: str = "ecommerce") -> None:
    from app.store import store
    for c in store.all("testCases", pid):
        if str(c.get("relatedApi") or "").endswith("/api/ob/orders"):
            store.delete("testCases", c["id"])


def test_obligations_derive_and_coverage(app_client, admin_headers) -> None:
    pid = "ecommerce"
    _seed(pid)
    _cleanup_cases(pid)

    data = app_client.get("/api/v1/trace/obligations", headers=admin_headers).json()["data"]
    items = {i["path"]: i for i in data["items"] if i["path"].startswith("/api/ob/")}
    assert set(items) == {"/api/ob/orders"}
    # 同 path 的 POST/GET 是两个条目
    post_item = next(i for i in data["items"] if i["method"] == "POST" and i["path"] == "/api/ob/orders")
    get_item = next(i for i in data["items"] if i["method"] == "GET" and i["path"] == "/api/ob/orders")

    post_types = {o["type"] for o in post_item["obligations"]}
    # 写接口：结构 + 鉴权 + 落库 + 金额（totalAmount/total_amount）+ 负向无副作用（必填 skuId）
    assert {"structure", "auth_reject", "db_landing", "money_precision", "no_side_effect"} <= post_types
    get_types = {o["type"] for o in get_item["obligations"]}
    # 读接口：结构 + 鉴权 + 读取一致 + 分页边界；无落库义务
    assert {"structure", "auth_reject", "db_consistency", "page_boundary"} <= get_types
    assert "db_landing" not in get_types

    # 无用例时全部 gap
    assert all(o["status"] == "gap" for o in post_item["obligations"])

    # 造一条覆盖证据的用例：鉴权（401）+ 结构（JSONPath）+ 落库（landing）
    from app.store import store
    store.put("testCases", "TC-OB-1", {
        "id": "TC-OB-1", "projectId": pid, "title": "创建订单-正常", "relatedApi": "POST /api/ob/orders",
        "caseType": "api", "status": "通过",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"},
                       {"type": "JSONPath", "expression": "$.code", "expected": "0"}],
        "dbCheck": "SELECT * FROM commerce.orders WHERE sku_id = {{body.skuId}} LIMIT 5",
        "verifyDb": {"mode": "landing"},
    })
    store.put("testCases", "TC-OB-2", {
        "id": "TC-OB-2", "projectId": pid, "title": "创建订单-未携带令牌", "relatedApi": "POST /api/ob/orders",
        "caseType": "api", "status": "通过",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "401"}],
    })
    store.put("testCases", "TC-OB-3", {
        "id": "TC-OB-3", "projectId": pid, "title": "分页查询订单-正常", "relatedApi": "GET /api/ob/orders",
        "caseType": "api", "status": "通过",
        "assertions": [{"type": "JSONPath", "expression": "$.code", "expected": "0"}],
        "dbCheck": "SELECT * FROM commerce.orders WHERE 1=1 {{soft_delete}} LIMIT {{query.size}}",
        "verifyDb": {"mode": "list_page", "key": "id"},
    })

    data2 = app_client.get("/api/v1/trace/obligations", headers=admin_headers).json()["data"]
    post2 = next(i for i in data2["items"] if i["method"] == "POST" and i["path"] == "/api/ob/orders")
    st = {o["type"]: o["status"] for o in post2["obligations"]}
    assert st["structure"] == "covered" and st["auth_reject"] == "covered" and st["db_landing"] == "covered"
    # 金额/无副作用义务仍缺口（用例没有对应证据）
    assert st["money_precision"] == "gap" and st["no_side_effect"] == "gap"
    # coveredBy 指向具体用例
    cov = {o["type"]: o["coveredBy"] for o in post2["obligations"]}
    assert cov["db_landing"] == ["TC-OB-1"]
    get2 = next(i for i in data2["items"] if i["method"] == "GET" and i["path"] == "/api/ob/orders")
    get_st = {o["type"]: o["status"] for o in get2["obligations"]}
    assert get_st["structure"] == "covered" and get_st["db_consistency"] == "covered"

    _cleanup_cases(pid)


def test_obligations_stats_rollup(app_client, admin_headers) -> None:
    _seed()
    data = app_client.get("/api/v1/trace/obligations", headers=admin_headers).json()["data"]
    stats = data["stats"]
    assert stats["total"] == stats["covered"] + stats["gap"] + stats["waived"]
    assert "db_landing" in stats["byType"]
    assert stats["labels"]["db_landing"] == "落库回查"
