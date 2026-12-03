"""文档↔代码实体融合（doc_fusion）验收测试。

字面量抽取→匹配→proposed 关系；来源徽标聚合；同名冲突检测（不自动合并）。
"""
from __future__ import annotations

import pytest


def _seed() -> None:
    from app.db import SessionLocal
    from app.models import Requirement, RequirementFile
    from app.trace_models import TraceApi, TraceRelation
    import uuid

    with SessionLocal() as db:
        db.merge(TraceApi(id="api:POST:/api/fusion/login", project_id="ecommerce", method="POST",
                          path="/api/fusion/login", summary="融合登录", service="fusion-svc",
                          status="active", source="CODE_SCAN"))
        db.merge(Requirement(id="REQ-FUSE-1", project_id="ecommerce", kind="main",
                             title="融合演示需求", status="已解析", doc_name="融合演示.md",
                             description="用户通过 POST /api/fusion/login 完成登录。",
                             owner_name="张伟", points=[]))
        # 代码侧需求（无文档、有 confirmed 关系 → 仅代码）
        db.merge(Requirement(id="REQ-FUSE-2", project_id="ecommerce", kind="main",
                             title="代码侧需求", status="待评审",
                             doc_name="代码挖掘：fusion-svc/mod", points=[]))
        db.merge(TraceRelation(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, "fuse-seed")), project_id="ecommerce",
            src_type="requirement", src_id="REQ-FUSE-2", rel_type="TRIGGERS",
            dst_type="api", dst_id="api:POST:/api/fusion/login",
            source="AI_INFER", status="confirmed"))
        db.commit()


def test_fuse_requirement_proposes_doc_parse_relations(app_client, admin_headers) -> None:
    _seed()
    resp = app_client.post("/api/v1/requirements/REQ-FUSE-1/fuse-docs", headers=admin_headers)
    data = resp.json()["data"]
    assert data["literals"] == 1 and data["matched"] == 1 and data["proposed"] == 1

    # 关系进待确认队列，source=DOC_PARSE
    pending = app_client.get("/api/v1/trace/relations/pending?status=proposed",
                             headers=admin_headers).json()["data"]
    mine = [r for r in pending["items"]
            if (r.get("src") or {}).get("id") == "REQ-FUSE-1" or r.get("src_id") == "REQ-FUSE-1"]
    assert len(mine) == 1 and mine[0]["source"] == "DOC_PARSE"

    # 幂等：再跑一次不重复
    again = app_client.post("/api/v1/requirements/REQ-FUSE-1/fuse-docs",
                            headers=admin_headers).json()["data"]
    assert again["proposed"] == 0


def test_source_badges(app_client, admin_headers) -> None:
    """仅文档 / 仅代码 / 文档+代码 徽标聚合正确。"""
    from app.db import SessionLocal
    from app import doc_fusion

    _seed()
    with SessionLocal() as db:
        badges = doc_fusion.requirement_source_badges(db, "ecommerce")
    # REQ-FUSE-1：有文档、无 confirmed 关系 → 仅文档
    assert badges["REQ-FUSE-1"] == "仅文档"
    # REQ-FUSE-2：挖掘标记 + confirmed 关系 → 仅代码
    assert badges["REQ-FUSE-2"] == "仅代码"

    # 确认融合关系后 → 文档+代码
    pending = app_client.get("/api/v1/trace/relations/pending?status=proposed",
                             headers=admin_headers).json()["data"]
    ids = [r.get("relationId") or r.get("id") for r in pending["items"]
           if (r.get("src") or {}).get("id") == "REQ-FUSE-1"]
    app_client.post("/api/v1/trace/relations/batch-confirm", headers=admin_headers,
                    json={"ids": ids})
    with SessionLocal() as db:
        badges = doc_fusion.requirement_source_badges(db, "ecommerce")
    assert badges["REQ-FUSE-1"] == "文档+代码"

    # 实体来源：被 DOC_PARSE 关系触碰的接口带 DOC_PARSE 来源
    with SessionLocal() as db:
        sources = doc_fusion.entity_sources(db, "ecommerce", "api", "api:POST:/api/fusion/login")
    assert "DOC_PARSE" in sources


def test_requirement_impl_states(app_client, admin_headers) -> None:
    """实现状态（子需求级）：已实现 / 未实现 / 文档未覆盖，以 confirmed 代码关系为准。"""
    from app.db import SessionLocal
    from app import doc_fusion
    from app.models import Project, Requirement
    from app.trace_models import TraceRelation
    import uuid
    from sqlalchemy import text

    pid = "impl-state"
    # 独立数据，避免与其它用例共享的 confirmed 状态耦合
    with SessionLocal() as db:
        db.execute(text("DELETE FROM trace_relations WHERE project_id = :p"), {"p": pid})
        db.execute(text("DELETE FROM requirements WHERE project_id = :p"), {"p": pid})
        db.execute(text("DELETE FROM projects WHERE id = :p"), {"p": pid})
        db.commit()
        db.merge(Project(id=pid, name="impl-state", description=""))
        # 纯文档、无代码关系 → 未实现
        db.merge(Requirement(id="IMPL-DOC", project_id=pid, kind="sub", title="纯文档", doc_name="文档.md", points=[]))
        # 代码逆向 + confirmed 关系、无文档 → 文档未覆盖
        db.merge(Requirement(id="IMPL-CODE", project_id=pid, kind="sub", title="纯代码", doc_name="代码挖掘：svc/mod", points=[]))
        db.merge(TraceRelation(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, "impl-code")), project_id=pid,
            src_type="requirement", src_id="IMPL-CODE", rel_type="TRIGGERS",
            dst_type="api", dst_id="api:X", source="AI_INFER", status="confirmed"))
        # 文档 + confirmed 关系 → 已实现
        db.merge(Requirement(id="IMPL-BOTH", project_id=pid, kind="sub", title="已实现", doc_name="both.md", points=[]))
        db.merge(TraceRelation(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, "impl-both")), project_id=pid,
            src_type="requirement", src_id="IMPL-BOTH", rel_type="TRIGGERS",
            dst_type="api", dst_id="api:Y", source="DOC_PARSE", status="confirmed"))
        db.commit()

    with SessionLocal() as db:
        states = doc_fusion.requirement_impl_states(db, pid)
    assert states["IMPL-DOC"] == "未实现"
    assert states["IMPL-CODE"] == "文档未覆盖"
    assert states["IMPL-BOTH"] == "已实现"


def test_title_conflict_detection(app_client, admin_headers) -> None:
    """同名冲突只报不并。"""
    from app.db import SessionLocal
    from app import doc_fusion

    _seed()
    with SessionLocal() as db:
        hit = doc_fusion.find_title_conflict(db, "ecommerce", "融合演示需求")
        assert hit == "REQ-FUSE-1"
        # 空白与自身排除
        assert doc_fusion.find_title_conflict(db, "ecommerce", "融合演示需求",
                                              exclude_id="REQ-FUSE-1") == ""
        assert doc_fusion.find_title_conflict(db, "ecommerce", "  ") == ""
