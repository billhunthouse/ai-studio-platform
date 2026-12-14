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

from .lang_specs import JAVA as _SPEC
from .profile import DEFAULT_PROFILE as _DEFAULT_PROFILE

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


def _iter_nodes(node, node_type: str):
    """递归产出指定类型的所有后代节点。"""
    if node.type == node_type:
        yield node
    for child in node.children:
        yield from _iter_nodes(child, node_type)


def parse_controller(path: Path, repo: Path, permit: list[str], profile=None):
    """AST 解析 Controller 文件。返回 ApiFact 列表；解析不可用/失败返回 None（回退正则）。"""
    if not available():
        return None
    from . import java_scanner as js
    profile = profile or _DEFAULT_PROFILE
    try:
        src = path.read_bytes()
        tree = _PARSER.parse(src)
    except Exception:  # noqa: BLE001 —— 读文件/解析失败一律回退正则
        return None
    text = src.decode("utf-8", errors="ignore")

    module = path.parts[len(repo.parts)] if len(path.parts) > len(repo.parts) else ""
    service = profile.service_for(module)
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
                if ann_name == _SPEC.class_prefix_annotation:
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
                    if ann_name in _SPEC.mapping_annotations and not verb:
                        verb = _SPEC.mapping_annotations[ann_name]
                        vals = [v for v in _STRING_RE.findall(ann_args)
                                if v.startswith("/") or v == ""]
                        sub_paths = vals or [""]
                    elif ann_name == _SPEC.operation_annotation:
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
                    auth = profile.auth_for(full, js.match_permit(full, permit))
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


def parse_entity(path: Path, repo: Path, profile=None):
    """AST 解析 MyBatis 实体 → TableFact（带证据行号）。

    返回 None 的两种含义由调用方统一回退正则处理：AST 不可用/解析失败，
    或该文件确实不是实体（正则版会得出同样结论，幂等无害）。"""
    if not available():
        return None
    from . import java_scanner as js
    profile = profile or _DEFAULT_PROFILE
    try:
        src = path.read_bytes()
        tree = _PARSER.parse(src)
    except Exception:  # noqa: BLE001
        return None

    module = path.parts[len(repo.parts)] if len(path.parts) > len(repo.parts) else ""
    service = profile.service_for(module)

    try:
        for cls in _iter_classes(tree.root_node):
            cls_anns = list(_annotations(cls, src))
            ann_names = {n for n, _ in cls_anns}
            superclass = cls.child_by_field_name("superclass")
            extends_base = bool(superclass is not None
                                and _SPEC.base_entity in _text(superclass, src))
            if _SPEC.entity_annotation not in ann_names and not extends_base:
                continue
            name_node = cls.child_by_field_name("name")
            entity_class = _text(name_node, src) if name_node else ""
            if not entity_class:
                continue

            table_name = js.camel_to_snake(entity_class)
            schema = profile.schema_for(module)
            for ann_name, ann_args in cls_anns:
                if ann_name != _SPEC.entity_annotation:
                    continue
                v = _attr(ann_args, "value") or (next(
                    (s for s in _STRING_RE.findall(ann_args)), ""))
                if v:
                    table_name = js.unescape_java_string(v)
                s = _attr(ann_args, "schema")
                if s:
                    schema = s

            columns: list[dict] = [dict(c) for c in _SPEC.base_columns] \
                if extends_base else []
            body = cls.child_by_field_name("body")
            if body is None:
                continue
            for member in body.children:
                if member.type != "field_declaration":
                    continue
                mods_node = next((c for c in member.children
                                  if c.type == "modifiers"), None)
                mods_text = _text(mods_node, src) if mods_node else ""
                if "static" in mods_text:
                    continue
                # 与正则版 FIELD_RE 对齐：只认带访问修饰符的字段
                if not any(k in mods_text for k in ("private", "protected", "public")):
                    continue
                m_anns = list(_annotations(member, src))
                if any(n == _SPEC.field_skip_annotation
                       and re.search(_SPEC.field_skip_pattern, a or "")
                       for n, a in m_anns):
                    continue
                type_node = member.child_by_field_name("type")
                decl_node = member.child_by_field_name("declarator")
                java_type = _text(type_node, src).strip() if type_node else ""
                decl_name = decl_node.child_by_field_name("name") \
                    if decl_node is not None else None
                field_name = _text(decl_name, src) if decl_name is not None else ""
                if not java_type or not field_name:
                    continue
                col_name = js.camel_to_snake(field_name)
                if any(c["name"] == col_name for c in columns):
                    continue
                comment = next((_attr(a, _SPEC.comment_attr)
                                for n, a in m_anns
                                if n == _SPEC.comment_annotation and _attr(a, _SPEC.comment_attr)),
                               "")
                if not comment:
                    glossed = js.glossary_comment_for(table_name, col_name)
                    if glossed:
                        comment = glossed[0]
                # 还原 "@Name(args)" 文本，供 sql_type 等正则 helper 判定
                ann_texts = [f"@{n}({a})" if a else f"@{n}" for n, a in m_anns]
                columns.append({
                    "name": col_name,
                    "type": js.sql_type(java_type, ann_texts),
                    "nullable": java_type not in js.PRIMITIVES,
                    "primaryKey": any(n == _SPEC.id_annotation for n, _ in m_anns),
                    "comment": comment,
                })

            if not columns:
                continue
            # 精确类型以真实业务库为准（与正则版一致，不可用时保留推断类型）
            try:
                from agents.field_glossary import real_column_types
                types = real_column_types(schema, table_name)
                if types:
                    for col in columns:
                        if col["name"] in types:
                            col["type"] = types[col["name"]]
            except Exception:  # noqa: BLE001
                pass
            return js.TableFact(
                schema=schema, name=table_name, service=service, columns=columns,
                source_file=str(path.relative_to(repo)), entity_class=entity_class,
                module=module, line=cls.start_point[0] + 1,
                database=profile.database)
    except Exception:  # noqa: BLE001
        return None
    return None


def parse_methods(text: str, rel_path: str) -> list[dict] | None:
    """AST 版方法解析（供 app/callgraph）：输出与 callgraph.parse_methods 同构。

    差异（有意的行为改进，不影响图结构消费方）：
    - 内部类方法归到内部类自己的 Class#method（正则版一律记到首个类名下）；
    - new X() 构造调用不再产生调用名（正则版会记入名为类名的伪调用）；
    - 注释/字符串里的"调用"天然免疫（无需 strip_noise）。
    """
    if not available():
        return None
    try:
        src = text.encode("utf-8")
        tree = _PARSER.parse(src)
    except Exception:  # noqa: BLE001
        return None

    methods: list[dict] = []
    try:
        for cls in _iter_classes(tree.root_node):
            name_node = cls.child_by_field_name("name")
            klass = _text(name_node, src) if name_node else ""
            body = cls.child_by_field_name("body")
            if not klass or body is None:
                continue
            for member in body.children:
                if member.type != "method_declaration":
                    continue
                body_node = member.child_by_field_name("body")
                if body_node is None:  # 抽象/接口方法无方法体，与正则版一致不计入
                    continue
                m_name = member.child_by_field_name("name")
                name = _text(m_name, src) if m_name else ""
                if not name or name == klass:
                    continue
                calls: list[dict[str, str]] = []
                for inv in _iter_nodes(body_node, "method_invocation"):
                    callee_node = inv.child_by_field_name("name")
                    callee = _text(callee_node, src) if callee_node else ""
                    if not callee:
                        continue
                    recv = ""
                    obj_node = inv.child_by_field_name("object")
                    var_recv = False
                    if obj_node is not None:
                        obj_text = _text(obj_node, src)
                        if re.fullmatch(r"[A-Z]\w*", obj_text):
                            recv = obj_text
                        elif re.fullmatch(r"[a-z_]\w*", obj_text) and obj_text not in {"this", "super"}:
                            recv = obj_text
                            var_recv = True
                    call = {"name": callee, "recv": recv}
                    if var_recv:
                        call["var"] = True
                    calls.append(call)
                methods.append({
                    "id": f"{klass}#{name}",
                    "klass": klass, "name": name, "file": rel_path,
                    "line": (m_name.start_point[0] + 1) if m_name
                            else member.start_point[0] + 1,
                    "endLine": member.end_point[0] + 1,
                    "calls": calls,
                })
    except Exception:  # noqa: BLE001
        return None
    return methods
