"""系统拓扑聚合（知识图谱第二层：系统与工程间的拓扑关系）。

读时组装，不做物化缓存：
- graph：节点（含接口/表数量实时聚合 trace_apis.service）+ 边 + 统计；
- neighbors：一跳上下游展开；
- data_lineage：跨服务表血缘（同表被多服务读写，来自 confirmed READS_WRITES）；
- sync：从 repos 登记 + linkage 字面量扫描 + trace_apis 兜底，物化派生节点与边（幂等）；
- impacts_for_services：雷达报告用——受影响服务的上下游系统。

边界：RPC/MQ/配置中心 Key 在 shang-pivot 仓内无扫描证据，靠手工登记（proposed → 确认流）。
"""
from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import linkage, repos as repos_service
from .store import store
from .trace_models import TraceApi, TraceRelation, TraceSystem, TraceSystemLink

NODE_KINDS = ("system", "microservice", "frontend_app", "gateway")
LINK_TYPES = ("http_call", "rpc", "mq_pub", "mq_sub", "event",
              "gateway_route", "config_key", "cross_db_read")

LINK_TYPE_LABEL = {
    "http_call": "HTTP 调用", "rpc": "RPC 契约", "mq_pub": "MQ 发布", "mq_sub": "MQ 订阅",
    "event": "事件总线", "gateway_route": "网关路由", "config_key": "配置中心", "cross_db_read": "跨服务读表",
}
KIND_LABEL = {
    "system": "系统", "microservice": "微服务", "frontend_app": "前端应用", "gateway": "网关",
}

CONFIG_COLLECTION = "topologyConfig"
DEFAULT_PAGE_PATTERN = r"^page:([^:]+):"
DEFAULT_PAGE_APPS = {
    "admin": {"name": "管理端 Web", "platform": "web"},
    "mall": {"name": "商城 H5", "platform": "h5"},
}


def config(pid: str) -> dict[str, Any]:
    """项目级拓扑识别配置；未配置时使用通用默认值。"""
    doc = store.get(CONFIG_COLLECTION, f"cfg-{pid}", pid) or {}
    apps = {**DEFAULT_PAGE_APPS, **(doc.get("pageApps") or {})}
    return {
        "pageIdPattern": str(doc.get("pageIdPattern") or DEFAULT_PAGE_PATTERN),
        "pageApps": apps,
        # 手工页面用 page:<项目ID>:...，默认不把项目 ID 当成前端应用
        "ignorePageTokens": [pid, *(doc.get("ignorePageTokens") or [])],
    }


def save_config(pid: str, body: dict[str, Any]) -> dict[str, Any]:
    doc = {
        "id": f"cfg-{pid}", "projectId": pid,
        "pageIdPattern": str(body.get("pageIdPattern") or DEFAULT_PAGE_PATTERN),
        "pageApps": dict(body.get("pageApps") or {}),
        "ignorePageTokens": list(body.get("ignorePageTokens") or []),
    }
    store.put(CONFIG_COLLECTION, doc["id"], doc)
    return config(pid)


def _page_app_meta(pid: str, page_id: str) -> tuple[str, str] | None:
    """按项目配置从页面 ID 提取前端应用；未配置的 token 回退为 token 本身。"""
    cfg = config(pid)
    matched = re.match(cfg["pageIdPattern"], str(page_id or ""))
    if not matched or not matched.group(1):
        return None
    token = matched.group(1)
    if token in cfg["ignorePageTokens"]:
        return None
    entry = cfg["pageApps"].get(token)
    if entry:
        return str(entry.get("name") or token), str(entry.get("platform") or _platform_of(token))
    return token, _platform_of(token)


def node_id(pid: str, kind: str, name: str) -> str:
    """项目作用域节点 ID：同名服务在不同项目不会互相覆盖。"""
    return f"sys:{pid}:{kind}:{name}"


def _node_pub(s: TraceSystem) -> dict[str, Any]:
    return {
        "id": s.id, "kind": s.kind, "kindLabel": KIND_LABEL.get(s.kind, s.kind),
        "name": s.name, "platform": s.platform, "owner": s.owner,
        "repo": s.repo, "module": s.module, "description": s.description,
        "status": s.status, "source": s.source,
    }


def _link_pub(l: TraceSystemLink) -> dict[str, Any]:
    return {
        "id": str(l.id), "srcId": l.src_id, "dstId": l.dst_id,
        "linkType": l.link_type, "linkLabel": LINK_TYPE_LABEL.get(l.link_type, l.link_type),
        "contract": l.contract, "topic": l.topic, "evidence": l.evidence,
        "source": l.source, "confidence": l.confidence, "status": l.status,
        "confirmedBy": l.confirmed_by or "", "note": l.note,
    }


def graph(db: Session, pid: str, include_pending: bool = True,
          kind: str = "", link_type: str = "") -> dict[str, Any]:
    nodes_q = select(TraceSystem).where(TraceSystem.project_id == pid)
    if kind:
        nodes_q = nodes_q.where(TraceSystem.kind == kind)
    nodes = db.scalars(nodes_q).all()

    links_q = select(TraceSystemLink).where(TraceSystemLink.project_id == pid)
    if not include_pending:
        links_q = links_q.where(TraceSystemLink.status == "confirmed")
    if link_type:
        links_q = links_q.where(TraceSystemLink.link_type == link_type)
    links = db.scalars(links_q).all()

    # 节点负载：接口数 / 数据表数（按服务归属实时聚合）
    svc_api = dict(db.execute(
        select(TraceApi.service, func.count()).where(
            TraceApi.project_id == pid, TraceApi.status == "active")
        .group_by(TraceApi.service)).all())
    svc_tbl = dict(db.execute(
        select(TraceApi.service, func.count(func.distinct(TraceRelation.dst_id)))
        .join(TraceRelation, (TraceRelation.src_id == TraceApi.id)
              & (TraceRelation.project_id == pid)
              & (TraceRelation.rel_type == "READS_WRITES")
              & (TraceRelation.status == "confirmed"))
        .where(TraceApi.project_id == pid)
        .group_by(TraceApi.service)).all())

    node_items = []
    for n in nodes:
        item = _node_pub(n)
        item["stats"] = {"apiCount": svc_api.get(n.name, 0), "tableCount": svc_tbl.get(n.name, 0)}
        node_items.append(item)

    link_items = [_link_pub(l) for l in links]
    by_kind: dict[str, int] = {}
    for n in node_items:
        by_kind[n["kind"]] = by_kind.get(n["kind"], 0) + 1
    by_link: dict[str, int] = {}
    for l in link_items:
        by_link[l["linkType"]] = by_link.get(l["linkType"], 0) + 1

    return {
        "nodes": node_items,
        "links": link_items,
        "stats": {
            "nodes": len(node_items), "links": len(link_items),
            "byKind": by_kind, "byLinkType": by_link,
            "pendingLinks": sum(1 for l in link_items if l["status"] == "proposed"),
        },
    }


def neighbors(db: Session, pid: str, system_id: str) -> dict[str, Any]:
    node = db.get(TraceSystem, system_id)
    if not node or node.project_id != pid:
        raise HTTPException(404, "拓扑节点不存在")
    by_id = {s.id: s for s in db.scalars(
        select(TraceSystem).where(TraceSystem.project_id == pid)).all()}

    def pack(rows, reverse: bool) -> list[dict[str, Any]]:
        out = []
        for l in rows:
            other_id = l.src_id if reverse else l.dst_id
            other = by_id.get(other_id)
            out.append({
                "link": _link_pub(l),
                "node": _node_pub(other) if other else {"id": other_id, "name": other_id, "kind": ""},
            })
        out.sort(key=lambda x: x["link"]["linkType"])
        return out

    ups = db.scalars(select(TraceSystemLink).where(
        TraceSystemLink.project_id == pid, TraceSystemLink.dst_id == system_id,
        TraceSystemLink.status != "rejected")).all()
    downs = db.scalars(select(TraceSystemLink).where(
        TraceSystemLink.project_id == pid, TraceSystemLink.src_id == system_id,
        TraceSystemLink.status != "rejected")).all()
    return {"node": _node_pub(node), "upstream": pack(ups, True), "downstream": pack(downs, False)}


def _parse_table_id(table_id: str) -> tuple[str, str, str]:
    """兼容 table:{db}:{schema}:{name} 与 table:{db}:{name} 两类 ID。"""
    parts = str(table_id or "").split(":")
    if parts and parts[0] == "table":
        parts = parts[1:]
    if len(parts) >= 3:
        return parts[0], parts[1], ":".join(parts[2:])
    if len(parts) == 2:
        return parts[0], "", parts[1]
    return "", "", parts[0] if parts else ""


def data_lineage(db: Session, pid: str) -> dict[str, Any]:
    """跨服务表血缘：同一张表被多个服务的接口读写（confirmed READS_WRITES）。"""
    rows = db.execute(
        select(TraceRelation.dst_id, TraceApi.service, func.count())
        .join(TraceApi, (TraceApi.id == TraceRelation.src_id)
              & (TraceApi.project_id == pid))
        .where(TraceRelation.project_id == pid,
               TraceRelation.rel_type == "READS_WRITES",
               TraceRelation.status == "confirmed",
               TraceRelation.dst_type == "table")
        .group_by(TraceRelation.dst_id, TraceApi.service)
    ).all()
    by_table: dict[str, list[dict[str, Any]]] = {}
    for table_id, service, count in rows:
        by_table.setdefault(table_id, []).append({"service": service, "apiCount": count})
    items = []
    for tid, svcs in by_table.items():
        database, schema, table = _parse_table_id(tid)
        items.append({
            "tableId": tid, "table": table, "database": database, "schema": schema,
            "services": sorted(svcs, key=lambda x: -x["apiCount"]),
            "crossService": len(svcs) > 1,
        })
    items.sort(key=lambda x: (not x["crossService"], x["database"], x["table"]))
    return {"items": items,
            "stats": {"tables": len(items),
                      "crossServiceTables": sum(1 for i in items if i["crossService"])}}


def impacts_for_services(db: Session, pid: str, services: set[str]) -> list[dict[str, Any]]:
    """雷达报告用：受影响服务（按名称）的上下游系统（confirmed 边）。

    direction=upstream 表示"该系统依赖受影响服务"（需要被通知的一方）。
    """
    if not services:
        return []
    svc_ids = [s.id for s in db.scalars(select(TraceSystem).where(
        TraceSystem.project_id == pid, TraceSystem.name.in_(services),
        TraceSystem.status == "active")).all()]
    if not svc_ids:
        return []
    by_id = {s.id: s for s in db.scalars(
        select(TraceSystem).where(TraceSystem.project_id == pid)).all()}
    out: list[dict[str, Any]] = []
    links = db.scalars(select(TraceSystemLink).where(
        TraceSystemLink.project_id == pid, TraceSystemLink.status == "confirmed")).all()
    for l in links:
        if l.dst_id in svc_ids and l.src_id not in svc_ids:
            other = by_id.get(l.src_id)
            if other:
                out.append({"systemId": other.id, "name": other.name, "kind": other.kind,
                            "owner": other.owner, "linkType": l.link_type,
                            "contract": l.contract, "direction": "upstream"})
        elif l.src_id in svc_ids and l.dst_id not in svc_ids:
            other = by_id.get(l.dst_id)
            if other:
                out.append({"systemId": other.id, "name": other.name, "kind": other.kind,
                            "owner": other.owner, "linkType": l.link_type,
                            "contract": l.contract, "direction": "downstream"})
    return out


# ---------------------------------------------------------------- sync：派生节点与边物化（幂等）


def _platform_of(name: str) -> str:
    n = name.lower()
    if "admin" in n or "web" in n:
        return "web"
    if "mp" in n or "miniapp" in n or "weapp" in n:
        return "mp"
    if "app" in n:
        return "app"
    return "h5"  # mall 等 C 端默认 H5


def _upsert_node(db: Session, pid: str, kind: str, name: str, source: str,
                 platform: str = "", repo: str = "", module: str = "",
                 description: str = "") -> TraceSystem:
    nid = node_id(pid, kind, name)
    row = db.get(TraceSystem, nid)
    if row:
        return row  # 不覆盖 HUMAN 登记与已有属性
    row = TraceSystem(id=nid, project_id=pid, kind=kind, name=name, source=source,
                      platform=platform, repo=repo, module=module, description=description)
    db.add(row)
    return row


def _upsert_link(db: Session, pid: str, src: str, dst: str, link_type: str,
                 contract: str, evidence: str, source: str, status: str,
                 topic: str = "", note: str = "") -> bool:
    """按唯一键查重插入；已存在（含 rejected）不覆盖。返回是否新建。"""
    if src == dst:
        return False
    existing = db.scalars(select(TraceSystemLink).where(
        TraceSystemLink.project_id == pid, TraceSystemLink.src_id == src,
        TraceSystemLink.dst_id == dst, TraceSystemLink.link_type == link_type,
        TraceSystemLink.contract == contract)).first()
    if existing:
        return False
    db.add(TraceSystemLink(project_id=pid, src_id=src, dst_id=dst, link_type=link_type,
                           contract=contract, topic=topic, evidence=evidence,
                           source=source, status=status, note=note))
    return True


def sync(db: Session, pid: str) -> dict[str, int]:
    """从现有数据物化派生拓扑：前端应用节点、http_call 边、兜底服务节点、跨服务读表边。"""
    created_nodes = 0
    created_links = 0
    skipped = 0
    # 本批次已插入的边键：同事务内未提交，SELECT 查重看不到，必须本地去重
    batch_seen: set[tuple[str, str, str, str]] = set()

    # 1. repos 中 role=frontend 的已就绪仓库 → frontend_app 节点
    for repo in repos_service.list_repos(pid):
        if repo.get("role") != "frontend" or repo.get("status") != "已就绪":
            continue
        name = repo.get("system") or repo.get("name", "")
        before = db.get(TraceSystem, node_id(pid, "frontend_app", name))
        _upsert_node(db, pid, "frontend_app", name, "CODE_SCAN",
                     platform=_platform_of(name), repo=repo.get("name", ""))
        if not before:
            created_nodes += 1

    # 1b. 页面扫描归属（page:<app>:<path>）→ frontend_app 节点
    from .trace_models import TracePage
    page_apps: set[str] = set()
    for (page_id,) in db.execute(
            select(TracePage.id).where(TracePage.project_id == pid)).all():
        meta = _page_app_meta(pid, page_id)
        if not meta or meta[0] in page_apps:
            continue
        name, platform = meta
        page_apps.add(name)
        before = db.get(TraceSystem, node_id(pid, "frontend_app", name))
        _upsert_node(db, pid, "frontend_app", name, "CODE_SCAN",
                     platform=platform, description="由页面扫描归属派生")
        if not before:
            created_nodes += 1

    db.flush()
    services = [s for (s,) in db.execute(
        select(TraceApi.service).where(TraceApi.project_id == pid).distinct()).all() if s]
    for svc in services:
        before = db.get(TraceSystem, node_id(pid, "microservice", svc))
        _upsert_node(db, pid, "microservice", svc, "CODE_SCAN",
                     description="由接口扫描的服务归属兜底补建")
        if not before:
            created_nodes += 1

    db.flush()

    # 3. linkage 字面量扫描 → http_call 边（前端→服务、服务→服务；自调用跳过）
    # 目标服务按 apiId 反查 trace_apis.service（toRepo 是代码产物仓库名，不是服务名）
    doc = linkage.get(pid) or {}
    api_service = {a.id: a.service for a in db.scalars(
        select(TraceApi).where(TraceApi.project_id == pid)).all()}
    service_ids = {s.name: s.id for s in db.scalars(select(TraceSystem).where(
        TraceSystem.project_id == pid, TraceSystem.kind == "microservice")).all()}
    frontend_ids = {s.name: s.id for s in db.scalars(select(TraceSystem).where(
        TraceSystem.project_id == pid, TraceSystem.kind == "frontend_app")).all()}
    for link in doc.get("links") or []:
        src_name = link.get("fromSystem") or ""
        src_id = frontend_ids.get(src_name) if link.get("kind") == "frontend" else service_ids.get(src_name)
        dst_svc = api_service.get(link.get("apiId") or "", "")
        dst_id = service_ids.get(dst_svc)
        if not src_id or not dst_id:
            skipped += 1
            continue
        contract = f"{link.get('method', '')} {link.get('path', '')}".strip()
        key = (src_id, dst_id, "http_call", contract)
        if key in batch_seen:
            continue
        batch_seen.add(key)
        if _upsert_link(db, pid, src_id, dst_id, "http_call", contract,
                        link.get("fromFile", ""), "CODE_SCAN", "confirmed"):
            created_links += 1

    # 3b. 页面→接口的确认关系聚合为「前端应用 → 微服务」调用边；同一对只保留一条。
    db.flush()
    pair_counts: dict[tuple[str, str], int] = {}
    for page_id, api_id in db.execute(
            select(TraceRelation.src_id, TraceRelation.dst_id).where(
                TraceRelation.project_id == pid, TraceRelation.rel_type == "TRIGGERS",
                TraceRelation.src_type == "page", TraceRelation.status == "confirmed")).all():
        app_meta = _page_app_meta(pid, page_id)
        app_name = app_meta[0] if app_meta else ""
        svc = api_service.get(api_id, "")
        if not app_name or not svc:
            skipped += 1
            continue
        pair_counts[(app_name, svc)] = pair_counts.get((app_name, svc), 0) + 1
    existing_pairs = {(l.src_id, l.dst_id) for l in db.scalars(select(TraceSystemLink).where(
        TraceSystemLink.project_id == pid, TraceSystemLink.link_type == "http_call")).all()}
    for (app_name, svc), count in sorted(pair_counts.items()):
        src_id, dst_id = frontend_ids.get(app_name), service_ids.get(svc)
        if not src_id or not dst_id:
            skipped += 1
            continue
        if (src_id, dst_id) in existing_pairs:
            continue
        if _upsert_link(db, pid, src_id, dst_id, "http_call", "",
                        f"页面扫描：{count} 个已确认页面调用", "CODE_SCAN", "confirmed"):
            created_links += 1
            existing_pairs.add((src_id, dst_id))

    # 4. 跨服务表血缘 → cross_db_read 边（他服务读写属主服务的表）
    from .trace_models import TraceTable

    table_owner = {t.id: t.service for t in db.scalars(
        select(TraceTable).where(TraceTable.project_id == pid)).all()}
    lineage = data_lineage(db, pid)
    for item in lineage["items"]:
        if not item["crossService"]:
            continue
        owner_svc = table_owner.get(item["tableId"], "")
        for svc in item["services"]:
            reader = svc["service"]
            if reader == owner_svc:
                continue
            src = service_ids.get(reader)
            dst = service_ids.get(owner_svc)
            if not src or not dst:
                skipped += 1
                continue
            key = (src, dst, "cross_db_read", item["table"])
            if key in batch_seen:
                continue
            batch_seen.add(key)
            if _upsert_link(db, pid, src, dst, "cross_db_read", item["table"],
                            "trace_relations READS_WRITES", "CODE_SCAN", "confirmed",
                            note=f"{reader} 读写 {owner_svc} 的表 {item['table']}"):
                created_links += 1

    db.commit()
    return {"nodes": created_nodes, "links": created_links, "skipped": skipped}


# ---------------------------------------------------------------- 清单导入 / 导出 / 就绪检查

SOURCE_VALUES = {"SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME"}
LINK_STATUS_VALUES = {"proposed", "confirmed", "stale", "rejected"}


def export_manifest(db: Session, pid: str) -> dict[str, Any]:
    """导出与内部 ID 解耦的拓扑清单，可跨项目导入。"""
    nodes = db.scalars(select(TraceSystem).where(TraceSystem.project_id == pid)).all()
    links = db.scalars(select(TraceSystemLink).where(TraceSystemLink.project_id == pid)).all()
    by_id = {n.id: n for n in nodes}
    return {
        "version": 1,
        "nodes": [{
            "kind": n.kind, "name": n.name, "platform": n.platform, "owner": n.owner,
            "repo": n.repo, "module": n.module, "description": n.description,
            "status": n.status, "source": n.source,
        } for n in nodes],
        "links": [{
            "src": {"kind": by_id[l.src_id].kind, "name": by_id[l.src_id].name},
            "dst": {"kind": by_id[l.dst_id].kind, "name": by_id[l.dst_id].name},
            "linkType": l.link_type, "contract": l.contract, "topic": l.topic,
            "evidence": l.evidence, "source": l.source, "confidence": l.confidence,
            "status": l.status, "note": l.note,
        } for l in links if l.src_id in by_id and l.dst_id in by_id],
    }


def _manifest_node(raw: dict[str, Any]) -> tuple[str, str]:
    kind, name = str(raw.get("kind") or ""), str(raw.get("name") or "").strip()
    if kind not in NODE_KINDS:
        raise ValueError(f"不支持的节点类型：{kind or '<空>'}")
    if not name:
        raise ValueError("节点 name 不能为空")
    return kind, name


def import_manifest(db: Session, pid: str, manifest: dict[str, Any], *,
                    dry_run: bool = False, default_status: str = "proposed") -> dict[str, Any]:
    """导入版本化清单：节点按 (kind,name)、边按 (src,dst,type,contract) 幂等 upsert。

    校验先于写入；dryRun 只统计不落库。导入默认进入 proposed 待确认流。
    """
    if int(manifest.get("version") or 0) != 1:
        raise ValueError("仅支持 version=1 的拓扑清单")
    if default_status not in {"proposed", "confirmed"}:
        raise ValueError("status 只能是 proposed 或 confirmed")
    raw_nodes = manifest.get("nodes") or []
    raw_links = manifest.get("links") or []
    if not isinstance(raw_nodes, list) or not isinstance(raw_links, list):
        raise ValueError("nodes/links 必须是数组")

    nodes: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in raw_nodes:
        if not isinstance(raw, dict):
            raise ValueError("节点必须是对象")
        key = _manifest_node(raw)
        if key in nodes:
            raise ValueError(f"清单内节点重复：{key[0]} {key[1]}")
        source = str(raw.get("source") or "HUMAN")
        if source not in SOURCE_VALUES:
            raise ValueError(f"不支持的来源：{source}")
        nodes[key] = raw

    links: list[dict[str, Any]] = []
    seen_links: set[tuple[tuple[str, str], tuple[str, str], str, str]] = set()
    for raw in raw_links:
        if not isinstance(raw, dict):
            raise ValueError("边必须是对象")
        if not isinstance(raw.get("src"), dict) or not isinstance(raw.get("dst"), dict):
            raise ValueError("边的 src/dst 必须是 {kind,name} 对象")
        src, dst = _manifest_node(raw["src"]), _manifest_node(raw["dst"])
        link_type = str(raw.get("linkType") or "")
        if link_type not in LINK_TYPES:
            raise ValueError(f"不支持的边类型：{link_type or '<空>'}")
        # 导入的边一律按请求的默认状态落库（默认 proposed），不继承来源项目的确认状态。
        status = default_status
        source = str(raw.get("source") or "HUMAN")
        if source not in SOURCE_VALUES:
            raise ValueError(f"不支持的来源：{source}")
        contract = str(raw.get("contract") or "")
        key = (src, dst, link_type, contract)
        if key in seen_links:
            raise ValueError(f"清单内边重复：{src[1]} -> {dst[1]} {link_type} {contract}")
        seen_links.add(key)
        links.append({**raw, "src": src, "dst": dst, "linkType": link_type,
                      "contract": contract, "status": status, "source": source})

    db_keys = {(n.kind, n.name) for n in db.scalars(
        select(TraceSystem).where(TraceSystem.project_id == pid)).all()}
    for link in links:
        for ref in (link["src"], link["dst"]):
            if ref not in nodes and ref not in db_keys:
                raise ValueError(f"边引用的节点不在清单或项目内：{ref[0]} {ref[1]}")

    stats = {"nodesCreated": 0, "nodesSkipped": 0, "linksCreated": 0, "linksSkipped": 0}
    for (kind, name), raw in nodes.items():
        if (kind, name) in db_keys:
            stats["nodesSkipped"] += 1
            continue
        stats["nodesCreated"] += 1
        if not dry_run:
            _upsert_node(db, pid, kind, name, str(raw.get("source") or "HUMAN"),
                         platform=str(raw.get("platform") or ""), repo=str(raw.get("repo") or ""),
                         module=str(raw.get("module") or ""), description=str(raw.get("description") or ""))
    if not dry_run:
        db.flush()

    for link in links:
        src_id = node_id(pid, *link["src"])
        dst_id = node_id(pid, *link["dst"])
        exists = db.scalars(select(TraceSystemLink).where(
            TraceSystemLink.project_id == pid, TraceSystemLink.src_id == src_id,
            TraceSystemLink.dst_id == dst_id, TraceSystemLink.link_type == link["linkType"],
            TraceSystemLink.contract == link["contract"])).first()
        if exists:
            stats["linksSkipped"] += 1
            continue
        stats["linksCreated"] += 1
        if not dry_run:
            _upsert_link(db, pid, src_id, dst_id, link["linkType"], link["contract"],
                         str(link.get("evidence") or "导入清单"), link["source"], link["status"],
                         topic=str(link.get("topic") or ""), note=str(link.get("note") or ""))
    if not dry_run:
        db.flush()
    return {**stats, "dryRun": dry_run}


def readiness(db: Session) -> dict[str, Any]:
    """拓扑所需 schema 就绪检查；缺表时给出可执行提示，避免页面只看到 0。"""
    from sqlalchemy import inspect

    required = {
        "trace_systems": ("id", "project_id", "kind", "name"),
        "trace_system_links": ("id", "project_id", "src_id", "dst_id", "link_type", "contract"),
        "trace_relations": ("id", "project_id", "src_id", "dst_id", "rel_type", "status"),
    }
    inspector = inspect(db.get_bind())
    tables = set(inspector.get_table_names())
    missing: list[str] = []
    for table, columns in required.items():
        if table not in tables:
            missing.append(table)
            continue
        present = {column["name"] for column in inspector.get_columns(table)}
        missing.extend(f"{table}.{column}" for column in columns if column not in present)
    return {
        "ready": not missing, "missing": missing,
        "hint": "执行 `alembic upgrade head` 初始化拓扑表" if missing else "",
    }
