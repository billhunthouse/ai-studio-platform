"""统一安全扫描中心 API：扫描任务、报告查询、风险豁免审批、资产复扫联动降级。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import linkage_ops, security_scanner
from ..auth import ROLE_ADMIN, ROLE_DEVELOPER, get_current_user, require_roles
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/security-center")


class ScanRequest(BaseModel):
    scene: str = Field(pattern="^(skill_package|mcp_service|flow_content)$")
    targetRef: dict[str, Any] = {}
    content: str = ""
    meta: dict[str, Any] | None = None


class ExemptionRequest(BaseModel):
    fingerprint: str
    targetKey: str
    reason: str
    days: int = 90


@router.post("/scans")
def create_scan(body: ScanRequest, user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    """发起一次安全扫描（同步返回报告；Skill 发布 / MCP 注册链路内部也复用 security_scanner.run_scan）。"""
    report = security_scanner.run_scan(body.scene, body.targetRef, body.content, body.meta, actor=user.name)
    return ok(report)


@router.get("/scans")
def list_scans(scene: str = "", _: User = Depends(get_current_user)) -> dict[str, Any]:
    reports = list(reversed(store.all(security_scanner.REPORTS)))
    if scene:
        reports = [r for r in reports if r.get("scene") == scene]
    return ok(reports)


@router.get("/scans/{report_id}")
def get_scan(report_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    report = store.get(security_scanner.REPORTS, report_id)
    if not report:
        raise HTTPException(404, "扫描报告不存在")
    return ok(report)


@router.get("/exemptions")
def list_exemptions(_: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(list(reversed(store.all(security_scanner.EXEMPTIONS))))


@router.post("/exemptions")
def create_exemption(body: ExemptionRequest,
                     user: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    """风险确认豁免：仅中低危可申请，留存审批记录，默认 90 天到期复审。"""
    hit = None
    for report in store.all(security_scanner.REPORTS):
        for finding in report.get("findings", []):
            if finding.get("fingerprint") == body.fingerprint:
                hit = finding
                break
        if hit:
            break
    if hit and hit["level"] not in ("major", "minor"):
        raise HTTPException(400, "仅中危/低危漏洞可申请豁免，高危必须修复")
    record = security_scanner.add_exemption(body.fingerprint, body.targetKey, body.reason,
                                            applicant=user.name, approver=user.name, days=body.days)
    return ok(record)


class RescanRequest(BaseModel):
    targetType: str = Field(pattern="^(skill|mcp)$")
    targetId: str


@router.post("/rescan")
def rescan_asset(body: RescanRequest, user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    """已上架资产复扫：发现新高危漏洞时更新资产状态并自动降级引用它的 L3 流程。"""
    if body.targetType == "skill":
        skill = store.get("hubSkills", body.targetId)
        if not skill:
            raise HTTPException(404, "Skill 不存在")
        version = next((v for v in store.all("skillVersions")
                        if v.get("skillId") == body.targetId and v.get("version") == skill.get("currentVersion")), {})
        report = security_scanner.run_scan("skill_package",
                                           {"id": body.targetId, "name": skill["name"]},
                                           version.get("content", ""), {"category": skill.get("category")},
                                           actor=user.name)
        skill["scanStatus"] = {"passed": "passed", "blocked": "failed", "exempted": "exempted"}[report["verdict"]]
        skill["riskLevel"] = "high" if report["summary"]["critical"] else skill.get("riskLevel", "low")
        store.put("hubSkills", body.targetId, skill)
        name = skill["name"]
    else:
        svc = store.get("mcpServices", body.targetId)
        if not svc:
            raise HTTPException(404, "MCP 服务不存在")
        report = security_scanner.run_scan("mcp_service",
                                           {"id": body.targetId, "name": svc["name"],
                                            "endpoint": svc.get("endpoint", ""),
                                            "authType": svc.get("authType", "none")}, actor=user.name)
        svc["scanStatus"] = {"passed": "passed", "blocked": "failed", "exempted": "exempted"}[report["verdict"]]
        store.put("mcpServices", body.targetId, svc)
        name = svc["name"]

    degraded = []
    if security_scanner.has_new_critical(report):
        degraded = linkage_ops.degrade_flows_using(body.targetId, name, "复扫发现新高危漏洞")
    return ok({"report": report, "degradedFlows": degraded})
