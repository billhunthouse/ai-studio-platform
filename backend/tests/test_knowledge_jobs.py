"""Database-backed lifecycle/concurrency regression; embeddings/vector transport are explicit fixtures."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from qdrant_client import models
from app import knowledge_jobs as jobs, knowledge_indexing as indexing
from app.db import SessionLocal
from app.store import store
from app.knowledge_transactions import knowledge_transaction


@pytest.fixture
def corpus(app_client):
    pid='ecommerce'; kb_id='KB-'+uuid4().hex
    store.put('kbs',kb_id,{'id':kb_id,'projectId':pid,'name':'索引测试','activeIndexId':'old-'+kb_id,'vectorStatus':'indexed'})
    doc_id='DOC-'+uuid4().hex
    store.put('kbDocs',doc_id,{'id':doc_id,'projectId':pid,'kbId':kb_id,'filename':'rules.md'})
    for i in range(10):
        key='CH-'+uuid4().hex
        store.put('kbChunks',key,{'id':key,'projectId':pid,'kbId':kb_id,'docId':doc_id,'content':f'订单规则 {i}','index':i})
    yield pid,kb_id,doc_id
    with SessionLocal.begin() as db:
        from sqlalchemy import delete
        db.execute(delete(jobs.IndexJob).where(jobs.IndexJob.kb_id==kb_id))
    for c in store.all('kbChunks',pid):
        if c['kbId']==kb_id: store.delete('kbChunks',c['id'])
    store.delete('kbDocs',doc_id); store.delete('kbs',kb_id)


@pytest.fixture
def vector(monkeypatch):
    class Vector:
        def __init__(self): self.points=[];self.deleted=[];self.on_upsert=lambda:None;self.cleanup_error=False
        def collection_exists(self,_): return True
        def get_collection(self,_):
            return SimpleNamespace(config=SimpleNamespace(params=SimpleNamespace(vectors=models.VectorParams(size=2,distance=models.Distance.COSINE))))
        def upsert(self,_,points,**kw): self.points.extend(points);self.on_upsert()
        def delete(self,_,points_selector,**kw):
            if self.cleanup_error: raise ConnectionError('Qdrant unavailable')
            self.deleted.append({c.key:c.match.value for c in points_selector.filter.must})
        def close(self): pass
    q=Vector()
    monkeypatch.setattr(indexing,'client',lambda:q)
    monkeypatch.setattr(indexing,'embed',lambda texts:[[1.,0.] for _ in texts])
    return q


def submit(corpus):
    with SessionLocal() as db: return jobs.submit(db,*corpus[:2],'test-actor')


def run(corpus):
    task=submit(corpus);worker='test-'+uuid4().hex
    assert jobs.claim(worker)==task['id']
    return task['id'],worker


def state(task_id):
    with SessionLocal() as db: return db.get(jobs.IndexJob,task_id)


def test_concurrent_submit_has_one_job(corpus):
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids=list(pool.map(lambda _:submit(corpus)['id'],range(2)))
    assert ids[0]==ids[1]
    with SessionLocal() as db:
        assert jobs.cancel(db,ids[0],corpus[0])['runtime']['status']=='cancelled'
    assert submit(corpus)['id']!=ids[0]


def test_full_generation_publishes_and_retires_old(corpus,vector):
    task_id,worker=run(corpus)
    seen=[]
    vector.on_upsert=lambda:seen.append(store.get('kbs',corpus[1])['activeIndexId'])
    jobs.process(task_id,worker)
    job=state(task_id)
    assert job.status=='completed' and job.processed==10
    assert all(x=='old-'+corpus[1] for x in seen)
    assert store.get('kbs',corpus[1])['activeIndexId']==task_id
    assert len(vector.points)==10
    assert vector.deleted[0]['indexId']=='old-'+corpus[1]
    assert vector.deleted[0]['projectId']==corpus[0]


@pytest.mark.parametrize('action',['cancel','source','delete','lease','embedding'])
def test_incomplete_generation_never_publishes(corpus,vector,monkeypatch,action):
    task_id,worker=run(corpus);count=0
    def during_batch():
        nonlocal count
        count+=1
        if count!=1:return
        if action=='cancel':
            with SessionLocal() as db: jobs.cancel(db,task_id,corpus[0])
        elif action in ('source','delete'):
            with knowledge_transaction(*corpus[:2]) as source:
                if action=='delete':source.delete('kbs',corpus[1])
                else:
                    c=jobs.sources(*corpus[:2],source)[0]
                    source.put('kbChunks',c['id'],{**c,'content':'changed'})
        elif action=='lease':
            with SessionLocal.begin() as db:
                db.get(jobs.IndexJob,task_id).lease_until=jobs.now()-timedelta(seconds=1)
        else:
            def fail(_):raise RuntimeError('embedding unavailable')
            monkeypatch.setattr(indexing,'embed',fail)
    vector.on_upsert=during_batch
    jobs.process(task_id,worker)
    assert state(task_id).status in {'failed','cancelled'}
    kb=store.get('kbs',corpus[1])
    assert kb is None or kb['activeIndexId']=='old-'+corpus[1]
    assert vector.deleted[0]['indexId']==task_id


def test_failed_cleanup_is_visible(corpus,vector,monkeypatch):
    task_id,worker=run(corpus);vector.cleanup_error=True
    monkeypatch.setattr(indexing,'embed',lambda _:[])
    jobs.process(task_id,worker)
    job=state(task_id)
    assert job.status=='failed' and job.output['cleanupPending']==task_id
    assert any('清理失败' in e['message'] for e in job.logs)


def test_expired_claim_is_failed_not_replayed(corpus):
    task_id,worker=run(corpus)
    with SessionLocal.begin() as db:
        db.get(jobs.IndexJob,task_id).lease_until=jobs.now()-timedelta(seconds=1)
    assert jobs.claim('replacement') is None
    assert state(task_id).status=='failed'
    with pytest.raises(RuntimeError):jobs.check(task_id,worker)


def test_source_transaction_rollback_and_snapshot_serialization(corpus):
    entered=Event();release=Event();started=Event();pid,kb_id,_=corpus
    def writer():
        try:
            with knowledge_transaction(pid,kb_id) as source:
                source.delete('kbDocs',corpus[2]);entered.set()
                assert release.wait(5)
                raise RuntimeError('rollback')
        except RuntimeError:pass
    def enqueue():
        started.set();return submit(corpus)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(writer);assert entered.wait(5)
        second=pool.submit(enqueue);assert started.wait(5)
        try:assert not second.done()
        finally:release.set()
        first.result(timeout=5);task=second.result(timeout=5)
    assert task['runtime']['total']==10
    assert store.get('kbDocs',corpus[2])


def test_index_api_scoping_and_no_manual_finish(corpus,app_client,admin_headers):
    task=app_client.post(f'/api/v1/knowledge/{corpus[1]}/index',headers=admin_headers)
    assert task.status_code==200
    task_id=task.json()['data']['id']
    assert app_client.get('/api/v1/tasks/'+task_id,headers=admin_headers).status_code==200
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as exc:jobs.scoped(db,task_id,'another-project')
        assert exc.value.status_code==404
    assert app_client.post('/api/v1/tasks/'+task_id+'/finish',headers=admin_headers,json={'ok':True}).status_code==404
    assert app_client.post('/api/v1/tasks/'+task_id+'/retry',headers=admin_headers).status_code==409
    assert app_client.post('/api/v1/tasks/'+task_id+'/cancel',headers=admin_headers).json()['data']['runtime']['status']=='cancelled'
    assert app_client.post('/api/v1/tasks/'+task_id+'/retry',headers=admin_headers).json()['data']['id']!=task_id


def test_hybrid_missing_or_unpublished_status(app_client,admin_headers,corpus):
    url='/api/v1/knowledge/recall'
    assert app_client.post(url,headers=admin_headers,json={'query':'test','mode':'hybrid','kbId':'foreign'}).status_code==404
    assert app_client.post(url,headers=admin_headers,json={'query':'test','mode':'hybrid','kbId':corpus[1]}).status_code==409


def test_readonly_user_cannot_enqueue_or_cancel(corpus,app_client,admin_headers):
    invite=app_client.post('/api/v1/auth/invites',headers=admin_headers,
        json={'email':'index-reader-'+uuid4().hex+'@example.test','role':'只读'})
    assert invite.status_code==200,invite.text
    accepted=app_client.post('/api/v1/auth/invites/accept',json={
        'token':invite.json()['data']['token'],'name':'索引只读测试','password':'Test-only-12345!'})
    assert accepted.status_code==200,accepted.text
    account=accepted.json()['data']
    member=app_client.post('/api/v1/projects/ecommerce/members',headers=admin_headers,
                          json={'userId':account['user']['id'],'role':'只读'})
    assert member.status_code==200,member.text
    headers={'Authorization':'Bearer '+account['accessToken'],'X-Project-Id':'ecommerce'}
    task=submit(corpus)
    assert app_client.get('/api/v1/tasks/'+task['id'],headers=headers).status_code==200
    assert app_client.post('/api/v1/knowledge/'+corpus[1]+'/index',headers=headers).status_code==403
    assert app_client.post('/api/v1/tasks/'+task['id']+'/cancel',headers=headers).status_code==403
    assert app_client.delete('/api/v1/knowledge/'+corpus[1],headers=headers).status_code==403
