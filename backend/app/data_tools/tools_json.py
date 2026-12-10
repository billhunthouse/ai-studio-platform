"""JSON 类工具：格式化、校验、对比、JSONPath、扁平化、与 XML/YAML 互转。"""
from __future__ import annotations

import json
from typing import Any

from .registry import Param, tool


def _loads(text: str) -> Any:
    return json.loads(text)


@tool(
    key="json_format", name="JSON 格式化", category="json",
    description="格式化/压缩 JSON，解析失败给出具体位置",
    params=(
        Param("text", "JSON 文本", "text", required=True, example='{"a":1}'),
        Param("indent", "缩进", "int", default=2, example=2, description="0 表示压缩成一行"),
    ),
)
def json_format(text: str, indent: int = 2) -> str:
    value = _loads(text)
    if int(indent) <= 0:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(value, ensure_ascii=False, indent=int(indent))


@tool(
    key="json_validate", name="JSON 校验", category="json",
    description="校验 JSON 合法性并返回根类型",
    params=(Param("text", "JSON 文本", "text", required=True),),
)
def json_validate(text: str) -> dict[str, Any]:
    try:
        value = _loads(text)
    except json.JSONDecodeError as exc:
        return {"valid": False, "error": f"第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}"}
    kind = "object" if isinstance(value, dict) else "array" if isinstance(value, list) else type(value).__name__
    return {"valid": True, "rootType": kind}


def _diff(left: Any, right: Any, path: str = "$") -> list[dict[str, Any]]:
    if type(left) is not type(right):
        return [{"path": path, "kind": "type", "left": left, "right": right}]
    if isinstance(left, dict):
        out: list[dict[str, Any]] = []
        for key in sorted(set(left) | set(right)):
            child = f"{path}.{key}"
            if key not in left:
                out.append({"path": child, "kind": "added", "right": right[key]})
            elif key not in right:
                out.append({"path": child, "kind": "removed", "left": left[key]})
            else:
                out.extend(_diff(left[key], right[key], child))
        return out
    if isinstance(left, list):
        out = []
        for index in range(max(len(left), len(right))):
            child = f"{path}[{index}]"
            if index >= len(left):
                out.append({"path": child, "kind": "added", "right": right[index]})
            elif index >= len(right):
                out.append({"path": child, "kind": "removed", "left": left[index]})
            else:
                out.extend(_diff(left[index], right[index], child))
        return out
    return [] if left == right else [{"path": path, "kind": "changed", "left": left, "right": right}]


@tool(
    key="json_diff", name="JSON 对比", category="json",
    description="结构化对比两段 JSON，返回差异路径与新旧值",
    params=(
        Param("left", "左侧 JSON", "text", required=True),
        Param("right", "右侧 JSON", "text", required=True),
    ),
)
def json_diff(left: str, right: str) -> list[dict[str, Any]]:
    return _diff(_loads(left), _loads(right))


@tool(
    key="json_path", name="JSONPath 查询", category="json",
    description="按 JSONPath 取值（支持 $.a.b[0] 与通配）", requires=("jsonpath_ng",),
    params=(
        Param("text", "JSON 文本", "text", required=True),
        Param("path", "JSONPath", "string", required=True, example="$.data.items[0].id"),
    ),
)
def json_path(text: str, path: str) -> Any:
    from jsonpath_ng.ext import parse

    value = _loads(text)
    matches = [m.value for m in parse(path).find(value)]
    if not matches:
        return None
    return matches[0] if len(matches) == 1 else matches


def _walk(value: Any, prefix: str = "") -> list[tuple[str, Any]]:
    items: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            items.extend(_walk(child, f"{prefix}.{key}" if prefix else key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            items.extend(_walk(child, f"{prefix}[{index}]"))
    else:
        items.append((prefix, value))
    return items


@tool(
    key="json_flatten", name="扁平化 JSON", category="json",
    description="把嵌套 JSON 展平成「路径 → 值」的一层对象",
    params=(Param("text", "JSON 文本", "text", required=True),
            Param("separator", "路径分隔符", "string", default=".")),
)
def json_flatten(text: str, separator: str = ".") -> dict[str, Any]:
    pairs = _walk(_loads(text))
    return {(path.replace(".", separator) if separator != "." else path): value for path, value in pairs}


@tool(
    key="json_paths", name="JSON 路径枚举", category="json",
    description="列出 JSON 中所有叶子节点的路径",
    params=(Param("text", "JSON 文本", "text", required=True),),
)
def json_paths(text: str) -> list[str]:
    return [path for path, _ in _walk(_loads(text))]


@tool(
    key="json_to_xml", name="JSON 转 XML", category="json",
    description="把 JSON 转为 XML 文本", requires=("lxml",),
    params=(Param("text", "JSON 文本", "text", required=True),
            Param("root", "根节点名", "string", default="root")),
)
def json_to_xml(text: str, root: str = "root") -> str:
    from lxml import etree

    def build(parent, key, value):
        node = etree.SubElement(parent, str(key))
        if isinstance(value, dict):
            for child_key, child in value.items():
                build(node, child_key, child)
        elif isinstance(value, list):
            for item in value:
                build(node, "item", item)
        else:
            node.text = "" if value is None else str(value).lower() if isinstance(value, bool) else str(value)

    top = etree.Element(root or "root")
    value = _loads(text)
    if isinstance(value, dict):
        for key, child in value.items():
            build(top, key, child)
    else:
        build(top, root or "root", value)
    return etree.tostring(top, pretty_print=True, encoding="unicode")


@tool(
    key="xml_to_json", name="XML 转 JSON", category="json",
    description="把 XML 解析为 JSON", requires=("lxml",),
    params=(Param("text", "XML 文本", "text", required=True),
            Param("indent", "缩进", "int", default=2)),
)
def xml_to_json(text: str, indent: int = 2) -> str:
    from lxml import etree

    def convert(node):
        children = list(node)
        if not children:
            return (node.text or "").strip()
        result: dict[str, Any] = {}
        for child in children:
            value = convert(child)
            if child.tag in result:
                existing = result[child.tag]
                if isinstance(existing, list):
                    existing.append(value)
                else:
                    result[child.tag] = [existing, value]
            else:
                result[child.tag] = value
        return result

    root = etree.fromstring(text.encode("utf-8"))
    return json.dumps({root.tag: convert(root)}, ensure_ascii=False, indent=int(indent))


@tool(
    key="json_to_yaml", name="JSON 转 YAML", category="json",
    description="把 JSON 转为 YAML", requires=("yaml",),
    params=(Param("text", "JSON 文本", "text", required=True),),
)
def json_to_yaml(text: str) -> str:
    import yaml

    return yaml.safe_dump(_loads(text), allow_unicode=True, sort_keys=False)


@tool(
    key="yaml_to_json", name="YAML 转 JSON", category="json",
    description="把 YAML 转为 JSON", requires=("yaml",),
    params=(Param("text", "YAML 文本", "text", required=True),
            Param("indent", "缩进", "int", default=2)),
)
def yaml_to_json(text: str, indent: int = 2) -> str:
    import yaml

    return json.dumps(yaml.safe_load(text), ensure_ascii=False, indent=int(indent))
