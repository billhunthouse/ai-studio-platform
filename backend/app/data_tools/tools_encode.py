"""编码类工具：条码/二维码、时间戳、进制、Unicode/ASCII、颜色、URL、JWT、Base64 与图片。"""
from __future__ import annotations

import base64
import binascii
import io
import json
import time
import urllib.parse
from datetime import datetime
from typing import Any

from .registry import Param, tool

MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _png_data_url(payload: bytes, filename: str) -> dict[str, str]:
    return {
        "dataUrl": "data:image/png;base64," + base64.b64encode(payload).decode("ascii"),
        "filename": filename,
        "mime": "image/png",
    }


@tool(
    key="barcode_gen", name="生成条形码", category="encode",
    description="生成 Code128 条形码 PNG", requires=("barcode", "PIL"),
    params=(
        Param("text", "内容", "string", required=True, example="6901234567892"),
        Param("format", "标准", "string", default="code128", description="code128|ean13|code39"),
    ),
)
def barcode_gen(text: str, format: str = "code128") -> dict[str, str]:
    from barcode import get_barcode_class
    from barcode.writer import ImageWriter

    try:
        klass = get_barcode_class(format or "code128")
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"不支持的条码标准：{format}（{exc}）") from exc
    buffer = io.BytesIO()
    klass(text, writer=ImageWriter()).write(buffer)
    return _png_data_url(buffer.getvalue(), f"barcode-{format}.png")


@tool(
    key="qrcode_gen", name="生成二维码", category="encode",
    description="把文本/链接生成二维码 PNG", requires=("qrcode", "PIL"),
    params=(
        Param("text", "内容", "text", required=True, example="https://example.com"),
        Param("size", "边长(像素)", "int", default=256),
    ),
)
def qrcode_gen(text: str, size: int = 256) -> dict[str, str]:
    import qrcode

    image = qrcode.make(text)
    side = max(64, min(int(size), 1024))
    image = image.resize((side, side))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return _png_data_url(buffer.getvalue(), "qrcode.png")


@tool(
    key="qrcode_decode", name="二维码解析", category="encode",
    description="从图片 base64 中解析二维码内容", requires=("pyzbar", "PIL"),
    params=(Param("image", "图片 Base64 或 dataUrl", "text", required=True),),
)
def qrcode_decode(image: str) -> list[str]:
    from PIL import Image
    from pyzbar.pyzbar import decode

    raw = image.split(",", 1)[-1] if image.startswith("data:") else image
    data = base64.b64decode(raw)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("图片超过 5MB 上限")
    return [item.data.decode("utf-8", errors="replace") for item in decode(Image.open(io.BytesIO(data)))]


@tool(
    key="timestamp_convert", name="时间戳转换", category="encode",
    description="秒/毫秒时间戳与日期互转（默认本机时区）",
    params=(
        Param("value", "时间戳或日期", "string", required=True, example="1700000000"),
        Param("to", "方向", "string", default="datetime", description="datetime=时间戳转日期；timestamp=日期转时间戳"),
        Param("unit", "单位", "string", default="ms", description="ms|s"),
        Param("format", "日期格式", "string", default="%Y-%m-%d %H:%M:%S"),
    ),
)
def timestamp_convert(value: str, to: str = "datetime", unit: str = "ms", format: str = "%Y-%m-%d %H:%M:%S") -> Any:
    if to == "timestamp":
        parsed = datetime.strptime(value.strip(), format)
        return int(parsed.timestamp() * 1000) if unit == "ms" else int(parsed.timestamp())
    number = float(value.strip())
    seconds = number / 1000 if unit == "ms" else number
    return datetime.fromtimestamp(seconds).strftime(format)


@tool(
    key="radix_convert", name="进制转换", category="encode",
    description="在 2~36 进制之间转换整数",
    params=(
        Param("value", "数值", "string", required=True, example="255"),
        Param("fromBase", "源进制", "int", default=10),
        Param("toBase", "目标进制", "int", default=16),
    ),
)
def radix_convert(value: str, fromBase: int = 10, toBase: int = 16) -> str:
    base_in, base_out = int(fromBase), int(toBase)
    if not 2 <= base_in <= 36 or not 2 <= base_out <= 36:
        raise ValueError("进制需在 2~36 之间")
    number = int(str(value).strip(), base_in)
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    if number == 0:
        return "0"
    sign = "-" if number < 0 else ""
    number = abs(number)
    out = []
    while number:
        number, rem = divmod(number, base_out)
        out.append(digits[rem])
    return sign + "".join(reversed(out))


@tool(
    key="unicode_convert", name="Unicode 转换", category="encode",
    description="文本与 \\uXXXX 转义互转",
    params=(
        Param("text", "文本", "text", required=True),
        Param("to", "方向", "string", default="unicode", description="unicode=转义；text=还原"),
    ),
)
def unicode_convert(text: str, to: str = "unicode") -> str:
    if to == "text":
        return text.encode("utf-8").decode("unicode_escape")
    return "".join(ch if ord(ch) < 128 else f"\\u{ord(ch):04x}" for ch in text)


@tool(
    key="ascii_convert", name="ASCII 转换", category="encode",
    description="文本与 ASCII 码（十进制/十六进制）互转",
    params=(
        Param("text", "文本或编码", "text", required=True),
        Param("to", "方向", "string", default="ascii", description="ascii=转编码；text=还原"),
        Param("base", "进制", "string", default="10", description="10|16"),
    ),
)
def ascii_convert(text: str, to: str = "ascii", base: str = "10") -> str:
    if to == "text":
        codes = [chunk for chunk in text.replace(",", " ").split() if chunk]
        radix = 16 if base == "16" else 10
        return "".join(chr(int(chunk, radix)) for chunk in codes)
    radix = 16 if base == "16" else 10
    return " ".join(format(ord(ch), "x" if radix == 16 else "d") for ch in text)


@tool(
    key="color_convert", name="颜色值转换", category="encode",
    description="HEX 与 RGB 互转",
    params=(
        Param("value", "颜色值", "string", required=True, example="#2D5BFF"),
        Param("to", "方向", "string", default="rgb", description="rgb=HEX 转 RGB；hex=RGB 转 HEX"),
    ),
)
def color_convert(value: str, to: str = "rgb") -> str:
    text = value.strip()
    if to == "hex":
        parts = [int(p) for p in text.replace("rgb", "").strip("() ").split(",")]
        if len(parts) != 3:
            raise ValueError("RGB 格式应为 r,g,b")
        return "#" + "".join(f"{max(0, min(255, p)):02X}" for p in parts)
    hex_text = text.lstrip("#")
    if len(hex_text) == 3:
        hex_text = "".join(ch * 2 for ch in hex_text)
    if len(hex_text) != 6:
        raise ValueError("HEX 格式应为 #RRGGBB")
    r, g, b = (int(hex_text[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgb({r}, {g}, {b})"


@tool(
    key="url_encode", name="URL 编码", category="encode",
    description="对文本做 URL 百分号编码",
    params=(Param("text", "文本", "text", required=True),
            Param("safe", "不编码字符", "string", default="/")),
)
def url_encode(text: str, safe: str = "/") -> str:
    return urllib.parse.quote(text, safe=safe)


@tool(
    key="url_decode", name="URL 解码", category="encode",
    description="还原 URL 百分号编码",
    params=(Param("text", "编码文本", "text", required=True),),
)
def url_decode(text: str) -> str:
    return urllib.parse.unquote(text)


@tool(
    key="jwt_decode", name="JWT 解码", category="encode",
    description="解码 JWT 的 Header 与 Payload（不校验签名）", sensitive=True,
    params=(Param("token", "JWT", "text", required=True),),
)
def jwt_decode(token: str) -> dict[str, Any]:
    parts = token.strip().split(".")
    if len(parts) < 2:
        raise ValueError("不是合法的 JWT（应为 header.payload.signature）")

    def decode(segment: str) -> Any:
        padded = segment + "=" * (-len(segment) % 4)
        return json.loads(base64.urlsafe_b64decode(padded))

    return {"header": decode(parts[0]), "payload": decode(parts[1]), "signature": parts[2] if len(parts) > 2 else ""}


@tool(
    key="image_to_base64", name="图片转 Base64", category="encode",
    description="把图片 Base64/二进制转成 dataUrl（5MB 上限）", sensitive=True,
    params=(Param("image", "图片 Base64 或 dataUrl", "text", required=True),),
)
def image_to_base64(image: str) -> dict[str, str]:
    raw = image.split(",", 1)[-1] if image.startswith("data:") else image
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"不是合法的 Base64：{exc}") from exc
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("图片超过 5MB 上限")
    mime = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg" if data[:2] == b"\xff\xd8" else "application/octet-stream"
    return {"dataUrl": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}",
            "filename": "image", "mime": mime, "bytes": str(len(data))}


@tool(
    key="base64_to_image", name="Base64 转图片", category="encode",
    description="把 Base64 还原为可下载的图片（5MB 上限）", sensitive=True,
    params=(Param("text", "Base64", "text", required=True),
            Param("mime", "MIME", "string", default="image/png")),
)
def base64_to_image(text: str, mime: str = "image/png") -> dict[str, str]:
    raw = text.split(",", 1)[-1] if text.startswith("data:") else text
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"不是合法的 Base64：{exc}") from exc
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("图片超过 5MB 上限")
    return {"dataUrl": f"data:{mime};base64," + base64.b64encode(data).decode("ascii"),
            "filename": "image.png", "mime": mime}


@tool(
    key="base64_encode", name="Base64 编码", category="encode",
    description="文本转 Base64（UTF-8）",
    params=(Param("text", "文本", "text", required=True),
            Param("urlsafe", "URL 安全字符集", "bool", default=False)),
)
def base64_encode(text: str, urlsafe: bool = False) -> str:
    raw = text.encode("utf-8")
    return (base64.urlsafe_b64encode(raw) if urlsafe else base64.b64encode(raw)).decode("ascii")


@tool(
    key="base64_decode", name="Base64 解码", category="encode",
    description="Base64 转文本（UTF-8）",
    params=(Param("text", "Base64", "text", required=True),
            Param("urlsafe", "URL 安全字符集", "bool", default=False)),
)
def base64_decode(text: str, urlsafe: bool = False) -> str:
    padded = text.strip() + "=" * (-len(text.strip()) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded) if urlsafe else base64.b64decode(padded)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"不是合法的 Base64：{exc}") from exc
    return raw.decode("utf-8", errors="replace")
