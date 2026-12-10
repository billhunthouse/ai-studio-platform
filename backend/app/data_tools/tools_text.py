"""字符类工具：对比、正则、去空白、替换、转义、统计、大小写、格式化。"""
from __future__ import annotations

import difflib
import re
from typing import Any

from .registry import Param, tool


@tool(
    key="text_diff", name="文本对比", category="text",
    description="逐行对比两段文本，输出差异行",
    params=(
        Param("left", "左侧文本", "text", required=True),
        Param("right", "右侧文本", "text", required=True),
    ),
)
def text_diff(left: str, right: str) -> list[str]:
    return [line for line in difflib.unified_diff(
        left.splitlines(), right.splitlines(), lineterm="", n=2,
    ) if not line.startswith(("---", "+++"))]


@tool(
    key="regex_test", name="正则测试", category="text",
    description="用正则匹配文本，返回全部命中与分组",
    params=(
        Param("text", "文本", "text", required=True),
        Param("pattern", "正则", "string", required=True, example=r"\d{3,}"),
        Param("group", "分组序号", "int", default=0, description="0 表示整个匹配"),
    ),
)
def regex_test(text: str, pattern: str, group: int = 0) -> dict[str, Any]:
    try:
        regex = re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"正则不合法：{exc}") from exc
    matches = [m.group(int(group) if int(group) < len(m.groups()) + 1 else 0) for m in regex.finditer(text)]
    return {"count": len(matches), "matches": matches}


@tool(
    key="text_strip", name="去除空白换行", category="text",
    description="去掉首尾空白；可选合并内部空行",
    params=(
        Param("text", "文本", "text", required=True),
        Param("collapse", "合并连续空白", "bool", default=False),
    ),
)
def text_strip(text: str, collapse: bool = False) -> str:
    result = text.strip()
    return re.sub(r"[ \t]+", " ", result) if collapse else result


@tool(
    key="text_replace", name="字符串替换", category="text",
    description="按字面量或正则替换文本",
    params=(
        Param("text", "文本", "text", required=True),
        Param("find", "查找", "string", required=True),
        Param("replace", "替换为", "string", default=""),
        Param("regex", "按正则匹配", "bool", default=False),
    ),
)
def text_replace(text: str, find: str, replace: str = "", regex: bool = False) -> str:
    return re.sub(find, replace, text) if regex else text.replace(find, replace)


@tool(
    key="text_escape", name="字符串转义", category="text",
    description="转义换行、制表符与引号（JSON 风格）",
    params=(Param("text", "文本", "text", required=True),),
)
def text_escape(text: str) -> str:
    import json

    return json.dumps(text, ensure_ascii=False)[1:-1]


@tool(
    key="text_unescape", name="字符串反转义", category="text",
    description="还原 \\n、\\t、\\uXXXX 等转义序列",
    params=(Param("text", "文本", "text", required=True),),
)
def text_unescape(text: str) -> str:
    import json

    try:
        return json.loads(f'"{text}"')
    except Exception:  # noqa: BLE001 —— 非法转义时按常见序列退一步处理
        return text.encode("utf-8").decode("unicode_escape")


@tool(
    key="text_count", name="字数统计", category="text",
    description="统计字符数、词数、行数与中文字数",
    params=(Param("text", "文本", "text", required=True),),
)
def text_count(text: str) -> dict[str, int]:
    return {
        "chars": len(text),
        "charsNoSpace": len(re.sub(r"\s", "", text)),
        "words": len(text.split()),
        "lines": len(text.splitlines()) or (1 if text else 0),
        "chinese": len(re.findall(r"[一-鿿]", text)),
    }


@tool(
    key="text_case", name="大小写转换", category="text",
    description="upper / lower / title / camel / snake / kebab",
    params=(
        Param("text", "文本", "text", required=True),
        Param("mode", "模式", "string", default="lower",
              example="lower", description="upper|lower|title|camel|snake|kebab"),
    ),
)
def text_case(text: str, mode: str = "lower") -> str:
    words = [w for w in re.split(r"[\s_\-]+", text.strip()) if w]
    if mode == "upper":
        return text.upper()
    if mode == "lower":
        return text.lower()
    if mode == "title":
        return text.title()
    if mode == "camel":
        return words[0].lower() + "".join(w.capitalize() for w in words[1:]) if words else ""
    if mode == "snake":
        return "_".join(w.lower() for w in words)
    if mode == "kebab":
        return "-".join(w.lower() for w in words)
    raise ValueError(f"不支持的模式：{mode}")


@tool(
    key="text_format", name="字符串格式化", category="text",
    description="用 {name} 占位符填充模板，参数形如 a=1,b=2",
    params=(
        Param("template", "模板", "text", required=True, example="你好 {name}"),
        Param("values", "参数", "text", required=True, example="name=张三",
              description="k=v，多个用英文逗号分隔"),
    ),
)
def text_format(template: str, values: str) -> str:
    pairs: dict[str, str] = {}
    for chunk in values.split(","):
        if "=" not in chunk:
            continue
        key, value = chunk.split("=", 1)
        pairs[key.strip()] = value.strip()
    try:
        return template.format(**pairs)
    except KeyError as exc:
        raise ValueError(f"模板缺少参数：{exc}") from exc
