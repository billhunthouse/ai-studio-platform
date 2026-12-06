"""Database lifecycle tests; fabricated records here are not live execution evidence."""
from copy import deepcopy
from uuid import uuid4
import pytest
from app.db import SessionLocal
from app.runtime import service
from app.runtime.models import Run, Task, Step
BASE='/api/v1/runtime'

@pytest.fixture
def failed_run(app_client,admin_headers,tmp_path):
    env=app_client.post(BASE+'/environments',headers=admin_headers,json={'name':'correction test',
        'apiUrl':'http://127.0.0.1:8088','webUrl':'http://127.0.0.1:8088'}).json()['data']
    cases=[{'id':'bad','title':'wrong expectation','method':'GET','path':'/auth/tenant/list','status':200,
        'body':None,'headers':{},'captures':{},'assertions':[{'path':'code','operator':'equals','expected':-999}]}]
    run=app_client.post(BASE+'/runs',headers=admin_headers,json={'idempotencyKey':uuid4().hex,'request':{
        'environmentId':env['id'],'requirement':'业务契约期望code应为数字200，请校验匿名入口',
        'mode':'rules','capabilities':['api'],'apiCases':cases}}).json()['data']
    execution={'results':[{'id':'bad','outcome':'failed','kind':'api','error':'expected -999, actual 200'}]}
    report={'verdict':'block','counts':{'failed':1}}
    with SessionLocal.begin() as db:
        r=db.get(Run,run['id']);r.status='completed';r.output=report
        for name,out in [('design',{'design':{'apiCases':cases,'webCases':[]}}),('execute',{'execution':execution})]:
            db.add(Step(id=service.identifier('QS'),run_id=r.id,name=name,agent_version=r.graph_version,
                mode='deterministic',status='completed',input_hash='a'*64,output=out))
    for name,content in [('quality-report.json',report),('execution.json',execution),
        ('test_generated.py',{'source':'fixture'}),('execution-manifest.json',{'fixture':True})]:
        service.artifact(run['id'],name,'fixture',content)
    file=tmp_path/'results.jsonl';file.write_text('fixture raw evidence')
    service.artifact(run['id'],'results.jsonl','executor-evidence',{},path=file)
    fixed=deepcopy(cases);fixed[0]['assertions'][0]['expected']=200
    body={'rationale':'原验收故意将业务成功码设置为错误数字，本次按已有接口契约修正。',
        'basis':'AuthController tenantList返回R.ok，成功业务码为200；人工复核来源。','apiCases':fixed}
    yield run['id'],body,file
    from app.runtime.models import RepairProposal
    with SessionLocal.begin() as db:
        for proposal in db.query(RepairProposal).filter_by(source_run_id=run['id']).all():
            if proposal.rerun_id:
                child=db.get(Run,proposal.rerun_id)
                if child.status not in service.TERMINAL:
                    child.status='cancelled'


def test_review_and_execution_are_distinct(app_client,admin_headers,failed_run):
    rid,body,_=failed_run
    r=app_client.post(BASE+f'/runs/{rid}/corrections',headers=admin_headers,json=body)
    assert r.status_code==200,r.text
    p=r.json()['data'];url=BASE+'/corrections/'+p['id']
    assert not p['applicationRepairVerified'] and p['revalidationVerdict']=='unverified'
    assert app_client.post(url+'/execute',headers=admin_headers).status_code==409
    review={'decision':'approved','proposalSha256':'0'*64,'note':'已经核实契约来源和期望修订范围'}
    assert app_client.post(url+'/review',headers=admin_headers,json=review).status_code==409
    review['proposalSha256']=p['proposalSha256']
    assert app_client.post(url+'/review',headers=admin_headers,json=review).status_code==200
    child=app_client.post(url+'/execute',headers=admin_headers).json()['data']
    assert child['status']=='queued' and child['approval']=={}
    assert app_client.post(url+'/execute',headers=admin_headers).json()['data']['id']==child['id']
    with SessionLocal() as db:
        assert db.get(Run,rid).output['verdict']=='block'
        task=db.get(Task,db.get(Run,child['id']).task_id)
        assert task.request['apiCases'][0]['assertions'][0]['expected']==200
    assert app_client.get(BASE+f'/runs/{rid}/corrections',headers=admin_headers).json()['data'][0]['revalidationVerdict']=='unverified'


@pytest.mark.parametrize('mutation',['remove','path','operator','assertion','unchanged'])
def test_cannot_remove_or_retarget_checks(app_client,admin_headers,failed_run,mutation):
    rid,body,_=failed_run
    if mutation=='remove':body['apiCases']=[]
    elif mutation=='path':body['apiCases'][0]['path']='/other'
    elif mutation=='operator':body['apiCases'][0]['assertions'][0]['operator']='exists'
    elif mutation=='assertion':body['apiCases'][0]['assertions'].append({'path':'other','expected':0})
    else:body['apiCases'][0]['assertions'][0]['expected']=-999
    assert app_client.post(BASE+f'/runs/{rid}/corrections',headers=admin_headers,json=body).status_code==422


def test_changed_source_cannot_be_approved(app_client,admin_headers,failed_run):
    rid,body,file=failed_run
    p=app_client.post(BASE+f'/runs/{rid}/corrections',headers=admin_headers,json=body).json()['data']
    file.write_text('tampered')
    assert app_client.post(BASE+'/corrections/'+p['id']+'/review',headers=admin_headers,json={
        'decision':'approved','proposalSha256':p['proposalSha256'],'note':'已经核实契约来源和期望修订范围'}).status_code==409


def test_project_boundary_and_rejection(app_client,admin_headers,failed_run):
    rid,body,_=failed_run
    other=next(p['id'] for p in app_client.get('/api/v1/projects',headers=admin_headers).json()['data'] if p['id']!='ecommerce')
    assert app_client.post(BASE+f'/runs/{rid}/corrections',headers={**admin_headers,'X-Project-Id':other},json=body).status_code==404
    p=app_client.post(BASE+f'/runs/{rid}/corrections',headers=admin_headers,json=body).json()['data']
    url=BASE+'/corrections/'+p['id']
    assert app_client.post(url+'/review',headers=admin_headers,json={
        'decision':'rejected','proposalSha256':p['proposalSha256'],'note':'没有提供足够依据，不能批准本次修订'}).status_code==200
    assert app_client.post(url+'/execute',headers=admin_headers).status_code==409


def test_readonly_cannot_change_corrections(app_client,admin_headers,failed_run):
    rid,body,_=failed_run
    invite=app_client.post('/api/v1/auth/invites',headers=admin_headers,json={
        'email':'correction-reader-'+uuid4().hex+'@example.test','role':'只读'})
    account=app_client.post('/api/v1/auth/invites/accept',json={'token':invite.json()['data']['token'],
        'name':'修订只读','password':'Test-only-12345!'}).json()['data']
    app_client.post('/api/v1/projects/ecommerce/members',headers=admin_headers,json={'userId':account['user']['id'],'role':'只读'})
    headers={'Authorization':'Bearer '+account['accessToken'],'X-Project-Id':'ecommerce'}
    url=BASE+f'/runs/{rid}/corrections'
    assert app_client.get(url,headers=headers).status_code==200
    assert app_client.post(url,headers=headers,json=body).status_code==403
    p=app_client.post(url,headers=admin_headers,json=body).json()['data']
    assert app_client.post(BASE+'/corrections/'+p['id']+'/execute',headers=headers).status_code==403
    assert app_client.post(BASE+'/corrections/'+p['id']+'/review',headers=headers,json={
        'decision':'approved','proposalSha256':p['proposalSha256'],'note':'已经核实契约来源和期望修订范围'}).status_code==403


def test_environment_errors_cannot_be_fixed_by_expectation(app_client,admin_headers,failed_run):
    rid,body,_=failed_run
    from app.runtime.models import Artifact
    with SessionLocal.begin() as db:
        step=db.query(Step).filter_by(run_id=rid,name='execute').one()
        output=deepcopy(step.output);output['execution']['results'][0]['outcome']='error';step.output=output
        a=db.query(Artifact).filter_by(run_id=rid,name='execution.json').one()
        a.content=output['execution'];a.sha256=service.digest(a.content)
    assert app_client.post(BASE+f'/runs/{rid}/corrections',headers=admin_headers,json=body).status_code==422


# These exercise PostgreSQL and API boundaries, not the target business application.
def _proposal(client, headers, rid, body):
    response = client.post(BASE + f'/runs/{rid}/corrections', headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()['data']


def _review_body(proposal, decision='approved'):
    return {'decision': decision, 'proposalSha256': proposal['proposalSha256'],
            'note': '已核对原始契约和修改范围，本次仅验证独立审核边界'}


def _approve(client, headers, proposal):
    response = client.post(BASE + '/corrections/' + proposal['id'] + '/review',
                           headers=headers, json=_review_body(proposal))
    assert response.status_code == 200, response.text
    return response.json()['data']


def test_nonadmin_cannot_self_review_but_independent_reviewer_can(app_client, admin_headers, failed_run):
    rid, body, _ = failed_run
    invite = app_client.post('/api/v1/auth/invites', headers=admin_headers, json={
        'email': 'correction-dev-' + uuid4().hex + '@example.test', 'role': '开发者'})
    assert invite.status_code == 200
    accepted = app_client.post('/api/v1/auth/invites/accept', json={
        'token': invite.json()['data']['token'], 'name': '契约修订开发者', 'password': 'Test-only-12345!'})
    assert accepted.status_code == 200
    account = accepted.json()['data']
    membership = app_client.post('/api/v1/projects/ecommerce/members', headers=admin_headers,
                                json={'userId': account['user']['id'], 'role': '开发者'})
    assert membership.status_code == 200
    headers = {'Authorization': 'Bearer ' + account['accessToken'], 'X-Project-Id': 'ecommerce'}
    proposal = _proposal(app_client, headers, rid, body)
    response = app_client.post(BASE + '/corrections/' + proposal['id'] + '/review',
                               headers=headers, json=_review_body(proposal))
    assert response.status_code == 403
    assert '不能审批自己的' in response.text
    reviewed = _approve(app_client, admin_headers, proposal)
    assert reviewed['approval']['mode'] == 'independent'
    assert reviewed['approval']['reviewerId'] != reviewed['createdBy']


@pytest.mark.parametrize('tamper', ['proposal', 'source_file'])
def test_tampering_after_approval_blocks_execution(app_client, admin_headers, failed_run, tamper):
    from app.runtime.models import RepairProposal
    rid, body, file = failed_run
    proposal = _proposal(app_client, admin_headers, rid, body)
    _approve(app_client, admin_headers, proposal)
    if tamper == 'proposal':
        with SessionLocal.begin() as db:
            row = db.get(RepairProposal, proposal['id'])
            payload = deepcopy(row.payload)
            payload['request']['apiCases'][0]['assertions'][0]['expected'] = 999
            row.payload = payload  # Leave the approved hash untouched.
    else:
        file.write_text('changed after approval')
    response = app_client.post(BASE + '/corrections/' + proposal['id'] + '/execute', headers=admin_headers)
    assert response.status_code == 409
    with SessionLocal() as db:
        assert db.get(RepairProposal, proposal['id']).rerun_id is None
        assert db.query(Task).filter_by(idempotency_key='correction-' + proposal['id']).count() == 0


def test_successful_case_is_preserved_in_mixed_result_run(app_client, admin_headers, failed_run):
    from app.runtime.models import Artifact
    rid, body, _ = failed_run
    good = deepcopy(body['apiCases'][0]); good['id'] = 'already-passing'
    with SessionLocal.begin() as db:
        design = db.query(Step).filter_by(run_id=rid, name='design').one()
        output = deepcopy(design.output); output['design']['apiCases'].append(good); design.output = output
        step = db.query(Step).filter_by(run_id=rid, name='execute').one()
        output = deepcopy(step.output)
        output['execution']['results'].append({'id': good['id'], 'kind': 'api', 'outcome': 'passed'})
        step.output = output
        artifact = db.query(Artifact).filter_by(run_id=rid, name='execution.json').one()
        artifact.content = output['execution']; artifact.sha256 = service.digest(artifact.content)
    body['apiCases'].append(deepcopy(good))
    bad = deepcopy(body); bad['apiCases'][1]['assertions'][0]['expected'] = 999
    response = app_client.post(BASE + f'/runs/{rid}/corrections', headers=admin_headers, json=bad)
    assert response.status_code == 422
    assert '只允许修订已断言失败' in response.text
    proposal = _proposal(app_client, admin_headers, rid, body)
    assert [change['caseId'] for change in proposal['payload']['changes']] == ['bad']
    assert proposal['payload']['request']['apiCases'][1] == good


@pytest.mark.parametrize('first_decision', ['approved', 'rejected'])
def test_duplicate_review_cannot_reverse_first_decision(app_client, admin_headers, failed_run, first_decision):
    from app.runtime.models import RepairProposal, Event
    rid, body, _ = failed_run
    proposal = _proposal(app_client, admin_headers, rid, body)
    url = BASE + '/corrections/' + proposal['id'] + '/review'
    first = app_client.post(url, headers=admin_headers, json=_review_body(proposal, first_decision))
    assert first.status_code == 200
    other = 'rejected' if first_decision == 'approved' else 'approved'
    for decision in [first_decision, other]:
        assert app_client.post(url, headers=admin_headers, json=_review_body(proposal, decision)).status_code == 409
    with SessionLocal() as db:
        row = db.get(RepairProposal, proposal['id'])
        assert row.status == first_decision
        assert row.approval['decision'] == first_decision
        assert db.query(Event).filter_by(run_id=rid, kind='correction_reviewed').count() == 1


def _concurrent_requests(app_client, admin_headers, proposal, suffix, monkeypatch, bodies):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from app.runtime.models import RepairProposal
    barrier = Barrier(2, timeout=10); mutex = Lock(); connections = []
    original = service.scoped

    def synchronized(db, model, key, pid, lock=False):
        if model is RepairProposal and key == proposal['id'] and lock:
            connection = db.scalar(text('SELECT pg_backend_pid()'))
            with mutex:
                connections.append(connection)
            barrier.wait()
        return original(db, model, key, pid, lock=lock)

    monkeypatch.setattr(service, 'scoped', synchronized)

    def request(body):
        # Separate HTTP clients/sessions and real simultaneous PostgreSQL connections.
        client = TestClient(app_client.app)
        try:
            return client.post(BASE + '/corrections/' + proposal['id'] + suffix,
                               headers=admin_headers, json=body)
        finally:
            client.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(request, bodies))
    assert len(set(connections)) == 2
    return results


def test_concurrent_execute_creates_exactly_one_child(app_client, admin_headers, failed_run, monkeypatch):
    from app.runtime.models import RepairProposal, Event
    rid, body, _ = failed_run
    proposal = _proposal(app_client, admin_headers, rid, body)
    _approve(app_client, admin_headers, proposal)
    responses = _concurrent_requests(app_client, admin_headers, proposal, '/execute', monkeypatch, [None, None])
    assert [r.status_code for r in responses] == [200, 200]
    ids = {r.json()['data']['id'] for r in responses}
    assert len(ids) == 1
    with SessionLocal() as db:
        tasks = db.query(Task).filter_by(idempotency_key='correction-' + proposal['id']).all()
        assert len(tasks) == 1
        assert db.query(Run).filter_by(task_id=tasks[0].id).count() == 1
        child_id = ids.pop()
        assert db.get(RepairProposal, proposal['id']).rerun_id == child_id
        assert db.query(Event).filter_by(run_id=child_id, kind='correction_revalidation').count() == 1


def test_concurrent_reviews_keep_single_decision(app_client, admin_headers, failed_run, monkeypatch):
    from app.runtime.models import RepairProposal, Event
    rid, body, _ = failed_run
    proposal = _proposal(app_client, admin_headers, rid, body)
    responses = _concurrent_requests(app_client, admin_headers, proposal, '/review', monkeypatch,
                                    [_review_body(proposal, 'approved'), _review_body(proposal, 'rejected')])
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = next(r.json()['data'] for r in responses if r.status_code == 200)
    with SessionLocal() as db:
        row = db.get(RepairProposal, proposal['id'])
        assert row.status == winner['status'] == row.approval['decision']
        assert db.query(Event).filter_by(run_id=rid, kind='correction_reviewed').count() == 1


def test_child_waits_for_new_script_approval_and_preserves_source(app_client, admin_headers, failed_run, monkeypatch):
    from langgraph.checkpoint.postgres import PostgresSaver
    from app.config import settings
    from app.runtime import sandbox
    from app.runtime.models import Artifact
    from app.runtime.worker import process
    rid, body, file = failed_run
    before = app_client.get(BASE + '/runs/' + rid, headers=admin_headers).json()['data']
    before_bytes = file.read_bytes()
    proposal = _proposal(app_client, admin_headers, rid, body)
    _approve(app_client, admin_headers, proposal)
    child = app_client.post(BASE + '/corrections/' + proposal['id'] + '/execute', headers=admin_headers).json()['data']
    monkeypatch.setattr(sandbox, 'freeze_executor', lambda **kw: {
        'kind': kw.get('kind', 'pytest'), 'image': 'fixture', 'imageId': 'sha256:' + '1' * 64,
        'proxyImage': 'fixture-proxy', 'proxyImageId': 'sha256:' + '2' * 64})
    executed = []

    def forbidden(*args, **kwargs):
        executed.append(True)
        raise AssertionError('No execution before independent script approval')

    monkeypatch.setattr(sandbox, 'execute', forbidden)
    worker = 'correction-approval-test'
    assert service.claim(worker) == child['id']
    dsn = settings.database_url.replace('postgresql+psycopg://', 'postgresql://')
    with PostgresSaver.from_conn_string(dsn) as saver:
        saver.setup(); process(child['id'], worker, saver)
    detail = app_client.get(BASE + '/runs/' + child['id'], headers=admin_headers).json()['data']
    assert detail['status'] == 'waiting_approval', detail
    assert detail['approval'] == {}
    assert not executed
    assert not any(step['name'] == 'execute' for step in detail['steps'])
    after = app_client.get(BASE + '/runs/' + rid, headers=admin_headers).json()['data']
    for field in ['status', 'output', 'approval', 'steps', 'artifacts']:
        assert after[field] == before[field], field
    assert file.read_bytes() == before_bytes
    with pytest.raises(RuntimeError, match='不可覆盖'):
        service.artifact(rid, 'quality-report.json', 'report', {'verdict': 'pass'})
    with SessionLocal() as db:
        saved = db.query(Artifact).filter_by(run_id=rid, name='quality-report.json').one()
        assert saved.content['verdict'] == 'block'
