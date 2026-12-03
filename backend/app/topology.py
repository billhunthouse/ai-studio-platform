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


def node_id(kind: str, name: str) -> str:
    return f"sys:{kind}:{name}"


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
    items = [
        {
            "tableId": tid,
            "table": tid.split(":")[-1],
            "database": tid.split(":")[1] if tid.count(":") >= 2 else "",
            "services": sorted(svcs, key=lambda x: -x["apiCount"]),
            "crossService": len(svcs) > 1,
        }
        for tid, svcs in by_table.items()
    ]
    items.sort(key=lambda x: (not x["crossService"], x["table"]))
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
    nid = node_id(kind, name)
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
        before = db.get(TraceSystem, node_id("frontend_app", name))
        _upsert_node(db, pid, "frontend_app", name, "CODE_SCAN",
                     platform=_platform_of(name), repo=repo.get("name", ""))
        if not before:
            created_nodes += 1

    db.flush()

    # 2. trace_apis.service 兜底补建 microservice 节点
    services = [s for (s,) in db.execute(
        select(TraceApi.service).where(TraceApi.project_id == pid).distinct()).all() if s]
    for svc in services:
        before = db.get(TraceSystem, node_id("microservice", svc))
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
