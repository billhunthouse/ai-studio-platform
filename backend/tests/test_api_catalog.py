"""接口目录：catalogPath 回填/重命名与疑似重复检测/合并。"""
from __future__ import annotations

from app import api_assets


def test_duplicate_signature_normalizes_id_and_common_prefix() -> None:
    assert api_assets.duplicate_signature("/api/v1/user/info") == api_assets.duplicate_signature("/user/info")
    assert api_assets.duplicate_signature("/orders/123") == api_assets.duplicate_signature("/orders/{id}")
    assert api_assets.duplicate_signature("/orders/123") != api_assets.duplicate_signature("/users/123")


def test_duplicate_groups_skips_single_and_archived() -> None:
    docs = [
        {"id": "a", "method": "GET", "path": "/api/v1/user/info"},
        {"id": "b", "method": "GET", "path": "/user/info"},
        {"id": "c", "method": "POST", "path": "/user/info"},
        {"id": "d", "method": "GET", "path": "/user/info", "mergedInto": "a"},
    ]
    groups = api_assets.duplicate_groups(docs)
    assert len(groups) == 1
    assert {item["id"] for item in groups[0]["items"]} == {"a", "b"}


def test_catalog_rename_and_duplicate_merge(app_client, admin_headers) -> None:
    created: list[str] = []
    try:
        one = app_client.post("/api/v1/api-defs", headers=admin_headers, json={
            "method": "GET", "path": "/api/v1/user/info", "name": "用户信息", "module": "用户/资料",
        }).json()["data"]
        two = app_client.post("/api/v1/api-defs", headers=admin_headers, json={
            "method": "GET", "path": "/user/info", "name": "用户信息", "module": "用户/资料",
        }).json()["data"]
        created += [one["id"], two["id"]]

        groups = app_client.get("/api/v1/api-defs/duplicates", headers=admin_headers).json()["data"]
        group = next(item for item in groups["groups"]
                     if {row["id"] for row in item["items"]} == {one["id"], two["id"]})
        assert group["method"] == "GET"

        merged = app_client.post("/api/v1/api-defs/duplicates/merge", headers=admin_headers, json={
            "targetId": one["id"], "sourceId": two["id"],
        })
        assert merged.status_code == 200, merged.text
        assert two["path"] in merged.json()["data"]["target"]["aliases"]

        listed = app_client.get("/api/v1/api-defs", headers=admin_headers).json()["data"]
        assert not any(item["id"] == two["id"] for item in listed)

        renamed = app_client.post("/api/v1/api-defs/catalog/rename", headers=admin_headers, json={
            "fromPath": "用户", "toPath": "会员中心",
        }).json()["data"]
        assert renamed["updated"] >= 1
        listed = app_client.get("/api/v1/api-defs", headers=admin_headers).json()["data"]
        target = next(item for item in listed if item["id"] == one["id"])
        assert target["catalogPath"] == "会员中心/资料"
    finally:
        for api_id in created:
            app_client.delete(f"/api/v1/api-defs/{api_id}", headers=admin_headers)


def test_suggest_catalog_heuristics() -> None:
    assert api_assets.suggest_catalog({
        "method": "POST", "path": "/admin/warehouses/{id}",
        "module": "commerce-service", "service": "commerce-service",
    }) == "电商核心/仓库管理"
    assert api_assets.suggest_catalog({
        "method": "GET", "path": "/api/v1/user/info", "module": "用户",
    }) == "通用/用户"
    assert api_assets.suggest_catalog({
        "catalogPath": "电商核心/仓库管理",
        "fieldSources": {"catalogPath": "HUMAN"},
        "method": "GET", "path": "/admin/warehouses",
    }) == "电商核心/仓库管理"


def test_catalog_create_and_auto_apply(app_client, admin_headers) -> None:
    created: list[str] = []
    try:
        catalog = app_client.post("/api/v1/api-catalogs", headers=admin_headers,
                                  json={"path": "电商核心/仓库管理/空目录"}).json()["data"]
        listed = app_client.get("/api/v1/api-catalogs", headers=admin_headers).json()["data"]
        assert any(item["path"] == "电商核心/仓库管理/空目录" for item in listed)

        api = app_client.post("/api/v1/api-defs", headers=admin_headers, json={
            "method": "GET", "path": "/admin/auto-catalog-check", "name": "自动目录验证", "module": "用户",
        }).json()["data"]
        created.append(api["id"])
        preview = app_client.post("/api/v1/api-defs/catalog/auto-preview", headers=admin_headers).json()["data"]
        assert any(item["id"] == api["id"] for item in preview["items"])
        applied = app_client.post("/api/v1/api-defs/catalog/auto-apply", headers=admin_headers).json()["data"]
        assert applied["updated"] >= 1
        listed = app_client.get("/api/v1/api-defs", headers=admin_headers).json()["data"]
        saved = next(item for item in listed if item["id"] == api["id"])
        assert saved["catalogPath"] == "通用/用户"
        assert catalog["path"] == "电商核心/仓库管理/空目录"
    finally:
        for api_id in created:
            app_client.delete(f"/api/v1/api-defs/{api_id}", headers=admin_headers)


def test_catalog_reorder(app_client, admin_headers) -> None:
    app_client.post("/api/v1/api-catalogs", headers=admin_headers, json={"path": "排序目录/B"})
    app_client.post("/api/v1/api-catalogs", headers=admin_headers, json={"path": "排序目录/A"})
    result = app_client.post("/api/v1/api-catalogs/order", headers=admin_headers, json={
        "items": [{"path": "排序目录/A", "order": 0}, {"path": "排序目录/B", "order": 1}],
    }).json()["data"]
    assert result["updated"] == 2
    listed = app_client.get("/api/v1/api-catalogs", headers=admin_headers).json()["data"]
    a = next(item for item in listed if item["path"] == "排序目录/A")
    b = next(item for item in listed if item["path"] == "排序目录/B")
    assert a["order"] < b["order"]
