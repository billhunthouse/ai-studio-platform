"""Java（Spring + Maven）扫描器插件：包装 java_scanner + maven_topology。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .registry import ScannerPlugin


def _detect(root: Path) -> bool:
    if (root / "pom.xml").is_file() or (root / "build.gradle").is_file():
        return True
    # 多模块工程：pom 可能在一级子目录
    return any(root.glob("*/pom.xml"))


def _scan(root: Path, pid: str, dsn: str, repo: dict[str, Any]) -> str:
    from . import java_scanner, maven_topology
    tables, apis, sha = java_scanner.scan(root)
    stats = java_scanner.write_db(dsn, pid, tables, apis, sha, root.name)
    topo = maven_topology.run(root, pid, dsn)
    return (f"接口 {stats['apis']} · 表 {stats['tables']} · 关系 {stats['relations']}；"
            f"拓扑 服务{topo['systems']} 边{topo['systemLinks']}")


PLUGIN = ScannerPlugin(
    key="java", label="Java（Spring/MyBatis + Maven 拓扑）",
    languages=("java",), roles=("backend",),
    detect=_detect, scan=_scan,
)
