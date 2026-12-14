"""代码覆盖率：隔离服务配置、报告归一化、方法映射、接口链路与工程基线。

本模块只处理“配置/数据/映射”，Docker 生命周期在 coverage_runtime.py。P0 边界：
- Java 使用 JaCoCo XML，Python 使用 coverage.py JSON；也接受平台归一化 JSON；
- 覆盖率运行由平台启动隔离服务，不使用外部预先启动的采集地址；
- 无法唯一映射的方法只进入服务整体，不强行计入接口链路；
- 没有报告时返回“未采集”，不构造 0% 覆盖率。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable

from fastapi import HTTPException
from sqlalchemy import select

from . import api_assets, callgraph as cg, crypto, repos as repos_service
from .db import SessionLocal
from .logic import now_label, uid
from .models import Project
from .store import store
from .trace_models import TraceApi, TraceCodeArtifact

TARGETS = "coverageTargets"
RUNS = "coverageRuns"
REPORTS = "coverageReports"
BASELINES = "coverageBaselines"
LANGUAGES = {"java", "python"}
DEPENDENCY_KINDS = {"postgres", "mysql", "redis", "rabbitmq", "kafka"}
DEPENDENCY_IMAGES = {
    # 使用可预加载的固定版本；镜像不存在时容器启动阶段会明确失败。
    "postgres": "postgres:16",
    "mysql": "mysql:8.0",
    "redis": "redis:7",
    "rabbitmq": "rabbitmq:3-management",
    "kafka": "apache/kafka:3.8.0",
}
DEPENDENCY_PORTS = {"postgres": 5432, "mysql": 3306, "redis": 6379, "rabbitmq": 5672, "kafka": 9092}
MAX_REPORT_BYTES = 20 * 1024 * 1024
MAX_CHAIN_DEPTH = 8
MAX_CHAIN_NODES = 2000
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,127}$")
_SECRET_MASK = "********"


def _repo(pid: str, repo_id: str) -> dict[str, Any]:
    if not repo_id:
        raise HTTPException(400, "请选择已登记仓库")
    repo = repos_service.get_repo(pid, repo_id)
    if not repo:
        raise HTTPException(404, f"仓库不存在：{repo_id}")
    return repo


def _repo_root(pid: str, repo_id: str, *, ready: bool = False) -> tuple[dict[str, Any], Path]:
    repo = _repo(pid, repo_id)
    if ready and repo.get("status") != "已就绪":
        raise HTTPException(400, "该仓库未就绪：请先在「仓库接入」完成克隆")
    root = Path(repo.get("path") or "")
    if ready and not root.is_dir():
        raise HTTPException(400, f"仓库目录不存在：{root}")
    return repo, root


def _safe_repo_rel(root: Path, rel: str, label: str, *, file_required: bool = False) -> str:
    text = str(rel or "").strip().replace("\\", "/")
    if not text:
        raise HTTPException(400, f"{label}不能为空")
    if text.startswith("/") or re.match(r"^[A-Za-z]:/", text) or ".." in Path(text).parts:
        raise HTTPException(400, f"{label}必须位于已登记仓库内")
    root_resolved = root.resolve()
    target = (root_resolved / text).resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise HTTPException(400, f"{label}超出仓库范围")
    if file_required and target.exists() and not target.is_file():
        raise HTTPException(400, f"{label}不是文件：{text}")
    return text


def _validate_command(command: Any) -> list[str]:
    if not isinstance(command, list) or not command:
        raise HTTPException(400, "启动命令必须是非空数组（可执行文件 + 参数）")
    result: list[str] = []
    for item in command:
        if not isinstance(item, str) or not item.strip():
            raise HTTPException(400, "启动命令的每一项都必须是非空字符串")
        result.append(item)
    return result


def _validate_env(env: Any) -> tuple[list[dict[str, Any]], str]:
    if env in (None, ""):
        return [], ""
    if not isinstance(env, list):
        raise HTTPException(400, "环境变量必须是数组")
    clear: list[dict[str, Any]] = []
    secrets: dict[str, str] = {}
    seen: set[str] = set()
    for item in env:
        if not isinstance(item, dict):
            raise HTTPException(400, "环境变量项必须是对象")
        key = str(item.get("key") or "").strip()
        if not _KEY_RE.match(key):
            raise HTTPException(400, f"环境变量名非法：{key or '空'}")
        if key in seen:
            raise HTTPException(400, f"环境变量重复：{key}")
        seen.add(key)
        secret = bool(item.get("secret"))
        value = str(item.get("value") or "")
        if secret:
            if value and value != _SECRET_MASK:
                secrets[key] = value
            clear.append({"key": key, "secret": True, "value": _SECRET_MASK})
        else:
            clear.append({"key": key, "secret": False, "value": value})
    return clear, crypto.encrypt_json(secrets) if secrets else ""


def _public_env(env: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"key": item.get("key"), "secret": bool(item.get("secret")),
             "value": _SECRET_MASK if item.get("secret") else item.get("value", ""),
             "hasValue": item.get("secret") and item.get("value") == _SECRET_MASK}
            for item in env or []]


def _validate_dependencies(pid: str, repo_id: str, deps: Any) -> list[dict[str, Any]]:
    if not deps:
        return []
    if not isinstance(deps, list):
        raise HTTPException(400, "数据依赖必须是数组")
    _, root = _repo_root(pid, repo_id, ready=False)
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(deps, start=1):
        if not isinstance(item, dict):
            raise HTTPException(400, "数据依赖项必须是对象")
        dep_id = str(item.get("id") or f"dep-{index}").strip()
        if not re.match(r"^[A-Za-z0-9_-]{1,40}$", dep_id):
            raise HTTPException(400, f"数据依赖 id 非法：{dep_id}")
        if dep_id in seen:
            raise HTTPException(400, f"数据依赖 id 重复：{dep_id}")
        seen.add(dep_id)
        kind = str(item.get("kind") or "").lower()
        if kind not in DEPENDENCY_KINDS:
            raise HTTPException(400, f"P0 不支持该数据依赖类型：{kind or '空'}")
        init_files = []
        for rel in item.get("initSqlFiles") or []:
            init_files.append(_safe_repo_rel(root, str(rel), "初始化 SQL", file_required=True))
        topics = [str(t).strip() for t in (item.get("topics") or []) if str(t).strip()]
        if topics and kind != "kafka":
            raise HTTPException(400, "只有 Kafka 依赖可以配置初始化 Topic")
        result.append({
            "id": dep_id, "kind": kind, "database": str(item.get("database") or ""),
            "initSqlFiles": init_files, "topics": topics,
            "image": DEPENDENCY_IMAGES[kind],
        })
    return result


def _public_target(doc: dict[str, Any]) -> dict[str, Any]:
    item = {k: v for k, v in doc.items() if k not in {"secretEnv"}}
    item["env"] = _public_env(doc.get("env") or [])
    item["hasSecrets"] = bool(doc.get("secretEnv"))
    return item


def _target_from_body(pid: str, body: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    repo_id = str(body.get("repoId") or (existing or {}).get("repoId") or "")
    repo, root = _repo_root(pid, repo_id, ready=False)
    name = str(body.get("name") or "").strip()
    service = str(body.get("service") or "").strip()
    if not name or not service:
        raise HTTPException(400, "名称与服务不能为空")
    language = str(body.get("language") or "java").lower()
    if language not in LANGUAGES:
        raise HTTPException(400, "语言仅支持 java / python")
    dockerfile = _safe_repo_rel(root, str(body.get("dockerfile") or "Dockerfile"), "Dockerfile", file_required=True)
    context = _safe_repo_rel(root, str(body.get("context") or "."), "构建上下文")
    command = _validate_command(body.get("startCommand"))
    try:
        port = int(body.get("containerPort") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "容器端口必须是数字") from None
    if not 1 <= port <= 65535:
        raise HTTPException(400, "容器端口需在 1–65535 之间")
    health = str(body.get("healthPath") or "/")
    if not health.startswith("/"):
        health = "/" + health
    try:
        ready = int(body.get("readyTimeoutSeconds") or 300)
        build = int(body.get("buildTimeoutSeconds") or 600)
    except (TypeError, ValueError):
        raise HTTPException(400, "超时时间必须是数字") from None
    if not 30 <= ready <= 3600 or not 30 <= build <= 3600:
        raise HTTPException(400, "启动/构建超时需在 30–3600 秒之间")
    env, secret_env = _validate_env(body.get("env"))
    if existing and existing.get("secretEnv") and not secret_env:
        secret_env = existing["secretEnv"]
    elif existing and existing.get("secretEnv") and secret_env:
        # 保留未出现的旧密钥（表单留空不误删）
        try:
            old = crypto.decrypt_json(existing.get("secretEnv"))
            new = crypto.decrypt_json(secret_env)
            secret_env = crypto.encrypt_json({**old, **new})
        except Exception:  # noqa: BLE001 —— 旧密文损坏时以本次输入为准
            pass
    deps = _validate_dependencies(pid, repo_id, body.get("dataDependencies"))
    source_root = str(body.get("sourceRoot") or "").strip()
    class_files = str(body.get("classFilesPath") or "").strip()
    if language == "python" and not source_root:
        source_root = "/app"
    if language == "java" and not class_files:
        raise HTTPException(400, "Java 隔离服务必须填写容器内类文件目录（classFilesPath）")
    if language == "python" and not source_root.startswith("/") and not source_root.startswith("."):
        raise HTTPException(400, "Python 源码根目录需为容器内绝对路径或相对工作目录")
    doc = dict(existing or {})
    doc.update({
        "id": doc.get("id") or uid("CVT"), "projectId": pid, "name": name, "service": service,
        "repoId": repo_id, "repoName": repo.get("name", ""), "language": language,
        "dockerfile": dockerfile, "context": context, "startCommand": command,
        "containerPort": port, "healthPath": health,
        "readyTimeoutSeconds": ready, "buildTimeoutSeconds": build,
        "sourceRoot": source_root, "classFilesPath": class_files,
        "env": env, "secretEnv": secret_env, "dataDependencies": deps,
        "enabled": bool(body.get("enabled", (existing or {}).get("enabled", False))),
        "updatedAt": now_label(),
    })
    doc.setdefault("createdAt", now_label())
    return doc


def list_targets(pid: str) -> list[dict[str, Any]]:
    return [_public_target(item) for item in store.all(TARGETS, pid)]


def get_target(pid: str, target_id: str) -> dict[str, Any]:
    item = store.get(TARGETS, target_id, pid)
    if not item:
        raise HTTPException(404, f"隔离服务不存在：{target_id}")
    return item


def public_target(pid: str, target_id: str) -> dict[str, Any]:
    return _public_target(get_target(pid, target_id))


def save_target(pid: str, body: dict[str, Any], target_id: str = "") -> dict[str, Any]:
    existing = get_target(pid, target_id) if target_id else None
    doc = _target_from_body(pid, body, existing)
    store.put(TARGETS, doc["id"], doc)
    return _public_target(doc)


def delete_target(pid: str, target_id: str) -> dict[str, Any]:
    get_target(pid, target_id)
    store.delete(TARGETS, target_id)
    return {"deleted": 1}


def set_target_enabled(pid: str, target_id: str, enabled: bool) -> dict[str, Any]:
    doc = get_target(pid, target_id)
    doc["enabled"] = bool(enabled)
    doc["updatedAt"] = now_label()
    store.put(TARGETS, target_id, doc)
    return _public_target(doc)


def target_secrets(doc: dict[str, Any]) -> dict[str, str]:
    try:
        return crypto.decrypt_json(doc.get("secretEnv")) if doc.get("secretEnv") else {}
    except Exception:  # noqa: BLE001
        return {}


def docker_status() -> dict[str, Any]:
    binary = shutil.which("docker")
    if not binary:
        return {"available": False, "version": "", "error": "未找到 docker 命令"}
    try:
        proc = subprocess.run([binary, "version", "--format", "{{.Server.Version}}"],
                              capture_output=True, text=True, timeout=10)
        if proc.returncode:
            return {"available": False, "version": "", "error": (proc.stderr or "Docker 不可用")[-500:]}
        return {"available": True, "version": proc.stdout.strip(), "error": ""}
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "version": "", "error": f"{type(exc).__name__}: {exc}"}


def check_target(pid: str, target_id: str) -> dict[str, Any]:
    doc = get_target(pid, target_id)
    _, root = _repo_root(pid, doc["repoId"], ready=True)
    problems: list[str] = []
    for key, label, is_dir in (("dockerfile", "Dockerfile", False), ("context", "构建上下文", True)):
        try:
            rel = _safe_repo_rel(root, str(doc.get(key) or ""), label, file_required=not is_dir)
            path = root / rel
            if is_dir and not path.is_dir():
                problems.append(f"{label}不存在：{rel}")
            if not is_dir and not path.is_file():
                problems.append(f"{label}不存在：{rel}")
        except HTTPException as exc:
            problems.append(str(exc.detail))
    for dep in doc.get("dataDependencies") or []:
        for rel in dep.get("initSqlFiles") or []:
            try:
                rel = _safe_repo_rel(root, rel, "初始化 SQL", file_required=True)
                if not (root / rel).is_file():
                    problems.append(f"初始化 SQL 不存在：{rel}")
            except HTTPException as exc:
                problems.append(str(exc.detail))
    docker = docker_status()
    if not docker["available"]:
        problems.append(f"Docker 不可用：{docker['error']}")
    return {"ok": not problems, "problems": problems, "docker": docker}


# ------------------------------------------------------------------ 报告解析
def _line_counter(node: ET.Element, kind: str = "LINE") -> tuple[int, int]:
    for child in node.findall("counter"):
        if child.get("type") == kind:
            return int(child.get("covered") or 0), int(child.get("missed") or 0)
    return 0, 0


def _norm_path(path: str) -> str:
    return str(path or "").replace("\\", "/").lstrip("./")


def _method(name: str, file: str, klass: str, line: int, covered: int, missed: int,
            rid: str = "") -> dict[str, Any]:
    return {
        "id": rid or (f"{klass}#{name}" if klass else f"{file}::{name}"),
        "name": name, "file": file, "klass": klass, "line": int(line or 0),
        "lines": {"covered": int(covered), "total": int(covered + missed)},
        "covered": covered > 0,
    }


def parse_jacoco_xml(text: str, service: str = "") -> dict[str, Any]:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"JaCoCo XML 解析失败：{exc}") from exc
    if root.tag != "report":
        raise ValueError("不是有效的 JaCoCo XML（缺少 report 根节点）")
    overall_covered, overall_missed = _line_counter(root)
    files: dict[str, dict[str, Any]] = {}
    methods: list[dict[str, Any]] = []
    for package in root.findall("package"):
        pkg = (package.get("name") or "").strip("/")
        source_lines: dict[str, list[int]] = {}
        source_statuses: dict[str, dict[str, str]] = {}
        for source in package.findall("sourcefile"):
            sname = source.get("name") or ""
            fpath = f"{pkg}/{sname}" if pkg else sname
            covered_lines = []
            statuses: dict[str, str] = {}
            for line in source.findall("line"):
                nr = int(line.get("nr") or 0)
                ci = int(line.get("ci") or 0)
                mi = int(line.get("mi") or 0)
                cb = int(line.get("cb") or 0)
                mb = int(line.get("mb") or 0)
                if ci > 0:
                    covered_lines.append(nr)
                # JaCoCo 口径：全绿=无 missed instruction/branch；黄=部分命中；红=未命中。
                if ci == 0:
                    status = "uncovered"
                elif mi == 0 and mb == 0:
                    status = "covered"
                else:
                    status = "partial"
                statuses[str(nr)] = status
            source_lines[sname] = covered_lines
            source_statuses[sname] = statuses
            files[fpath] = {
                "path": fpath, "sourceFile": sname,
                "lines": {"covered": len(covered_lines), "total": len(source.findall("line")),
                          "coveredLines": covered_lines, "lineStatuses": statuses},
                "methods": [],
            }
        for clazz in package.findall("class"):
            class_name = clazz.get("name") or ""
            short = class_name.rsplit("/", 1)[-1].rsplit(".", 1)[-1]
            sname = clazz.get("sourcefilename") or f"{short}.java"
            fpath = f"{pkg}/{sname}" if pkg else sname
            bucket = files.setdefault(fpath, {
                "path": fpath, "sourceFile": sname,
                "lines": {"covered": 0, "total": 0, "coveredLines": source_lines.get(sname, []),
                          "lineStatuses": source_statuses.get(sname, {})},
                "methods": [],
            })
            for method in clazz.findall("method"):
                covered, missed = _line_counter(method)
                item = _method(method.get("name") or "", fpath, short,
                               int(method.get("line") or 0), covered, missed,
                               f"{class_name}#{method.get('name') or ''}")
                bucket["methods"].append(item)
                methods.append(item)
    method_covered = sum(1 for item in methods if item["covered"])
    return {
        "service": service, "language": "java", "format": "jacoco-xml",
        "overall": {"lines": {"covered": overall_covered, "total": overall_covered + overall_missed},
                    "methods": {"covered": method_covered, "total": len(methods)}},
        "files": list(files.values()), "methods": methods,
    }


def parse_coverage_json(text: str, service: str = "") -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"coverage.py JSON 解析失败：{exc}") from exc
    if not isinstance(data, dict) or "files" not in data:
        raise ValueError("不是有效的 coverage.py JSON（缺少 files）")
    totals = data.get("totals") or {}
    files = []
    methods: list[dict[str, Any]] = []
    for raw_path, item in (data.get("files") or {}).items():
        path = _norm_path(raw_path)
        summary = item.get("summary") or {}
        covered_lines = [int(n) for n in (item.get("executed_lines") or [])]
        missing_lines = [int(n) for n in (item.get("missing_lines") or [])]
        total = int(summary.get("num_statements") or (len(covered_lines) + len(missing_lines)))
        covered = int(summary.get("covered_lines") or len(covered_lines))
        statuses = {str(n): "covered" for n in covered_lines}
        for n in missing_lines:
            statuses[str(n)] = "partial" if n in covered_lines else "uncovered"
        bucket = {"path": path, "sourceFile": path.rsplit("/", 1)[-1],
                  "lines": {"covered": covered, "total": total,
                            "coveredLines": sorted(covered_lines), "lineStatuses": statuses},
                  "methods": []}
        for name, fn in (item.get("functions") or {}).items():
            fn_summary = fn.get("summary") or {}
            fn_covered = int(fn_summary.get("covered_lines") or len(fn.get("executed_lines") or []))
            fn_total = int(fn_summary.get("num_statements") or
                           (len(fn.get("executed_lines") or []) + len(fn.get("missing_lines") or [])))
            first = min([int(n) for n in (fn.get("executed_lines") or []) + (fn.get("missing_lines") or [])] or [0])
            item_m = _method(str(name), path, "", first, fn_covered, max(0, fn_total - fn_covered),
                             f"{path}::{name}")
            bucket["methods"].append(item_m)
            methods.append(item_m)
        files.append(bucket)
    covered = int(totals.get("covered_lines") or sum(f["lines"]["covered"] for f in files))
    total = int(totals.get("num_statements") or sum(f["lines"]["total"] for f in files))
    return {
        "service": service, "language": "python", "format": "coverage-json",
        "overall": {"lines": {"covered": covered, "total": total},
                    "methods": {"covered": sum(1 for m in methods if m["covered"]), "total": len(methods)}},
        "files": files, "methods": methods,
    }


def parse_normalized_json(text: str, service: str = "") -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"归一化 JSON 解析失败：{exc}") from exc
    if not isinstance(data, dict) or "files" not in data:
        raise ValueError("归一化 JSON 缺少 files")
    files = list(data.get("files") or [])
    for item in files:
        line_info = item.setdefault("lines", {})
        if not line_info.get("lineStatuses"):
            line_info["lineStatuses"] = {str(n): "covered" for n in line_info.get("coveredLines") or []}
    methods = [m for f in files for m in (f.get("methods") or [])]
    overall = data.get("overall") or {}
    if not overall.get("lines"):
        total = sum(int((f.get("lines") or {}).get("total") or 0) for f in files)
        covered = sum(int((f.get("lines") or {}).get("covered") or 0) for f in files)
        overall["lines"] = {"covered": covered, "total": total}
    if not overall.get("methods"):
        overall["methods"] = {"covered": sum(1 for m in methods if m.get("covered")),
                              "total": len(methods)}
    return {"service": service, "language": data.get("language") or "",
            "format": "normalized-json", "overall": overall, "files": files, "methods": methods}


def parse_report(text: str, fmt: str, service: str = "") -> dict[str, Any]:
    if fmt == "jacoco-xml":
        return parse_jacoco_xml(text, service)
    if fmt == "coverage-json":
        return parse_coverage_json(text, service)
    if fmt == "normalized-json":
        return parse_normalized_json(text, service)
    raise ValueError(f"不支持的覆盖率报告格式：{fmt}")


def merge_reports(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    items = [item for item in reports if item]
    line_c = sum(int((item.get("overall", {}).get("lines") or {}).get("covered") or 0) for item in items)
    line_t = sum(int((item.get("overall", {}).get("lines") or {}).get("total") or 0) for item in items)
    m_c = sum(int((item.get("overall", {}).get("methods") or {}).get("covered") or 0) for item in items)
    m_t = sum(int((item.get("overall", {}).get("methods") or {}).get("total") or 0) for item in items)
    return {"lines": {"covered": line_c, "total": line_t, "ratio": round(line_c / line_t, 4) if line_t else 0.0},
            "methods": {"covered": m_c, "total": m_t, "ratio": round(m_c / m_t, 4) if m_t else 0.0},
            "services": len(items)}


# ------------------------------------------------------------------ 方法映射
def _short_klass(value: str) -> str:
    return str(value or "").rsplit("$", 1)[0].rsplit(".", 1)[-1].rsplit("/", 1)[-1]


def build_callgraph_index(methods: dict[str, dict[str, Any]]) -> dict[str, Any]:
    by_key: dict[tuple[str, str, str], list[str]] = {}
    by_file_name: dict[tuple[str, str], list[str]] = {}
    for mid, method in methods.items():
        file = str(method.get("file") or "")
        base = file.rsplit("/", 1)[-1]
        name = str(method.get("name") or "")
        klass = _short_klass(method.get("klass") or mid.split("#", 1)[0])
        by_key.setdefault((base, klass, name), []).append(mid)
        by_file_name.setdefault((file, name), []).append(mid)
        # Python qualname：file::Class.method 也允许按末段匹配
        if "::" in mid:
            by_file_name.setdefault((file, mid.rsplit(".", 1)[-1]), []).append(mid)
    return {"byKey": by_key, "byFileName": by_file_name}


def _pick_candidate(ids: list[str], methods: dict[str, dict[str, Any]], line: int) -> str:
    if len(ids) == 1:
        return ids[0]
    if not ids:
        return ""
    return min(ids, key=lambda mid: abs(int(methods[mid].get("line") or 0) - int(line or 0)))


def _item_status(item: dict[str, Any]) -> str:
    lines = item.get("lines") or {}
    covered = int(lines.get("covered") or 0)
    total = int(lines.get("total") or 0)
    if covered <= 0:
        return "uncovered"
    if total > 0 and covered < total:
        return "partial"
    return "covered" if item.get("covered", True) else "uncovered"


def _line_status_map(reports: Iterable[dict[str, Any]], file: str) -> dict[str, str]:
    for report in reports:
        for item in report.get("files") or []:
            if _same_file(str(item.get("path") or ""), file):
                return {str(k): str(v) for k, v in ((item.get("lines") or {}).get("lineStatuses") or {}).items()}
    return {}


def _line_based_method_status(reports: Iterable[dict[str, Any]], file: str,
                              start: int, end: int) -> str:
    statuses = _line_status_map(reports, file)
    values = [statuses.get(str(n)) for n in range(int(start or 0), int(end or start or 0) + 1)]
    values = [value for value in values if value in {"covered", "partial", "uncovered"}]
    if not values:
        return ""
    if all(value == "covered" for value in values):
        return "covered"
    if all(value == "uncovered" for value in values):
        return "uncovered"
    return "partial"


def map_report_to_callgraph_status(report: dict[str, Any], methods: dict[str, dict[str, Any]]
                                   ) -> tuple[set[str], set[str], set[str], list[dict[str, Any]]]:
    """返回 (报告包含的方法, 全覆方法, 部分覆盖方法, 未匹配项)。"""
    index = build_callgraph_index(methods)
    reported: set[str] = set()
    covered: set[str] = set()
    partial: set[str] = set()
    unmatched: list[dict[str, Any]] = []
    for item in report.get("methods") or []:
        file = _norm_path(item.get("file") or "")
        base = file.rsplit("/", 1)[-1]
        name = str(item.get("name") or "")
        klass = _short_klass(item.get("klass") or "")
        line = int(item.get("line") or 0)
        mid = str(item.get("id") or "")
        if mid in methods:
            target = mid
        else:
            candidates = list(index["byKey"].get((base, klass, name), [])) if klass else []
            if not candidates:
                candidates = list(index["byFileName"].get((file, name), []))
            if not candidates and "::" in mid:
                candidates = [m for m in methods if m == mid or m.endswith("::" + name)]
            target = _pick_candidate(candidates, methods, line)
        if not target:
            unmatched.append(item)
            continue
        reported.add(target)
        status = _item_status(item)
        if status == "covered":
            covered.add(target)
        elif status == "partial":
            partial.add(target)
    return reported, covered, partial, unmatched


def map_report_to_callgraph(report: dict[str, Any], methods: dict[str, dict[str, Any]]
                            ) -> tuple[set[str], set[str], list[dict[str, Any]]]:
    """兼容旧调用：把部分覆盖并入“被覆盖”集合。"""
    reported, covered, partial, unmatched = map_report_to_callgraph_status(report, methods)
    return reported, covered | partial, unmatched


def merge_method_sets(reports: Iterable[tuple[dict[str, Any], dict[str, dict[str, Any]]]]
                      ) -> tuple[set[str], set[str]]:
    reported: set[str] = set()
    covered: set[str] = set()
    for report, methods in reports:
        r, c, _ = map_report_to_callgraph(report, methods)
        reported |= r
        covered |= c
    return reported, covered


# ------------------------------------------------------------------ 运行/接口/基线
def get_run(pid: str, run_id: str) -> dict[str, Any]:
    item = store.get(RUNS, run_id, pid)
    if not item:
        raise HTTPException(404, f"覆盖率运行不存在：{run_id}")
    return item


def list_runs(pid: str, limit: int = 30) -> list[dict[str, Any]]:
    items = [item for item in store.all(RUNS, pid) if item.get("projectId") == pid]
    items.sort(key=lambda x: x.get("startedAt", ""), reverse=True)
    return items[:max(1, min(limit, 100))]


def get_baseline(pid: str) -> dict[str, Any] | None:
    return store.get(BASELINES, f"baseline-{pid}", pid)


def save_baseline(pid: str, run: dict[str, Any]) -> dict[str, Any]:
    doc = {
        "id": f"baseline-{pid}", "projectId": pid, "runId": run["id"],
        "targetId": run.get("targetId"), "targetName": run.get("targetSnapshot", {}).get("name"),
        "service": run.get("targetSnapshot", {}).get("service"),
        "image": run.get("build", {}).get("image"), "commit": run.get("targetSnapshot", {}).get("commit"),
        "capturedAt": run.get("finishedAt") or now_label(),
        "overall": run.get("overall") or {},
        "probe": run.get("probe") or {},
    }
    store.put(BASELINES, doc["id"], doc)
    return doc


def report_summary(reports: list[dict[str, Any]]) -> dict[str, Any]:
    merged = merge_reports(reports)
    return {
        "linePercent": round(merged["lines"]["covered"] * 100 / merged["lines"]["total"], 1)
        if merged["lines"]["total"] else 0.0,
        "methodPercent": round(merged["methods"]["covered"] * 100 / merged["methods"]["total"], 1)
        if merged["methods"]["total"] else 0.0,
        "lines": merged["lines"], "methods": merged["methods"],
        "services": merged["services"],
    }


def _entry_for_api(item: dict[str, Any], by_trace_id: dict[str, dict[str, Any]],
                   by_key: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    trace_id = str(item.get("traceId") or "")
    if trace_id:
        return by_trace_id.get(trace_id)
    return by_key.get(api_assets.endpoint_key(str(item.get("method") or ""), str(item.get("path") or "")))


def _trace_entries(pid: str, db: SessionLocal | None = None) -> tuple[list[dict[str, Any]], dict[str, dict], dict[str, dict]]:
    def load(session):
        artifacts = session.scalars(
            select(TraceCodeArtifact).where(TraceCodeArtifact.project_id == pid,
                                            TraceCodeArtifact.status == "active")
        ).all()
        apis = {row.id: row for row in session.scalars(
            select(TraceApi).where(TraceApi.project_id == pid, TraceApi.status == "active")
        ).all()}
        return artifacts, apis

    if db is not None:
        artifacts, apis = load(db)
    else:
        with SessionLocal() as session:
            artifacts, apis = load(session)
    by_trace_id: dict[str, dict[str, Any]] = {}
    by_key: dict[str, dict[str, Any]] = {}
    for row in apis.values():
        entry = {"apiId": row.id, "method": row.method, "path": row.path, "service": row.service,
                 "summary": row.summary, "repo": ""}
        by_trace_id[row.id] = entry
        by_key[api_assets.endpoint_key(row.method, row.path)] = entry
    for artifact in artifacts:
        if not artifact.entry_point or not artifact.api_id or artifact.api_id not in apis:
            continue
        row = apis[artifact.api_id]
        entry = by_trace_id.get(row.id) or {
            "apiId": row.id, "method": row.method, "path": row.path, "service": row.service,
            "summary": row.summary, "repo": "",
        }
        if not entry.get("entryPoint"):
            entry = {**entry, "entryPoint": artifact.entry_point, "repo": artifact.repo,
                     "service": row.service}
        by_trace_id[row.id] = entry
        by_key[api_assets.endpoint_key(row.method, row.path)] = entry
    return list(by_trace_id.values()), by_trace_id, by_key


def endpoint_coverage(pid: str, target: dict[str, Any], reports: list[dict[str, Any]],
                      target_services: set[str] | None = None) -> list[dict[str, Any]]:
    entries, by_trace_id, by_key = _trace_entries(pid)
    api_defs = store.all("apiDefs", pid)
    if not api_defs:
        api_defs = [{"id": e["apiId"], "method": e["method"], "path": e["path"],
                     "summary": e.get("summary", ""), "module": e.get("service", ""),
                     "traceId": e.get("apiId")} for e in entries]
    # 单服务 P0：使用 target 仓库的调用图；entry 的 repo 不匹配时尝试默认图
    default_graph = cg.get_graph(pid, target.get("repoId") or "")
    if not default_graph:
        graphs = cg.list_graphs(pid)
        default_graph = graphs[-1] if graphs else None
    methods = (default_graph or {}).get("methods") or {}
    reported: set[str] = set()
    covered: set[str] = set()
    partial: set[str] = set()
    if methods and reports:
        for report in reports:
            r, c, p, _ = map_report_to_callgraph_status(report, methods)
            reported |= r
            covered |= c
            partial |= p
    result = []
    for item in api_defs:
        entry = _entry_for_api(item, by_trace_id, by_key)
        method, path = str(item.get("method") or "").upper(), str(item.get("path") or "")
        base = {"apiId": item.get("id") or (entry or {}).get("apiId"),
                "method": method, "path": path, "service": item.get("service") or (entry or {}).get("service") or target.get("service"),
                "module": item.get("module") or ""}
        if not entry or not entry.get("entryPoint"):
            result.append({**base, "status": "未绑定实现入口", "missingReason": "接口没有登记实现代码入口",
                           "entryMethod": "", "entryCovered": False, "chainCovered": 0, "chainTotal": 0,
                           "chainRatio": 0.0, "chainTruncated": False, "uncoveredMethods": []})
            continue
        entry_id = entry["entryPoint"]
        entry_method = methods.get(entry_id)
        if not methods:
            result.append({**base, "status": "尚未生成调用图", "missingReason": "请先在调用链页扫描仓库",
                           "entryMethod": entry_id, "entryCovered": False, "chainCovered": 0,
                           "chainTotal": 0, "chainRatio": 0.0, "chainTruncated": False,
                           "uncoveredMethods": []})
            continue
        if not entry_method:
            result.append({**base, "status": "尚未生成调用图", "missingReason": "调用图中没有入口方法，请重新扫描",
                           "entryMethod": entry_id, "entryCovered": False, "chainCovered": 0,
                           "chainTotal": 0, "chainRatio": 0.0, "chainTruncated": False,
                           "uncoveredMethods": []})
            continue
        chain = cg.chain(methods, entry_id, depth=MAX_CHAIN_DEPTH)
        nodes = [node for node in chain.get("nodes") or [] if node["id"] in reported]
        for node in nodes:
            # endLine 在 chain 节点中存在时优先使用；否则单行也可作为保守判断。
            line_status = _line_based_method_status(
                reports, node.get("file", ""), int(node.get("line") or 0),
                int(methods.get(node["id"], {}).get("endLine") or node.get("line") or 0))
            node["status"] = line_status or ("covered" if node["id"] in covered else
                                             "partial" if node["id"] in partial else "uncovered")
            node["covered"] = node["status"] == "covered"
        uncovered = [{"id": n["id"], "name": n["name"], "file": n["file"], "line": n["line"]}
                     for n in nodes if n["status"] == "uncovered"]
        partial_nodes = [{"id": n["id"], "name": n["name"], "file": n["file"], "line": n["line"]}
                         for n in nodes if n["status"] == "partial"]
        total = len(nodes)
        full = sum(1 for n in nodes if n["status"] == "covered")
        some = sum(1 for n in nodes if n["status"] in {"covered", "partial"})
        if not reports:
            status, reason = "未采集", "本次运行没有有效覆盖率报告"
        elif not total:
            status, reason = "未采集", "链路中没有可匹配到报告的方法"
        elif some == 0:
            status, reason = "未覆盖", ""
        elif full == total:
            status, reason = "已覆盖", ""
        else:
            status, reason = "部分覆盖", ""
        entry_node = next((node for node in nodes if node["id"] == entry_id), None)
        entry_status = (entry_node or {}).get("status") or (
            "covered" if entry_id in covered else "partial" if entry_id in partial else "uncovered")
        result.append({
            **base, "status": status, "missingReason": reason, "entryMethod": entry_id,
            "entryFile": entry_method.get("file", ""), "entryLine": entry_method.get("line", 0),
            "entryCovered": entry_status == "covered", "entryStatus": entry_status,
            "chainCovered": full, "chainPartial": len(partial_nodes), "chainHit": some,
            "chainTotal": total,
            "chainRatio": round(some / total, 4) if total else 0.0,
            "chainTruncated": bool(chain.get("truncated")),
            "uncoveredMethods": uncovered[:100],
            "partialMethods": partial_nodes[:100],
        })
    return result


def _method_status_from_reports(run_id: str, file: str, method: dict[str, Any]) -> str:
    """方法级三色：优先按报告的逐行状态统计，旧报告回退方法计数。"""
    start = int(method.get("line") or 0)
    end = int(method.get("endLine") or method.get("line") or 0)
    line_status = _line_based_method_status(_run_reports(run_id), file, start, end)
    if line_status:
        return line_status
    name = str(method.get("name") or "")
    for report in _run_reports(run_id):
        for item in report.get("methods") or []:
            item_id = str(item.get("id") or "")
            same_name = str(item.get("name") or "") == name
            same_file = _same_file(str(item.get("file") or ""), file)
            if (item_id and item_id == str(method.get("id"))) or (same_name and same_file):
                return _item_status(item)
    return ""


def run_source(pid: str, run_id: str, file: str, method_id: str = "") -> dict[str, Any]:
    run = get_run(pid, run_id)
    target = get_target(pid, run["targetId"])
    repo, root = _repo_root(pid, target["repoId"], ready=True)
    from .codeviews import safe_join
    path = safe_join(root, file)
    if path.stat().st_size > 2 * 1024 * 1024:
        raise HTTPException(400, "文件过大，无法在线查看（>2MB）")
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    truncated = len(lines) > 2000
    shown = lines[:2000]
    graph = cg.get_graph(pid, target["repoId"]) or {}
    methods = graph.get("methods") or {}
    method = methods.get(method_id)
    if method_id and not method:
        return {
            "runId": run_id, "file": file, "language": path.suffix.lstrip("."),
            "lines": [], "startLine": 1, "endLine": 0, "coveredLines": [],
            "method": None, "truncated": False, "missingReason": "调用图中没有该方法",
            "sourceVersion": "current-repo", "collectedAt": run.get("finishedAt") or "",
        }
    start = int(method.get("line") or 1) if method else 1
    end = int(method.get("endLine") or method.get("line") or len(shown)) if method else len(shown)
    covered_lines: set[int] = set()
    line_statuses: dict[str, str] = {}
    matched_report = False
    for report in _run_reports(run_id):
        for item in report.get("files") or []:
            if not _same_file(str(item.get("path") or ""), file):
                continue
            matched_report = True
            line_info = item.get("lines") or {}
            covered_lines.update(int(n) for n in line_info.get("coveredLines") or [])
            line_statuses.update({str(k): str(v) for k, v in (line_info.get("lineStatuses") or {}).items()})
            break
    precise = bool(line_statuses)
    method_status = _method_status_from_reports(run_id, file, method) if method else ""
    end = min(end, len(shown))
    start = max(1, min(start, len(shown) + 1))
    # 旧报告没有 lineStatuses：按方法级覆盖状态兜底，保证方法节点与代码颜色一致。
    if matched_report and not precise:
        if method_status == "uncovered":
            line_statuses = {str(n): "uncovered" for n in range(start, end + 1)}
        elif method_status == "partial":
            line_statuses = {str(n): ("covered" if n in covered_lines else "partial")
                             for n in range(start, end + 1)}
        elif method_status == "covered":
            line_statuses = {str(n): ("covered" if n in covered_lines else "unknown")
                             for n in range(start, end + 1)}
        else:
            line_statuses = {str(n): ("covered" if n in covered_lines else "uncovered")
                             for n in range(start, end + 1)}
    elif precise:
        # 精确报告只给插桩行状态；空白/注释行保持 unknown，不伪造红色。
        line_statuses = {str(k): v for k, v in line_statuses.items()}
    details = []
    for number in range(start, end + 1):
        status = line_statuses.get(str(number), "unknown")
        details.append({"line": number, "text": shown[number - 1], "status": status})
    return {
        "runId": run_id, "file": file, "language": path.suffix.lstrip("."),
        "lines": shown, "startLine": start, "endLine": end,
        "coveredLines": sorted(n for n in covered_lines if 1 <= n <= len(shown)
                               and start <= n <= end),
        "partialLines": sorted(int(k) for k, v in line_statuses.items()
                               if v == "partial" and 1 <= int(k) <= len(shown) and start <= int(k) <= end),
        "lineDetails": details,
        "methodStatus": method_status if method_id else "",
        "method": {"id": method_id, "name": (method or {}).get("name", ""),
                   "line": start, "endLine": end} if method_id else None,
        "truncated": truncated, "missingReason": "",
        "sourceVersion": "current-repo", "collectedAt": run.get("finishedAt") or "",
    }


def _same_file(report_path: str, source_file: str) -> bool:
    a, b = _norm_path(report_path), _norm_path(source_file)
    return a == b or a.endswith("/" + b) or b.endswith("/" + a) or a.rsplit("/", 1)[-1] == b.rsplit("/", 1)[-1]


def _run_reports(run_id: str) -> list[dict[str, Any]]:
    return [r for r in store.all(REPORTS) if r.get("runId") == run_id]


# ------------------------------------------------------------------ 接口工作台聚合
def _api_def(pid: str, api_id: str = "", method: str = "", path: str = "") -> dict[str, Any] | None:
    items = store.all("apiDefs", pid)
    if api_id:
        found = next((item for item in items if item.get("id") == api_id), None)
        if found:
            return found
    if method and path:
        key = api_assets.endpoint_key(method, path)
        return next((item for item in items
                     if api_assets.endpoint_key(str(item.get("method") or ""), str(item.get("path") or "")) == key), None)
    return None


def endpoint_coverage_for_run(pid: str, run: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        target = get_target(pid, run["targetId"])
        reports = _run_reports(run["id"])
        return endpoint_coverage(pid, target, reports)
    except Exception:  # noqa: BLE001 —— 目标/报告缺失时回退运行快照
        return list(run.get("endpoints") or [])


def _endpoint_summary_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "apiId": row.get("apiId"), "method": row.get("method"), "path": row.get("path"),
        "service": row.get("service"), "status": row.get("status"),
        "entryMethod": row.get("entryMethod", ""), "entryCovered": bool(row.get("entryCovered")),
        "entryStatus": row.get("entryStatus", ""),
        "chainCovered": row.get("chainCovered", 0), "chainPartial": row.get("chainPartial", 0),
        "chainHit": row.get("chainHit", 0), "chainTotal": row.get("chainTotal", 0),
        "chainRatio": row.get("chainRatio", 0.0), "chainTruncated": bool(row.get("chainTruncated")),
        "uncoveredMethods": row.get("uncoveredMethods") or [],
        "partialMethods": row.get("partialMethods") or [],
        "missingReason": row.get("missingReason", ""),
    }


def _choose_run(pid: str, run_id: str = "") -> tuple[dict[str, Any] | None, str]:
    runs = list_runs(pid, 100)
    baseline = get_baseline(pid) or {}
    baseline_run_id = str(baseline.get("runId") or "")
    if run_id:
        try:
            return get_run(pid, run_id), baseline_run_id
        except HTTPException:
            pass
    if baseline_run_id:
        found = next((item for item in runs if item.get("id") == baseline_run_id), None)
        if found:
            return found, baseline_run_id
        try:
            return get_run(pid, baseline_run_id), baseline_run_id
        except HTTPException:
            pass
    return (runs[0] if runs else None), baseline_run_id


def endpoint_summaries(pid: str) -> dict[str, Any]:
    """接口列表用：默认取最近一次全量基线的接口覆盖摘要（无基线时回退最新运行）。"""
    run, baseline_run_id = _choose_run(pid)
    if not run:
        return {"runId": "", "scope": "", "status": "", "isBaseline": False,
                "collectedAt": "", "items": []}
    rows = endpoint_coverage_for_run(pid, run)
    return {
        "runId": run.get("id"), "scope": run.get("scope"),
        "status": run.get("status"), "isBaseline": run.get("id") == baseline_run_id,
        "collectedAt": run.get("finishedAt") or run.get("startedAt") or "",
        "items": [_endpoint_summary_item(row) for row in rows],
    }


def endpoint_workspace(pid: str, api_id: str = "", method: str = "", path: str = "",
                       run_id: str = "") -> dict[str, Any]:
    api = _api_def(pid, api_id, method, path)
    if not api:
        raise HTTPException(404, "接口未在接口台账中登记")
    run, baseline_run_id = _choose_run(pid, run_id)
    rows = endpoint_coverage_for_run(pid, run) if run else []
    api_method = str(api.get("method") or "").upper()
    api_path = str(api.get("path") or "")
    row = next((item for item in rows
                if item.get("apiId") == api.get("id")
                or api_assets.endpoint_key(str(item.get("method") or ""), str(item.get("path") or ""))
                == api_assets.endpoint_key(api_method, api_path)), None)
    if not row:
        row = {
            "apiId": api.get("id"), "method": api_method, "path": api_path,
            "service": api.get("service") or api.get("module") or "",
            "module": api.get("module") or "", "entryMethod": "",
            "entryCovered": False, "chainCovered": 0, "chainPartial": 0, "chainHit": 0,
            "chainTotal": 0, "chainRatio": 0.0, "chainTruncated": False,
            "status": "未采集", "missingReason": "尚无覆盖率运行",
            "uncoveredMethods": [], "partialMethods": [],
        }
    runs = list_runs(pid, 100)
    selected = None
    if run:
        selected = {
            "id": run.get("id"), "scope": run.get("scope"), "status": run.get("status"),
            "startedAt": run.get("startedAt", ""), "finishedAt": run.get("finishedAt", ""),
            "overall": run.get("overall") or {}, "probeVersion": (run.get("probe") or {}).get("version", ""),
            "isBaseline": run.get("id") == baseline_run_id,
        }
    return {
        "api": {
            "id": api.get("id"), "method": api_method, "path": api_path,
            "summary": api.get("summary", ""), "service": api.get("service") or api.get("module") or "",
            "module": api.get("module") or "", "catalogPath": api.get("catalogPath") or api.get("module") or "",
            "sources": api.get("sources") or [], "status": api.get("status", ""),
            "stale": bool(api.get("stale")), "traceId": api.get("traceId", ""),
        },
        "endpoint": _endpoint_summary_item(row),
        "selectedRun": selected,
        "baselineRunId": baseline_run_id,
        "runs": [{
            "id": item.get("id"), "scope": item.get("scope"), "status": item.get("status"),
            "startedAt": item.get("startedAt", ""), "finishedAt": item.get("finishedAt", ""),
            "isBaseline": item.get("id") == baseline_run_id,
            "overall": item.get("overall") or {},
        } for item in runs],
    }
