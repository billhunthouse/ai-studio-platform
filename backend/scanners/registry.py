"""扫描器注册表（E2 · 多语言代码理解引擎的插件化底座）。

协议（仿 app/executors/registry.py 的 SPI 范式）：
- 每个扫描器插件暴露 `PLUGIN: ScannerPlugin`，字段 {key, label, roles, detect, scan}；
- detect(root) 只按工程特征文件判断（pom.xml / package.json / go.mod …），与仓库登记的 role 无关；
- scan(root, pid, dsn, repo) 执行扫描并落库，返回一行人类可读摘要（进流水线报告）；
- 注册表懒加载：单插件加载失败不影响其余；新增语言 = 新增一个插件模块，import_pipeline 零改动。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ScannerPlugin:
    key: str
    label: str
    languages: tuple[str, ...]
    """该插件适用的仓库角色（空 = 不限角色，纯按 detect 判定）"""
    roles: tuple[str, ...] = ()
    detect: Callable[[Path], bool] = field(default=lambda _root: False)
    scan: Callable[[Path, str, str, dict[str, Any]], str] = field(
        default=lambda _root, _pid, _dsn, _repo: "未实现")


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
