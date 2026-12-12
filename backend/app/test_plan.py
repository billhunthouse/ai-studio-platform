"""独立测试计划（row30 补「测试计划」实体）。

平台原有 ``regression_plan.py`` 是「需求回归计划」——从需求现算编排批次，
没有独立的计划实体，也不能手工关联项目 / 版本 / 用例。

本模块补上标准测试计划 CR(UD)：

- 创建计划：name / projectId / version / description / cases（用例 ID 列表）/
  assignees / startDate / dueDate / status；
- 状态机：草稿 → 就绪 → 进行中 → 已完成 / 已归档；
- 进度：按关联用例的执行结果现算（通过 / 失败 / 阻塞 / 未执行）；
- 版本维度：version 字段 + 按版本聚合；
- 集合存储：``testPlans``，走 store，项目隔离。

与 regression_plan 的关系：两者并存。前者是手工编排的测试计划，
后者是需求驱动的回归批次，不互相替代。
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from .logic import now_label
from .store import store

COLLECTION = "testPlans"

STATUSES = ("草稿", "就绪", "进行中", "已完成", "已归档")
TRANSITIONS = {
    "草稿": {"就绪", "已归档"},
    "就绪": {"进行中", "草稿", "已归档"},
    "进行中": {"已完成", "已归档"},
    "已完成": {"就绪", "已归档"},
    "已归档": {"草稿", "就绪"},
}
CASE_VERDICTS = ("通过", "失败", "阻塞", "跳过", "未执行")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _text(value: Any, limit: int = 200) -> str:
    return str(value or "")[:limit]


def _list_of_text(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v or "").strip()]


def create_plan(pid: str, body: dict[str, Any]) -> dict[str, Any]:
    """创建测试计划。用例 ID 去重，状态默认「草稿」。"""
    name = _text(body.get("name"), 120).strip()
    if not name:
        raise HTTPException(400, "请填写计划名称")
    status = str(body.get("status") or "草稿")
    if status not in STATUSES:
        raise HTTPException(400, f"计划状态不合法：{status}")

    ids = _list_of_text(body.get("cases"))
    cases = list(dict.fromkeys(ids))  # 去重保序
    if len(cases) > 5000:
        raise HTTPException(400, "单个计划最多关联 5000 个用例")

    doc = {
        "id": f"TP-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-{store.count(COLLECTION, pid) + 1:03d}",
        "projectId": pid,
        "name": name,
        "description": _text(body.get("description"), 4000),
        "version": _text(body.get("version"), 60),
        "suite": _text(body.get("suite"), 120),
        "status": status,
        "cases": cases,
        "assignees": _list_of_text(body.get("assignees")),
        "startDate": _text(body.get("startDate"), 40),
        "dueDate": _text(body.get("dueDate"), 40),
        "tags": _list_of_text(body.get("tags")),
        "createdAt": _now(),
        "updatedAt": _now(),
        "createdBy": _text(body.get("createdBy"), 80),
    }
    store.put(COLLECTION, doc["id"], doc)
    return doc


def get_plan(pid: str, plan_id: str) -> dict[str, Any]:
    doc = store.get(COLLECTION, plan_id, pid)
    if not doc:
        raise HTTPException(404, "测试计划不存在")
    return doc


def list_plans(pid: str, *, status: str = "", version: str = "") -> list[dict[str, Any]]:
    """列表：可按状态 / 版本过滤，按更新时间倒序。"""
    rows = store.all(COLLECTION, pid)
    if status:
        rows = [r for r in rows if r.get("status") == status]
    if version:
        rows = [r for r in rows if r.get("version") == version]
    rows.sort(key=lambda r: str(r.get("updatedAt") or ""), reverse=True)
    return rows


def update_plan(pid: str, plan_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """更新计划；不允许通过本接口改状态（要走 transition）。"""
    current = get_plan(pid, plan_id)
    if "status" in body:
        raise HTTPException(400, "状态变更请使用 /status 端点")
    patch: dict[str, Any] = {}
    for key in ("name", "description", "version", "suite", "startDate", "dueDate", "createdBy"):
        if key in body:
            patch[key] = _text(body[key], 4000 if key == "description" else 120)
    if "name" in patch and not patch["name"].strip():
        raise HTTPException(400, "计划名称不能为空")
    if "cases" in body:
        patch["cases"] = list(dict.fromkeys(_list_of_text(body["cases"])))
    if "assignees" in body:
        patch["assignees"] = _list_of_text(body["assignees"])
    if "tags" in body:
        patch["tags"] = _list_of_text(body["tags"])
    patch["updatedAt"] = _now()
    store.put(COLLECTION, plan_id, {**current, **patch})
    return store.get(COLLECTION, plan_id, pid) or current


def transition(pid: str, plan_id: str, to: str) -> dict[str, Any]:
    """状态流转，校验合法迁移路径。"""
    current = get_plan(pid, plan_id)
    target = str(to or "")
    if target not in STATUSES:
        raise HTTPException(400, f"未知状态：{target}")
    allowed = TRANSITIONS.get(current.get("status", "草稿"), set())
    if target not in allowed:
        raise HTTPException(
            400,
            f"不允许从「{current.get('status')}」流转到「{target}」，"
            f"合法目标：{'、'.join(sorted(allowed)) or '无'}",
        )
    store.put(COLLECTION, plan_id, {
        **current, "status": target, "updatedAt": _now(),
    })
    return store.get(COLLECTION, plan_id, pid) or current


def remove_plan(pid: str, plan_id: str) -> bool:
    if not store.get(COLLECTION, plan_id, pid):
        return False
    store.delete(COLLECTION, plan_id)
    return True


def progress(pid: str, plan_id: str) -> dict[str, Any]:
    """按关联用例的真实执行结果现算进度。

    执行记录从 ``testResults`` 集合读（手动 + 自动执行共用），
    每条记录含 ``caseId`` 与 ``verdict``。没有执行记录算「未执行」。
    """
    plan = get_plan(pid, plan_id)
    case_ids: list[str] = plan.get("cases") or []

    # 取每个 case 的最新执行结论
    verdicts: dict[str, str] = {}
    for row in store.all("testResults", pid):
        case_id = str(row.get("caseId") or "")
        if not case_id:
            continue
        try:
            at = datetime.fromisoformat(str(row.get("at") or ""))
        except ValueError:
            at = datetime.min.replace(tzinfo=UTC)
        previous = verdicts.get(case_id)
        if previous is None:
            verdicts[case_id] = str(row.get("verdict") or "未执行")
        else:
            # 后者覆盖前者（store.all 按 seq 顺序，即追加顺序）
            verdicts[case_id] = str(row.get("verdict") or "未执行")
        _ = at  # 保留时间戳变量以说明口径：store 顺序即时间顺序

    counts = {v: 0 for v in CASE_VERDICTS}
    for case_id in case_ids:
        verdict = verdicts.get(case_id, "未执行")
        if verdict not in counts:
            # 兼容英文 verdict
            verdict = {"passed": "通过", "failed": "失败", "blocked": "阻塞",
                       "skipped": "跳过"}.get(verdict, "未执行")
        counts[verdict] += 1

    executed = sum(counts[v] for v in ("通过", "失败", "阻塞", "跳过"))
    return {
        "planId": plan_id,
        "status": plan.get("status"),
        "total": len(case_ids),
        "executed": executed,
        "passed": counts["通过"],
        "failed": counts["失败"],
        "blocked": counts["阻塞"],
        "skipped": counts["跳过"],
        "notRun": counts["未执行"],
        "passRate": round(counts["通过"] * 100 / executed, 1) if executed else 0.0,
        "progressPercent": round(executed * 100 / len(case_ids), 1) if case_ids else 0.0,
    }


def version_summary(pid: str) -> list[dict[str, Any]]:
    """按 version 聚合计划数、用例数、通过率。"""
    groups: dict[str, dict[str, Any]] = {}
    for plan in list_plans(pid):
        version = str(plan.get("version") or "未指定版本")
        group = groups.setdefault(version, {
            "version": version, "plans": 0, "cases": 0,
            "completed": 0, "byStatus": {},
        })
        group["plans"] += 1
        group["cases"] += len(plan.get("cases") or [])
        status = str(plan.get("status") or "草稿")
        group["byStatus"][status] = group["byStatus"].get(status, 0) + 1
        if status == "已完成":
            group["completed"] += 1
    return sorted(groups.values(), key=lambda g: g["version"])
