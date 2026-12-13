"""用例执行证据的统一 lastRun 形状。"""
from __future__ import annotations

from typing import Any

from .logic import now_label


def last_run(outcome: dict[str, Any]) -> dict[str, Any]:
    """把单次执行结果压缩为用例 lastRun，保留断言、日志、请求响应与评审。"""
    return {
        "at": now_label(), "mode": outcome.get("mode") or "api", "verdict": outcome.get("verdict", ""),
        "detail": outcome.get("detail", ""),
        "http": (outcome.get("actual") or {}).get("http") or (outcome.get("response") or {}).get("http"),
        "assertions": outcome.get("assertionResults") or [],
        "execLog": outcome.get("execLog") or [],
        "traceId": outcome.get("traceId", ""),
        "elapsedMs": outcome.get("elapsedMs", 0),
        "actual": outcome.get("actual"),
        "request": outcome.get("request"),
        "response": outcome.get("response"),
        "dbResult": outcome.get("dbResult"),
        "review": outcome.get("review"),
    }
