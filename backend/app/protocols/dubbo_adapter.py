"""Dubbo 泛化调用适配器：通过 Java sidecar 的 HTTP /invoke 接口执行。"""
from __future__ import annotations

import json
import time
from typing import Any

from .. import case_runner
from .base import normalize_outcome, protocol_of


def _sidecar_url(case: dict[str, Any]) -> str:
    raw = str(case.get("target") or case.get("relatedApi") or "").strip()
    if raw.upper().startswith("DUBBO "):
        raw = raw[6:].strip()
    if "/" in raw and "#" in raw:
        raw = raw.split("/", 1)[0]
    return raw.rstrip("/")


def _interface(case: dict[str, Any]) -> str:
    return str(case.get("dubboInterface") or "").strip()


def _method(case: dict[str, Any]) -> str:
    return str(case.get("dubboMethod") or "").strip()


def _operation(case: dict[str, Any]) -> str:
    iface, method = _interface(case), _method(case)
    return f"{iface}#{method}" if iface and method else ""


def _parameter_types(case: dict[str, Any], from_body: Any = None) -> list[str]:
    raw = case.get("dubboParameterTypes")
    if raw is None and isinstance(from_body, dict):
        raw = from_body.get("parameterTypes")
    if isinstance(raw, str):
        return [item.strip() for item in raw.split(",") if item.strip()]
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    return []


def _args(case: dict[str, Any]) -> tuple[list[Any], dict[str, Any]]:
    raw = case.get("requestBody")
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            raw = {}
        else:
            try:
                raw = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"参数不是合法 JSON：{exc}") from exc
    if raw is None:
        raw = {}
    if isinstance(raw, list):
        return raw, {}
    if not isinstance(raw, dict):
        raise ValueError("Dubbo 参数必须是 JSON 数组或对象")
    if isinstance(raw.get("args"), list):
        return list(raw["args"]), raw
    return [raw], raw


class DubboAdapter:
    key = "dubbo"
    label = "Dubbo"

    def available(self) -> bool:
        return True  # sidecar 通过 HTTP 调用，无额外 Python 依赖

    def supports(self, case: dict[str, Any]) -> bool:
        return (protocol_of(case) == "dubbo" and bool(_sidecar_url(case))
                and bool(_interface(case)) and bool(_method(case)))

    def invoke(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        url = _sidecar_url(case)
        iface, method = _interface(case), _method(case)
        operation = _operation(case)
        timeout = float(ctx.get("timeout") or case.get("timeoutSeconds") or 8)
        request_doc = {"method": "DUBBO", "path": operation, "query": "",
                       "body": case.get("requestBody"), "headers": {}}
        if not url or not iface or not method:
            return normalize_outcome({
                "verdict": "无法执行",
                "detail": "Dubbo 调用需要 sidecar 地址、接口名与方法名",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": "配置不完整"},
                "response": None, "assertionResults": [], "execLog": [], "elapsedMs": 0,
            }, self.key)
        try:
            args, body_extra = _args(case)
        except ValueError as exc:
            return normalize_outcome({
                "verdict": "无法执行", "detail": str(exc), "request": request_doc,
                "actual": {"http": 0, "code": None, "msg": str(exc)},
                "response": None, "assertionResults": [], "execLog": [str(exc)], "elapsedMs": 0,
            }, self.key)
        parameter_types = _parameter_types(case, body_extra)
        if parameter_types and len(parameter_types) != len(args):
            return normalize_outcome({
                "verdict": "无法执行",
                "detail": f"参数类型数量 {len(parameter_types)} 与参数数量 {len(args)} 不一致",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": "参数类型不匹配"},
                "response": None, "assertionResults": [], "execLog": [], "elapsedMs": 0,
            }, self.key)
        payload = {
            "registry": str(case.get("dubboRegistry") or ""),
            "interface": iface,
            "method": method,
            "parameterTypes": parameter_types,
            "args": args,
            "group": str(case.get("dubboGroup") or ""),
            "version": str(case.get("dubboVersion") or ""),
            "timeoutMs": int(timeout * 1000),
        }
        headers = dict(case.get("requestHeaders") or {})
        token = str(case.get("dubboToken") or "")
        if token:
            headers.setdefault("X-Sidecar-Token", token)
        endpoint = url if url.endswith("/invoke") else f"{url}/invoke"
        request_doc = {"method": "DUBBO", "path": endpoint, "query": "",
                       "body": payload, "headers": {"X-Sidecar-Token": "****"} if token else {}}
        started = time.perf_counter()
        exec_log = [f"→ Dubbo sidecar {endpoint}", f"  {iface}#{method} args={json.dumps(args, ensure_ascii=False)[:120]}"]
        try:
            import httpx
            with httpx.Client(timeout=timeout) as client:
                response = client.post(endpoint, json=payload, headers=headers)
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            try:
                data = response.json()
            except Exception:  # noqa: BLE001
                data = {"code": response.status_code, "message": response.text[:200], "data": None}
            code = int(data.get("code") or 0) if isinstance(data, dict) else 0
            message = str(data.get("message") or data.get("msg") or "") if isinstance(data, dict) else ""
            success = response.status_code < 400 and code == 0
            result = data.get("data") if isinstance(data, dict) else data
            if success:
                body_text = json.dumps(result, ensure_ascii=False)
                assertion_resp = result if isinstance(result, dict) else {"result": result}
                assertions = case.get("assertions") or []
                assertion_results = case_runner.evaluate_assertions(
                    assertions, 0, {}, assertion_resp, elapsed_ms, status_text="OK")
                passed = sum(1 for item in assertion_results if item.get("pass"))
                if assertions:
                    verdict = "通过" if passed == len(assertion_results) else "不符"
                    detail = "" if verdict == "通过" else f"断言未通过 {passed}/{len(assertion_results)}"
                else:
                    verdict = "已执行"
                    detail = f"Dubbo 调用成功（{elapsed_ms}ms）"
                exec_log.append(f"← OK {body_text[:160]}（{elapsed_ms}ms）")
                return normalize_outcome({
                    "verdict": verdict, "detail": detail, "request": request_doc,
                    "actual": {"http": 200, "code": 0, "msg": message or "OK",
                               "dataPreview": body_text[:300]},
                    "response": {"http": 200, "code": 0, "msg": message or "OK", "body": body_text},
                    "assertionResults": assertion_results, "execLog": exec_log,
                    "elapsedMs": elapsed_ms,
                    "messages": [{"direction": "received", "data": body_text, "atMs": elapsed_ms}],
                    "metadata": {}, "status": 0, "statusText": "OK",
                    "body": result, "raw": {"sidecar": endpoint},
                }, self.key)
            detail = message or f"sidecar HTTP {response.status_code} code={code}"
            assertions = case.get("assertions") or []
            assertion_results = case_runner.evaluate_assertions(
                assertions, code or response.status_code, {}, {"error": detail}, elapsed_ms,
                status_text="ERROR")
            passed = sum(1 for item in assertion_results if item.get("pass"))
            if assertions:
                verdict = "通过" if passed == len(assertion_results) else "不符"
            else:
                verdict = "无法执行" if response.status_code >= 500 else "不符"
            exec_log.append(f"← ERROR code={code} {detail[:160]}")
            return normalize_outcome({
                "verdict": verdict, "detail": f"Dubbo 调用失败：{detail}",
                "request": request_doc,
                "actual": {"http": response.status_code, "code": code or 1, "msg": detail[:200]},
                "response": {"http": response.status_code, "code": code or 1, "msg": detail,
                             "body": json.dumps({"error": detail}, ensure_ascii=False)},
                "assertionResults": assertion_results, "execLog": exec_log,
                "elapsedMs": elapsed_ms, "messages": [],
                "status": code or response.status_code, "statusText": "ERROR", "metadata": {},
            }, self.key)
        except Exception as exc:  # noqa: BLE001 —— sidecar 不可达/响应异常属于结论
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            return normalize_outcome({
                "verdict": "无法执行", "detail": f"Dubbo sidecar 调用失败：{exc}",
                "request": request_doc,
                "actual": {"http": 0, "code": None, "msg": str(exc)[:200]},
                "response": None, "assertionResults": [], "execLog": exec_log + [f"× {exc}"],
                "elapsedMs": elapsed_ms, "messages": [],
            }, self.key)


PLUGIN = DubboAdapter()
