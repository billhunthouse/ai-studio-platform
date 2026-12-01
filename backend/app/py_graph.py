"""Python 静态调用图（AST）：为 pytest 仓库提供与 Java 同构的调用图。

边界（与手册一致）：
- 静态分析按名解析：`table[op](...)`、反射、getattr 等**动态调用看不到**，由运行时探针补图；
- 节点 = 非测试文件的函数/方法（`文件::函数`）；测试文件不进入图，只用于判断「被测试走到」；
- 覆盖口径与 Java 一致：测试按名引用 = 直接测试；沿调用最多三层 = 被测试走到。
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

EXCLUDE_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "target", "dist",
                "build", "out", ".idea", ".next", "coverage", ".pytest_cache"}
MAX_FILES = 20000


def _is_test_path(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return name.startswith("test_") or name.endswith("_test.py") or "/tests/" in f"/{rel}" or "/test/" in f"/{rel}"


def _functions(tree: ast.AST, rel: str) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{prefix}{child.name}"
                nodes.append({
                    "id": f"{rel}::{qual}", "name": child.name, "qualname": qual, "file": rel,
                    "line": child.lineno, "endLine": getattr(child, "end_lineno", child.lineno),
                    "body": child,
                })
                visit(child, f"{qual}.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")

    visit(tree, "")
    return nodes


def _called_names(node: ast.AST) -> list[str]:
    names: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                names.append(func.id)
            elif isinstance(func, ast.Attribute):
                names.append(func.attr)
    return names


def scan_repo(root: Path) -> dict[str, Any]:
    methods: dict[str, dict[str, Any]] = {}
    by_name: dict[str, list[str]] = {}
    calls_by_node: dict[str, list[str]] = {}
    test_refs: set[str] = set()

    files: list[Path] = []
    for path in root.rglob("*.py"):
        if any(part in EXCLUDE_DIRS for part in path.parts) or path.stat().st_size > 2 * 1024 * 1024:
            continue
        files.append(path)
        if len(files) > MAX_FILES:
            break

    for path in files:
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        if _is_test_path(rel):
            for node in ast.walk(tree):
                test_refs.update(_called_names(node))
            continue
        for item in _functions(tree, rel):
            body = item.pop("body")
            methods[item["id"]] = item
            calls_by_node[item["id"]] = _called_names(body)
            by_name.setdefault(item["name"], []).append(item["id"])

    # 静态解析：同类/同文件优先 → 全仓库唯一同名
    for mid, calls in calls_by_node.items():
        owner_file = methods[mid]["file"]
        resolved: list[str] = []
        for name in calls:
            candidates = by_name.get(name, [])
            if not candidates:
                continue
            same_file = [c for c in candidates if methods[c]["file"] == owner_file]
            target = same_file[0] if len(same_file) == 1 else (candidates[0] if len(candidates) == 1 else "")
            if target and target != mid:
                resolved.append(target)
        methods[mid]["resolved"] = sorted(set(resolved))
        methods[mid]["runtimeResolved"] = []

    direct_ids = {mid for mid, m in methods.items() if m["name"] in test_refs}
    covered = set(direct_ids)
    frontier = list(direct_ids)
    for _ in range(3):
        nxt: list[str] = []
        for mid in frontier:
            for target in methods[mid].get("resolved", []):
                if target in methods and target not in covered:
                    covered.add(target)
                    nxt.append(target)
        frontier = nxt
    for mid, method in methods.items():
        method["directTest"] = mid in direct_ids
        method["covered"] = mid in covered
        method["runtimeOnly"] = False

    return {
        "language": "python",
        "methods": methods,
        "stats": {
            "classes": 0, "methods": len(methods),
            "edges": sum(len(m.get("resolved") or []) for m in methods.values()),
            "ambiguousCalls": 0, "testRefs": len(test_refs),
            "testMatchedMethods": sum(1 for m in methods.values() if m["covered"]),
            "directTestMethods": len(direct_ids),
            "truncated": False, "runtimeEdges": 0,
            "coverageNote": "静态估算（Python AST）：按名解析，动态调用需运行时补图",
        },
    }