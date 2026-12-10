"""API 接口执行插件：包装 case_runner.run_case（httpx 真实调用 + 契约断言）。"""
from __future__ import annotations

from typing import Any

from .. import case_runner


class ApiPlugin:
    key = "api"
    label = "API 接口执行"
    framework = "httpx"
    desc = "按接口契约构造请求体、真实调用目标环境，校验状态码/业务码/响应字段"
    case_types = ("api",)

    def available(self) -> bool:
        return True  # httpx 为后端内置依赖

    def supports(self, case: dict[str, Any]) -> bool:
        return bool((case.get("relatedApi") or "").strip())

    def run(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        return case_runner.run_case(
            case,
            schema_lookup=ctx.get("schema_lookup"),
            force=bool(ctx.get("force", False)),
            env=ctx.get("env"),
            project_id=ctx.get("project_id"),
        )


PLUGIN = ApiPlugin()
