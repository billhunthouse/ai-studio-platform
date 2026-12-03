"""小程序自动化执行插件（接入位）。

真实执行依赖微信开发者工具 CLI + miniprogram-automator（需在带 appid 的环境中运行）。
本插件只做环境检测与明确降级：环境未就绪时返回「无法执行 + 接入指引」，不伪造结果。
接入后（配置 MINIPROGRAM_CLI 与 appid）在 run() 中调用 CLI 驱动即可，调用方无需改动。
"""
from __future__ import annotations

import os
import shutil
from typing import Any


class MiniProgramPlugin:
    key = "mp"
    label = "小程序自动化"
    framework = "miniprogram-automator"
    desc = "依赖微信开发者工具 CLI 与 appid；未配置环境时明确提示，不模拟执行结果"
    case_types = ("mp",)

    def available(self) -> bool:
        return bool(self._cli_path())

    @staticmethod
    def _cli_path() -> str:
        return os.environ.get("MINIPROGRAM_CLI", "") or shutil.which("miniprogram-ci") or ""

    def supports(self, case: dict[str, Any]) -> bool:
        return case.get("caseType") == "mp"

    def run(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        cli = self._cli_path()
        if not cli:
            return {
                "verdict": "无法执行",
                "detail": "小程序自动化环境未就绪：需安装微信开发者工具 CLI 并配置 MINIPROGRAM_CLI 与 appid",
                "hint": [
                    "安装微信开发者工具（开启「安全设置 → 服务端口」）",
                    "设置环境变量 MINIPROGRAM_CLI 指向 cli 可执行文件",
                    "在小程序工程登记 appid 后再执行",
                ],
            }
        return {
            "verdict": "无法执行",
            "detail": f"已检测到 CLI（{cli}），但自动化驱动尚未接入：本期仅提供接入位",
        }


PLUGIN = MiniProgramPlugin()
