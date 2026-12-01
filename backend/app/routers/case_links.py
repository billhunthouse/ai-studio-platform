"""用例 ↔ 代码关联（手册 3.2 的「关联的测试用例」）：变更影响据此推荐要重跑的平台用例。

存储：写在 testCases 文档的 `codeLinks` 字段（JSONB），关联信息含 repoId / methodId / file / 系统名。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import callgraph, repos as repos_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..logic import now_label
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/trace/case-links")
CASES = "testCases"


class LinkCreate(BaseModel):
    caseId: str
    repoId: str
    methodId: str


def _links_of(case: dict[str, Any]) -> list[dict[str, Any]]:
    return list(case.get("codeLinks") or [])


@router.post("")
def link_case(
    body: LinkCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """把平台用例关联到某个函数（可多个）。用于变更影响推荐「应该重跑的平台用例」。"""
    case = store.get(CASES, body.caseId, pid)
    if not case:
        raise HTTPException(404, f"用例不存在: {body.caseId}")
    repo = repos_service.get_repo(pid, body.repoId)
    graph = callgraph.get_graph(pid, repo["id"])
    method = ((graph or {}).get("methods") or {}).get(body.methodId)
    if not method:
        raise HTTPException(400, "该仓库调用图中没有这个方法：请先扫描，并确认方法与仓库匹配")
    links = [l for l in _links_of(case) if not (l.get("repoId") == repo["id"] and l.get("methodId") == body.methodId)]
    links.append({
        "repoId": repo["id"], "repoName": repo.get("name", ""),
        "system": repo.get("system") or repo.get("name", ""),
        "methodId": body.methodId, "file": method.get("file", ""),
        "linkedAt": now_label(), "linkedBy": user.name,
    })
    case["codeLinks"] = links
    store.put(CASES, body.caseId, case)
    return ok(case)


@router.delete("")
def unlink_case(
    caseId: str,
    repoId: str,
    methodId: str,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    case = store.get(CASES, caseId, pid)
    if not case:
        raise HTTPException(404, f"用例不存在: {caseId}")
    case["codeLinks"] = [
        l for l in _links_of(case)
        if not (l.get("repoId") == repoId and l.get("methodId") == methodId)
    ]
    store.put(CASES, caseId, case)
    return ok(case)


@router.get("")
def list_links(caseId: str | None = None, repoId: str | None = None,
               methodId: str | None = None, pid: str = Depends(project_scope)) -> dict[str, Any]:
    if caseId:
        case = store.get(CASES, caseId, pid)
        return ok({"case": case["id"] if case else "", "links": _links_of(case) if case else []})
    items = []
    for case in store.all(CASES, pid):
        if case.get("archived"):
            continue
        for link in _links_of(case):
            if repoId and link.get("repoId") != repoId:
                continue
            if methodId and link.get("methodId") != methodId:
                continue
            items.append({"caseId": case["id"], "title": case.get("title", ""), **link})
    return ok(items)
