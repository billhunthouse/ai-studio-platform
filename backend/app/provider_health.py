"""Real provider probes; failures are observations, never fabricated success."""
from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from .crypto import decrypt_json
from .net_policy import checked_get


def public_provider(provider: dict[str, Any]) -> dict[str, Any]:
    observed = provider if provider.get("checkedAt") else {**provider, "status": "未检测", "latencyMs": 0}
    return {**{k: v for k, v in observed.items() if k not in {"apiKey", "credentials"}},
            "apiKey": "", "hasApiKey": bool(provider.get("credentials"))}


def probe(provider: dict[str, Any]) -> dict[str, Any]:
    result = {"status": "异常", "latencyMs": 0, "httpStatus": None,
              "checkedAt": datetime.now(UTC).isoformat(), "lastError": ""}
    started = time.perf_counter()
    try:
        base = str(provider.get("baseUrl") or "").rstrip("/")
        url = urlsplit(base)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
            raise ValueError("请输入不含凭据的模型服务 Base URL")
        key = decrypt_json(provider.get("credentials")).get("apiKey", "")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        response = checked_get(base + "/models", max_redirects=0, headers=headers,
                               timeout=10, trust_env=False)
        result["httpStatus"] = response.status_code
        if response.status_code != 200:
            result["lastError"] = f"模型目录返回 HTTP {response.status_code}"
        elif not isinstance(response.json().get("data"), list):
            result["lastError"] = "响应不是有效的模型目录（data 数组）"
        else:
            result["status"] = "正常"
    except ValueError as exc:
        result["lastError"] = "地址或模型目录格式无效" if not str(exc).startswith("请输入") else str(exc)
    except Exception as exc:
        result["lastError"] = f"连接检测失败：{type(exc).__name__}"
    result["latencyMs"] = round((time.perf_counter() - started) * 1000, 1)
    return result
