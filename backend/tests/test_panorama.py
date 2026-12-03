"""全景追踪矩阵（GET /trace/panorama）验收测试。

树构建（需求→页面→接口→代码→表）、契约/字段透传、用例三通道聚合、
PRD 功能点回写 matchedApiIds、防环 ref 标记。
"""
from __future__ import annotations

import uuid

import pytest

RID = "REQ-PANO-1"  # 专属需求，避免与其他测试共享种子需求造成数据污染
PAGE_ID = "page:pano-demo"
API_ID = "api:GET:/api/pano/demo"
CODE_ID = "code:pano-demo"
TABLE_ID = "table:pano:public:demo"


def _rel_id(*parts: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "pano:" + ":".join(parts)))


def _seed() -> None:
    from app.db import SessionLocal
    from app.models import Requirement
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact, TracePage, TraceRelation, TraceTable

    with SessionLocal() as db:
        db.merge(Requirement(id=RID, project_id="ecommerce", kind="main",
                             title="全景演示需求", priority="P1", status="已解析",
                             owner_name="李娜", version="v1"))
        db.merge(TracePage(id=PAGE_ID, project_id="ecommerce", name="演示页面",
                           feature_domain="演示域", business_owner="王芳", status="active"))
        db.merge(TraceApi(id=API_ID, project_id="ecommerce", method="GET", path="/api/pano/demo",
                          summary="全景演示接口", service="pano", status="active", source="CODE_SCAN",
                          request_schema={"params": [{"name": "page", "in": "query", "type": "int"}],
                                          "bodyFields": [{"name": "skuId", "type": "string", "required": True}]}))
        db.merge(TraceCodeArtifact(id=CODE_ID, project_id="ecommerce", repo="demo", service="pano",
                                   api_id=API_ID, file_path="src/PanoController.java",
                                   entry_point="PanoController#demo", status="active"))
        db.merge(TraceTable(id=TABLE_ID, project_id="ecommerce", database_name="pano",
                            service="pano", schema_name="public", name="demo", status="active", source="CODE_SCAN",
                            columns=[{"name": "id", "type": "bigint", "nullable": False,
                                      "primaryKey": True, "comment": "主键"},
                                     {"name": "sku_id", "type": "varchar(64)", "nullable": True,
                                      "primaryKey": False, "comment": "商品"}]))
        for src, rel, dst in (
            (("requirement", RID), "SPLITS_INTO", ("page", PAGE_ID)),
            (("page", PAGE_ID), "TRIGGERS", ("api", API_ID)),
            (("api", API_ID), "EXPOSED_BY", ("code_artifact", CODE_ID)),
            (("api", API_ID), "READS_WRITES", ("table", TABLE_ID)),
        ):
            db.merge(TraceRelation(
                id=_rel_id(src[0], src[1], rel, dst[0], dst[1]),
                project_id="ecommerce", src_type=src[0], src_id=src[1], rel_type=rel,
                dst_type=dst[0], dst_id=dst[1], source="HUMAN", status="confirmed"))
        db.commit()

    # 用例三通道：relatedApi / codeLinks / requirementId
    store.put("testCases", "TC-PANO-1", {
        "id": "TC-PANO-1", "projectId": "ecommerce", "title": "接口关联用例",
        "priority": "P0", "status": "通过", "relatedApi": "GET /api/pano/demo"})
    store.put("testCases", "TC-PANO-2", {
        "id": "TC-PANO-2", "projectId": "ecommerce", "title": "代码关联用例",
        "priority": "P1", "status": "草稿",
        "codeLinks": [{"repoId": "R-DEMO", "methodId": "PanoController#demo"}]})
    store.put("testCases", "TC-PANO-3", {
        "id": "TC-PANO-3", "projectId": "ecommerce", "title": "需求兜底用例",
        "priority": "P2", "status": "草稿", "requirementId": RID})


def _seed_prd() -> None:
    from sqlalchemy import text

    from app.db import SessionLocal

    doc = {"sections": {
        "features": [{"id": "FR-01", "name": "演示功能点", "kind": "functional",
                      "rules": ["规则一"], "relatedApis": ["GET /api/pano/demo"]},
                     {"id": "FR-02", "name": "未关联功能点", "kind": "functional",
                      "rules": [], "relatedApis": ["POST /api/nowhere"]}],
        "businessRules": [{"text": "演示规则", "evidence": "demo.md §1"}],
    }}
    with SessionLocal() as db:
        db.execute(text(
            "INSERT INTO requirement_prd (requirement_id, project_id, doc) "
            "VALUES (:rid, 'ecommerce', CAST(:doc AS jsonb)) "
            "ON CONFLICT (requirement_id) DO UPDATE SET doc = CAST(:doc AS jsonb)"),
            {"rid": RID, "doc": __import__("json").dumps(doc, ensure_ascii=False)})
        db.commit()


def test_panorama_tree_and_channels(app_client, admin_headers) -> None:
    _seed()
    _seed_prd()
    data = app_client.get(f"/api/v1/trace/panorama?requirement_id={RID}",
                          headers=admin_headers).json()["data"]

    assert data["requirement"]["id"] == RID
    assert data["hasPrd"] is True

    # 功能点：FR-01 命中接口，FR-02 未命中（灰态，不报错）
    features = {f["id"]: f for f in data["features"]}
    assert features["FR-01"]["matchedApiIds"] == [API_ID]
    assert features["FR-02"]["matchedApiIds"] == []
    assert data["businessRules"] == [{"text": "演示规则", "evidence": "demo.md §1"}]

    # 树：需求 → 页面 → 接口 → 代码 + 表
    tree = data["tree"]
    assert tree["type"] == "requirement"
    assert [c["id"] for c in tree["cases"]] == ["TC-PANO-3"]  # 需求兜底通道
    page = tree["children"][0]
    assert page["type"] == "page" and page["relType"] == "SPLITS_INTO"
    api = page["children"][0]
    assert api["id"] == API_ID and api["relType"] == "TRIGGERS"
    # 契约透传
    assert api["contract"]["params"][0]["name"] == "page"
    assert api["contract"]["bodyFields"][0]["name"] == "skuId"
    # 用例双通道聚合到接口节点
    via = {c["id"]: c["via"] for c in api["cases"]}
    assert via == {"TC-PANO-1": "接口关联", "TC-PANO-2": "代码关联"}
    children = {c["type"]: c for c in api["children"]}
    assert children["code_artifact"]["name"] == "PanoController#demo"
    # 表字段透传
    cols = children["table"]["columns"]
    assert cols[0]["name"] == "id" and cols[0]["primaryKey"] is True
    assert cols[1]["comment"] == "商品"

    # 统计
    stats = data["stats"]
    assert stats["pages"] == 1 and stats["apis"] == 1
    assert stats["codeArtifacts"] == 1 and stats["tables"] == 1
    assert stats["cases"] == 3 and stats["uncoveredApis"] == 0


def test_panorama_requirement_not_found(app_client, admin_headers) -> None:
    resp = app_client.get("/api/v1/trace/panorama?requirement_id=REQ-NOPE",
                          headers=admin_headers)
    assert resp.status_code == 404


def test_panorama_sub_inherits_parent_pages(app_client, admin_headers) -> None:
    """子需求（功能点）沿父需求继承页面层；无页面模块区分 接口型/真缺口。"""
    import uuid as _uuid

    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Requirement
    from app.trace_models import TraceApi, TracePage, TraceRelation

    def rel_id(*parts: str) -> str:
        return str(_uuid.uuid5(_uuid.NAMESPACE_URL, "pano-inherit:" + ":".join(parts)))

    with SessionLocal() as db:
        db.merge(Requirement(id="REQ-PAR-1", project_id="ecommerce", kind="main",
                             title="父模块", status="待评审", doc_name="代码挖掘：svc-x/mod-par"))
        db.merge(Requirement(id="REQ-SUB-1", project_id="ecommerce", kind="sub",
                             parent_id="REQ-PAR-1", title="子功能点", status="待评审",
                             doc_name="代码挖掘：svc-x/mod-par#mod-par/x"))
        db.merge(TracePage(id="page:t:/par", project_id="ecommerce", name="父页面",
                           feature_domain="演示", status="active"))
        db.merge(TraceApi(id="api:GET:/api/par/x", project_id="ecommerce", method="GET",
                          path="/api/par/x", summary="子功能接口", service="svc-x",
                          status="active", source="CODE_SCAN"))
        db.merge(TraceRelation(id=rel_id("par-page"), project_id="ecommerce",
                               src_type="requirement", src_id="REQ-PAR-1", rel_type="SPLITS_INTO",
                               dst_type="page", dst_id="page:t:/par",
                               source="HUMAN", status="confirmed"))
        db.merge(TraceRelation(id=rel_id("sub-api"), project_id="ecommerce",
                               src_type="requirement", src_id="REQ-SUB-1", rel_type="TRIGGERS",
                               dst_type="api", dst_id="api:GET:/api/par/x",
                               source="AI_INFER", status="confirmed"))
        db.commit()

    data = app_client.get("/api/v1/trace/panorama?requirement_id=REQ-SUB-1",
                          headers=admin_headers).json()["data"]
    pages = [c for c in data["tree"]["children"] if c["type"] == "page"]
    assert len(pages) == 1 and pages[0]["inherited"] is True
    assert data["stats"]["pages"] == 1
    # 该接口无任何页面调用 → 有页面（继承）时不报缺口；这里 pageGap 应为空
    assert data["pageGap"] == ""

    # 接口型模块：无页面、无页面调用其接口 → infra
    data2 = app_client.get("/api/v1/trace/panorama?requirement_id=REQ-PAR-1",
                           headers=admin_headers).json()["data"]
    assert data2["stats"]["pages"] == 1  # 父级自身有页面

    # 清理
    with SessionLocal() as db:
        for rid in (rel_id("par-page"), rel_id("sub-api")):
            row = db.get(TraceRelation, rid)
            if row:
                db.delete(row)
        for model, rid in ((Requirement, "REQ-SUB-1"), (Requirement, "REQ-PAR-1"),
                           (TracePage, "page:t:/par"), (TraceApi, "api:GET:/api/par/x")):
            row = db.get(model, rid)
            if row:
                db.delete(row)
        db.commit()


def test_api_defs_sync_trace(app_client, admin_headers) -> None:
    """扫描接口同步进接口管理：幂等 + 服务分组 + 项目隔离。"""
    from app.db import SessionLocal
    from app.trace_models import TraceApi

    with SessionLocal() as db:
        db.merge(TraceApi(id="api:GET:/api/sync/demo", project_id="ecommerce", method="GET",
                          path="/api/sync/demo", summary="同步演示接口", service="sync-svc",
                          status="active", source="CODE_SCAN"))
        db.commit()

    r1 = app_client.post("/api/v1/api-defs/sync-trace", headers=admin_headers).json()["data"]
    assert r1["created"] >= 1 and r1["total"] >= 1
    # 幂等
    r2 = app_client.post("/api/v1/api-defs/sync-trace", headers=admin_headers).json()["data"]
    assert r2["created"] == 0

    defs = app_client.get("/api/v1/api-defs", headers=admin_headers).json()["data"]
    mine = [d for d in defs if d["path"] == "/api/sync/demo"]
    assert len(mine) == 1
    assert mine[0]["module"] == "sync-svc" and mine[0]["source"] == "代码扫描" \
        and mine[0]["status"] == "待调试"

    # 清理
    from app.store import store
    store.delete("apiDefs", mine[0]["id"])
    with SessionLocal() as db:
        row = db.get(TraceApi, "api:GET:/api/sync/demo")
        if row:
            db.delete(row)
        db.commit()


@pytest.fixture(scope="module", autouse=True)
def _cleanup_panorama():
    """测试数据清场：本文件写入的用例/扫描资产在模块结束后删除。"""
    yield
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact, TracePage, TraceRelation, TraceTable
    for cid in ("TC-PANO-1", "TC-PANO-2", "TC-PANO-3"):
        store.delete("testCases", cid)
    with SessionLocal() as db:
        for rid in ("api:GET:/api/pano/demo",):
            row = db.get(TraceApi, rid)
            if row:
                db.delete(row)
        db.commit()
