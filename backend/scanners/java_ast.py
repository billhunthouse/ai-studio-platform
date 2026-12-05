"""Java Controller 的 tree-sitter AST 解析（P1 地基）。

与 java_scanner.parse_controller（正则）产出同构的 ApiFact，差别：
- 注解 ↔ 方法归属由 AST 决定：注释里/字符串里的 "@GetMapping" 不再误判成端点，
  注解与方法的对应不再依赖"往下找第一个 public"的文本假设；
- 每个端点带精确证据行号（ApiFact.line，落到 spec_ref 的 file#L<line>）；
- 任一文件解析失败返回 None，调用方回退正则实现（CBM 式 quarantine-lite：
  单文件失败不污染整体，也不伪造结果）。

参数/请求体/响应/关联表等细节复用 java_scanner 的正则 helper：
AST 给出方法切片后，签名与方法体文本交给既有解析器，两边语义对齐。
"""
from __future__ import annotations

import re
from pathlib import Path

try:
    import tree_sitter_java as _tsj
    from tree_sitter import Language as _Language
    from tree_sitter import Parser as _Parser
    _PARSER = _Parser(_Language(_tsj.language()))
except ImportError:  # 依赖未安装：整体不可用，调用方走正则回退
    _PARSER = None

_MAPPING_VERBS = {
    "GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT",
    "DeleteMapping": "DELETE", "PatchMapping": "PATCH",
}
_STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
_ATTR_RE = r'{key}\s*=\s*"((?:[^"\\]|\\.)*)"'


def available() -> bool:
    return _PARSER is not None


def _text(node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="ignore")


def _annotations(node, src: bytes):
    """方法/类上的 (注解名, 参数源码文本) 序列；marker 注解参数为空串。"""
    modifiers = next((c for c in node.children if c.type == "modifiers"), None)
    if modifiers is None:
        return
    for child in modifiers.children:
        if child.type not in ("marker_annotation", "annotation"):
            continue
        name_node = child.child_by_field_name("name")
        name = _text(name_node, src).rsplit(".", 1)[-1] if name_node else ""
        args_node = child.child_by_field_name("arguments")
        yield name, (_text(args_node, src) if args_node else "")


def _attr(args: str, key: str) -> str:
    m = re.search(_ATTR_RE.format(key=key), args or "")
    return m.group(1) if m else ""


def _iter_classes(node):
    """递归产出所有 class_declaration（含内部类）。"""
    if node.type == "class_declaration":
        yield node
    for child in node.children:
        yield from _iter_classes(child)


def parse_controller(path: Path, repo: Path, permit: list[str]):
    """AST 解析 Controller 文件。返回 ApiFact 列表；解析不可用/失败返回 None（回退正则）。"""
    if not available():
        return None
    from . import java_scanner as js
    try:
        src = path.read_bytes()
        tree = _PARSER.parse(src)
    except Exception:  # noqa: BLE001 —— 读文件/解析失败一律回退正则
        return None
    text = src.decode("utf-8", errors="ignore")

    module = path.parts[len(repo.parts)] if len(path.parts) > len(repo.parts) else ""
    service = js.MODULE_SERVICE.get(module, f"{module.replace('shang-', '')}-service")
    rel_path = str(path.relative_to(repo))
    dynamic_hint = js.detect_dynamic(text)
    # Service/Mapper 字段是简单声明，正则足够（与正则版一致）
    var_service = {var: cls for cls, var in js.SERVICE_FIELD_RE.findall(text)}
    mapper_var = {var: js.camel_to_snake(mapper[: -len("Mapper")])
                  for mapper, var in js.MAPPER_FIELD_RE.findall(text)}

    facts: list[js.ApiFact] = []
    try:
        for cls in _iter_classes(tree.root_node):
            name_node = cls.child_by_field_name("name")
            controller = _text(name_node, src) if name_node else ""
            prefix = ""
            for ann_name, ann_args in _annotations(cls, src):
                if ann_name == "RequestMapping":
                    vals = _STRING_RE.findall(ann_args)
                    prefix = vals[0] if vals else ""
            body = cls.child_by_field_name("body")
            if body is None:
                continue
            for member in body.children:
                if member.type != "method_declaration":
                    continue
                verb, sub_paths = "", []
                summary = description = ""
                for ann_name, ann_args in _annotations(member, src):
                    if ann_name in _MAPPING_VERBS and not verb:
                        verb = _MAPPING_VERBS[ann_name]
                        vals = [v for v in _STRING_RE.findall(ann_args)
                                if v.startswith("/") or v == ""]
                        sub_paths = vals or [""]
                    elif ann_name == "Operation":
                        summary = _attr(ann_args, "summary") or summary
                        description = _attr(ann_args, "description") or description
                if not verb:
                    continue

                m_name_node = member.child_by_field_name("name")
                method_name = _text(m_name_node, src) if m_name_node else ""
                ret_node = member.child_by_field_name("type")
                ret = _text(ret_node, src).strip() if ret_node else ""
                params_node = member.child_by_field_name("parameters")
                params_src = _text(params_node, src) if params_node else "()"
                body_node = member.child_by_field_name("body")
                method_body = _text(body_node, src) if body_node else ""
                line = member.start_point[0] + 1

                params = js.parse_params(f"public {ret} {method_name}{params_src}")
                body_type = next((p["type"] for p in params if p["in"] == "body"), "")
                used_tables: list[str] = []

                def add(tbls: list[str]) -> None:
                    for t in tbls:
                        if t and t not in used_tables:
                            used_tables.append(t)

                for svc_var, svc_cls in var_service.items():
                    calls = re.findall(rf"\b{re.escape(svc_var)}\s*\.\s*(\w+)\s*\(",
                                       method_body)
                    if not calls:
                        continue
                    add(js.resolve_service_tables(repo, svc_cls, calls[0])
                        or js.resolve_service_tables(repo, svc_cls))
                for m_var, tbl in mapper_var.items():
                    if re.search(rf"\b{re.escape(m_var)}\s*\.", method_body):
                        add([tbl])

                item = js.generic_payload(ret)
                resp_shape, resp_fields = js.parse_response(repo, item)

                for sub in sub_paths:
                    full = "/" + "/".join(
                        x.strip("/") for x in (prefix, sub) if x.strip("/"))
                    full = re.sub(r"/+", "/", full) or "/"
                    if len(full) > 1:
                        full = full.rstrip("/")
                    auth = "public" if js.match_permit(full, permit) else (
                        "login:admin" if full.startswith("/admin/")
                        else "login:customer")
                    facts.append(js.ApiFact(
                        method=verb, path=full, summary=summary,
                        description=description, service=service, auth=auth,
                        controller_class=controller, controller_method=method_name,
                        file_path=rel_path, module=module, params=params,
                        response_wrapper=ret, response_type=item,
                        response_shape=resp_shape, response_fields=resp_fields,
                        body_type=body_type,
                        body_fields=js.parse_body_fields(repo, body_type) if body_type else [],
                        mapped_tables=used_tables, dynamic_hint=dynamic_hint,
                        line=line,
                    ))
    except Exception:  # noqa: BLE001 —— 单文件 AST 处理异常：回退正则，不污染整体
        return None
    return facts
