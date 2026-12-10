"""「问代码」工具集（对照代码分析手册第 6 章）：AI 助手可调用的只读代码查询工具。

设计：
- 全部**只读**：查调用图、读源码片段、查接口与用例、查安全扫描结果；不修改仓库、不执行代码；
- 每个结论都带 **file:line**，供人工核对（手册强调「结论要有出处」）；
- 未指定仓库时默认取项目内第一个「已就绪」的后端仓库；找不到时明确报错；
- 注册进 agent_tools，AI 助手对话中由模型按需调用，工具调用轨迹随消息落库。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import agent_tools, callgraph, codeviews, repos as repos_service
from .logic import now_label
from .store import store
from .trace_models import TraceApi, TraceCodeArtifact

MAX_SNIPPET_LINES = 80
MAX_SEARCH_FILES = 20000


def _resolve_repo(pid: str, repo_id: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
    """返回 (仓库记录, 调用图)。默认第一个已就绪的后端仓库。

    R1 容错：repoId 猜错时不裸报 404，列出项目可用仓库引导重试；
    无可用仓库时如实说明并引导「仓库接入」。
    """
    if repo_id:
        repo = store.get(repos_service.COLLECTION, repo_id, pid)
        if not repo:
            available = [
                f"{r['id']}（{r.get('name')}，{r.get('role') or 'backend'}）"
                for r in repos_service.list_repos(pid)
            ]
            raise HTTPException(400, (
                f"仓库不存在: {repo_id}。当前项目可用仓库：{'、'.join(available) if available else '无'}。"
                "请使用上述可用仓库的 id 作为 repoId 重试；若用户关心有哪些仓库，请如实列出。"
                "不要连续用猜测的仓库名重试。"
            ))
        repo.setdefault("role", "backend")
        repo.setdefault("system", repo.get("name", ""))
    else:
        ready = [r for r in repos_service.list_repos(pid)
                 if r.get("status") == "已就绪" and (r.get("role") or "backend") != "frontend"]
        if not ready:
            raise HTTPException(400, "项目内没有已就绪的后端仓库：请先在「仓库接入」完成克隆。请如实告知用户当前项目下没有可用仓库。")
        repo = ready[0]
    graph = callgraph.get_graph(pid, repo["id"])
    if not graph:
        raise HTTPException(400, f"仓库「{repo.get('name')}」尚未生成调用图：请先在「调用链」页扫描")
    return repo, graph


def _read_lines(repo: dict[str, Any], rel: str, start: int, end: int) -> list[str]:
    root = Path(repo.get("path") or "")
    try:
        path = codeviews.safe_join(root, rel)
        text = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except HTTPException:
        return []
    start = max(1, start)
    end = min(len(text), max(start, end))
    return text[start - 1:end][:MAX_SNIPPET_LINES]


def _fan_in(graph: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for method in (graph.get("methods") or {}).values():
        for target in method.get("resolved", []):
            counts[target] = counts.get(target, 0) + 1
    return counts


# ---------------------------------------------------------------- 工具实现
def _search_symbol(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    keyword = str(args.get("keyword") or "").strip()
    if not keyword:
        raise HTTPException(400, "缺少 keyword")
    repo, graph = _resolve_repo(pid, str(args.get("repoId") or ""))
    limit = max(1, min(int(args.get("limit") or 20), 50))
    lower = keyword.lower()
    counts = _fan_in(graph)
    hits = [
        {"method": mid, "file": m.get("file", ""), "line": m.get("line", 0),
         "covered": bool(m.get("covered")), "fanIn": counts.get(mid, 0)}
        for mid, m in (graph.get("methods") or {}).items()
        if lower in mid.lower() or lower in m.get("file", "").lower()
    ]
    hits.sort(key=lambda h: (-h["fanIn"], h["method"]))
    return {"repo": repo.get("name"), "keyword": keyword, "total": len(hits), "items": hits[:limit]}


def _explain_method(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    method_id = str(args.get("methodId") or "").strip()
    if not method_id:
        raise HTTPException(400, "缺少 methodId")
    repo, graph = _resolve_repo(pid, str(args.get("repoId") or ""))
    view = callgraph.symbol_view(graph.get("methods") or {}, method_id)
    if not view:
        raise HTTPException(404, f"调用图中没有方法：{method_id}")
    snippet = _read_lines(repo, view["file"], view["line"], view.get("endLine") or view["line"] + 20)
    return {
        "repo": repo.get("name"), "method": method_id, "file": view["file"], "line": view["line"],
        "testStatus": view["testStatus"], "callers": view["callers"][:20],
        "callees": view["callees"][:20], "sameNameCount": view["sameNameCount"],
        "source": "\n".join(f"{view['line'] + i:>4}  {text}" for i, text in enumerate(snippet)),
        "note": "有直接测试/仅间接走到/无测试为静态估算；同一方法名可能有多处定义（见 sameNameCount）。",
    }


def _find_api(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    keyword = str(args.get("keyword") or "").strip().lower()
    db = None
    from .db import SessionLocal

    db = SessionLocal()
    try:
        rows = db.query(TraceApi).filter(TraceApi.project_id == pid,
                                         TraceApi.status == "active").all()
        artifacts = db.query(TraceCodeArtifact).filter(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active").all()
    finally:
        db.close()
    owner = {a.api_id: a.repo for a in artifacts if a.api_id}
    entry = {a.api_id: a.entry_point for a in artifacts if a.api_id}
    items = []
    for row in rows:
        if keyword and keyword not in row.path.lower() and keyword not in (row.summary or "").lower():
            continue
        items.append({"apiId": row.id, "method": row.method, "path": row.path,
                      "summary": row.summary, "service": row.service,
                      "repo": owner.get(row.id, ""), "entryPoint": entry.get(row.id, "")})
    limit = max(1, min(int(args.get("limit") or 20), 50))
    return {"keyword": keyword, "total": len(items), "items": items[:limit]}


def _list_untested(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    repo, graph = _resolve_repo(pid, str(args.get("repoId") or ""))
    limit = max(1, min(int(args.get("limit") or 20), 50))
    summary = callgraph.coverage_summary(graph.get("methods") or {})
    return {
        "repo": repo.get("name"),
        "coveredRatio": summary["coveredRatio"], "directRatio": summary["directRatio"],
        "untestedTotal": summary["untestedTotal"],
        "items": summary["untested"][:limit],
        "note": summary["note"],
    }


def _search_source(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    text = str(args.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "缺少 text")
    repo, _graph = _resolve_repo(pid, str(args.get("repoId") or ""))
    root = Path(repo.get("path") or "")
    limit = max(1, min(int(args.get("limit") or 20), 50))
    needle = text.lower()
    hits: list[dict[str, Any]] = []
    scanned = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in codeviews.SOURCE_EXTS:
            continue
        if any(part in codeviews.EXCLUDE_DIRS for part in path.parts):
            continue
        scanned += 1
        if scanned > MAX_SEARCH_FILES:
            break
        try:
            if path.stat().st_size > 1024 * 1024:
                continue
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for index, line in enumerate(lines, start=1):
            if needle in line.lower():
                hits.append({"file": path.relative_to(root).as_posix(), "line": index,
                             "snippet": line.strip()[:200]})
                if len(hits) >= limit:
                    return {"repo": repo.get("name"), "text": text, "items": hits, "truncated": True}
    return {"repo": repo.get("name"), "text": text, "items": hits, "truncated": False}


def _security_findings(pid: str, _operator: str, args: dict[str, Any]) -> dict[str, Any]:
    from . import security

    repo_id = str(args.get("repoId") or "")
    doc = security.latest(pid, repo_id)
    if not doc:
        raise HTTPException(404, "尚无安全扫描结果：请先执行安全扫描")
    limit = max(1, min(int(args.get("limit") or 10), 50))
    items = [
        {k: f.get(k) for k in ("ruleId", "title", "severity", "file", "line", "reachable", "testStatus")}
        for f in doc.get("findings", [])[:limit]
    ]
    return {"scanId": doc["id"], "scannedAt": doc["generatedAt"], "stats": doc["stats"],
            "items": items, "generatedAt": now_label()}


# ---------------------------------------------------------------- 注册
def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}


REPO_PARAM = {"type": "string", "description": "仓库 ID（可省略：默认项目内第一个已就绪的后端仓库；不确定有哪些仓库时请省略，不要猜测仓库名）"}

agent_tools.register(agent_tools.Tool(
    "search_symbol", "在代码图谱中按名称/文件搜索函数，返回文件:行号、是否被测试走到、被调用次数",
    _schema({"keyword": {"type": "string"}, "repoId": REPO_PARAM,
             "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, ["keyword"]),
    _search_symbol, tags=("代码",),
))
agent_tools.register(agent_tools.Tool(
    "explain_method", "查看某个函数的调用方/被调用方、测试情况与源码片段（带行号）",
    _schema({"methodId": {"type": "string", "description": "Class#method"}, "repoId": REPO_PARAM}, ["methodId"]),
    _explain_method, tags=("代码",),
))
agent_tools.register(agent_tools.Tool(
    "find_api", "按路径或摘要查找接口，返回处理入口、所属仓库与是否被测试走到",
    _schema({"keyword": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}),
    _find_api, tags=("代码",),
))
agent_tools.register(agent_tools.Tool(
    "list_untested_functions", "列出未被测试走到的函数（按被调用次数排序）与整体静态覆盖估算",
    _schema({"repoId": REPO_PARAM, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}),
    _list_untested, tags=("代码",),
))
agent_tools.register(agent_tools.Tool(
    "search_source", "在仓库源码中按文本检索，返回文件:行号与所在行（只读）",
    _schema({"text": {"type": "string"}, "repoId": REPO_PARAM,
             "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, ["text"]),
    _search_source, tags=("代码",),
))
agent_tools.register(agent_tools.Tool(
    "security_findings", "查看最近一次安全扫描的结果（最要紧的问题优先）",
    _schema({"repoId": {"type": "string", "description": "仓库 ID（可省略：取最近一次扫描）"},
             "limit": {"type": "integer", "minimum": 1, "maximum": 50}}),
    _security_findings, tags=("代码", "安全"),
))