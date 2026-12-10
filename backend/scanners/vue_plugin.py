"""Vue 前端扫描器插件：包装 vue_scanner（路由 + 页面→接口字面量）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .registry import ScannerPlugin
from .results import ScanEntity, ScanResult, ScanWarning


def _detect(root: Path) -> bool:
    pkg = root / "package.json"
    if not pkg.is_file():
        return False
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        return "vue" in deps
    except Exception:  # noqa: BLE001 —— package.json 不可解析时按非 Vue 处理
        return False


def _scan(root: Path, pid: str, dsn: str, repo: dict[str, Any]) -> ScanResult:
    from . import profile as profile_mod
    from . import vue_scanner
    system = repo.get("system") or repo.get("name", "")
    pages = vue_scanner.scan(root, system)
    stats = vue_scanner.write_db(dsn, pid, system, pages,
                                 profile=profile_mod.from_repo(repo))
    entities = [
        ScanEntity(kind="page", name=p.path, file=p.component,
                   signature=p.name, extra={"apis": p.apis})
        for p in pages
    ]
    return ScanResult(
        plugin="vue",
        summary=(f"页面 {stats['pages']} · 页面→接口 {stats['pageApiLinks']} · "
                 f"需求→页面 {stats['reqPageLinks']} · 失效 {stats.get('staled', 0)}"),
        entities=entities, stats=dict(stats),
    )


def _scan_changed(root: Path, pid: str, dsn: str, repo: dict[str, Any],
                  changed: set[str], deleted: set[str]) -> ScanResult:
    """sync 后的增量扫描：路由/依赖变更 → 全量；组件级变更 → 只重扫受影响页面。"""
    from . import profile as profile_mod
    from . import vue_scanner
    profile = profile_mod.from_repo(repo)
    system = repo.get("system") or repo.get("name", "")
    touched = changed | deleted
    # 路由配置/依赖变化影响页面全集，退化为全量
    if any("/router/" in f or f.endswith("package.json") for f in touched):
        result = _scan(root, pid, dsn, repo)
        result.summary = f"路由/依赖变更，全量重扫：{result.summary}"
        return result
    try:
        pages, processed = vue_scanner.scan_incremental(root, system, changed, deleted)
    except SystemExit as exc:
        return ScanResult(plugin="vue", ok=False, summary=str(exc),
                          warnings=[ScanWarning(message=str(exc))])
    if not processed:
        return ScanResult(plugin="vue", summary="变更不涉及页面组件，跳过扫描",
                          stats={"skipped": 1})
    stats = vue_scanner.write_db(dsn, pid, system, pages,
                                 profile=profile, only_pages=processed)
    entities = [
        ScanEntity(kind="page", name=p.path, file=p.component,
                   signature=p.name, extra={"apis": p.apis})
        for p in pages
    ]
    return ScanResult(
        plugin="vue",
        summary=(f"增量：页面 {len(processed)} · 页面→接口 {stats['pageApiLinks']} · "
                 f"失效 {stats.get('staled', 0)}"),
        entities=entities, stats=dict(stats),
    )


PLUGIN = ScannerPlugin(
    key="vue", label="Vue 前端（路由/页面/接口字面量）",
    languages=("typescript", "javascript", "vue"), roles=("frontend",),
    detect=_detect, scan=_scan, scan_changed=_scan_changed,
)
