from __future__ import annotations
from uuid import uuid4
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import select
from app.runtime import service
from app.runtime.models import Run,Artifact
from app.runtime.worker import process
from app.config import settings
from app.db import SessionLocal

BASE='/api/v1/runtime'

def request_data(client,headers):
    env=client.post(BASE+'/environments',headers=headers,json={
        'name':'isolated test','apiUrl':'http://127.0.0.1:8086','webUrl':'http://127.0.0.1:5274'})
    assert env.status_code==200,env.text
    return {'environmentId':env.json()['data']['id'],'requirement':'商品接口必须返回JSON业务成功码，不执行任何写操作。',
            'mode':'rules','capabilities':['api'],'apiCases':[{'id':'products','title':'商品契约','path':'/api/products',
            'assertions':[{'path':'code','operator':'equals','expected':200}]}]}


def test_runtime_idempotency_and_project_scope(app_client,admin_headers):
    body={'idempotencyKey':uuid4().hex,'request':request_data(app_client,admin_headers)}
    first=app_client.post(BASE+'/runs',headers=admin_headers,json=body)
    assert first.status_code==200,first.text
    run=first.json()['data']
    again=app_client.post(BASE+'/runs',headers=admin_headers,json=body)
    assert again.json()['data']['id']==run['id']
    body['request']['requirement']='同一幂等键不可对应另一项不同需求'
    assert app_client.post(BASE+'/runs',headers=admin_headers,json=body).status_code==409
    projects=app_client.get('/api/v1/projects',headers=admin_headers).json()['data']
    other=next(p['id'] for p in projects if p['id']!=admin_headers['X-Project-Id'])
    assert app_client.get(BASE+'/runs/'+run['id'],headers={**admin_headers,'X-Project-Id':other}).status_code==404
    assert app_client.post(BASE+'/runs/'+run['id']+'/cancel',headers=admin_headers).json()['data']['status']=='cancelled'


def test_runtime_checkpoint_approval_and_real_result_boundary(app_client,admin_headers,monkeypatch):
    from app.runtime import sandbox
    monkeypatch.setattr(sandbox,'freeze_executor',lambda **kw:{'kind':kw.get('kind','pytest'),'image':'fixture','imageId':'sha256:'+'1'*64,'proxyImage':'fixture-proxy','proxyImageId':'sha256:'+'2'*64})
    body={'idempotencyKey':uuid4().hex,'request':request_data(app_client,admin_headers)}
    run=app_client.post(BASE+'/runs',headers=admin_headers,json=body).json()['data']
    worker='test-worker';claimed=service.claim(worker);assert claimed==run['id']
    dsn=settings.database_url.replace('postgresql+psycopg://','postgresql://')
    with PostgresSaver.from_conn_string(dsn) as saver:
        saver.setup();process(claimed,worker,saver)
    detail=app_client.get(BASE+'/runs/'+claimed,headers=admin_headers).json()['data']
    assert detail['status']=='waiting_approval',detail
    assert [s['name'] for s in detail['steps']]==['intake','requirement','plan','design','review','script']
    assert not any(a['kind']=='execution' for a in detail['artifacts'])
    invalid=app_client.post(BASE+'/runs/'+claimed+'/review',headers=admin_headers,json={'decision':'approved','note':'错误清单不得审批','manifestSha256':'0'*64})
    assert invalid.status_code==409
    missing=app_client.post(BASE+'/runs/'+claimed+'/review',headers=admin_headers,json={'decision':'approved','note':'缺少清单不得审批'})
    assert missing.status_code==422
    response=app_client.post(BASE+'/runs/'+claimed+'/review',headers=admin_headers,json={'manifestSha256':next(a['sha256'] for a in detail['artifacts'] if a['name']=='execution-manifest.json'),'decision':'approved','note':'核对冻结脚本与本地目标'})
    assert response.status_code==200,response.text
    assert service.claim(worker)==claimed
    # Unit boundary fixture: an actual failure from a runner must block the report.
    from app.runtime import sandbox
    monkeypatch.setattr(sandbox,'execute',lambda *args,**kw:{'results':[{'id':'products','kind':'api','outcome':'failed','error':'HTTP 500 != 200'}],
        'files':[],'executor':{'kind':'unit-fixture'},'exitCode':1})
    with PostgresSaver.from_conn_string(dsn) as saver: process(claimed,worker,saver)
    detail=app_client.get(BASE+'/runs/'+claimed,headers=admin_headers).json()['data']
    assert detail['status']=='completed',detail
    assert detail['output']['verdict']=='block'
    assert detail['output']['counts']['failed']==1
    assert detail['output']['passRate']==0
    assert detail['approval']['scriptSha256']==detail['output']['scriptSha256']
    assert any(a['kind']=='report' for a in detail['artifacts'])
    with SessionLocal() as db:
        saved=db.scalar(select(Artifact).where(Artifact.run_id==claimed,Artifact.kind=='script'))
        assert saved.provenance['scriptSha256']==detail['approval']['scriptSha256']
