"""测试数据类工具：中文姓名、手机号、身份证、银行卡等。

带校验位的号码（身份证/银行卡/统一社会信用代码/HKID）自己实现算法，
不依赖第三方库，保证生成的数据能通过真实校验；其余用 Faker 的中文语料。
"""
from __future__ import annotations

import random
import string
from typing import Any

from .registry import Param, tool

FAKER = ("faker",)


def _faker():
    from faker import Faker

    return Faker("zh_CN")


# ---------------------------------------------------------------- 校验位算法
ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
ID_CHECKS = "10X98765432"
USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)


def _id_card() -> str:
    area = f"{random.randint(110000, 659000)}"
    birthday = f"{random.randint(1950, 2005):04d}{random.randint(1, 12):02d}{random.randint(1, 28):02d}"
    seq = f"{random.randint(0, 999):03d}"
    body = area + birthday + seq
    total = sum(int(body[i]) * ID_WEIGHTS[i] for i in range(17))
    return body + ID_CHECKS[total % 11]


def _luhn_check(number: str) -> str:
    digits = [int(ch) for ch in number]
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 0:
            doubled = digit * 2
            total += doubled - 9 if doubled > 9 else doubled
        else:
            total += digit
    return str((10 - total % 10) % 10)


def _bank_card() -> str:
    prefix = random.choice(("62", "4", "5"))
    length = 16
    body = prefix + "".join(str(random.randint(0, 9)) for _ in range(length - len(prefix) - 1))
    return body + _luhn_check(body)


def _hk_id() -> str:
    letters = random.choice(list(string.ascii_uppercase)) + random.choice(["", random.choice(list(string.ascii_uppercase))])
    digits = f"{random.randint(0, 999999):06d}"
    raw = letters + digits
    total = 0
    weight = 9
    for ch in raw:
        value = int(ch) if ch.isdigit() else ord(ch) - 55
        total += value * weight
        weight -= 1
    check = (11 - total % 11) % 11
    return f"{letters}{digits}({'A' if check == 10 else check})"


def _uscc() -> str:
    first = f"{random.randint(91, 93):02d}"
    body = first + "".join(random.choice(USCC_CHARS) for _ in range(15))
    total = sum(USCC_CHARS.index(body[i]) * USCC_WEIGHTS[i] for i in range(17))
    check = 31 - total % 31
    return body + USCC_CHARS[0 if check == 31 else check]


# ---------------------------------------------------------------- 工具
@tool(
    key="td_name", name="中文姓名", category="testdata",
    description="生成随机中文姓名（Faker 中文语料）", requires=FAKER, sensitive=True,
    params=(Param("gender", "性别", "string", default="", example="男", description="留空为随机"),
            Param("count", "数量", "int", default=1, example=1)),
)
def td_name(gender: str = "", count: int = 1) -> Any:
    fake = _faker()
    names = [fake.name_male() if gender == "男" else fake.name_female() if gender == "女" else fake.name()
             for _ in range(max(1, min(int(count), 1000)))]
    return names[0] if len(names) == 1 else names


@tool(
    key="td_phone", name="手机号", category="testdata",
    description="生成中国大陆 11 位手机号", sensitive=True,
    params=(Param("prefix", "号段前缀", "string", default="", example="138", description="如 138，留空随机"),
            Param("count", "数量", "int", default=1, example=1)),
)
def td_phone(prefix: str = "", count: int = 1) -> Any:
    head = prefix.strip() or random.choice(["13", "15", "17", "18", "19"])
    total = max(1, min(int(count), 1000))
    numbers = [head + "".join(str(random.randint(0, 9)) for _ in range(11 - len(head))) for _ in range(total)]
    return numbers[0] if total == 1 else numbers


@tool(
    key="td_email", name="邮箱", category="testdata", description="生成随机邮箱地址", requires=FAKER, sensitive=True,
    params=(Param("domain", "域名", "string", default="example.com", example="example.com"),),
)
def td_email(domain: str = "example.com") -> str:
    local = _faker().user_name().lower().replace(".", "")
    return f"{local}@{domain or 'example.com'}"


@tool(
    key="td_address", name="地址", category="testdata", description="生成中文地址", requires=FAKER,
    params=(Param("level", "粒度", "string", default="full", example="full",
                  description="full=省市区+街道；city=到市"),),
)
def td_address(level: str = "full") -> str:
    fake = _faker()
    return f"{fake.city()}{fake.street_address()}" if level == "full" else fake.city()


@tool(
    key="td_id_card", name="身份证号", category="testdata",
    description="生成带校验位的 18 位身份证号（地区与出生日期随机）", sensitive=True,
    params=(Param("count", "数量", "int", default=1, example=1),),
)
def td_id_card(count: int = 1) -> Any:
    total = max(1, min(int(count), 1000))
    items = [_id_card() for _ in range(total)]
    return items[0] if total == 1 else items


@tool(
    key="td_company", name="公司名称", category="testdata", description="生成中文公司名称", requires=FAKER,
    params=(Param("count", "数量", "int", default=1),),
)
def td_company(count: int = 1) -> Any:
    fake = _faker()
    total = max(1, min(int(count), 1000))
    items = [fake.company() for _ in range(total)]
    return items[0] if total == 1 else items


@tool(
    key="td_bank_card", name="银行卡号", category="testdata",
    description="生成通过 Luhn 校验的银行卡号", sensitive=True,
    params=(Param("count", "数量", "int", default=1),),
)
def td_bank_card(count: int = 1) -> Any:
    total = max(1, min(int(count), 1000))
    items = [_bank_card() for _ in range(total)]
    return items[0] if total == 1 else items


@tool(
    key="td_hk_id", name="香港身份证号", category="testdata",
    description="生成带校验位的香港身份证号（如 A123456(3)）", sensitive=True,
    params=(),
)
def td_hk_id() -> str:
    return _hk_id()


@tool(
    key="td_business_license", name="营业执照号", category="testdata",
    description="生成带校验位的统一社会信用代码（18 位）", sensitive=True,
    params=(),
)
def td_business_license() -> str:
    return _uscc()


@tool(
    key="td_geo", name="经纬度", category="testdata",
    description="生成中国范围内的经纬度",
    params=(Param("precision", "小数位", "int", default=5, example=6),),
)
def td_geo(precision: int = 5) -> dict[str, float]:
    precision = max(0, min(int(precision), 8))
    return {
        "lat": round(random.uniform(18.0, 53.5), precision),
        "lng": round(random.uniform(73.5, 135.0), precision),
    }


@tool(
    key="td_user_profile", name="用户档案", category="testdata",
    description="生成一条完整用户档案（姓名/手机号/邮箱/身份证/地址）", requires=FAKER, sensitive=True,
    params=(),
)
def td_user_profile() -> dict[str, str]:
    fake = _faker()
    return {
        "name": fake.name(),
        "phone": td_phone(),
        "email": td_email(),
        "idCard": _id_card(),
        "address": f"{fake.city()}{fake.street_address()}",
    }
