"""影响游走升级（P1）验收：不动点反查替代固定 3 层 + 截断声明。"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app import callgraph as cg
from app import impact as impact_svc
from app.db import SessionLocal
from app.models import Project
from app.trace_models import TraceApi, TraceCodeArtifact


def _chain(*ids: str) -> dict[str, dict]:
    """构造调用链 ids[0] → ids[1] → …（前者调用后者）。"""
    methods = {}
    for i, mid in enumerate(ids):
        klass, name = mid.split("#")
        methods[mid] = {
            "id": mid, "klass": klass, "name": name,
            "file": f"src/{klass}.java", "line": 10, "endLine": 20,
            "resolved": [ids[i + 1]] if i + 1 < len(ids) else [],
        }
    return methods


def test_fixpoint_reaches_beyond_fixed_3_layers() -> None:
    methods = _chain("Ctrl#list", "Svc#query", "Repo#find", "Util#fmt", "Deep#helper")
    # 旧版固定 3 层：Deep#helper 的反查止步于 Svc#query，到不了 Ctrl#list
    old = cg.ancestors(methods, ["Deep#helper"])
    assert "Ctrl#list" not in old
    # 不动点：走到入口（4 层），自然收敛、不截断
    result, truncated = cg.ancestors_fixpoint(methods, ["Deep#helper"])
    assert not truncated
    assert result["Ctrl#list"]["minDepth"] == 4
    assert result["Ctrl#list"]["path"][0] == "Ctrl#list"


def test_fixpoint_cycle_safe() -> None:
    methods = _chain("A#x", "B#x")
    methods["B#x"]["resolved"] = ["A#x"]  # A ↔ B 环
    result, truncated = cg.ancestors_fixpoint(methods, ["A#x"])
    assert not truncated and result["B#x"]["minDepth"] == 1


def test_fixpoint_depth_cap_declares_truncation() -> None:
    methods = _chain(*[f"M{i}#m" for i in range(10)])
    result, truncated = cg.ancestors_fixpoint(methods, ["M9#m"], max_depth=3)
    assert truncated
    assert "M0#m" not in result  # 超过上限的不伪造结论


PID = "P-WALK"


@pytest.fixture()
def seeded():
    with SessionLocal() as db:
        db.merge(Project(id=PID, name="游走验收"))
        db.merge(TraceApi(
            id="api:GET:/api/w/list", project_id=PID, method="GET", path="/api/w/list",
            summary="列表", service="svc", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(
            id="Ctrl#list", project_id=PID, repo="r", service="svc",
            api_id="api:GET:/api/w/list", file_path="src/Ctrl.java",
            entry_point="Ctrl#list", status="active"))
        db.commit()
    yield
    with SessionLocal() as db:
        for stmt in (
            text("DELETE FROM trace_code_artifacts WHERE project_id=:p"),
            text("DELETE FROM trace_apis WHERE project_id=:p"),
            text("DELETE FROM projects WHERE id=:p"),
        ):
            db.execute(stmt, {"p": PID})
        db.commit()


def test_method_entries_fixpoint_hits_deep_change(seeded) -> None:
    graph = {"methods": _chain(
        "Ctrl#list", "Svc#query", "Repo#find", "Util#fmt", "Deep#helper")}
    with SessionLocal() as db:
        walk = impact_svc.method_entries(PID, ["Deep#helper"], graph, db)
    hits = walk["hits"]
    assert "api:GET:/api/w/list" in hits          # 旧版 3 层会漏掉这个接口
    assert hits["api:GET:/api/w/list"][0]["depth"] == 4
    assert walk["maxDepth"] == 4 and not walk["truncated"]


def test_method_entries_change_at_entry_itself(seeded) -> None:
    graph = {"methods": _chain("Ctrl#list", "Svc#query")}
    with SessionLocal() as db:
        walk = impact_svc.method_entries(PID, ["Ctrl#list"], graph, db)
    assert walk["hits"]["api:GET:/api/w/list"][0]["depth"] == 0
