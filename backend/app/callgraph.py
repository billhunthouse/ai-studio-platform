"""Java 静态调用图（地基四 P1）：方法级节点、调用边、测试引用估算。

设计边界（与结论一起展示，避免误信）：
- **静态解析**：正则 + 括号配对，不启动 JVM、不执行仓库代码；
- **按名解析**：`x.foo()` 无法确定 x 的真实类型时，按「同类优先 → 全仓库唯一同名方法」回退，
  歧义时可能多连边或漏边；反射/查表调用不可见；
- **调用深度**：向外追溯最多 3 层，超出标注「浅层」；
- **测试覆盖是估算**：扫描 `src/test` 中对方法的引用（按名匹配），不代表真实执行覆盖；
  真实行覆盖率需要隔离执行环境，本期未启用。

产出按项目存一份文档（JSONB 集合 ``callgraph``），重扫覆盖。
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .logic import now_label
from .store import store

COLLECTION = "callgraph"
MAX_METHODS = 20000
MAX_DEPTH = 3
MAX_FILE_BYTES = 2 * 1024 * 1024
EXCLUDE_DIRS = {".git", "target", "build", "dist", "out", "node_modules", ".idea", "logs"}

MODIFIERS = r"(?:public|protected|private|static|final|abstract|synchronized|default|native)\s+"
# 只匹配「方法签名开头」；参数列表可能跨行且含注解括号，交由 _skip_params 处理
SIG_RE = re.compile(
    rf"^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:{MODIFIERS})*(?:<[^>]+>\s*)?([\w.$<>\[\],?\s]+?)\s+(\w+)\s*\(",
    re.M,
)
CLASS_RE = re.compile(r"\b(?:class|interface|enum)\s+(\w+)")
CALL_RE = re.compile(r"(?:(?P<recv>[A-Z]\w*)\.)?(?P<name>[a-zA-Z_]\w*)\s*\(")
VAR_CALL_RE = re.compile(r"(?P<recv>[a-z_][A-Za-z0-9_]*)\.(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\(")
FIELD_RE = re.compile(r"^\s*(?:(?:private|protected|public|static|final|transient|volatile)\s+)*([A-Z]\w*)\s+([a-z_]\w*)\s*(?:;|=)", re.M)
KEYWORDS = {"if", "for", "while", "switch", "catch", "return", "new", "super", "this", "else", "do", "try"}


def strip_noise(text: str) -> str:
    """去掉注释与字符串字面量（保留换行，行号不变），避免把注释里的调用当真。"""
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r'"(?:\\.|[^"\\])*"', '""', text)
    return text


def _class_name(text: str) -> str:
    match = CLASS_RE.search(text)
    return match.group(1) if match else ""


def _match_brace(text: str, start: int) -> int:
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return len(text) - 1


def _skip_paren(clean: str, open_at: int) -> int:
    depth = 0
    for index in range(open_at, len(clean)):
        char = clean[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _skip_throws(clean: str, after: int) -> int:
    """跳过空白与 throws 子句，返回方法体 `{` 的位置；不是方法体（`;` 或注解行）返回 -1。"""
    index = after
    length = len(clean)
    while index < length and clean[index] in " \t\r\n":
        index += 1
    if index < length and clean[index] == "{":
        return index
    if clean.startswith("throws", index):
        while index < length and clean[index] not in "{;":
            index += 1
        if index < length and clean[index] == "{":
            return index
    return -1


def parse_methods(text: str, rel_path: str) -> list[dict[str, Any]]:
    """解析一个 Java 文件的方法：id=Class#method，含行号、调用名与接收者。

    签名扫描支持多行参数、参数上的注解（如 @RequestParam(defaultValue="1")）与
    throws 子句；构造函数与抽象/接口方法（无方法体）不计入节点。
    """
    clean = strip_noise(text)
    klass = _class_name(clean)
    if not klass:
        return []
    line_starts = [0]
    for match in re.finditer("\n", clean):
        line_starts.append(match.end())

    def line_of(offset: int) -> int:
        low, high = 0, len(line_starts) - 1
        while low < high:
            mid = (low + high + 1) // 2
            if line_starts[mid] <= offset:
                low = mid
            else:
                high = mid - 1
        return low + 1

    methods: list[dict[str, Any]] = []
    for match in SIG_RE.finditer(clean):
        name = match.group(2)
        if name in KEYWORDS or name == klass:
            continue
        open_paren = match.end() - 1
        close_paren = _skip_paren(clean, open_paren)
        if close_paren < 0:
            continue
        open_brace = _skip_throws(clean, close_paren + 1)
        if open_brace < 0:
            continue
        close_brace = _match_brace(clean, open_brace)
        body = clean[open_brace : close_brace + 1]
        calls: list[dict[str, str]] = []
        seen_calls: set[tuple[str, str]] = set()
        for call in CALL_RE.finditer(body):
            callee = call.group("name")
            if callee in KEYWORDS:
                continue
            recv = call.group("recv") or ""
            seen_calls.add((recv, callee))
            calls.append({"name": callee, "recv": recv})
        # 变量接收者（productService.page(...)）：类型由类字段声明推断，
        # 只在 scan_repo 能解析字段类型时建立边，避免把所有小写接收者按名误连。
        for call in VAR_CALL_RE.finditer(body):
            callee = call.group("name")
            recv = call.group("recv")
            if callee in KEYWORDS or (recv, callee) in seen_calls or recv in {"this", "super"}:
                continue
            calls.append({"name": callee, "recv": recv, "var": True})
        methods.append({
            "id": f"{klass}#{name}",
            "klass": klass, "name": name, "file": rel_path,
            "line": line_of(match.start(2)),
            "endLine": line_of(close_brace),
            "calls": calls,
        })
    return methods


def _parse_methods(text: str, rel_path: str) -> list[dict[str, Any]]:
    """优先 tree-sitter AST（scanners/java_ast：精确方法边界、注释/字符串免疫）；
    依赖缺失或解析失败时回退正则实现。Python 文件使用 py_graph 的 AST 解析。"""
    if rel_path.endswith(".py"):
        return _parse_python_methods(text, rel_path)
    try:
        from scanners import java_ast
        parsed = java_ast.parse_methods(text, rel_path) if java_ast.available() else None
    except ImportError:
        parsed = None
    return parsed if parsed is not None else parse_methods(text, rel_path)


def _parse_python_methods(text: str, rel_path: str) -> list[dict[str, Any]]:
    """Python 文件方法边界（与 py_graph 的 文件::qualname 方法 ID 对齐）。"""
    import ast as _ast
    try:
        tree = _ast.parse(text)
    except SyntaxError:
        return []
    from . import py_graph
    result: list[dict[str, Any]] = []
    for item in py_graph._functions(tree, rel_path):
        item = {k: v for k, v in item.items() if k != "body"}
        item["line"] = int(item.get("line") or 0)
        item["endLine"] = int(item.get("endLine") or item.get("line") or 0)
        result.append(item)
    return result


def _java_files(root: Path, include_tests: bool) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*.java"):
        if any(part in EXCLUDE_DIRS for part in path.parts):
            continue
        is_test = "/src/test/" in str(path).replace("\\", "/")
        if is_test != include_tests:
            continue
        files.append(path)
    return files


def scan_repo(root: Path) -> dict[str, Any]:
    """解析整个仓库：方法节点、调用边、测试引用集合（估算依据）。"""
    methods: dict[str, dict[str, Any]] = {}
    truncated = False
    for path in _java_files(root, include_tests=False):
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            parsed = _parse_methods(path.read_text(encoding="utf-8", errors="ignore"),
                                    path.relative_to(root).as_posix())
        except OSError:
            continue
        try:
            clean_text = strip_noise(path.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            clean_text = ""
        field_types: dict[str, str] = {}
        for fm in FIELD_RE.finditer(clean_text):
            field_types.setdefault(fm.group(2), fm.group(1).split("<", 1)[0])
        for method in parsed:
            method["_fieldTypes"] = field_types
            # 同名重载合并为一个节点（按名解析的必然取舍），调用取并集
            if method["id"] in methods:
                methods[method["id"]]["calls"].extend(method["calls"])
            else:
                methods[method["id"]] = method
            if len(methods) >= MAX_METHODS:
                truncated = True
                break
        if truncated:
            break

    by_name: dict[str, list[str]] = defaultdict(list)
    for method_id, method in methods.items():
        by_name[method["name"]].append(method_id)

    # 解析调用边：同类优先 → 全仓库唯一同名方法；歧义记 ambiguous
    edges = 0
    ambiguous = 0
    for method in methods.values():
        resolved: list[str] = []
        field_types = method.get("_fieldTypes") or {}
        for call in method["calls"]:
            recv = call["recv"]
            same = f"{method['klass']}#{call['name']}"
            target = ""
            if call.get("var"):
                recv_type = field_types.get(recv, "")
                candidate = f"{recv_type}#{call['name']}" if recv_type else ""
                if candidate in methods:
                    target = candidate
            elif recv and f"{recv}#{call['name']}" in methods:
                target = f"{recv}#{call['name']}"
            elif not recv and same in methods:
                target = same
            else:
                candidates = by_name.get(call["name"], [])
                if len(candidates) == 1:
                    target = candidates[0]
                elif candidates:
                    target = ""
                    ambiguous += 1
                else:
                    target = ""
            if target and target != method["id"]:
                resolved.append(target)
                edges += 1
        method["resolved"] = sorted(set(resolved))
        method.pop("_fieldTypes", None)

    # 测试引用（静态估算）：src/test 里出现过的方法名/接收者方法
    test_refs: set[str] = set()
    direct_refs: set[str] = set()
    test_edges = 0
    for path in _java_files(root, include_tests=True):
        try:
            text = strip_noise(path.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
        for call in CALL_RE.finditer(text):
            name = call.group("name")
            if name in KEYWORDS:
                continue
            test_refs.add(name)
            recv = call.group("recv")
            if recv and f"{recv}#{name}" in methods:
                test_refs.add(f"{recv}#{name}")
                direct_refs.add(f"{recv}#{name}")
                test_edges += 1
    # 直接测试：测试代码按名引用了该方法（类型.方法 精确或唯一同名）
    direct_ids = {
        method_id for method_id, method in methods.items()
        if method_id in direct_refs or method["name"] in test_refs
    }
    # 覆盖：从被直接测试的方法出发，沿调用关系最多走 3 层（与手册口径一致）
    covered_ids = set(direct_ids)
    frontier = list(direct_ids)
    for _ in range(3):
        nxt: list[str] = []
        for method_id in frontier:
            for target in methods[method_id].get("resolved", []):
                if target in methods and target not in covered_ids:
                    covered_ids.add(target)
                    nxt.append(target)
        frontier = nxt
    for method_id, method in methods.items():
        method["directTest"] = method_id in direct_ids
        method["covered"] = method_id in covered_ids

    return {
        "methods": methods,
        "stats": {
            "classes": len({m["klass"] for m in methods.values()}),
            "methods": len(methods),
            "edges": edges,
            "ambiguousCalls": ambiguous,
            "testRefs": len(test_refs),
            "testMatchedMethods": sum(1 for m in methods.values() if m["covered"]),
            "directTestMethods": sum(1 for m in methods.values() if m.get("directTest")),
            "truncated": truncated,
            "coverageNote": "静态估算：按 src/test 对方法名的引用推断，不执行代码",
        },
    }


# ---------------------------------------------------------------- 图查询
def reverse_index(methods: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    return _reverse(methods)


def chain(methods: dict[str, dict[str, Any]], entry_id: str, depth: int = MAX_DEPTH) -> dict[str, Any]:
    """从入口向外展开调用链（BFS，按层），每个节点带测试估算标记。"""
    if entry_id not in methods:
        return {"entry": entry_id, "nodes": [], "truncated": False}
    seen = {entry_id}
    levels: list[list[dict[str, Any]]] = []
    frontier = [entry_id]
    truncated = False
    for level in range(depth + 1):
        if not frontier:
            break
        nodes = []
        next_frontier: list[str] = []
        for method_id in frontier:
            method = methods[method_id]
            nodes.append({
                "id": method_id, "klass": method.get("klass", ""), "name": method["name"],
                "file": method["file"], "line": method["line"],
                "covered": bool(method.get("covered")), "level": level,
                "callees": method.get("resolved", []),
                "runtimeCallees": method.get("runtimeResolved") or [],
                "allCallees": all_targets(method),
                "runtimeOnly": bool(method.get("runtimeOnly")),
            })
            if level < depth:
                for target in all_targets(method):
                    if target not in seen and target in methods:
                        seen.add(target)
                        next_frontier.append(target)
            elif any(t not in seen for t in all_targets(method)):
                truncated = True
        levels.append(nodes)
        frontier = next_frontier
    flat = [node for level in levels for node in level]
    covered = sum(1 for node in flat if node["covered"])
    return {
        "entry": entry_id, "levels": levels, "nodes": flat,
        "truncated": truncated,
        "coverage": {"covered": covered, "total": len(flat),
                     "ratio": round(covered / len(flat), 4) if flat else 0.0},
    }


FIXPOINT_MAX_DEPTH = 12
FIXPOINT_MAX_VISITED = 2000


def ancestors_fixpoint(
    methods: dict[str, dict[str, Any]], changed_ids: list[str], *,
    max_depth: int = FIXPOINT_MAX_DEPTH, max_visited: int = FIXPOINT_MAX_VISITED,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """不动点反向游走（P1 升级，替代固定 3 层）：

    沿调用方一直走到收敛——入口方法（Controller）之上通常没有调用方，
    游走自然终止；max_depth / max_visited 是大图与环上的安全上限。
    返回 ({method_id: {minDepth, path}}, truncated)：
    BFS 逐层展开保证 minDepth 最短；visited 去重保证每节点只展开一次。"""
    reverse = reverse_index(methods)
    result: dict[str, dict[str, Any]] = {}
    queue: list[tuple[str, int, list[str]]] = [
        (s, 0, [s]) for s in changed_ids if s in methods]
    visited = set(changed_ids)
    truncated = False
    while queue:
        if len(visited) >= max_visited:
            truncated = True
            break
        current, level, path = queue.pop(0)
        if level >= max_depth:
            if reverse.get(current):  # 还有未展开的调用方才算截断
                truncated = True
            continue
        for caller in reverse.get(current, []):
            if caller in path:
                continue
            new_path = [caller, *path]
            if caller not in result or level + 1 < result[caller]["minDepth"]:
                result[caller] = {"minDepth": level + 1, "path": new_path}
            if caller not in visited:
                visited.add(caller)
                queue.append((caller, level + 1, new_path))
    return result, truncated


def ancestors(methods: dict[str, dict[str, Any]], changed_ids: list[str],
              depth: int = MAX_DEPTH) -> dict[str, dict[str, Any]]:
    """从变更方法反向追溯调用方（最多 depth 层），返回 {method_id: {minDepth, path}}。"""
    reverse = reverse_index(methods)
    result: dict[str, dict[str, Any]] = {}
    for start in changed_ids:
        if start not in methods:
            continue
        queue = [(start, 0, [start])]
        while queue:
            current, level, path = queue.pop(0)
            if level >= depth:
                continue
            for caller in reverse.get(current, []):
                if caller in path:
                    continue
                new_path = [caller, *path]
                if caller not in result or level + 1 < result[caller]["minDepth"]:
                    result[caller] = {"minDepth": level + 1, "path": new_path}
                queue.append((caller, level + 1, new_path))
    return result


# ---------------------------------------------------------------- 存储
RUNS = "callgraph_runs"


def save_graph(pid: str, repo: str, graph: dict[str, Any], *,
               repo_id: str = "", repo_name: str = "") -> dict[str, Any]:
    doc = {
        "id": f"cg-{pid}-{repo_id}" if repo_id else f"cg-{pid}",
        "projectId": pid, "repo": repo, "repoId": repo_id, "repoName": repo_name,
        "language": graph.get("language") or "java",
        "generatedAt": now_label(), "methods": graph["methods"], "stats": graph["stats"],
    }
    store.put(COLLECTION, doc["id"], doc)
    # 扫描历史（索引页）：保留最近 50 次
    runs = store.all(RUNS, pid)
    store.put(RUNS, f"run-{pid}-{len(runs) + 1}", {
        "id": f"run-{pid}-{len(runs) + 1}", "projectId": pid,
        "repoId": repo_id, "repoName": repo_name or repo,
        "at": doc["generatedAt"], "stats": graph["stats"],
    })
    if len(runs) > 50:
        for old in runs[: len(runs) - 50]:
            store.delete(RUNS, old["id"])
    return doc


def list_runs(pid: str) -> list[dict[str, Any]]:
    return list(reversed(store.all(RUNS, pid)))


def get_graph(pid: str, repo_id: str = "") -> dict[str, Any] | None:
    doc = store.get(COLLECTION, f"cg-{pid}-{repo_id}" if repo_id else f"cg-{pid}", pid)
    return doc or None


def list_graphs(pid: str) -> list[dict[str, Any]]:
    """项目下所有仓库的调用图（不含 methods，避免响应过大）。"""
    prefix = f"cg-{pid}"
    items = [
        {k: v for k, v in doc.items() if k != "methods"}
        for doc in store.all(COLLECTION, pid)
        if str(doc.get("id", "")).startswith(prefix)
    ]
    return sorted(items, key=lambda d: d.get("generatedAt", ""))


def graph_for_entry(pid: str, entry_point: str, repo_label: str = "") -> dict[str, Any] | None:
    """按接口入口找调用图：优先仓库匹配，其次全局搜索。"""
    docs = [
        doc for doc in store.all(COLLECTION, pid)
        if str(doc.get("id", "")).startswith(f"cg-{pid}")
    ]
    if repo_label:
        for doc in docs:
            if repo_label in (doc.get("repoName"), doc.get("repoId")) or str(doc.get("repo", "")).endswith(repo_label):
                if entry_point in (doc.get("methods") or {}):
                    return doc
    for doc in docs:
        if entry_point in (doc.get("methods") or {}):
            return doc
    return None


def require_graph(pid: str, repo_id: str = "") -> dict[str, Any]:
    doc = get_graph(pid, repo_id)
    if not doc:
        raise HTTPException(404, "尚未生成调用图：请先在「调用链」页执行扫描")
    return doc

# ---------------------------------------------------------------- 方法级 diff（仅 git 模式）
def _git(*args: str, timeout: int = 60) -> str:
    import subprocess

    proc = subprocess.run(["git", *args], capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip()[:300] or "git 执行失败")
    return proc.stdout


def _hunks(repo: Path, base_ref: str, head_ref: str) -> dict[str, dict[str, set[int]]]:
    """git diff -U0 → {文件: {"new": 变更新行, "old": 删除的旧行}}。"""
    span = f"{base_ref}..{head_ref}" if head_ref else base_ref
    out = _git("-C", str(repo), "diff", "-U0", "--no-color", "--no-ext-diff", span)
    result: dict[str, dict[str, set[int]]] = {}
    current = ""
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:].strip()
            result.setdefault(current, {"new": set(), "old": set()})
        elif line.startswith("@@") and current:
            match = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if not match:
                continue
            old_start, old_len = int(match.group(1)), int(match.group(2) or 1)
            new_start, new_len = int(match.group(3)), int(match.group(4) or 1)
            result[current]["new"].update(range(new_start, new_start + max(new_len, 0)))
            result[current]["old"].update(range(old_start, old_start + max(old_len, 0)))
    return result


def _methods_at(lines: set[int], methods: dict[str, dict[str, Any]]) -> list[str]:
    hits = []
    for method_id, method in methods.items():
        start, end = method.get("line", 0), method.get("endLine", 0) or method.get("line", 0)
        if any(start <= line <= end for line in lines):
            hits.append(method_id)
    return hits


def changed_methods(repo: Path, base_ref: str, head_ref: str) -> dict[str, Any]:
    """git 模式下把变更行映射到方法（新版本=修改，旧版本=删除）。"""
    hunks = _hunks(repo, base_ref, head_ref)
    current: dict[str, dict[str, Any]] = {}
    old: dict[str, dict[str, Any]] = {}
    for path, lines in hunks.items():
        disk = repo / path
        if disk.is_file():
            current[path] = _parse_methods(disk.read_text(encoding="utf-8", errors="ignore"), path)
        if lines["old"]:
            try:
                text = _git("-C", str(repo), "show", f"{base_ref}:{path}")
                old[path] = _parse_methods(text, path)
            except RuntimeError:
                old[path] = []

    changes: dict[str, dict[str, Any]] = {}
    for path, lines in hunks.items():
        for method_id in _methods_at(lines["new"], {m["id"]: m for m in current.get(path, [])}):
            changes.setdefault(method_id, {"id": method_id, "file": path, "change": "modified"})
        for method_id in _methods_at(lines["old"], {m["id"]: m for m in old.get(path, [])}):
            changes.setdefault(method_id, {"id": method_id, "file": path, "change": "deleted"})
    return {"files": sorted(hunks), "methods": sorted(changes.values(), key=lambda m: m["id"])}


# ---------------------------------------------------------------- 任务执行器
# 扫描时要排除的目录：测试临时产物、依赖、构建输出。
# 不排除会被里面的 java 夹具文件带偏语言判定（实测 .pytest_appfinal 里有 235 个 .java）。
_SCAN_EXCLUDE_DIRS = {
    ".pytest_appfinal", ".pytest_tmp", ".pytest_final", ".pytest_final2", ".pytest_final3",
    ".pytest_fix1", ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", "target", ".next", ".cache", "coverage", ".mypy_cache",
    ".ruff_cache", ".idea", ".vscode", "site-packages",
}


def _iter_sources(root, pattern: str):
    """遍历源码文件，跳过排除目录。"""
    for path in root.rglob(pattern):
        if any(part in _SCAN_EXCLUDE_DIRS for part in path.parts):
            continue
        yield path


def _count_sources(root) -> dict[str, int]:
    return {
        "java": sum(1 for _ in _iter_sources(root, "*.java")),
        "python": sum(1 for _ in _iter_sources(root, "*.py")),
    }


def _scan_language(root) -> tuple[dict[str, Any], str]:
    """按主源码量选择解析器。

    旧逻辑「有 java 就用 java」在 monorepo / 带测试夹具的仓库上会误判：
    仓库主体是 Python（513 个 .py），但测试临时目录里有 235 个 .java，
    结果整仓被当 Java 解析，只出 19 个方法。

    新逻辑：统计两边源码量（排除临时/依赖目录），取多的那个；
    相等或都为 0 时保持原行为（优先 java）以兼容既有项目。
    """
    from . import py_graph

    counts = _count_sources(root)
    java_n, py_n = counts["java"], counts["python"]

    if py_n > java_n:
        return py_graph.scan_repo(root), "python"
    if java_n > 0:
        return scan_repo(root), "java"
    if py_n > 0:
        return py_graph.scan_repo(root), "python"
    return scan_repo(root), "java"


def scan_executor(task: dict, report) -> str:
    from . import impact as impact_service
    from . import linkage, repos as repos_service, task_runner  # noqa: F401
    from .db import SessionLocal

    pid = task["projectId"]
    payload = task.get("payload") or {}
    summaries: list[str] = []

    def rebuild_linkage() -> dict[str, Any]:
        with SessionLocal() as db:
            return linkage.build(pid, repos_service.list_repos(pid), db)

    if payload.get("repoId"):
        repo = repos_service.get_repo(pid, str(payload["repoId"]))
        root = impact_service.validate_repo(repo["path"])
        if repo.get("status") != "已就绪":
            raise RuntimeError("仓库未就绪：请先在「仓库接入」完成克隆")
        if repo.get("role") == "frontend":
            report(40, f"前端工程不做调用图，扫描接口引用：{root}")
            summaries.append(f"{repo['name']}（前端）：仅参与联动匹配")
        else:
            report(15, f"解析源码：{repo['name']} → {root}")
            graph, language = _scan_language(root)
            graph["language"] = language
            save_graph(pid, str(root), graph, repo_id=repo["id"], repo_name=repo["name"])
            stats = graph["stats"]
            summaries.append(f"{repo['name']}（{language}）：方法 {stats['methods']} / 调用边 {stats['edges']}")
        report(80, "重建跨仓库联动关系")
        link_doc = rebuild_linkage()
        return "；".join(summaries) + f"；联动 {link_doc['stats']['links']} 条（后端 {link_doc['stats']['backendLinks']} / 前端 {link_doc['stats']['frontendLinks']}）"

    if payload.get("all"):
        ready = [r for r in repos_service.list_repos(pid) if r.get("status") == "已就绪"]
        if not ready:
            raise RuntimeError("没有已就绪的仓库：请先在「仓库接入」完成克隆")
        for index, repo in enumerate(ready, start=1):
            report(10 + int(70 * index / len(ready)), f"扫描 {index}/{len(ready)}：{repo['name']}")
            try:
                root = impact_service.validate_repo(repo["path"])
            except Exception as exc:  # noqa: BLE001 —— 单个仓库目录缺失不应拖垮整批
                summaries.append(f"{repo['name']} 跳过：{exc}")
                continue
            if repo.get("role") == "frontend":
                summaries.append(f"{repo['name']}（前端）")
                continue
            try:
                graph, language = _scan_language(root)
                graph["language"] = language
            except Exception as exc:  # noqa: BLE001
                summaries.append(f"{repo['name']} 失败：{exc}")
                continue
            save_graph(pid, str(root), graph, repo_id=repo["id"], repo_name=repo["name"])
            summaries.append(f"{repo['name']}（{language}）：方法 {graph['stats']['methods']} / 边 {graph['stats']['edges']}")
        link_doc = rebuild_linkage()
        return "；".join(summaries) + f"；联动 {link_doc['stats']['links']} 条"

    # 兼容：直接扫描一个目录（不绑定仓库记录），联动仍按已登记仓库重建
    repo_path = impact_service.validate_repo(str(payload.get("repo")))
    report(15, f"解析源码：{repo_path}")
    graph, language = _scan_language(repo_path)
    graph["language"] = language
    save_graph(pid, str(repo_path), graph)
    stats = graph["stats"]
    link_doc = rebuild_linkage()
    return (f"方法 {stats['methods']} 个 / 调用边 {stats['edges']} 条 / "
            f"测试引用命中 {stats['testMatchedMethods']} 个（静态估算）；"
            f"联动 {link_doc['stats']['links']} 条")


from . import task_runner as _task_runner  # noqa: E402

_task_runner.register("callgraph_scan", scan_executor)



# ---------------------------------------------------------------- 查询：符号 / 调用关系 / 路径 / 覆盖
def all_targets(method: dict[str, Any]) -> list[str]:
    """静态调用 + 运行时发现的调用（去重，静态优先）。"""
    static = list(method.get("resolved") or [])
    runtime = [t for t in (method.get("runtimeResolved") or []) if t not in static]
    return static + runtime


def _reverse(methods: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    reverse: dict[str, list[str]] = defaultdict(list)
    for method_id, method in methods.items():
        for target in all_targets(method):
            reverse[target].append(method_id)
    return reverse


def fan_in(methods: dict[str, dict[str, Any]]) -> dict[str, int]:
    reverse = _reverse(methods)
    return {method_id: len(reverse.get(method_id, [])) for method_id in methods}


def symbol_view(methods: dict[str, dict[str, Any]], method_id: str) -> dict[str, Any] | None:
    """符号详情：自身信息 + 直接调用方/被调方 + 测试标记 + 同名定义提示。"""
    method = methods.get(method_id)
    if not method:
        return None
    reverse = _reverse(methods)
    same_name = sorted(m for m in methods if methods[m]["name"] == method["name"] and m != method_id)
    runtime_reverse: dict[str, list[str]] = defaultdict(list)
    for mid, item in methods.items():
        for target in item.get("runtimeResolved") or []:
            runtime_reverse[target].append(mid)
    return {
        **method,
        "callers": sorted(reverse.get(method_id, [])),
        "callees": sorted(method.get("resolved", [])),
        "runtimeCallees": sorted(method.get("runtimeResolved") or []),
        "runtimeCallers": sorted(runtime_reverse.get(method_id, [])),
        "runtimeOnly": bool(method.get("runtimeOnly")),
        "fanIn": len(reverse.get(method_id, [])),
        "testStatus": "direct" if method.get("directTest") else ("indirect" if method.get("covered") else "none"),
        "sameNameDefs": same_name[:10],
        "sameNameCount": len(same_name),
    }


def calls_view(methods: dict[str, dict[str, Any]], method_id: str,
               up: int = 2, down: int = 2, include_tests: bool = False) -> dict[str, Any] | None:
    """调用关系：以函数为中心向上（谁调我）/向下（我调谁）展开。"""
    if method_id not in methods:
        return None
    reverse = _reverse(methods)

    def is_test(method: dict[str, Any]) -> bool:
        return "/src/test/" in method.get("file", "") or method.get("file", "").startswith("src/test")

    levels_up: list[list[str]] = []
    seen = {method_id}
    frontier = [method_id]
    for _ in range(up):
        nxt: list[str] = []
        for current in frontier:
            for caller in sorted(reverse.get(current, [])):
                if caller in seen:
                    continue
                if not include_tests and is_test(methods[caller]):
                    continue
                seen.add(caller)
                nxt.append(caller)
        if not nxt:
            break
        levels_up.append(nxt)
        frontier = nxt

    levels_down: list[list[str]] = []
    seen = {method_id}
    frontier = [method_id]
    for _ in range(down):
        nxt = []
        for current in frontier:
            for callee in all_targets(methods[current]):
                if callee in seen or callee not in methods:
                    continue
                if not include_tests and is_test(methods[callee]):
                    continue
                seen.add(callee)
                nxt.append(callee)
        if not nxt:
            break
        levels_down.append(nxt)
        frontier = nxt

    def brief(mid: str) -> dict[str, Any]:
        m = methods[mid]
        return {"id": mid, "file": m.get("file", ""), "line": m.get("line", 0),
                "covered": bool(m.get("covered")), "directTest": bool(m.get("directTest"))}

    return {
        "root": brief(method_id),
        "up": [[brief(m) for m in level] for level in levels_up],
        "down": [[brief(m) for m in level] for level in levels_down],
    }


def call_path(methods: dict[str, dict[str, Any]], start: str, goal: str,
              max_depth: int = 8) -> list[str] | None:
    """两点之间的最短调用路径（向下方向）；不可达返回 None。"""
    if start not in methods or goal not in methods:
        return None
    from collections import deque

    queue = deque([(start, [start])])
    visited = {start}
    while queue:
        current, path = queue.popleft()
        if current == goal:
            return path
        if len(path) > max_depth:
            continue
        for target in all_targets(methods[current]):
            if target not in visited and target in methods:
                visited.add(target)
                queue.append((target, [*path, target]))
    return None


def coverage_summary(methods: dict[str, dict[str, Any]], entries: dict[str, str] | None = None,
                     top: int = 20) -> dict[str, Any]:
    """静态覆盖估算：整体比例、未测试函数（按 fan-in 排序）、按文件汇总、入口覆盖。

    entries: entry_point → api label（用于统计「有测试的接口」）。
    """
    fi = fan_in(methods)
    total = len(methods)
    covered = sum(1 for m in methods.values() if m.get("covered"))
    direct = sum(1 for m in methods.values() if m.get("directTest"))
    untested = [
        {"id": mid, "file": m.get("file", ""), "line": m.get("line", 0), "fanIn": fi.get(mid, 0)}
        for mid, m in methods.items() if not m.get("covered")
    ]
    untested.sort(key=lambda x: (-x["fanIn"], x["id"]))
    files: dict[str, dict[str, int]] = {}
    for m in methods.values():
        item = files.setdefault(m.get("file", ""), {"total": 0, "covered": 0})
        item["total"] += 1
        item["covered"] += 1 if m.get("covered") else 0
    file_rows = [
        {"file": f, **v, "ratio": round(v["covered"] / v["total"], 4) if v["total"] else 0.0}
        for f, v in files.items()
    ]
    file_rows.sort(key=lambda r: r["ratio"])
    entries_total = len(entries or {})
    entries_covered = sum(1 for entry in (entries or {}).values()
                          if methods.get(entry, {}).get("covered"))
    return {
        "methods": total,
        "covered": covered,
        "coveredRatio": round(covered / total, 4) if total else 0.0,
        "directTest": direct,
        "directRatio": round(direct / total, 4) if total else 0.0,
        "apis": entries_total,
        "apisCovered": entries_covered,
        "apisRatio": round(entries_covered / entries_total, 4) if entries_total else 0.0,
        "untested": untested[:top],
        "untestedTotal": len(untested),
        "files": file_rows,
        "note": "静态估算：测试代码对方法的引用（含三层调用），不执行代码；与真实行覆盖率不可直接比较",
    }


# ---------------------------------------------------------------- 运行时调用补图（手册 4.2）
def merge_runtime(pid: str, repo_id: str, edges: list[dict[str, Any]]) -> dict[str, Any]:
    """把 pytest 运行期记录的真实调用合并进调用图。

    - 跳过测试文件参与的边（测试不进入图）；
    - 运行时才发现、静态图里没有的函数/边：节点标 `runtimeOnly`，调用方的 `runtimeResolved` 记录；
    - 合并后 `resolved` 同步追加，保证调用链/影响分析的遍历自动利用运行时发现。
    """
    from .py_graph import _is_test_path

    doc = get_graph(pid, repo_id)
    if not doc:
        raise RuntimeError("该仓库尚未生成调用图：请先在「调用链」页扫描")
    methods: dict[str, dict[str, Any]] = doc.setdefault("methods", {})
    by_file_name: dict[tuple[str, str], str] = {(m.get("file"), m.get("name")): mid for mid, m in methods.items()}

    added_edges = 0
    runtime_only_nodes = 0

    def ensure(rel: str, func: str, line: int) -> str | None:
        nonlocal runtime_only_nodes
        if not rel or _is_test_path(rel):
            return None
        # 只接受仓库内的源码文件与真实函数名（排除 <frozen ...>、<module> 等虚拟帧）
        if not rel.endswith((".py", ".java", ".kt")) or "<" in rel or not func or func.startswith("<"):
            return None
        found = by_file_name.get((rel, func))
        if found:
            return found
        node_id = f"{rel}::{func}"
        if node_id in methods:
            return node_id
        methods[node_id] = {
            "id": node_id, "name": func, "qualname": func, "file": rel, "line": line,
            "endLine": line, "resolved": [], "runtimeResolved": [],
            "covered": False, "directTest": False, "runtimeOnly": True, "klass": "",
        }
        by_file_name[(rel, func)] = node_id
        runtime_only_nodes += 1
        return node_id

    for edge in edges:
        caller = ensure(str(edge.get("callerFile") or ""), str(edge.get("callerFunc") or ""),
                        int(edge.get("callerLine") or 0))
        callee = ensure(str(edge.get("calleeFile") or ""), str(edge.get("calleeFunc") or ""),
                        int(edge.get("calleeLine") or 0))
        if not caller or not callee or caller == callee:
            continue
        node = methods[caller]
        runtime_list = node.setdefault("runtimeResolved", [])
        if callee not in runtime_list:
            runtime_list.append(callee)
        if callee not in (node.get("resolved") or []):
            added_edges += 1
        # 运行时确实执行过 = 被测试走到（手册口径：实测优先于静态估算）
        node["covered"] = True
        methods[callee]["covered"] = True

    stats = doc.setdefault("stats", {})
    stats["runtimeEdges"] = int(stats.get("runtimeEdges") or 0) + added_edges
    stats["edges"] = len({(mid, target) for mid, m in methods.items() for target in all_targets(m)})
    store.put(COLLECTION, doc["id"], doc)
    return {"addedEdges": added_edges, "runtimeOnlyNodes": runtime_only_nodes,
            "observedEdges": len(edges)}
