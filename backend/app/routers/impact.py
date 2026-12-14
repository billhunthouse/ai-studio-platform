"""变更影响 API（地基四 P0）。

- POST /trace/impact/snapshots       采集基线快照（无 git 历史的仓库用这里的模式）
- GET  /trace/impact/snapshots       快照列表（不含文件清单）
- DELETE /trace/impact/snapshots/{id}
- POST /trace/impact/analyze         执行分析（git diff 或 快照→当前目录），落一条 run
- POST /trace/impact/radar           分析 + 雷达报告（受影响功能点/变更分类/回归建议/通知清单）
- GET  /trace/impact/runs            历史分析记录（仅摘要）
- GET  /trace/impact/runs/{run_id}   单条 run 全量回看（含 result 与 radar）
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import callgraph, impact, impact_ai, linkage, radar, repos as repos_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..db import get_db
from ..logic import now_label
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/trace")


class SnapshotCreate(BaseModel):
    repo: str
    label: str = ""


class AnalyzeRequest(BaseModel):
    mode: Literal["git", "snapshot", "function"] = "snapshot"
    # repo 兼容直接给目录；repoId 指定已登记仓库（多仓库项目推荐）
    repo: str = ""
    repoId: str = ""
    baseRef: str = ""
    headRef: str = ""
    snapshotId: str = ""
    # 按一个函数（mode=function）：假设修改该方法，看谁受影响
    methodId: str = ""


@router.get("/impact/snapshots")
def list_snapshots(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(impact.list_snapshots(pid))


@router.post("/impact/snapshots")
def create_snapshot(
    body: SnapshotCreate,
    pid: str = Depends(project_editor_scope),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    repo = impact.validate_repo(body.repo)
    doc = impact.save_snapshot(pid, repo, body.label.strip())
    return ok({k: v for k, v in doc.items() if k != "manifest"})


@router.delete("/impact/snapshots/{snapshot_id}")
def delete_snapshot(snapshot_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    if not store.get(impact.SNAPSHOTS, snapshot_id, pid):
        raise HTTPException(404, "快照不存在")
    store.delete(impact.SNAPSHOTS, snapshot_id)
    return ok(None)


def _analyze_core(body: AnalyzeRequest, pid: str, user: User, db: Session) -> dict[str, Any]:
    """分析变更对接口与用例的影响。结论为回归范围线索，不直接作为门禁阻断。

    多仓库项目可通过 repoId 指定被分析的仓库；结果会附带跨仓库联动影响
    （调用方后端服务、调用该接口的前端文件），以及（若分析的是前端）需要回归的后端接口。
    返回完整结果（不含 runId，由调用方在 save_run 后补上）。
    """
    analyzed_repo: dict[str, Any] | None = None
    repo = None
    if body.repoId:
        analyzed_repo = repos_service.get_repo(pid, body.repoId)
        # 「按一个函数」只查调用图，不读目录；其余模式需要本地克隆目录
        if body.mode != "function":
            if analyzed_repo.get("status") != "已就绪":
                raise HTTPException(400, "该仓库未就绪：请先在「仓库接入」完成克隆")
            repo = impact.validate_repo(analyzed_repo["path"])
    elif body.repo:
        repo = impact.validate_repo(body.repo)
    elif body.mode != "function":
        raise HTTPException(400, "请提供 repoId（已登记仓库）或 repo（目录路径）")

    method_hits: dict[str, list[dict[str, Any]]] | None = None
    changed_methods: list[dict[str, Any]] | None = None
    method_note = ""
    code_diff: dict[str, Any] | None = None

    if body.mode == "function":
        if not body.repoId or not body.methodId:
            raise HTTPException(400, "「按一个函数」需要 repoId 与 methodId")
        graph = callgraph.get_graph(pid, analyzed_repo["id"]) if analyzed_repo else None
        if not graph:
            raise HTTPException(400, "该仓库尚未生成调用图：请先在「调用链」页扫描")
        method = (graph.get("methods") or {}).get(body.methodId)
        if not method:
            raise HTTPException(400, f"调用图中没有方法：{body.methodId}")
        changed = []
        changed_methods = [{"id": body.methodId, "file": method.get("file", ""), "change": "hypothetical"}]
        walk = impact.method_entries(pid, [body.methodId], graph, db)
        method_hits = walk["hits"]
        method_note = (f"按一个函数：假设修改 {body.methodId}，向上追溯调用方"
                       f"（不动点，上限 {walk['walkLimit']} 层）推算受影响接口"
                       + ("；已达游走上限，结果可能不全" if walk["truncated"] else ""))
        label = f"假设修改 {body.methodId}"

    elif body.mode == "git":
        changed = impact.git_changes(repo, body.baseRef.strip(), body.headRef.strip())
        label = f"{body.baseRef or '工作区'} → {body.headRef or 'HEAD'}"
        try:
            code_diff = impact.build_code_diff(repo, body.baseRef.strip(), body.headRef.strip(), changed, "git")
        except Exception as exc:  # noqa: BLE001 —— diff 展示失败不阻断影响分析
            code_diff = {"mode": "git", "files": [], "summary": {"files": len(changed), "additions": 0,
                         "deletions": 0, "shownFiles": 0, "truncated": False}, "truncated": False,
                         "note": f"代码 diff 读取失败：{exc}"}
        graph = (callgraph.get_graph(pid, analyzed_repo["id"]) if analyzed_repo
                 else callgraph.get_graph(pid))
        if graph:
            try:
                diff = callgraph.changed_methods(repo, body.baseRef.strip(), body.headRef.strip())
                changed_methods = diff["methods"]
                ids = [m["id"] for m in changed_methods]
                walk = impact.method_entries(pid, ids, graph, db) if ids else None
                method_hits = walk["hits"] if walk else {}
                if not ids:
                    method_note = "变更未落在任何方法内（可能只改了 import/注释）"
                elif method_hits:
                    method_note = (
                        f"方法级：{len(ids)} 个变更方法经调用链反查到 {len(method_hits)} 个接口"
                        f"（不动点，最深 {walk['maxDepth']} 层）"
                        + ("；已达游走上限，结果可能不全" if walk["truncated"] else ""))
                else:
                    method_note = (
                        f"方法级：{len(ids)} 个变更方法未在 {walk['walkLimit']} 层内"
                        "反查到接口，仅按文件级分析")
            except (RuntimeError, HTTPException) as exc:
                method_note = f"方法级解析失败，已降级为文件级：{exc}"
        else:
            method_note = "未生成调用图，本次仅文件级分析（可在「调用链」页扫描后重试）"
    else:
        if not body.snapshotId:
            raise HTTPException(400, "快照模式需要 snapshotId（先采集基线）")
        snapshot = store.get(impact.SNAPSHOTS, body.snapshotId, pid)
        if not snapshot:
            raise HTTPException(404, "快照不存在")
        current = impact.capture_manifest(repo)
        diff = impact.diff_manifests(snapshot.get("manifest") or {}, current["files"])
        changed = (
            [{"path": p, "status": "A"} for p in diff["added"]]
            + [{"path": p, "status": "M"} for p in diff["modified"]]
            + [{"path": p, "status": "D"} for p in diff["deleted"]]
        )
        label = f"{snapshot['label']} → 当前目录"
        code_diff = impact.build_code_diff(None, "", "", changed, "snapshot")
        method_note = "快照模式没有旧文件内容，无法做方法级 diff；需要方法级请使用 git 提交对比模式"

    result = impact.analyze(
        pid, changed, db,
        method_hits=method_hits, changed_methods=changed_methods, method_level_note=method_note,
    )

    # 跨仓库联动：受影响接口在其他系统/前端被谁调用；若分析的是前端，列出需回归的后端接口
    affected_ids = {a["apiId"] for a in result["affectedApis"] + result["uncoveredApis"]}
    cross = linkage.impacts_for_apis(pid, affected_ids, exclude_repo_id=(analyzed_repo or {}).get("id", ""))
    called = linkage.called_apis_for_repo(pid, (analyzed_repo or {}).get("id", "")) if analyzed_repo else []
    result["crossSystemCallers"] = cross["callers"]
    result["frontendImpacts"] = cross["frontend"]
    result["calledApis"] = called
    result["analyzedRepo"] = analyzed_repo and {
        "id": analyzed_repo["id"], "name": analyzed_repo.get("name"),
        "system": analyzed_repo.get("system"), "role": analyzed_repo.get("role"),
    }

    # 系统拓扑联动：受影响接口所属服务的上下游系统（confirmed 拓扑边）
    from .. import topology
    affected_services = {a.get("service", "") for a in result["affectedApis"] + result["uncoveredApis"]}
    affected_services.discard("")
    result["topologyImpacts"] = topology.impacts_for_services(db, pid, affected_services)

    # 受影响但没有测试保护的方法（手册 4.6 的清单）
    affected_method_ids: list[str] = [m["id"] for m in (changed_methods or [])]
    for items in (method_hits or {}).values():
        affected_method_ids.extend(item["method"] for item in items)
    graph = (callgraph.get_graph(pid, analyzed_repo["id"]) if analyzed_repo
             else callgraph.get_graph(pid))
    methods = (graph or {}).get("methods") or {}
    untested = [
        {"method": mid, "file": methods[mid].get("file", ""), "line": methods[mid].get("line", 0)}
        for mid in dict.fromkeys(affected_method_ids)
        if mid in methods and not methods[mid].get("covered")
    ]
    result["untestedAffectedMethods"] = untested

    # 用例↔代码关联：受影响方法上关联过的平台用例 → 一并推荐重跑
    repo_id = (analyzed_repo or {}).get("id", "")
    linked_cases: list[dict[str, Any]] = []
    seen_cases = {c["caseId"] for c in result["recommendedCases"]}
    for case in store.all("testCases", pid):
        if case.get("archived") or case["id"] in seen_cases:
            continue
        for link in case.get("codeLinks") or []:
            if link.get("methodId") in affected_method_ids and (not repo_id or link.get("repoId") == repo_id):
                linked_cases.append({
                    "caseId": case["id"], "title": case.get("title", ""),
                    "methodId": link.get("methodId", ""), "file": link.get("file", ""),
                })
                result["recommendedCases"].append({
                    "caseId": case["id"], "title": case.get("title", ""),
                    "relatedApi": case.get("relatedApi", ""), "apis": [],
                    "files": [link.get("file", "")],
                    "reason": f"代码关联：{link.get('methodId')} 受本次变更影响",
                })
                seen_cases.add(case["id"])
                break
    result["codeLinkedCases"] = linked_cases
    return {
        **result,
        "mode": body.mode,
        "label": label,
        "repo": str(repo),
        "codeDiff": code_diff,
        "generatedAt": now_label(),
        "boundaries": [
            "只分析 trace_code_artifacts 已登记的源码文件；未登记文件列入「未匹配文件」",
            "方法级反查为不动点游走（上限 12 层 / 2000 节点），命中方法的文件不再计入「未匹配文件」",
            "静态分析无法覆盖反射/查表调用与纯配置改动，结论仅作回归范围线索",
            "受影响但无用例覆盖的接口单独列出，不混入回归推荐",
        ],
    }


@router.post("/impact/analyze")
def analyze_impact(
    body: AnalyzeRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """变更影响分析（契约不变）：结果 + runId，历史仅存摘要。"""
    result = _analyze_core(body, pid, user, db)
    run = impact.save_run(pid, body.model_dump(), result, user.name)
    return ok({**result, "runId": run["id"]})


@router.post("/impact/radar")
def analyze_radar(
    body: AnalyzeRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """变更影响雷达报告：analyze 全流程 + 受影响功能点/技术变更分类/回归分层/通知清单。

    结果（含 radar 块）随 run 记录全量落库，支持历史回看。
    """
    result = _analyze_core(body, pid, user, db)
    result["radar"] = radar.build_report(db, pid, result)
    run = impact.save_run(pid, {**body.model_dump(), "kind": "radar"}, result, user.name)
    return ok({**result, "runId": run["id"]})


@router.get("/impact/runs/{run_id}")
def get_run(run_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """单条分析记录回看。存量记录只存摘要（full=false），新记录带全量 result。"""
    run = store.get(impact.RUNS, run_id, pid)
    if not run:
        raise HTTPException(404, "分析记录不存在")
    return ok({**run, "full": bool(run.get("result"))})


@router.get("/impact/runs")
def list_runs(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(list(reversed(store.all(impact.RUNS, pid))))

class AiSummaryBody(BaseModel):
    withAi: bool = True


@router.post("/impact/runs/{run_id}/ai-summary")
def impact_ai_summary(run_id: str, body: AiSummaryBody | None = None,
                      pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    """生成/刷新单条分析记录的 AI 影响解读；只读结构化结果，不改影响清单。"""
    run = store.get(impact.RUNS, run_id, pid)
    if not run:
        raise HTTPException(404, "分析记录不存在")
    result = run.get("result")
    if not result:
        raise HTTPException(400, "该历史记录只有摘要，请重新执行分析")
    ai = impact_ai.summarize_impact("code", result, with_ai=bool((body or AiSummaryBody()).withAi))
    result["aiSummary"] = ai
    run["result"] = result
    store.put(impact.RUNS, run_id, run)
    return ok(ai)
