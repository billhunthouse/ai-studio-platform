"""接口规范资产：上传校验、列表/详情、删除、异步解析。"""
from __future__ import annotations

import json
import time
from typing import Any

from app.api_spec_parser import parse_spec_text
from tests.conftest import login_headers

OPENAPI3 = """
openapi: 3.0.3
info:
  title: 订单服务
paths:
  /api/orders/{id}:
    post:
      summary: 创建订单
      parameters:
        - in: path
          name: id
          required: true
          schema:
            type: string
      requestBody:
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/CreateOrder'
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  code:
                    type: integer
                  data:
                    $ref: '#/components/schemas/Order'
components:
  schemas:
    CreateOrder:
      type: object
      required: [spuId, amount]
      properties:
        spuId:
          type: string
          description: 商品 ID
        amount:
          type: number
          description: 金额
    Order:
      type: object
      properties:
        id:
          type: string
        status:
          type: string
"""

SWAGGER2 = {
    "swagger": "2.0",
    "info": {"title": "会员服务"},
    "paths": {
        "/api/member/points": {
            "get": {
                "summary": "积分明细",
                "parameters": [{"in": "query", "name": "page", "type": "integer"}],
                "responses": {
                    "200": {
                        "description": "ok",
                        "schema": {"type": "object", "properties": {"code": {"type": "integer"}}},
                    }
                },
            }
        }
    },
}


def _headers(app_client):
    return login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")


def test_upload_list_get_delete(app_client) -> None:
    headers = _headers(app_client)
    content = b"openapi: 3.0.3\ninfo:\n  title: orders\npaths:\n  /api/spec-test:\n    get:\n      summary: spec test\n"
    uploaded = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("orders.yaml", content, "text/yaml")},
        data={"name": "订单规范", "description": "测试上传", "type": "Swagger/OpenAPI"},
    )
    assert uploaded.status_code == 200, uploaded.text
    doc = uploaded.json()["data"]
    spec_id = doc["id"]
    try:
        assert doc["name"] == "订单规范"
        assert doc["status"] == "待处理"
        assert doc["endpointCount"] == 0
        assert doc["fileName"] == "orders.yaml"
        assert doc["size"] == len(content)

        listed = app_client.get("/api/v1/api-specs", headers=headers).json()["data"]
        assert any(item["id"] == spec_id for item in listed)

        detail = app_client.get(f"/api/v1/api-specs/{spec_id}", headers=headers).json()["data"]
        assert detail["id"] == spec_id
    finally:
        deleted = app_client.delete(f"/api/v1/api-specs/{spec_id}", headers=headers)
        assert deleted.status_code == 200
    remaining = app_client.get("/api/v1/api-specs", headers=headers).json()["data"]
    assert all(item["id"] != spec_id for item in remaining)


def test_reject_invalid_extension_type_and_size(app_client) -> None:
    headers = _headers(app_client)
    bad_ext = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"name": "非法扩展名", "type": "Swagger/OpenAPI"},
    )
    assert bad_ext.status_code == 400
    assert "支持" in bad_ext.text

    bad_type = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("orders.yaml", b"openapi: 3.0.3\n", "text/yaml")},
        data={"name": "非法类型", "type": "SOAP"},
    )
    assert bad_type.status_code == 400

    too_large = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("big.yaml", b"x" * (10 * 1024 * 1024 + 1), "text/yaml")},
        data={"name": "超大文件", "type": "Swagger/OpenAPI"},
    )
    assert too_large.status_code == 400
    assert "10MB" in too_large.text

    bad_utf8 = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("bad.yaml", b"\xff\xfe\x00", "text/yaml")},
        data={"name": "非 UTF-8", "type": "Swagger/OpenAPI"},
    )
    assert bad_utf8.status_code == 400


def test_parse_openapi3_and_swagger2() -> None:
    endpoints, error = parse_spec_text(OPENAPI3, "Swagger/OpenAPI")
    assert error == ""
    assert len(endpoints) == 1
    endpoint = endpoints[0]
    assert endpoint["method"] == "POST"
    assert endpoint["path"] == "/api/orders/{id}"
    assert endpoint["summary"] == "创建订单"
    assert endpoint["authRequirement"] == "public"
    assert [field["name"] for field in endpoint["requestSchema"]["bodyFields"]] == ["spuId", "amount"]
    assert endpoint["requestSchema"]["bodyFields"][1]["required"] is True
    assert [field["name"] for field in endpoint["responseSchema"]["fields"]] == ["code", "data"]

    swagger, error = parse_spec_text(json.dumps(SWAGGER2), "Swagger/OpenAPI")
    assert error == ""
    assert swagger[0]["method"] == "GET"
    assert swagger[0]["requestSchema"]["params"][0]["name"] == "page"


def test_parse_errors() -> None:
    _, error = parse_spec_text("paths: [", "Swagger/OpenAPI")
    assert "格式解析失败" in error
    _, error = parse_spec_text("openapi: 3.0.3\npaths: {}\n", "Swagger/OpenAPI")
    assert "没有 paths" in error
    _, error = parse_spec_text("openapi: 3.0.3\npaths: {}\n", "Postman Collection")
    assert "暂不支持该类型解析" in error


def _wait_spec(app_client, headers, spec_id: str) -> dict[str, Any]:
    deadline = time.time() + 8
    doc: dict[str, Any] = {}
    while time.time() < deadline:
        doc = app_client.get(f"/api/v1/api-specs/{spec_id}", headers=headers).json()["data"]
        if doc.get("status") in ("处理完成", "处理失败"):
            return doc
        time.sleep(0.1)
    return doc


def test_generate_cases_from_spec_dedupes(app_client) -> None:
    from app.store import store

    headers = _headers(app_client)
    uploaded = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("orders.yaml", OPENAPI3.encode("utf-8"), "text/yaml")},
        data={"name": "订单规范", "type": "Swagger/OpenAPI"},
    ).json()["data"]
    spec_id = uploaded["id"]
    created_ids: list[str] = []
    try:
        doc = _wait_spec(app_client, headers, spec_id)
        assert doc["status"] == "处理完成"
        first = app_client.post(
            f"/api/v1/api-specs/{spec_id}/generate-cases", headers=headers,
            json={"endpointKeys": ["POST /api/orders/{id}"]},
        ).json()["data"]
        assert first["createdCount"] >= 1
        assert first["evidenceCounts"]["single"] == first["createdCount"]
        assert all(case["origin"] == "api_spec" for case in first["created"])
        assert all(case["evidence"] == "single" for case in first["created"])
        assert all(case["specIds"] == [spec_id] for case in first["created"])
        created_ids = [case["id"] for case in first["created"]]

        second = app_client.post(
            f"/api/v1/api-specs/{spec_id}/generate-cases", headers=headers,
            json={"endpointKeys": ["POST /api/orders/{id}"]},
        ).json()["data"]
        assert second["createdCount"] == 0
        assert second["skippedCount"] == first["createdCount"]
    finally:
        app_client.delete(f"/api/v1/api-specs/{spec_id}", headers=headers)
        for case in store.all("testCases", "payment"):
            if spec_id in (case.get("specIds") or []) or case.get("id") in created_ids:
                store.delete("testCases", case["id"])
        for item in store.all("apiDefs", "payment"):
            if spec_id in (item.get("specIds") or []):
                store.delete("apiDefs", item["id"])


def test_generate_preview_and_basis_generation(app_client) -> None:
    from app.store import store

    headers = _headers(app_client)
    uploaded = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("orders.yaml", OPENAPI3.encode("utf-8"), "text/yaml")},
        data={"name": "订单规范", "type": "Swagger/OpenAPI"},
    ).json()["data"]
    spec_id = uploaded["id"]
    created_ids: list[str] = []
    try:
        doc = _wait_spec(app_client, headers, spec_id)
        assert doc["status"] == "处理完成"
        before = len(store.all("testCases", "payment"))
        preview = app_client.post("/api/v1/testcases/generate-preview", headers=headers, json={
            "specId": spec_id, "endpointKeys": ["POST /api/orders/{id}"],
        }).json()["data"]
        assert preview["plannedCount"] >= 1
        assert preview["createdCount"] == 0
        assert len(store.all("testCases", "payment")) == before

        generated = app_client.post("/api/v1/api-defs/generate-cases", headers=headers, json={
            "specId": spec_id, "method": "POST", "path": "/api/orders/{id}",
        }).json()["data"]
        assert generated["createdCount"] >= 1
        created_ids = [case["id"] for case in generated["created"]]
        assert all(case["origin"] == "api_spec" for case in generated["created"])
        assert all(case["evidence"] == "single" for case in generated["created"])
        assert all(case["basis"] == ["api_spec"] for case in generated["created"])

        after = app_client.post("/api/v1/testcases/generate-preview", headers=headers, json={
            "specId": spec_id, "endpointKeys": ["POST /api/orders/{id}"],
        }).json()["data"]
        assert after["plannedCount"] == 0
        assert after["skippedCount"] == preview["plannedCount"]
    finally:
        app_client.delete(f"/api/v1/api-specs/{spec_id}", headers=headers)
        for case in store.all("testCases", "payment"):
            if spec_id in (case.get("specIds") or []) or case.get("id") in created_ids:
                store.delete("testCases", case["id"])
        for item in store.all("apiDefs", "payment"):
            if spec_id in (item.get("specIds") or []):
                store.delete("apiDefs", item["id"])


def test_case_sync_preview_and_apply(app_client) -> None:
    from app.store import store

    headers = _headers(app_client)
    uploaded = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("orders.yaml", OPENAPI3.encode("utf-8"), "text/yaml")},
        data={"name": "订单规范", "type": "Swagger/OpenAPI"},
    ).json()["data"]
    spec_id = uploaded["id"]
    created_ids: list[str] = []
    try:
        doc = _wait_spec(app_client, headers, spec_id)
        assert doc["status"] == "处理完成"
        generated = app_client.post(
            f"/api/v1/api-specs/{spec_id}/generate-cases", headers=headers,
            json={"endpointKeys": ["POST /api/orders/{id}"]},
        ).json()["data"]
        cases = generated["created"]
        assert len(cases) >= 3
        created_ids = [case["id"] for case in cases]

        outdated, conflict, approved = cases[0], cases[1], cases[2]
        for case, manual, status in (
            (outdated, False, "草稿"),
            (conflict, True, "草稿"),
            (approved, False, "通过"),
        ):
            case["assertions"] = []
            case["manualEdited"] = manual
            case["status"] = status
            case["sync"] = {"state": "synced", "changedLayers": [], "sourceVersion": "v0"}
            store.put("testCases", case["id"], case)

        manual_id = "TC-MANUAL-SYNC"
        store.put("testCases", manual_id, {
            "id": manual_id, "projectId": "payment", "title": "手工用例",
            "source": "手工", "caseType": "api", "relatedApi": "POST /api/orders/{id}",
            "assertions": [], "status": "草稿",
        })

        preview = app_client.post("/api/v1/testcases/sync-preview", headers=headers,
                                  json={"specId": spec_id}).json()["data"]
        by_id = {item["caseId"]: item for item in preview["items"]}
        assert by_id[outdated["id"]]["status"] == "outdated"
        assert by_id[conflict["id"]]["status"] == "conflict"
        assert by_id[approved["id"]]["status"] == "outdated"
        assert by_id[approved["id"]]["approved"] is True
        assert manual_id not in by_id
        assert preview["counts"]["outdated"] >= 2 and preview["counts"]["conflict"] >= 1

        applied = app_client.post("/api/v1/testcases/sync-apply", headers=headers,
                                  json={"specId": spec_id, "policy": "append_missing"}).json()["data"]
        assert applied["conflict"] >= 1
        assert applied["revisions"] >= 1
        assert len(store.get("testCases", outdated["id"], "payment")["assertions"]) > 0
        assert store.get("testCases", conflict["id"], "payment")["assertions"] == []
        revision = next(item for item in store.all("testCases", "payment")
                        if item.get("revisionOf") == approved["id"])
        assert revision["status"] == "草稿"
        assert len(revision["assertions"]) > 0
        assert store.get("testCases", approved["id"], "payment")["assertions"] == []
        assert store.get("testCases", manual_id, "payment")["assertions"] == []
    finally:
        app_client.delete(f"/api/v1/api-specs/{spec_id}", headers=headers)
        for case in store.all("testCases", "payment"):
            if (case.get("id") in created_ids or case.get("id") == "TC-MANUAL-SYNC"
                    or case.get("revisionOf") in created_ids):
                store.delete("testCases", case["id"])
        for item in store.all("apiDefs", "payment"):
            if spec_id in (item.get("specIds") or []):
                store.delete("apiDefs", item["id"])


def test_upload_spec_runs_async_parse(app_client) -> None:
    from app.store import store

    headers = _headers(app_client)
    uploaded = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("orders.yaml", OPENAPI3.encode("utf-8"), "text/yaml")},
        data={"name": "订单规范", "type": "Swagger/OpenAPI"},
    ).json()["data"]
    spec_id = uploaded["id"]
    try:
        doc = _wait_spec(app_client, headers, spec_id)
        assert doc["status"] == "处理完成", doc
        assert doc["endpointCount"] == 1
        assert doc["endpoints"][0]["path"] == "/api/orders/{id}"
        assert doc["error"] == ""
        assert doc["createdCount"] == 1 and doc["mergedCount"] == 0

        ledger = [item for item in store.all("apiDefs", "payment")
                  if item.get("path") == "/api/orders/{id}"]
        assert len(ledger) == 1
        assert ledger[0]["sources"][0]["type"] == "SPEC"
        assert ledger[0]["requestSchema"]["bodyFields"][1]["name"] == "amount"

        app_client.post(f"/api/v1/api-specs/{spec_id}/parse", headers=headers)
        doc = _wait_spec(app_client, headers, spec_id)
        assert doc["status"] == "处理完成"
        assert doc["createdCount"] == 0 and doc["mergedCount"] == 1
        ledger = [item for item in store.all("apiDefs", "payment")
                  if item.get("path") == "/api/orders/{id}"]
        assert len(ledger) == 1
        assert len(ledger[0]["sources"]) == 1
    finally:
        app_client.delete(f"/api/v1/api-specs/{spec_id}", headers=headers)
        for item in store.all("apiDefs", "payment"):
            if item.get("path") == "/api/orders/{id}" and spec_id in (item.get("specIds") or []):
                store.delete("apiDefs", item["id"])

    unsupported = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("postman.json", b"{}", "application/json")},
        data={"name": "Postman 规范", "type": "Postman Collection"},
    ).json()["data"]
    try:
        doc = _wait_spec(app_client, headers, unsupported["id"])
        assert doc["status"] == "处理失败"
        assert "暂不支持该类型解析" in doc["error"]
    finally:
        app_client.delete(f"/api/v1/api-specs/{unsupported['id']}", headers=headers)

    broken = app_client.post(
        "/api/v1/api-specs", headers=headers,
        files={"file": ("broken.yaml", b"paths: [", "text/yaml")},
        data={"name": "损坏规范", "type": "Swagger/OpenAPI"},
    ).json()["data"]
    try:
        doc = _wait_spec(app_client, headers, broken["id"])
        assert doc["status"] == "处理失败"
        assert "格式解析失败" in doc["error"]
    finally:
        app_client.delete(f"/api/v1/api-specs/{broken['id']}", headers=headers)
