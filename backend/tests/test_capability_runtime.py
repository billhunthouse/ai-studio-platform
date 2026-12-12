"""Independent capabilities: real DB/checkpoints, explicit model fixtures, no business target."""
from copy import deepcopy
from uuid import uuid4
import pytest
from sqlalchemy import select
from langgraph.checkpoint.postgres import PostgresSaver
from app.config import settings
from app.db import SessionLocal
from app.runtime import service, model_gateway, sandbox
from app.runtime.worker import process
from app.runtime.models import Run, Task, Artifact
from app.runtime.capabilities import ARTIFACT

BASE = '/api/v1/runtime'
ANALYSIS = {'summary': '检查健康接口', 'rules': ['GET /health返回HTTP200和code=0'], 'risks': [], 'questions': []}
DESIGN = {'apiCases': [{'id': 'health', 'title': '健康接口', 'method': 'GET', 'path': '/health', 'status': 200,
                       'assertions': [{'path': 'code', 'operator': 'equals', 'expected': 0}]}], 'webCases': [], 'rationale': '依据原始契约'}


@pytest.fixture
def context(app_client, admin_headers, monkeypatch):
    made = []; calls = []
    def call(prompt, payload, schema):
        calls.append(deepcopy(payload))
        return deepcopy(ANALYSIS if 'rules' in schema['properties'] else DESIGN), {'provider': 'unit-fixture', 'requestSha256': service.digest(payload)}
    monkeypatch.setattr(model_gateway, 'call', call)
    def no_target(*args, **kwargs):
        pytest.fail('Independent capability must never run sandbox or freeze execution images')
    monkeypatch.setattr(sandbox, 'execute', no_target)
    monkeypatch.setattr(sandbox, 'freeze_executor', no_target)
    def submit(**extra):
        body = {'idempotencyKey': uuid4().hex, 'capability': 'requirement', 'requirement': '真实接口契约GET /health必须返回HTTP200和code=0', **extra}
        response = app_client.post(BASE + '/capabilities', headers=admin_headers, json=body)
        assert response.status_code == 200, response.text
        run = response.json()['data']; made.append(run['id'])
        return run, body
    def finish(run):
        worker = 'capability-test-worker'
        assert service.claim(worker) == run['id']
        with PostgresSaver.from_conn_string(settings.database_url.replace('postgresql+psycopg://', 'postgresql://')) as saver:
            saver.setup(); process(run['id'], worker, saver)
        return app_client.get(BASE + '/runs/' + run['id'], headers=admin_headers).json()['data']
    yield submit, finish, calls, made
    # Remove this fixture's synthetic rows only. Production evidence is never cleared here.
    from app.runtime.models import Step, Event
    with SessionLocal.begin() as db:
        task_ids = [r.task_id for r in db.scalars(select(Run).where(Run.id.in_(made)))]
        for model in (Event, Artifact, Step):
            db.query(model).filter(model.run_id.in_(made)).delete(synchronize_session=False)
        db.query(Run).filter(Run.id.in_(made)).delete(synchronize_session=False)
        db.query(Task).filter(Task.id.in_(task_ids)).delete(synchronize_session=False)


def approve(client, headers, run):
    artifact = next(a for a in run['artifacts'] if a['name'] == ARTIFACT)
    return client.post(BASE + '/capabilities/' + run['id'] + '/review', headers=headers, json={
        'decision': 'approved', 'note': '核对来源及完整产物，本次审核仅确认设计', 'artifactSha256': artifact['sha256']})


def test_independent_analysis_review_design_lineage(app_client, admin_headers, context):
    submit, finish, calls, _ = context
    run, _ = submit(); analysis = finish(run)
    assert analysis['status'] == 'completed' and len(calls) == 1
    assert analysis['output']['result'] == ANALYSIS
    assert 'verdict' not in analysis['output'] and analysis['output']['executionVerified'] is False
    assert [s['name'] for s in analysis['steps']] == ['capability_input', 'capability_generate']
    assert analysis['steps'][1]['mode'] == 'model'
    assert approve(app_client, admin_headers, analysis).status_code == 200
    before = app_client.get(BASE + '/runs/' + run['id'], headers=admin_headers).json()['data']
    child, body = submit(capability='design', requirement='', upstreamRunId=run['id'])
    again = app_client.post(BASE + '/capabilities', headers=admin_headers, json=body)
    assert again.json()['data']['id'] == child['id']
    design = finish(child)
    assert design['status'] == 'completed' and len(calls) == 2
    assert calls[1]['analysis'] == ANALYSIS
    assert design['output']['upstream']['runId'] == run['id']
    assert design['output']['validationIssues'] == []
    assert design['output']['result']['apiCases'][0]['path'] == '/health'
    after = app_client.get(BASE + '/runs/' + run['id'], headers=admin_headers).json()['data']
    assert before == after
    tasks = app_client.get('/api/v1/tasks', headers=admin_headers).json()['data']
    projected = next(t for t in tasks if t['id'] == child['id'])
    assert projected['kind'] == 'agent-capability' and projected['status'] == '已完成'
    assert projected['runtime']['verdict'] is None
    assert app_client.post(BASE + '/runs/' + child['id'] + '/quality-report', headers=admin_headers).status_code >= 400


def test_unreviewed_and_wrong_hash_cannot_be_consumed(app_client, admin_headers, context):
    submit, finish, _, _ = context
    run, _ = submit(); result = finish(run)
    body = {'idempotencyKey': uuid4().hex, 'capability': 'design', 'upstreamRunId': run['id']}
    assert app_client.post(BASE + '/capabilities', headers=admin_headers, json=body).status_code == 409
    assert app_client.post(BASE + '/capabilities/' + run['id'] + '/review', headers=admin_headers,
        json={'artifactSha256': '0'*64, 'decision': 'approved', 'note': 'wrong version'}).status_code == 409
    assert approve(app_client, admin_headers, result).status_code == 200
    assert approve(app_client, admin_headers, result).status_code == 409


@pytest.mark.parametrize('point', ['before_submit', 'after_submit'])
def test_upstream_tampering_blocks_consumption(app_client, admin_headers, context, point):
    submit, finish, calls, _ = context
    run, _ = submit(); result = finish(run); assert approve(app_client, admin_headers, result).status_code == 200
    if point == 'after_submit': child, _ = submit(capability='design', requirement='', upstreamRunId=run['id'])
    with SessionLocal.begin() as db:
        a = db.scalar(select(Artifact).where(Artifact.run_id == run['id'], Artifact.name == ARTIFACT))
        content = deepcopy(a.content); content['result']['rules'] = ['tampered']; a.content = content
    if point == 'before_submit':
        assert app_client.post(BASE + '/capabilities', headers=admin_headers, json={
            'idempotencyKey': uuid4().hex, 'capability': 'design', 'upstreamRunId': run['id']}).status_code == 409
    else:
        result = finish(child)
        assert result['status'] == 'failed' and len(calls) == 1


@pytest.mark.parametrize('bad', ['exception', 'schema'])
def test_model_errors_are_failed_not_template_success(app_client, admin_headers, context, monkeypatch, bad):
    submit, finish, _, _ = context
    def call(*args, **kwargs):
        if bad == 'exception': raise RuntimeError('model unavailable')
        return {'summary': 'no rules'}, {'provider': 'unit-fixture'}
    monkeypatch.setattr(model_gateway, 'call', call)
    run, _ = submit(); result = finish(run)
    assert result['status'] == 'failed' and result['output'] == {}
    assert not any(a['name'] == ARTIFACT for a in result['artifacts'])
    if bad == 'schema': assert any(a['name'] == 'model-call.json' for a in result['artifacts'])


def test_empty_design_is_draft_with_issues_not_approvable(app_client, admin_headers, context, monkeypatch):
    submit, finish, _, _ = context
    run, _ = submit(); result = finish(run); assert approve(app_client, admin_headers, result).status_code == 200
    monkeypatch.setattr(model_gateway, 'call', lambda *args: ({'apiCases': [], 'webCases': [], 'rationale': '缺资料'}, {'provider': 'unit-fixture'}))
    child, _ = submit(capability='design', requirement='', upstreamRunId=run['id']); detail = finish(child)
    assert detail['status'] == 'completed' and detail['output']['validationIssues']
    assert approve(app_client, admin_headers, detail).status_code == 409


def test_idempotency_scope_and_cancellation(app_client, admin_headers, context):
    submit, _, calls, _ = context
    run, body = submit()
    body['requirement'] += ' changed'
    assert app_client.post(BASE + '/capabilities', headers=admin_headers, json=body).status_code == 409
    projects = app_client.get('/api/v1/projects', headers=admin_headers).json()['data']
    other = {**admin_headers, 'X-Project-Id': next(p['id'] for p in projects if p['id'] != 'ecommerce')}
    assert app_client.post(BASE + '/capabilities', headers=other, json={'idempotencyKey': uuid4().hex,
        'capability': 'design', 'upstreamRunId': run['id']}).status_code == 404
    assert run['id'] not in [r['id'] for r in app_client.get(BASE + '/capabilities', headers=other).json()['data']]
    assert app_client.post(BASE + '/runs/' + run['id'] + '/cancel', headers=admin_headers).json()['data']['status'] == 'cancelled'
    assert calls == []


@pytest.mark.parametrize('role', ['只读', '开发者'])
def test_permissions_and_self_review(app_client, admin_headers, context, role):
    submit, finish, _, made = context
    invitation = app_client.post('/api/v1/auth/invites', headers=admin_headers, json={'email': uuid4().hex+'@example.test', 'role': role})
    account = app_client.post('/api/v1/auth/invites/accept', json={'token': invitation.json()['data']['token'], 'name': 'capability tester', 'password': 'Test-only-12345!'}).json()['data']
    app_client.post('/api/v1/projects/ecommerce/members', headers=admin_headers, json={'userId': account['user']['id'], 'role': role})
    headers = {'Authorization': 'Bearer '+account['accessToken'], 'X-Project-Id': 'ecommerce'}
    body = {'idempotencyKey': uuid4().hex, 'capability': 'requirement', 'requirement': 'GET /health 返回HTTP200和code=0'}
    response = app_client.post(BASE+'/capabilities', headers=headers, json=body)
    if role == '只读':
        assert response.status_code == 403
        run, _ = submit(); result = finish(run)
        assert approve(app_client, headers, result).status_code == 403
    else:
        assert response.status_code == 200
        run = response.json()['data']; made.append(run['id']); result = finish(run)
        assert approve(app_client, headers, result).status_code == 403
        assert approve(app_client, admin_headers, result).status_code == 200


@pytest.mark.parametrize('body', [
    {'capability':'requirement','requirement':'short'},
    {'capability':'design','upstreamRunId':'x','requirement':'override source'},
    {'capability':'design'},
    {'capability':'requirement','requirement':'valid requirement text','sourceRefs':[{'path':'x'}]},
])
def test_invalid_submission_rejected(app_client, admin_headers, body):
    assert app_client.post(BASE+'/capabilities', headers=admin_headers, json={**body,'idempotencyKey':uuid4().hex}).status_code == 422


@pytest.mark.parametrize('escape', [False, True])
def test_registered_source_boundary_and_frozen_reuse(app_client, admin_headers, context, tmp_path, escape):
    import subprocess
    from app.store import store
    from app import repos
    submit, finish, calls, _ = context
    repo = tmp_path / 'repo'; repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    source = repo / 'spec.md'; source.write_text('GET /health returns HTTP200 with code=0')
    subprocess.run(['git', '-C', str(repo), 'add', 'spec.md'], check=True)
    subprocess.run(['git', '-C', str(repo), '-c', 'user.email=test@example.test', '-c', 'user.name=Fixture',
                    'commit', '-qm', 'fixture'], check=True)
    (tmp_path / 'outside.md').write_text('must not be read')
    repo_id = 'repo-' + uuid4().hex
    store.put(repos.COLLECTION, repo_id, {'id': repo_id, 'projectId': 'ecommerce', 'path': str(repo)})
    run, _ = submit(repositoryId=repo_id, sourceRefs=[{'path': '../outside.md' if escape else 'spec.md'}])
    result = finish(run)
    if escape:
        assert result['status'] == 'failed' and calls == []
        return
    assert result['status'] == 'completed'
    frozen = result['output']['evidence']['sources'][0]
    assert frozen['sha256'] == service.digest(source.read_bytes())
    assert len(frozen['commit']) == 40
    assert approve(app_client, admin_headers, result).status_code == 200
    source.write_text('new source revision must not silently replace approved material')
    child, _ = submit(capability='design', requirement='', upstreamRunId=run['id'])
    designed = finish(child)
    assert designed['status'] == 'completed'
    assert calls[-1]['sources'] == result['output']['evidence']['sources']
    assert designed['output']['evidence'] == result['output']['evidence']
