"""Real PostgreSQL Runtime contracts; retrieval transport is an explicit test fixture."""
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import delete, select
from langgraph.checkpoint.postgres import PostgresSaver
from app.config import settings
from app.db import SessionLocal
from app.store import store
from app import knowledge_jobs, knowledge_search
from app.runtime import service
from app.runtime.models import Run, Task, Step, Artifact, Event
from app.runtime.worker import process
from app.runtime.evaluation_dataset import load

BASE = '/api/v1/runtime'

@pytest.fixture
def prepared(app_client, admin_headers):
    body = {'datasetId':load()['version'], 'idempotencyKey':uuid4().hex}
    response = app_client.post(BASE+'/evaluation-datasets/prepare',headers=admin_headers,json=body)
    assert response.status_code == 200,response.text
    data = response.json()['data']; data['body'] = body
    yield data
    with SessionLocal.begin() as db:
        runs = db.scalars(select(Run).where(Run.environment['kbId'].astext == data['kbId'])).all()
        for run in runs:
            for model in (Event,Artifact,Step):db.execute(delete(model).where(model.run_id == run.id))
            task_id = run.task_id; db.delete(run); db.flush()
            if not db.scalar(select(Run.id).where(Run.task_id == task_id)):db.execute(delete(Task).where(Task.id==task_id))
        db.execute(delete(knowledge_jobs.IndexJob).where(knowledge_jobs.IndexJob.kb_id == data['kbId']))
    for collection in ('kbChunks','kbDocs'):
        for row in store.all(collection,'ecommerce'):
            if row['kbId']==data['kbId']:store.delete(collection,row['id'])
    store.delete('kbs',data['kbId'])

@pytest.fixture
def indexed(prepared):
    # Publication fixture only. Real Ollama/Qdrant acceptance is a separate script.
    with SessionLocal.begin() as db:
        job=db.get(knowledge_jobs.IndexJob,prepared['indexTaskId']);job.status='completed'
        row=store.get('kbs',prepared['kbId'],'ecommerce')
        row={**row,'activeIndexId':job.id,'indexedSourceHash':job.source_hash,
             'embeddingModel':settings.quality_embedding_model,'vectorStatus':'indexed'}
    store.put('kbs',row['id'],row)
    return prepared

def submit(client,headers,prepared):
    body={'datasetId':load()['version'],'kbId':prepared['kbId'],'idempotencyKey':uuid4().hex}
    r=client.post(BASE+'/evaluations',headers=headers,json=body)
    assert r.status_code==200,r.text
    return body,r.json()['data']

def run_worker(run):
    worker='eval-test-worker'
    with SessionLocal.begin() as db:
        row=db.get(Run,run['id']);row.status='running';row.worker_id=worker;row.lease_until=service.now()+timedelta(seconds=45)
    dsn=settings.database_url.replace('postgresql+psycopg://','postgresql://')
    with PostgresSaver.from_conn_string(dsn) as saver:
        saver.setup();process(run['id'],worker,saver)

def test_prepare_idempotent_and_pending_refused(prepared,app_client,admin_headers):
    again=app_client.post(BASE+'/evaluation-datasets/prepare',headers=admin_headers,json=prepared['body']).json()['data']
    assert again=={k:prepared[k] for k in ('kbId','indexTaskId')}
    response=app_client.post(BASE+'/evaluations',headers=admin_headers,json={**prepared['body'],'kbId':prepared['kbId']})
    assert response.status_code==409
    docs=[d for d in store.all('kbDocs','ecommerce') if d['kbId']==prepared['kbId']]
    assert len(docs)==16 and len({d['filename'] for d in docs})<16


def test_idempotency_scope_and_input_guards(indexed,app_client,admin_headers):
    body,run=submit(app_client,admin_headers,indexed)
    assert app_client.post(BASE+'/evaluations',headers=admin_headers,json=body).json()['data']['id']==run['id']
    assert app_client.post(BASE+'/evaluations',headers=admin_headers,json={**body,'datasetId':'other'}).status_code==409
    assert app_client.post(BASE+'/evaluations',headers=admin_headers,json={**body,'thresholds':{}}).status_code==422
    projects=app_client.get('/api/v1/projects',headers=admin_headers).json()['data']
    other=next(p['id'] for p in projects if p['id']!='ecommerce'); headers={**admin_headers,'X-Project-Id':other}
    assert app_client.get(BASE+'/runs/'+run['id'],headers=headers).status_code==404
    assert app_client.post(BASE+'/evaluations',headers=headers,json=body).status_code==404
    tasks=app_client.get('/api/v1/tasks',headers=admin_headers).json()['data']
    assert next(t for t in tasks if t['id']==run['id'])['kind']=='retrieval-evaluation'


@pytest.mark.parametrize('condition',['pass','empty','service-error','unknown-source','duplicate','source-drift','index-drift','cancel','lease'])
def test_evaluation_preserves_truth(indexed,app_client,admin_headers,monkeypatch,condition):
    body,run=submit(app_client,admin_headers,indexed)
    with SessionLocal() as db: request=db.get(Task,run['taskId']).request
    frozen=request['snapshot']; dataset=request['dataset']; calls=[]
    def search(pid,query,top_k,kb_id,rerank):
        assert pid=='ecommerce' and kb_id==indexed['kbId'] and rerank is False and top_k==3
        calls.append(query)
        if condition=='service-error': raise ConnectionError('Explicit retrieval fixture unavailable')
        item=next(q for q in dataset['queries'] if q['query']==query)
        doc=frozen['documentMap'][item['expectedDocumentIds'][0]]
        chunk_id,chunk=next((k,v) for k,v in frozen['chunks'].items() if v['docId']==doc)
        hit={'id':chunk_id,'docId':doc,'sourceSha256':chunk['sha256'],'retrievalMode':'hybrid'}
        if condition=='unknown-source': hit['id']='unknown'
        if condition in ('source-drift','index-drift'):
            kb=store.get('kbs',kb_id,pid)
            store.put('kbs',kb_id,{**kb,**({'vectorStatus':'stale'} if condition=='source-drift' else {'activeIndexId':'changed'})})
        if condition in ('cancel','lease'):
            with SessionLocal.begin() as db:
                row=db.get(Run,run['id'])
                if condition=='cancel':row.cancel_requested=True
                else:row.lease_until=service.now()-timedelta(seconds=1)
        return [] if condition=='empty' else [hit,hit] if condition=='duplicate' else [hit]
    monkeypatch.setattr(knowledge_search,'search',search)
    run_worker(run)
    result=app_client.get(BASE+'/runs/'+run['id'],headers=admin_headers).json()['data']
    if condition in ('pass','empty'):
        assert result['status']=='completed',result
        assert result['output']['verdict']==('pass' if condition=='pass' else 'block')
        assert result['output']['metrics']['recallAtK']==(1 if condition=='pass' else 0)
        assert result['output']['planned']==result['output']['executed']==len(calls)==16
        assert len([a for a in result['artifacts'] if a['kind']=='evaluation-query'])==16
        assert len(result['steps'])==1 and result['steps'][0]['status']=='completed'
        assert result['approval']=={}
    else:
        assert result['status']==('cancelled' if condition=='cancel' else 'failed'),result
        assert not result['output']
        assert not any(a['kind']=='evaluation-report' for a in result['artifacts'])
        assert len(calls)==1


def test_changed_content_rejected_before_run(indexed,app_client,admin_headers):
    chunk=next(c for c in store.all('kbChunks','ecommerce') if c['kbId']==indexed['kbId'])
    store.put('kbChunks',chunk['id'],{**chunk,'content':'伪造替换'})
    response=app_client.post(BASE+'/evaluations',headers=admin_headers,json={**indexed['body'],'kbId':indexed['kbId']})
    assert response.status_code==409


def test_readonly_user_can_read_but_not_execute(indexed,app_client,admin_headers):
    _,run=submit(app_client,admin_headers,indexed)
    invite=app_client.post('/api/v1/auth/invites',headers=admin_headers,json={
        'email':'eval-reader-'+uuid4().hex+'@example.test','role':'只读'})
    assert invite.status_code==200
    accepted=app_client.post('/api/v1/auth/invites/accept',json={
        'token':invite.json()['data']['token'],'name':'评测只读测试','password':'Test-only-12345!'})
    assert accepted.status_code==200
    account=accepted.json()['data']
    assert app_client.post('/api/v1/projects/ecommerce/members',headers=admin_headers,json={
        'userId':account['user']['id'],'role':'只读'}).status_code==200
    headers={'Authorization':'Bearer '+account['accessToken'],'X-Project-Id':'ecommerce'}
    assert app_client.get(BASE+'/runs/'+run['id'],headers=headers).status_code==200
    assert app_client.get(BASE+'/evaluation-datasets',headers=headers).status_code==200
    assert app_client.post(BASE+'/evaluation-datasets/prepare',headers=headers,json=indexed['body']).status_code==403
    assert app_client.post(BASE+'/evaluations',headers=headers,json={**indexed['body'],'kbId':indexed['kbId']}).status_code==403
    assert app_client.post(BASE+'/runs/'+run['id']+'/cancel',headers=headers).status_code==403
    assert app_client.post(BASE+'/runs/'+run['id']+'/retry',headers=headers).status_code==403
