"""版本感知回归治理领域服务。

发布身份、Git ref 冻结、用例修订、适用性与发布资产差异集中在此模块，
避免页面或路由分别实现版本区间和指纹规则。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .repos import get_repo, list_repos
from .store import Store
from .trace_models import (
    ReleaseRepositoryRef,
    ReleaseTestAsset,
    TestCaseApplicability,
    TestCaseRevision,
    TraceRelease,
)

_GIT_TIMEOUT_SECONDS = 30
_VOLATILE_CASE_FIELDS = {
    "lastRun", "updatedAt", "createdAt", "reviewNote", "autoReviewed",
    "executionStatus", "runStatus", "comments",
}
_AUTOMATION_FIELDS = {
    "script", "scriptContent", "automationScript", "automation", "uiScript",
    "apiScript", "stepsCode", "codeLinks",
}
_ENVIRONMENT_FIELDS = {"environmentRequirements", "requiredCapabilities", "environmentTags"}


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16].upper()}"


def _json_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _case_content(case: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value for key, value in case.items()
        if key not in _VOLATILE_CASE_FIELDS and key not in _AUTOMATION_FIELDS
    }


def _automation_content(case: dict[str, Any]) -> dict[str, Any]:
    return {key: case[key] for key in sorted(_AUTOMATION_FIELDS) if key in case}


def _environment_requirements(case: dict[str, Any]) -> dict[str, Any]:
    return {key: case[key] for key in sorted(_ENVIRONMENT_FIELDS) if key in case}


def resolve_repository_ref(repo: dict[str, Any], source_ref: str) -> str:
    path = Path(str(repo.get("path") or ""))
    if not path.is_dir() or not (path / ".git").exists():
        raise HTTPException(409, f"仓库 {repo.get('name') or repo.get('id')} 尚未完成克隆")
    ref = source_ref.strip()
    if not ref:
        raise HTTPException(400, f"仓库 {repo.get('name') or repo.get('id')} 缺少 Git ref")
    try:
        proc = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--verify", f"{ref}^{{commit}}"],
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(409, f"仓库 {repo.get('name') or repo.get('id')} 无法解析 Git ref") from exc
    sha = proc.stdout.strip().lower()
    if proc.returncode != 0 or len(sha) != 40 or any(ch not in "0123456789abcdef" for ch in sha):
        raise HTTPException(400, f"仓库 {repo.get('name') or repo.get('id')} 的 Git ref 无效: {ref}")
    return sha


def next_release_sequence(db: Session, project_id: str) -> int:
    current = db.scalar(select(func.max(TraceRelease.release_sequence)).where(TraceRelease.project_id == project_id))
    return int(current or 0) + 1


def freeze_repositories(
    db: Session,
    project_id: str,
    release_id: str,
    refs: list[dict[str, str]],
) -> list[dict[str, Any]]:
    if not refs:
        raise HTTPException(400, "至少选择一个仓库并提供 Git ref")
    frozen: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in refs:
        repo_id = str(item.get("repositoryId") or "").strip()
        source_ref = str(item.get("sourceRef") or "").strip()
        source_kind = str(item.get("sourceKind") or "branch").strip()
        if source_kind not in {"branch", "tag", "commit"}:
            raise HTTPException(400, "Git ref 来源必须是 branch、tag 或 commit")
        if not repo_id or repo_id in seen:
            raise HTTPException(400, "仓库选择不能为空或重复")
        seen.add(repo_id)
        repo = get_repo(project_id, repo_id)
        commit_sha = resolve_repository_ref(repo, source_ref)
        row = ReleaseRepositoryRef(
            id=_id("RRF"), project_id=project_id, release_id=release_id,
            repository_id=repo_id, repository_name=str(repo.get("name") or repo_id),
            source_ref=source_ref, source_kind=source_kind, commit_sha=commit_sha,
            repository_url=str(repo.get("url") or ""),
        )
        db.add(row)
        frozen.append({
            "repositoryId": repo_id,
            "repositoryName": row.repository_name,
            "sourceRef": source_ref,
            "sourceKind": source_kind,
            "commitSha": commit_sha,
            "repositoryUrl": row.repository_url,
        })
    return frozen


def repository_choices(project_id: str) -> list[dict[str, Any]]:
    return [
        {
            "id": repo.get("id"), "name": repo.get("name"), "branch": repo.get("branch") or "main",
            "status": repo.get("status"), "commit": repo.get("commit") or "", "url": repo.get("url") or "",
        }
        for repo in list_repos(project_id)
    ]


def ensure_case_revision(
    db: Session,
    project_id: str,
    case: dict[str, Any],
    actor_id: str | None,
) -> TestCaseRevision:
    case_id = str(case.get("id") or "")
    if not case_id:
        raise HTTPException(409, "测试用例缺少稳定 ID")
    content = _case_content(case)
    content_fingerprint = _json_hash(content)
    automation_fingerprint = _json_hash(_automation_content(case))
    existing = db.scalar(select(TestCaseRevision).where(
        TestCaseRevision.project_id == project_id,
        TestCaseRevision.case_id == case_id,
        TestCaseRevision.content_fingerprint == content_fingerprint,
        TestCaseRevision.automation_fingerprint == automation_fingerprint,
    ))
    if existing:
        return existing
    latest_revision = db.scalar(select(func.max(TestCaseRevision.revision)).where(
        TestCaseRevision.project_id == project_id, TestCaseRevision.case_id == case_id,
    ))
    revision = TestCaseRevision(
        id=_id("TCR"), project_id=project_id, case_id=case_id,
        revision=int(latest_revision or 0) + 1,
        content_snapshot=content, content_fingerprint=content_fingerprint,
        automation_fingerprint=automation_fingerprint,
        environment_requirements=_environment_requirements(case),
        source=str(case.get("source") or "manual"), created_by=actor_id,
    )
    db.add(revision)
    db.flush()
    return revision


def release_by_id(db: Session, project_id: str, release_id: str) -> TraceRelease:
    row = db.scalar(select(TraceRelease).where(
        TraceRelease.id == release_id, TraceRelease.project_id == project_id,
    ))
    if not row:
        raise HTTPException(404, "发布版本不存在")
    return row


def set_case_applicability(
    db: Session,
    project_id: str,
    case_id: str,
    from_release_id: str,
    until_release_id: str | None,
    reason: str,
    actor_id: str | None,
) -> TestCaseApplicability:
    start = release_by_id(db, project_id, from_release_id)
    end = release_by_id(db, project_id, until_release_id) if until_release_id else None
    if end and end.release_sequence <= start.release_sequence:
        raise HTTPException(400, "失效发布必须晚于起始发布，区间采用 [from, until)")
    existing = db.scalars(select(TestCaseApplicability).where(
        TestCaseApplicability.project_id == project_id,
        TestCaseApplicability.case_id == case_id,
        TestCaseApplicability.active.is_(True),
    )).all()
    new_end = end.release_sequence if end else None
    for item in existing:
        old_start = release_by_id(db, project_id, item.valid_from_release_id).release_sequence
        old_end = release_by_id(db, project_id, item.valid_until_release_id).release_sequence if item.valid_until_release_id else None
        overlaps = (new_end is None or old_start < new_end) and (old_end is None or start.release_sequence < old_end)
        if overlaps:
            raise HTTPException(409, "该用例已有重叠的版本适用区间")
    row = TestCaseApplicability(
        id=_id("TCA"), project_id=project_id, case_id=case_id,
        valid_from_release_id=from_release_id, valid_until_release_id=until_release_id,
        reason=reason.strip(), confirmed_by=actor_id,
        confirmed_at=datetime.now(UTC), active=True,
    )
    db.add(row)
    return row


def applicable_cases(db: Session, project_id: str, release: TraceRelease) -> tuple[list[str], list[str]]:
    scoped: list[str] = []
    unscoped: list[str] = []
    case_ids = {
        str(row[0]) for row in db.execute(select(TestCaseApplicability.case_id).where(
            TestCaseApplicability.project_id == project_id,
            TestCaseApplicability.active.is_(True),
        )).all()
    }
    for case_id in sorted(case_ids):
        rows = db.scalars(select(TestCaseApplicability).where(
            TestCaseApplicability.project_id == project_id,
            TestCaseApplicability.case_id == case_id,
            TestCaseApplicability.active.is_(True),
        )).all()
        for row in rows:
            start = release_by_id(db, project_id, row.valid_from_release_id).release_sequence
            end = release_by_id(db, project_id, row.valid_until_release_id).release_sequence if row.valid_until_release_id else None
            if start <= release.release_sequence and (end is None or release.release_sequence < end):
                scoped.append(case_id)
                break
    store = Store(db)
    for case in store.all("testCases", project_id):
        case_id = str(case.get("id") or "")
        if case_id and case_id not in case_ids and not case.get("archived"):
            unscoped.append(case_id)
    return scoped, sorted(unscoped)


def freeze_test_assets(db: Session, project_id: str, release: TraceRelease, actor_id: str | None) -> dict[str, Any]:
    store = Store(db)
    scoped_ids, unscoped_ids = applicable_cases(db, project_id, release)
    assets: list[dict[str, Any]] = []
    for case_id in scoped_ids:
        case = store.get("testCases", case_id, project_id)
        if not case or case.get("archived"):
            continue
        revision = ensure_case_revision(db, project_id, case, actor_id)
        db.add(ReleaseTestAsset(
            id=_id("RTA"), project_id=project_id, release_id=release.id,
            case_id=case_id, revision_id=revision.id,
            content_fingerprint=revision.content_fingerprint,
            automation_fingerprint=revision.automation_fingerprint,
            inclusion_reason="版本适用区间命中",
        ))
        assets.append({
            "caseId": case_id, "revisionId": revision.id, "revision": revision.revision,
            "title": case.get("title") or case_id,
            "contentFingerprint": revision.content_fingerprint,
            "automationFingerprint": revision.automation_fingerprint,
        })
    return {
        "testAssets": assets,
        "testAssetSummary": {
            "applicable": len(assets), "unscoped": len(unscoped_ids), "unscopedCaseIds": unscoped_ids,
        },
    }


def test_asset_diff(db: Session, project_id: str, old_release_id: str, new_release_id: str) -> dict[str, Any]:
    old_rows = db.scalars(select(ReleaseTestAsset).where(
        ReleaseTestAsset.project_id == project_id, ReleaseTestAsset.release_id == old_release_id,
    )).all()
    new_rows = db.scalars(select(ReleaseTestAsset).where(
        ReleaseTestAsset.project_id == project_id, ReleaseTestAsset.release_id == new_release_id,
    )).all()
    old = {row.case_id: row for row in old_rows}
    new = {row.case_id: row for row in new_rows}
    added = sorted(new.keys() - old.keys())
    retired = sorted(old.keys() - new.keys())
    modified = sorted(
        case_id for case_id in old.keys() & new.keys()
        if (old[case_id].content_fingerprint, old[case_id].automation_fingerprint)
        != (new[case_id].content_fingerprint, new[case_id].automation_fingerprint)
    )
    unchanged = sorted((old.keys() & new.keys()) - set(modified))
    return {
        "summary": {"added": len(added), "modified": len(modified), "retired": len(retired), "unchanged": len(unchanged)},
        "added": [{"caseId": case_id, "reason": "目标发布新增适用"} for case_id in added],
        "modified": [{"caseId": case_id, "reason": "用例内容或自动化资产指纹变化"} for case_id in modified],
        "retired": [{"caseId": case_id, "reason": "目标发布不再适用"} for case_id in retired],
        "unchanged": [{"caseId": case_id, "reason": "修订与自动化资产未变化"} for case_id in unchanged],
    }
