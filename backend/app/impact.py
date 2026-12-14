"""变更影响分析（地基四 P0）：变更文件 → 受影响接口 → 应重跑用例。

两种变更来源（参考产品只做 git；本平台真实仓库无 git 历史，故补快照模式）：
1. ``git``      ：``git -C repo diff --name-status base..head``；base 为空时比较工作区与 HEAD；
2. ``snapshot`` ：先用 ``capture_manifest`` 采集基线（文件相对路径 → sha1），
   分析时与当前目录重新采集的清单对比，得出新增/修改/删除。

设计边界（必须与结论一起展示，避免用户误信）：
- 只匹配 ``trace_code_artifacts.file_path`` 能对上的文件；对不上的进 ``unmatchedFiles``，不静默丢弃；
- 受影响接口中没有用例覆盖的，单独列出（``uncoveredApis``），不混入回归推荐；
- 纯静态：反射/查表产生的调用、配置类改动依赖的关键字无法完全覆盖，结论仅作回归范围线索。
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .logic import now_label
from .store import store
from .trace_models import TraceApi, TraceCodeArtifact

SNAPSHOTS = "impact_snapshots"
RUNS = "impact_runs"

# 只看会影响接口实现的源码/配置；跳过依赖、构建产物与媒体文件，控制清单体积
SOURCE_EXTENSIONS = {
    ".java", ".kt", ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rb", ".php",
    ".sql", ".xml", ".yml", ".yaml", ".properties", ".json", ".vue",
}
EXCLUDE_DIRS = {
    ".git", "node_modules", "target", "build", "dist", "out", ".idea", ".venv",
    "venv", "__pycache__", "coverage", ".next", ".gradle", "logs",
}
MAX_FILES = 60000
PLACEHOLDER = re.compile(r"\{[^}]*\}")


# ---------------------------------------------------------------- 路径与清单
def validate_repo(repo: str) -> Path:
    path = Path(repo).expanduser()
    if not path.is_absolute():
        raise HTTPException(400, "仓库路径必须是绝对路径")
    if not path.is_dir():
        raise HTTPException(400, f"目录不存在: {repo}")
    return path.resolve()


def _norm(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def capture_manifest(repo: Path) -> dict[str, Any]:
    """采集文件清单（相对路径 → sha1），只含源码/配置扩展名。"""
    files: dict[str, str] = {}
    truncated = False
    for root, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for name in names:
            suffix = os.path.splitext(name)[1].lower()
            if suffix not in SOURCE_EXTENSIONS:
                continue
            full = Path(root) / name
            try:
                digest = hashlib.sha1(full.read_bytes()).hexdigest()
            except OSError:
                continue
            files[_norm(str(full.relative_to(repo)))] = digest
            if len(files) >= MAX_FILES:
                truncated = True
                break
        if truncated:
            break
    return {"files": files, "count": len(files), "truncated": truncated}


def diff_manifests(before: dict[str, str], after: dict[str, str]) -> dict[str, list[str]]:
    added = sorted(path for path in after if path not in before)
    deleted = sorted(path for path in before if path not in after)
    modified = sorted(path for path in after if path in before and before[path] != after[path])
    return {"added": added, "modified": modified, "deleted": deleted}


def git_changes(repo: Path, base_ref: str, head_ref: str) -> list[dict[str, str]]:
    """返回 [{path, status}]；status ∈ A/M/D/R。base 为空时比较工作区与 HEAD。"""
    if not (repo / ".git").exists():
        raise HTTPException(400, "该目录不是 git 仓库：请改用「快照对比」模式，或先在仓库执行 git init")
    if base_ref:
        # 只给 base：比较工作区与 base（发版前「上一个标签→当前改动」的常用形态）
        span = f"{base_ref}..{head_ref}" if head_ref else base_ref
        cmd = ["git", "-C", str(repo), "diff", "--name-status", "--find-renames", span]
    else:
        cmd = ["git", "-C", str(repo), "status", "--porcelain"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(400, f"git 执行失败：{exc}") from exc
    if proc.returncode != 0:
        raise HTTPException(400, f"git 执行失败：{proc.stderr.strip()[:200]}")

    changes: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        line = line.rstrip()
        if not line:
            continue
        if base_ref:
            parts = line.split("\t")
            status = parts[0][:1]
            path = parts[-1]  # 重命名取新路径
            if status == "R" and len(parts) >= 3:
                changes.append({"path": parts[1], "status": "D"})  # 旧路径视为删除，保证接口映射不漏
                path = parts[2]
        else:
            status = "A" if line[:2].strip() in {"??", "A"} or line[0] == "A" else (
                "D" if line[0] == "D" else "M")
            path = line[3:].strip()
        if os.path.splitext(path)[1].lower() in SOURCE_EXTENSIONS:
            changes.append({"path": _norm(path), "status": status if status in "AMDR" else "M"})

    # 「base→工作区」模式：git diff 不含未跟踪的新文件，单独补入（新增接口常以新文件出现）
    if base_ref and not head_ref:
        others = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard"],
            capture_output=True, text=True, timeout=30,
        )
        known = {c["path"] for c in changes}
        for path in others.stdout.splitlines():
            norm = _norm(path.strip())
            if norm and norm not in known and os.path.splitext(norm)[1].lower() in SOURCE_EXTENSIONS:
                changes.append({"path": norm, "status": "A"})
    return changes


# ---------------------------------------------------------------- 映射与风险
def _file_matches(changed: str, artifact_path: str) -> bool:
    """路径匹配：全等，或一方是另一方的目录后缀。

    后缀匹配要求较短路径至少两段（含 /），避免把 src/A.java 与 other/A.java
    这类同名文件误判为同一变更——宁可漏配进「未匹配文件」，也不制造假关联。
    """
    a, c = _norm(artifact_path), _norm(changed)
    if not a or not c:
        return False
    if a == c:
        return True
    if a.endswith("/" + c) and "/" in c:
        return True
    return c.endswith("/" + a) and "/" in a


def api_key(method: str, path: str) -> str:
    return f"{method.upper()} {PLACEHOLDER.sub('*', path.split('?')[0].rstrip('/')) or '/'}"


def related_key(related_api: str) -> str | None:
    match = re.match(r"^(GET|POST|PUT|PATCH|DELETE)\s+(\S+)", (related_api or "").strip(), re.I)
    return api_key(match.group(1), match.group(2)) if match else None


def grade_risk(affected: int, uncovered: int, cases: int) -> dict[str, Any]:
    if affected == 0:
        return {"level": "none", "reasons": ["本次变更未命中任何已登记接口"]}
    reasons: list[str] = []
    level = "low"
    if affected >= 10:
        level = "high"
        reasons.append(f"受影响接口 {affected} 个（≥10）")
    elif affected >= 3:
        level = "medium"
        reasons.append(f"受影响接口 {affected} 个（≥3）")
    if uncovered > 0:
        # 覆盖率缺口无论规模都要显式声明；只有规模足够大时才抬升等级
        if affected >= 3 and uncovered / affected >= 0.5 and level == "low":
            level = "medium"
        reasons.append(f"{uncovered}/{affected} 个受影响接口没有用例覆盖")
    if cases == 0:
        reasons.append("没有可重跑的关联用例：回归范围需人工确认")
    return {"level": level, "reasons": reasons or [f"受影响接口 {affected} 个，均有用例覆盖"]}


METHOD_WALK_MAX_DEPTH = 12
METHOD_WALK_MAX_VISITED = 2000


def method_entries(pid: str, changed_ids: list[str], graph: dict[str, Any],
                   db: Session, *, max_depth: int = METHOD_WALK_MAX_DEPTH,
                   max_visited: int = METHOD_WALK_MAX_VISITED) -> dict[str, Any]:
    """方法级：变更方法经调用图**不动点**反查 → 入口方法 → 接口（P1 升级）。

    旧版固定 3 层：「改的是深层 Service/Util 方法」时到不了 Controller，只能漏报。
    现沿调用方走到收敛（上限 max_depth 层 / max_visited 节点，防大图与环）。
    返回 {"hits": {api_id: [{method, depth, path}]}, "truncated", "maxDepth"}。
    """
    from . import callgraph as cg

    methods = graph.get("methods") or {}
    ancestry, truncated = cg.ancestors_fixpoint(
        methods, changed_ids, max_depth=max_depth, max_visited=max_visited)
    candidates: dict[str, dict[str, Any]] = {
        m: {"minDepth": 0, "path": [m]} for m in changed_ids if m in methods
    }
    candidates.update(ancestry)
    artifacts = db.scalars(
        select(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")
    ).all()
    entry_api = {a.entry_point: a.api_id for a in artifacts if a.entry_point and a.api_id}
    hits: dict[str, list[dict[str, Any]]] = {}
    for method_id, info in candidates.items():
        api_id = entry_api.get(method_id)
        if not api_id:
            continue
        method = methods.get(method_id) or {}
        path_files = sorted({
            str((methods.get(mid) or {}).get("file") or "")
            for mid in (info.get("path") or [])
            if (methods.get(mid) or {}).get("file")
        })
        hits.setdefault(api_id, []).append({
            "method": method_id,
            "file": method.get("file", ""),
            "pathFiles": path_files,
            "depth": info["minDepth"],
            "path": info["path"],
        })
    return {
        "hits": hits,
        "truncated": truncated,
        "maxDepth": max((i["depth"] for items in hits.values() for i in items),
                        default=0),
        "walkLimit": max_depth,
    }


def analyze(pid: str, changed: list[dict[str, str]], db: Session, *,
            method_hits: dict[str, list[dict[str, Any]]] | None = None,
            changed_methods: list[dict[str, Any]] | None = None,
            method_level_note: str = "") -> dict[str, Any]:
    """把变更文件映射到接口与用例，产出回归推荐与风险。

    method_hits 非空时额外合并方法级命中（变更方法 → 调用链 → 接口），
    用于「改的是 Service 方法、接口在 Controller」这类文件级匹配不到的场景。
    """
    artifacts = db.scalars(
        select(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")
    ).all()
    api_rows = {row.id: row for row in db.scalars(
        select(TraceApi).where(
            TraceApi.project_id == pid, TraceApi.status == "active")).all()}

    # 文件 → 代码产物 → 接口
    by_api: dict[str, set[str]] = {}
    matched_files: set[str] = set()
    entry_points: dict[str, str] = {}
    for change in changed:
        path = change["path"]
        for artifact in artifacts:
            if artifact.api_id and _file_matches(path, artifact.file_path or ""):
                by_api.setdefault(artifact.api_id, set()).add(path)
                matched_files.add(path)
                if artifact.entry_point:
                    entry_points[artifact.api_id] = artifact.entry_point

    # 方法级合并：变更方法 → 调用链 → 入口接口（补充文件级匹配漏掉的场景）
    method_meta: dict[str, list[dict[str, Any]]] = {}
    for api_id, items in (method_hits or {}).items():
        row = api_rows.get(api_id)
        if not row or row.status != "active":
            continue
        method_meta[api_id] = items
        # 方法级命中时补入口显示：深度最小的方法（0=被改方法本身即入口）
        if not entry_points.get(api_id):
            entry_points[api_id] = min(items, key=lambda item: item.get("depth", 99))["method"]
        files = by_api.setdefault(api_id, set())
        for item in items:
            hit_files = [item.get("file"), *(item.get("pathFiles") or [])]
            for hit_file in dict.fromkeys(f for f in hit_files if f):
                # 图里的文件路径可能是仓库内相对路径（无 backend/ 前缀），
                # 需按目录后缀匹配回实际变更文件，避免已命中的文件误进「未匹配」。
                matched_changed = {
                    change["path"] for change in changed
                    if _file_matches(change["path"], hit_file)
                }
                files.update(matched_changed or {hit_file})
                matched_files.update(matched_changed)

    # 用例：relatedApi → 接口 key
    cases_by_key: dict[str, list[dict[str, Any]]] = {}
    for case in store.all("testCases", pid):
        if case.get("archived"):
            continue
        key = related_key(str(case.get("relatedApi") or ""))
        if key:
            cases_by_key.setdefault(key, []).append(case)

    affected_apis: list[dict[str, Any]] = []
    uncovered: list[dict[str, Any]] = []
    recommended: dict[str, dict[str, Any]] = {}
    for api_id, files in sorted(by_api.items()):
        row = api_rows.get(api_id)
        if not row or row.status != "active":
            continue
        key = api_key(row.method, row.path)
        item = {
            "apiId": api_id, "method": row.method, "path": row.path,
            "summary": row.summary, "service": row.service,
            "entryPoint": entry_points.get(api_id, ""), "files": sorted(files),
            "methods": method_meta.get(api_id, []),
        }
        linked = cases_by_key.get(key, [])
        if linked:
            affected_apis.append({**item, "caseCount": len(linked)})
            for case in linked:
                existing = recommended.setdefault(case["id"], {
                    "caseId": case["id"], "title": case.get("title", ""),
                    "relatedApi": case.get("relatedApi", ""), "apis": [], "files": set(),
                })
                existing["apis"].append(key)
                existing["files"].update(files)
        else:
            uncovered.append(item)

    recommendations = [
        {**item, "files": sorted(item["files"]),
         "reason": f"文件：{'、'.join(os.path.basename(f) for f in sorted(item['files']))}"
                   f" → 接口 {'、'.join(item['apis'])}"}
        for item in recommended.values()
    ]
    unmatched = sorted({c["path"] for c in changed} - matched_files)
    return {
        "changedTotal": len(changed),
        "changed": changed,
        "matchedFiles": sorted(matched_files),
        "unmatchedFiles": unmatched,
        "affectedApis": affected_apis,
        "uncoveredApis": uncovered,
        "recommendedCases": recommendations,
        "risk": grade_risk(len(affected_apis) + len(uncovered), len(uncovered), len(recommendations)),
        "methodLevel": bool(method_hits),
        "changedMethods": changed_methods or [],
        "methodLevelNote": method_level_note,
    }


# ---------------------------------------------------------------- 快照与时序
def save_snapshot(pid: str, repo: Path, label: str) -> dict[str, Any]:
    manifest = capture_manifest(repo)
    seq = len([s for s in store.all(SNAPSHOTS, pid)]) + 1
    doc = {
        "id": f"SNAP-{seq}", "projectId": pid, "label": label or f"快照 {seq}",
        "repo": str(repo), "fileCount": manifest["count"], "truncated": manifest["truncated"],
        "createdAt": now_label(), "manifest": manifest["files"],
    }
    store.put(SNAPSHOTS, doc["id"], doc)
    return doc


def list_snapshots(pid: str) -> list[dict[str, Any]]:
    return [{k: v for k, v in s.items() if k != "manifest"} for s in reversed(store.all(SNAPSHOTS, pid))]


def save_run(pid: str, payload: dict[str, Any], result: dict[str, Any], actor: str) -> dict[str, Any]:
    seq = len(store.all(RUNS, pid)) + 1
    doc = {
        "id": f"IMP-{seq}", "projectId": pid, "mode": payload.get("mode"),
        "kind": payload.get("kind", "analyze"),
        "repo": payload.get("repo"), "baseRef": payload.get("baseRef", ""),
        "snapshotId": payload.get("snapshotId", ""), "generatedAt": now_label(),
        "actor": actor,
        # 全量结果（含雷达报告的 radar 块）随 run 落库，支持历史回看；
        # documents 集合为 JSONB，体积可控（变更清单已在 analyze 内限量）
        "result": result,
        "summary": {
            "changedTotal": result["changedTotal"],
            "affectedApis": len(result["affectedApis"]) + len(result["uncoveredApis"]),
            "uncoveredApis": len(result["uncoveredApis"]),
            "recommendedCases": len(result["recommendedCases"]),
            "risk": result["risk"]["level"],
        },
    }
    store.put(RUNS, doc["id"], doc)
    return doc


# ---------------------------------------------------------------- 代码 diff 展示
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


def _run_git(repo: Path, args: list[str], timeout: int = 30) -> str:
    try:
        proc = subprocess.run(["git", "-C", str(repo), *args],
                              capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            return ""
        return proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _parse_file_patch(text: str, max_lines: int = 400) -> dict[str, Any]:
    """解析单文件 unified diff 为前端可直接渲染的 hunks。"""
    hunks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    old_line = new_line = 0
    seen = 0
    truncated = False
    binary = False
    for line in text.splitlines():
        if line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            binary = True
            continue
        m = _HUNK_RE.match(line)
        if m:
            old_line = int(m.group(1))
            new_line = int(m.group(3))
            current = {
                "header": line,
                "oldStart": old_line, "oldLines": int(m.group(2) or 1),
                "newStart": new_line, "newLines": int(m.group(4) or 1),
                "section": (m.group(5) or "").strip(),
                "lines": [],
            }
            hunks.append(current)
            continue
        if current is None or line.startswith("\\ No newline"):
            continue
        if line.startswith("diff --git ") or line.startswith("--- ") or line.startswith("+++ "):
            continue
        if not line:
            continue
        if seen >= max_lines:
            truncated = True
            break
        marker = line[0]
        content = line[1:] if marker in " +-" else line
        if marker == "+":
            item = {"type": "add", "newNo": new_line, "text": content}
            new_line += 1
        elif marker == "-":
            item = {"type": "del", "oldNo": old_line, "text": content}
            old_line += 1
        else:
            item = {"type": "ctx", "oldNo": old_line, "newNo": new_line, "text": content}
            old_line += 1
            new_line += 1
        current["lines"].append(item)
        seen += 1
    additions = sum(1 for h in hunks for l in h["lines"] if l["type"] == "add")
    deletions = sum(1 for h in hunks for l in h["lines"] if l["type"] == "del")
    return {"hunks": hunks, "additions": additions, "deletions": deletions,
            "binary": binary, "truncated": truncated}


def _added_file_hunk(repo: Path, path: str, max_lines: int = 280) -> dict[str, Any]:
    full = repo / path
    if not full.is_file():
        return {"hunks": [], "additions": 0, "deletions": 0, "binary": False, "truncated": False}
    try:
        raw = full.read_bytes()
    except OSError:
        return {"hunks": [], "additions": 0, "deletions": 0, "binary": False, "truncated": False}
    if b"\x00" in raw[:4096]:
        return {"hunks": [], "additions": 0, "deletions": 0, "binary": True, "truncated": False}
    lines = raw.decode("utf-8", errors="ignore").splitlines()
    truncated = len(lines) > max_lines
    shown = lines[:max_lines]
    hunk = {
        "header": f"@@ -0,0 +1,{len(shown)} @@", "oldStart": 0, "oldLines": 0,
        "newStart": 1, "newLines": len(shown), "section": "",
        "lines": [{"type": "add", "newNo": i, "text": line} for i, line in enumerate(shown, start=1)],
    }
    return {"hunks": [hunk], "additions": len(shown), "deletions": 0,
            "binary": False, "truncated": truncated}


def build_code_diff(repo: Path | None, base_ref: str, head_ref: str,
                    changed: list[dict[str, str]], mode: str = "git",
                    max_files: int = 80, max_total_lines: int = 3000) -> dict[str, Any]:
    """为变更文件生成可展示 diff。git 模式读取真实补丁；快照模式仅返回文件清单。"""
    files: list[dict[str, Any]] = []
    total_lines = 0
    truncated = False
    if mode != "git" or repo is None:
        for change in changed[:max_files]:
            files.append({"path": change["path"], "status": change.get("status", "M"),
                          "additions": 0, "deletions": 0, "hunks": [],
                          "binary": False, "truncated": False,
                          "note": "快照模式仅提供文件级变更，无法展示代码内容 diff"})
        return {
            "mode": "snapshot",
            "files": files,
            "summary": {
                "files": len(changed), "additions": 0, "deletions": 0,
                "shownFiles": len(files), "truncated": len(changed) > max_files,
            },
            "truncated": len(changed) > max_files,
            "note": "快照对比没有旧文件内容；需要逐行代码 diff 请使用 git 提交对比模式",
        }
    base = (base_ref or "").strip()
    head = (head_ref or "").strip()
    span = f"{base}..{head}" if base and head else base
    for change in changed[:max_files]:
        path = change["path"]
        status = change.get("status", "M")
        if status == "A" and not base:
            parsed = _added_file_hunk(repo, path)
        else:
            args = ["diff", "--no-color", "--unified=3", "--find-renames"]
            if span:
                args.append(span)
            args.extend(["--", path])
            text = _run_git(repo, args)
            if not text and status == "A":
                parsed = _added_file_hunk(repo, path)
            else:
                parsed = _parse_file_patch(text)
        line_count = sum(len(h["lines"]) for h in parsed["hunks"])
        if line_count + total_lines > max_total_lines:
            parsed["truncated"] = True
            truncated = True
        total_lines += line_count
        files.append({
            "path": path, "status": status,
            "additions": parsed["additions"], "deletions": parsed["deletions"],
            "hunks": parsed["hunks"], "binary": parsed["binary"],
            "truncated": parsed["truncated"],
            **({"note": "二进制文件不展示内容"} if parsed["binary"] else {}),
        })
    if len(changed) > max_files:
        truncated = True
    return {
        "mode": "git",
        "refs": {"base": base, "head": head or "工作区"},
        "files": files,
        "summary": {
            "files": len(changed), "shownFiles": len(files),
            "additions": sum(f["additions"] for f in files),
            "deletions": sum(f["deletions"] for f in files),
            "truncated": truncated,
        },
        "truncated": truncated,
        "note": "仅展示源码/配置变更；超限文件已截断" if truncated else "",
    }
