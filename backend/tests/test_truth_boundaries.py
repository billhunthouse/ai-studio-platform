"""Regression tests for audit findings; real HTTP and authenticated role boundaries."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import pytest
from app.provider_health import probe
from app.crypto import encrypt_json


def test_provider_probe_observes_real_http():
    class Handler(BaseHTTPRequestHandler):
        seen = []
        def do_GET(self):
            Handler.seen.append(self.path)
            status = 401 if self.path.startswith('/denied') else 200
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'data': [{'id': 'local-model'}]}).encode())
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        result = probe({'baseUrl': base+'/v1', 'credentials': encrypt_json({'apiKey':'test-only'})})
        assert result['status'] == '正常' and result['httpStatus'] == 200
        assert Handler.seen == ['/v1/models'] and result['checkedAt']
        denied = probe({'baseUrl':base+'/denied'})
        assert denied['status'] == '异常' and denied['httpStatus'] == 401
    finally:
        server.shutdown(); server.server_close(); thread.join()
    failed = probe({'baseUrl':base+'/v1'})
    assert failed['status'] == '异常' and failed['httpStatus'] is None


def test_failed_scan_blocks_even_if_exempted(monkeypatch):
    from app import net_policy, security_scanner
    monkeypatch.setattr(net_policy, 'checked_get', lambda *a, **kw: (_ for _ in ()).throw(OSError('offline')))
    result = security_scanner.scan_mcp_service('http://127.0.0.1:9', 'apikey')
    assert security_scanner.verdict_of(result) == 'blocked'
    for finding in result: finding['exempted'] = True
    assert security_scanner.verdict_of(result) == 'blocked'


def test_reader_chat_cannot_execute_write_tools(app_client, admin_headers, monkeypatch):
    from app.auth import create_access_token
    from app.db import SessionLocal
    from app.models import User, ProjectMember
    from app import defect_service, react_runtime
    pid = admin_headers['X-Project-Id']
    user_id = uuid4().hex
    with SessionLocal() as db:
        user = User(id=user_id, email=f'{user_id}@example.invalid',name='只读验收用户',role='只读')
        db.add(user); db.flush()
        db.add(ProjectMember(id='PM-'+user_id,project_id=pid,user_id=user_id,role='只读'))
        db.commit()
        token = create_access_token(user)
    headers={'Authorization':'Bearer '+token,'X-Project-Id':pid}
    before=len(defect_service.list_drafts(pid))
    attempt={'id':'call-audit','name':'create_defect_draft','arguments':json.dumps({'title':'不应落库'})}
    turns=iter([
        {'content':'','toolCalls':[attempt], 'usage':{}, 'rawMessage':{'role':'assistant','tool_calls':[]}},
        {'content':'没有权限','toolCalls':[], 'usage':{},'rawMessage':{'role':'assistant','content':'没有权限'}},
    ])
    def model(messages,tools,model=None):
        assert 'create_defect_draft' not in [t['function']['name'] for t in tools]
        return next(turns)
    monkeypatch.setattr(react_runtime,'chat_with_tools',model)
    response=app_client.post('/api/v1/ai/conversations/new/messages',headers=headers,json={'text':'创建缺陷'})
    assert response.status_code==200,response.text
    assert len(defect_service.list_drafts(pid))==before
    from app import agent_tools
    with pytest.raises(Exception) as error:
        agent_tools.execute('create_defect_draft',pid,'reader',{'title':'不能绕过'},role='只读')
    assert getattr(error.value,'status_code',None)==403


def test_pipeline_clone_reuses_registered_repo(monkeypatch,tmp_path):
    from app import pipeline,repos
    record={'id':'local-repo','name':'local','status':'已就绪','path':str(tmp_path)}
    monkeypatch.setattr(pipeline.store,'all',lambda collection,pid:[record] if collection==repos.COLLECTION else [])
    result=pipeline._run_clone('project',{'repoName':'local'},lambda *args:None)
    assert result['reused'] is True and result['repoId']=='local-repo'
