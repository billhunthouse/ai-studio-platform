"""静态调用图 API（地基四 P1）：扫描、概览、按接口看调用链与测试估算。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import callgraph as cg
from .. import linkage, repos as repos_service, task_runner, tasks as task_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..db import get_db
from ..models import User
from ..response import ok
from ..trace_models import TraceApi, TraceCodeArtifact

router = APIRouter(prefix="/trace/callgraph")


class ScanRequest(BaseModel):
    repo: str = ""
    repoId: str = ""


@router.post("/scan")
def scan_callgraph(
    body: ScanRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """扫描仓库并重建联动：传 repoId 扫指定已登记仓库；传 repo 兼容直接扫目录。"""
    from .. import impact as impact_service

    if body.repoId:
        repo = repos_service.get_repo(pid, body.repoId)
        payload = {"repoId": body.repoId}
        name = f"调用图扫描 · {repo['name']}"
    elif body.repo:
        repo_path = impact_service.validate_repo(body.repo)
        payload = {"repo": str(repo_path)}
        name = f"调用图扫描 · {repo_path.name}"
    else:
        raise HTTPException(400, "请提供 repoId（已登记仓库）或 repo（目录路径）")
    task = task_runner.dispatch(pid, name, "调用图", user.name, kind="callgraph_scan", payload=payload)
    return ok(task)


@router.post("/scan-all")
def scan_all_repos(
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """扫描项目下全部已就绪仓库（后端建调用图、前端参与联动），并重建跨仓库关联。"""
    ready = [r for r in repos_service.list_repos(pid) if r.get("status") == "已就绪"]
    if not ready:
        raise HTTPException(400, "没有已就绪的仓库：请先在「仓库接入」完成克隆")
    task = task_runner.dispatch(pid, f"多仓库扫描 · {len(ready)} 个工程", "调用图", user.name,
                                kind="callgraph_scan", payload={"all": True})
    return ok(task)


@router.get("/summary")
def summary(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """聚合项目内所有仓库的调用图与联动统计。"""
    graphs = cg.list_graphs(pid)
    link_doc = linkage.get(pid)
    if not graphs and not link_doc:
        return ok({"ready": False})
    totals = {"classes": 0, "methods": 0, "edges": 0, "ambiguousCalls": 0,
              "testRefs": 0, "testMatchedMethods": 0}
    for doc in graphs:
        for key in totals:
            totals[key] += int((doc.get("stats") or {}).get(key) or 0)
    return ok({
        "ready": bool(graphs),
        "generatedAt": max((doc.get("generatedAt", "") for doc in graphs), default=""),
        "stats": {**totals, "truncated": any((d.get("stats") or {}).get("truncated") for d in graphs),
                  "coverageNote": "静态估算：按 src/test 对方法名的引用推断，不执行代码"},
        "repos": [{"repoId": d.get("repoId"), "name": d.get("repoName") or d.get("repo"),
                   "repo": d.get("repo"), "generatedAt": d.get("generatedAt"),
                   "methods": (d.get("stats") or {}).get("methods", 0)} for d in graphs],
        "linkage": (link_doc or {}).get("stats"),
    })


def _entries(pid: str, db: Session) -> list[dict[str, Any]]:
    artifacts = db.scalars(
        select(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")
    ).all()
    apis = {row.id: row for row in db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()}
    result = []
    for artifact in artifacts:
        if not artifact.entry_point or not artifact.api_id:
            continue
        row = apis.get(artifact.api_id)
        if not row:
            continue
        result.append({
            "apiId": row.id, "method": row.method, "path": row.path,
            "summary": row.summary, "service": row.service,
            "entryPoint": artifact.entry_point, "repo": artifact.repo,
        })
    return result


@router.get("/apis")
def list_api_chains(pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    """每个接口的调用链覆盖估算（静态）：缺入口节点/未覆盖的排前面。"""
    rows = []
    for entry in _entries(pid, db):
        doc = cg.graph_for_entry(pid, entry["entryPoint"], entry.get("repo") or "")
        methods = (doc or {}).get("methods") or {}
        node = methods.get(entry["entryPoint"])
        if not node:
            rows.append({**entry, "chainSize": 0, "covered": 0, "ratio": 0.0, "missing": True})
            continue
        result = cg.chain(methods, entry["entryPoint"])
        rows.append({
            **entry,
            "chainSize": result["coverage"]["total"],
            "covered": result["coverage"]["covered"],
            "ratio": result["coverage"]["ratio"],
            "truncated": result["truncated"],
            "missing": False,
        })
    rows.sort(key=lambda r: (not r["missing"], r["ratio"]))
    covered = sum(1 for r in rows if not r["missing"] and r["covered"] > 0)
    graphs = cg.list_graphs(pid)
    return ok({
        "generatedAt": max((d.get("generatedAt", "") for d in graphs), default=""),
        "items": rows,
        "stats": {
            "apis": len(rows),
            "missingEntries": sum(1 for r in rows if r["missing"]),
            "withCoverage": covered,
            "note": "覆盖为静态估算：src/test 对方法名的引用，不执行代码；真实行覆盖率需隔离执行环境（未启用）",
        },
    })


@router.get("/api")
def api_chain(apiId: str, pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    """单个接口的调用链（按层展开，最多 3 层），每步带测试估算标记。"""
    entry = next((e for e in _entries(pid, db) if e["apiId"] == apiId), None)
    if not entry:
        raise HTTPException(404, "该接口没有登记实现代码入口（entry_point）")
    doc = cg.graph_for_entry(pid, entry["entryPoint"], entry.get("repo") or "")
    if not doc:
        raise HTTPException(404, "尚未生成该仓库的调用图：先执行扫描")
    result = cg.chain(doc.get("methods") or {}, entry["entryPoint"])
    return ok({**entry, **result})


def _graph_or_404(pid: str, repo_id: str = "") -> dict[str, Any]:
    if repo_id:
        doc = cg.get_graph(pid, repo_id)
        if not doc:
            raise HTTPException(404, "该仓库尚未生成调用图：先执行扫描")
        return doc
    graphs = [d for d in cg.list_graphs(pid)]
    if not graphs:
        raise HTTPException(404, "尚未生成调用图：先执行扫描")
    return cg.get_graph(pid) or cg.get_graph(pid, graphs[-1].get("repoId") or "")


@router.get("/symbol")
def symbol_detail(methodId: str, repoId: str = "", pid: str = Depends(project_scope)) -> dict[str, Any]:
    """符号详情：调用方/被调方、测试标记、同名定义提示。"""
    doc = _graph_or_404(pid, repoId)
    view = cg.symbol_view(doc.get("methods") or {}, methodId)
    if not view:
        raise HTTPException(404, "调用图中没有这个方法")
    return ok(view)


@router.get("/calls")
def calls_relation(
    method: str, repoId: str = "", up: int = 2, down: int = 2, includeTests: bool = False,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """调用关系：向上看谁调用它、向下看它调用谁（默认各 2 层）。"""
    doc = _graph_or_404(pid, repoId)
    view = cg.calls_view(doc.get("methods") or {}, method, up=max(1, min(up, 5)),
                         down=max(1, min(down, 5)), include_tests=includeTests)
    if view is None:
        raise HTTPException(404, "调用图中没有这个方法")
    return ok(view)


@router.get("/path")
def call_path_api(fromMethod: str, toMethod: str, repoId: str = "",
                  pid: str = Depends(project_scope)) -> dict[str, Any]:
    """两个方法之间的向下调用路径。"""
    doc = _graph_or_404(pid, repoId)
    path = cg.call_path(doc.get("methods") or {}, fromMethod, toMethod)
    return ok({"path": path, "steps": len(path) - 1 if path else 0})


@router.get("/coverage")
def coverage(repoId: str = "", pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    """静态覆盖估算：整体比例、按被调用次数排序的未测函数、按文件汇总、接口覆盖。"""
    doc = _graph_or_404(pid, repoId)
    methods = doc.get("methods") or {}
    # 接口覆盖只看「入口方法确实在这张图里」的接口，避免跨仓库误算
    entries = {e["entryPoint"]: e["entryPoint"] for e in _entries(pid, db) if e["entryPoint"] in methods}
    result = cg.coverage_summary(methods, entries)
    result["repo"] = doc.get("repoName") or doc.get("repo")
    result["generatedAt"] = doc.get("generatedAt")
    return ok(result)


@router.get("/runs")
def scan_runs(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """扫描历史（索引简版）：每次扫描的仓库、时间与规模。"""
    return ok(cg.list_runs(pid))


@router.get("/linkage")
def linkage_view(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """跨仓库联动：后端服务之间的调用与前端调用的后端接口。"""
    doc = linkage.get(pid)
    if not doc:
        return ok({"ready": False, "links": [], "stats": {}})
    return ok({"ready": True, **doc})


def _rerun(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    return task_runner.dispatch(
        pid, src.get("name") or "调用图扫描", src.get("type") or "调用图", user_name,
        kind="callgraph_scan", payload=payload,
    )


task_service.register_rerunnable("callgraph_scan", _rerun)