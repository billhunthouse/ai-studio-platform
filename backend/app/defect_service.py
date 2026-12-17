"""缺陷管理服务（地基二）：缺陷与缺陷草稿的单一事实来源。

设计（对应质量地基总原则与修订计划 §4）：
1. **两阶段提交**：执行失败 / AI 产物先落 ``defect_drafts`` 草稿，人工确认（confirm）才转正为
   ``defects`` 正式缺陷；草稿可取消；**草稿不计入任何统计口径**。
2. **状态机收口在这里**：router 与将来的 MCP 工具都只是薄壳；非法流转 400（门禁代码化的最小实践）。
3. **SLA**：级别 → 时限矩阵（小时），创建/改级时自动计算 slaDueAt；逾期单独可查。
4. **origin 字段**预留「测试发现 / 线上逃逸」，为逃逸率指标锁口径（QA 文档 §4.5「口径写死」）。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException

from .logic import now_label
from .store import store

DRAFTS = "defect_drafts"
DEFECTS = "defects"

SEVERITIES = ["P0", "P1", "P2", "P3", "P4"]
SLA_HOURS = {"P0": 24, "P1": 72, "P2": 168, "P3": 336, "P4": 720}
SOURCES = ["手工", "执行失败", "评审发现"]
ORIGINS = ["测试发现", "线上逃逸"]
OPEN_STATUSES = ["新建", "已确认", "修复中", "待回归"]

# 状态机：待回归可打回修复中（回归不通过）；已关闭/已拒绝可重开（reopenCount+1）
STATUS_FLOW: dict[str, list[str]] = {
    "新建": ["已确认", "已拒绝"],
    "已确认": ["修复中", "已拒绝"],
    "修复中": ["待回归"],
    "待回归": ["已关闭", "修复中"],
    "已关闭": ["新建"],
    "已拒绝": ["新建"],
}


def _next_id(collection: str, prefix: str) -> str:
    numbers = []
    for item in store.all(collection):
        raw = str(item.get("id", ""))
        if raw.startswith(f"{prefix}-") and raw[len(prefix) + 1:].isdigit():
            numbers.append(int(raw[len(prefix) + 1:]))
    return f"{prefix}-{max(numbers) + 1 if numbers else 1}"


def _sla_due(severity: str, base: datetime | None = None) -> str:
    hours = SLA_HOURS.get(severity, SLA_HOURS["P4"])
    return ((base or datetime.now()) + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def _must(collection: str, doc_id: str, pid: str) -> dict[str, Any]:
    item = store.get(collection, doc_id, pid)
    if not item:
        raise HTTPException(404, f"记录不存在: {doc_id}")
    return item


# ---------------------------------------------------------------- 草稿（两阶段第一阶段）
def create_draft(
    pid: str,
    *,
    title: str,
    source: str,
    trigger: str,
    case_id: str = "",
    run_id: str = "",
    requirement_id: str = "",
    environment: str = "",
    category: str = "",
    detail: str = "",
    evidence: dict[str, Any] | None = None,
    dedupe: bool = True,
    auto_push: bool = True,
) -> dict[str, Any]:
    """创建缺陷草稿。dedupe=True 时：同用例 + 同失败原因已有待确认草稿则复用，不重复生成。"""
    if dedupe and case_id:
        for existing in store.all(DRAFTS, pid):
            if (existing.get("status") == "待确认" and existing.get("caseId") == case_id
                    and existing.get("detail") == detail):
                if auto_push:
                    _auto_submit(pid, existing)
                return existing
    draft: dict[str, Any] = {
        "id": _next_id(DRAFTS, "DFT"),
        "projectId": pid,
        "title": title,
        "source": source,
        "trigger": trigger,
        "status": "待确认",
        "caseId": case_id,
        "runId": run_id,
        "requirementId": requirement_id,
        "environment": environment,
        "category": category,
        "detail": detail,
        "evidence": evidence or {},
        "createdAt": now_label(),
    }
    _annotate_cause(draft)
    store.put(DRAFTS, draft["id"], draft)
    if auto_push:
        _auto_submit(pid, draft)
    return draft


def _annotate_cause(draft: dict[str, Any]) -> None:
    """草稿落库前补齐失败归因，保证缺陷与执行结论使用同一套口径。"""
    from . import zentao

    zentao.annotate_draft(draft)


def _auto_submit(pid: str, draft: dict[str, Any]) -> None:
    """已配置禅道时自动提单；外部系统故障只记录，不影响测试执行。"""
    from . import zentao

    try:
        zentao.auto_submit(pid, draft)
    except Exception as exc:  # noqa: BLE001 —— 自动提单失败不阻断草稿入口
        draft["externalPushError"] = str(exc)[:300]
        store.put(DRAFTS, draft["id"], draft)


def list_drafts(pid: str, status: str | None = None) -> list[dict[str, Any]]:
    items = list(reversed(store.all(DRAFTS, pid)))
    if status:
        items = [d for d in items if d.get("status") == status]
    return items


def confirm_draft(
    pid: str,
    draft_id: str,
    *,
    severity: str,
    assignee: str = "",
    reviewer: str,
) -> dict[str, Any]:
    """草稿转正为正式缺陷（两阶段第二阶段）。返回新建的正式缺陷。"""
    draft = _must(DRAFTS, draft_id, pid)
    if draft.get("status") != "待确认":
        raise HTTPException(400, f"草稿当前状态为「{draft.get('status')}」，不能确认")
    if severity not in SEVERITIES:
        raise HTTPException(400, f"缺陷级别必须是 {'/'.join(SEVERITIES)}")
    defect = _new_defect(
        pid,
        title=draft["title"],
        severity=severity,
        source=draft.get("source", "手工"),
        reporter=draft.get("trigger", reviewer),
        assignee=assignee,
        case_id=draft.get("caseId", ""),
        run_id=draft.get("runId", ""),
        requirement_id=draft.get("requirementId", ""),
        environment=draft.get("environment", ""),
        category=draft.get("category", ""),
        draft_id=draft["id"],
        detail=draft.get("detail", ""),
    )
    for key in ("failureCause", "failureCauseLabel", "failureReason", "failureConfidence"):
        if draft.get(key):
            defect[key] = draft[key]
    if (draft.get("externalBug") or {}).get("ok"):
        defect["externalBug"] = draft["externalBug"]
    draft["status"] = "已转正"
    draft["defectId"] = defect["id"]
    draft["resolvedAt"] = now_label()
    store.put(DRAFTS, draft_id, draft)
    # 批次 4：缺陷新增事件回调 + 外部缺陷系统单向推送（失败不阻断）
    from . import webhooks, zentao

    webhooks.dispatch(pid, "缺陷新增", {"defectId": defect["id"], "title": defect.get("title"), "severity": defect.get("severity")})
    webhooks.push_defect(pid, defect)
    if not (defect.get("externalBug") or {}).get("ok"):
        try:
            pushed = zentao.push_defect(pid, defect)
            if pushed:
                defect["externalBug"] = pushed
                store.put(DEFECTS, defect["id"], defect)
        except Exception as exc:  # noqa: BLE001 —— 兜底提单失败不影响转正
            defect["externalPushError"] = str(exc)[:300]
            store.put(DEFECTS, defect["id"], defect)
    return defect


def cancel_draft(pid: str, draft_id: str, *, reviewer: str) -> dict[str, Any]:
    draft = _must(DRAFTS, draft_id, pid)
    if draft.get("status") != "待确认":
        raise HTTPException(400, f"草稿当前状态为「{draft.get('status')}」，不能取消")
    draft["status"] = "已取消"
    draft["resolvedAt"] = now_label()
    draft["cancelledBy"] = reviewer
    store.put(DRAFTS, draft_id, draft)
    return draft


# ---------------------------------------------------------------- 正式缺陷
def _new_defect(
    pid: str,
    *,
    title: str,
    severity: str,
    source: str,
    reporter: str,
    assignee: str = "",
    case_id: str = "",
    run_id: str = "",
    requirement_id: str = "",
    environment: str = "",
    category: str = "",
    draft_id: str = "",
    detail: str = "",
    origin: str = "测试发现",
) -> dict[str, Any]:
    defect: dict[str, Any] = {
        "id": _next_id(DEFECTS, "DEF"),
        "projectId": pid,
        "title": title,
        "severity": severity,
        "status": "新建",
        "source": source,
        "origin": origin if origin in ORIGINS else "测试发现",
        "caseId": case_id,
        "runId": run_id,
        "requirementId": requirement_id,
        "environment": environment,
        "category": category,
        "detail": detail,
        "assignee": assignee,
        "reporter": reporter,
        "slaDueAt": _sla_due(severity),
        "reopenCount": 0,
        "comments": [],
        "draftId": draft_id,
        "createdAt": now_label(),
        "updatedAt": now_label(),
        "closedAt": "",
    }
    store.put(DEFECTS, defect["id"], defect)
    return defect


def create_defect(pid: str, *, title: str, severity: str, reporter: str, **kwargs: Any) -> dict[str, Any]:
    """手工创建正式缺陷（不经过草稿）。"""
    if not title.strip():
        raise HTTPException(400, "缺陷标题不能为空")
    if severity not in SEVERITIES:
        raise HTTPException(400, f"缺陷级别必须是 {'/'.join(SEVERITIES)}")
    return _new_defect(pid, title=title.strip(), severity=severity, reporter=reporter, **kwargs)


def query(
    pid: str,
    *,
    status: str | None = None,
    severity: str | None = None,
    case_id: str | None = None,
    requirement_id: str | None = None,
) -> list[dict[str, Any]]:
    items = list(reversed(store.all(DEFECTS, pid)))
    if status:
        items = [d for d in items if d.get("status") == status]
    if severity:
        items = [d for d in items if d.get("severity") == severity]
    if case_id:
        items = [d for d in items if d.get("caseId") == case_id]
    if requirement_id:
        items = [d for d in items if d.get("requirementId") == requirement_id]
    return items


def transition(pid: str, defect_id: str, to: str, *, operator: str, comment: str = "") -> dict[str, Any]:
    """状态机流转；非法流转 400（门禁代码化的最小实践）。"""
    defect = _must(DEFECTS, defect_id, pid)
    current = defect.get("status", "新建")
    allowed = STATUS_FLOW.get(current, [])
    if to not in allowed:
        raise HTTPException(400, f"非法状态流转：{current} → {to}（允许：{'、'.join(allowed) or '无'}）")
    if to == "新建":  # 重开
        defect["reopenCount"] = int(defect.get("reopenCount", 0)) + 1
        defect["closedAt"] = ""
    if to == "已关闭":
        defect["closedAt"] = now_label()
    defect["status"] = to
    defect["updatedAt"] = now_label()
    defect["comments"] = [
        *defect.get("comments", []),
        {"author": operator, "text": comment or f"状态流转：{current} → {to}",
         "at": now_label(), "kind": "transition"},
    ]
    store.put(DEFECTS, defect_id, defect)
    return defect


def add_comment(pid: str, defect_id: str, *, author: str, text: str) -> dict[str, Any]:
    if not text.strip():
        raise HTTPException(400, "备注不能为空")
    defect = _must(DEFECTS, defect_id, pid)
    defect["comments"] = [
        *defect.get("comments", []),
        {"author": author, "text": text.strip(), "at": now_label(), "kind": "comment"},
    ]
    defect["updatedAt"] = now_label()
    store.put(DEFECTS, defect_id, defect)
    return defect


# ---------------------------------------------------------------- 统计与 SLA
def stats(pid: str) -> dict[str, Any]:
    """正式缺陷统计。草稿按设计不计入任何口径，单独返回待确认数。"""
    items = store.all(DEFECTS, pid)
    by_status: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for d in items:
        by_status[d.get("status", "新建")] = by_status.get(d.get("status", "新建"), 0) + 1
        by_severity[d.get("severity", "P4")] = by_severity.get(d.get("severity", "P4"), 0) + 1
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    overdue = [d for d in items
               if d.get("status") in OPEN_STATUSES and d.get("slaDueAt") and d["slaDueAt"] < now]
    return {
        "total": len(items),
        "open": sum(1 for d in items if d.get("status") in OPEN_STATUSES),
        "byStatus": by_status,
        "bySeverity": by_severity,
        "overdue": len(overdue),
        "reopened": sum(int(d.get("reopenCount", 0)) for d in items),
        "draftsPending": sum(1 for d in store.all(DRAFTS, pid) if d.get("status") == "待确认"),
    }


def overdue(pid: str) -> list[dict[str, Any]]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return [d for d in query(pid)
            if d.get("status") in OPEN_STATUSES and d.get("slaDueAt") and d["slaDueAt"] < now]
