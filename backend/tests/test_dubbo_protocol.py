"""Dubbo sidecar 适配器：HTTP 泛化调用契约、调试与用例执行。"""
from __future__ import annotations

import json
import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.protocols import dubbo_adapter

_CALLS: list[dict] = []


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class _SidecarHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        _CALLS.append({"payload": payload, "token": self.headers.get("X-Sidecar-Token")})
        if payload.get("method") == "fail":
            body = {"code": 500, "message": "mock failure", "data": None}
        else:
            body = {
                "code": 0, "message": "success",
                "data": {"interface": payload.get("interface"),
                         "method": payload.get("method"),
                         "args": payload.get("args")},
                "elapsedMs": 3,
            }
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_args) -> None:
        return


@contextmanager
def _sidecar():
    _CALLS.clear()
    port = _free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), _SidecarHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield port
    finally:
        server.shutdown()


def test_dubbo_sidecar_success() -> None:
    with _sidecar() as port:
        outcome = dubbo_adapter.PLUGIN.invoke({
            "protocol": "dubbo", "target": f"http://127.0.0.1:{port}",
            "dubboInterface": "com.demo.UserService", "dubboMethod": "getUser",
            "dubboParameterTypes": ["java.lang.Long"], "dubboGroup": "g1",
            "dubboVersion": "1.0.0", "dubboToken": "secret",
            "requestBody": [1],
            "assertions": [
                {"type": "Dubbo状态", "expression": "-", "expected": "OK"},
                {"type": "JSONPath", "expression": "$.method", "expected": "getUser"},
            ],
        })
    assert outcome["verdict"] == "通过", outcome
    assert outcome["statusText"] == "OK"
    assert _CALLS[0]["token"] == "secret"
    assert _CALLS[0]["payload"]["parameterTypes"] == ["java.lang.Long"]
    assert _CALLS[0]["payload"]["args"] == [1]
    assert _CALLS[0]["payload"]["group"] == "g1"


def test_dubbo_sidecar_failure() -> None:
    with _sidecar() as port:
        outcome = dubbo_adapter.PLUGIN.invoke({
            "protocol": "dubbo", "target": f"http://127.0.0.1:{port}",
            "dubboInterface": "com.demo.UserService", "dubboMethod": "fail",
            "dubboParameterTypes": [], "requestBody": [],
            "assertions": [{"type": "Dubbo状态", "expression": "-", "expected": "ERROR"}],
        })
    assert outcome["verdict"] == "通过"  # 期望 ERROR 的负向断言
    assert outcome["statusText"] == "ERROR"
    assert "mock failure" in outcome["detail"]


def test_dubbo_debug_send(app_client, admin_headers) -> None:
    with _sidecar() as port:
        response = app_client.post("/api/v1/api-defs/send", headers=admin_headers, json={
            "protocol": "dubbo", "url": f"http://127.0.0.1:{port}",
            "dubboInterface": "com.demo.OrderService", "dubboMethod": "getOrder",
            "dubboParameterTypes": ["java.lang.Long"], "body": "[7]",
            "assertions": [{"type": "Dubbo状态", "expression": "-", "expected": "OK"}],
        })
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["protocol"] == "dubbo"
    assert data["status"] == 0
    assert data["assertionsPassed"] == 1


def test_dubbo_case_run(app_client, admin_headers) -> None:
    case_id = ""
    try:
        with _sidecar() as port:
            case = app_client.post("/api/v1/testcases", headers=admin_headers, json={
                "title": "Dubbo 回显", "module": "Dubbo", "type": "正向", "priority": "P1",
                "source": "手工", "owner": "张伟", "caseType": "api", "protocol": "dubbo",
                "target": f"http://127.0.0.1:{port}",
                "dubboInterface": "com.demo.UserService", "dubboMethod": "getUser",
                "dubboParameterTypes": ["java.lang.Long"],
                "relatedApi": f"DUBBO http://127.0.0.1:{port}",
                "requestBody": {"args": [9]},
                "assertions": [{"type": "JSONPath", "expression": "$.args[0]", "expected": "9"}],
            }).json()["data"]
            case_id = case["id"]
            report = app_client.post(f"/api/v1/testcases/{case_id}/run",
                                     headers=admin_headers, json={}).json()["data"]
        assert report["verdict"] == "通过", report
        assert report["mode"] == "dubbo"
    finally:
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)
