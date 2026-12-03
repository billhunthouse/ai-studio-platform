"""执行器插件基类（自动化执行层 SPI）。

设计：所有执行器实现 ExecutorPlugin 协议并 register 到注册表；
页面（套件/批量/单条）只面向注册表取插件，不再硬编码执行方式。
新增框架（TestNG/BDD/Appium…）= 新增一个插件文件 + 注册，不动调用方。
"""
from __future__ import annotations

from typing import Any, Protocol


class ExecutorPlugin(Protocol):
    """执行器插件协议。

    run() 返回统一 outcome：{verdict, detail, ...附加证据}
    verdict 取值沿用平台口径：通过 / 失败 / 无法执行 / 跳过 / 不支持
    """

    key: str            # 插件唯一键，如 "api" / "webui" / "pytest"
    label: str          # 展示名（中文）
    framework: str      # 框架标识，如 "httpx" / "Playwright" / "pytest"
    desc: str           # 能力描述
    case_types: tuple[str, ...]  # 支持的用例类型（api / functional / pytest …）

    def available(self) -> bool:
        """运行环境自检（依赖是否就绪，如 Playwright 浏览器）。"""
        ...

    def supports(self, case: dict[str, Any]) -> bool:
        """该用例能否由此插件执行。"""
        ...

    def run(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        """执行一条用例，返回统一 outcome。"""
        ...
