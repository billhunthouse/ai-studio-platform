"""接口资产台账：路径归一、来源证据、字段级合并与人工锁定。"""
from __future__ import annotations

from app.api_assets import (
    backfill_api_def,
    diff_endpoint,
    endpoint_key,
    merge_endpoint,
    merge_sources,
    normalize_path,
    source_type_of,
)


def test_normalize_path_variants() -> None:
    expected = "/api/v1/users/{}"
    assert normalize_path("/api/v1/users/{id}") == expected
    assert normalize_path("/api/v1/users/:id/") == expected
    assert normalize_path("/api/v1/users/<id>") == expected
    assert normalize_path("https://example.com/api/v1/users/{id}?page=1#top") == expected
    assert normalize_path("/api//v1/users/{id}//") == expected
    assert normalize_path("api/v1/users/{id}") == expected


def test_endpoint_key_is_method_and_normalized_path() -> None:
    assert endpoint_key("get", "/api/v1/users/:id?x=1") == "GET /api/v1/users/{}"
    assert endpoint_key("GET", "/api/v1/users/{id}") == endpoint_key("GET", "/api/v1/users/:id/")


def test_source_type_from_legacy_label() -> None:
    assert source_type_of("代码扫描") == "CODE_SCAN"
    assert source_type_of("OpenAPI 导入") == "SPEC"
    assert source_type_of("需求设计") == "DOC_PARSE"
    assert source_type_of("手工") == "HUMAN"
    assert source_type_of("AI 导入") == "AI_INFER"


def test_merge_sources_dedupes_same_ref() -> None:
    merged = merge_sources(
        [{"type": "SPEC", "refId": "spec-1", "label": "规范 v1", "at": "2026-01-01 10:00"}],
        [{"type": "SPEC", "refId": "spec-1", "label": "规范 v2", "version": "v2", "at": "2026-02-01 10:00"}],
    )
    assert len(merged) == 1
    assert merged[0]["label"] == "规范 v2"
    assert merged[0]["version"] == "v2"


def test_code_scan_service_wins_over_spec() -> None:
    existing = {
        "id": "API-1", "method": "GET", "path": "/api/orders",
        "summary": "订单列表", "service": "web", "module": "web",
        "sourceType": "SPEC", "primarySource": "SPEC",
        "fieldSources": {"service": "SPEC", "module": "SPEC"},
        "sources": [{"type": "SPEC", "refId": "spec-1", "label": "规范"}],
    }
    merged, changes = merge_endpoint(existing, {
        "method": "GET", "path": "/api/orders", "summary": "订单列表",
        "service": "order-service", "module": "order-service",
        "sourceType": "CODE_SCAN",
        "sources": [{"type": "CODE_SCAN", "refId": "api:GET:/api/orders", "label": "代码扫描"}],
    })
    assert merged["service"] == "order-service"
    assert merged["module"] == "order-service"
    assert {"field": "service", "from": "web", "to": "order-service", "source": "CODE_SCAN"} in changes


def test_spec_contract_wins_over_code_contract() -> None:
    existing = {
        "id": "API-1", "method": "POST", "path": "/api/orders",
        "summary": "创建订单", "service": "order-service",
        "requestSchema": {"bodyFields": [{"name": "id"}]},
        "contractSource": "CODE_SCAN", "primarySource": "CODE_SCAN",
        "sources": [{"type": "CODE_SCAN", "refId": "api:POST:/api/orders", "label": "代码扫描"}],
    }
    merged, changes = merge_endpoint(existing, {
        "method": "POST", "path": "/api/orders", "summary": "创建订单",
        "service": "order-service",
        "requestSchema": {"bodyFields": [{"name": "orderNo"}, {"name": "amount"}]},
        "sourceType": "SPEC",
        "sources": [{"type": "SPEC", "refId": "spec-1", "label": "规范"}],
    })
    assert merged["requestSchema"]["bodyFields"][0]["name"] == "orderNo"
    assert merged["contractSource"] == "SPEC"
    assert any(change["field"] == "requestSchema" for change in changes)


def test_locked_field_is_not_overwritten() -> None:
    existing = {
        "id": "API-1", "method": "GET", "path": "/api/orders",
        "summary": "人工确认的订单名", "service": "order-service",
        "lockedFields": ["summary"], "primarySource": "HUMAN",
        "fieldSources": {"summary": "HUMAN"},
        "sources": [{"type": "HUMAN", "refId": "API-1", "label": "人工"}],
    }
    merged, changes = merge_endpoint(existing, {
        "method": "GET", "path": "/api/orders", "summary": "规范里的订单名",
        "service": "order-service", "sourceType": "SPEC",
        "sources": [{"type": "SPEC", "refId": "spec-1", "label": "规范"}],
    })
    assert merged["summary"] == "人工确认的订单名"
    assert all(change["field"] != "summary" for change in changes)
    assert len(merged["sources"]) == 2


def test_add_only_merges_sources_but_not_fields() -> None:
    existing = {
        "id": "API-1", "method": "GET", "path": "/api/orders",
        "summary": "旧摘要", "service": "old-service",
        "sources": [{"type": "HUMAN", "refId": "API-1", "label": "人工"}],
        "fieldSources": {"summary": "HUMAN", "service": "HUMAN"},
        "primarySource": "HUMAN",
    }
    merged, changes = merge_endpoint(existing, {
        "method": "GET", "path": "/api/orders", "summary": "新摘要",
        "service": "new-service", "sourceType": "CODE_SCAN",
        "sources": [{"type": "CODE_SCAN", "refId": "api:GET:/api/orders", "label": "代码扫描"}],
    }, policy="add_only")
    assert merged["summary"] == "旧摘要"
    assert merged["service"] == "old-service"
    assert changes == []
    assert len(merged["sources"]) == 2


def test_code_scan_placeholder_summary_never_overwrites() -> None:
    existing = {
        "id": "API-1", "method": "GET", "path": "/api/orders",
        "summary": "获取订单列表", "primarySource": "HUMAN",
        "fieldSources": {"summary": "HUMAN"},
        "sources": [{"type": "HUMAN", "refId": "API-1", "label": "人工"}],
    }
    merged, _ = merge_endpoint(existing, {
        "method": "GET", "path": "/api/orders", "summary": "GET /api/orders",
        "sourceType": "CODE_SCAN",
        "sources": [{"type": "CODE_SCAN", "refId": "api:GET:/api/orders", "label": "代码扫描"}],
    })
    assert merged["summary"] == "获取订单列表"


def test_apply_all_overrides_lower_priority() -> None:
    existing = {
        "id": "API-1", "method": "GET", "path": "/api/orders",
        "summary": "人工摘要", "primarySource": "HUMAN",
        "fieldSources": {"summary": "HUMAN"},
        "sources": [{"type": "HUMAN", "refId": "API-1", "label": "人工"}],
    }
    merged, _ = merge_endpoint(existing, {
        "method": "GET", "path": "/api/orders", "summary": "扫描摘要",
        "sourceType": "CODE_SCAN",
        "sources": [{"type": "CODE_SCAN", "refId": "api:GET:/api/orders", "label": "代码扫描"}],
    }, policy="apply_all")
    assert merged["summary"] == "扫描摘要"


def test_new_endpoint_creates_contract_source() -> None:
    merged, changes = merge_endpoint(None, {
        "method": "POST", "path": "/api/orders", "summary": "创建订单",
        "service": "order-service", "requestSchema": {"bodyFields": []},
        "sourceType": "SPEC",
        "sources": [{"type": "SPEC", "refId": "spec-1", "label": "规范"}],
    })
    assert changes == []
    assert merged["contractSource"] == "SPEC"
    assert merged["primarySource"] == "SPEC"
    assert merged["services"] == ["order-service"]


def test_diff_endpoint_reports_changes_without_writing() -> None:
    existing = {
        "id": "API-1", "method": "GET", "path": "/api/orders",
        "summary": "旧摘要", "primarySource": "HUMAN",
        "fieldSources": {"summary": "HUMAN"},
        "sources": [{"type": "HUMAN", "refId": "API-1", "label": "人工"}],
    }
    snapshot = dict(existing)
    changes = diff_endpoint(existing, {
        "method": "GET", "path": "/api/orders", "summary": "新摘要",
        "sourceType": "SPEC",
    })
    assert any(change["field"] == "summary" for change in changes)
    assert existing == snapshot


def test_backfill_copies_contract_from_trace_once() -> None:
    old = {
        "id": "API-9", "projectId": "p1", "method": "GET", "path": "/api/legacy",
        "summary": "旧接口", "source": "代码扫描", "module": "svc",
    }
    trace = {
        "id": "api:GET:/api/legacy", "service": "order-service", "status": "active",
        "requestSchema": {"params": [{"name": "id"}]}, "responseSchema": {"shape": "object"},
        "authRequirement": "admin", "updatedAt": "2026-03-01 10:00",
    }
    first = backfill_api_def(old, trace)
    assert first["requestSchema"]["params"][0]["name"] == "id"
    assert first["contractSource"] == "CODE_SCAN"
    assert first["service"] == "order-service"
    second = backfill_api_def(first, trace)
    assert second["requestSchema"] == first["requestSchema"]
    assert second["contractSource"] == "CODE_SCAN"


def test_list_api_defs_backfills_legacy_record(app_client, admin_headers) -> None:
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi

    doc_id = "API-LEGACY-BACKFILL"
    try:
        store.put("apiDefs", doc_id, {
            "id": doc_id, "projectId": "ecommerce", "method": "GET",
            "path": "/api/asset-backfill-test", "summary": "旧扫描接口",
            "source": "代码扫描", "module": "旧服务", "status": "待调试",
        })
        with SessionLocal() as db:
            db.merge(TraceApi(
                id="api:GET:/api/asset-backfill-test", project_id="ecommerce",
                method="GET", path="/api/asset-backfill-test", summary="旧扫描接口",
                service="asset-service", status="active", source="CODE_SCAN",
                request_schema={"params": []}, response_schema={"shape": "object"},
                auth_requirement="public",
            ))
            db.commit()
        first = app_client.get("/api/v1/api-defs", headers=admin_headers).json()["data"]
        doc = next(item for item in first if item["id"] == doc_id)
        assert doc["sources"][0]["type"] == "CODE_SCAN"
        assert doc["service"] == "asset-service"
        assert doc["contractSource"] == "CODE_SCAN"
        second = app_client.get("/api/v1/api-defs", headers=admin_headers).json()["data"]
        again = next(item for item in second if item["id"] == doc_id)
        assert again["sources"] == doc["sources"]
    finally:
        store.delete("apiDefs", doc_id)
        with SessionLocal() as db:
            db.query(TraceApi).filter(TraceApi.id == "api:GET:/api/asset-backfill-test").delete()
            db.commit()


def test_sync_preview_and_apply_policies(app_client, admin_headers) -> None:
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    seed_paths = ["/api/sync-new", "/api/sync-updated", "/api/sync-stale", "/api/sync-conflict", "/api/sync-same"]

    def seed_def(doc_id: str, path: str, summary: str, service: str, *, stale: bool = False,
                 locked: list[str] | None = None, service_source: str = "CODE_SCAN") -> None:
        store.put("apiDefs", doc_id, {
            "id": doc_id, "projectId": "payment", "method": "GET", "path": path,
            "summary": summary, "service": service, "module": service, "status": "启用",
            "sourceType": "CODE_SCAN", "primarySource": "CODE_SCAN",
            "contractSource": "CODE_SCAN", "requestSchema": {"marker": summary},
            "authRequirement": "public",
            "fieldSources": {"summary": "CODE_SCAN", "service": service_source, "module": "CODE_SCAN"},
            "lockedFields": locked or [],
            "sources": [{"type": "CODE_SCAN", "refId": f"api:GET:{path}", "label": "代码扫描"}],
            "stale": stale,
        })

    try:
        with SessionLocal() as db:
            for path, status, summary, service in (
                ("/api/sync-new", "active", "新增接口", "svc"),
                ("/api/sync-updated", "active", "新摘要", "svc"),
                ("/api/sync-stale", "stale", "失效接口", "svc"),
                ("/api/sync-conflict", "active", "冲突接口", "svc"),
                ("/api/sync-same", "active", "同摘要", "svc"),
            ):
                db.merge(TraceApi(
                    id=f"api:GET:{path}", project_id="payment", method="GET", path=path,
                    summary=summary, service=service, status=status, source="CODE_SCAN",
                    request_schema={"marker": summary}, response_schema={}, auth_requirement="public",
                ))
            db.commit()
        seed_def("API-SYNC-UPDATED", "/api/sync-updated", "旧摘要", "svc")
        seed_def("API-SYNC-STALE", "/api/sync-stale", "失效接口", "svc")
        seed_def("API-SYNC-CONFLICT", "/api/sync-conflict", "人工服务接口", "人工服务",
                 service_source="HUMAN")
        seed_def("API-SYNC-SAME", "/api/sync-same", "同摘要", "svc")

        preview = app_client.post("/api/v1/api-defs/sync-preview", headers=headers).json()["data"]
        counts = preview["counts"]
        assert counts == {"created": 1, "updated": 1, "stale": 1, "conflict": 1, "unchanged": 1}
        statuses = {item["key"]: item["status"] for item in preview["items"]}
        assert statuses["GET /api/sync-conflict"] == "conflict"

        added = app_client.post("/api/v1/api-defs/sync-apply", headers=headers, json={"policy": "add_only"}).json()["data"]
        assert added["created"] == 1 and added["skipped"] == 4
        created = [item for item in store.all("apiDefs", "payment") if item.get("path") == "/api/sync-new"]
        assert len(created) == 1

        merged = app_client.post("/api/v1/api-defs/sync-apply", headers=headers, json={"policy": "merge_contract"}).json()["data"]
        assert merged["conflict"] == 1 and merged["updated"] == 1 and merged["stale"] == 1
        conflict_doc = store.get("apiDefs", "API-SYNC-CONFLICT", "payment")
        assert conflict_doc["service"] == "人工服务"

        applied = app_client.post("/api/v1/api-defs/sync-apply", headers=headers, json={"policy": "apply_all"}).json()["data"]
        assert applied["conflict"] == 1
        conflict_doc = store.get("apiDefs", "API-SYNC-CONFLICT", "payment")
        assert conflict_doc["service"] == "svc"
        stale_doc = store.get("apiDefs", "API-SYNC-STALE", "payment")
        assert stale_doc["stale"] is True
    finally:
        for doc_id in ("API-SYNC-UPDATED", "API-SYNC-STALE", "API-SYNC-CONFLICT", "API-SYNC-SAME"):
            store.delete("apiDefs", doc_id)
        for doc in store.all("apiDefs", "payment"):
            if doc.get("path") in seed_paths:
                store.delete("apiDefs", doc["id"])
        with SessionLocal() as db:
            db.query(TraceApi).filter(TraceApi.project_id == "payment").filter(
                TraceApi.path.in_(seed_paths)).delete(synchronize_session=False)
            db.commit()


def test_sync_trace_compat_is_idempotent(app_client, admin_headers) -> None:
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    path = "/api/sync-trace-compat"
    try:
        with SessionLocal() as db:
            db.merge(TraceApi(
                id=f"api:GET:{path}", project_id="payment", method="GET", path=path,
                summary="兼容同步接口", service="compat-service", status="active",
                source="CODE_SCAN",
            ))
            db.commit()
        first = app_client.post("/api/v1/api-defs/sync-trace", headers=headers).json()["data"]
        assert first["created"] == 1 and first["skipped"] == 0 and first["total"] == 1
        second = app_client.post("/api/v1/api-defs/sync-trace", headers=headers).json()["data"]
        assert second["created"] == 0 and second["skipped"] == 1 and second["total"] == 1
        docs = [doc for doc in store.all("apiDefs", "payment") if doc.get("path") == path]
        assert len(docs) == 1
    finally:
        for doc in store.all("apiDefs", "payment"):
            if doc.get("path") == path:
                store.delete("apiDefs", doc["id"])
        with SessionLocal() as db:
            db.query(TraceApi).filter(TraceApi.id == f"api:GET:{path}").delete()
            db.commit()


def test_import_and_create_merge_existing(app_client, admin_headers) -> None:
    from app.store import store
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    import_path = "/api/import-merge-test"
    create_path = "/api/create-merge-test"
    yaml = f"openapi: 3.0.3\npaths:\n  {import_path}:\n    get:\n      summary: 导入合并测试\n"
    try:
        first = app_client.post("/api/v1/api-defs/import", headers=headers,
                                json={"yaml": yaml, "module": "导入测试"}).json()["data"]
        assert first["createdCount"] == 1 and first["mergedCount"] == 0
        second = app_client.post("/api/v1/api-defs/import", headers=headers,
                                 json={"yaml": yaml, "module": "导入测试"}).json()["data"]
        assert second["createdCount"] == 0 and second["mergedCount"] == 1
        imported = [doc for doc in store.all("apiDefs", "payment") if doc.get("path") == import_path]
        assert len(imported) == 1
        assert len(imported[0]["sources"]) == 1

        body = {"method": "GET", "path": create_path, "name": "手工合并测试", "module": "手工测试"}
        created = app_client.post("/api/v1/api-defs", headers=headers, json=body).json()["data"]
        assert created["merged"] is False
        again = app_client.post("/api/v1/api-defs", headers=headers, json=body).json()["data"]
        assert again["merged"] is True
        manual = [doc for doc in store.all("apiDefs", "payment") if doc.get("path") == create_path]
        assert len(manual) == 1
        assert len(manual[0]["sources"]) == 1
    finally:
        for doc in store.all("apiDefs", "payment"):
            if doc.get("path") in (import_path, create_path):
                store.delete("apiDefs", doc["id"])


def test_backfill_is_idempotent() -> None:
    old = {
        "id": "API-9", "projectId": "p1", "method": "GET", "path": "/api/legacy",
        "summary": "旧接口", "source": "代码扫描", "module": "svc", "traceId": "api:GET:/api/legacy",
    }
    first = backfill_api_def(old)
    second = backfill_api_def(first)
    assert first["sources"][0]["type"] == "CODE_SCAN"
    assert first["sources"][0]["refId"] == "api:GET:/api/legacy"
    assert second["sources"] == first["sources"]
    assert second["primarySource"] == first["primarySource"]
