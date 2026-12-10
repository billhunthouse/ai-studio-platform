"""随机类工具：整数、浮点、字符串、UUID、布尔、MAC、IP、日期、密码、颜色、序列。"""
from __future__ import annotations

import random
import string
import uuid
from datetime import date, timedelta
from typing import Any

from .registry import Param, tool

LOWER = string.ascii_lowercase
UPPER = string.ascii_uppercase
DIGITS = string.digits


@tool(
    key="random_int", name="随机整数", category="random",
    description="生成指定区间内的随机整数",
    params=(
        Param("min", "最小值", "int", default=0, arg="min_value"),
        Param("max", "最大值", "int", default=100, arg="max_value"),
        Param("count", "数量", "int", default=1),
    ),
)
def random_int(min_value: int = 0, max_value: int = 100, count: int = 1) -> Any:
    low, high = int(min_value), int(max_value)
    if low > high:
        low, high = high, low
    total = max(1, min(int(count), 1000))
    items = [random.randint(low, high) for _ in range(total)]
    return items[0] if total == 1 else items


@tool(
    key="random_float", name="随机浮点数", category="random",
    description="生成区间内的随机浮点数",
    params=(
        Param("min", "最小值", "number", default=0, arg="min_value"),
        Param("max", "最大值", "number", default=1, arg="max_value"),
        Param("precision", "小数位", "int", default=2),
    ),
)
def random_float(min_value: float = 0, max_value: float = 1, precision: int = 2) -> float:
    low, high = float(min_value), float(max_value)
    if low > high:
        low, high = high, low
    return round(random.uniform(low, high), max(0, min(int(precision), 10)))


@tool(
    key="random_string", name="随机字符串", category="random",
    description="按字符集生成随机字符串",
    params=(
        Param("length", "长度", "int", default=8),
        Param("charset", "字符集", "string", default="alnum",
              description="alnum|alpha|digit|hex|all"),
    ),
)
def random_string(length: int = 8, charset: str = "alnum") -> str:
    pools = {
        "alnum": LOWER + UPPER + DIGITS,
        "alpha": LOWER + UPPER,
        "digit": DIGITS,
        "hex": "0123456789abcdef",
        "all": LOWER + UPPER + DIGITS + string.punctuation,
    }
    pool = pools.get(charset, pools["alnum"])
    return "".join(random.choice(pool) for _ in range(max(1, min(int(length), 4096))))


@tool(
    key="random_uuid", name="随机 UUID", category="random",
    description="生成 v4 UUID（可选去连字符、大写）",
    params=(
        Param("dashes", "保留连字符", "bool", default=True),
        Param("upper", "大写", "bool", default=False),
    ),
)
def random_uuid(dashes: bool = True, upper: bool = False) -> str:
    value = str(uuid.uuid4())
    if not dashes:
        value = value.replace("-", "")
    return value.upper() if upper else value


@tool(
    key="random_bool", name="随机布尔值", category="random",
    description="按概率生成 true/false",
    params=(Param("probability", "true 的概率", "number", default=0.5),),
)
def random_bool(probability: float = 0.5) -> bool:
    return random.random() < float(probability)


@tool(
    key="random_mac", name="随机 MAC 地址", category="random",
    description="生成 xx:xx:xx:xx:xx:xx 格式的 MAC",
    params=(Param("upper", "大写", "bool", default=False),),
)
def random_mac(upper: bool = False) -> str:
    parts = [f"{random.randint(0, 255):02x}" for _ in range(6)]
    value = ":".join(parts)
    return value.upper() if upper else value


@tool(
    key="random_ip", name="随机 IP 地址", category="random",
    description="生成随机 IPv4（可指定私网段）",
    params=(Param("private", "仅私网段", "bool", default=False),),
)
def random_ip(private: bool = False) -> str:
    if private:
        return random.choice([
            f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}",
            f"192.168.{random.randint(0,255)}.{random.randint(1,254)}",
            f"172.{random.randint(16,31)}.{random.randint(0,255)}.{random.randint(1,254)}",
        ])
    return ".".join(str(random.randint(1, 254)) for _ in range(4))


@tool(
    key="random_date", name="随机日期", category="random",
    description="生成区间内的随机日期（默认近 30 天）",
    params=(
        Param("days", "向前天数", "int", default=30),
        Param("format", "格式", "string", default="%Y-%m-%d"),
    ),
)
def random_date(days: int = 30, format: str = "%Y-%m-%d") -> str:
    span = max(1, int(days))
    return (date.today() - timedelta(days=random.randint(0, span))).strftime(format)


@tool(
    key="random_password", name="随机密码", category="random",
    description="生成含大小写数字符号的随机密码",
    params=(
        Param("length", "长度", "int", default=12),
        Param("symbols", "包含符号", "bool", default=True),
    ),
)
def random_password(length: int = 12, symbols: bool = True) -> str:
    pool = LOWER + UPPER + DIGITS + (string.punctuation if symbols else "")
    size = max(6, min(int(length), 128))
    while True:
        value = "".join(random.choice(pool) for _ in range(size))
        if any(c.islower() for c in value) and any(c.isupper() for c in value) and any(c.isdigit() for c in value):
            return value


@tool(
    key="random_color", name="随机颜色", category="random",
    description="生成 HEX 或 RGB 颜色",
    params=(Param("format", "格式", "string", default="hex", description="hex|rgb"),),
)
def random_color(format: str = "hex") -> str:
    r, g, b = (random.randint(0, 255) for _ in range(3))
    return f"rgb({r}, {g}, {b})" if format == "rgb" else f"#{r:02X}{g:02X}{b:02X}"


@tool(
    key="random_sequence", name="随机序列数据", category="random",
    description="按字段模板生成多行序列数据（每行字段用逗号分隔）",
    params=(
        Param("fields", "字段", "string", required=True, example="id:int[1,1000],name:string[6]",
              description="name:type 形式，type 支持 int[min,max]、string[len]、bool、uuid"),
        Param("count", "行数", "int", default=5),
    ),
)
def random_sequence(fields: str, count: int = 5) -> list[dict[str, Any]]:
    tokens = [token.strip() for token in fields.split(",") if token.strip()]
    specs = []
    for token in tokens:
        if ":" not in token:
            raise ValueError(f"字段格式应为 name:type，收到 {token}")
        name, kind = token.split(":", 1)
        specs.append((name.strip(), kind.strip()))
    rows = []
    for _ in range(max(1, min(int(count), 1000))):
        row: dict[str, Any] = {}
        for name, kind in specs:
            if kind.startswith("int["):
                low, high = kind[4:-1].split(",")[:2]
                row[name] = random.randint(int(low), int(high))
            elif kind.startswith("string["):
                row[name] = random_string(int(kind[7:-1]))
            elif kind == "bool":
                row[name] = random_bool()
            elif kind == "uuid":
                row[name] = str(uuid.uuid4())
            else:
                row[name] = random_string(8)
        rows.append(row)
    return rows
