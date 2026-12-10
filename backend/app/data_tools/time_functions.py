"""时间函数：不进工具箱 UI，只供 ``${timestamp()}`` 这类变量表达式调用。"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from .registry import Param, tool

HIDDEN_CATEGORY = "time"


@tool(
    key="timestamp", name="当前时间戳(毫秒)", category=HIDDEN_CATEGORY, hidden=True,
    description="返回当前毫秒时间戳", params=(),
)
def timestamp() -> int:
    return int(time.time() * 1000)


@tool(
    key="timestamp_sec", name="当前时间戳(秒)", category=HIDDEN_CATEGORY, hidden=True,
    description="返回当前秒级时间戳", params=(),
)
def timestamp_sec() -> int:
    return int(time.time())


@tool(
    key="datetime", name="当前日期时间", category=HIDDEN_CATEGORY, hidden=True,
    description="返回 YYYY-MM-DD HH:MM:SS",
    params=(Param("format", "格式", "string", default="%Y-%m-%d %H:%M:%S"),),
)
def datetime_(format: str = "%Y-%m-%d %H:%M:%S") -> str:
    return datetime.now().strftime(format)


@tool(
    key="date", name="当前日期", category=HIDDEN_CATEGORY, hidden=True,
    description="返回 YYYY-MM-DD",
    params=(Param("format", "格式", "string", default="%Y-%m-%d"),),
)
def date_(format: str = "%Y-%m-%d") -> str:
    return datetime.now().strftime(format)


@tool(
    key="time", name="当前时间", category=HIDDEN_CATEGORY, hidden=True,
    description="返回 HH:MM:SS",
    params=(Param("format", "格式", "string", default="%H:%M:%S"),),
)
def time_(format: str = "%H:%M:%S") -> str:
    return datetime.now().strftime(format)


@tool(
    key="date_offset", name="日期偏移", category=HIDDEN_CATEGORY, hidden=True,
    description="基于今天偏移指定天数",
    params=(
        Param("days", "偏移天数", "int", default=0),
        Param("format", "格式", "string", default="%Y-%m-%d"),
    ),
)
def date_offset(days: int = 0, format: str = "%Y-%m-%d") -> str:
    return (datetime.now() + timedelta(days=int(days))).strftime(format)
