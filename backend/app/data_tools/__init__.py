"""数据工厂工具箱：注册表 + 执行器 + 变量解析 + 自定义函数 + AI 造数。

导入本包即完成全部工具注册；各工具模块只做声明，视图层通过 ``registry.catalog()`` 渲染。
"""
from . import (  # noqa: F401 —— 导入即注册
    time_functions,
    tools_cron,
    tools_crypto,
    tools_encode,
    tools_json,
    tools_mock,
    tools_random,
    tools_testdata,
    tools_text,
)
from .registry import catalog, get, variable_catalog  # noqa: F401

__all__ = ["catalog", "get", "variable_catalog"]
