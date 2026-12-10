"""工具注册表：工具是「声明 + 可调用实现」，前端按声明渲染表单。

设计约束（见 change design.md）：
- 新增工具只改后端：注册时声明参数 schema，前端自动渲染，不写分支；
- 可选依赖缺失时工具仍出现在目录中，但标记 ``available=false`` 并给出缺失模块名，
  不允许静默返回假值；
- 隐藏工具（``hidden=True``）不进工具箱 UI，但仍可被 ``${函数名(参数)}`` 调用（时间函数）。
"""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from typing import Any, Callable

CATEGORIES: dict[str, str] = {
    "testdata": "测试数据",
    "json": "JSON",
    "text": "字符",
    "encode": "编码",
    "random": "随机",
    "crypto": "加密",
    "cron": "Crontab",
    "mock": "Mock",
}

PARAM_TYPES = ("string", "text", "int", "number", "bool")


@dataclass(frozen=True)
class Param:
    name: str
    label: str
    type: str = "string"
    required: bool = False
    default: Any = None
    example: Any = None
    description: str = ""
    # Python 形参名：API 参数名与 Python 关键字/内置函数冲突时使用（如 min、max、from）
    arg: str = ""

    @property
    def python_name(self) -> str:
        return self.arg or self.name

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "type": self.type,
            "required": self.required,
            "default": self.default,
            "example": self.example,
            "description": self.description,
        }


@dataclass(frozen=True)
class ToolSpec:
    key: str
    name: str
    category: str
    description: str
    fn: Callable[..., Any]
    params: tuple[Param, ...] = ()
    returns: str = "text"
    supports_variable: bool = True
    requires: tuple[str, ...] = ()
    hidden: bool = False
    sensitive: bool = False


_TOOLS: dict[str, ToolSpec] = {}


def tool(
    *,
    key: str,
    name: str,
    category: str,
    description: str,
    params: tuple[Param, ...] = (),
    returns: str = "text",
    supports_variable: bool = True,
    requires: tuple[str, ...] = (),
    hidden: bool = False,
    sensitive: bool = False,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    if category not in CATEGORIES and not hidden:
        raise ValueError(f"未知工具分类: {category}")

    def wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        _TOOLS[key] = ToolSpec(
            key=key, name=name, category=category, description=description, fn=fn,
            params=params, returns=returns, supports_variable=supports_variable,
            requires=requires, hidden=hidden, sensitive=sensitive,
        )
        return fn

    return wrap


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def availability(spec: ToolSpec) -> tuple[bool, list[str]]:
    missing = [module for module in spec.requires if not _module_present(module)]
    return (not missing, missing)


def all_tools(include_hidden: bool = False) -> list[ToolSpec]:
    items = [spec for spec in _TOOLS.values() if include_hidden or not spec.hidden]
    return sorted(items, key=lambda spec: (list(CATEGORIES).index(spec.category)
                                           if spec.category in CATEGORIES else 99, spec.key))


def get(key: str) -> ToolSpec | None:
    return _TOOLS.get(key)


def catalog() -> dict[str, Any]:
    """目录接口：分类 + 工具（含参数声明与可用性）。"""
    groups: list[dict[str, Any]] = []
    for category, label in CATEGORIES.items():
        tools = []
        for spec in all_tools():
            if spec.category != category:
                continue
            ok, missing = availability(spec)
            tools.append({
                "key": spec.key,
                "name": spec.name,
                "category": spec.category,
                "description": spec.description,
                "params": [param.to_dict() for param in spec.params],
                "returns": spec.returns,
                "supportsVariable": spec.supports_variable,
                "available": ok,
                "requires": missing,
                "sensitive": spec.sensitive,
            })
        groups.append({"category": category, "label": label, "tools": tools})
    return {"categories": groups, "total": sum(len(g["tools"]) for g in groups)}


def variable_catalog() -> list[dict[str, Any]]:
    """可被 `${函数名(参数)}` 调用的函数清单（含隐藏的时间函数）。"""
    items = []
    for spec in all_tools(include_hidden=True):
        if not spec.supports_variable:
            continue
        ok, missing = availability(spec)
        items.append({
            "key": spec.key,
            "name": spec.name,
            "category": spec.category,
            "description": spec.description,
            "params": [param.to_dict() for param in spec.params],
            "available": ok,
            "requires": missing,
            "hidden": spec.hidden,
        })
    return items
