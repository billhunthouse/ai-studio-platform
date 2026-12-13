"""Frozen, user-authorized synthetic order-query acceptance contract."""
from __future__ import annotations

CASE_ID = "AUTO-ORDERS-QUERY-DETAIL-V2"
FIXTURE_ID = "asset-order-31e40306-v1"
FIXTURE_VERSION = "2"
# Original fixture IDs are strings; frozen JacksonConfig serializes Long/long as strings.
ORDER_ID = "91212101"
ORDER_NO = "AUTO-20261212-3101"
ORDER_STATUS = "PENDING_SHIP"
ORDER_AMOUNT = 128.5
CUSTOMER_ID = "91212001"


def make_contract(source_manifest_hash: str, credential_ref: str, case_id: str) -> dict:
    """Expectations are constants declared before any target API observation."""
    assertions = [
        {"id": "list-order-id", "kind": "api_json", "oracle_id": "fx-list-order-id",
         "api_asset_id": "api.orders", "api_operation": "list",
         "arguments": {"status": ORDER_STATUS, "page": 1, "size": 50},
         "json_path": "data.records.0.id", "operator": "equals"},
        {"id": "list-order-status", "kind": "api_json", "oracle_id": "fx-list-order-status",
         "api_asset_id": "api.orders", "api_operation": "list",
         "arguments": {"status": ORDER_STATUS, "page": 1, "size": 50},
         "json_path": "data.records.0.status", "operator": "equals"},
        {"id": "list-total", "kind": "api_json", "oracle_id": "fx-list-total",
         "api_asset_id": "api.orders", "api_operation": "list",
         "arguments": {"status": ORDER_STATUS, "page": 1, "size": 50},
         "json_path": "data.total", "operator": "equals"},
        {"id": "list-http-200", "kind": "api_status", "oracle_id": "fx-list-http-200",
         "api_asset_id": "api.orders", "api_operation": "list",
         "arguments": {"status": ORDER_STATUS, "page": 1, "size": 50}, "operator": "equals"},
        {"id": "detail-http-200", "kind": "api_status", "oracle_id": "fx-detail-http-200",
         "api_asset_id": "api.orders", "api_operation": "detail", "arguments": {"id": str(ORDER_ID)},
         "operator": "equals"},
        {"id": "detail-order-number", "kind": "api_json", "oracle_id": "fx-detail-order-number",
         "api_asset_id": "api.orders", "api_operation": "detail", "arguments": {"id": str(ORDER_ID)},
         "json_path": "data.order.orderNo", "operator": "equals"},
        {"id": "detail-status", "kind": "api_json", "oracle_id": "fx-detail-status",
         "api_asset_id": "api.orders", "api_operation": "detail", "arguments": {"id": str(ORDER_ID)},
         "json_path": "data.order.status", "operator": "equals"},
        {"id": "detail-amount", "kind": "api_json", "oracle_id": "fx-detail-amount",
         "api_asset_id": "api.orders", "api_operation": "detail", "arguments": {"id": str(ORDER_ID)},
         "json_path": "data.order.payAmount", "operator": "equals"},
        {"id": "detail-customer-id", "kind": "api_json", "oracle_id": "fx-detail-customer-id",
         "api_asset_id": "api.orders", "api_operation": "detail", "arguments": {"id": str(ORDER_ID)},
         "json_path": "data.order.customerId", "operator": "equals"},
        {"id": "ui-order-number", "kind": "ui_text", "oracle_id": "fx-ui-order-number",
         "locator": {"strategy": "css", "value": ".panel", "exact": True}, "operator": "contains"},
        {"id": "ui-order-status", "kind": "ui_text", "oracle_id": "fx-ui-order-status",
         "locator": {"strategy": "css", "value": ".panel", "exact": True}, "operator": "contains"},
        {"id": "ui-order-amount", "kind": "ui_text", "oracle_id": "fx-ui-order-amount",
         "locator": {"strategy": "css", "value": ".panel", "exact": True}, "operator": "contains"},
        {"id": "anonymous-list-unauthorized", "kind": "api_status", "oracle_id": "fx-anonymous-401",
         "api_asset_id": "api.orders", "api_operation": "list",
         "arguments": {"status": ORDER_STATUS, "page": 1, "size": 50},
         "json_path": "", "operator": "equals", "authenticated": False},
    ]
    steps = [
        {"id": "login", "asset_id": "business.login", "operation": "login",
         "arguments": {"phone": {"secret": "cPhone"}, "code": {"secret": "cSms"}}},
        {"id": "open-orders", "asset_id": "page.orders", "operation": "open", "arguments": {}},
        {"id": "filter-pending-ship", "asset_id": "page.orders", "operation": "filter_pending_ship", "arguments": {}},
        {"id": "list-orders-api", "asset_id": "api.orders", "operation": "list",
         "arguments": {"status": ORDER_STATUS, "page": 1, "size": 50}},
        {"id": "open-detail", "asset_id": "page.orders", "operation": "open_detail", "arguments": {"id": str(ORDER_ID)}},
        {"id": "business-detail", "asset_id": "business.orders", "operation": "detail", "arguments": {"id": str(ORDER_ID)}},
    ]
    intent = {
        "business_domain": "orders", "steps": steps, "assertions": assertions,
        "coverage": {"steps": {}, "assertions": {}},
        "execution_policy": {
            "login": True, "auth_storage_key": "shang_mall_access",
            "credential_ref": credential_ref,
        },
    }
    expected = {
        "list-order-id": ORDER_ID,
        "list-order-status": ORDER_STATUS,
        "list-total": "1",
        "list-http-200": 200,
        "detail-http-200": 200,
        "detail-order-number": ORDER_NO,
        "detail-status": ORDER_STATUS,
        "detail-amount": ORDER_AMOUNT,
        "detail-customer-id": CUSTOMER_ID,
        "ui-order-number": ORDER_NO,
        "ui-order-status": ORDER_STATUS,
        "ui-order-amount": "128.50",
        "anonymous-list-unauthorized": 401,
    }
    return {
        "status": "authorized_fixture",
        "source": "authorized-acceptance-fixture",
        "fixtureId": FIXTURE_ID,
        "fixtureVersion": FIXTURE_VERSION,
        "caseId": case_id,
        "title": "隔离合成订单列表筛选与详情只读验收",
        "basis": "用户明确授权的隔离合成订单查询范围；不修改业务数据、不支付、不发货、不通知。",
        "authority": "user-authorized-isolated-synthetic-order-query",
        "sourceManifestHash": source_manifest_hash,
        "steps": steps,
        "checks": assertions,
        "intent": intent,
        "assertions": [
            {"id": row["oracle_id"], "basis": "执行前冻结的隔离合成订单契约；" + row["id"],
             "expected": expected[row["id"]]}
            for row in assertions
        ],
    }
