from __future__ import annotations
import json,subprocess,sys,tempfile
from pathlib import Path
from PIL import Image,ImageChops
from sqlalchemy import select
from ..db import SessionLocal
from . import sandbox,service
from .models import Artifact,Run


def performance(state):
    request=state['request']
    from .execution_manifest import verify
    verify(state)
    script=state['performanceScript']
    output=sandbox.execute(state['run_id'],script,state['environment'],lambda:service.check_cancel(state['run_id']),
                           kind='k6',executor=state['executionManifest']['executors']['k6'])
    for path in output['files']:
        service.artifact(state['run_id'],'performance/'+Path(path).name,'performance-evidence',{},path=path,provenance={'origin':'platform-executor','executor':output['executor']})
    metrics=output['metrics']['metrics']
    def value(name,key):
        metric=metrics[name]
        return (metric.get('values') or metric).get(key)
    return {'id':'performance','title':'k6 受控负载','kind':'performance','outcome':'passed' if output['exitCode']==0 else 'failed',
            'p95Ms':value('http_req_duration','p(95)'),'errorRate':value('http_req_failed','value') if 'value' in metrics['http_req_failed'] else value('http_req_failed','rate'),
            'requests':value('http_reqs','count'),'thresholds':{'maxP95Ms':request['maxP95Ms'],'maxErrorRate':request['maxErrorRate']},'executor':output['executor']}


def security(state):
    # Scan generated executable source with Bandit, then add explicit non-applicable scope.
    with tempfile.TemporaryDirectory(prefix='quality-scan-') as temp:
        script=Path(temp)/'test_generated.py';script.write_text(state.get('script',''))
        process=subprocess.run([sys.executable,'-m','bandit','-f','json',str(script)],capture_output=True,text=True,timeout=30)
    if process.returncode not in (0,1): raise RuntimeError('Bandit执行失败，禁止判为通过')
    result=json.loads(process.stdout)
    if result.get('errors'): raise RuntimeError('Bandit扫描不完整')
    findings=result.get('results',[])
    report={'scanner':'bandit','findings':findings,'metrics':result.get('metrics',{}),
            'scope':'本次生成的Python脚本；不代表完整渗透测试或Java依赖漏洞扫描',
            'unexecuted':['Java SAST/CVE','第三方服务渗透','生产安全认证']}
    service.artifact(state['run_id'],'security-report.json','security',report,provenance={'origin':'platform-scanner'})
    return {'id':'security','title':'生成脚本静态安全检查','kind':'security','outcome':'failed' if findings else 'passed',
            'findings':len(findings),'scope':report['scope'],'unexecuted':report['unexecuted']}


def visual(state):
    baseline=state['request']['baselineRunId']
    with SessionLocal() as db:
        reference=service.scoped(db,Run,baseline,state['project_id'])
        approved=db.scalar(select(Artifact).where(Artifact.run_id==baseline,Artifact.kind=='visual-baseline-approval'))
        if reference.status!='completed' or not approved: raise ValueError('视觉基线未完成或未人工确认')
        snapshots={a.name:a for a in db.scalars(select(Artifact).where(Artifact.run_id==baseline,Artifact.kind=='executor-evidence')).all()}
        current=db.scalars(select(Artifact).where(Artifact.run_id==state['run_id'],Artifact.kind=='executor-evidence')).all()
    compared=[]
    for shot in current:
        if not shot.name.endswith('.png'): continue
        old=snapshots.get(shot.name)
        if not old: compared.append({'name':shot.name,'changedRatio':1,'reason':'基线缺少同一用例截图'});continue
        a=Image.open(old.path).convert('RGB');b=Image.open(shot.path).convert('RGB')
        if a.size!=b.size: compared.append({'name':shot.name,'changedRatio':1,'reason':'图像尺寸不一致'});continue
        diff=ImageChops.difference(a,b)
        ratio=sum(1 for pixel in diff.getdata() if max(pixel)>20)/(a.width*a.height)
        path=sandbox.output_root(state['run_id'])/('diff-'+shot.name)
        diff.save(path)
        service.artifact(state['run_id'],'diff-'+shot.name,'visual-diff',{},path=path,provenance={'origin':'platform-comparison','baselineRunId':baseline})
        compared.append({'name':shot.name,'changedRatio':round(ratio,6)})
    if not compared: raise ValueError('没有真实截图可比较')
    threshold=.01
    report={'baselineRunId':baseline,'threshold':threshold,'comparisons':compared}
    service.artifact(state['run_id'],'visual-report.json','visual',report)
    return {'id':'visual','title':'已审批截图基线比较','kind':'visual',
            'outcome':'passed' if all(c['changedRatio']<=threshold for c in compared) else 'failed',**report}


def run_tools(state):
    from .execution_manifest import verify
    verify(state)
    results=[]
    for name,fn in [('performance',performance),('security',security),('visual',visual)]:
        if name not in state['plan']['capabilities']: continue
        service.check_cancel(state['run_id'])
        try: results.append(fn(state))
        except Exception as exc: results.append({'id':name,'title':name,'kind':name,'outcome':'error','error':f'{type(exc).__name__}: {exc}'[:1000]})
    return results
