"""导入流水线（DAG 一键流水线）：GitHub 地址 → 项目空间 → 需求 → 用例 → 需求质量评估。

对齐《FDE 实战训练营》清单 §二·07「Agent 工程」的组合编排结论：
- 声明式 DAG，节点线性依赖：clone → detect → mine_app → gen_cases → review；
- 每个节点**独立可重试 / 可跳过 / 可人工兜底**：任一节点失败不丢弃已产出的上游资产，
  失败点记录在 pipeline 文档，可从该节点单独重跑（resumeFrom）；
- 复用既有纯函数：repos.clone（git）、project_detect.detect、req_miner.apply_app、
  requirement_case_gen.generate_for_requirements、requirement_review.evaluate/save；
- 全程走 task_runner 后台任务（进度在全局任务悬浮窗可见），并落 pipeline 文档供查询/重试。

执行模型：
- dispatch 后后台线程逐节点执行，report 上报整体进度 + 节点级日志；
- 每个节点完成即写 pipeline 文档（幂等，node 状态机：pending/running/ok/skipped/failed），
  失败节点保留 error，支持 resumeFrom=该节点 重跑后续。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import task_runner
from .db import SessionLocal
from .models import Requirement
from .store import store

PIPELINE_COLLECTION = "import_pipelines"

# 节点定义（线性 DAG）：key → (name, 是否默认启用)
NODES: list[dict[str, Any]] = [
    {"key": "clone", "name": "克隆仓库", "default": True},
    {"key": "detect", "name": "工程类型探测", "default": True},
    {"key": "mine", "name": "挖掘需求", "default": True},
    {"key": "cases", "name": "生成用例", "default": True},
    {"key": "review", "name": "需求质量评估", "default": True},
]
NODE_KEYS = [n["key"] for n in NODES]


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _pid() -> str:
    return f"PIPE-{secrets.token_hex(6)}"


def _node_template(key: str) -> dict[str, Any]:
    node = next(n for n in NODES if n["key"] == key)
    return {"key": key, "name": node["name"], "status": "pending", "error": "", "result": {}}


def create_pipeline(
    pid: str,
    repo_url: str,
    repo_name: str,
    branch: str,
    actor: str,
    role: str = "other",
    system: str = "",
    enabled: list[str] | None = None,
) -> dict[str, Any]:
    """登记一次流水线（不执行）。enabled 为空 = 全部节点；用于「跳过某节点」。"""
    from . import repos as repo_service

    enabled_set = set(enabled or [n["key"] for n in NODES])
    nodes = {
        key: {**_node_template(key), "status": "skipped" if key not in enabled_set else "pending"}
        for key in NODE_KEYS
    }
    pipeline_id = _pid()
    doc = {
        "id": pipeline_id,
        "projectId": pid,
        "repoUrl": repo_url,
        "repoName": repo_name,
        "branch": branch,
        "role": role,
        "system": system,
        "actor": actor,
        "nodes": nodes,
        "status": "pending",
        "createdAt": _now(),
        "finishedAt": "",
        "error": "",
    }
    store.put(PIPELINE_COLLECTION, pipeline_id, doc)
    return doc


def get_pipeline(pipeline_id: str, pid: str | None = None) -> dict[str, Any] | None:
    doc = store.get(PIPELINE_COLLECTION, pipeline_id)
    if not doc:
        return None
    if pid is not None and doc.get("projectId") != pid:
        return None
    return doc


def list_pipelines(pid: str) -> list[dict[str, Any]]:
    return sorted(
        [d for d in store.all(PIPELINE_COLLECTION) if d.get("projectId") == pid],
        key=lambda d: d.get("createdAt") or "",
        reverse=True,
    )


# ---------------------------------------------------------------------------
# 单节点实现（纯函数，独立可测/可重跑）
# ---------------------------------------------------------------------------

def _run_clone(pid: str, doc: dict[str, Any], report) -> dict[str, Any]:
    """节点 1：克隆仓库到托管目录并绑定项目。复用 repos 的 git 逻辑。"""
    from . import repos as repo_service

    name = doc["repoName"]
    # 登记仓库（幂等：同名则复用）
    existing = None
    for r in store.all(repo_service.COLLECTION, pid):
        if r.get("name") == name:
            existing = r
            break
    if not existing:
        existing = repo_service.create_repo(
            pid, name=name, url=doc["repoUrl"], branch=doc["branch"],
            actor=doc["actor"], role=doc["role"], system=doc["system"],
        )
    repo_id = existing["id"]

    if existing.get("status") == "已就绪" and existing.get("path") and Path(existing["path"]).exists():
        report(0, f"仓库已就绪，跳过克隆：{existing['path']}")
        return {"repoId": repo_id, "path": existing["path"], "reused": True}

    # 同步克隆（流水线内不再起子任务，直接调 executor 逻辑）
    task = {"projectId": pid, "payload": {"repoId": repo_id}}
    def _sub_report(progress: int, message: str | None = None) -> None:
        # 把克隆进度映射到流水线整体进度的一部分
        report(int(progress * 0.25), message)
    try:
        repo_service.clone_executor(task, _sub_report)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"克隆失败：{exc}") from exc
    updated = store.get(repo_service.COLLECTION, repo_id, pid) or {}
    return {"repoId": repo_id, "path": updated.get("path", "")}


def _run_detect(pid: str, doc: dict[str, Any], report) -> dict[str, Any]:
    """节点 2：工程类型探测（复用 project_detect）。"""
    from . import project_detect

    detection = project_detect.detect_project(pid)
    report(0, f"探测到平台：{', '.join(detection['platforms']) or '无'}")
    return detection


def _run_mine(pid: str, doc: dict[str, Any], report, repo_path: str) -> dict[str, Any]:
    """节点 3：挖掘需求（App 功能挖掘，幂等落库）。"""
    from . import req_miner

    with SessionLocal() as db:
        result = req_miner.apply_app(db, pid, repo_path)
        db.commit()
    report(0, result.get("message", ""))
    return result


def _run_cases(pid: str, doc: dict[str, Any], report) -> dict[str, Any]:
    """节点 4：为挖掘出的主需求生成用例草稿。"""
    from . import requirement_case_gen

    with SessionLocal() as db:
        # 兼容「功能挖掘」（App）与「代码挖掘」（后端）两种来源的挖掘需求
        req_ids = db.scalars(
            select(Requirement.id).where(
                Requirement.project_id == pid,
                Requirement.parent_id.is_(None),
                Requirement.doc_name.like("%挖掘：%"),
            )
        ).all()
        result = requirement_case_gen.generate_for_requirements(db, pid, list(req_ids))
        db.commit()
    created = result.get("created", 0) if isinstance(result, dict) else 0
    report(0, f"生成用例：{created} 条")
    return result


def _run_review(pid: str, doc: dict[str, Any], report) -> dict[str, Any]:
    """节点 5：需求质量评估（复用 requirement_review，逐条评估 + 留痕）。"""
    from . import requirement_review
    from .agent_registry import record_agent_run

    with SessionLocal() as db:
        reqs = db.scalars(
            select(Requirement).where(
                Requirement.project_id == pid,
                Requirement.kind == "main",
            )
        ).all()
        reviewed = 0
        failed = 0
        total_score = 0
        for req in reqs:
            text = f"{req.title}\n{req.description}\n" + "\n".join(str(p) for p in (req.points or []))
            if len(text.strip()) < 20:
                continue
            try:
                result = requirement_review.evaluate_requirement(req.title, text)
                requirement_review.save_review(req.id, pid, req.title, result)
                record_agent_run(
                    agent_id="agent-requirementreview",
                    skill_id=",".join(d["skillId"] for d in requirement_review.REVIEW_DIMENSIONS),
                    tool_ids=["doc_parse", "rule_check"],
                    model_info={"mode": "ai"},
                    input_summary=f"需求评审 {req.id}（流水线）",
                    result_summary=f"综合 {result['score']} 分（{result['grade']}）",
                    status="ok",
                    human_review_status="pending",
                )
                reviewed += 1
                total_score += result["score"]
            except Exception as exc:  # noqa: BLE001 —— 单条评估失败不阻塞流水线
                failed += 1
                report(0, f"评估失败 {req.id}: {exc}")
        avg = round(total_score / reviewed) if reviewed else 0
    report(0, f"评估完成：{reviewed} 条，平均 {avg} 分，失败 {failed} 条")
    return {"reviewed": reviewed, "failed": failed, "avgScore": avg}


# ---------------------------------------------------------------------------
# 流水线执行器（task_runner 后台任务）
# ---------------------------------------------------------------------------

def _node_report(pipeline_id: str, key: str, report, message: str | None = None) -> None:
    """节点级上报：写节点状态 + 记日志。"""
    doc = store.get(PIPELINE_COLLECTION, pipeline_id)
    if doc:
        doc["nodes"][key]["status"] = "running"
        store.put(PIPELINE_COLLECTION, pipeline_id, doc)
    if message:
        report(0, f"[{doc['nodes'][key]['name']}] {message}" if doc else message)


def pipeline_executor(task: dict, report) -> str:
    """流水线主执行器：按 DAG 顺序逐节点执行，失败节点保留、支持 resumeFrom 重跑。"""
    payload = task.get("payload") or {}
    pipeline_id = payload.get("pipelineId")
    resume_from = payload.get("resumeFrom")

    doc = store.get(PIPELINE_COLLECTION, pipeline_id)
    if not doc:
        raise RuntimeError(f"流水线不存在：{pipeline_id}")
    pid = doc["projectId"]

    # 找起点：resumeFrom 指定则从其开始（之前节点保持原状态）
    start_idx = 0
    if resume_from:
        try:
            start_idx = NODE_KEYS.index(resume_from)
        except ValueError:
            raise RuntimeError(f"未知节点：{resume_from}")

    doc["status"] = "running"
    doc["error"] = ""
    store.put(PIPELINE_COLLECTION, pipeline_id, doc)
    report(5, "流水线启动")

    repo_path = ""
    detection: dict[str, Any] = {}

    for i in range(start_idx, len(NODE_KEYS)):
        key = NODE_KEYS[i]
        node = doc["nodes"][key]
        if node.get("status") == "skipped":
            report(0, f"跳过节点：{node['name']}")
            continue
        node["status"] = "running"
        store.put(PIPELINE_COLLECTION, pipeline_id, doc)

        base = int((i) / len(NODE_KEYS) * 90)
        try:
            if key == "clone":
                result = _run_clone(pid, doc, lambda p, m=None: report(base + int(p * 0.2), m))
                repo_path = result.get("path", "")
            elif key == "detect":
                result = _run_detect(pid, doc, lambda p, m=None: report(base, m))
                detection = result
            elif key == "mine":
                if not repo_path:
                    # 兜底：从已就绪仓库找 app 路径
                    from .routers.testing import _app_repo_path
                    repo_path = _app_repo_path(pid) or ""
                if not repo_path:
                    raise RuntimeError("未找到 App 仓库路径，无法挖掘需求")
                result = _run_mine(pid, doc, lambda p, m=None: report(base, m), repo_path)
            elif key == "cases":
                result = _run_cases(pid, doc, lambda p, m=None: report(base, m))
            elif key == "review":
                result = _run_review(pid, doc, lambda p, m=None: report(base, m))
            else:
                result = {}
            node["status"] = "ok"
            node["result"] = result
            node["error"] = ""
            report(base + 15, f"完成节点：{node['name']}")
        except Exception as exc:  # noqa: BLE001 —— 节点失败保留，可 resumeFrom 重跑
            node["status"] = "failed"
            node["error"] = str(exc)[:400]
            doc["status"] = "failed"
            doc["error"] = f"节点 {node['name']} 失败：{exc}"
            doc["finishedAt"] = _now()
            store.put(PIPELINE_COLLECTION, pipeline_id, doc)
            raise RuntimeError(doc["error"])

        store.put(PIPELINE_COLLECTION, pipeline_id, doc)

    doc["status"] = "completed"
    doc["finishedAt"] = _now()
    store.put(PIPELINE_COLLECTION, pipeline_id, doc)
    report(100, "流水线完成")
    return f"流水线完成：{len(NODE_KEYS)} 节点"


task_runner.register("import_pipeline", pipeline_executor)
