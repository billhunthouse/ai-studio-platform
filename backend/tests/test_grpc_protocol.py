"""gRPC unary 适配器：proto 契约与 server reflection 两种来源。"""
from __future__ import annotations

import json
import os
import tempfile
from concurrent import futures
from contextlib import contextmanager

import grpc
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from grpc_reflection.v1alpha import reflection

from app.protocols import grpc_adapter

_PROTO = '''syntax = "proto3";
package demo;
message EchoRequest { string message = 1; int32 id = 2; }
message EchoResponse { string message = 1; int32 id = 2; }
service Echo {
  rpc Echo(EchoRequest) returns (EchoResponse);
  rpc ServerStream(EchoRequest) returns (stream EchoResponse);
  rpc ClientStream(stream EchoRequest) returns (EchoResponse);
  rpc Bidi(stream EchoRequest) returns (stream EchoResponse);
}
'''


def _compile(proto_source: str):
    from grpc_tools import protoc
    import grpc_tools

    with tempfile.TemporaryDirectory() as tmp:
        proto_path = os.path.join(tmp, "demo.proto")
        out_path = os.path.join(tmp, "demo.pb")
        with open(proto_path, "w", encoding="utf-8") as handle:
            handle.write(proto_source)
        include = os.path.join(os.path.dirname(grpc_tools.__file__), "_proto")
        code = protoc.main(["protoc", f"-I{tmp}", f"-I{include}",
                            f"--descriptor_set_out={out_path}", "--include_imports", proto_path])
        assert code == 0
        files = descriptor_pb2.FileDescriptorSet()
        with open(out_path, "rb") as handle:
            files.ParseFromString(handle.read())
    pool = descriptor_pool.DescriptorPool()
    for file_proto in files.file:
        pool.AddSerializedFile(file_proto.SerializeToString())
    return pool


@contextmanager
def _echo_server():
    pool = _compile(_PROTO)
    method = pool.FindServiceByName("demo.Echo").FindMethodByName("Echo")
    request_cls = message_factory.GetMessageClass(method.input_type)
    response_cls = message_factory.GetMessageClass(method.output_type)

    def handler(request, context):
        return response_cls(message=request.message, id=request.id + 1)

    def server_stream(request, context):
        for offset in range(1, 4):
            yield response_cls(message=request.message, id=request.id + offset)

    def client_stream(requests, context):
        total = sum(item.id for item in requests)
        return response_cls(message="sum", id=total)

    def bidi(requests, context):
        for item in requests:
            yield response_cls(message=item.message, id=item.id + 1)

    serializer = lambda message: message.SerializeToString()  # noqa: E731
    generic = grpc.method_handlers_generic_handler("demo.Echo", {
        "Echo": grpc.unary_unary_rpc_method_handler(
            handler, request_deserializer=request_cls.FromString, response_serializer=serializer),
        "ServerStream": grpc.unary_stream_rpc_method_handler(
            server_stream, request_deserializer=request_cls.FromString, response_serializer=serializer),
        "ClientStream": grpc.stream_unary_rpc_method_handler(
            client_stream, request_deserializer=request_cls.FromString, response_serializer=serializer),
        "Bidi": grpc.stream_stream_rpc_method_handler(
            bidi, request_deserializer=request_cls.FromString, response_serializer=serializer),
    })
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    server.add_generic_rpc_handlers((generic,))
    reflection.enable_server_reflection(("demo.Echo",), server, pool=pool)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        yield port
    finally:
        server.stop(0)


def test_grpc_proto_unary() -> None:
    with _echo_server() as port:
        outcome = grpc_adapter.PLUGIN.invoke({
            "protocol": "grpc", "target": f"127.0.0.1:{port}",
            "operation": "demo.Echo/Echo", "grpcProto": _PROTO,
            "requestBody": {"message": "hello", "id": 1},
            "assertions": [
                {"type": "gRPC状态", "expression": "-", "expected": "OK"},
                {"type": "JSONPath", "expression": "$.id", "expected": "2"},
            ],
        })
    assert outcome["verdict"] == "通过", outcome
    assert outcome["statusText"] == "OK"
    assert json.loads(outcome["response"]["body"])["message"] == "hello"


def test_grpc_reflection_unary() -> None:
    with _echo_server() as port:
        outcome = grpc_adapter.PLUGIN.invoke({
            "protocol": "grpc", "target": f"127.0.0.1:{port}",
            "operation": "demo.Echo/Echo",
            "requestBody": {"message": "reflection", "id": 5},
            "assertions": [{"type": "JSONPath", "expression": "$.id", "expected": "6"}],
        })
    assert outcome["verdict"] == "通过", outcome
    assert json.loads(outcome["response"]["body"])["message"] == "reflection"


def test_grpc_debug_send(app_client, admin_headers) -> None:
    with _echo_server() as port:
        response = app_client.post("/api/v1/api-defs/send", headers=admin_headers, json={
            "protocol": "grpc", "url": f"127.0.0.1:{port}", "operation": "demo.Echo/Echo",
            "body": json.dumps({"message": "debug", "id": 7}),
            "assertions": [
                {"type": "gRPC状态", "expression": "-", "expected": "OK"},
                {"type": "JSONPath", "expression": "$.id", "expected": "8"},
            ],
        })
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["protocol"] == "grpc"
    assert data["status"] == 0
    assert data["assertionsPassed"] == 2


def test_grpc_server_streaming() -> None:
    with _echo_server() as port:
        outcome = grpc_adapter.PLUGIN.invoke({
            "protocol": "grpc", "target": f"127.0.0.1:{port}",
            "operation": "demo.Echo/ServerStream", "grpcProto": _PROTO,
            "requestBody": {"message": "stream", "id": 1},
            "assertions": [
                {"type": "消息数量", "expression": "-", "expected": "3"},
                {"type": "JSONPath", "expression": "$.messages[2].id", "expected": "4"},
            ],
        })
    assert outcome["verdict"] == "通过", outcome
    assert len(outcome["messages"]) == 3
    assert json.loads(outcome["response"]["body"])[0]["id"] == 2


def test_grpc_client_streaming() -> None:
    with _echo_server() as port:
        outcome = grpc_adapter.PLUGIN.invoke({
            "protocol": "grpc", "target": f"127.0.0.1:{port}",
            "operation": "demo.Echo/ClientStream", "grpcProto": _PROTO,
            "requestMessages": [{"id": 1}, {"id": 2}, {"id": 3}],
            "assertions": [{"type": "JSONPath", "expression": "$.id", "expected": "6"}],
        })
    assert outcome["verdict"] == "通过", outcome
    assert json.loads(outcome["response"]["body"])["message"] == "sum"


def test_grpc_bidi_streaming() -> None:
    with _echo_server() as port:
        outcome = grpc_adapter.PLUGIN.invoke({
            "protocol": "grpc", "target": f"127.0.0.1:{port}",
            "operation": "demo.Echo/Bidi", "grpcProto": _PROTO,
            "requestMessages": [{"message": "a", "id": 1}, {"message": "b", "id": 2}],
            "assertions": [
                {"type": "消息数量", "expression": "-", "expected": "2"},
                {"type": "JSONPath", "expression": "$.messages[1].id", "expected": "3"},
            ],
        })
    assert outcome["verdict"] == "通过", outcome
    assert [json.loads(item["data"])["id"] for item in outcome["messages"]] == [2, 3]


def test_grpc_case_run(app_client, admin_headers) -> None:
    case_id = ""
    try:
        with _echo_server() as port:
            case = app_client.post("/api/v1/testcases", headers=admin_headers, json={
                "title": "gRPC 回显", "module": "gRPC", "type": "正向", "priority": "P1",
                "source": "手工", "owner": "张伟", "caseType": "api", "protocol": "grpc",
                "operation": "demo.Echo/Echo",
                "relatedApi": f"GRPC 127.0.0.1:{port}/demo.Echo/Echo",
                "target": f"127.0.0.1:{port}",
                "requestBody": {"message": "case", "id": 10},
                "assertions": [{"type": "JSONPath", "expression": "$.id", "expected": "11"}],
            }).json()["data"]
            case_id = case["id"]
            report = app_client.post(f"/api/v1/testcases/{case_id}/run",
                                     headers=admin_headers, json={}).json()["data"]
        assert report["verdict"] == "通过", report
        assert report["mode"] == "grpc"
    finally:
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)


def test_grpc_unavailable_is_not_fake_pass() -> None:
    outcome = grpc_adapter.PLUGIN.invoke({
        "protocol": "grpc", "target": "127.0.0.1:1",
        "operation": "demo.Echo/Echo", "grpcProto": _PROTO,
        "requestBody": {"message": "x"}, "assertions": [],
    })
    assert outcome["verdict"] == "无法执行"
    assert "gRPC" in outcome["detail"]
