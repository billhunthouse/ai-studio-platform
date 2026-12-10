"""需求挖掘器（Requirement Miner）：无历史文档时，从代码扫描资产逆向需求骨架。

分层：系统（服务）→ 业务模块（路径前缀聚类）→ 功能需求点（资源 CRUD 组）。

设计原则：
- 只认已扫描的接口资产（trace_apis，含 summary/鉴权/参数/关联表），全部规则化、离线可用；
- 生成的是"需求骨架 + 代码证据"：业务背景/价值/NFR 留白待人补，标题带「代码逆向」来源标记；
- 落库全部走审核流：需求 status=待评审，关系 source=AI_INFER + status=proposed（进待确认队列）；
- 幂等：以 doc_name = "代码挖掘:{service}/{module}" 为业务键 upsert，重跑只同步不重复；
- 需求→接口关系建在两层：模块需求 → 模块全部接口；功能点子需求 → 该资源组接口。
"""
from __future__ import annotations

import contextvars
from contextlib import contextmanager

import re
import uuid as _uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .logic import next_numeric_id
from .models import Requirement
from .trace_models import TraceApi, TraceRelation

# 路径前缀（角色判定时也用：/admin 默认管理端）
_PREFIXES = ("/api/", "/admin/")

# 常见电商资源的模块/功能点中文名（启发式字典，人审时可改；未知资源回退英文 spine）
RESOURCE_CN = {
    "orders": "订单", "order": "订单", "cart": "购物车", "addresses": "收货地址", "address": "收货地址",
    "favorites": "收藏", "history": "浏览足迹", "products": "商品", "product": "商品",
    "skus": "SKU", "sku": "SKU", "stocks": "库存", "stock": "库存", "warehouses": "仓库",
    "auth": "认证账户", "members": "会员", "member": "会员", "coupons": "优惠券", "coupon": "优惠券",
    "aftersales": "售后", "after-sales": "售后", "refunds": "退款", "files": "文件",
    "categories": "商品分类", "category": "商品分类", "brands": "品牌", "brand": "品牌",
    "attributes": "规格属性", "users": "用户", "dashboard": "工作台", "reviews": "评价",
    "comments": "评价", "pay": "支付", "payment": "支付", "payments": "支付", "logistics": "物流",
    "search": "搜索", "profile": "个人资料", "points": "积分", "benefits": "权益",
    "login": "登录", "logout": "登出", "sms": "短信验证码", "refresh": "令牌刷新",
    "customers": "顾客", "customer": "顾客", "depts": "部门", "dept": "部门",
    "dicts": "字典", "dict": "字典", "dict-items": "字典项", "me": "当前用户",
}


# 扫描器对无 @Operation 注解接口的 summary 回退是 "METHOD /path"——机器串，不能当标题
_MACHINE_SUMMARY = re.compile(r"^(GET|POST|PUT|DELETE|PATCH)\s+/", re.I)


def _humanize(segment: str) -> str:
    """英文脊柱段 → 可读名：词典命中用中文；否则 kebab/camel 拆词。"""
    cn = _cn(segment)
    if cn != segment:
        return cn
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", segment.replace("-", " ").replace("_", " "))


def _feature_title(spine: str, module_key: str, group: list[TraceApi]) -> str:
    """功能点标题回退链：人写的 summary → 资源词典 → 模块名·人性化脊柱。绝不显示 METHOD+path。"""
    if len(group) == 1 and group[0].summary and not _MACHINE_SUMMARY.match(group[0].summary):
        return group[0].summary
    last = spine.split("/")[-1]
    if len(spine.split("/")) == 1:
        return _cn(module_key)
    cn = _cn(last)
    if cn != last:
        return cn
    return f"{_cn(module_key)} · {_humanize(last)}"

_PARAM_SEG = re.compile(r"^\{.*\}$")


def _spine(path: str) -> tuple[str, str] | None:
    """路径 → （模块 key, 资源脊柱）。参数段剔除；/api//admin 之外的返回 None。"""
    for prefix in _PREFIXES:
        if path.startswith(prefix):
            segs = [s for s in path[len(prefix):].split("/") if s and not _PARAM_SEG.match(s)]
            if not segs:
                return None
            return segs[0], "/".join(segs)
    return None


_RESOURCE_NAMES: contextvars.ContextVar[dict] = contextvars.ContextVar(
    "req_miner_resource_names", default={})


@contextmanager
def _names(names):
    """临时叠加资源中文词典（scan_profile.resourceCn 项目级合并结果）。

    用 contextvars 而非模块变量：并发导入任务（不同项目不同画像）互不串扰。"""
    token = _RESOURCE_NAMES.set(dict(names or {}))
    try:
        yield
    finally:
        _RESOURCE_NAMES.reset(token)


def _cn(resource: str) -> str:
    names = _RESOURCE_NAMES.get()
    return names.get(resource) or RESOURCE_CN.get(resource, resource)


def _role_of(auth: str, path: str) -> str:
    a = (auth or "").lower()
    if "admin" in a or path.startswith("/admin/"):
        return "管理员"
    if "login" in a:
        return "登录用户"
    return "访客"


def mine(db: Session, pid: str, resource_names=None) -> dict[str, Any]:
    """预览（resource_names：scan_profile 资源词典覆盖，可空）。"""
    with _names(resource_names):
        return _mine(db, pid)


def _mine(db: Session, pid: str) -> dict[str, Any]:
    """预览：从接口资产聚类出 系统→模块→功能点 需求草案树（不落库）。"""
    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active").order_by(TraceApi.path)).all()

    # service → module → spine → apis
    tree: dict[str, dict[str, dict[str, list[TraceApi]]]] = {}
    for api in apis:
        sp = _spine(api.path)
        if not sp:
            continue
        module_key, spine = sp
        tree.setdefault(api.service or "unknown", {}).setdefault(module_key, {}).setdefault(spine, []).append(api)

    # 已存在的挖掘需求（幂等标记：doc_name 前缀）
    existing = {
        r.doc_name: r for r in db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
        if (r.doc_name or "").startswith("代码挖掘：")
    }

    systems: list[dict[str, Any]] = []
    total_modules = total_features = 0
    for service, modules in sorted(tree.items()):
        mod_items = []
        for module_key, spines in sorted(modules.items()):
            marker = f"代码挖掘：{service}/{module_key}"
            features = []
            for spine, group in sorted(spines.items()):
                features.append({
                    "spine": spine,
                    "title": _feature_title(spine, module_key, group),
                    "role": _role_of(group[0].auth_requirement, group[0].path),
                    "apis": [{"id": a.id, "method": a.method, "path": a.path, "summary": a.summary}
                             for a in group],
                })
            api_count = sum(len(f["apis"]) for f in features)
            mod_items.append({
                "key": module_key, "title": _cn(module_key), "service": service,
                "apiCount": api_count, "features": features,
                "exists": marker in existing, "existingId": existing[marker].id if marker in existing else "",
            })
            total_modules += 1
            total_features += len(features)
        systems.append({"service": service, "modules": mod_items})

    return {
        "systems": systems,
        "stats": {
            "apis": len(apis), "modules": total_modules, "features": total_features,
            "existingModules": sum(1 for s in systems for m in s["modules"] if m["exists"]),
        },
    }


def _new_req_id(db: Session) -> str:
    items = db.scalars(select(Requirement.id)).all()
    return f"REQ-{next_numeric_id([{'id': item} for item in items], 'id', 'REQ'):03d}"


def _ensure_relation(db: Session, pid: str, src_id: str, api_id: str) -> bool:
    """需求→接口 TRIGGERS 关系（AI_INFER + proposed，进待确认队列）。已存在跳过。"""
    existing = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid,
        TraceRelation.src_type == "requirement", TraceRelation.src_id == src_id,
        TraceRelation.rel_type == "TRIGGERS",
        TraceRelation.dst_type == "api", TraceRelation.dst_id == api_id,
    )).first()
    if existing:
        return False
    db.add(TraceRelation(
        id=str(_uuid.uuid4()), project_id=pid,
        src_type="requirement", src_id=src_id, rel_type="TRIGGERS",
        dst_type="api", dst_id=api_id, source="AI_INFER", confidence=80,
        status="proposed", note="需求挖掘器：按接口路径聚类推断",
    ))
    return True


def apply(db: Session, pid: str, module_keys: list[str] | None = None,
          resource_names=None) -> dict[str, Any]:
    """落库：模块→主需求（待评审），功能点→子需求，需求→接口 proposed 关系。幂等。"""
    preview = mine(db, pid, resource_names)
    wanted = set(module_keys or [])

    existing = {
        r.doc_name: r for r in db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
        if (r.doc_name or "").startswith("代码挖掘：")
    }

    created_main = updated_main = created_sub = relations = 0
    touched: list[str] = []
    for system in preview["systems"]:
        for module in system["modules"]:
            key = f"{system['service']}/{module['key']}"
            if wanted and key not in wanted and module["key"] not in wanted:
                continue
            marker = f"代码挖掘：{key}"
            points = [f["title"] for f in module["features"]]
            desc = (
                f"由需求挖掘器从代码逆向生成（{system['service']} · {module['apiCount']} 个接口）。\n"
                f"业务背景、目标与非功能需求待人工补充。"
            )
            main = existing.get(marker)
            if main:
                touched.append(main.id)
                main.points = points  # 同步功能点清单；状态等人工字段不动
                # 存量修复：早期标题带服务后缀（服务归属在 doc_name/description，标题保持干净）
                if re.search(r"（[^）]+-service）$", main.title):
                    main.title = module["title"]
                updated_main += 1
            else:
                main = Requirement(
                    id=_new_req_id(db), project_id=pid, kind="main",
                    title=module["title"], priority="P1",
                    status="待评审", description=desc, doc_name=marker, points=points,
                )
                db.add(main)
                db.flush()
                created_main += 1
                touched.append(main.id)

            # 模块级：主需求 → 模块全部接口
            for feature in module["features"]:
                for api in feature["apis"]:
                    if _ensure_relation(db, pid, main.id, api["id"]):
                        relations += 1

            # 功能点级：子需求 → 资源组接口
            for feature in module["features"]:
                sub_marker = f"{marker}#{feature['spine']}"
                sub = existing.get(sub_marker)
                if sub:
                    # 存量修复：机器串/原始英文脊柱标题 → 人性化标题（人工改过的名字不动）
                    t = sub.title or ""
                    if (_MACHINE_SUMMARY.match(t) or re.fullmatch(r"[a-z0-9\-/ ]+", t)) \
                            and t != feature["title"]:
                        sub.title = feature["title"]
                if not sub:
                    sub = Requirement(
                        id=_new_req_id(db), project_id=pid, kind="sub", parent_id=main.id,
                        title=feature["title"], priority="P1", status="待评审",
                        description=f"功能点（代码逆向）：{feature['spine']} · 角色推断 {feature['role']}",
                        doc_name=sub_marker, points=[],
                    )
                    db.add(sub)
                    db.flush()
                    created_sub += 1
                for api in feature["apis"]:
                    if _ensure_relation(db, pid, sub.id, api["id"]):
                        relations += 1

    db.commit()
    return {
        "_minedIds": touched,  # 流水线用：本次涉及的主需求 id
        "modulesCreated": created_main, "modulesUpdated": updated_main,
        "featuresCreated": created_sub, "relationsProposed": relations,
        "message": (
            f"已生成 {created_main} 个模块需求（更新 {updated_main}）、{created_sub} 个功能点，"
            f"提议 {relations} 条需求→接口关系（待确认队列审核后生效）"
        ),
    }


# ---------------------------------------------------------------------------
# App 功能挖掘（无后端接口的 App 项目，需求来源多源化 · 决策 C）
# 数据源：docs/manual-test.md 手测清单（首选）→ lib/features/*（兜底）→ README
# 落库策略与 apply 一致：模块→主需求、功能点→子需求，doc_name 用「功能挖掘：」前缀区分，
# 幂等、只读、走审核流（status=待评审）。
# ---------------------------------------------------------------------------

def mine_app(db: Session, pid: str, repo_path: str) -> dict[str, Any]:
    """预览：从 App 项目路径扫描出 系统→功能模块→功能点 草案树（不落库）。"""
    from .app_scanner import scan as _app_scan
    scan_result = _app_scan(repo_path)

    # 已存在的挖掘需求（幂等标记：doc_name 前缀「功能挖掘：」）
    existing = {
        r.doc_name: r for r in db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
        if (r.doc_name or "").startswith("功能挖掘：")
    }

    systems: list[dict[str, Any]] = []
    total_modules = total_features = 0
    for system in scan_result["systems"]:
        service = system["service"]
        mod_items = []
        for module in system["modules"]:
            marker = f"功能挖掘：{service}/{module['key']}"
            features = [{
                "spine": f["spine"],
                "title": f["title"],
                "evidence": f.get("evidence", "manual-test"),
            } for f in module["features"]]
            mod_items.append({
                "key": module["key"], "title": module["title"], "service": service,
                "source": module.get("source", "manual-test"),
                "featureCount": len(features), "features": features,
                "exists": marker in existing, "existingId": existing[marker].id if marker in existing else "",
            })
            total_modules += 1
            total_features += len(features)
        systems.append({"service": service, "modules": mod_items})

    return {
        "app": scan_result.get("app", {}),
        "systems": systems,
        "stats": {
            "modules": total_modules, "features": total_features,
            "sources": scan_result.get("stats", {}).get("sources", []),
            "existingModules": sum(1 for s in systems for m in s["modules"] if m["exists"]),
        },
    }


def apply_app(db: Session, pid: str, repo_path: str, module_keys: list[str] | None = None) -> dict[str, Any]:
    """落库：App 功能模块→主需求（待评审）、功能点→子需求。幂等，走审核流。"""
    preview = mine_app(db, pid, repo_path)
    wanted = set(module_keys or [])

    existing = {
        r.doc_name: r for r in db.scalars(select(Requirement).where(Requirement.project_id == pid)).all()
        if (r.doc_name or "").startswith("功能挖掘：")
    }

    created_main = updated_main = created_sub = 0
    touched: list[str] = []
    for system in preview["systems"]:
        service = system["service"]
        for module in system["modules"]:
            key = f"{service}/{module['key']}"
            if wanted and key not in wanted and module["key"] not in wanted:
                continue
            marker = f"功能挖掘：{key}"
            points = [f["title"] for f in module["features"]]
            desc = (
                f"由功能挖掘器从 App 项目逆向生成（{service} · 来源 {module['source']}）。\n"
                f"业务背景、目标与非功能需求待人工补充。"
            )
            main = existing.get(marker)
            if main:
                touched.append(main.id)
                main.points = points  # 同步功能点清单；状态等人工字段不动
                updated_main += 1
            else:
                main = Requirement(
                    id=_new_req_id(db), project_id=pid, kind="main",
                    title=module["title"], priority="P1",
                    status="待评审", description=desc, doc_name=marker, points=points,
                )
                db.add(main)
                db.flush()
                created_main += 1
                touched.append(main.id)

            # 功能点级：子需求（App 无接口关系，仅建需求树）
            for feature in module["features"]:
                sub_marker = f"{marker}#{feature['spine']}"
                sub = existing.get(sub_marker)
                if sub:
                    t = sub.title or ""
                    if (_MACHINE_SUMMARY.match(t) or re.fullmatch(r"[a-z0-9\-/ ]+", t)) \
                            and t != feature["title"]:
                        sub.title = feature["title"]
                if not sub:
                    sub = Requirement(
                        id=_new_req_id(db), project_id=pid, kind="sub", parent_id=main.id,
                        title=feature["title"], priority="P1", status="待评审",
                        description=f"功能点（App 逆向）：{feature['evidence']}",
                        doc_name=sub_marker, points=[],
                    )
                    db.add(sub)
                    db.flush()
                    created_sub += 1

    db.commit()
    return {
        "_minedIds": touched,  # 流水线用：本次涉及的主需求 id
        "modulesCreated": created_main, "modulesUpdated": updated_main,
        "featuresCreated": created_sub,
        "message": (
            f"已生成 {created_main} 个模块需求（更新 {updated_main}）、{created_sub} 个功能点需求，"
            f"均进入待评审队列"
        ),
    }
