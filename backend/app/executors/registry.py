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
    ("app.executors.app_plugin", "PLUGIN"),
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
        item = {
            "key": p.key, "label": p.label, "framework": p.framework,
            "desc": p.desc, "caseTypes": list(p.case_types), "available": ok,
        }
        # App 插件附带环境探测明细（前端据此提示补齐依赖，不伪造可用）
        env_fn = getattr(p, "environment", None)
        if callable(env_fn):
            try:
                item["environment"] = env_fn()
            except Exception:  # noqa: BLE001
                pass
        out.append(item)
    return out


def recommend(platforms: list[str], case_type: str = "functional") -> str | None:
    """按项目探测平台 + 用例类型推荐执行器 key。

    规则（只按有证据的平台，不硬凑）：
    - api / backend 用例 → api
    - app 平台 → app（Appium）
    - mp 平台 → mp
    - web/h5 或默认功能用例 → webui
    - pytest/unit → pytest
    """
    if case_type in ("api",):
        return "api"
    if case_type in ("pytest", "unit"):
        return "pytest"
    if case_type == "mp" or "mp" in platforms:
        return "mp"
    if case_type == "app" or "app" in platforms:
        return "app"
    return "webui"
