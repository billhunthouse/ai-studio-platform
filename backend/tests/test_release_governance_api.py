from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.store import store
from app.trace_models import (
    ReleaseRepositoryRef,
    ReleaseTestAsset,
    TestCaseApplicability as ApplicabilityModel,
    TestCaseRevision as RevisionModel,
    TraceRelease,
)


PROJECT = "ecommerce"
REPO_ID = "R-API-RELEASE-GOV"
CASE_ID = "TC-API-RELEASE-GOV"
VERSIONS = {"1.0-api", "2.0-api", "3.0-api"}


def _git_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "api-test@example.com"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "API Test"], check=True)
    (path / "README.txt").write_text("release one\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "README.txt"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-m", "test: release one"], check=True, capture_output=True)


@pytest.fixture()
def release_api_data(tmp_path: Path):
    repo = tmp_path / "repo"
    _git_repo(repo)
    store.put("repos", REPO_ID, {
        "id": REPO_ID, "projectId": PROJECT, "name": "API release repo",
        "path": str(repo), "url": str(repo), "branch": "main", "status": "已就绪",
    })
    store.put("testCases", CASE_ID, {
        "id": CASE_ID, "projectId": PROJECT, "title": "API release case",
        "steps": ["run"], "expected": "pass", "scriptContent": "assert 1 == 1",
    })
    yield repo
    with SessionLocal() as db:
        release_ids = [row[0] for row in db.execute(
            select(TraceRelease.id).where(TraceRelease.project_id == PROJECT, TraceRelease.version.in_(VERSIONS))
        )]
        for model in (ApplicabilityModel, RevisionModel):
            if model is ApplicabilityModel:
                db.execute(delete(model).where(model.project_id == PROJECT, model.case_id == CASE_ID))
        if release_ids:
            db.execute(delete(ReleaseTestAsset).where(ReleaseTestAsset.release_id.in_(release_ids)))
            db.execute(delete(ReleaseRepositoryRef).where(ReleaseRepositoryRef.release_id.in_(release_ids)))
            db.execute(delete(TraceRelease).where(TraceRelease.id.in_(release_ids)))
        db.execute(delete(RevisionModel).where(RevisionModel.project_id == PROJECT, RevisionModel.case_id == CASE_ID))
        db.commit()
    store.delete("repos", REPO_ID)
    store.delete("testCases", CASE_ID)


def _create(client, headers, version: str):
    return client.post("/api/v1/trace/releases", headers=headers, json={
        "version": version,
        "name": version,
        "repositories": [{"repositoryId": REPO_ID, "sourceRef": "main", "sourceKind": "branch"}],
    })


def test_release_api_freezes_sha_and_enforces_state_machine(app_client, admin_headers, release_api_data):
    created = _create(app_client, admin_headers, "1.0-api")
    assert created.status_code == 200, created.text
    payload = created.json()["data"]
    assert payload["status"] == "draft"
    assert len(payload["manifest"]["repositories"][0]["commitSha"]) == 40

    release_id = payload["id"]
    published = app_client.post(f"/api/v1/trace/releases/{release_id}/publish", headers=admin_headers)
    assert published.status_code == 200, published.text
    assert published.json()["data"]["status"] == "published"

    again = app_client.post(f"/api/v1/trace/releases/{release_id}/publish", headers=admin_headers)
    assert again.status_code == 409
    retired = app_client.post(f"/api/v1/trace/releases/{release_id}/retire", headers=admin_headers)
    assert retired.status_code == 200
    assert retired.json()["data"]["status"] == "retired"
    cannot_retire_again = app_client.post(f"/api/v1/trace/releases/{release_id}/retire", headers=admin_headers)
    assert cannot_retire_again.status_code == 409


def test_release_api_rejects_invalid_ref_without_partial_release(app_client, admin_headers, release_api_data):
    response = app_client.post("/api/v1/trace/releases", headers=admin_headers, json={
        "version": "2.0-api",
        "repositories": [{"repositoryId": REPO_ID, "sourceRef": "missing", "sourceKind": "branch"}],
    })
    assert response.status_code == 400
    with SessionLocal() as db:
        assert db.scalar(select(TraceRelease).where(
            TraceRelease.project_id == PROJECT, TraceRelease.version == "2.0-api"
        )) is None
        assert db.scalar(select(ReleaseRepositoryRef).where(
            ReleaseRepositoryRef.project_id == PROJECT
        )) is None


def test_applicability_batch_is_atomic_and_project_scoped(app_client, admin_headers, release_api_data):
    first = _create(app_client, admin_headers, "1.0-api")
    assert first.status_code == 200
    second = _create(app_client, admin_headers, "2.0-api")
    assert second.status_code == 200
    first_id = first.json()["data"]["id"]
    second_id = second.json()["data"]["id"]

    invalid_batch = app_client.post("/api/v1/trace/test-cases/applicability", headers=admin_headers, json={
        "caseIds": [CASE_ID, "missing-case"], "validFromReleaseId": first_id,
        "validUntilReleaseId": second_id, "reason": "batch",
    })
    assert invalid_batch.status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(ApplicabilityModel).where(
            ApplicabilityModel.project_id == PROJECT, ApplicabilityModel.case_id == CASE_ID
        )) is None

    valid = app_client.post("/api/v1/trace/test-cases/applicability", headers=admin_headers, json={
        "caseIds": [CASE_ID], "validFromReleaseId": first_id,
        "validUntilReleaseId": second_id, "reason": "first release only",
    })
    assert valid.status_code == 200, valid.text
    detail = app_client.get(f"/api/v1/trace/test-cases/{CASE_ID}/applicability", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["scopeStatus"] == "scoped"


def test_release_api_rejects_duplicate_version_and_cross_project_supersede(app_client, admin_headers, release_api_data):
    first = _create(app_client, admin_headers, "3.0-api")
    assert first.status_code == 200
    duplicate = _create(app_client, admin_headers, "3.0-api")
    assert duplicate.status_code == 409
    cross_project = app_client.post("/api/v1/trace/releases", headers=admin_headers, json={
        "version": "2.0-api", "supersedesReleaseId": "release-from-other-project",
        "repositories": [{"repositoryId": REPO_ID, "sourceRef": "main", "sourceKind": "branch"}],
    })
    assert cross_project.status_code == 404
