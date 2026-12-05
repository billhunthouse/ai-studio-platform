"""Java（Spring + Maven）扫描器插件：包装 java_scanner + maven_topology。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .registry import ScannerPlugin
from .results import ScanEntity, ScanResult, ScanWarning


def _detect(root: Path) -> bool:
    if (root / "pom.xml").is_file() or (root / "build.gradle").is_file():
        return True
    # 多模块工程：pom 可能在一级子目录
    return any(root.glob("*/pom.xml"))


def _scan(root: Path, pid: str, dsn: str, repo: dict[str, Any]) -> ScanResult:
    from . import java_scanner, maven_topology, profile as profile_mod
    profile = profile_mod.from_repo(repo)
    quarantine: list[dict[str, str]] = []
    tables, apis, sha = java_scanner.scan(root, profile=profile, quarantine=quarantine)
    stats = java_scanner.write_db(dsn, pid, tables, apis, sha, root.name,
                                  quarantine=quarantine)
    topo = maven_topology.run(root, pid, dsn, profile=profile)
    return ScanResult(
        plugin="java", commit=sha,
        summary=(f"接口 {stats['apis']} · 表 {stats['tables']} · 关系 {stats['relations']} · "
                 f"失效 {stats['staled']}；拓扑 服务{topo['systems']} 边{topo['systemLinks']}"
                 + (f"；隔离 {len(quarantine)} 文件" if quarantine else "")),
        entities=_entities(tables, apis),
        warnings=[ScanWarning(message=q["error"], file=q["file"]) for q in quarantine],
        stats={**stats, "topoSystems": topo["systems"], "topoLinks": topo["systemLinks"]},
    )


def _entities(tables: list, apis: list) -> list[ScanEntity]:
    return [
        ScanEntity(kind="api", name=f"{a.method} {a.path}", file=a.file_path,
                   signature=f"{a.controller_class}#{a.controller_method}",
                   extra={"auth": a.auth, "dynamicHint": a.dynamic_hint,
                          "service": a.service})
        for a in apis
    ] + [
        ScanEntity(kind="table", name=f"{t.schema}.{t.name}", file=t.source_file,
                   signature=t.entity_class, extra={"service": t.service})
        for t in tables
    ]


def _scan_changed(root: Path, pid: str, dsn: str, repo: dict[str, Any],
                  changed: set[str], deleted: set[str]) -> ScanResult:
    """sync 后的增量扫描：只解析变更文件，失效结论标 stale（不删数据）。"""
    from . import java_scanner
    touched = changed | deleted
    java_changed = {f for f in changed if f.endswith(".java")}
    java_files = {f for f in touched if f.endswith(".java")}
    # 构建/安全配置影响全局（拓扑、鉴权规则、DTO 解析），退化为全量
    if any(f.endswith(("pom.xml", "build.gradle")) or "SecurityConfig" in f
           for f in touched):
        result = _scan(root, pid, dsn, repo)
        result.summary = f"构建/安全配置变更，全量重扫：{result.summary}"
        return result
    if not java_files:
        return ScanResult(plugin="java", summary="变更不涉及 Java 文件，跳过扫描",
                          stats={"skipped": 1})
    from . import profile as profile_mod
    quarantine: list[dict[str, str]] = []
    tables, apis, sha = java_scanner.scan(root, only=java_changed,
                                          profile=profile_mod.from_repo(repo),
                                          quarantine=quarantine)
    stats = java_scanner.write_db(dsn, pid, tables, apis, sha, root.name,
                                  trigger="sync", incremental=True,
                                  scope_files=java_files, quarantine=quarantine)
    return ScanResult(
        plugin="java", commit=sha,
        summary=(f"增量：文件 {len(java_files)} · 接口 {stats['apis']} · "
                 f"表 {stats['tables']} · 失效 {stats['staled']}"
                 + (f" · 隔离 {len(quarantine)}" if quarantine else "")),
        entities=_entities(tables, apis),
        warnings=[ScanWarning(message=q["error"], file=q["file"]) for q in quarantine],
        stats=stats,
    )


PLUGIN = ScannerPlugin(
    key="java", label="Java（Spring/MyBatis + Maven 拓扑）",
    languages=("java",), roles=("backend",),
    detect=_detect, scan=_scan, scan_changed=_scan_changed,
)
