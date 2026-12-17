"""仓库接入（地基四配套）：平台托管 git 克隆，克隆完成后把本地路径绑定到项目。

安全边界（与质量地基总原则一致，必须随功能一起呈现）：
- **只读**：平台只执行 clone / fetch / pull，不 push、不提交、不改工作区；
- **隔离目录**：克隆目标固定在 ``REPO_ROOT/{projectId}/{name}``，忽略用户在 url 中注入的路径；
- **不执行仓库代码**：克隆后仅读取文件（追溯扫描与变更影响都只读源码文本）；
- **命令使用参数数组**（不经 shell），带超时；clone 失败保留错误原文摘要。

执行模型：克隆/同步是 task_runner 后台任务（进度在任务悬浮窗可见），完成后
写回仓库状态并把路径绑定到项目的 repo_path（变更影响页自动带出）。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from . import task_runner
from .db import SessionLocal
from .logic import now_label
from .models import Project
from .store import store

COLLECTION = "repos"
ALLOWED_PREFIXES = ("http://", "https://", "ssh://", "git@", "file://", "/")
NAME_RE = re.compile(r"[^\w一-龥.-]+")
ROLES = {"backend": "后端服务", "frontend": "前端工程", "other": "其他"}
CLONE_TIMEOUT = 600
GIT_TIMEOUT = 120


def repo_root() -> Path:
    """托管目录（可用环境变量 REPO_ROOT 覆盖，测试用临时目录）。"""
    root = Path(os.getenv("REPO_ROOT", str(Path.cwd() / "data" / "repos"))).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_name(name: str) -> str:
    cleaned = NAME_RE.sub("-", name.strip()).strip("-")
    return (cleaned or "repo")[:40]


def validate_url(url: str) -> str:
    value = url.strip()
    if not value:
        raise HTTPException(400, "仓库地址不能为空")
    # Windows 绝对路径（D:\repo / D:/repo）也算本地仓库地址；旧实现只认 POSIX 的 "/"
    windows_abs = bool(re.match(r"^[A-Za-z]:[\\/]", value))
    if not value.startswith(ALLOWED_PREFIXES) and not windows_abs:
        raise HTTPException(400, "仓库地址需以 http(s)://、ssh://、git@、file:// 或绝对路径 / 开头")
    if len(value) > 300:
        raise HTTPException(400, "仓库地址过长（≤300 字符）")
    return value


def target_path(pid: str, name: str) -> Path:
    return repo_root() / safe_name(pid) / safe_name(name)


def _next_id() -> str:
    numbers = []
    for item in store.all(COLLECTION):
        raw = str(item.get("id", ""))
        if raw.startswith("REPO-") and raw[5:].isdigit():
            numbers.append(int(raw[5:]))
    return f"REPO-{max(numbers) + 1 if numbers else 1}"


def list_repos(pid: str) -> list[dict[str, Any]]:
    items = reversed(store.all(COLLECTION, pid))
    return [{**item, "role": item.get("role") or "backend",
             "system": item.get("system") or item.get("name", "")} for item in items]


def get_repo(pid: str, repo_id: str) -> dict[str, Any]:
    doc = store.get(COLLECTION, repo_id, pid)
    if not doc:
        raise HTTPException(404, f"仓库不存在: {repo_id}")
    doc.setdefault("role", "backend")
    doc.setdefault("system", doc.get("name", ""))
    return doc


def update_profile(pid: str, repo_id: str, raw: dict[str, Any]) -> dict[str, Any]:
    """保存仓库的扫描画像（scan_profile，P1 去硬编码）。"""
    from scanners import profile as profile_mod

    repo = get_repo(pid, repo_id)
    try:
        repo["scanProfile"] = profile_mod.validate_profile(raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    store.put(COLLECTION, repo["id"], repo)
    return repo


def resource_names_for(pid: str) -> dict[str, str]:
    """项目级资源中文词典：各仓库 scanProfile.resourceCn 的合并（后者覆盖前者）。"""
    from scanners import profile as profile_mod

    names: dict[str, str] = {}
    for r in list_repos(pid):
        names.update(profile_mod.from_repo(r).resource_cn)
    return names


def create_repo(pid: str, *, name: str, url: str, branch: str, actor: str,
                role: str = "backend", system: str = "") -> dict[str, Any]:
    """登记仓库。role 区分前后端（影响分析与联动依赖它）；system 是所属系统名（默认=仓库名）。"""
    url = validate_url(url)
    clean = name.strip()
    if not clean:
        raise HTTPException(400, "仓库名称不能为空")
    if role not in ROLES:
        raise HTTPException(400, f"仓库角色必须是 {' / '.join(ROLES)}")
    for existing in store.all(COLLECTION, pid):
        if existing.get("name") == clean:
            raise HTTPException(409, f"同名仓库已存在: {clean}")
    doc = {
        "id": _next_id(), "projectId": pid, "name": clean, "url": url,
        "branch": branch.strip() or "main",
        "role": role, "system": (system.strip() or clean)[:60],
        "path": str(target_path(pid, clean)), "status": "未克隆",
        "commit": "", "error": "", "sizeMb": 0,
        "createdBy": actor, "createdAt": now_label(), "lastSyncAt": "",
    }
    store.put(COLLECTION, doc["id"], doc)
    return doc


def _git_env() -> dict[str, str]:
    """git 执行环境：强制 HTTP/1.1 并绕过本机代理（代理对 github.com 的 HTTP2 有兼容问题）。"""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}  # 不交互等待凭证，失败即报错
    # 绕过代理：许多本地代理对 git 的 HTTP/2 智能协议支持不佳（HTTP2 framing / 502）
    env.pop("HTTP_PROXY", None)
    env.pop("HTTPS_PROXY", None)
    env.pop("http_proxy", None)
    env.pop("https_proxy", None)
    return env


def _git(*args: str, timeout: int = GIT_TIMEOUT, cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "http.version=HTTP/1.1", *args],
        capture_output=True, text=True, timeout=timeout, cwd=cwd,
        env=_git_env(),
    )


def _head(path: Path) -> str:
    try:
        proc = _git("-C", str(path), "rev-parse", "--short", "HEAD")
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        return ""


def _size_mb(path: Path) -> int:
    total = 0
    for root, _dirs, names in os.walk(path):
        if "/.git/" in root + "/":
            continue
        for name in names:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
    return round(total / (1024 * 1024))


def _bind_project(pid: str, repo: dict[str, Any]) -> None:
    """克隆成功后把路径绑定到项目（变更影响页自动带出），并回填仓库地址。"""
    with SessionLocal() as db:
        project = db.get(Project, pid)
        if project:
            project.repo_path = repo["path"]
            if not (project.repo_url or "").strip():
                project.repo_url = repo["url"]
            db.commit()


# ---------------------------------------------------------------- 任务执行器
def clone_executor(task: dict, report) -> str:
    pid = task["projectId"]
    repo = get_repo(pid, str((task.get("payload") or {}).get("repoId")))
    url, branch, dest = repo["url"], repo["branch"], Path(repo["path"])
    report(10, f"开始克隆 {url}（分支 {branch}）→ {dest}")
    repo["status"] = "克隆中"
    store.put(COLLECTION, repo["id"], repo)

    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and any(dest.iterdir()):
        # 已存在内容时只能通过「重新克隆」显式覆盖：先移到回收目录，失败可恢复
            backup = dest.with_name(dest.name + f".old-{int(__import__('time').time())}")
            dest.rename(backup)
            report(20, f"目标目录已有内容，已备份到 {backup.name}")
        proc = _git("clone", "--depth", "1", "--branch", branch, url, str(dest), timeout=CLONE_TIMEOUT)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "git clone 失败").strip()[:400])
    except subprocess.TimeoutExpired as exc:
        _fail(repo, f"克隆超时（>{CLONE_TIMEOUT}s）")
        raise RuntimeError(f"克隆超时（>{CLONE_TIMEOUT}s）") from exc
    except Exception as exc:  # noqa: BLE001 —— 失败状态必须落库，便于前端看到原因
        _fail(repo, str(exc))
        raise

    report(90, "克隆完成，读取提交信息")
    repo.update({
        "status": "已就绪", "commit": _head(dest), "sizeMb": _size_mb(dest),
        "error": "", "lastSyncAt": now_label(),
    })
    store.put(COLLECTION, repo["id"], repo)
    _bind_project(pid, repo)
    return f"已克隆到 {dest}（{repo['commit'] or '未知提交'}，{repo['sizeMb']}MB）"


def _parse_name_status(text: str) -> tuple[set[str], set[str]]:
    """解析 git diff --name-status 输出 → (变更文件, 删除文件)。

    R(改名) 记为 旧路径删除 + 新路径变更；M/A/T 为变更；D 为删除。"""
    changed: set[str] = set()
    deleted: set[str] = set()
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0]
        if code.startswith("R") and len(parts) >= 3:
            deleted.add(parts[1])
            changed.add(parts[2])
        elif code == "D":
            deleted.add(parts[1])
        elif code[0] in ("M", "A", "T"):
            changed.add(parts[1])
    return changed, deleted


def _changed_files(dest: Path) -> tuple[set[str], set[str]] | None:
    """fetch 之后、reset 之前计算 HEAD→FETCH_HEAD 的变更集（浅克隆两侧 tree 都在）。
    None = 无法计算（调用方全量兜底）。"""
    proc = _git("-C", str(dest), "diff", "--name-status", "HEAD", "FETCH_HEAD")
    if proc.returncode != 0:
        return None
    return _parse_name_status(proc.stdout)


# 变更集超过该阈值时增量不划算，直接全量重扫
RESCAN_FULL_THRESHOLD = 500


def _rescan_after_sync(pid: str, repo: dict[str, Any],
                       diff: tuple[set[str], set[str]] | None) -> str:
    """sync 后的自动重扫（增量链路闭环）：
    有变更集且插件支持 → 增量扫描（失效结论标 stale）；否则全量兜底。
    重扫失败不回滚已完成的同步，失败原因写入仓库 lastScan。"""
    from .config import settings
    from scanners import registry as scanner_registry
    from scanners.results import ScanResult, ScanWarning

    root = Path(repo["path"])
    if diff is not None and not diff[0] and not diff[1]:
        return "无文件变更，跳过重扫"
    plugins = scanner_registry.detect_for(root, repo.get("role") or "")
    if not plugins:
        return "无扫描器命中，未重扫"
    dsn = str(settings.database_url)
    full = diff is None or (len(diff[0]) + len(diff[1])) > RESCAN_FULL_THRESHOLD
    results: list[ScanResult] = []
    for p in plugins:
        if not full and p.scan_changed is not None:
            try:
                results.append(p.scan_changed(root, pid, dsn, repo, diff[0], diff[1]))
                continue
            except Exception as exc:  # noqa: BLE001 —— 单插件失败不影响其余
                results.append(ScanResult(
                    plugin=p.key, ok=False, summary=f"增量重扫失败：{str(exc)[:200]}",
                    warnings=[ScanWarning(message=f"{type(exc).__name__}: {exc}")]))
                continue
        r = scanner_registry.run_scan(p, root, pid, dsn, repo)
        if full and diff is not None:
            r.summary = f"变更集过大，全量重扫：{r.summary}"
        elif full:
            r.summary = f"无法计算变更集，全量重扫：{r.summary}"
        elif p.scan_changed is None:
            r.summary = f"插件不支持增量，全量重扫：{r.summary}"
        results.append(r)
    return "；".join(f"[{r.plugin}] {r.summary}" for r in results)


def sync_executor(task: dict, report) -> str:
    pid = task["projectId"]
    repo = get_repo(pid, str((task.get("payload") or {}).get("repoId")))
    dest = Path(repo["path"])
    if not dest.exists():
        raise RuntimeError(f"本地目录不存在：{dest}（请先克隆）")
    report(30, f"拉取 {repo['branch']} 最新提交")
    diff: tuple[set[str], set[str]] | None = None
    try:
        fetch = _git("-C", str(dest), "fetch", "--depth", "1", "origin", repo["branch"], timeout=CLONE_TIMEOUT)
        if fetch.returncode != 0:
            raise RuntimeError((fetch.stderr or "git fetch 失败").strip()[:400])
        diff = _changed_files(dest)  # 必须在 reset 之前算（reset 后 HEAD 即新提交）
        reset = _git("-C", str(dest), "reset", "--hard", "FETCH_HEAD")
        if reset.returncode != 0:
            raise RuntimeError((reset.stderr or "git reset 失败").strip()[:400])
    except subprocess.TimeoutExpired as exc:
        _fail(repo, "同步超时")
        raise RuntimeError("同步超时") from exc
    except Exception as exc:  # noqa: BLE001
        _fail(repo, str(exc))
        raise
    repo.update({"status": "已就绪", "commit": _head(dest), "error": "",
                 "lastSyncAt": now_label(), "sizeMb": _size_mb(dest)})
    store.put(COLLECTION, repo["id"], repo)
    _bind_project(pid, repo)

    report(80, "同步完成，按变更集触发增量重扫")
    try:
        scan_msg = _rescan_after_sync(pid, repo, diff)
        repo["lastScan"] = {"ok": True, "summary": scan_msg, "at": now_label()}
    except Exception as exc:  # noqa: BLE001 —— 重扫失败不回滚已完成的同步
        scan_msg = f"重扫失败：{str(exc)[:200]}"
        repo["lastScan"] = {"ok": False, "summary": scan_msg, "at": now_label()}
    store.put(COLLECTION, repo["id"], repo)
    return f"已同步到 {repo['commit'] or '未知提交'}；{scan_msg}"


def _fail(repo: dict[str, Any], message: str) -> None:
    repo.update({"status": "失败", "error": str(message)[:400]})
    store.put(COLLECTION, repo["id"], repo)


task_runner.register("repo_clone", clone_executor)
task_runner.register("repo_sync", sync_executor)