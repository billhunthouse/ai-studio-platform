"""重扫 staging 语义 + 增量链路（P0）验收：

- 全量重扫：消失的结论标 stale 不删除；复活；人工确认/rejected 不动；
- 增量重扫：只处理 scope_files 范围，范围外不动；
- git name-status 解析（repos._parse_name_status）。
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from app.db import SessionLocal
from app.models import Project, User
from app.trace_models import TraceApi, TraceCodeArtifact, TraceRelation
from scanners import java_scanner

PID = "P-STAGING"
DSN = None  # setUp 中从 settings 取


def _dsn() -> str:
    from app.config import settings
    return str(settings.database_url)


def _api(path: str, file_path: str, method: str = "GET") -> java_scanner.ApiFact:
    return java_scanner.ApiFact(
        method=method, path=path, summary="", description="", service="svc",
        auth="public", controller_class="Ctrl",
        controller_method="m_" + path.rsplit("/", 1)[-1].replace("-", "_"),
        file_path=file_path, module="mod")


def _write(apis: list, sha: str, **kw) -> dict[str, int]:
    # actor=None：测试库没有 U-001 用户（started_by 外键）
    return java_scanner.write_db(_dsn(), PID, [], apis, sha, "repo-x", actor=None, **kw)


def _status(model, rid: str) -> str | None:
    with SessionLocal() as db:
        row = db.get(model, rid)
        return row.status if row else None


def _rel_status(src: str, dst: str, rel: str = "EXPOSED_BY") -> str | None:
    with SessionLocal() as db:
        row = db.scalars(select(TraceRelation).where(
            TraceRelation.project_id == PID, TraceRelation.src_id == src,
            TraceRelation.dst_id == dst, TraceRelation.rel_type == rel)).first()
        return row.status if row else None


def _set_relation(src: str, dst: str, *, status: str | None = None,
                  confirmed_by: str | None = None) -> None:
    with SessionLocal() as db:
        row = db.scalars(select(TraceRelation).where(
            TraceRelation.project_id == PID, TraceRelation.src_id == src,
            TraceRelation.dst_id == dst, TraceRelation.rel_type == "EXPOSED_BY")).first()
        assert row is not None
        if status:
            row.status = status
        if confirmed_by:
            row.confirmed_by = confirmed_by
        db.commit()


A = _api("/api/a", "src/AController.java")
B = _api("/api/b", "src/BController.java")


@pytest.fixture(autouse=True)
def project():
    with SessionLocal() as db:
        db.merge(Project(id=PID, name="staging 验收"))
        db.merge(User(id="U-tester", email="staging-tester@test.local", name="验收员"))
        db.commit()
    yield
    with SessionLocal() as db:
        for stmt in (
            text("DELETE FROM trace_relations WHERE project_id=:p"),
            text("DELETE FROM trace_code_artifacts WHERE project_id=:p"),
            text("DELETE FROM trace_apis WHERE project_id=:p"),
            text("DELETE FROM trace_tables WHERE project_id=:p"),
            text("DELETE FROM trace_scan_runs WHERE project_id=:p"),
            text("DELETE FROM projects WHERE id=:p"),
            text("DELETE FROM users WHERE id='U-tester'"),
        ):
            db.execute(stmt, {"p": PID})
        db.commit()


def test_full_rescan_marks_stale_not_delete() -> None:
    _write([A, B], "c1")
    stats = _write([A], "c2")
    # B 标 stale 而非删除：行还在，note/审计可追
    assert _status(TraceApi, B.id) == "stale"
    assert _status(TraceCodeArtifact, B.code_id) == "stale"
    assert _rel_status(B.id, B.code_id) == "stale"
    # A 不受影响
    assert _status(TraceApi, A.id) == "active"
    assert _rel_status(A.id, A.code_id) == "confirmed"
    assert stats["staled"] >= 3
    # 扫描运行记录了 stale 计数与成功状态
    with SessionLocal() as db:
        row = db.execute(text(
            "SELECT status, stale_count FROM trace_scan_runs"
            " WHERE project_id=:p ORDER BY started_at DESC LIMIT 1"),
            {"p": PID}).first()
    assert row and row[0] == "success" and row[1] >= 3


def test_stale_resurrected_on_reappear() -> None:
    _write([A, B], "c1")
    _write([A], "c2")
    assert _status(TraceApi, B.id) == "stale"
    _write([A, B], "c3")
    assert _status(TraceApi, B.id) == "active"
    assert _status(TraceCodeArtifact, B.code_id) == "active"
    assert _rel_status(B.id, B.code_id) == "confirmed"


def test_human_confirmed_relation_preserved() -> None:
    _write([A, B], "c1")
    _set_relation(B.id, B.code_id, confirmed_by="U-tester")
    _write([A], "c2")  # B 从代码中消失
    # 接口实体标 stale（扫描结论），但人工确认的关系保持 confirmed
    assert _status(TraceApi, B.id) == "stale"
    assert _rel_status(B.id, B.code_id) == "confirmed"


def test_rejected_relation_not_resurrected() -> None:
    _write([A], "c1")
    _set_relation(A.id, A.code_id, status="rejected")
    _write([A], "c2")  # 扫描器再次看到同一关系
    assert _rel_status(A.id, A.code_id) == "rejected"


def test_incremental_only_touches_scope() -> None:
    _write([A, B], "c1")
    # Y 文件变更后不再产出接口 B → 只 B 失效，A（范围外）完全不动
    stats = _write([], "c2", trigger="sync", incremental=True,
                   scope_files={"src/BController.java"})
    assert _status(TraceApi, B.id) == "stale"
    assert _rel_status(B.id, B.code_id) == "stale"
    assert _status(TraceApi, A.id) == "active"
    assert _rel_status(A.id, A.code_id) == "confirmed"
    assert stats["staled"] >= 2
    # 增量重扫再见到 B → 复活
    _write([B], "c3", trigger="sync", incremental=True,
           scope_files={"src/BController.java"})
    assert _status(TraceApi, B.id) == "active"


def test_multi_repo_isolation() -> None:
    """同项目两个后端仓：A 仓全量重扫不得动 B 仓的结论（制品按 repo 圈定管辖）。"""
    C = _api("/api/c", "src/CController.java")
    _write([A], "a1")  # repo-x（_write 默认 repo_label="repo-x"）
    java_scanner.write_db(_dsn(), PID, [], [C], "c1", "repo-y", actor=None)
    # A 仓全量重扫，A 消失 → 只 A stale，B 仓的 C 完全不动
    _write([], "a2")
    assert _status(TraceApi, A.id) == "stale"
    assert _rel_status(A.id, A.code_id) == "stale"
    assert _status(TraceApi, C.id) == "active"
    assert _status(TraceCodeArtifact, C.code_id) == "active"
    assert _rel_status(C.id, C.code_id) == "confirmed"


def test_parse_name_status() -> None:
    from app.repos import _parse_name_status
    changed, deleted = _parse_name_status(
        "M\tsrc/A.java\n"
        "A\tsrc/B.java\n"
        "D\tsrc/C.java\n"
        "R100\tsrc/Old.java\tsrc/New.java\n")
    assert changed == {"src/A.java", "src/B.java", "src/New.java"}
    assert deleted == {"src/C.java", "src/Old.java"}


def test_quarantine_persisted_in_scan_run() -> None:
    """隔离文件清单随 scan_runs.error_message 持久化（JSON），审计可查。"""
    bad = [{"file": "src/Bad.java", "error": "RuntimeError: boom"}]
    _write([A], "c1", quarantine=bad)
    with SessionLocal() as db:
        row = db.execute(text(
            "SELECT error_message FROM trace_scan_runs"
            " WHERE project_id=:p ORDER BY started_at DESC LIMIT 1"),
            {"p": PID}).first()
    assert row and "quarantined" in (row[0] or "") and "Bad.java" in row[0]
