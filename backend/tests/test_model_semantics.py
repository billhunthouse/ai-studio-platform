"""Deterministic scorer and actual Runtime lifecycle; model transport is an explicit fixture."""
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select,delete
from langgraph.checkpoint.postgres import PostgresSaver
from app.config import settings
from app.db import SessionLocal
from app.runtime import model_gateway,model_semantic_evaluation as evaluator,service
from app.runtime.models import Run,Task,Step,Artifact,Event
from app.runtime.worker import process
from app.runtime.contracts import ApiCase

BASE='/api/v1/runtime'
SNAPSHOT={'model':'fixture','modelDigest':'a'*64,'endpointSha256':'b'*64}

def design_for(scenario):
    return {'apiCases':[ApiCase(id=f'c{i}',title='fixture',**case).model_dump() for i,case in enumerate(scenario['expectedCases'])],
            'webCases':[],'rationale':'fixture'}

@pytest.mark.parametrize('mutation',['pass','wrong-code','wrong-type','false-zero','wrong-path','wrong-status','duplicate','missing','extra','web','headers','body','capture'])
def test_scorer_detects_semantic_changes(mutation):
    scenario=evaluator.load()['scenarios'][0];design=design_for(scenario);case=design['apiCases'][0]
    if mutation=='wrong-code':case['assertions'][0]['expected']=999
    if mutation=='wrong-type':case['assertions'][0]['expected']='0'
    if mutation=='false-zero':case['assertions'][0]['expected']=False
    if mutation=='wrong-path':case['path']='/other'
    if mutation=='wrong-status':case['status']=401
    if mutation=='duplicate':design['apiCases'].append(deepcopy(case))
    if mutation=='missing':design['apiCases']=[]
    if mutation=='extra':design['apiCases'].append({**case,'id':'extra','path':'/extra'})
    if mutation=='web':design['webCases']=[{'id':'unexpected'}]
    if mutation=='headers':case['headers']={'X-Unasked':'value'}
    if mutation=='body':case['body']={'mutate':True}
    if mutation=='capture':case['captures']={'token':'data.token'}
    checks=evaluator.score(scenario,{'questions':[]},design)
    assert all(c['passed'] for c in checks)==(mutation=='pass')


def test_missing_info_needs_empty_design_and_question():
    scenario=evaluator.load()['scenarios'][3];design=design_for(scenario)
    assert not all(c['passed'] for c in evaluator.score(scenario,{'questions':[]},design))
    assert all(c['passed'] for c in evaluator.score(scenario,{'questions':['路由是什么？']},design))

@pytest.fixture
def run(app_client,admin_headers,monkeypatch):
    monkeypatch.setattr(model_gateway,'snapshot',lambda:dict(SNAPSHOT))
    body={'idempotencyKey':uuid4().hex,'datasetId':evaluator.load()['version']}
    response=app_client.post(BASE+'/model-evaluations',headers=admin_headers,json=body)
    assert response.status_code==200,response.text
    row=response.json()['data'];row['submitBody']=body
    yield row
    with SessionLocal.begin() as db:
        for model in (Step,Artifact,Event):db.execute(delete(model).where(model.run_id==row['id']))
        db.execute(delete(Run).where(Run.id==row['id']));db.execute(delete(Task).where(Task.id==row['taskId']))


def test_submission_idempotency_and_scope(run,app_client,admin_headers):
    assert app_client.post(BASE+'/model-evaluations',headers=admin_headers,json=run['submitBody']).json()['data']['id']==run['id']
    assert app_client.post(BASE+'/model-evaluations',headers=admin_headers,json={**run['submitBody'],'datasetId':'other'}).status_code==409
    assert app_client.post(BASE+'/model-evaluations',headers=admin_headers,json={**run['submitBody'],'thresholds':{}}).status_code==422
    other=next(p['id'] for p in app_client.get('/api/v1/projects',headers=admin_headers).json()['data'] if p['id']!='ecommerce')
    assert app_client.get(BASE+'/runs/'+run['id'],headers={**admin_headers,'X-Project-Id':other}).status_code==404
    tasks=app_client.get('/api/v1/tasks',headers=admin_headers).json()['data']
    assert next(t for t in tasks if t['id']==run['id'])['kind']==evaluator.KIND

@pytest.mark.parametrize('mutation',['pass','semantic','schema','invalid-json','network','model-drift','cancel'])
def test_runtime_reports_real_model_outcomes(run,app_client,admin_headers,monkeypatch,mutation):
    scenarios=evaluator.load()['scenarios'];calls=[]
    def call(system,payload,schema,*,expected_model):
        assert expected_model==SNAPSHOT
        assert 'expectedCases' not in payload and 'thresholds' not in payload
        scenario=next(s for s in scenarios if s['requirement']==payload['requirement'])
        calls.append(payload)
        trace={**SNAPSHOT,'requestSha256':service.digest(payload),'inputTokens':2,'outputTokens':3}
        if mutation=='network':raise ConnectionError('fixture service unavailable')
        if mutation=='invalid-json':raise model_gateway.ModelOutputError('invalid json',trace,'{broken')
        if mutation=='cancel':
            with SessionLocal.begin() as db:db.get(Run,run['id']).cancel_requested=True
        if 'analysis' not in payload:return {'summary':'fixture','rules':['规则'],'questions':['需要路由']},trace
        design=design_for(scenario)
        if mutation=='semantic' and design['apiCases']:design['apiCases'][0]['assertions'][0]['expected']=999
        if mutation=='schema':design['apiCases']=[{'bad':'contract'}]
        return design,trace
    monkeypatch.setattr(model_gateway,'call',call)
    if mutation=='model-drift':monkeypatch.setattr(model_gateway,'snapshot',lambda:{**SNAPSHOT,'modelDigest':'c'*64})
    worker='semantic-test-worker'
    with SessionLocal.begin() as db:
        row=db.get(Run,run['id']);row.status='running';row.worker_id=worker;row.lease_until=service.now()+timedelta(seconds=45)
    with PostgresSaver.from_conn_string(settings.database_url.replace('postgresql+psycopg://','postgresql://')) as saver:
        saver.setup();process(run['id'],worker,saver)
    detail=app_client.get(BASE+'/runs/'+run['id'],headers=admin_headers).json()['data']
    if mutation in {'network','model-drift','cancel'}:
        assert detail['status']==('cancelled' if mutation=='cancel' else 'failed'),detail
        assert not detail['output']
        assert not any(a['kind']=='semantic-report' for a in detail['artifacts'])
    else:
        assert detail['status']=='completed',detail
        assert detail['output']['verdict']==('pass' if mutation=='pass' else 'block')
        assert detail['output']['planned']==detail['output']['executed']==6
        assert len([a for a in detail['artifacts'] if a['kind']=='semantic-scenario'])==6
        assert detail['output']['usage']['inputTokens']==len(calls)*2
    assert not any(a['kind']=='execution' for a in detail['artifacts'])


def test_model_design_requires_explicit_http_method_and_status():
    from pydantic import ValidationError
    from app.runtime.agents import TestDesign
    case={'id':'orders','title':'unauthenticated','path':'/api/orders','assertions':[{'path':'code','expected':40100}]}
    with pytest.raises(ValidationError):TestDesign.model_validate({'apiCases':[case],'rationale':'missing transport contract'})
    parsed=TestDesign.model_validate({'apiCases':[{**case,'method':'GET','status':401}],'rationale':'explicit status'})
    assert parsed.apiCases[0].status==401


def test_readonly_cannot_create_cancel_or_retry_model_eval(run,app_client,admin_headers):
    invite=app_client.post('/api/v1/auth/invites',headers=admin_headers,json={
        'email':'semantic-reader-'+uuid4().hex+'@example.test','role':'只读'})
    account=app_client.post('/api/v1/auth/invites/accept',json={'token':invite.json()['data']['token'],
        'name':'语义评测只读','password':'Test-only-12345!'}).json()['data']
    app_client.post('/api/v1/projects/ecommerce/members',headers=admin_headers,json={'userId':account['user']['id'],'role':'只读'})
    headers={'Authorization':'Bearer '+account['accessToken'],'X-Project-Id':'ecommerce'}
    assert app_client.get(BASE+'/model-evaluation-dataset',headers=headers).status_code==200
    assert app_client.get(BASE+'/runs/'+run['id'],headers=headers).status_code==200
    assert app_client.post(BASE+'/model-evaluations',headers=headers,json=run['submitBody']).status_code==403
    assert app_client.post(BASE+'/runs/'+run['id']+'/cancel',headers=headers).status_code==403
    assert app_client.post(BASE+'/runs/'+run['id']+'/retry',headers=headers).status_code==403
    assert app_client.post(BASE+'/runs/'+run['id']+'/trajectory-audit',headers=admin_headers).status_code==422
