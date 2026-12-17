"""App 执行插件：用例 → App IR → Appium 脚本 + 真机执行。

草稿预览始终可用；真机执行走 Appium（本地 Server）或 Maestro 本地节点，缺环境时如实返回
verdict=无法执行，不伪造通过。
"""
from __future__ import annotations

from typing import Any

from .base import ExecutorPlugin


class AppPlugin:
    key = "app"
    label = "App 自动化（Appium）"
    framework = "Appium"
    desc = "功能用例编译为 App IR，生成 Appium Python 脚本；环境齐备时在 Android 真机/模拟器逐步执行并留证"
    case_types = ("app", "functional")

    def available(self) -> bool:
        from ..app_runner import probe_environment
        return probe_environment()["ready"]

    def environment(self) -> dict[str, Any]:
        from ..app_runner import probe_environment
        return probe_environment()

    def supports(self, case: dict[str, Any]) -> bool:
        ct = case.get("caseType") or ("api" if case.get("relatedApi") else "functional")
        return ct in ("app", "functional") and not case.get("archived")

    def run(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        from ..app_runner import build_preview, run_on_device

        preview = build_preview(case)
        if not preview.get("irSteps"):
            return {"verdict": "无法执行", "detail": "用例没有可编译的 App 步骤", "preview": preview}
        if not ctx.get("executeOnDevice"):
            return {
                "verdict": "草稿", "detail": f"已生成 {len(preview['irSteps'])} 步 Appium 脚本草稿（未接真机）",
                "preview": preview,
            }
        outcome = run_on_device(preview, device=ctx.get("device"), delay_ms=int(ctx.get("delay_ms", 300)))
        outcome["preview"] = preview
        return outcome


PLUGIN = AppPlugin()
