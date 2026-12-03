"""执行器注册表：插件注册 / 查询 / 清单。

插件模块在首次 list_plugins() 时懒加载（避免后端启动即引入 Playwright 等重依赖）。
"""
from __future__ import annotations

from typing import Any

from .base import ExecutorPlugin

_REGISTRY: dict[str, ExecutorPlugin] = {}
_LOADED = False

# 内置插件（模块路径, 插件对象名）
_BUILTIN = [
    ("app.executors.api_plugin", "PLUGIN"),
    ("app.executors.webui_plugin", "PLUGIN"),
    ("app.executors.pytest_plugin", "PLUGIN"),
    ("app.executors.mp_plugin", "PLUGIN"),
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
        except Exception:  # noqa: BLE001 —— 单个插件加载失败不影响其余（如环境缺 Playwright）
            import logging
            logging.getLogger("executors").warning("插件加载失败: %s", module_path, exc_info=True)
    _LOADED = True


def register(plugin: ExecutorPlugin) -> None:
    _REGISTRY[plugin.key] = plugin


def get(key: str) -> ExecutorPlugin | None:
    _ensure_loaded()
    return _REGISTRY.get(key)


def for_case(case: dict[str, Any]) -> ExecutorPlugin | None:
    """按用例找第一个支持它的插件。"""
    _ensure_loaded()
    for plugin in _REGISTRY.values():
        try:
            if plugin.supports(case):
                return plugin
        except Exception:  # noqa: BLE001
            continue
    return None


def list_plugins() -> list[dict[str, Any]]:
    _ensure_loaded()
    out = []
    for p in _REGISTRY.values():
        try:
            ok = p.available()
        except Exception:  # noqa: BLE001
            ok = False
        out.append({
            "key": p.key, "label": p.label, "framework": p.framework,
            "desc": p.desc, "caseTypes": list(p.case_types), "available": ok,
        })
    return out
