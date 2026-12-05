"""Maven 多模块拓扑扫描：pom 模块 → 微服务节点，*-api 契约依赖 → rpc 边。

被 java_scanner.main() 调用（--topology 默认开）。只读 pom.xml，证据级别：
- 节点（服务）来自 MODULE_SERVICE 映射的模块，source=CODE_SCAN；
- 边来自 pom 中同 groupId 的 *-api 依赖，contract=maven 坐标，status=confirmed，
  note 诚实标注"按 *-api 包推断（仓内未见 Feign/Dubbo 声明）"；
- shang-common（纯 jar 工具库）不建节点；*-api 模块本身不建节点只用于建边；
- upsert 幂等，不删除 HUMAN 登记的节点/边；重扫时清掉本轮已消失的 CODE_SCAN 结论。
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from .profile import DEFAULT_PROFILE as _DEFAULT_PROFILE  # noqa: E402


def _service_of(profile, module: str) -> str:
    """模块 → 服务名：profile 映射优先；-server 启动模块取次段名（通用启发式）。"""
    mapped = profile.module_services.get(module)
    if mapped:
        return mapped
    if module.endswith("-server"):
        return module.split("-", 1)[1] if "-" in module else module
    return ""

# 不建节点的模块：公共 jar 与契约包
SKIP_NODE_MODULES = {"shang-common"}


@dataclass
class ModuleFact:
    name: str                       # Maven 模块名（目录名）
    artifact_id: str
    api_deps: list[str] = field(default_factory=list)  # 依赖的同 group *-api 模块


def _plain_dsn(dsn: str) -> str:
    """settings.database_url 带 SQLAlchemy driver 前缀（postgresql+psycopg://），
    psycopg 直连需剥掉（与 app/db_check.py 的约定一致）。"""
    return dsn.replace("postgresql+psycopg://", "postgresql://", 1)


def _read_pom(pom: Path) -> ET.Element | None:
    try:
        return ET.parse(pom).getroot()
    except (ET.ParseError, OSError):
        return None


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(el: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in el if _strip_ns(c.tag) == name]


def _text(el: ET.Element | None, name: str) -> str:
    if el is None:
        return ""
    for c in el:
        if _strip_ns(c.tag) == name:
            return (c.text or "").strip()
    return ""


def parse_modules(repo: Path) -> list[ModuleFact]:
    """根 pom 的 <modules> → 各模块 pom 的同 group *-api 依赖。"""
    root = _read_pom(repo / "pom.xml")
    if root is None:
        return []
    group_id = _text(root, "groupId")
    modules: list[str] = []
    for mods in _children(root, "modules"):
        modules += [(m.text or "").strip() for m in mods]
    modules = [m for m in modules if m]

    facts: list[ModuleFact] = []
    for mod in modules:
        pom = _read_pom(repo / mod / "pom.xml")
        if pom is None:
            continue
        artifact = _text(pom, "artifactId") or mod
        api_deps: list[str] = []
        for deps in _children(pom, "dependencies"):
            for dep in _children(deps, "dependency"):
                dep_group = _text(dep, "groupId")
                dep_artifact = _text(dep, "artifactId")
                # 只认同 group 的 *-api 契约包
                if dep_artifact.endswith("-api") and (not dep_group or dep_group == group_id):
                    api_deps.append(dep_artifact)
        facts.append(ModuleFact(name=mod, artifact_id=artifact, api_deps=sorted(set(api_deps))))
    return facts


def build_topology(facts: list[ModuleFact], profile=None) -> tuple[list[dict], list[dict]]:
    profile = profile or _DEFAULT_PROFILE
    """模块事实 → （节点列表， 边列表）。"""

    nodes: list[dict] = []
    seen: set[str] = set()

    def add_node(kind: str, name: str, module: str, description: str) -> None:
        nid = f"sys:{kind}:{name}"
        if nid in seen:
            return
        seen.add(nid)
        nodes.append({"id": nid, "kind": kind, "name": name, "module": module,
                      "description": description, "source": "CODE_SCAN"})

    for f in facts:
        if f.name in SKIP_NODE_MODULES or f.artifact_id.endswith("-api"):
            continue
        service = _service_of(profile, f.name)
        if service:
            note = "（启动入口，非网关）" if f.name not in profile.module_services else ""
            add_node("microservice", service, f.name, f"Maven 模块 {f.name}{note}")

    links: list[dict] = []
    for f in facts:
        src_service = _service_of(profile, f.name)
        if not src_service or f.name in SKIP_NODE_MODULES:
            continue
        for dep in f.api_deps:
            # *-api 契约包 → 宿主服务（shang-commerce-api → shang-commerce → commerce-service）
            dst_service = profile.module_services.get(dep.removesuffix("-api"), "")
            if not dst_service or dst_service == src_service:
                continue
            links.append({
                "src": f"sys:microservice:{src_service}",
                "dst": f"sys:microservice:{dst_service}",
                "linkType": "rpc",
                "contract": f"maven:{dep}",
                "evidence": f"{f.name}/pom.xml",
                "note": "Maven 契约依赖（仓内未见 Feign/Dubbo 声明，按 *-api 包推断）",
            })
    return nodes, links


def write_topology(dsn: str, project: str, nodes: list[dict], links: list[dict]) -> dict[str, int]:
    """幂等 upsert：不覆盖 HUMAN 登记；清掉本轮已不存在的 CODE_SCAN 结论。"""
    stats = {"systems": 0, "systemLinks": 0, "staleRemoved": 0}
    with psycopg.connect(_plain_dsn(dsn), autocommit=True) as conn:
        with conn.cursor() as cur:
            keep_nodes = [n["id"] for n in nodes]
            for n in nodes:
                cur.execute(
                    """INSERT INTO trace_systems (id, project_id, kind, name, module,
                                                description, source, status)
                       VALUES (%s,%s,%s,%s,%s,%s,'CODE_SCAN','active')
                       ON CONFLICT (project_id, kind, name) DO UPDATE
                       SET module = EXCLUDED.module, updated_at = now()
                       WHERE trace_systems.source = 'CODE_SCAN'""",
                    (n["id"], project, n["kind"], n["name"], n["module"], n["description"]))
                stats["systems"] += 1
            # 本轮没扫到的 CODE_SCAN 节点下线（只限本扫描器管辖的 microservice；
            # 前端应用等其他 kind 由拓扑 sync 管辖，不误伤）
            cur.execute(
                """UPDATE trace_systems SET status='stale', updated_at=now()
                   WHERE project_id=%s AND source='CODE_SCAN' AND kind='microservice'
                   AND NOT (id = ANY(%s))""",
                (project, keep_nodes or ["__none__"]))
            stats["staleRemoved"] = cur.rowcount

            for l in links:
                cur.execute(
                    """INSERT INTO trace_system_links
                       (project_id, src_id, dst_id, link_type, contract, evidence,
                        source, status, note)
                       VALUES (%s,%s,%s,%s,%s,%s,'CODE_SCAN','confirmed',%s)
                       ON CONFLICT (project_id, src_id, dst_id, link_type, contract)
                       DO NOTHING""",
                    (project, l["src"], l["dst"], l["linkType"], l["contract"],
                     l["evidence"], l["note"]))
                stats["systemLinks"] += cur.rowcount
    return stats


def run(repo: Path, project: str, dsn: str, dry_run: bool = False,
        profile=None) -> dict[str, int]:
    facts = parse_modules(repo)
    nodes, links = build_topology(facts, profile)
    print(f"模块拓扑：{len(facts)} 个模块 → {len(nodes)} 个服务节点 / {len(links)} 条契约依赖边")
    for l in links:
        print(f"  {l['src'].split(':')[-1]} → {l['dst'].split(':')[-1]}  ({l['contract']})")
    if dry_run:
        return {"systems": len(nodes), "systemLinks": len(links), "staleRemoved": 0}
    return write_topology(dsn, project, nodes, links)
