"""Crontab 类工具：生成、解析、下次执行时间、校验。"""
from __future__ import annotations

import random
from datetime import datetime
from typing import Any

from .registry import Param, tool

CRON_REQUIRES = ("croniter",)


def _describe(field: str, kind: str, index: int) -> str:
    if field == "*":
        return "每" + {"minute": "分钟", "hour": "小时", "day": "天", "month": "月", "weekday": "周几"}.get(kind, "")
    if field.startswith("*/"):
        step = field[2:]
        return f"每 {step} {'分钟' if kind == 'minute' else '小时' if kind == 'hour' else '天'}"
    if kind == "weekday":
        return f"周{field}"
    return {"minute": "第 {} 分", "hour": "{} 点", "day": "{} 号", "month": "{} 月"}.get(kind, "{}").format(field)


@tool(
    key="cron_parse", name="解析 Cron 表达式", category="cron",
    description="把 5 段 Cron 表达式解释成中文并列出接下来几次执行时间",
    params=(
        Param("expression", "表达式", "string", required=True, example="0 9 * * 1-5"),
        Param("next", "预览次数", "int", default=5),
    ),
)
def cron_parse(expression: str, next: int = 5) -> dict[str, Any]:
    from croniter import croniter

    parts = expression.split()
    if len(parts) not in (5, 6):
        raise ValueError("Cron 表达式应为 5 段（分 时 日 月 周）")
    five = parts[-5:]
    kinds = ("minute", "hour", "day", "month", "weekday")
    description = "，".join(_describe(f, k, i) for i, (f, k) in enumerate(zip(five, kinds)))
    iterator = croniter(expression, datetime.now())
    count = max(1, min(int(next), 20))
    upcoming = [iterator.get_next(datetime).strftime("%Y-%m-%d %H:%M") for _ in range(count)]
    return {"expression": expression, "description": description, "upcoming": upcoming}


@tool(
    key="cron_generate", name="生成 Cron 表达式", category="cron",
    description="按常用场景生成表达式（每天/每小时/每 N 分钟/工作日）",
    params=(
        Param("preset", "场景", "string", default="daily",
              description="daily=每天指定时刻；hourly=每小时；every_n=每 N 分钟；weekdays=工作日"),
        Param("hour", "小时", "int", default=9),
        Param("minute", "分钟", "int", default=0),
        Param("every", "间隔分钟", "int", default=15),
    ),
)
def cron_generate(preset: str = "daily", hour: int = 9, minute: int = 0, every: int = 15) -> str:
    h = max(0, min(int(hour), 23))
    m = max(0, min(int(minute), 59))
    step = max(1, min(int(every), 59))
    if preset == "hourly":
        return f"{m} * * * *"
    if preset == "every_n":
        return f"*/{step} * * * *"
    if preset == "weekdays":
        return f"{m} {h} * * 1-5"
    return f"{m} {h} * * *"


@tool(
    key="cron_next", name="下次执行时间", category="cron",
    description="计算表达式的下一次执行时间", requires=CRON_REQUIRES,
    params=(
        Param("expression", "表达式", "string", required=True, example="0 9 * * *"),
        Param("count", "次数", "int", default=1),
    ),
)
def cron_next(expression: str, count: int = 1) -> Any:
    from croniter import croniter

    if not croniter.is_valid(expression):
        raise ValueError("Cron 表达式不合法")
    iterator = croniter(expression, datetime.now())
    total = max(1, min(int(count), 50))
    items = [iterator.get_next(datetime).strftime("%Y-%m-%d %H:%M:%S") for _ in range(total)]
    return items[0] if total == 1 else items


@tool(
    key="cron_validate", name="校验 Cron 表达式", category="cron",
    description="校验表达式是否合法并返回各段含义", requires=CRON_REQUIRES,
    params=(Param("expression", "表达式", "string", required=True),),
)
def cron_validate(expression: str) -> dict[str, Any]:
    from croniter import croniter

    valid = croniter.is_valid(expression)
    parts = expression.split()
    return {
        "valid": valid,
        "segments": {"minute": parts[0], "hour": parts[1], "day": parts[2],
                     "month": parts[3], "weekday": parts[4]} if len(parts) >= 5 else {},
        "hint": "" if valid else "格式应为「分 时 日 月 周」，例如 0 9 * * 1-5",
    }
