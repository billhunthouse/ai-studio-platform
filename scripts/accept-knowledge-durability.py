"""Restart only task-owned local acceptance processes and prove index jobs survive API restart."""
import json,os,signal,subprocess,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform'
OUT=ROOT/'docs/agent-platform/evidence'/('index-durability-'+uuid4().hex[:12]);OUT.mkdir()
credentials=json.loads((STATE/'credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',timeout=20,trust_env=False)
def call(method,path,**kw):
    r=client.request(method,path,**kw);r.raise_for_status();return r.json()['data']
token=call('POST','/auth/login',json={'email':credentials['email'],'password':credentials['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
active=[t for t in call('GET','/tasks') if t.get('kind') in {'knowledge-index','quality-runtime'} and t.get('runtime',{}).get('status') in {'running','queued','cancelling'}]
if active:raise RuntimeError('Acceptance worker is busy; refusing to interrupt another run')
record=json.loads((STATE/'worker-process.json').read_text());pid=record['pid']
args=subprocess.check_output(['ps','-p',str(pid),'-o','args='],text=True)
if str(ROOT/'backend/.venv/bin/python') not in args or 'app.runtime.worker' not in args:
    raise RuntimeError('Worker ownership check failed')
receipt={'checks':[]}
try:
    os.kill(pid,signal.SIGTERM)
    deadline=time.monotonic()+10
    while subprocess.run(['ps','-p',str(pid)],stdout=subprocess.DEVNULL).returncode==0:
        if time.monotonic()>deadline:raise RuntimeError('Worker did not stop')
        time.sleep(.1)
    kb=call('POST','/knowledge',json={'name':'重启持久性-'+uuid4().hex[:6],'description':'独立验收合成语料'})
    call('POST','/knowledge/docs',data={'kbId':kb['id']},files={'file':('rules.md','索引发布前不允许部分结果可见。失败任务需要显式重试。'.encode(),'text/markdown')})
    first=call('POST','/knowledge/'+kb['id']+'/index')
    duplicate=call('POST','/knowledge/'+kb['id']+'/index')
    assert first['id']==duplicate['id'] and first['runtime']['status']=='queued'
    stopped=call('POST','/tasks/'+first['id']+'/cancel')
    assert stopped['runtime']['status']=='cancelled'
    retry=call('POST','/tasks/'+first['id']+'/retry')
    assert retry['id']!=first['id'] and retry['runtime']['status']=='queued'
    receipt.update(kb=kb,cancelled=stopped,queuedBeforeRestart=retry)
    receipt['checks']+=['queuedDuplicateDeduplicated','queuedCancellation','explicitNewJobRetry']
    (OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
finally:
    subprocess.run([str(ROOT/'backend/.venv/bin/python'),str(ROOT/'scripts/start-platform-acceptance.py'),'--restart'],check=True)
deadline=time.monotonic()+240;observations=[]
while time.monotonic()<deadline:
    try:job=call('GET','/tasks/'+retry['id'])
    except httpx.TransportError:time.sleep(.5);continue
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code not in {502,503}:raise
        time.sleep(.5);continue
    observations.append({'status':job['runtime']['status'],'processed':job['runtime']['processed']})
    if job['runtime']['status'] in {'completed','failed','cancelled'}:break
    time.sleep(1)
else:raise TimeoutError('Index did not finish after restart')
receipt.update(afterRestart=job,observations=observations)
(OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
assert job['runtime']['status']=='completed',job
assert job['id']==retry['id']
receipt['checks'].append('sameQueuedJobExecutedAfterApiRestart')
receipt['status']='passed'
(OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
print('Durability acceptance passed: '+str(OUT))
