"""文件视图（对照代码分析手册 3.1）。

- 文件视图：目录树 + 源码（只读）+ 结构（方法/测试标记）+ 依赖（依赖谁/被谁依赖/哪些测试引用）；
- 边界：只读仓库副本（防目录穿越）；非 Java 文件不做调用关系，仅可查看源码。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import callgraph, repos as repos_service
from .trace_models import TraceCodeArtifact

SOURCE_EXTS = {".java", ".kt", ".py", ".ts", ".tsx", ".js", ".jsx", ".vue"}
EXCLUDE_DIRS = {".git", "node_modules", "target", "build", "dist", "out", ".idea", ".next",
                "coverage", "venv", ".venv", "__pycache__"}
MAX_LINES = 4000
MAX_FILE_BYTES = 2 * 1024 * 1024


def repo_root_for(pid: str, repo_id: str) -> tuple[dict[str, Any], Path]:
    repo = repos_service.get_repo(pid, repo_id)
    if repo.get("status") != "已就绪":
        raise HTTPException(400, "该仓库未就绪：请先在「仓库接入」完成克隆")
    root = Path(repo.get("path") or "")
    if not root.is_dir():
        raise HTTPException(400, f"仓库目录不存在：{root}")
    return repo, root


def safe_join(root: Path, rel: str) -> Path:
    """只读定位：禁止跳出仓库目录。"""
    if not rel:
        raise HTTPException(400, "缺少文件路径")
    path = (root / rel).resolve()
    root_resolved = root.resolve()
    if path != root_resolved and root_resolved not in path.parents:
        raise HTTPException(400, "路径超出仓库范围")
    if not path.is_file():
        raise HTTPException(404, f"文件不存在：{rel}")
    return path


def _graph(pid: str, repo: dict[str, Any]) -> dict[str, Any]:
    doc = callgraph.get_graph(pid, repo["id"])
    return (doc or {}).get("methods") or {}


def file_tree(pid: str, repo_id: str) -> dict[str, Any]:
    repo, root = repo_root_for(pid, repo_id)
    methods = _graph(pid, repo)
    counts: dict[str, int] = {}
    for method in methods.values():
        counts[method["file"]] = counts.get(method["file"], 0) + 1
    files = []
    for path in root.rglob("*"):
        if not path.is_file() or any(part in EXCLUDE_DIRS for part in path.parts):
            continue
        if path.suffix.lower() not in SOURCE_EXTS:
            continue
        rel = path.relative_to(root).as_posix()
        files.append({
            "path": rel,
            "name": path.name,
            "dir": str(Path(rel).parent) if Path(rel).parent != Path(".") else "",
            "isTest": "/src/test/" in f"/{rel}" or rel.startswith("src/test"),
            "methods": counts.get(rel, 0),
        })
    files.sort(key=lambda f: f["path"])
    return {"repoId": repo["id"], "repoName": repo.get("name", ""), "files": files,
            "note": "计数为调用图识别到的方法数；非 Java 文件不做方法解析"}


def file_detail(pid: str, repo_id: str, rel: str) -> dict[str, Any]:
    repo, root = repo_root_for(pid, repo_id)
    path = safe_join(root, rel)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise HTTPException(400, "文件过大，无法在线查看（>2MB）")
    text = path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    truncated = len(lines) > MAX_LINES
    methods = _graph(pid, repo)

    file_methods = [
        {"id": mid, "line": m.get("line", 0), "endLine": m.get("endLine") or m.get("line", 0),
         "covered": bool(m.get("covered")), "directTest": bool(m.get("directTest"))}
        for mid, m in methods.items() if m.get("file") == rel
    ]
    file_methods.sort(key=lambda m: m["line"])

    depends_on: set[str] = set()
    depended_by: set[str] = set()
    ours = {m["id"] for m in file_methods}
    for mid, method in methods.items():
        targets = method.get("resolved", [])
        if mid in ours:
            depends_on.update(methods[t]["file"] for t in targets if t in methods and methods[t]["file"] != rel)
        if any(t in ours for t in targets) and method["file"] != rel:
            depended_by.add(method["file"])

    tests = _test_files_referencing(root, [m["id"].split("#", 1)[-1] for m in file_methods])
    return {
        "path": rel, "repoId": repo["id"], "repoName": repo.get("name", ""),
        "language": path.suffix.lstrip("."), "lineCount": len(lines),
        "lines": lines[:MAX_LINES], "truncated": truncated,
        "methods": file_methods,
        "dependsOn": sorted(depends_on), "dependedBy": sorted(depended_by), "tests": tests,
        "note": "非 Java 文件不解析调用关系" if path.suffix.lower() not in {".java", ".kt"} else "",
    }


def _test_files_referencing(root: Path, names: list[str]) -> list[str]:
    if not names:
        return []
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in names if n) + r")\s*\(")
    found: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in {".java", ".kt", ".py", ".ts", ".tsx", ".js", ".jsx"}:
            continue
        posix = path.as_posix()
        if "/src/test/" not in posix and "/test/" not in posix and "/tests/" not in posix:
            continue
        try:
            if pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
                found.append(path.relative_to(root).as_posix())
        except OSError:
            continue
    return sorted(found)[:20]


# ---------------------------------------------------------------- 星图 / 模块依赖（手册 3.6）
def _method_module(rel: str, depth: int) -> str:
    """文件 → 模块名：去掉 src/main/java 等前缀后按层截取。"""
    path = rel
    for prefix in ("src/main/java/", "src/test/java/", "src/main/", "src/test/", "src/"):
        if path.startswith(prefix):
            path = path[len(prefix):]
            break
    parts = [p for p in path.split("/") if p]
    if not parts:
        return "(root)"
    module_parts = parts[:depth] if len(parts) > depth else parts[:-1]
    return "/".join(module_parts) or "(root)"


def graph_view(pid: str, repo_id: str, limit: int = 600, db: Session | None = None) -> dict[str, Any]:
    """星图数据：函数级节点与调用边（超限时按入口/被调用次数裁剪）。"""
    repo, _root = repo_root_for(pid, repo_id)
    methods = _graph(pid, repo)
    if not methods:
        raise HTTPException(400, "该仓库尚未生成调用图：请先扫描")

    entries: set[str] = set()
    if db is not None:
        artifacts = db.scalars(select(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")).all()
        entries = {a.entry_point for a in artifacts if a.entry_point}

    reverse: dict[str, int] = {}
    for method in methods.values():
        for target in method.get("resolved", []):
            reverse[target] = reverse.get(target, 0) + 1

    ids = list(methods)
    truncated = len(ids) > limit
    if truncated:
        ranked = sorted(ids, key=lambda m: (m in entries, reverse.get(m, 0)), reverse=True)
        ids = ranked[:limit]
    keep = set(ids)
    nodes = [{
        "id": mid, "file": methods[mid].get("file", ""), "line": methods[mid].get("line", 0),
        "covered": bool(methods[mid].get("covered")), "directTest": bool(methods[mid].get("directTest")),
        "entry": mid in entries, "fanIn": reverse.get(mid, 0),
    } for mid in ids]
    edges = []
    for mid in ids:
        for target in methods[mid].get("resolved", []):
            if target in keep:
                edges.append({"source": mid, "target": target})
    return {
        "repoId": repo["id"], "repoName": repo.get("name", ""),
        "nodes": nodes, "edges": edges,
        "stats": {"nodes": len(nodes), "edges": len(edges), "entries": sum(1 for n in nodes if n["entry"]),
                  "totalNodes": len(methods), "truncated": truncated},
        "note": "节点=函数，边=调用；颜色按测试状态，可切换按目录。星图为二维力导向（平台不引入 3D 库）。",
    }


def _tarjan_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    index_counter = [0]
    stack: list[str] = []
    on_stack: set[str] = set()
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    result: list[list[str]] = []

    def strongconnect(node: str) -> None:
        index[node] = low[node] = index_counter[0]
        index_counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in graph.get(node, set()):
            if nxt not in index:
                strongconnect(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                item = stack.pop()
                on_stack.discard(item)
                component.append(item)
                if item == node:
                    break
            if len(component) > 1:
                result.append(sorted(component))

    for node in graph:
        if node not in index:
            strongconnect(node)
    return result


def module_deps(pid: str, repo_id: str, depth: int = 1) -> dict[str, Any]:
    """模块依赖：按目录层级聚合的依赖关系与循环依赖。"""
    repo, _root = repo_root_for(pid, repo_id)
    methods = _graph(pid, repo)
    if not methods:
        raise HTTPException(400, "该仓库尚未生成调用图：请先扫描")
    depth = max(1, min(depth, 4))

    modules: dict[str, dict[str, Any]] = {}
    for method in methods.values():
        module = _method_module(method.get("file", ""), depth)
        item = modules.setdefault(module, {"module": module, "methods": 0, "files": set()})
        item["methods"] += 1
        item["files"].add(method.get("file", ""))

    edges: dict[tuple[str, str], int] = {}
    for method in methods.values():
        src = _method_module(method.get("file", ""), depth)
        for target in method.get("resolved", []):
            dst_method = methods.get(target)
            if not dst_method:
                continue
            dst = _method_module(dst_method.get("file", ""), depth)
            if src != dst:
                edges[(src, dst)] = edges.get((src, dst), 0) + 1

    adjacency: dict[str, set[str]] = {m: set() for m in modules}
    for (src, dst) in edges:
        adjacency.setdefault(src, set()).add(dst)
    cycles = _tarjan_cycles(adjacency)

    return {
        "repoId": repo["id"], "repoName": repo.get("name", ""), "depth": depth,
        "modules": [{"module": m["module"], "methods": m["methods"], "files": len(m["files"])}
                    for m in sorted(modules.values(), key=lambda x: -x["methods"])],
        "edges": [{"from": src, "to": dst, "count": count}
                  for (src, dst), count in sorted(edges.items(), key=lambda kv: -kv[1])],
        "cycles": cycles,
        "note": "模块名为去掉 src/main/java 前缀后的目录；循环依赖建议一起回归（Tarjan 强连通分量）",
    }
