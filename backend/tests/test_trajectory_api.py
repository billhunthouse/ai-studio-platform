from datetime import timedelta
from uuid import uuid4
from pathlib import Path
from app.db import SessionLocal
from app.runtime import service
from app.runtime.models import Run

BASE='/api/v1/runtime'


def test_audit_is_scoped_terminal_and_checks_actual_file(app_client,admin_headers,tmp_path):
    env=app_client.post(BASE+'/environments',headers=admin_headers,json={
        'name':'trajectory fixture','apiUrl':'http://127.0.0.1:8086','webUrl':'http://127.0.0.1:5274'}).json()['data']
    run=app_client.post(BASE+'/runs',headers=admin_headers,json={'idempotencyKey':uuid4().hex,'request':{
        'environmentId':env['id'],'requirement':'检查业务接口返回指定成功码','mode':'rules','capabilities':['api'],
        'apiCases':[{'id':'test','title':'test','path':'/api/products','assertions':[{'path':'code','expected':0}]}]}}).json()['data']
    url=BASE+'/runs/'+run['id']+'/trajectory-audit'
    assert app_client.post(url,headers=admin_headers).status_code==409
    with SessionLocal.begin() as db:db.get(Run,run['id']).status='failed'
    file=tmp_path/'runner.log';file.write_text('original')
    aid=service.artifact(run['id'],'runner.log','executor-evidence',{},path=file)
    result=app_client.post(url,headers=admin_headers)
    assert result.status_code==200,result.text
    first=result.json()['data'];assert first['verdict']=='block' and first['fileChecks'][aid] is True
    file.write_text('tampered')
    second=app_client.post(url,headers=admin_headers).json()['data']
    assert second['verdict']=='block' and second['fileChecks'][aid] is False
    assert second['artifactId']!=first['artifactId']
    other=next(p['id'] for p in app_client.get('/api/v1/projects',headers=admin_headers).json()['data'] if p['id']!='ecommerce')
    assert app_client.post(url,headers={**admin_headers,'X-Project-Id':other}).status_code==404
