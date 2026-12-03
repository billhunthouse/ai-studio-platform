"""需求挖掘器（POST /requirements/mine/preview|apply）验收测试。

聚类规则（前缀/脊柱/角色推断）、落库结构（模块主需求+功能点子需求+proposed 关系）、
幂等重跑、人工需求不受影响。
"""
from __future__ import annotations

import pytest


def _seed_apis() -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi

    rows = [
        # (id, service, method, path, summary, auth)
        ("api:GET:/api/mine/orders", "mine-svc", "GET", "/api/mine/orders", "分页查询订单", "login"),
        ("api:POST:/api/mine/orders", "mine-svc", "POST", "/api/mine/orders", "创建订单", "login"),
        ("api:GET:/api/mine/orders/{id}", "mine-svc", "GET", "/api/mine/orders/{id}", "订单详情", "login"),
        ("api:POST:/api/mine/orders/{id}/cancel", "mine-svc", "POST", "/api/mine/orders/{id}/cancel", "取消订单", "login"),
        ("api:POST:/admin/mine/orders/audit", "mine-svc", "POST", "/admin/mine/orders/audit", "审核订单", "login:admin"),
        ("api:GET:/healthz-x", "mine-svc", "GET", "/healthz-x", "健康检查", "public"),  # 无 /api 前缀，应被跳过
    ]
    with SessionLocal() as db:
        for api_id, svc, method, path, summary, auth in rows:
            db.merge(TraceApi(id=api_id, project_id="ecommerce", method=method, path=path,
                              summary=summary, service=svc, auth_requirement=auth,
                              status="active", source="CODE_SCAN"))
        db.commit()


def test_mine_preview_clustering(app_client, admin_headers) -> None:
    _seed_apis()
    data = app_client.post("/api/v1/requirements/mine/preview", headers=admin_headers).json()["data"]
    svc = next(s for s in data["systems"] if s["service"] == "mine-svc")
    module = next(m for m in svc["modules"] if m["key"] == "mine")
    # 路径脊柱聚类：orders CRUD 一组、cancel 一组、audit 一组；healthz 无前缀被跳过
    spines = {f["spine"]: f for f in module["features"]}
    assert set(spines) == {"mine/orders", "mine/orders/cancel", "mine/orders/audit"}
    assert len(spines["mine/orders"]["apis"]) == 3  # 参数段 {id} 已并入主资源组
    # 单接口功能点标题取接口 summary；多接口组取字典/资源名
    assert spines["mine/orders/cancel"]["title"] == "取消订单"
    # 角色推断：login → 登录用户；/admin → 管理员
    assert spines["mine/orders"]["role"] == "登录用户"
    assert spines["mine/orders/audit"]["role"] == "管理员"
    assert module["exists"] is False


def test_mine_apply_and_idempotent(app_client, admin_headers) -> None:
    _seed_apis()
    r1 = app_client.post("/api/v1/requirements/mine/apply", headers=admin_headers,
                         json={"moduleKeys": ["mine-svc/mine"]}).json()["data"]
    assert r1["modulesCreated"] == 1 and r1["featuresCreated"] == 3
    assert r1["relationsProposed"] == 5 + 5  # 模块级 5 接口 + 功能点级 5 接口

    # 需求结构：主需求（待评审 + 代码挖掘标记）+ 3 个子需求
    from app.db import SessionLocal
    from app.models import Requirement
    from sqlalchemy import select
    with SessionLocal() as db:
        main = db.scalar(select(Requirement).where(
            Requirement.doc_name == "代码挖掘：mine-svc/mine"))
        assert main is not None and main.status == "待评审" and main.kind == "main"
        assert main.points == ["订单", "审核订单", "取消订单"]  # 按 spine 排序；CRUD 组取资源字典名
        subs = db.scalars(select(Requirement).where(Requirement.parent_id == main.id)).all()
        assert len(subs) == 3 and all(s.kind == "sub" for s in subs)

    # 关系进 proposed（待确认队列），AI_INFER 来源
    pending = app_client.get("/api/v1/trace/relations/pending?status=proposed",
                             headers=admin_headers).json()["data"]
    mine_rels = [r for r in pending["items"] if r.get("src", {}).get("id") == main.id
                 or (r.get("src_id") == main.id)]
    assert len(mine_rels) == 5

    # 幂等重跑：不重复建需求、不重复提议关系
    r2 = app_client.post("/api/v1/requirements/mine/apply", headers=admin_headers,
                         json={"moduleKeys": ["mine-svc/mine"]}).json()["data"]
    assert r2["modulesCreated"] == 0 and r2["featuresCreated"] == 0 and r2["relationsProposed"] == 0
    assert r2["modulesUpdated"] == 1


def test_mine_apply_does_not_touch_human_requirements(app_client, admin_headers) -> None:
    """种子/人工需求（无「代码挖掘」标记）不受挖掘影响。"""
    from app.db import SessionLocal
    from app.models import Requirement
    with SessionLocal() as db:
        before = db.get(Requirement, "REQ-021")
        assert before is not None
        title_before, status_before = before.title, before.status
    app_client.post("/api/v1/requirements/mine/apply", headers=admin_headers, json={})
    with SessionLocal() as db:
        after = db.get(Requirement, "REQ-021")
        assert after.title == title_before and after.status == status_before
