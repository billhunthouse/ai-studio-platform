"""需求变更轻量记录（E3）验收：实质变更留痕、无变化不记、路由不被路径参数吞掉。"""
from __future__ import annotations


def test_requirement_change_recorded(app_client, admin_headers) -> None:
    pid = "ecommerce"
    from app.store import store
    before_keys = {c["id"] for c in store.all("requirement_changes", pid)}

    # 实质变更：标题 + 优先级
    r = app_client.put("/api/v1/requirements/REQ-021", headers=admin_headers,
                       json={"title": "订单管理（E3回归）", "priority": "P0"})
    assert r.status_code == 200, r.text

    changes = [c for c in store.all("requirement_changes", pid) if c["id"] not in before_keys]
    assert len(changes) == 1
    entry = changes[0]
    assert entry["requirementId"] == "REQ-021"
    # title 一定变了；priority 视种子现状（原值即 P0 时不记）
    assert "title" in entry["fields"]
    assert entry["fields"]["title"]["after"] == "订单管理（E3回归）"

    # 无实质变化：同值再提交不新增记录
    app_client.put("/api/v1/requirements/REQ-021", headers=admin_headers,
                   json={"title": "订单管理（E3回归）", "priority": "P0"})
    changes2 = [c for c in store.all("requirement_changes", pid) if c["id"] not in before_keys]
    assert len(changes2) == 1

    # 查询端点（验证 "changes" 不被 /{requirement_id} 吞掉 → 404）
    r2 = app_client.get("/api/v1/requirements/changes?requirementId=REQ-021",
                        headers=admin_headers)
    assert r2.status_code == 200
    data = r2.json()["data"]
    assert any(c["id"] == entry["id"] for c in data)

    # 还原需求标题，避免影响其他用例
    from app.db import SessionLocal
    from app.models import Requirement
    with SessionLocal() as db:
        req = db.get(Requirement, "REQ-021")
        req.title = "订单管理"
        db.commit()
    store.delete("requirement_changes", entry["id"])
