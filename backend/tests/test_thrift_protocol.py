"""Thrift IDL 适配器：动态加载 IDL、参数转换、调试与用例执行。"""
from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
from contextlib import contextmanager

import thriftpy2
from thriftpy2.protocol import TBinaryProtocolFactory
from thriftpy2.rpc import make_server
from thriftpy2.transport import TFramedTransportFactory

from app.protocols import thrift_adapter

_IDL = '''namespace py demo
struct EchoRequest { 1: string message, 2: i32 id }
struct EchoResponse { 1: string message, 2: i32 id }
service EchoService { EchoResponse echo(1: EchoRequest request) }
'''


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@contextmanager
def _thrift_server():
    with tempfile.NamedTemporaryFile("w", suffix=".thrift", delete=False) as handle:
        handle.write(_IDL)
        path = handle.name
    try:
        module = thriftpy2.load(path, module_name="thrift_test_thrift")
    finally:
        os.unlink(path)

    class Handler:
        def echo(self, request):
            return module.EchoResponse(message=request.message, id=request.id + 1)

    port = _free_port()
    server = make_server(module.EchoService, Handler(), host="127.0.0.1", port=port,
                         trans_factory=TFramedTransportFactory(),
                         proto_factory=TBinaryProtocolFactory())
    thread = threading.Thread(target=server.serve, daemon=True)
    thread.start()
    time.sleep(0.2)
    try:
        yield port
    finally:
        server.close()


def test_thrift_idl_unary() -> None:
    with _thrift_server() as port:
        outcome = thrift_adapter.PLUGIN.invoke({
            "protocol": "thrift", "target": f"127.0.0.1:{port}",
            "operation": "EchoService.echo", "thriftIdl": _IDL,
            "requestBody": {"request": {"message": "hi", "id": 1}},
            "assertions": [
                {"type": "Thrift状态", "expression": "-", "expected": "OK"},
                {"type": "JSONPath", "expression": "$.id", "expected": "2"},
            ],
        })
    assert outcome["verdict"] == "通过", outcome
    assert outcome["statusText"] == "OK"
    assert json.loads(outcome["response"]["body"])["message"] == "hi"


def test_thrift_single_arg_direct_fields() -> None:
    with _thrift_server() as port:
        outcome = thrift_adapter.PLUGIN.invoke({
            "protocol": "thrift", "target": f"127.0.0.1:{port}",
            "operation": "EchoService.echo", "thriftIdl": _IDL,
            "requestBody": {"message": "direct", "id": 9},
            "assertions": [{"type": "JSONPath", "expression": "$.id", "expected": "10"}],
        })
    assert outcome["verdict"] == "通过", outcome


def test_thrift_debug_send(app_client, admin_headers) -> None:
    with _thrift_server() as port:
        response = app_client.post("/api/v1/api-defs/send", headers=admin_headers, json={
            "protocol": "thrift", "url": f"127.0.0.1:{port}", "operation": "EchoService.echo",
            "proto": _IDL, "body": json.dumps({"request": {"message": "debug", "id": 3}}),
            "assertions": [
                {"type": "Thrift状态", "expression": "-", "expected": "OK"},
                {"type": "JSONPath", "expression": "$.id", "expected": "4"},
            ],
        })
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["protocol"] == "thrift"
    assert data["status"] == 0
    assert data["assertionsPassed"] == 2


def test_thrift_case_run(app_client, admin_headers) -> None:
    case_id = ""
    try:
        with _thrift_server() as port:
            case = app_client.post("/api/v1/testcases", headers=admin_headers, json={
                "title": "Thrift 回显", "module": "Thrift", "type": "正向", "priority": "P1",
                "source": "手工", "owner": "张伟", "caseType": "api", "protocol": "thrift",
                "target": f"127.0.0.1:{port}", "operation": "EchoService.echo",
                "thriftIdl": _IDL, "thriftTransport": "framed", "thriftProtocol": "binary",
                "relatedApi": f"THRIFT 127.0.0.1:{port}/EchoService.echo",
                "requestBody": {"request": {"message": "case", "id": 5}},
                "assertions": [{"type": "JSONPath", "expression": "$.id", "expected": "6"}],
            }).json()["data"]
            case_id = case["id"]
            report = app_client.post(f"/api/v1/testcases/{case_id}/run",
                                     headers=admin_headers, json={}).json()["data"]
        assert report["verdict"] == "通过", report
        assert report["mode"] == "thrift"
    finally:
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)
