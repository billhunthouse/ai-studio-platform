"""缺陷单上下文采集（B3）：git 分支/提交/作者 + 失败方法的代码片段。

来源优先级：
- 仓库：项目的 backend 已就绪仓库（repos 台账）→ 项目绑定 repoPath；
- 代码片段：调用图里方法的行号（callgraph）→ 读文件该行前后 N 行；
  调用图缺失时回退到 trace_code_artifacts 的 file_path 前 40 行。
全部只读；任何失败返回空值，不影响提单主流程。
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from .store import store


def _git(repo: Path, *args: str) -> str:
    try:
        proc = subprocess.run(["git", "-C", str(repo), *args],
                              capture_output=True, text=True, timeout=5)
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        return ""


def repo_of(pid: str, need_git: bool = False) -> Path | None:
    """项目用于提单上下文的仓库：优先 backend 角色；need_git 时只返回含 .git 的仓库。"""
    repos = [r for r in store.all("repos", pid) if r.get("status") == "已就绪" and r.get("path")]
    repos.sort(key=lambda r: 0 if r.get("role") == "backend" else 1)
    for r in repos:
        path = Path(r["path"])
        if path.is_dir() and (not need_git or (path / ".git").exists()):
            return path
    return None


def git_info(pid: str) -> dict[str, str]:
    """{branch, commit, author, subject, committedAt}；非 git 仓库返回空字段。"""
    repo = repo_of(pid, need_git=True)
    if not repo:
        return {}
    raw = _git(repo, "log", "-1", "--format=%H%n%h%n%an%n%s%n%ad", "--date=iso")
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if not raw:
        return {"branch": branch} if branch else {}
    lines = raw.splitlines()
    return {
        "branch": branch,
        "commit": lines[0] if len(lines) > 0 else "",
        "shortCommit": lines[1] if len(lines) > 1 else "",
        "author": lines[2] if len(lines) > 2 else "",
        "subject": lines[3] if len(lines) > 3 else "",
        "committedAt": lines[4] if len(lines) > 4 else "",
    }


def code_snippet(pid: str, method_id: str, context: int = 20) -> dict[str, Any]:
    """失败方法所在文件片段：{file, startLine, endLine, snippet}。"""
    if not method_id:
        return {}
    from . import callgraph
    from .db import SessionLocal
    from .trace_models import TraceCodeArtifact
    from sqlalchemy import select

    repo = repo_of(pid)
    if not repo:
        return {}
    file_rel, line = "", 0
    # 1) 调用图里有方法行号（最准）
    graph = callgraph.get_graph(pid) or {}
    method = (graph.get("methods") or {}).get(method_id) or {}
    file_rel, line = method.get("file", ""), int(method.get("line") or 0)
    # 2) 回退：代码产物表
    if not file_rel:
        with SessionLocal() as db:
            art = db.scalar(select(TraceCodeArtifact).where(
                TraceCodeArtifact.project_id == pid,
                TraceCodeArtifact.entry_point == method_id,
                TraceCodeArtifact.status == "active"))
            if art:
                file_rel = art.file_path or ""
    if not file_rel:
        return {}
    path = (repo / file_rel) if not Path(file_rel).is_absolute() else Path(file_rel)
    if not path.is_file():
        # 多仓库时按后缀匹配
        hits = list(repo.rglob(Path(file_rel).name))
        if not hits:
            return {}
        path = hits[0]
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return {}
    start = max(1, (line or 1) - context)
    end = min(len(lines), (line or 1) + context)
    return {
        "file": str(path.relative_to(repo)) if path.is_relative_to(repo) else str(path),
        "startLine": start, "endLine": end,
        "snippet": "\n".join(f"{i:>5}  {lines[i - 1]}" for i in range(start, end + 1)),
    }


def failure_context(pid: str, case: dict[str, Any]) -> dict[str, Any]:
    """失败用例的提单上下文：git 信息 + 首个代码关联方法的片段。"""
    ctx: dict[str, Any] = {"git": git_info(pid)}
    links = case.get("codeLinks") or []
    method_id = links[0].get("methodId", "") if links else ""
    if method_id:
        ctx["codeSnippet"] = code_snippet(pid, method_id)
        ctx["methodId"] = method_id
    return {k: v for k, v in ctx.items() if v}
