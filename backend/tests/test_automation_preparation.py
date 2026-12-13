"""Preparation uses synthetic DB contracts; it does not approve real business cases."""
from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.automation import assets, preparation, service
from app.automation.contracts import Asset
from app.db import SessionLocal
from app.models import Document, Project
from app.runtime.models import Run, Task
from app.runtime.service import digest


@pytest.fixture
def source(app_client):
    key = uuid4().hex
    pid, case_id = 'P-' + key, 'CASE-' + key
    origin = {'repository': '/isolated', 'commit': 'a' * 40, 'file': 'orders.ts',
              'symbol': 'orders', 'sha256': digest(b'synthetic source')}
    asset = Asset(asset_id='page.orders', asset_name='Orders', asset_type='page', project_id=pid,
        business_domain='orders', source=origin, dependencies=['orders.ts'], asset_version='0' * 64,
        operations=[{'name': 'open', 'action': 'navigate', 'path': '/orders'}]).model_dump()
    package = {'projectId': pid, 'repository': '/isolated', 'commit': origin['commit'],
               'sources': [{'file': 'orders.ts', 'sha256': origin['sha256']}], 'assets': [asset]}
    asset['asset_version'] = assets.versions([asset], package['sources'])['page.orders']
    case = {'id': case_id, 'projectId': pid, 'title': 'Synthetic approved DB contract', 'version': 'v1',
            'status': 'approved', 'precondition': 'Use isolated authorized data', 'steps': ['打开订单列表'],
            'expected': '/orders', 'sourceRequirementId': 'REQ-synthetic',
            'sourceRequirementVersionId': 'RV-synthetic', 'sourceClaimRefs': ['claim-synthetic'],
            'sourceEvidenceRefs': ['evidence-synthetic'], 'sourceTestPointId': 'point-synthetic',
            'sourceTrust': 'approved_version'}
    intent = {'steps': [{'id': 'open', 'asset_id': 'page.orders', 'operation': 'open'}],
              'assertions': [{'id': 'url', 'kind': 'ui_url', 'operator': 'contains', 'oracle_id': 'expected-url'}],
              'coverage': {'steps': {'0': ['open']}, 'expected': {'0': ['url']}}}
    with SessionLocal.begin() as db:
        db.add(Project(id=pid, name='Synthetic preparation contract'))
        db.flush()
        db.add(Document(collection='testCases', doc_id=case_id, data=case))
        db.flush()
        saved = assets.save_package(db, pid, package)
        oracle = service.approve_oracle(db, pid, 'reviewer', {'id': 'expected-url', 'project_id': pid,
            'source_type': 'approved_case', 'source_id': case_id, 'source_version': 'v1',
            'source_hash': digest(case), 'approved_by': 'reviewer', 'basis': 'Explicit synthetic DB contract',
            'expected': '/orders'})
    return {'pid': pid, 'case': case, 'body': {'caseId': case_id, 'packageId': saved['id'],
            'oracleIds': [oracle['id']], 'testData': {}, 'intent': intent}}


def counts():
    with SessionLocal() as db:
        return tuple(db.scalar(select(func.count()).select_from(model)) for model in (Document, Task, Run))


def documents():
    with SessionLocal() as db:
        return {(row.collection, row.doc_id): deepcopy(row.data) for row in db.scalars(select(Document))}


def assert_only_request_audit(before):
    after = documents()
    assert all(after.get(key) == value for key, value in before.items())
    added = {key: value for key, value in after.items() if key not in before}
    assert len(added) == 1
    assert all(key[0] == 'audits' and value['action'] == 'POST /api/v1/automation/preview'
               for key, value in added.items())


def forbid(*args, **kwargs):
    raise AssertionError('Preview must not call a model or create immutable records')


def test_preview_is_read_only_and_matches_persisted_script(source, app_client, admin_headers, monkeypatch):
    headers = {**admin_headers, 'X-Project-Id': source['pid']}
    before = counts()
    before_documents = documents()
    with monkeypatch.context() as guarded:
        guarded.setattr('app.automation.service.immutable', forbid)
        guarded.setattr('app.runtime.model_gateway.call', forbid)
        response = app_client.post('/api/v1/automation/preview', headers=headers, json=source['body'])
    assert response.status_code == 200, response.text
    preview = response.json()['data']
    assert preview['status'] == 'READY'
    assert preview['usage'] == {'calls': 0, 'inputTokens': 0, 'outputTokens': 0}
    assert preview['source']['sourceRequirementVersionId'] == 'RV-synthetic'
    assert preview['ir']['preconditions'] == ['Use isolated authorized data']
    assert preview['caseHash'] == digest(source['case'])
    assert_only_request_audit(before_documents)
    assert counts()[1:] == before[1:]
    response = app_client.post('/api/v1/automation/prepare', headers=headers, json=source['body'])
    assert response.status_code == 200, response.text
    prepared = response.json()['data']
    assert prepared['irHash'] == preview['irHash']
    assert prepared['scriptHash'] == preview['scriptHash']
    assert prepared['caseSnapshot'] == source['case']
    assert prepared['mappingIntent'] == source['body']['intent']
    script = app_client.get(f"/api/v1/automation/prepared/{prepared['id']}/script", headers=headers)
    assert script.status_code == 200, script.text
    assert script.json()['data']['source'] == preview['script']
    assert counts()[1:] == before[1:], 'Preparation must not create a Task or Run'


def test_draft_preview_exposes_gaps_without_writes(source, app_client, admin_headers, monkeypatch):
    with SessionLocal.begin() as db:
        row = db.get(Document, ('testCases', source['case']['id']))
        row.data = {**row.data, 'status': '待评审'}
    before = counts()
    before_documents = documents()
    monkeypatch.setattr('app.runtime.model_gateway.call', forbid)
    response = app_client.post('/api/v1/automation/preview',
        headers={**admin_headers, 'X-Project-Id': source['pid']}, json={'caseId': source['case']['id']})
    result = response.json()['data']
    assert result['status'] == 'NEEDS_REVIEW'
    assert {g['code'] for g in result['gaps']} >= {'CASE_REVIEW_REQUIRED', 'MAPPING_REQUIRED', 'ORACLE_REQUIRED', 'ASSET_PACKAGE_REQUIRED'}
    assert 'script' not in result and 'ir' not in result
    assert_only_request_audit(before_documents)
    assert counts()[1:] == before[1:]


def test_cross_project_and_model_option_are_rejected(source, app_client, admin_headers):
    assert app_client.post('/api/v1/automation/preview', json=source['body']).status_code == 401
    assert app_client.post('/api/v1/automation/preview', headers=admin_headers, json=source['body']).status_code == 404
    assert app_client.post('/api/v1/automation/preview',
        headers={**admin_headers, 'X-Project-Id': source['pid']},
        json={**source['body'], 'useModel': True}).status_code == 422


@pytest.mark.parametrize('mutation', ['case', 'oracle', 'mapping', 'script'])
def test_script_rechecks_frozen_sources(source, mutation):
    body = source['body']
    with SessionLocal.begin() as db:
        saved = service.prepare(db, source['pid'], body['caseId'], body['packageId'], body['oracleIds'],
                                body['testData'], intent=body['intent'])
        if mutation == 'case':
            row = db.get(Document, ('testCases', body['caseId']))
            row.data = {**row.data, 'expected': '/other'}
        elif mutation == 'oracle':
            row = db.get(Document, (service.ORACLES, body['oracleIds'][0]))
            value = deepcopy(row.data); value['oracle']['expected'] = '/other'; row.data = value
        else:
            row = db.get(Document, (service.PREPARED, saved['id']))
            value = deepcopy(row.data)
            if mutation == 'mapping':
                value.pop('mappingIntent')
            else:
                value['scriptHash'] = 'f' * 64
            row.data = value
        db.flush()
        with pytest.raises(ValueError):
            service.prepared_script(db, source['pid'], saved['id'])


def test_expected_mismatch_preview_has_no_script(source):
    body = source['body']
    with SessionLocal.begin() as db:
        oracle = service.read(db, service.ORACLES, body['oracleIds'][0], source['pid'])['oracle']
        wrong = service.approve_oracle(db, source['pid'], 'reviewer', {**oracle, 'expected': '/another-approved-value'})
        result = preparation.preview(db, source['pid'], body['caseId'], body['packageId'], [wrong['id']],
                                     body['testData'], intent=body['intent'])
        assert result['status'] == 'NEEDS_REVIEW'
        assert 'approved Oracle' in result['gaps'][0]['message']
        assert 'script' not in result
