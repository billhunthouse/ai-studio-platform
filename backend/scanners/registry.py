"""扫描器注册表（E2 · 多语言代码理解引擎的插件化底座）。

协议（仿 app/executors/registry.py 的 SPI 范式）：
- 每个扫描器插件暴露 `PLUGIN: ScannerPlugin`，字段 {key, label, roles, detect, scan}；
- detect(root) 只按工程特征文件判断（pom.xml / package.json / go.mod …），与仓库登记的 role 无关；
- scan(root, pid, dsn, repo) 执行扫描并落库，返回 ScanResult（结构化产出，见 results.py）；
  过渡期兼容返回 str 的旧插件——一律经 run_scan() 调用，由它归一化并隔离插件异常；
- 注册表懒加载：单插件加载失败不影响其余；新增语言 = 新增一个插件模块，import_pipeline 零改动。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .results import ScanResult, ScanWarning


@dataclass
class ScannerPlugin:
    key: str
    label: str
    languages: tuple[str, ...]
    """该插件适用的仓库角色（空 = 不限角色，纯按 detect 判定）"""
    roles: tuple[str, ...] = ()
    detect: Callable[[Path], bool] = field(default=lambda _root: False)
    scan: Callable[[Path, str, str, dict[str, Any]], ScanResult | str] = field(
        default=lambda _root, _pid, _dsn, _repo: "未实现")
    """可选增量扫描：(root, pid, dsn, repo, changed_files, deleted_files)。
    None = 插件只支持全量（sync 后重扫时回退全量）。"""
    scan_changed: Callable[[Path, str, str, dict[str, Any], set[str], set[str]],
                           ScanResult] | None = None


_REGISTRY: dict[str, ScannerPlugin] = {}
_LOADED = False

# 内置插件（模块路径, 插件对象名）——新增语言在这里登记一行即可
_BUILTIN = [
    ("scanners.java_plugin", "PLUGIN"),
    ("scanners.vue_plugin", "PLUGIN"),
    ("scanners.go_plugin", "PLUGIN"),
]


def _ensure_loaded() -> None:
    global _LOADED
    if _LOADED:
        return
    import importlib
    for module_path, attr in _BUILTIN:
        try:
            module = importlib.import_module(module_path)
            register(getattr(module, attr))
        except Exception:  # noqa: BLE001 —— 单插件加载失败不影响其余
            import logging
            logging.getLogger("scanners").warning("扫描器插件加载失败: %s", module_path, exc_info=True)
    _LOADED = True


def register(plugin: ScannerPlugin) -> None:
    _REGISTRY[plugin.key] = plugin


def list_plugins() -> list[dict[str, Any]]:
    _ensure_loaded()
    return [{"key": p.key, "label": p.label, "languages": list(p.languages),
             "roles": list(p.roles)} for p in _REGISTRY.values()]


def run_scan(plugin: ScannerPlugin, root: Path, pid: str, dsn: str,
             repo: dict[str, Any]) -> ScanResult:
    """执行单个插件扫描并归一化为 ScanResult。

    P0 语义保障：
    - 插件异常在此隔离（返回 ok=False + warnings），不再让一个插件崩溃拖垮整条扫描链；
    - 旧协议（返回 str 摘要）自动包装，插件可逐个迁移到结构化协议。
    """
    try:
        out = plugin.scan(root, pid, dsn, repo)
    except Exception as exc:  # noqa: BLE001 —— 插件边界：异常归一为失败结果
        return ScanResult(
            plugin=plugin.key, ok=False, summary=f"扫描失败：{exc}",
            warnings=[ScanWarning(message=f"{type(exc).__name__}: {exc}")])
    if isinstance(out, ScanResult):
        return out
    return ScanResult(plugin=plugin.key, summary=str(out))


def detect_for(root: Path, role: str = "") -> list[ScannerPlugin]:
    """命中工程特征且角色匹配的插件（roles 为空 = 不限角色）。"""
    _ensure_loaded()
    out = []
    for p in _REGISTRY.values():
        try:
            if p.roles and role and role not in p.roles:
                continue
            if p.detect(root):
                out.append(p)
        except Exception:  # noqa: BLE001 —— 单个 detect 失败不阻断其余
            continue
    return out
