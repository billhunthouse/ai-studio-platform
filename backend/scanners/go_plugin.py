"""Go 工程扫描器接入位（占位插件）。

detect 已生效（go.mod 命中即识别），scan 诚实返回"未接入"：
识别到 Go 工程时流水线报告会明确标注「解析器未接入」（以 warning 浮出水面），
而不是静默跳过或伪造资产。
后续接入点：go/ast 解析 HTTP 路由（gin/echo）+ gRPC 契约 → 落 trace_apis / trace_system_links。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .registry import ScannerPlugin
from .results import ScanResult, ScanWarning


def _detect(root: Path) -> bool:
    return (root / "go.mod").is_file() or any(root.glob("*/go.mod"))


def _scan(root: Path, pid: str, dsn: str, repo: dict[str, Any]) -> ScanResult:
    return ScanResult(
        plugin="go",
        summary="Go 工程已识别（go.mod），解析器未接入——接入位预留于 scanners/go_plugin.py",
        warnings=[ScanWarning(message="Go 解析器未接入，本次未提取任何资产"
                                      "（非失败，属能力边界）")],
        stats={"files": 0},
    )


PLUGIN = ScannerPlugin(
    key="go", label="Go（接入位预留）",
    languages=("go",), roles=(),  # 不限角色：任何仓库命中 go.mod 都明确提示
    detect=_detect, scan=_scan,
)
