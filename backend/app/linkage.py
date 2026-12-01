"""跨仓库联动分析（地基四 P1+）：微服务上下游与前后端调用关系发现。

做法（纯静态、按路径字面量匹配，边界写在结果里）：
- 后端仓库：扫 ``src/main/**/*.java`` 中的字符串字面量（``/api/...``、``/admin/...``），
  视为「本服务调用了别的服务的接口」；
- 前端仓库：扫 ``.ts/.tsx/.js/.jsx/.vue`` 中的同类字面量，视为「页面调用了后端接口」；
- 匹配：字面量归一化（``{id}``/``${id}`` → ``*``、去 query）后与 ``trace_apis.path`` 比较，
  同一服务内的自调用不记为联动；
- 归属：接口所属仓库来自 ``trace_code_artifacts.repo``；来源仓库来自扫描目录。

不假装能看懂的东西（随结果返回）：
- 经网关/配置中心拼接出的地址（如 baseURL 来自环境变量）只能匹配到路径部分；
- 动态拼接（字符串相加、模板变量在路径中间）可能命中不到；RPC（Dubbo/gRPC）不在本期。
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .logic import now_label
from .store import store
from .trace_models import TraceApi, TraceCodeArtifact

COLLECTION = "linkage"
API_LITERAL = re.compile(r"""["'`](/?(?:api|admin)/[A-Za-z0-9_\-/{}.$]*)["'`]""")
FRONT_EXTS = {".ts", ".tsx", ".js", ".jsx", ".vue"}
EXCLUDE_DIRS = {".git", "node_modules", "target", "build", "dist", "out", ".idea", ".next", "coverage"}
PLACEHOLDER = re.compile(r"\{[^}]*\}|\$\{[^}]*\}")


def normalize_path(path: str) -> str:
    value = path.split("?")[0].rstrip("/")
    value = PLACEHOLDER.sub("*", value)
    if not value.startswith("/"):
        value = "/" + value
    return value


def extract_literals(text: str) -> set[str]:
    found = set()
    for match in API_LITERAL.finditer(text):
        literal = match.group(1)
        if literal.startswith("/api/") or literal.startswith("/admin/") or literal.startswith("api/") or literal.startswith("admin/"):
            found.add(normalize_path(literal))
    return found


def _files(root: Path, role: str) -> list[Path]:
    result: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file() or any(part in EXCLUDE_DIRS for part in path.parts):
            continue
        posix = path.as_posix()
        if role == "frontend":
            if path.suffix.lower() in FRONT_EXTS and "/src/test/" not in posix:
                result.append(path)
        else:
            if path.suffix == ".java" and "/src/main/" in posix:
                result.append(path)
    return result


def scan_file_literals(root: Path, role: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    for path in _files(root, role):
        try:
            if path.stat().st_size > 2 * 1024 * 1024:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for literal in extract_literals(text):
            results.append({"file": path.relative_to(root).as_posix(), "literal": literal})
    return results


def _api_index(pid: str, db: Session) -> dict[str, dict[str, Any]]:
    """归一化路径 → 接口（含所属仓库名）。"""
    apis = db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()
    artifacts = db.scalars(
        select(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")
    ).all()
    owner = {a.api_id: a.repo for a in artifacts if a.api_id}
    entries = {a.api_id: a.entry_point for a in artifacts if a.api_id}
    index: dict[str, dict[str, Any]] = {}
    for row in apis:
        key = normalize_path(row.path)
        index.setdefault(key, {
            "apiId": row.id, "method": row.method, "path": row.path,
            "repo": owner.get(row.id, ""), "entryPoint": entries.get(row.id, ""),
        })
    return index


def build(pid: str, repo_docs: list[dict[str, Any]], db: Session) -> dict[str, Any]:
    """扫描全部已就绪仓库，产出跨仓库联动边。"""
    index = _api_index(pid, db)
    links: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for repo in repo_docs:
        if repo.get("status") != "已就绪":
            continue
        root = Path(repo.get("path") or "")
        if not root.is_dir():
            continue
        role = repo.get("role") or "backend"
        for item in scan_file_literals(root, role):
            target = index.get(item["literal"])
            if not target:
                continue
            same_repo = target["repo"] and target["repo"] == repo.get("name")
            if same_repo:
                continue
            key = (repo["id"], item["file"], target["apiId"])
            if key in seen:
                continue
            seen.add(key)
            links.append({
                "kind": "frontend" if role == "frontend" else "backend",
                "fromRepoId": repo["id"], "fromRepo": repo.get("name", ""),
                "fromSystem": repo.get("system") or repo.get("name", ""),
                "fromRole": role, "fromFile": item["file"], "literal": item["literal"],
                "toRepo": target["repo"], "apiId": target["apiId"],
                "method": target["method"], "path": target["path"],
            })

    doc = {
        "id": f"link-{pid}", "projectId": pid, "generatedAt": now_label(),
        "links": links,
        "stats": {
            "links": len(links),
            "backendLinks": sum(1 for x in links if x["kind"] == "backend"),
            "frontendLinks": sum(1 for x in links if x["kind"] == "frontend"),
            "scanNote": "按路径字面量静态匹配；网关前缀、动态拼接与 RPC 调用可能漏检",
        },
    }
    store.put(COLLECTION, doc["id"], doc)
    return doc


def get(pid: str) -> dict[str, Any] | None:
    return store.get(COLLECTION, f"link-{pid}", pid)


def impacts_for_apis(pid: str, api_ids: set[str], exclude_repo_id: str = "") -> dict[str, list[dict[str, Any]]]:
    """给定受影响接口，返回其它仓库对它们的调用（联动影响）。"""
    doc = get(pid)
    if not doc:
        return {"callers": [], "frontend": []}
    callers, frontend = [], []
    for link in doc.get("links", []):
        if link["apiId"] not in api_ids:
            continue
        if exclude_repo_id and link["fromRepoId"] == exclude_repo_id:
            continue
        (frontend if link["kind"] == "frontend" else callers).append(link)
    return {"callers": callers, "frontend": frontend}


def called_apis_for_repo(pid: str, repo_id: str) -> list[dict[str, Any]]:
    """该仓库调用了哪些外部接口（前端改动 → 需要回归的后端接口）。"""
    doc = get(pid)
    if not doc:
        return []
    unique: dict[str, dict[str, Any]] = {}
    for link in doc.get("links", []):
        if link["fromRepoId"] == repo_id:
            unique.setdefault(link["apiId"], link)
    return list(unique.values())