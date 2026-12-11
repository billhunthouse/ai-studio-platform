"""Thrift IDL 适配器：thriftpy2 动态加载 IDL，调用 unary 服务方法。"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import time
from typing import Any

from .. import case_runner
from .base import normalize_outcome, protocol_of

_MODULE_CACHE: dict[str, Any] = {}


def _target(case: dict[str, Any]) -> str:
    raw = str(case.get("target") or case.get("relatedApi") or "").strip()
    if raw.upper().startswith("THRIFT "):
        raw = raw[7:].strip()
    for scheme in ("thrift://", "thrifts://"):
        if raw.lower().startswith(scheme):
            raw = raw[len(scheme):]
    if "/" in raw:
        raw = raw.split("/", 1)[0]
    return raw


def _operation(case: dict[str, Any]) -> str:
    operation = str(case.get("operation") or "").strip().lstrip("/")
    if operation:
        return operation
    raw = str(case.get("relatedApi") or "").strip()
    if raw.upper().startswith("THRIFT "):
        rest = raw[7:].strip()
        if "/" in rest:
            return rest.split("/", 1)[1].lstrip("/")
    return ""


def _idl(case: dict[str, Any]) -> str:
    return str(case.get("thriftIdl") or case.get("contractText") or "")


def _payload(case: dict[str, Any]) -> dict[str, Any]:
    raw = case.get("requestBody")
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"请求参数不是合法 JSON：{exc}") from exc
    if raw is None:
        return {}
    if isinstance(raw, list):
        raise ValueError("Thrift unary 只接受一个参数对象")
    if not isinstance(raw, dict):
        raise ValueError("Thrift 请求参数必须是 JSON 对象")
    return raw


def _load_idl(source: str) -> Any:
    import thriftpy2
    digest = hashlib.sha1(source.encode("utf-8")).hexdigest()[:12]
    key = f"thrift_{digest}"
    if key in _MODULE_CACHE:
        return _MODULE_CACHE[key]
    with tempfile.NamedTemporaryFile("w", suffix=".thrift", delete=False, encoding="utf-8") as handle:
        handle.write(source)
        path = handle.name
    try:
        module = thriftpy2.load(path, module_name=f"{key}_thrift")
    finally:
        os.unlink(path)
    _MODULE_CACHE[key] = module
    return module


def _coerce(value: Any, ttype: int, info: Any) -> Any:
    from thriftpy2 import thrift

    if value is None:
        return None
    if ttype == thrift.TType.STRUCT:
        if not isinstance(value, dict):
            raise ValueError(f"结构体字段需要 JSON 对象，实际为 {type(value).__name__}")
        return _make_struct(info, value)
    if ttype in (thrift.TType.LIST, thrift.TType.SET):
        elem_type, elem_info = info
        if not isinstance(value, (list, tuple)):
            raise ValueError("列表字段需要 JSON 数组")
        return [_coerce(item, elem_type, elem_info) for item in value]
    if ttype == thrift.TType.MAP:
        key_type, val_info = info
        val_type, val_detail = val_info if isinstance(val_info, tuple) else (None, None)
        if not isinstance(value, dict):
            raise ValueError("Map 字段需要 JSON 对象")
        return {_coerce(key, key_type, None): _coerce(item, val_type, val_detail)
                for key, item in value.items()}
    if isinstance(value, str) and hasattr(info, "_NAMES_TO_VALUES"):
        return info._NAMES_TO_VALUES.get(value, value)
    return value


def _make_struct(cls: Any, data: dict[str, Any]) -> Any:
    kwargs: dict[str, Any] = {}
    for spec in (getattr(cls, "thrift_spec", None) or {}).values():
        field_type, field_name, field_info = spec[0], spec[1], spec[2]
        if field_name in data:
            kwargs[field_name] = _coerce(data[field_name], field_type, field_info)
    return cls(**kwargs)


def _to_json(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return base64.b64encode(value).decode("ascii")
    if isinstance(value, (list, tuple, set)):
        return [_to_json(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _to_json(item) for key, item in value.items()}
    spec = getattr(value, "thrift_spec", None)
    if spec:
        return {item[1]: _to_json(getattr(value, item[1], None))
                for item in spec.values() if item[1]}
    return str(value)


def _factories(case: dict[str, Any]):
    from thriftpy2.protocol import TBinaryProtocolFactory, TCompactProtocolFactory
    from thriftpy2.transport import TBufferedTransportFactory, TFramedTransportFactory

    transport = str(case.get("thriftTransport") or "framed").lower()
    protocol = str(case.get("thriftProtocol") or "binary").lower()
    trans_factory = TBufferedTransportFactory() if transport == "buffered" else TFramedTransportFactory()
    proto_factory = TCompactProtocolFactory() if protocol == "compact" else TBinaryProtocolFactory()
    return trans_factory, proto_factory


class ThriftAdapter:
    key = "thrift"
    label = "Thrift"

    def available(self) -> bool:
        try:
            import thriftpy2  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    def supports(self, case: dict[str, Any]) -> bool:
        return protocol_of(case) == "thrift" and bool(_target(case)) and bool(_operation(case))

    def invoke(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        try:
            import thriftpy2
            from thriftpy2.rpc import make_client
            from thriftpy2.thrift import TApplicationException
        except Exception:  # noqa: BLE001
            return normalize_outcome({
                "verdict": "无法执行", "detail": "Thrift 依赖未安装（thriftpy2）",
                "request": None, "actual": {"http": 0, "code": None, "msg": "依赖缺失"},
                "response": None, "assertionResults": [], "execLog": [], "elapsedMs": 0,
            }, self.key)

        target = _target(case)
        operation = _operation(case)
        idl = _idl(case)
        request_doc = {"method": "THRIFT", "path": operation, "query": "",
                       "body": case.get("requestBody"), "headers": {}}
        if not idl.strip():
            return normalize_outcome({
                "verdict": "无法执行", "detail": "Thrift 调用需要上传 .thrift IDL",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": "缺少 IDL"},
                "response": None, "assertionResults": [], "execLog": [], "elapsedMs": 0,
            }, self.key)
        host, sep, port_text = target.rpartition(":")
        if not sep or not host or not port_text.isdigit():
            return normalize_outcome({
                "verdict": "无法执行", "detail": "Thrift 目标需为 host:port",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": "目标非法"},
                "response": None, "assertionResults": [], "execLog": [], "elapsedMs": 0,
            }, self.key)
        try:
            payload = _payload(case)
        except ValueError as exc:
            return normalize_outcome({
                "verdict": "无法执行", "detail": str(exc), "request": request_doc,
                "actual": {"http": 0, "code": None, "msg": str(exc)},
                "response": None, "assertionResults": [], "execLog": [str(exc)], "elapsedMs": 0,
            }, self.key)
        parts = [part for part in re.split(r"[./]", operation) if part]
        if len(parts) < 2:
            return normalize_outcome({
                "verdict": "无法执行", "detail": "operation 需为 Service.Method",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": "operation 非法"},
                "response": None, "assertionResults": [], "execLog": [], "elapsedMs": 0,
            }, self.key)
        service_name, method_name = parts[-2], parts[-1]
        timeout = float(ctx.get("timeout") or case.get("timeoutSeconds") or 8)
        started = time.perf_counter()
        exec_log = [f"→ Thrift {target} {operation}", f"  IDL {len(idl)} 字符"]
        client = None
        try:
            module = _load_idl(idl)
            service = getattr(module, service_name, None)
            if service is None:
                raise ValueError(f"IDL 中不存在服务 {service_name}")
            if method_name not in getattr(service, "thrift_services", ()):
                raise ValueError(f"服务 {service_name} 不存在方法 {method_name}")
            args_cls = getattr(service, f"{method_name}_args")
            arg_specs = list((getattr(args_cls, "thrift_spec", None) or {}).values())
            arg_names = [spec[1] for spec in arg_specs]
            if not arg_names:
                raw_args: dict[str, Any] = {}
            elif any(key in arg_names for key in payload):
                raw_args = payload
            elif len(arg_names) == 1:
                raw_args = {arg_names[0]: payload}
            else:
                raise ValueError(f"参数需按名称提供：{', '.join(arg_names)}")
            kwargs = {}
            for spec in arg_specs:
                field_type, field_name, field_info = spec[0], spec[1], spec[2]
                if field_name in raw_args:
                    kwargs[field_name] = _coerce(raw_args[field_name], field_type, field_info)
            trans_factory, proto_factory = _factories(case)
            client = make_client(service, host=host, port=int(port_text),
                                 timeout=int(timeout * 1000),
                                 trans_factory=trans_factory, proto_factory=proto_factory)
            response = getattr(client, method_name)(**kwargs)
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            response_json = _to_json(response)
            assertions = case.get("assertions") or []
            assertion_results = case_runner.evaluate_assertions(
                assertions, 0, {}, response_json if isinstance(response_json, dict) else {"result": response_json},
                elapsed_ms, status_text="OK")
            passed = sum(1 for item in assertion_results if item.get("pass"))
            if assertions:
                verdict = "通过" if passed == len(assertion_results) else "不符"
                detail = "" if verdict == "通过" else f"断言未通过 {passed}/{len(assertion_results)}"
            else:
                verdict = "已执行"
                detail = f"Thrift 调用成功（{elapsed_ms}ms）"
            body_text = json.dumps(response_json, ensure_ascii=False)
            exec_log.append(f"← OK {body_text[:160]}（{elapsed_ms}ms）")
            return normalize_outcome({
                "verdict": verdict, "detail": detail, "request": request_doc,
                "actual": {"http": 200, "code": 0, "msg": "OK", "dataPreview": body_text[:300]},
                "response": {"http": 200, "code": 0, "msg": "OK", "body": body_text},
                "assertionResults": assertion_results, "execLog": exec_log,
                "elapsedMs": elapsed_ms,
                "messages": [{"direction": "received", "data": body_text, "atMs": elapsed_ms}],
                "metadata": {}, "status": 0, "statusText": "OK",
                "body": response_json, "raw": {"transport": case.get("thriftTransport") or "framed"},
            }, self.key)
        except Exception as exc:  # noqa: BLE001 —— 连接/IDL/服务异常都作为结论
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            name = type(exc).__name__
            detail = str(exc)
            assertions = case.get("assertions") or []
            assertion_results = case_runner.evaluate_assertions(
                assertions, 1, {}, {"error": detail}, elapsed_ms, status_text="ERROR")
            passed = sum(1 for item in assertion_results if item.get("pass"))
            if assertions:
                verdict = "通过" if passed == len(assertion_results) else "不符"
            else:
                verdict = "无法执行" if name in ("TTransportException", "TSocket") else "不符"
            exec_log.append(f"← {name}: {detail[:160]}")
            return normalize_outcome({
                "verdict": verdict, "detail": f"Thrift {name}：{detail}",
                "request": request_doc,
                "actual": {"http": 500, "code": 1, "msg": detail[:200]},
                "response": {"http": 500, "code": 1, "msg": detail,
                             "body": json.dumps({"error": detail}, ensure_ascii=False)},
                "assertionResults": assertion_results, "execLog": exec_log,
                "elapsedMs": elapsed_ms, "messages": [],
                "status": 1, "statusText": "ERROR", "metadata": {},
            }, self.key)
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:  # noqa: BLE001
                    pass


PLUGIN = ThriftAdapter()
