"""Git 工程导入编排流水线（onboard）。

把导入后的全套初始化串成一条任务链（全程后台任务可见、每步失败记录原因后继续）：

  克隆/同步 → 代码扫描（Java 后端）→ 前端页面扫描（Vue）→ 工程类型探测
  → 需求挖掘（可选同步生成用例）→ PRD 还原与质量评估 → 拓扑同步 → 汇总报告

报告落 import_runs 集合（可回看/对比）。所有步骤复用现有模块，不引新框架。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import project_detect, repos as repos_service
from .logic import now_label
from .store import store

RUNS = "import_runs"


def _repo_label(repo: dict[str, Any]) -> str:
    return f"{repo.get('name', '')}（{repo.get('system', '')}）"


def run_onboard(pid: str, repo_id: str, *, generate_cases: bool = True) -> dict[str, Any]:
    """执行导入流水线。repo 必须是已就绪状态（克隆已完成）。"""
    from .config import settings

    repo = repos_service.get_repo(pid, repo_id)
    if repo.get("status") != "已就绪":
        raise ValueError("仓库未就绪：请先克隆")
    root = Path(repo.get("path") or "")
    if not root.is_dir():
        raise ValueError(f"仓库目录不存在：{root}")

    dsn = str(settings.database_url)
    steps: list[dict[str, Any]] = []
    scan_details: list[dict[str, Any]] = []  # 结构化扫描结果（P0：实体/警告/统计落报告）

    def step(name: str, fn) -> None:
        started = now_label()
        try:
            result = fn()
            steps.append({"name": name, "status": "成功", "result": result, "at": started})
        except Exception as exc:  # noqa: BLE001 —— 单步失败不阻断后续（报告可见）
            steps.append({"name": name, "status": "失败", "result": str(exc)[:300], "at": started})

    # 1) 代码扫描（扫描器注册表：按工程特征识别，新增语言零改动；
    #    run_scan 隔离单插件异常，结构化结果随报告落库可回看）
    def _scan() -> str:
        from scanners import registry as scanner_registry
        plugins = scanner_registry.detect_for(root, repo.get("role") or "")
        if not plugins:
            return "未识别的工程类型（无扫描器命中，接入位见 scanners/registry）"
        results = [scanner_registry.run_scan(p, root, pid, dsn, repo) for p in plugins]
        scan_details.extend(r.to_dict() for r in results)
        if any(not r.ok for r in results):
            failed = [r.plugin for r in results if not r.ok]
            raise RuntimeError(f"插件 {','.join(failed)} 扫描失败："
                               + "；".join(r.summary for r in results))
        return "；".join(f"[{r.plugin}] {r.summary}" for r in results)

    step("代码扫描", _scan)

    # 2) 工程类型探测（回写 platforms）
    def _detect() -> str:
        d = project_detect.detect_project(pid)
        return f"平台 {'/'.join(d['platforms']) or '未识别'} · 可生成 {','.join(d['caseTypes'])}"

    step("工程类型探测", _detect)

    # 3) 需求挖掘（可选同步生成用例）
    mined_req_ids: list[str] = []

    def _mine() -> str:
        nonlocal mined_req_ids
        from .db import SessionLocal
        from . import req_miner
        with SessionLocal() as db:
            result = req_miner.apply(
                db, pid, resource_names=repos_service.resource_names_for(pid))
        mined_req_ids = result.pop("_minedIds", [])  # 见 req_miner.apply 的返回扩展
        return (f"模块 {result['modulesCreated']} 新建/{result['modulesUpdated']} 更新 · "
                f"功能点 {result['featuresCreated']} · 关系 {result['relationsProposed']} 待确认")

    if repo.get("role") == "backend":
        step("需求挖掘", _mine)

    # 4) 同步生成用例（仅勾选项）
    if generate_cases and repo.get("role") == "backend":
        def _gen() -> str:
            from .db import SessionLocal
            from .models import Requirement
            from . import requirement_case_gen
            from sqlalchemy import select
            with SessionLocal() as db:
                ids = [r.id for r in db.scalars(select(Requirement).where(
                    Requirement.project_id == pid, Requirement.parent_id.is_(None),
                    Requirement.doc_name.like("代码挖掘：%"))).all()]
                out = requirement_case_gen.generate_for_requirements(db, pid, ids)
            return (f"用例 {out['created']} 条（自动通过 {out.get('autoApproved', 0)} · "
                    f"跳过重复 {out['skipped']}）")

        step("生成用例", _gen)

    # 5) PRD 还原 + 质量评估
    def _prd() -> str:
        import subprocess
        import sys

        from .config import settings as _s
        backend_dir = Path(__file__).resolve().parents[1]
        outputs = []
        for module, stage in (("agents.prd_agent", "还原"), ("agents.prd_rewrite", "规范化")):
            proc = subprocess.run([sys.executable, "-m", module], cwd=backend_dir,
                                  capture_output=True, text=True, timeout=600,
                                  env={**__import__("os").environ, "DATABASE_URL": str(_s.database_url)})
            if proc.returncode != 0:
                raise RuntimeError(f"{stage}失败：{proc.stderr[-200:]}")
            outputs.append(proc.stdout.strip().splitlines()[-1][:120])
        return "；".join(outputs)

    if repo.get("role") == "backend":
        step("PRD 还原与质量评估", _prd)

    # 6) 拓扑同步 + 联动
    def _topology() -> str:
        from .db import SessionLocal
        from . import topology, linkage
        with SessionLocal() as db:
            linkage.build(pid, repos_service.list_repos(pid), db)
            stats = topology.sync(db, pid)
        return f"拓扑节点 +{stats['nodes']} 边 +{stats['links']}（跳过 {stats['skipped']}）"

    step("拓扑同步", _topology)

    # 汇总报告
    ok_steps = [s for s in steps if s["status"] == "成功"]
    report = {
        "id": f"IMP-{pid}-{now_label()}",
        "projectId": pid, "repoId": repo_id, "repoName": _repo_label(repo),
        "generateCases": generate_cases,
        "steps": steps,
        "status": "成功" if len(ok_steps) == len(steps) else ("部分成功" if ok_steps else "失败"),
        "at": now_label(),
    }
    if scan_details:
        report["scanResults"] = scan_details
    store.put(RUNS, report["id"], report)
    return report


def list_runs(pid: str, limit: int = 20) -> list[dict[str, Any]]:
    items = sorted(store.all(RUNS, pid), key=lambda x: x.get("at", ""), reverse=True)
    return items[:limit]
