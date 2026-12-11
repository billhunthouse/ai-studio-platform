"""多协议适配层：协议注册、HTTP 兼容与 WebSocket 单请求单响应。"""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager

from websockets.sync.server import serve

from app import protocols
from app.protocols import websocket_adapter


@contextmanager
def _ws_echo():
    def handler(socket) -> None:
        message = socket.recv()
        socket.send(json.dumps({"code": 0, "echo": json.loads(message), "msg": "ok"}))

    with serve(handler, "127.0.0.1", 0) as server:
        port = server.socket.getsockname()[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield port
        finally:
            server.shutdown()


def test_registry_lists_http_and_websocket() -> None:
    keys = {item["key"] for item in protocols.list_protocols()}
    assert {"http", "websocket"} <= keys
    assert protocols.get("websocket") is not None


def test_protocol_dispatch_by_case() -> None:
    http_case = {"relatedApi": "GET /admin/warehouses"}
    ws_case = {"protocol": "websocket", "relatedApi": "WS ws://127.0.0.1:9/ws"}
    assert protocols.for_case(http_case).key == "http"
    assert protocols.for_case(ws_case).key == "websocket"


def test_websocket_unary_echo() -> None:
    def handler(socket) -> None:
        message = socket.recv()
        socket.send(json.dumps({"code": 0, "echo": json.loads(message), "msg": "ok"}))

    with serve(handler, "127.0.0.1", 0) as server:
        port = server.socket.getsockname()[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            outcome = websocket_adapter.PLUGIN.invoke({
                "protocol": "websocket",
                "relatedApi": f"WS ws://127.0.0.1:{port}/ws",
                "requestBody": {"type": "ping", "id": 1},
                "assertions": [
                    {"type": "JSONPath", "expression": "$.code", "expected": "0"},
                    {"type": "JSONPath", "expression": "$.echo.id", "expected": "1"},
                ],
                "auth": "none",
            })
        finally:
            server.shutdown()

    assert outcome["verdict"] == "通过"
    assert outcome["protocol"] == "websocket"
    assert outcome["status"] == 101
    assert json.loads(outcome["response"]["body"])["echo"]["type"] == "ping"
    assert outcome["assertionResults"][0]["pass"] is True


def test_websocket_connect_failure_is_not_fake_pass() -> None:
    outcome = websocket_adapter.PLUGIN.invoke({
        "protocol": "websocket",
        "relatedApi": "WS ws://127.0.0.1:1/ws",
        "requestBody": {"type": "ping"},
        "assertions": [],
        "auth": "none",
    })
    assert outcome["verdict"] == "无法执行"
    assert "WebSocket" in outcome["detail"]


def test_debug_send_websocket(app_client, admin_headers) -> None:
    with _ws_echo() as port:
        response = app_client.post("/api/v1/api-defs/send", headers=admin_headers, json={
            "protocol": "websocket",
            "url": f"ws://127.0.0.1:{port}/ws",
            "body": json.dumps({"type": "ping", "id": 7}),
            "assertions": [{"type": "JSONPath", "expression": "$.echo.id", "expected": "7"}],
        })
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == 101
    assert data["assertionsPassed"] == 1
    assert data["protocol"] == "websocket"


def test_suite_runs_websocket_case(app_client, admin_headers) -> None:
    import time

    case_id = suite_id = ""
    try:
        with _ws_echo() as port:
            case = app_client.post("/api/v1/testcases", headers=admin_headers, json={
                "title": "WS 套件回显", "module": "WebSocket", "type": "正向", "priority": "P1",
                "source": "手工", "owner": "张伟", "caseType": "api", "protocol": "websocket",
                "relatedApi": f"WS ws://127.0.0.1:{port}/ws",
                "requestBody": {"type": "ping", "id": 9},
                "assertions": [{"type": "JSONPath", "expression": "$.echo.id", "expected": "9"}],
            }).json()["data"]
            case_id = case["id"]
            suite = app_client.post("/api/v1/api-suites", headers=admin_headers, json={
                "name": "WS 套件", "cron": "0 2 * * *", "count": 0, "caseIds": [case_id],
            }).json()["data"]
            suite_id = suite["id"]
            task = app_client.post(f"/api/v1/api-suites/{suite_id}/run", headers=admin_headers).json()["data"]
            for _ in range(60):
                task = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
                if task["status"] != "进行中":
                    break
                time.sleep(0.2)
        reports = app_client.get(f"/api/v1/api-reports?suiteId={suite_id}", headers=admin_headers).json()["data"]
        report = next(item for item in reports if item.get("suiteId") == suite_id)
        assert report["passed"] == 1
        assert report["details"][0]["caseId"] == case_id
    finally:
        if suite_id:
            app_client.delete(f"/api/v1/api-suites/{suite_id}", headers=admin_headers)
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)
        for report in app_client.get("/api/v1/api-reports", headers=admin_headers).json().get("data", []):
            if report.get("suiteId") == suite_id:
                app_client.post("/api/v1/api-reports/batch-delete", headers=admin_headers,
                                json={"ids": [report["id"]]})


def test_websocket_case_run(app_client, admin_headers) -> None:
    case_id = ""
    try:
        with _ws_echo() as port:
            case = app_client.post("/api/v1/testcases", headers=admin_headers, json={
                "title": "WS 回显", "module": "WebSocket", "type": "正向", "priority": "P1",
                "source": "手工", "owner": "张伟", "caseType": "api", "protocol": "websocket",
                "relatedApi": f"WS ws://127.0.0.1:{port}/ws",
                "requestBody": {"type": "ping", "id": 8},
                "assertions": [{"type": "JSONPath", "expression": "$.echo.id", "expected": "8"}],
            }).json()["data"]
            case_id = case["id"]
            assert case["protocol"] == "websocket"
            report = app_client.post(f"/api/v1/testcases/{case['id']}/run",
                                     headers=admin_headers, json={}).json()["data"]
        assert report["verdict"] == "通过", report
        assert report["mode"] == "websocket"
    finally:
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)
