"""gRPC unary 适配器：反射或 proto 文件解析，发送一元调用并归一结果。"""
from __future__ import annotations

import base64
import json
import os
import tempfile
import time
from typing import Any

from .. import case_runner
from .base import normalize_outcome, protocol_of


def _target(case: dict[str, Any]) -> str:
    raw = str(case.get("target") or case.get("relatedApi") or "").strip()
    if raw.upper().startswith("GRPC "):
        raw = raw[5:].strip()
    if raw.lower().startswith("grpc://"):
        raw = raw[7:]
    elif raw.lower().startswith("grpcs://"):
        raw = raw[8:]
    # relatedApi 可能是 host:port/package.Service/Method；target 只保留 host:port
    if "/" in raw:
        raw = raw.split("/", 1)[0]
    return raw


def _secure(case: dict[str, Any]) -> bool:
    raw = str(case.get("target") or case.get("relatedApi") or "").lower()
    return raw.startswith("grpcs://") or bool(case.get("grpcSecure"))


def _operation(case: dict[str, Any]) -> str:
    operation = str(case.get("operation") or "").strip().lstrip("/")
    if operation:
        return operation
    raw = str(case.get("relatedApi") or "").strip()
    if raw.upper().startswith("GRPC "):
        rest = raw[5:].strip()
        if "/" in rest:
            return rest.split("/", 1)[1].lstrip("/")
    return ""


def _payload(case: dict[str, Any]) -> Any:
    raw = case.get("requestBody")
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"请求消息不是合法 JSON：{exc}") from exc
    if raw is None:
        return {}
    if not isinstance(raw, (dict, list)):
        raise ValueError("gRPC 请求消息必须是 JSON 对象或数组")
    return raw


def _request_messages(case: dict[str, Any]) -> list[dict[str, Any]]:
    declared = case.get("requestMessages")
    if isinstance(declared, list):
        messages = declared
    else:
        payload = _payload(case)
        messages = payload if isinstance(payload, list) else [payload]
    out: list[dict[str, Any]] = []
    for item in messages:
        if isinstance(item, str):
            try:
                item = json.loads(item)
            except json.JSONDecodeError as exc:
                raise ValueError(f"流式消息不是合法 JSON：{exc}") from exc
        if not isinstance(item, dict):
            raise ValueError("每条 gRPC 消息必须是 JSON 对象")
        out.append(item)
    return out or [{}]


def _message_dict(message: Any) -> dict[str, Any]:
    from google.protobuf import json_format
    try:
        return json_format.MessageToDict(
            message, preserving_proto_field_name=True,
            always_print_fields_with_no_presence=True)
    except TypeError:
        return json_format.MessageToDict(
            message, preserving_proto_field_name=True,
            including_default_value_fields=True)


def _call_metadata(call: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        for key, value in (call.initial_metadata() or []):
            out[str(key)] = _metadata_value(value)
        for key, value in (call.trailing_metadata() or []):
            out[str(key)] = _metadata_value(value)
    except Exception:  # noqa: BLE001
        pass
    return out


def _add_file(pool, fd, files: dict[str, Any], added: set[str]) -> None:
    if fd.name in added:
        return
    from google.protobuf import descriptor_pool
    for dep in fd.dependency:
        if dep in added:
            continue
        if dep in files:
            _add_file(pool, files[dep], files, added)
            continue
        try:
            builtin = descriptor_pool.Default().FindFileByName(dep)
        except KeyError as exc:
            raise ValueError(f"proto 依赖缺失：{dep}") from exc
        _add_builtin(pool, builtin, added)
    pool.AddSerializedFile(fd.SerializeToString())
    added.add(fd.name)


def _add_builtin(pool, fd, added: set[str]) -> None:
    if fd.name in added:
        return
    for dep in fd.dependencies:
        _add_builtin(pool, dep, added)
    pool.AddSerializedFile(fd.serialized_pb)
    added.add(fd.name)


def _pool_from_files(files: list) -> Any:
    from google.protobuf import descriptor_pool
    pool = descriptor_pool.DescriptorPool()
    by_name = {fd.name: fd for fd in files}
    added: set[str] = set()
    for fd in files:
        _add_file(pool, fd, by_name, added)
    return pool


def _pool_from_proto(source: str) -> Any:
    from grpc_tools import protoc
    from google.protobuf import descriptor_pb2

    if not str(source or "").strip():
        raise ValueError("proto 内容为空")
    with tempfile.TemporaryDirectory() as tmp:
        proto_path = os.path.join(tmp, "contract.proto")
        out_path = os.path.join(tmp, "descriptor.pb")
        with open(proto_path, "w", encoding="utf-8") as handle:
            handle.write(source)
        import grpc_tools
        include = os.path.join(os.path.dirname(grpc_tools.__file__), "_proto")
        code = protoc.main([
            "protoc", f"-I{tmp}", f"-I{include}",
            f"--descriptor_set_out={out_path}", "--include_imports", proto_path,
        ])
        if code != 0:
            raise ValueError("proto 编译失败，请检查语法与 import 路径")
        payload = descriptor_pb2.FileDescriptorSet()
        with open(out_path, "rb") as handle:
            payload.ParseFromString(handle.read())
        return _pool_from_files(list(payload.file))


def _pool_from_reflection(target: str, service: str, timeout: float, secure: bool) -> Any:
    import grpc
    from google.protobuf import descriptor_pb2
    from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc

    channel = _channel(target, secure)
    try:
        stub = reflection_pb2_grpc.ServerReflectionStub(channel)
        files: dict[str, Any] = {}

        def collect(response) -> None:
            if response.HasField("file_descriptor_response"):
                for raw in response.file_descriptor_response.file_descriptor_proto:
                    fd = descriptor_pb2.FileDescriptorProto()
                    fd.ParseFromString(raw)
                    files[fd.name] = fd
            elif response.HasField("error_response"):
                raise ValueError(response.error_response.error_message)

        request = reflection_pb2.ServerReflectionRequest(file_containing_symbol=service)
        for response in stub.ServerReflectionInfo(iter([request]), timeout=timeout):
            collect(response)
        for _ in range(6):
            missing = {dep for fd in files.values() for dep in fd.dependency if dep not in files}
            if not missing:
                break
            for name in missing:
                req = reflection_pb2.ServerReflectionRequest(file_by_filename=name)
                for response in stub.ServerReflectionInfo(iter([req]), timeout=timeout):
                    collect(response)
    finally:
        channel.close()
    if not files:
        raise ValueError("服务未返回 proto 描述，请开启 server reflection 或上传 proto 文件")
    return _pool_from_files(list(files.values()))


def _channel(target: str, secure: bool):
    import grpc
    if secure:
        return grpc.secure_channel(target, grpc.ssl_channel_credentials())
    return grpc.insecure_channel(target)


def _message_class(descriptor) -> Any:
    from google.protobuf import message_factory
    try:
        return message_factory.GetMessageClass(descriptor)
    except AttributeError:  # 旧版 protobuf
        return message_factory.MessageFactory().GetPrototype(descriptor)


def _metadata_value(value: Any) -> Any:
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return base64.b64encode(value).decode("ascii")
    return value


class GrpcAdapter:
    key = "grpc"
    label = "gRPC"

    def available(self) -> bool:
        try:
            import grpc  # noqa: F401
            import grpc_reflection  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    def supports(self, case: dict[str, Any]) -> bool:
        return protocol_of(case) == "grpc" and bool(_target(case)) and bool(_operation(case))

    def invoke(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        try:
            import grpc
        except Exception:  # noqa: BLE001
            return normalize_outcome({
                "verdict": "无法执行", "detail": "gRPC 依赖未安装（grpcio / grpcio-reflection）",
                "request": None, "actual": {"http": 0, "code": None, "msg": "依赖缺失"},
                "response": None, "assertionResults": [], "execLog": [], "elapsedMs": 0,
            }, self.key)

        target = _target(case)
        operation = _operation(case)
        try:
            request_payloads = _request_messages(case)
        except ValueError as exc:
            return normalize_outcome({
                "verdict": "无法执行", "detail": str(exc),
                "request": {"method": "GRPC", "path": operation, "body": case.get("requestBody")},
                "actual": {"http": 0, "code": None, "msg": str(exc)},
                "response": None, "assertionResults": [], "execLog": [str(exc)], "elapsedMs": 0,
            }, self.key)
        env = ctx.get("env") or case_runner.DEMO_ENV
        timeout = float(ctx.get("timeout") or case.get("timeoutSeconds") or 8)
        headers = dict(case.get("requestHeaders") or {})
        auth = str(case.get("auth") or "none").lower()
        if auth == "auto":
            auth = "admin"
        if auth == "admin":
            headers.setdefault("authorization", f"Bearer {case_runner.TOKENS.admin(env)}")
        elif auth == "customer":
            headers.setdefault("authorization", f"Bearer {case_runner.TOKENS.c(env)}")
        metadata = [(str(key), str(value)) for key, value in headers.items()]
        request_doc = {
            "method": "GRPC", "path": operation, "query": "",
            "body": request_payloads[0] if len(request_payloads) == 1 else request_payloads,
            "headers": {key: ("Bearer ****" if key.lower() == "authorization" else value)
                        for key, value in headers.items()},
        }
        started = time.perf_counter()
        exec_log = [f"→ gRPC {target} {operation}", f"  metadata: {', '.join(headers) or '（无）'}"]
        service_name, _, method_name = operation.partition("/")
        if not service_name or not method_name:
            return normalize_outcome({
                "verdict": "无法执行", "detail": "operation 需为 package.Service/Method",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": "operation 非法"},
                "response": None, "assertionResults": [], "execLog": exec_log,
                "elapsedMs": 0,
            }, self.key)

        secure = _secure(case)
        channel = _channel(target, secure)
        try:
            grpc.channel_ready_future(channel).result(timeout=timeout)
            proto_source = case.get("grpcProto") or case.get("contractText") or ""
            if isinstance(proto_source, str) and proto_source.strip():
                pool = _pool_from_proto(proto_source)
                exec_log.append("  契约来源: 上传 proto")
            else:
                pool = _pool_from_reflection(target, service_name, timeout, secure)
                exec_log.append("  契约来源: server reflection")
            service = pool.FindServiceByName(service_name)
            method = service.FindMethodByName(method_name)
            request_cls = _message_class(method.input_type)
            response_cls = _message_class(method.output_type)
            from google.protobuf import json_format
            client_streaming = bool(method.client_streaming)
            server_streaming = bool(method.server_streaming)
            if not client_streaming and len(request_payloads) != 1:
                raise ValueError("该 gRPC 方法只接受一条请求消息；多条消息仅用于 client/bidi streaming")
            request_objs = []
            for payload_item in request_payloads:
                message = request_cls()
                json_format.ParseDict(payload_item, message)
                request_objs.append(message)
            call_path = f"/{service_name}/{method_name}"
            kwargs = {
                "request_serializer": lambda message: message.SerializeToString(),
                "response_deserializer": response_cls.FromString,
            }
            if client_streaming and server_streaming:
                stub = channel.stream_stream(call_path, **kwargs)
                call = stub(iter(request_objs), timeout=timeout, metadata=metadata)
                response_dicts = [_message_dict(item) for item in call]
                response_dict = response_dicts[-1] if response_dicts else None
            elif client_streaming:
                stub = channel.stream_unary(call_path, **kwargs)
                response, call = stub.with_call(iter(request_objs), timeout=timeout, metadata=metadata)
                response_dict = _message_dict(response)
                response_dicts = [response_dict]
            elif server_streaming:
                stub = channel.unary_stream(call_path, **kwargs)
                call = stub(request_objs[0], timeout=timeout, metadata=metadata)
                response_dicts = [_message_dict(item) for item in call]
                response_dict = response_dicts[-1] if response_dicts else None
            else:
                stub = channel.unary_unary(call_path, **kwargs)
                response, call = stub.with_call(request_objs[0], timeout=timeout, metadata=metadata)
                response_dict = _message_dict(response)
                response_dicts = [response_dict]
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            metadata_out = _call_metadata(call)
            # server/bidi streaming 返回消息列表；client streaming 仍只有一条响应
            multi_message = bool(server_streaming)
            assertion_resp = ({"messages": response_dicts} if multi_message else (response_dict or {}))
            assertions = case.get("assertions") or []
            assertion_results = case_runner.evaluate_assertions(
                assertions, 0, metadata_out, assertion_resp, elapsed_ms, status_text="OK")
            passed = sum(1 for item in assertion_results if item.get("pass"))
            if assertions:
                verdict = "通过" if passed == len(assertion_results) else "不符"
                detail = "" if verdict == "通过" else f"断言未通过 {passed}/{len(assertion_results)}"
            elif multi_message and not response_dicts:
                verdict = "已执行"
                detail = "gRPC 流结束，未收到消息"
            else:
                verdict = "已执行"
                detail = f"gRPC 调用成功（{elapsed_ms}ms，{len(response_dicts)} 条消息）"
            body_value = response_dicts if multi_message else response_dict
            body_text = json.dumps(body_value, ensure_ascii=False)
            preview = body_text[:300]
            exec_log.append(f"← OK {preview[:160]}（{elapsed_ms}ms，{len(response_dicts)} 条消息）")
            return normalize_outcome({
                "verdict": verdict, "detail": detail,
                "request": request_doc,
                "actual": {"http": 200, "code": 0, "msg": "OK", "dataPreview": preview},
                "response": {"http": 200, "code": 0, "msg": "OK", "body": body_text},
                "assertionResults": assertion_results, "execLog": exec_log,
                "elapsedMs": elapsed_ms,
                "messages": [
                    {"direction": "received", "data": json.dumps(item, ensure_ascii=False), "atMs": elapsed_ms}
                    for item in response_dicts
                ],
                "metadata": metadata_out, "status": 0, "statusText": "OK",
                "body": body_value, "raw": {"metadata": metadata_out,
                                            "clientStreaming": client_streaming,
                                            "serverStreaming": server_streaming},
            }, self.key)
        except grpc.RpcError as exc:
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            code = exc.code()
            name = code.name if code else "UNKNOWN"
            details = exc.details() if hasattr(exc, "details") else str(exc)
            numeric = code.value[0] if code and isinstance(code.value, tuple) else 2
            assertions = case.get("assertions") or []
            assertion_results = case_runner.evaluate_assertions(
                assertions, numeric, {}, {"error": details}, elapsed_ms, status_text=name)
            passed = sum(1 for item in assertion_results if item.get("pass"))
            if assertions:
                verdict = "通过" if passed == len(assertion_results) else "不符"
            else:
                verdict = "无法执行" if name in ("UNAVAILABLE", "DEADLINE_EXCEEDED") else "不符"
            exec_log.append(f"← {name} code={numeric} {details}")
            return normalize_outcome({
                "verdict": verdict, "detail": f"gRPC {name}（{numeric}）：{details}",
                "request": request_doc,
                "actual": {"http": 500, "code": numeric, "msg": details[:200]},
                "response": {"http": 500, "code": numeric, "msg": details,
                             "body": json.dumps({"error": details}, ensure_ascii=False)},
                "assertionResults": assertion_results, "execLog": exec_log,
                "elapsedMs": elapsed_ms, "messages": [],
                "status": numeric, "statusText": name, "metadata": {},
            }, self.key)
        except Exception as exc:  # noqa: BLE001 —— 契约/反射/序列化错误属于结论
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            return normalize_outcome({
                "verdict": "无法执行", "detail": f"gRPC 执行失败：{exc}",
                "request": request_doc,
                "actual": {"http": 0, "code": None, "msg": str(exc)[:200]},
                "response": None, "assertionResults": [], "execLog": exec_log + [f"× {exc}"],
                "elapsedMs": elapsed_ms, "messages": [],
            }, self.key)
        finally:
            channel.close()


PLUGIN = GrpcAdapter()
