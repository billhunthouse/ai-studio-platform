from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import delete, select

from app.auth import create_access_token
from app.db import SessionLocal
from app.models import ProjectMember, User
from app.requirement_recovery_models import (
    CandidateClaim,
    CandidateRequirement,
    RequirementDrift,
    RequirementEvidence,
    RequirementSnapshot,
    RequirementVersion,
)
from app.trace_models import TraceApi, TraceAuditLog, TraceCodeArtifact


SCHEMA = (
    Path(__file__).parents[2]
    / "docs"
    / "agent-platform"
    / "schemas"
    / "requirement-recovery-v1.schema.json"
)


def _member_headers(role: str) -> dict[str, str]:
    key = uuid4().hex
    with SessionLocal.begin() as db:
        user = User(id=key, email=f"recovery-{key}@example.invalid", name=f"{role}恢复验收", role=role)
        db.add(user)
        db.flush()
        db.add(ProjectMember(id=f"PM-{key}", project_id="ecommerce", user_id=user.id, role=role))
        token = create_access_token(user)
    return {"Authorization": f"Bearer {token}", "X-Project-Id": "ecommerce"}


def _clear() -> None:
    with SessionLocal.begin() as db:
        for model in (RequirementDrift, RequirementVersion, RequirementEvidence,
                      CandidateClaim, CandidateRequirement, RequirementSnapshot):
            db.execute(delete(model).where(model.project_id == "ecommerce"))


def _seed(version: int = 1) -> None:
    with SessionLocal.begin() as db:
        api = TraceApi(
            id="api:POST:/api/recovery/orders",
            project_id="ecommerce",
            method="POST",
            path="/api/recovery/orders",
            summary="创建恢复测试订单" if version == 1 else "提交恢复测试订单",
            service="recovery-svc",
            auth_requirement="login",
            status="active",
            source="CODE_SCAN",
        )
        db.merge(api)
        db.merge(TraceCodeArtifact(
            id="code:recovery:orders",
            project_id="ecommerce",
            repo="fixture-repo",
            service="recovery-svc",
            api_id=api.id,
            file_path="src/OrderController.java",
            entry_point="OrderController#create",
            commit_sha=f"commit-{version}",
            status="active",
        ))


def test_snapshot_protocol_unknowns_and_capability_boundaries(app_client, admin_headers) -> None:
    _clear()
    _seed()
    created = app_client.post(
        "/api/v1/requirement-recovery/snapshots",
        headers=admin_headers,
        json={"repository": "fixture-repo", "commit": "commit-1"},
    )
    assert created.status_code == 200, created.text
    snapshot_id = created.json()["data"]["id"]

    response = app_client.get(
        f"/api/v1/requirement-recovery/snapshots/{snapshot_id}", headers=admin_headers
    )
    assert response.status_code == 200, response.text
    document = response.json()["data"]
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(document)

    candidate = next(c for c in document["candidates"] if c["stableKey"] == "recovery-svc/recovery/orders")
    claims = {c["fieldPath"]: c for c in document["claims"] if c["candidateId"] == candidate["id"]}
    assert claims["interfaces"]["semanticStatus"] == "observed"
    assert claims["interfaces"]["sourceKind"] == "CODE_OBSERVED"
    assert claims["overview.businessValue"]["value"] is None
    assert claims["overview.businessValue"]["semanticStatus"] == "unknown"
    assert claims["nfr"]["sourceKind"] == "UNKNOWN"
    assert document["capabilities"]["extractors"]["go"]["status"] == "detection_only"
    assert any("Go 解析器尚未接入" in item for item in document["capabilities"]["limitations"])
    interface_refs = set(claims["interfaces"]["evidenceRefs"])
    route = next(e for e in document["evidence"]
                 if e["id"] in interface_refs and e["evidenceType"] == "route"
                 and e["payload"]["apiId"] == "api:POST:/api/recovery/orders")
    assert route["filePath"] == "src/OrderController.java"
    assert route["symbol"] == "OrderController#create"
    assert route["startLine"] == 0


def test_review_permissions_and_immutable_version(app_client, admin_headers) -> None:
    _clear()
    _seed()
    snapshot = app_client.post(
        "/api/v1/requirement-recovery/snapshots", headers=admin_headers,
        json={"repository": "fixture-repo", "commit": "commit-1"},
    ).json()["data"]
    document = app_client.get(
        f"/api/v1/requirement-recovery/snapshots/{snapshot['id']}", headers=admin_headers
    ).json()["data"]
    candidate = next(c for c in document["candidates"] if c["stableKey"] == "recovery-svc/recovery/orders")
    title_claim = next(c for c in document["claims"] if c["candidateId"] == candidate["id"] and c["fieldPath"] == "title")

    developer = _member_headers("开发者")
    reviewer = _member_headers("评审者")
    assert app_client.post(
        f"/api/v1/requirement-recovery/claims/{title_claim['id']}/review",
        headers=developer, json={"status": "approved", "comment": "越权"},
    ).status_code == 403
    approved = app_client.post(
        f"/api/v1/requirement-recovery/claims/{title_claim['id']}/review",
        headers=reviewer, json={"status": "approved", "comment": "证据与标题一致"},
    )
    assert approved.status_code == 200, approved.text

    version = app_client.post(
        f"/api/v1/requirement-recovery/candidates/{candidate['id']}/versions",
        headers=reviewer, json={},
    )
    assert version.status_code == 200, version.text
    data = version.json()["data"]
    assert data["version"] == 1
    assert data["document"]["claims"]["title"] == title_claim["value"]
    assert len(data["approvedClaims"]) == 1
    with SessionLocal() as db:
        actions = db.scalars(select(TraceAuditLog.action).where(
            TraceAuditLog.project_id == "ecommerce",
            TraceAuditLog.entity_id.in_([title_claim["id"], data["id"]]),
        ).order_by(TraceAuditLog.id)).all()
        assert actions == ["requirement_claim_review", "requirement_version_create"]


def test_snapshot_diff_reports_modified_claim(app_client, admin_headers) -> None:
    _clear()
    _seed(1)
    first = app_client.post(
        "/api/v1/requirement-recovery/snapshots", headers=admin_headers,
        json={"repository": "fixture-repo", "commit": "commit-1"},
    ).json()["data"]
    _seed(2)
    second = app_client.post(
        "/api/v1/requirement-recovery/snapshots", headers=admin_headers,
        json={"repository": "fixture-repo", "commit": "commit-2"},
    ).json()["data"]
    compared = app_client.post(
        "/api/v1/requirement-recovery/drifts/compare", headers=admin_headers,
        json={"fromSnapshotId": first["id"], "toSnapshotId": second["id"]},
    )
    assert compared.status_code == 200, compared.text
    changes = compared.json()["data"]
    assert any(item["stableKey"] == "recovery-svc/recovery/orders"
               and item["fieldPath"] == "title"
               and item["driftStatus"] == "modified" for item in changes)


def test_snapshot_write_requires_editor_but_read_allows_member(app_client, admin_headers) -> None:
    _clear()
    viewer = _member_headers("只读")
    denied = app_client.post(
        "/api/v1/requirement-recovery/snapshots", headers=viewer,
        json={"repository": "fixture-repo", "commit": "commit-1"},
    )
    assert denied.status_code == 403
    listed = app_client.get("/api/v1/requirement-recovery/snapshots", headers=viewer)
    assert listed.status_code == 200


def test_project_isolation_and_release_gates(app_client, admin_headers) -> None:
    _clear()
    _seed()
    snapshot = app_client.post(
        "/api/v1/requirement-recovery/snapshots", headers=admin_headers,
        json={"repository": "fixture-repo", "commit": "commit-1"},
    ).json()["data"]
    document = app_client.get(
        f"/api/v1/requirement-recovery/snapshots/{snapshot['id']}", headers=admin_headers
    ).json()["data"]
    candidate = next(c for c in document["candidates"] if c["stableKey"] == "recovery-svc/recovery/orders")
    developer = _member_headers("开发者")
    reviewer = _member_headers("评审者")

    assert app_client.post(
        f"/api/v1/requirement-recovery/candidates/{candidate['id']}/versions",
        headers=reviewer, json={},
    ).status_code == 409
    assert app_client.post(
        f"/api/v1/requirement-recovery/candidates/{candidate['id']}/versions",
        headers=developer, json={},
    ).status_code == 403

    projects = app_client.get("/api/v1/projects", headers=admin_headers).json()["data"]
    other_project = next(item["id"] for item in projects if item["id"] != "ecommerce")
    other_admin = {**admin_headers, "X-Project-Id": other_project}
    assert app_client.get(
        f"/api/v1/requirement-recovery/snapshots/{snapshot['id']}", headers=other_admin
    ).status_code == 404
    assert app_client.post(
        "/api/v1/requirement-recovery/drifts/compare", headers=other_admin,
        json={"fromSnapshotId": snapshot["id"], "toSnapshotId": snapshot["id"]},
    ).status_code == 404


def test_rescan_does_not_mutate_published_version(app_client, admin_headers) -> None:
    _clear()
    _seed(1)
    reviewer = _member_headers("评审者")
    first = app_client.post(
        "/api/v1/requirement-recovery/snapshots", headers=admin_headers,
        json={"repository": "fixture-repo", "commit": "commit-1"},
    ).json()["data"]
    first_document = app_client.get(
        f"/api/v1/requirement-recovery/snapshots/{first['id']}", headers=admin_headers
    ).json()["data"]
    candidate = next(c for c in first_document["candidates"] if c["stableKey"] == "recovery-svc/recovery/orders")
    title_claim = next(c for c in first_document["claims"]
                       if c["candidateId"] == candidate["id"] and c["fieldPath"] == "title")
    app_client.post(
        f"/api/v1/requirement-recovery/claims/{title_claim['id']}/review",
        headers=reviewer, json={"status": "approved", "comment": "首版批准"},
    )
    version = app_client.post(
        f"/api/v1/requirement-recovery/candidates/{candidate['id']}/versions",
        headers=reviewer, json={},
    ).json()["data"]
    original_document = version["document"]

    _seed(2)
    app_client.post(
        "/api/v1/requirement-recovery/snapshots", headers=admin_headers,
        json={"repository": "fixture-repo", "commit": "commit-2"},
    )
    versions = app_client.get("/api/v1/requirement-recovery/versions", headers=admin_headers)
    stored = next(item for item in versions.json()["data"] if item["id"] == version["id"])
    assert stored["version"] == 1
    assert stored["document"] == original_document
