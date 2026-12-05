"""扫描结果结构化协议（P0 改造）。

背景：原插件协议 `scan() -> str` 只返回一行人类可读摘要，docs/traceability/001-adapter-spec.md
规定的「每个发现带证据（文件 + 行号 + commit）」无处落地，解析失败也只能静默吞掉。
本模块定义结构化产出：实体（带证据位）、警告（能力边界/解析失败）、统计。

注意：当前解析器为正则实现，多数实体暂无法提供行号（line=0 占位）；
AST 化（P1，tree-sitter）后逐字段补全，协议字段已经就位。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ScanEntity:
    """扫描提取的实体（接口 / 表 / 页面 / 服务 …）。

    line=0 表示行号未知（正则解析的固有局限，非缺失数据）。"""
    kind: str            # api / table / page / system …
    name: str            # 展示名（如 "POST /api/orders"）
    file: str = ""       # 证据：来源文件（仓库相对路径）
    line: int = 0        # 证据：行号（0 = 未知）
    signature: str = ""  # 结构签名（如 "OrderController#create"）
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScanWarning:
    """扫描中的非致命问题：解析失败的文件、能力边界声明、被跳过的工程。

    与异常的差别：warning 不阻断扫描，但必须浮出水面（进流水线报告）。"""
    message: str
    file: str = ""


@dataclass
class ScanResult:
    """单个插件一次扫描的结构化产出。"""
    plugin: str
    summary: str = ""                              # 一行摘要（兼容现有流水线报告）
    ok: bool = True                                # False = 插件级失败（entities 可能为空）
    commit: str = ""                               # 证据：扫描时的 commit sha
    entities: list[ScanEntity] = field(default_factory=list)
    warnings: list[ScanWarning] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin": self.plugin,
            "ok": self.ok,
            "summary": self.summary,
            "commit": self.commit,
            "stats": dict(self.stats),
            "entityCount": len(self.entities),
            "entities": [asdict(e) for e in self.entities],
            "warnings": [asdict(w) for w in self.warnings],
        }
