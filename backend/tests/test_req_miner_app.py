"""apply_app（App 功能挖掘落库）回归：存量 marker 更新路径不得 NameError（touched 初始化）。"""
from __future__ import annotations

from app import req_miner
from app.db import SessionLocal

_TREE = {
    "app": {"name": "demo-app"},
    "systems": [{
        "service": "demo-app",
        "modules": [{
            "key": "cart", "title": "购物车", "source": "manual-test",
            "features": [
                {"spine": "cart/add", "title": "加入购物车", "evidence": "manual-test"},
                {"spine": "cart/remove", "title": "移除商品", "evidence": "manual-test"},
            ],
        }],
    }],
    "stats": {"modules": 1, "features": 2, "sources": ["manual-test"]},
}


def _apply_twice(pid: str) -> tuple[dict, dict]:
    from app import app_scanner
    import app.req_miner as rm

    orig = app_scanner.scan
    rm_scan = lambda _path: _TREE  # noqa: E731
    # mine_app 内部 `from .app_scanner import scan`，打补丁到源模块
    app_scanner.scan = rm_scan
    try:
        with SessionLocal() as db:
            r1 = req_miner.apply_app(db, pid, "/tmp/nonexistent-app")
        with SessionLocal() as db:
            r2 = req_miner.apply_app(db, pid, "/tmp/nonexistent-app")
    finally:
        app_scanner.scan = orig
    return r1, r2


def test_apply_app_second_run_updates_without_error(app_client) -> None:
    pid = "ecommerce"
    marker = "功能挖掘：demo-app/cart"
    # 清场：删掉本项目同 marker 的旧数据，保证用例独立
    from sqlalchemy import select
    from app.models import Requirement
    with SessionLocal() as db:
        for r in db.scalars(select(Requirement).where(
                Requirement.project_id == pid, Requirement.doc_name.like(f"{marker}%"))).all():
            db.delete(r)
        db.commit()

    r1, r2 = _apply_twice(pid)

    assert r1["modulesCreated"] == 1 and r1["featuresCreated"] == 2
    assert r1["_minedIds"], "首次落库应返回涉及的主需求 id"
    # 第二次走存量更新路径（touched.append）：修复前这里 NameError
    assert r2["modulesCreated"] == 0 and r2["modulesUpdated"] == 1
    assert r2["_minedIds"] == r1["_minedIds"]
