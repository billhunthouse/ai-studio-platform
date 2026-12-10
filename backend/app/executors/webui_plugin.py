"""WebUI 执行插件：用例 → 关键字 IR 编译 → Playwright 驱动浏览器真实执行。"""
from __future__ import annotations

from typing import Any


class WebUiPlugin:
    key = "webui"
    label = "Web UI 自动化（Playwright）"
    framework = "Playwright"
    desc = "功能用例编译为关键字 IR，驱动 Chromium 逐步执行，逐步截图 + 可选视频"
    case_types = ("functional",)

    def available(self) -> bool:
        try:
            import playwright  # noqa: F401
            return True
        except ImportError:
            return False

    def supports(self, case: dict[str, Any]) -> bool:
        if (case.get("caseType") or ("api" if case.get("relatedApi") else "functional")) != "functional":
            return False
        if case.get("archived"):
            return False
        from ..ui_step_compiler import compile_case
        try:
            ir = compile_case(case)
            return bool(ir["summary"].get("uiRunnable"))
        except Exception:  # noqa: BLE001
            return False

    def run(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        from ..ui_executor import BrowserPool, run_compiled
        from ..ui_step_compiler import compile_case

        ir = compile_case(case)
        if not ir["summary"].get("uiRunnable"):
            return {"verdict": "不支持", "detail": "用例没有可执行的 UI 步骤（只有业务规则描述）"}
        pool = BrowserPool(isolated=True)
        try:
            report = run_compiled(ir, delay_ms=int(ctx.get("delay_ms", 300)), pool=pool,
                              project_id=ctx.get("project_id"),
                                  run_id=ctx.get("run_id"))
        finally:
            try:
                pool.close()
            except Exception:  # noqa: BLE001
                pass
        return {
            "verdict": report["verdict"], "detail": f"UI 执行 {len(report['steps'])} 步",
            "steps": report["steps"], "assertions": report.get("assertions", 0),
            "assertionsPassed": report.get("assertionsPassed", 0),
            "durationMs": report.get("durationMs", 0), "finalUrl": report.get("finalUrl", ""),
        }


PLUGIN = WebUiPlugin()
