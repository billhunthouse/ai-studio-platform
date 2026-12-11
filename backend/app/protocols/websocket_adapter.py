"""WebSocket 适配器（P0）：连接、发送一条消息、接收一条消息、超时关闭。"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any
from urllib.parse import urlparse

from .. import case_runner
from .base import normalize_outcome, protocol_of


def _target(case: dict[str, Any]) -> str:
    raw = str(case.get("target") or case.get("relatedApi") or "").strip()
    if raw.upper().startswith("WS "):
        raw = raw[3:].strip()
    if raw.upper().startswith("WSS "):
        raw = raw[4:].strip()
    return raw


def _payload(case: dict[str, Any]) -> Any:
    raw = case.get("requestBody")
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return raw
    return raw


class WebSocketAdapter:
    key = "websocket"
    label = "WebSocket"

    def available(self) -> bool:
        try:
            import websockets  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    def supports(self, case: dict[str, Any]) -> bool:
        if protocol_of(case) != "websocket":
            return False
        return _target(case).lower().startswith(("ws://", "wss://"))

    def invoke(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        try:
            return asyncio.run(self._invoke(case, **ctx))
        except RuntimeError as exc:
            # 兼容已在事件循环中的调用方
            if "asyncio.run" not in str(exc):
                raise
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(self._invoke(case, **ctx))
            finally:
                loop.close()

    async def _invoke(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        import websockets

        url = _target(case)
        payload = _payload(case)
        env = ctx.get("env") or case_runner.DEMO_ENV
        timeout = float(ctx.get("timeout") or case.get("timeoutSeconds") or 8)
        headers = dict(case.get("requestHeaders") or {})
        auth = str(case.get("auth") or "none").lower()
        if auth == "auto":
            auth = "customer" if urlparse(url).path.startswith("/api/") else "admin"
        if auth == "admin":
            headers.setdefault("Authorization", f"Bearer {case_runner.TOKENS.admin(env)}")
        elif auth == "customer":
            headers.setdefault("Authorization", f"Bearer {case_runner.TOKENS.c(env)}")

        request_doc = {
            "method": "WS", "path": url, "query": "", "body": payload,
            "headers": {key: ("Bearer ****" if key.lower() == "authorization" else value)
                        for key, value in headers.items()},
        }
        started = time.perf_counter()
        exec_log = [f"→ WS {url}", f"  握手头: {', '.join(headers) or '（无）'}"]
        close_code: int | None = None
        handshake_headers: dict[str, str] = {}
        try:
            kwargs: dict[str, Any] = {"open_timeout": timeout, "close_timeout": 2}
            try:
                socket = await websockets.connect(url, additional_headers=headers, **kwargs)
            except TypeError:  # 兼容旧版 websockets
                socket = await websockets.connect(url, extra_headers=headers, **kwargs)
            try:
                response = getattr(socket, "response", None)
                handshake_headers = {
                    str(key).lower(): str(value)
                    for key, value in dict(getattr(response, "headers", {}) or {}).items()
                }
                if payload is not None:
                    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
                    await socket.send(text)
                    exec_log.append(f"  发送消息: {text[:120]}")
                else:
                    exec_log.append("  未配置发送消息，等待服务端推送")
                message = await asyncio.wait_for(socket.recv(), timeout=timeout)
            finally:
                await socket.close()
                close_code = socket.close_code
        except asyncio.TimeoutError:
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            return normalize_outcome({
                "verdict": "无法执行", "detail": f"WebSocket 等待响应超时（{timeout:g}s）",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": "等待消息超时"},
                "response": None, "assertionResults": [], "execLog": exec_log + ["× 等待响应超时"],
                "elapsedMs": elapsed_ms, "messages": [],
            }, self.key)
        except Exception as exc:  # noqa: BLE001 — 连接/握手失败属于结论
            elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
            return normalize_outcome({
                "verdict": "无法执行", "detail": f"WebSocket 执行失败：{exc}",
                "request": request_doc, "actual": {"http": 0, "code": None, "msg": str(exc)[:120]},
                "response": None, "assertionResults": [], "execLog": exec_log + [f"× {exc}"],
                "elapsedMs": elapsed_ms, "messages": [],
            }, self.key)

        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        if isinstance(message, bytes):
            text = message.decode("utf-8", "ignore")
        else:
            text = str(message)
        try:
            body: Any = json.loads(text)
        except json.JSONDecodeError:
            body = {"raw": text}
        code = body.get("code") if isinstance(body, dict) else None
        msg = ""
        if isinstance(body, dict):
            msg = str(body.get("msg") or body.get("message") or "")[:200]
        body_text = text if not isinstance(body, dict) or "raw" not in body else text
        assertions = case.get("assertions") or []
        assertion_results = case_runner.evaluate_assertions(
            assertions, 101, handshake_headers, body if isinstance(body, dict) else {"raw": text}, elapsed_ms)
        passed = sum(1 for item in assertion_results if item.get("pass"))
        if assertions:
            verdict = "通过" if passed == len(assertion_results) else "不符"
            detail = "" if verdict == "通过" else f"断言未通过 {passed}/{len(assertion_results)}"
        else:
            verdict = "已执行"
            detail = f"收到消息（{len(text)} 字符）"
        exec_log.append(f"← 收到消息: {text[:120]}（{elapsed_ms}ms）")
        if close_code is not None:
            exec_log.append(f"  连接关闭 closeCode={close_code}")
        return normalize_outcome({
            "verdict": verdict, "detail": detail,
            "request": request_doc,
            "actual": {"http": 101, "code": code, "msg": msg or "WebSocket 收到消息",
                       "dataPreview": text[:300]},
            "response": {"http": 101, "code": code, "msg": msg, "body": body_text},
            "assertionResults": assertion_results, "execLog": exec_log,
            "elapsedMs": elapsed_ms,
            "messages": [{"direction": "received", "data": text, "atMs": elapsed_ms}],
            "metadata": handshake_headers, "status": 101, "statusText": "OPEN",
            "body": body, "raw": {"closeCode": close_code, "message": text},
        }, self.key)


PLUGIN = WebSocketAdapter()
