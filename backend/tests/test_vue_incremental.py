"""Vue 插件增量扫描（P2）验收：组件级增量、删除失效、路由变更退化全量。"""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.db import SessionLocal
from app.models import Project
from app.trace_models import TraceApi, TracePage, TraceRelation
from scanners import vue_scanner

PID = "P-VUE"
SYS = "shop"

ROUTER = """import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/orders', component: () => import('@/views/OrderView.vue'), meta: { title: '订单列表' } },
  { path: '/users', component: () => import('@/views/UserView.vue'), meta: { title: '用户列表' } },
]
export default createRouter({ history: createWebHistory(), routes })
"""

ORDER_VIEW = '<script>\nconst url = "/api/orders"\n</script>\n'
USER_VIEW = '<script>\nconst url = "/api/users"\n</script>\n'


def _dsn() -> str:
    from app.config import settings
    return str(settings.database_url)


@pytest.fixture()
def vue_repo(tmp_path: Path):
    (tmp_path / "src/router").mkdir(parents=True)
    (tmp_path / "src/views").mkdir(parents=True)
    (tmp_path / "package.json").write_text('{"dependencies": {"vue": "^3.0.0"}}',
                                           encoding="utf-8")
    (tmp_path / "src/router/index.ts").write_text(ROUTER, encoding="utf-8")
    (tmp_path / "src/views/OrderView.vue").write_text(ORDER_VIEW, encoding="utf-8")
    (tmp_path / "src/views/UserView.vue").write_text(USER_VIEW, encoding="utf-8")
    with SessionLocal() as db:
        db.merge(Project(id=PID, name="vue 增量验收"))
        for path in ("/api/orders", "/api/users"):
            db.merge(TraceApi(id=f"api:GET:{path}", project_id=PID, method="GET",
                              path=path, summary="", service="svc", status="active",
                              source="CODE_SCAN"))
        db.commit()
    yield tmp_path
    with SessionLocal() as db:
        for stmt in (
            text("DELETE FROM trace_relations WHERE project_id=:p"),
            text("DELETE FROM trace_pages WHERE project_id=:p"),
            text("DELETE FROM trace_apis WHERE project_id=:p"),
            text("DELETE FROM projects WHERE id=:p"),
        ):
            db.execute(stmt, {"p": PID})
        db.commit()


def _rel_status(page_path: str) -> str | None:
    with SessionLocal() as db:
        row = db.scalars(select(TraceRelation).where(
            TraceRelation.project_id == PID, TraceRelation.src_type == "page",
            TraceRelation.src_id == f"page:{SYS}:{page_path}")).first()
        return row.status if row else None


def _full_scan(repo: Path) -> dict[str, int]:
    pages = vue_scanner.scan(repo, SYS)
    return vue_scanner.write_db(_dsn(), PID, SYS, pages)


def test_component_change_only_touches_that_page(vue_repo: Path) -> None:
    _full_scan(vue_repo)
    assert _rel_status("/orders") == "confirmed"
    assert _rel_status("/users") == "confirmed"

    # 订单页组件删掉接口字面量 → 增量只处理 /orders
    (vue_repo / "src/views/OrderView.vue").write_text("<script>\n</script>\n",
                                                      encoding="utf-8")
    pages, processed = vue_scanner.scan_incremental(
        vue_repo, SYS, {"src/views/OrderView.vue"}, set())
    assert processed == {f"page:{SYS}:/orders"}
    vue_scanner.write_db(_dsn(), PID, SYS, pages, only_pages=processed)

    assert _rel_status("/orders") == "stale"       # 本页关系失效
    assert _rel_status("/users") == "confirmed"    # 未触及页面不动


def test_no_component_change_skips(vue_repo: Path) -> None:
    _full_scan(vue_repo)
    pages, processed = vue_scanner.scan_incremental(
        vue_repo, SYS, {"src/styles/main.css"}, set())
    assert processed == set() and pages == []


def test_deleted_component_stales_its_page(vue_repo: Path) -> None:
    _full_scan(vue_repo)
    (vue_repo / "src/views/UserView.vue").unlink()
    pages, processed = vue_scanner.scan_incremental(
        vue_repo, SYS, set(), {"src/views/UserView.vue"})
    assert processed == {f"page:{SYS}:/users"}
    assert pages and pages[0].apis == []
    vue_scanner.write_db(_dsn(), PID, SYS, pages, only_pages=processed)
    assert _rel_status("/users") == "stale"
    assert _rel_status("/orders") == "confirmed"


def test_router_change_falls_back_to_full(vue_repo: Path) -> None:
    _full_scan(vue_repo)
    from scanners import vue_plugin
    repo_doc = {"name": "web", "system": SYS}
    result = vue_plugin.PLUGIN.scan_changed(
        vue_repo, PID, _dsn(), repo_doc, {"src/router/index.ts"}, set())
    assert "全量重扫" in result.summary


def test_plugin_has_scan_changed() -> None:
    from scanners import registry
    vue = next(p for p in registry.list_plugins() if p["key"] == "vue")
    plugin = next(p for p in registry.detect_for(vue_repo_root(), "frontend")
                  if p.key == "vue")
    assert plugin.scan_changed is not None


def vue_repo_root() -> Path:
    import tempfile
    root = Path(tempfile.mkdtemp())
    (root / "package.json").write_text('{"dependencies": {"vue": "^3.0.0"}}',
                                       encoding="utf-8")
    return root
