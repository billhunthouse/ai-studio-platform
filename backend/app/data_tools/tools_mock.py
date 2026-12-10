"""Mock 类工具：按类型生成假数据，用于填表与接口联调。"""
from __future__ import annotations

import random
from typing import Any

from .registry import Param, tool

FAKER = ("faker",)


def _faker(locale: str = "zh_CN"):
    from faker import Faker

    return Faker(locale)


@tool(
    key="mock_string", name="Mock 字符串", category="mock",
    description="生成指定长度的随机字母数字串", requires=FAKER,
    params=(Param("length", "长度", "int", default=10),),
)
def mock_string(length: int = 10) -> str:
    return _faker().pystr(max_chars=max(1, min(int(length), 4096)))


@tool(
    key="mock_number", name="Mock 数字", category="mock",
    description="生成区间内的随机整数", requires=FAKER,
    params=(
        Param("min", "最小值", "int", default=0, arg="min_value"),
        Param("max", "最大值", "int", default=10000, arg="max_value"),
    ),
)
def mock_number(min_value: int = 0, max_value: int = 10000) -> int:
    low, high = int(min_value), int(max_value)
    if low > high:
        low, high = high, low
    return _faker().pyint(min_value=low, max_value=high)


@tool(
    key="mock_boolean", name="Mock 布尔值", category="mock",
    description="随机 true/false", requires=FAKER,
    params=(),
)
def mock_boolean() -> bool:
    return _faker().pybool()


@tool(
    key="mock_email", name="Mock 邮箱", category="mock",
    description="生成随机邮箱", requires=FAKER, sensitive=True,
    params=(),
)
def mock_email() -> str:
    return _faker().email()


@tool(
    key="mock_phone", name="Mock 手机号", category="mock",
    description="生成中文语料手机号", requires=FAKER, sensitive=True,
    params=(),
)
def mock_phone() -> str:
    return _faker().phone_number()


@tool(
    key="mock_date", name="Mock 日期", category="mock",
    description="生成近 N 年内的随机日期", requires=FAKER,
    params=(Param("years", "向前年数", "int", default=2),),
)
def mock_date(years: int = 2) -> str:
    return str(_faker().date_between(start_date=f"-{max(1, int(years))}y"))


@tool(
    key="mock_datetime", name="Mock 日期时间", category="mock",
    description="生成随机日期时间", requires=FAKER,
    params=(),
)
def mock_datetime() -> str:
    return _faker().date_time().strftime("%Y-%m-%d %H:%M:%S")


@tool(
    key="mock_name", name="Mock 姓名", category="mock",
    description="生成中文姓名", requires=FAKER, sensitive=True,
    params=(),
)
def mock_name() -> str:
    return _faker().name()


@tool(
    key="mock_address", name="Mock 地址", category="mock",
    description="生成中文地址", requires=FAKER,
    params=(),
)
def mock_address() -> str:
    return _faker().address().replace("\n", "")


@tool(
    key="mock_url", name="Mock URL", category="mock",
    description="生成随机 URL", requires=FAKER,
    params=(),
)
def mock_url() -> str:
    return _faker().url()


@tool(
    key="mock_uuid", name="Mock UUID", category="mock",
    description="生成 UUID", requires=FAKER,
    params=(),
)
def mock_uuid() -> str:
    return _faker().uuid4()


@tool(
    key="mock_ip", name="Mock IP 地址", category="mock",
    description="生成 IPv4 地址", requires=FAKER,
    params=(),
)
def mock_ip() -> str:
    return _faker().ipv4()


@tool(
    key="mock_array", name="Mock 数组", category="mock",
    description="生成指定元素类型的数组", requires=FAKER,
    params=(
        Param("count", "元素个数", "int", default=5),
        Param("element", "元素类型", "string", default="string",
              description="string|number|boolean|email|uuid|name"),
    ),
)
def mock_array(count: int = 5, element: str = "string") -> list[Any]:
    total = max(1, min(int(count), 1000))
    makers = {
        "string": mock_string, "number": mock_number, "boolean": mock_boolean,
        "email": mock_email, "uuid": mock_uuid, "name": mock_name,
    }
    maker = makers.get(element, mock_string)
    return [maker() for _ in range(total)]


@tool(
    key="mock_object", name="Mock 对象", category="mock",
    description="按字段模板生成对象，如 name:name,age:number",
    requires=FAKER,
    params=(
        Param("fields", "字段", "string", required=True, example="name:name,age:number,email:email",
              description="name:type，type 支持 string/number/boolean/email/phone/date/name/address/url/uuid/ip"),
        Param("count", "行数", "int", default=1),
    ),
)
def mock_object(fields: str, count: int = 1) -> Any:
    makers = {
        "string": mock_string, "number": mock_number, "boolean": mock_boolean,
        "email": mock_email, "phone": mock_phone, "date": mock_date,
        "datetime": mock_datetime, "name": mock_name, "address": mock_address,
        "url": mock_url, "uuid": mock_uuid, "ip": mock_ip,
    }
    specs: list[tuple[str, str]] = []
    for token in fields.split(","):
        token = token.strip()
        if not token:
            continue
        if ":" not in token:
            raise ValueError(f"字段格式应为 name:type，收到 {token}")
        name, kind = token.split(":", 1)
        specs.append((name.strip(), kind.strip()))
    total = max(1, min(int(count), 1000))
    rows = [{name: makers.get(kind, mock_string)() for name, kind in specs} for _ in range(total)]
    return rows[0] if total == 1 else rows
