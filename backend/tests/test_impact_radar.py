"""变更影响雷达报告（POST /trace/impact/radar + GET /trace/impact/runs/{id}）验收测试。

雷达四块：受影响功能点（需求/页面/PRD 功能点回溯）、技术变更分类、
回归分层建议、通知清单去重；以及 run 全量回看。
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

RID = "REQ-RADAR-1"  # 专属需求，避免与其他测试共享种子需求造成数据污染
PAGE_ID = "page:radar-demo"
API_ID = "api:POST:/api/radar/demo"


def _rel_id(*parts: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "radar:" + ":".join(parts)))


def _seed() -> None:
    from app.db import SessionLocal
    from app.models import Requirement
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact, TracePage, TraceRelation

    with SessionLocal() as db:
        db.merge(Requirement(id=RID, project_id="ecommerce", kind="main",
                             title="雷达演示需求", priority="P0", status="已解析",
                             owner_name="李娜", version="v1"))
        db.merge(TracePage(id=PAGE_ID, project_id="ecommerce", name="雷达演示页面",
                           feature_domain="演示域", business_owner="王芳", status="active"))
        db.merge(TraceApi(id=API_ID, project_id="ecommerce", method="POST", path="/api/radar/demo",
                          summary="雷达演示接口", service="radar", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:radar-demo", project_id="ecommerce", repo="demo",
                                   service="radar", api_id=API_ID,
                                   file_path="src/main/java/RadarDemoController.java",
                                   entry_point="RadarDemoController#create", status="active"))
        for src, rel, dst in (
            (("requirement", RID), "SPLITS_INTO", ("page", PAGE_ID)),
            (("page", PAGE_ID), "TRIGGERS", ("api", API_ID)),
        ):
            db.merge(TraceRelation(
                id=_rel_id(src[0], src[1], rel, dst[0], dst[1]),
                project_id="ecommerce", src_type=src[0], src_id=src[1], rel_type=rel,
                dst_type=dst[0], dst_id=dst[1], source="HUMAN", status="confirmed"))
        db.commit()
        db.execute(__import__("sqlalchemy").text(
            "INSERT INTO requirement_prd (requirement_id, project_id, doc) "
            "VALUES (:rid, 'ecommerce', CAST(:doc AS jsonb)) "
            "ON CONFLICT (requirement_id) DO UPDATE SET doc = CAST(:doc AS jsonb)"),
            {"rid": RID, "doc": json.dumps({"sections": {"features": [
                {"id": "FR-77", "name": "雷达功能点", "relatedApis": ["POST /api/radar/demo"]},
            ]}}, ensure_ascii=False)})
        db.commit()

    store.put("testCases", "TC-RADAR-1", {
        "id": "TC-RADAR-1", "projectId": "ecommerce", "title": "雷达演示用例",
        "priority": "P0", "status": "通过", "relatedApi": "POST /api/radar/demo",
        "caseType": "api"})


def _build_repo(root: Path) -> None:
    (root / "src/main/java").mkdir(parents=True)
    (root / "src/main/java/RadarDemoController.java").write_text("class RadarDemoController {}")
    (root / "db/migration").mkdir(parents=True)
    (root / "db/migration/V2__add_demo.sql").write_text("ALTER TABLE demo ADD COLUMN x int;")
    (root / "src/main/resources").mkdir(parents=True)
    (root / "src/main/resources/app.yml").write_text("a: 1")
    (root / "web/src").mkdir(parents=True)
    (root / "web/src/Demo.tsx").write_text("export const x = 1;")


def test_radar_report_end_to_end(app_client, admin_headers, tmp_path: Path) -> None:
    _seed()
    repo = tmp_path / "repo"
    repo.mkdir()
    _build_repo(repo)

    snap = app_client.post("/api/v1/trace/impact/snapshots", headers=admin_headers,
                           json={"repo": str(repo), "label": "基线"}).json()["data"]

    # 全部文件做变更：代码修改 + DDL/配置/前端改动
    (repo / "src/main/java/RadarDemoController.java").write_text("class RadarDemoController { void c() {} }")
    (repo / "db/migration/V2__add_demo.sql").write_text("ALTER TABLE demo ADD COLUMN x bigint;")
    (repo / "src/main/resources/app.yml").write_text("a: 2")
    (repo / "web/src/Demo.tsx").write_text("export const x = 2;")

    result = app_client.post("/api/v1/trace/impact/radar", headers=admin_headers,
                             json={"mode": "snapshot", "repo": str(repo),
                                   "snapshotId": snap["id"]}).json()["data"]

    # analyze 原契约保持不变
    assert [a["apiId"] for a in result["affectedApis"]] == [API_ID]
    assert result["runId"].startswith("IMP-")

    radar = result["radar"]

    # 1. 受影响功能点：回溯到需求 REQ-021（含 PRD 功能点）与页面（含业务方）
    reqs = {r["id"]: r for r in radar["affectedFeatures"]["requirements"]}
    assert RID in reqs
    assert reqs[RID]["features"] == [{"id": "FR-77", "name": "雷达功能点"}]
    pages = {p["id"]: p for p in radar["affectedFeatures"]["pages"]}
    assert pages[PAGE_ID]["owner"] == "王芳"

    # 2. 技术变更分类：代码 / DDL / 配置 / 前端 四组各就各位
    groups = {g["kind"]: [f["path"] for f in g["files"]] for g in radar["changeGroups"]}
    assert any(p.endswith("RadarDemoController.java") for p in groups.get("code", []))
    assert any(p.endswith("V2__add_demo.sql") for p in groups.get("ddl", []))
    assert any(p.endswith("app.yml") for p in groups.get("config", []))
    assert any(p.endswith("Demo.tsx") for p in groups.get("frontend", []))

    # 3. 回归分层：P0 用例进 P0 必跑层
    tiers = {t["tier"]: [c["caseId"] for c in t["cases"]] for t in radar["regression"]["tiers"]}
    assert tiers["P0 必跑"] == ["TC-RADAR-1"]
    assert radar["regression"]["gaps"] == []  # 接口有用例覆盖，无缺口
    assert "回归计划" in radar["regression"]["planHint"]

    # 4. 通知清单：页面业务方 + 需求负责人，target+role 去重
    roles = {(n["target"], n["role"]) for n in radar["notifications"]}
    assert ("王芳", "页面业务方") in roles
    assert ("李娜", "需求负责人") in roles
    assert len(roles) == len(radar["notifications"])

    # 5. run 全量回看
    run = app_client.get(f"/api/v1/trace/impact/runs/{result['runId']}",
                         headers=admin_headers).json()["data"]
    assert run["full"] is True
    assert run["kind"] == "radar"
    assert run["result"]["radar"]["affectedFeatures"]["requirements"]


def test_radar_uncovered_api_gaps(app_client, admin_headers, tmp_path: Path) -> None:
    """未覆盖接口进 gaps（建议补用例），不混入回归推荐。"""
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceCodeArtifact

    with SessionLocal() as db:
        db.merge(TraceApi(id="api:GET:/api/radar/bare", project_id="ecommerce", method="GET",
                          path="/api/radar/bare", summary="无覆盖接口", service="radar",
                          status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:radar-bare", project_id="ecommerce", repo="demo",
                                   service="radar", api_id="api:GET:/api/radar/bare",
                                   file_path="src/main/java/RadarBareController.java",
                                   entry_point="RadarBareController#get", status="active"))
        db.commit()

    repo = tmp_path / "repo2"
    (repo / "src/main/java").mkdir(parents=True)
    target = repo / "src/main/java/RadarBareController.java"
    target.write_text("class RadarBareController {}")
    snap = app_client.post("/api/v1/trace/impact/snapshots", headers=admin_headers,
                           json={"repo": str(repo), "label": "基线"}).json()["data"]
    target.write_text("class RadarBareController { void g() {} }")

    result = app_client.post("/api/v1/trace/impact/radar", headers=admin_headers,
                             json={"mode": "snapshot", "repo": str(repo),
                                   "snapshotId": snap["id"]}).json()["data"]
    gaps = result["radar"]["regression"]["gaps"]
    assert [g["apiId"] for g in gaps] == ["api:GET:/api/radar/bare"]
    assert "建议补充接口用例" in gaps[0]["suggestion"]


@pytest.fixture(scope="module", autouse=True)
def _cleanup_radar():
    yield
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi
    for cid in ("TC-RADAR-1",):
        store.delete("testCases", cid)
    with SessionLocal() as db:
        for rid in ("api:POST:/api/radar/demo", "api:GET:/api/radar/bare"):
            row = db.get(TraceApi, rid)
            if row:
                db.delete(row)
        db.commit()
