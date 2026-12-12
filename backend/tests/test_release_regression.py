from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import Project
from app.release_regression import (
    applicable_cases,
    ensure_case_revision,
    freeze_repositories,
    freeze_test_assets,
    resolve_repository_ref,
    set_case_applicability,
    test_asset_diff as compare_test_assets,
)
from app.store import store
from app.trace_models import (
    ReleaseRepositoryRef,
    ReleaseTestAsset,
    TestCaseApplicability as ApplicabilityModel,
    TestCaseRevision as RevisionModel,
    TraceRelease,
)

PID = "P-RELEASE-GOV"
CASE_ID = "TC-RELEASE-GOV"
REPO_ID = "REPO-RELEASE-GOV"


def _release(release_id: str, sequence: int, version: str) -> TraceRelease:
    return TraceRelease(
        id=release_id,
        project_id=PID,
        release_sequence=sequence,
        version=version,
        name=version,
        description="",
        status="draft",
        manifest={},
        knowledge_fingerprint="",
        changelog={},
        snapshot={},
    )


@pytest.fixture()
def release_data():
    with SessionLocal() as db:
        db.merge(Project(id=PID, name="版本治理测试"))
        db.add_all([
            _release("REL-1", 1, "1.0"),
            _release("REL-2", 2, "10.0"),
            _release("REL-3", 3, "2.0"),
        ])
        db.commit()
    store.put("testCases", CASE_ID, {
        "id": CASE_ID,
        "projectId": PID,
        "title": "版本治理用例",
        "steps": ["执行操作"],
        "expected": "成功",
        "scriptContent": "assert 1 == 1",
    })
    yield
    with SessionLocal() as db:
        db.execute(delete(ReleaseTestAsset).where(ReleaseTestAsset.project_id == PID))
        db.execute(delete(ApplicabilityModel).where(ApplicabilityModel.project_id == PID))
        db.execute(delete(RevisionModel).where(RevisionModel.project_id == PID))
        db.execute(delete(ReleaseRepositoryRef).where(ReleaseRepositoryRef.project_id == PID))
        db.execute(delete(TraceRelease).where(TraceRelease.project_id == PID))
        db.execute(delete(Project).where(Project.id == PID))
        db.commit()
    store.delete("testCases", CASE_ID)
    store.delete("repos", REPO_ID)


def test_revision_changes_when_only_automation_changes(release_data) -> None:
    with SessionLocal() as db:
        case = store.get("testCases", CASE_ID, PID)
        first = ensure_case_revision(db, PID, case, None)
        db.commit()
        first_id = first.id
        first_content = first.content_fingerprint

        changed = {**case, "scriptContent": "assert 2 == 2"}
        second = ensure_case_revision(db, PID, changed, None)
        db.commit()

        assert second.id != first_id
        assert second.revision == 2
        assert second.content_fingerprint == first_content
        assert second.automation_fingerprint != first.automation_fingerprint


def test_half_open_applicability_uses_release_sequence_not_version_text(release_data) -> None:
    with SessionLocal() as db:
        set_case_applicability(db, PID, CASE_ID, "REL-1", "REL-3", "1.0 到 2.0 前", None)
        db.commit()
        release_1 = db.get(TraceRelease, "REL-1")
        release_10 = db.get(TraceRelease, "REL-2")
        release_2 = db.get(TraceRelease, "REL-3")

        assert applicable_cases(db, PID, release_1)[0] == [CASE_ID]
        assert applicable_cases(db, PID, release_10)[0] == [CASE_ID]
        assert applicable_cases(db, PID, release_2)[0] == []


def test_rejects_inverted_and_overlapping_ranges(release_data) -> None:
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as inverted:
            set_case_applicability(db, PID, CASE_ID, "REL-3", "REL-2", "倒置", None)
        assert inverted.value.status_code == 400

        set_case_applicability(db, PID, CASE_ID, "REL-1", "REL-2", "首段", None)
        db.commit()
        with pytest.raises(HTTPException) as overlap:
            set_case_applicability(db, PID, CASE_ID, "REL-1", "REL-3", "重叠", None)
        assert overlap.value.status_code == 409

        adjacent = set_case_applicability(db, PID, CASE_ID, "REL-2", "REL-3", "相邻", None)
        db.commit()
        assert adjacent.valid_from_release_id == "REL-2"


def test_release_asset_diff_detects_modified_and_retired(release_data) -> None:
    with SessionLocal() as db:
        set_case_applicability(db, PID, CASE_ID, "REL-1", "REL-3", "版本范围", None)
        db.commit()
        release_1 = db.get(TraceRelease, "REL-1")
        release_10 = db.get(TraceRelease, "REL-2")
        release_2 = db.get(TraceRelease, "REL-3")

        freeze_test_assets(db, PID, release_1, None)
        db.commit()

        case = store.get("testCases", CASE_ID, PID)
        store.put("testCases", CASE_ID, {**case, "scriptContent": "assert 2 == 2"})
        freeze_test_assets(db, PID, release_10, None)
        db.commit()

        freeze_test_assets(db, PID, release_2, None)
        db.commit()

        modified = compare_test_assets(db, PID, "REL-1", "REL-2")
        retired = compare_test_assets(db, PID, "REL-2", "REL-3")
        assert modified["summary"] == {"added": 0, "modified": 1, "retired": 0, "unchanged": 0}
        assert retired["summary"] == {"added": 0, "modified": 0, "retired": 1, "unchanged": 0}


def test_full_commit_sha_is_frozen_and_does_not_follow_branch(release_data, tmp_path: Path) -> None:
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo_path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo_path), "config", "user.name", "Test"], check=True)
    (repo_path / "value.txt").write_text("one", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_path), "add", "value.txt"], check=True)
    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", "test: first"], check=True, capture_output=True)
    first_sha = resolve_repository_ref({"id": REPO_ID, "name": "测试仓库", "path": str(repo_path)}, "main")

    store.put("repos", REPO_ID, {
        "id": REPO_ID,
        "projectId": PID,
        "name": "测试仓库",
        "path": str(repo_path),
        "url": str(repo_path),
        "branch": "main",
        "status": "已就绪",
    })
    with SessionLocal() as db:
        frozen = freeze_repositories(db, PID, "REL-1", [{
            "repositoryId": REPO_ID,
            "sourceRef": "main",
            "sourceKind": "branch",
        }])
        db.commit()

    (repo_path / "value.txt").write_text("two", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_path), "add", "value.txt"], check=True)
    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", "test: second"], check=True, capture_output=True)
    second_sha = resolve_repository_ref({"id": REPO_ID, "name": "测试仓库", "path": str(repo_path)}, "main")

    with SessionLocal() as db:
        row = db.query(ReleaseRepositoryRef).filter_by(release_id="REL-1", repository_id=REPO_ID).one()
        assert len(frozen[0]["commitSha"]) == 40
        assert row.commit_sha == first_sha
        assert second_sha != first_sha


def test_invalid_git_ref_is_rejected(tmp_path: Path) -> None:
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    subprocess.run(["git", "init", str(repo_path)], check=True, capture_output=True)
    with pytest.raises(HTTPException) as invalid:
        resolve_repository_ref({"id": "R", "name": "空仓库", "path": str(repo_path)}, "missing")
    assert invalid.value.status_code == 400
