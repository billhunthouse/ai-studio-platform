"""Vue 前端页面层扫描器（scanners/vue_scanner.py）验收测试。

路由解析（嵌套 children、布局过滤、meta.title）、页面→接口字面量关联、
需求→页面模块名推断（proposed 进待确认）、幂等重扫。
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROUTER_TS = """
import { createRouter } from 'vue-router'
const router = createRouter({
  routes: [
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: '登录' } },
    {
      path: '/',
      component: () => import('@/layouts/MallLayout.vue'),
      children: [
        { path: '', name: 'home', component: () => import('@/views/HomeView.vue'),
          meta: { title: '首页' } },
        { path: 'cart', name: 'cart', component: () => import('@/views/CartView.vue'),
          meta: { title: '购物车' } },
      ],
    },
  ],
})
"""

CART_VIEW = """
<template><div /></template>
<script setup lang="ts">
import { fetchCart } from '@/api/cart'
</script>
"""

API_CART_TS = """
import http from '@/utils/http'
export function fetchCart() { return http({ url: '/api/cart', method: 'GET' }) }
export function addItem() { return http({ url: `/api/cart/items`, method: 'POST' }) }
"""


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "mall"
    (repo / "src/router").mkdir(parents=True)
    (repo / "src/router/index.ts").write_text(ROUTER_TS, encoding="utf-8")
    (repo / "src/views").mkdir()
    (repo / "src/views/HomeView.vue").write_text("<template><div/></template>", encoding="utf-8")
    (repo / "src/views/LoginView.vue").write_text("<template><div/></template>", encoding="utf-8")
    (repo / "src/views/CartView.vue").write_text(CART_VIEW, encoding="utf-8")
    (repo / "src/api").mkdir()
    (repo / "src/api/cart.ts").write_text(API_CART_TS, encoding="utf-8")
    return repo


def test_parse_routes_nested(tmp_path: Path) -> None:
    from scanners.vue_scanner import parse_routes

    repo = _make_repo(tmp_path)
    pages = parse_routes(repo / "src/router/index.ts")
    by_path = {p.path: p for p in pages}
    # 布局组件不当页面；children 继承父前缀
    assert set(by_path) == {"/login", "/", "/cart"}
    assert by_path["/cart"].name == "购物车"
    assert by_path["/"].name == "首页"
    assert by_path["/cart"].component == "@/views/CartView.vue"


def test_scan_resolves_api_literals(tmp_path: Path) -> None:
    from scanners.vue_scanner import scan

    repo = _make_repo(tmp_path)
    pages = {p.path: p for p in scan(repo, "mall-h5")}
    # 页面组件的 @/api/cart 一级导入被跟随，模板字符串 ${} 归一化
    assert pages["/cart"].apis == ["/api/cart", "/api/cart/items"]
    assert pages["/login"].apis == []


def test_write_db_links_and_idempotent(app_client, admin_headers, tmp_path: Path) -> None:
    import uuid as _uuid

    from app.db import SessionLocal
    from app.models import Requirement
    from app.trace_models import TraceApi, TracePage, TraceRelation

    from scanners.vue_scanner import scan, write_db

    # 素材：购物车接口 + 挖掘模块需求（module key=cart）
    with SessionLocal() as db:
        db.merge(TraceApi(id="api:GET:/api/cart", project_id="ecommerce", method="GET",
                          path="/api/cart", summary="购物车列表", service="commerce-service",
                          status="active", source="CODE_SCAN"))
        db.merge(TraceApi(id="api:POST:/api/cart/items", project_id="ecommerce", method="POST",
                          path="/api/cart/items", summary="加入购物车", service="commerce-service",
                          status="active", source="CODE_SCAN"))
        db.merge(Requirement(id="REQ-VUE-1", project_id="ecommerce", kind="main",
                             title="购物车（commerce-service）", status="待评审",
                             doc_name="代码挖掘：commerce-service/cart", points=[]))
        db.commit()

    repo = _make_repo(tmp_path)
    pages = scan(repo, "mall-h5")

    import os
    dsn = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    s1 = write_db(dsn, "ecommerce", "mall-h5", pages)
    assert s1["pages"] == 3
    # 页面→接口 confirmed 硬证据
    assert s1["pageApiLinks"] == 2  # /cart 页调两个购物车接口
    # 需求→页面 proposed 推断（/cart 首段 == 模块 key cart）
    assert s1["reqPageLinks"] == 1

    with SessionLocal() as db:
        page = db.get(TracePage, "page:mall-h5:/cart")
        assert page is not None and page.name == "购物车"
        rel = db.scalar(__import__("sqlalchemy").select(TraceRelation).where(
            TraceRelation.src_id == "REQ-VUE-1", TraceRelation.dst_id == "page:mall-h5:/cart"))
        assert rel is not None and rel.status == "proposed" and rel.source == "AI_INFER"

    # 幂等重扫：页面数不变；关系先清后写（同 java_scanner 语义），库内不重复
    s2 = write_db(dsn, "ecommerce", "mall-h5", pages)
    assert s2["pages"] == 3
    with SessionLocal() as db:
        from sqlalchemy import func, select
        n = db.scalar(select(func.count()).select_from(TraceRelation).where(
            TraceRelation.src_id == "page:mall-h5:/cart", TraceRelation.rel_type == "TRIGGERS"))
        assert n == 2  # 两个接口各一条，无重复
        n_req = db.scalar(select(func.count()).select_from(TraceRelation).where(
            TraceRelation.src_id == "REQ-VUE-1", TraceRelation.dst_id == "page:mall-h5:/cart"))
        assert n_req == 1  # AI_INFER 关系不重建也不复制

    # 清理（避免影响其他测试的 overview 统计）
    with SessionLocal() as db:
        for rid in ("api:GET:/api/cart", "api:POST:/api/cart/items"):
            row = db.get(TraceApi, rid)
            if row:
                db.delete(row)
        req = db.get(Requirement, "REQ-VUE-1")
        if req:
            db.delete(req)
        page = db.get(TracePage, "page:mall-h5:/cart")
        if page:
            db.delete(page)
        for rel in db.scalars(__import__("sqlalchemy").select(TraceRelation).where(
                TraceRelation.src_id.in_(["REQ-VUE-1", "page:mall-h5:/cart", "page:mall-h5:/",
                                          "page:mall-h5:/login"]))).all():
            db.delete(rel)
        db.commit()


def test_alias_bridge_matching(app_client, admin_headers, tmp_path: Path) -> None:
    """同义词桥接：页面 /inventory 应链到挖掘模块 stocks（命名不一致补配）。"""
    import os

    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Requirement
    from app.trace_models import TraceApi, TracePage, TraceRelation
    from scanners.vue_scanner import scan, write_db

    with SessionLocal() as db:
        db.merge(TraceApi(id="api:GET:/admin/stocks", project_id="ecommerce", method="GET",
                          path="/admin/stocks", summary="库存列表", service="commerce-service",
                          status="active", source="CODE_SCAN"))
        db.merge(Requirement(id="REQ-ALIAS-1", project_id="ecommerce", kind="main",
                             title="库存（commerce-service）", status="待评审",
                             doc_name="代码挖掘：commerce-service/stocks", points=[]))
        db.commit()

    repo = tmp_path / "admin"
    (repo / "src/router").mkdir(parents=True)
    (repo / "src/router/index.ts").write_text(
        "{ path: '/inventory', component: () => import('@/views/InventoryView.vue'), meta: { title: '库存管理' } }",
        encoding="utf-8")
    (repo / "src/views").mkdir()
    (repo / "src/views/InventoryView.vue").write_text(
        "<script setup>const u = '/admin/stocks'</script>", encoding="utf-8")

    dsn = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    pages = scan(repo, "admin-web-test")
    stats = write_db(dsn, "ecommerce", "admin-web-test", pages)
    assert stats["pages"] == 1
    assert stats["reqPageLinks"] == 1  # inventory → stocks 别名桥接成功

    with SessionLocal() as db:
        rel = db.scalar(select(TraceRelation).where(
            TraceRelation.src_id == "REQ-ALIAS-1",
            TraceRelation.dst_id == "page:admin-web-test:/inventory"))
        assert rel is not None and rel.status == "proposed"
        assert "同义词" in (rel.note or "")
        # 清理，避免影响其他测试
        db.delete(rel)
        row = db.get(TraceApi, "api:GET:/admin/stocks")
        if row:
            db.delete(row)
        req = db.get(Requirement, "REQ-ALIAS-1")
        if req:
            db.delete(req)
        page = db.get(TracePage, "page:admin-web-test:/inventory")
        if page:
            db.delete(page)
        for r2 in db.scalars(select(TraceRelation).where(
                TraceRelation.src_id == "page:admin-web-test:/inventory")).all():
            db.delete(r2)
        db.commit()
