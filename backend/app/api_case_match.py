"""接口用例对照（对照代码分析手册 3.3「接口用例对照」）：代码接口 ↔ 平台 API 用例。

口径：
- 代码接口来自 trace_apis（active），可按仓库过滤（只保留该仓库调用图里的入口）；
- 平台用例：未归档且可解析 `METHOD /path` 的用例（relatedApi）；
- 路径归一化与联动分析一致（{id}/${id} → *，去 query、去尾斜杠）；
- 「全是跳过」按用例最近一次执行判定（lastRun.verdict == 跳过/不支持）。
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import callgraph
from .linkage import normalize_path
from .store import store
from .trace_models import TraceApi, TraceCodeArtifact

RELATED = re.compile(r"^(GET|POST|PUT|PATCH|DELETE)\s+(\S+)", re.IGNORECASE)
SKIP_VERDICTS = {"跳过", "不支持"}


def _path_regex(pattern: str) -> re.Pattern[str]:
    """把归一化后的接口路径（* 为通配段）转成正则，用于匹配用例的具体路径。"""
    escaped = re.escape(pattern).replace(r"\*", "[^/]+")
    return re.compile("^" + escaped + "$")


def _case_key(related: str) -> tuple[str, str] | None:
    match = RELATED.match((related or "").strip())
    if not match:
        return None
    return match.group(1).upper(), normalize_path(match.group(2))


def _case_brief(case: dict[str, Any]) -> dict[str, Any]:
    last = case.get("lastRun") or {}
    return {
        "caseId": case.get("id", ""), "title": case.get("title", ""),
        "relatedApi": case.get("relatedApi", ""), "status": case.get("status", ""),
        "lastVerdict": last.get("verdict", ""),
    }


def compare(pid: str, repo_id: str = "", db: Session | None = None) -> dict[str, Any]:
    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active")).all() if db else []
    artifacts = db.scalars(select(TraceCodeArtifact).where(
        TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")).all() if db else []
    owner = {a.api_id: a.repo for a in artifacts if a.api_id}
    entry = {a.api_id: a.entry_point for a in artifacts if a.api_id}

    repo_entry_points: set[str] | None = None
    repo_name = ""
    if repo_id and db is not None:
        graph = callgraph.get_graph(pid, repo_id)
        if graph:
            repo_entry_points = set((graph.get("methods") or {}).keys())
            repo_name = graph.get("repoName") or ""

    all_interfaces: list[dict[str, Any]] = []
    interfaces: list[dict[str, Any]] = []
    for row in apis:
        item = {
            "apiId": row.id, "method": row.method, "path": row.path,
            "summary": row.summary, "service": row.service,
            "repo": owner.get(row.id, ""), "entryPoint": entry.get(row.id, ""),
        }
        all_interfaces.append(item)
        # 仓库过滤只影响「覆盖统计」，不影响「悬空用例」判定（悬空 = 全项目都找不到该接口）
        if repo_entry_points is not None:
            point = entry.get(row.id, "")
            if not point or point not in repo_entry_points:
                continue
        interfaces.append(item)

    matchers: list[tuple[str, re.Pattern[str], dict[str, Any]]] = []
    for item in interfaces:
        matchers.append((item["method"].upper(), _path_regex(normalize_path(item["path"])), item))
    all_matchers: list[tuple[str, re.Pattern[str]]] = [
        (item["method"].upper(), _path_regex(normalize_path(item["path"]))) for item in all_interfaces
    ]

    cases: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    for case in store.all("testCases", pid):
        if case.get("archived"):
            continue
        key = _case_key(str(case.get("relatedApi") or ""))
        if not key:
            continue
        brief = _case_brief(case)
        cases.append(brief)
        method, path = key
        target = next((item for m, regex, item in matchers if m == method and regex.match(path)), None)
        matches_any = target is not None or any(m == method and regex.match(path) for m, regex in all_matchers)
        if target is not None:
            target.setdefault("cases", []).append(brief)
        elif not matches_any:
            # 只有全项目都找不到该接口才算悬空；匹配到其他仓库的接口不算
            unmatched.append(brief)

    without_cases = [i for i in interfaces if not i.get("cases")]
    all_skipped = [
        i for i in interfaces
        if i.get("cases") and all((c.get("lastVerdict") in SKIP_VERDICTS) for c in i["cases"])
    ]
    with_cases = len(interfaces) - len(without_cases)

    return {
        "repoId": repo_id, "repoName": repo_name,
        "stats": {
            "interfaces": len(interfaces),
            "withCases": with_cases,
            "withoutCases": len(without_cases),
            "allSkipped": len(all_skipped),
            "apiCases": len(cases),
            "matchedCases": len(cases) - len(unmatched),
            "unmatchedCases": len(unmatched),
        },
        "withoutCases": [{k: v for k, v in i.items() if k != "cases"} for i in without_cases][:100],
        "allSkippedInterfaces": [{k: v for k, v in i.items() if k != "cases"} for i in all_skipped][:100],
        "unmatchedCases": unmatched[:100],
        "note": "接口来自代码（trace_apis），用例来自平台用例的 relatedApi；路径按 {id}/${id}→* 归一化后匹配。",
    }