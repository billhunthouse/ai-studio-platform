"""Asset-backed automation APIs; compilation and execution remain separate."""
from __future__ import annotations

from typing import Any, Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user, project_scope, project_editor_scope, project_reviewer_scope
from ..db import get_db
from ..models import Document, User
from ..response import ok
from ..store import store
from ..automation import assets, scanner, service
from ..automation.contracts import Contract
from ..runtime import service as runtime
from ..runtime.models import Run, Task

router = APIRouter(prefix='/automation', tags=['automation-engine'])
Read = Annotated[str, Depends(project_scope)]
Edit = Annotated[str, Depends(project_editor_scope)]
Review = Annotated[str, Depends(project_reviewer_scope)]
Actor = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]


class ScanInput(Contract):
    repositoryId: str
    ref: str = 'HEAD'


class OracleInput(Contract):
    oracle: dict[str, Any]


class FixtureInput(Contract):
    contract: dict[str, Any]


class FixtureApprovalInput(Contract):
    fixtureId: str
    note: str = Field(min_length=12, max_length=2000)


class PreviewInput(Contract):
    caseId: str
    packageId: str = ''
    oracleIds: list[str] = Field(default_factory=list)
    testData: dict[str, Any] = Field(default_factory=dict)
    credentialRef: str | None = None
    intent: dict[str, Any] | None = None


class PrepareInput(PreviewInput):
    packageId: str
    oracleIds: list[str] = Field(min_length=1)
    useModel: bool = False


class RunInput(Contract):
    preparedId: str
    environmentId: str
    idempotencyKey: str = Field(min_length=8, max_length=120)


def call(function):
    try:
        return ok(function())
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get('/packages')
def packages(pid: Read, db: DB):
    rows = db.scalars(select(Document).where(Document.collection == assets.PACKAGES)).all()
    return ok([assets.get_package(db, pid, row.doc_id) for row in rows if row.data.get('projectId') == pid])


@router.post('/scan')
def scan(body: ScanInput, pid: Edit, db: DB):
    from .. import repos
    repo = store.get(repos.COLLECTION, body.repositoryId, pid)
    if not repo or not repo.get('path'):
        raise HTTPException(404, '项目内未找到已登记源码仓库')
    def run():
        rows = db.scalars(select(Document).where(Document.collection == assets.CURRENT)).all()
        previous = next((assets.get_package(db, pid, r.data['packageId']) for r in rows if r.data.get('projectId') == pid), None)
        package = scanner.scan_project(pid, repo['path'], body.ref, previous=previous)
        saved = assets.save_package(db, pid, package)
        db.commit()
        return {**saved, 'changes': package['changes'], 'usage': package['usage']}
    return call(run)


@router.post('/oracles')
def oracle(body: OracleInput, pid: Review, user: Actor, db: DB):
    def run():
        result = service.approve_oracle(db, pid, user.id, body.oracle)
        db.commit()
        return result
    return call(run)


@router.post('/fixtures')
def fixture(body: FixtureInput, pid: Edit, db: DB):
    def run():
        row = service.register_fixture(db, pid, body.contract)
        db.commit()
        return row
    return call(run)


@router.post('/fixtures/approve')
def approve_fixture(body: FixtureApprovalInput, pid: Review, user: Actor, db: DB):
    def run():
        result = service.approve_fixture_oracles(db, pid, body.fixtureId, user.id, body.note)
        db.commit()
        return result
    return call(run)


@router.post('/fixtures/case')
def fixture_case(body: FixtureApprovalInput, pid: Review, db: DB):
    def run():
        case = service.fixture_case_record(db, pid, body.fixtureId)
        db.commit()
        return case
    return call(run)


@router.post('/fixtures/register-oracles')
def issue_fixture_oracles(body: FixtureApprovalInput, pid: Review, user: Actor, db: DB):
    def run():
        rows = service.register_fixture_oracles(db, pid, user.id, body.fixtureId)
        db.commit()
        return rows
    return call(run)


@router.get('/fixtures')
def list_fixtures(pid: Read, db: DB):
    return ok(service.fixtures(db, pid))


@router.get('/oracles')
def oracles(pid: Read, db: DB):
    return ok([row.data for row in db.scalars(select(Document).where(Document.collection == service.ORACLES)) if row.data.get('projectId') == pid])


@router.post('/preview')
def preview(body: PreviewInput, pid: Read, db: DB):
    from ..automation import preparation
    return call(lambda: preparation.preview(db, pid, body.caseId, body.packageId, body.oracleIds,
                                           body.testData, body.credentialRef, body.intent))


@router.get('/prepared/{prepared_id}/script')
def script(prepared_id: str, pid: Read, db: DB):
    return call(lambda: service.prepared_script(db, pid, prepared_id))


@router.post('/prepare')
def prepare(body: PrepareInput, pid: Edit, db: DB):
    def run():
        intent, trace = body.intent, None
        if body.useModel:
            if intent is not None:
                raise ValueError('不能同时提交手工映射和模型映射')
            from ..automation.mapping_cache import propose
            case = service._case(db, pid, body.caseId)
            package = assets.get_package(db, pid, body.packageId)
            approved = [service.read(db, service.ORACLES, key, pid)['oracle'] for key in body.oracleIds]
            intent, trace = propose(db, pid, case, package, approved, body.testData, body.credentialRef)
        result = service.prepare(db, pid, body.caseId, body.packageId, body.oracleIds, body.testData,
                                 body.credentialRef, intent, trace)
        db.commit()
        return result
    return call(run)


@router.get('/prepared')
def prepared(pid: Read, db: DB):
    return ok([row.data for row in db.scalars(select(Document).where(Document.collection == service.PREPARED)) if row.data.get('projectId') == pid])


@router.get('/runs')
def runs(pid: Read, db: DB):
    rows = db.scalars(select(Run).join(Task, Task.id == Run.task_id).where(
        Run.project_id == pid, Task.project_id == pid,
        Task.request['kind'].astext == 'automation-engine',
    ).order_by(Run.created_at.desc()).limit(100)).all()
    return ok([runtime.public_run(row) for row in rows])


@router.post('/runs')
def submit(body: RunInput, pid: Edit, user: Actor, db: DB):
    return call(lambda: runtime.public_run(service.submit(db, pid, user.id, body.preparedId,
                                                        body.environmentId, body.idempotencyKey)))
