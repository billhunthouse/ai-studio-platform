"""Real Git and PostgreSQL; explicit model/runner fixtures, no business target."""
from copy import deepcopy
from uuid import uuid4
import subprocess
from pathlib import Path
import pytest
from sqlalchemy import select
from langgraph.checkpoint.postgres import PostgresSaver
from app.db import SessionLocal
from app.config import settings
from app.store import store
from app.runtime import service, model_gateway, sandbox
from app.runtime.worker import process
from app.runtime.models import Task, Run, Step, Artifact, Event
from app.runtime.repository_testing import ARTIFACT
from app.runtime.repository_snapshot import freeze

BASE='/api/v1/runtime'
JAVA='''package demo;
@RestController
@RequestMapping("/sample")
public class HealthController {
 @GetMapping("/health")
 public String health() { return "ok"; }
}
'''

@pytest.fixture
def ctx(tmp_path, app_client, admin_headers, monkeypatch):
    root=tmp_path/'repo';root.mkdir()
    def git(*args):return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL).decode().strip()
    git('init','-b','main');git('config','user.email','fixture@example.invalid');git('config','user.name','fixture')
    (root/'HealthController.java').write_text(JAVA);(root/'Page.vue').write_text('<template><h1>Health</h1></template>')
    git('add','HealthController.java','Page.vue');git('commit','-m','fixture')
    sha=git('rev-parse','HEAD');repo_id='repo-'+uuid4().hex
    store.put('repos',repo_id,{'id':repo_id,'projectId':'ecommerce','name':'fixture','path':str(root),'url':str(root)})
    made=[];calls=[]
    def call(prompt,payload,schema,**kwargs):
        calls.append(deepcopy(payload))
        if 'rules' in schema['properties']:
            return {'summary':'健康模块候选规则','rules':[{'statement':'健康接口返回HTTP200和ok','question':'是否确认健康接口响应为ok？','sourceIds':[payload['sources'][0]['id']]}]}, {'provider':'unit-fixture'}
        return {'apiCases':[{'id':'health','title':'检查健康响应','method':'GET','path':'/sample/health','status':200,'ruleIds':[payload['rules'][0]['id']],
                 'assertions':[{'path':'','operator':'equals','expected':'ok'}]}],'rationale':'根据人工确认的健康规则'}, {'provider':'unit-fixture'}
    monkeypatch.setattr(model_gateway,'call',call)
    monkeypatch.setattr(sandbox,'freeze_executor',lambda **kw:{'kind':'pytest','image':'fixture','imageId':'sha256:'+'1'*64,'proxyImage':'proxy','proxyImageId':'sha256:'+'2'*64})
    monkeypatch.setattr(sandbox,'execute',lambda *a,**k:{'results':[{'kind':'api','id':'health','outcome':'passed'}],'files':[],'exitCode':0,'executor':{'kind':'unit-fixture'}})
    def post(path,body):
        response=app_client.post(BASE+path,headers=admin_headers,json=body)
        if response.status_code==200:
            value=response.json()['data']
            if isinstance(value,dict) and str(value.get('id','')).startswith('QX-') and value['id'] not in made:made.append(value['id'])
        return response
    def profile(**kw):
        body={'repositoryId':repo_id,'ref':'main','scopes':['HealthController.java','Page.vue'],'idempotencyKey':uuid4().hex,**kw}
        r=post('/repository-tests',body);assert r.status_code==200,r.text
        return r.json()['data'],body
    def finish(run):
        assert service.claim('repo-test')==run['id']
        with PostgresSaver.from_conn_string(settings.database_url.replace('postgresql+psycopg://','postgresql://')) as saver:
            saver.setup();process(run['id'],'repo-test',saver)
        return app_client.get(BASE+'/runs/'+run['id'],headers=admin_headers).json()['data']
    def review(run,**kw):
        rules=[{'id':r['id'],'statement':r['statement'],'basis':'人工确认合成测试规范'} for r in run['output'].get('rules',[])]
        body={'decision':'approved','note':'核对固定来源及业务预期','artifactSha256':next(a['sha256'] for a in run['artifacts'] if a['name']==ARTIFACT),'rules':rules,**kw}
        return post('/repository-tests/'+run['id']+'/review',body)
    yield profile,finish,review,post,calls,root,git,sha
    with SessionLocal.begin() as db:
        task_ids=[r.task_id for r in db.scalars(select(Run).where(Run.id.in_(made)))]
        for model in [Event,Artifact,Step]:db.query(model).filter(model.run_id.in_(made)).delete(synchronize_session=False)
        db.query(Run).filter(Run.id.in_(made)).delete(synchronize_session=False)
        db.query(Task).filter(Task.id.in_(task_ids)).delete(synchronize_session=False)
    store.delete('repos',repo_id)

def approved_design(ctx):
    profile,finish,review,post,*_=ctx
    p,_=profile();p=finish(p);assert p['status']=='completed',p['error'];assert all(a['fact']['auth']=='unverified' for a in p['output']['profile']['springApis']);assert review(p).status_code==200
    sha=next(a['sha256'] for a in p['artifacts'] if a['name']==ARTIFACT)
    d=post('/repository-tests/'+p['id']+'/design',{'artifactSha256':sha,'idempotencyKey':uuid4().hex})
    assert d.status_code==200,d.text
    d=finish(d.json()['data']);assert d['status']=='completed',d['error'];assert review(d).status_code==200
    return p,d

def execution(ctx, app_client, admin_headers,d):
    env=app_client.post(BASE+'/environments',headers=admin_headers,json={'name':'repo fixture','apiUrl':'http://127.0.0.1:8086','webUrl':'http://127.0.0.1:5274'}).json()['data']
    return ctx[3]('/repository-tests/'+d['id']+'/execute',{'artifactSha256':next(a['sha256'] for a in d['artifacts'] if a['name']==ARTIFACT),'environmentId':env['id'],'idempotencyKey':uuid4().hex})

def test_repository_full_chain_and_lineage(ctx,app_client,admin_headers):
    p,d=approved_design(ctx);run=execution(ctx,app_client,admin_headers,d);assert run.status_code==200,run.text
    run=ctx[1](run.json()['data']);assert run['status']=='waiting_approval',run['error']
    assert len(ctx[4])==2 # No repeated analysis/design on execution.
    manifest=next(a for a in run['artifacts'] if a['name']=='execution-manifest.json')
    assert manifest['content']['repositoryDesignSha256']
    assert not any(a['name']=='execution.json' for a in run['artifacts'])
    r=ctx[3]('/runs/'+run['id']+'/review',{'manifestSha256':manifest['sha256'],'decision':'approved','note':'核对冻结执行清单'})
    assert r.status_code==200,r.text
    run=ctx[1](run);assert run['status']=='completed',run['error'];assert run['output']['verdict']=='pass'
    line=run['output']['repositoryLineage'];assert line['commit']==ctx[-1]
    assert line['designRunId']==d['id'] and line['profileRunId']==p['id']
    assert line['caseRules']['health']==[p['output']['rules'][0]['id']]
    assert line['targetBuildVerification']=='unverified'

def test_snapshot_is_pinned_and_idempotent(ctx):
    profile,finish,_,post,_,root,git,sha=ctx
    run,body=profile();(root/'HealthController.java').write_text(JAVA.replace('ok','changed'));git('add','HealthController.java');git('commit','-m','changed')
    assert post('/repository-tests',body).json()['data']['id']==run['id']
    result=finish(run);assert result['output']['snapshot']['commit']==sha
    assert 'changed' not in result['output']['snapshot']['sources'][0]['text']
    assert post('/repository-tests',{**body,'ref':'HEAD'}).status_code==409

def test_rules_and_versions_are_required(ctx):
    profile,finish,review,post,*_=ctx
    p,_=profile();p=finish(p);sha=next(a['sha256'] for a in p['artifacts'] if a['name']==ARTIFACT)
    assert post('/repository-tests/'+p['id']+'/design',{'artifactSha256':sha,'idempotencyKey':uuid4().hex}).status_code==409
    assert review(p,rules=[]).status_code==422
    assert review(p,artifactSha256='0'*64).status_code==409
    assert review(p).status_code==200
    assert review(p).status_code==409

@pytest.mark.parametrize('change',['artifact','approval','task'])
def test_upstream_tamper_blocks_execution(ctx,app_client,admin_headers,change):
    p,d=approved_design(ctx)
    with SessionLocal.begin() as db:
        r=db.get(Run,p['id'])
        if change=='approval':r.approval={**r.approval,'note':'tampered'}
        elif change=='task':t=db.get(Task,r.task_id);t.request={**t.request,'ref':'other'}
        else:
            a=db.scalar(select(Artifact).where(Artifact.run_id==r.id,Artifact.name==ARTIFACT));a.content={**a.content,'summary':'tampered'}
    assert execution(ctx,app_client,admin_headers,d).status_code==409

def test_queue_tamper_fails_without_execution(ctx,app_client,admin_headers):
    p,d=approved_design(ctx);run=execution(ctx,app_client,admin_headers,d).json()['data']
    with SessionLocal.begin() as db:
        r=db.get(Run,p['id']);r.approval={**r.approval,'note':'changed while queued'}
    result=ctx[1](run);assert result['status']=='failed'
    assert not any(a['name']=='execution.json' for a in result['artifacts'])

@pytest.mark.parametrize('ref,scopes',[('--help',['HealthController.java']),('main',['../outside']),('main',['Page.vue']),('main',['missing'])])
def test_invalid_repository_input(ctx,ref,scopes):
    _,_,_,post,_,_,_,_=ctx
    # Locate only this test's registered repository from its profile request.
    p,body=ctx[0]();ctx[3]('/runs/'+p['id']+'/cancel',{})
    r=post('/repository-tests',{**body,'idempotencyKey':uuid4().hex,'ref':ref,'scopes':scopes});assert r.status_code==422

def test_unknown_rule_and_model_error_never_approve(ctx,monkeypatch):
    profile,finish,review,post,*_=ctx
    p,_=profile();p=finish(p);assert review(p).status_code==200
    monkeypatch.setattr(model_gateway,'call',lambda *a,**k:({'apiCases':[{'id':'bad','title':'bad case','method':'GET','path':'/invented','status':200,'ruleIds':['not-a-rule'],'assertions':[{'path':'code','expected':0}]}],'rationale':'bad output fixture'},{}))
    r=post('/repository-tests/'+p['id']+'/design',{'artifactSha256':next(a['sha256'] for a in p['artifacts'] if a['name']==ARTIFACT),'idempotencyKey':uuid4().hex})
    d=finish(r.json()['data']);assert len(d['output']['validationIssues'])>=2
    assert review(d).status_code==409

def test_legacy_python_never_spawns(monkeypatch):
    from app.executors.pytest_plugin import PLUGIN
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:pytest.fail('host execution must be closed'))
    assert not PLUGIN.available()
    assert PLUGIN.run({'caseType':'pytest','script':'assert True'})['executionVerified'] is False

def test_cross_project_and_missing_review(ctx,app_client,admin_headers):
    p,d=approved_design(ctx)
    other=next(x['id'] for x in app_client.get('/api/v1/projects',headers=admin_headers).json()['data'] if x['id']!='ecommerce')
    headers={**admin_headers,'X-Project-Id':other}
    assert app_client.get(BASE+'/runs/'+p['id'],headers=headers).status_code==404
    assert app_client.post(BASE+'/repository-tests/'+p['id']+'/design',headers=headers,json={'artifactSha256':next(a['sha256'] for a in p['artifacts'] if a['name']==ARTIFACT),'idempotencyKey':uuid4().hex}).status_code==404
    with SessionLocal.begin() as db:
        db.query(Artifact).filter(Artifact.run_id==p['id'],Artifact.name=='repository-review.json').delete()
    assert execution(ctx,app_client,admin_headers,d).status_code==409


def test_dirty_worktree_and_symlink_are_not_read(ctx):
    profile,finish,_,_,_,root,git,sha=ctx
    (root/'HealthController.java').write_text('uncommitted changes must not become source')
    outside=root.parent/'secret.java';outside.write_text('PRIVATE DATA')
    (root/'Link.java').symlink_to(outside);git('add','Link.java');git('commit','-m','symlink fixture')
    r,_=profile(scopes=['HealthController.java','Link.java']);r=finish(r)
    snap=r['output']['snapshot'];assert snap['workingTreeChangesExcluded']
    assert snap['excludedFiles']==1 and len(snap['sources'])==1
    assert snap['sources'][0]['text']==JAVA


def test_upstream_tamper_after_execution_approval_blocks_runner(ctx,app_client,admin_headers,monkeypatch):
    p,d=approved_design(ctx);run=ctx[1](execution(ctx,app_client,admin_headers,d).json()['data']);assert run['status']=='waiting_approval'
    manifest=next(a for a in run['artifacts'] if a['name']=='execution-manifest.json')
    assert ctx[3]('/runs/'+run['id']+'/review',{'decision':'approved','note':'approve test manifest','manifestSha256':manifest['sha256']}).status_code==200
    with SessionLocal.begin() as db:
        source=db.get(Run,d['id']);source.output={**source.output,'status':'tampered'}
    monkeypatch.setattr(sandbox,'execute',lambda *a,**k:pytest.fail('No runner may start after tampering'))
    run=ctx[1](run);assert run['status']=='failed'


def test_cancelled_profile_does_not_call_model(ctx):
    profile,_,_,post,calls,*_=ctx
    run,_=profile();assert post('/runs/'+run['id']+'/cancel',{}).status_code==200
    assert not calls

def test_frozen_dto_fields_are_typed_without_auth_guess():
    from app.runtime.repository_snapshot import facts
    snap={'sources':[{'id':'s1','path':'HealthController.java','text':JAVA.replace('public String health()', 'public R<LoginTenantVo> health()')},
                     {'id':'s2','path':'R.java','text':'public class R<T> { private int code; private String msg; private T data; }'},
                     {'id':'s3','path':'LoginTenantVo.java','text':'public class LoginTenantVo { private List<String> voList; private boolean tenantEnabled; }'}]}
    api=facts(snap)['springApis'][0]['fact']
    assert api['auth']=='unverified'
    assert api['responseContract']['code']=='int'
    assert api['responseContract']['data.voList']=='List<String>'
