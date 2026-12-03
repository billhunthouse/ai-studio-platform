"""覆盖率趋势与阈值告警（C2）。

口径与 /prd/coverage 一致（需求覆盖 = 有用例关联；已验证 = 有用例通过），
但只算轻量指标，便于每次执行后追加一条时间序列点（cap 90 条）。
告警：项目阈值存 projectSettings；追加快照时低于阈值返回 alert，前端横幅提示。
"""
from __future__ import annotations

from typing import Any

from .logic import now_label
from .store import store

TREND = "coverageTrend"
SETTINGS = "projectSettings"
MAX_POINTS = 90


def _settings_key(pid: str) -> str:
    return f"settings-{pid}"


def get_threshold(pid: str) -> float | None:
    doc = store.get(SETTINGS, _settings_key(pid), pid) or {}
    value = doc.get("coverageThreshold")
    return float(value) if isinstance(value, (int, float)) else None


def set_threshold(pid: str, value: float | None) -> dict[str, Any]:
    doc = store.get(SETTINGS, _settings_key(pid), pid) or {"id": _settings_key(pid), "projectId": pid}
    doc["coverageThreshold"] = value
    doc["updatedAt"] = now_label()
    store.put(SETTINGS, doc["id"], doc)
    return {"coverageThreshold": value}


def compute_metrics(pid: str) -> dict[str, Any]:
    """轻量覆盖率指标：需求覆盖 / 已验证 / 用例通过率。"""
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import Requirement

    with SessionLocal() as db:
        req_ids = list(db.scalars(select(Requirement.id).where(
            Requirement.project_id == pid)).all())

    cases = [c for c in store.all("testCases", pid) if not c.get("archived")]
    by_req: dict[str, list[dict[str, Any]]] = {}
    for c in cases:
        for rid in {c.get("requirementId") or "", *(c.get("relatedRequirementIds") or [])}:
            if rid:
                by_req.setdefault(rid, []).append(c)

    with_case = sum(1 for rid in req_ids if by_req.get(rid))
    verified = sum(
        1 for rid in req_ids
        if any((c.get("lastRun") or {}).get("verdict") in ("通过", "已执行") for c in by_req.get(rid, []))
    )
    executed = sum(1 for c in cases if (c.get("lastRun") or {}).get("verdict"))
    passed = sum(1 for c in cases if (c.get("lastRun") or {}).get("verdict") in ("通过", "已执行"))
    total_req = len(req_ids) or 1
    return {
        "requirementTotal": len(req_ids),
        "withCase": with_case,
        "verified": verified,
        "requirementCoverage": round(with_case / total_req * 100, 1),
        "verifiedCoverage": round(verified / total_req * 100, 1),
        "casesTotal": len(cases),
        "casesExecuted": executed,
        "casesPassed": passed,
        "casePassRate": round(passed / executed * 100, 1) if executed else 0.0,
    }


def append_snapshot(pid: str, trigger: str) -> dict[str, Any]:
    """追加趋势点（幂等键=时间戳分钟）；cap 90 条，返回 {point, alert}。"""
    metrics = compute_metrics(pid)
    point = {"id": f"cov-{pid}-{now_label()}", "projectId": pid,
             "at": now_label(), "trigger": trigger, **metrics}
    existing = store.get(TREND, point["id"], pid)
    if not existing:
        store.put(TREND, point["id"], point)
        # 截断：只保留最近 MAX_POINTS
        items = sorted(store.all(TREND, pid), key=lambda x: x.get("at", ""))
        for old in items[:-MAX_POINTS]:
            store.delete(TREND, old["id"])

    threshold = get_threshold(pid)
    alert = None
    if threshold is not None and metrics["requirementCoverage"] < threshold:
        alert = {
            "threshold": threshold,
            "current": metrics["requirementCoverage"],
            "message": f"需求覆盖率 {metrics['requirementCoverage']}% 低于阈值 {threshold}%",
        }
    return {"point": point, "alert": alert}


def list_trend(pid: str) -> dict[str, Any]:
    items = sorted(store.all(TREND, pid), key=lambda x: x.get("at", ""))
    return {"items": items, "threshold": get_threshold(pid), "latest": items[-1] if items else None}
