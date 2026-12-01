"""联动闭环公共操作：资源硬下架/新高危漏洞时自动降级引用它的 L3 流程。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .store import store

TEMPLATES = "flowTemplates"
RUNS = "flowRuns"
LEVEL_CHANGES = "flowLevelChanges"


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def flows_referencing(ref_id: str) -> list[dict[str, Any]]:
    """找出节点中引用了指定 Skill/MCP 的流程模板。"""
    result = []
    for tpl in store.all(TEMPLATES):
        for node in tpl.get("nodes", []):
            if node.get("refId") == ref_id:
                result.append(tpl)
                break
    return result


def degrade_flows_using(ref_id: str, ref_name: str, reason: str) -> list[dict[str, Any]]:
    """异常降级：引用该资源的 L3 流程模板降为 L2，运行中的 L3 实例暂停转人工。

    返回受影响的模板清单（供通知/审计）。
    """
    affected: list[dict[str, Any]] = []
    for tpl in flows_referencing(ref_id):
        if tpl.get("lLevel") == "L3":
            tpl["lLevel"] = "L2"
            tpl.setdefault("l3Eligibility", {})["eligible"] = False
            store.put(TEMPLATES, tpl["id"], tpl)
            change = {
                "id": f"LC-{__import__('secrets').token_hex(5)}",
                "templateId": tpl["id"],
                "fromLevel": "L3",
                "toLevel": "L2",
                "operator": "系统自动降级",
                "reason": f"{reason}（依赖资源：{ref_name}）",
                "createdAt": _now(),
            }
            store.put(LEVEL_CHANGES, change["id"], change)
        affected.append({"id": tpl["id"], "name": tpl.get("name"), "lLevel": tpl.get("lLevel")})

    for run in store.all(RUNS):
        if run.get("status") == "running" and run.get("lLevel") == "L3":
            tpl = next((t for t in affected if t["id"] == run.get("templateId")), None)
            if tpl:
                run["status"] = "paused_human"
                run.setdefault("interventions", []).append({
                    "nodeId": "", "reason": f"依赖资源异常：{reason}", "operator": "系统",
                    "action": "downgrade_l2", "durationSec": 0, "createdAt": _now(),
                })
                run["lLevel"] = "L2"
                store.put(RUNS, run["id"], run)
    return affected


def resource_snapshot(ref_id: str, kind: str) -> dict[str, Any] | None:
    """生成引用资源的快照（版本/扫描报告/上架状态），供流程运行追溯。"""
    if kind in ("spec_skill", "skill"):
        skill = store.get("hubSkills", ref_id)
        if not skill:
            return None
        version = next((v for v in reversed(store.all("skillVersions"))
                        if v.get("skillId") == ref_id and v.get("version") == skill.get("currentVersion")), None)
        return {
            "kind": kind, "id": ref_id, "name": skill.get("name"),
            "version": skill.get("currentVersion"),
            "scanReportId": (version or {}).get("scanReportId"),
            "onlineStatus": skill.get("onlineStatus"),
        }
    if kind == "mcp":
        svc = store.get("mcpServices", ref_id)
        if not svc:
            return None
        return {
            "kind": kind, "id": ref_id, "name": svc.get("name"),
            "version": svc.get("protocol"),
            "scanReportId": svc.get("scanReportId"),
            "onlineStatus": svc.get("onlineStatus"),
            "healthStatus": svc.get("healthStatus"),
        }
    return None
