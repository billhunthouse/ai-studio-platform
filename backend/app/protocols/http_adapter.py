"""HTTP 协议适配器：包装既有 case_runner，补齐统一结果字段。"""
from __future__ import annotations

import re
from typing import Any

from .. import case_runner
from .base import normalize_outcome, protocol_of


class HttpAdapter:
    key = "http"
    label = "HTTP/HTTPS"

    def available(self) -> bool:
        return True

    def supports(self, case: dict[str, Any]) -> bool:
        if protocol_of(case) != "http":
            return False
        return bool(re.match(r"(GET|POST|PUT|DELETE|PATCH)\s+\S+", str(case.get("relatedApi") or "")))

    def invoke(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        outcome = case_runner.run_case(
            case,
            schema_lookup=ctx.get("schema_lookup"),
            force=bool(ctx.get("force", False)),
            env=ctx.get("env"),
            project_id=ctx.get("project_id"),
            timeout=ctx.get("timeout"),
        )
        return normalize_outcome(outcome, self.key)


PLUGIN = HttpAdapter()
