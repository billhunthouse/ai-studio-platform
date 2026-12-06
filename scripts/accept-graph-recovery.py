"""Kill the actual acceptance Worker during a real browser Graph and explicitly retry."""
import json,os,signal,subprocess,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform'
OUT=ROOT/'docs/agent-platform/evidence'/('graph-recovery-'+uuid4().hex[:12]);OUT.mkdir()
credentials=json.loads((STATE/'credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=20)
def call(method,path,body=None):
    r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
def save(name,value):(OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2))
def wait(run_id,states,timeout=240):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:run=call('GET','/runtime/runs/'+run_id)
        except httpx.TransportError:time.sleep(.3);continue
        if run['status'] in states or run['status'] in {'failed','completed','cancelled','rejected'}:return run
        time.sleep(.4)
    raise TimeoutError('Graph state timeout')
def approve(run):
    manifest=next(a for a in run['artifacts'] if a['name']=='execution-manifest.json')
    assert manifest['content']['environment']['webUrl']=='http://127.0.0.1:5274'
    assert manifest['content']['allowWrites'] is False
    return call('POST','/runtime/runs/'+run['id']+'/review',{'decision':'approved',
        'manifestSha256':manifest['sha256'],'note':'仅本地商城首页只读浏览器用例；核对脚本、镜像ID及目标，验收Worker强杀恢复'})
token=call('POST','/auth/login',{'email':credentials['email'],'password':credentials['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
active=[r for r in call('GET','/runtime/runs') if r['status'] in {'queued','running'}]
if active:raise RuntimeError('Another acceptance Graph is active; refusing to kill its Worker')
env=next(e for e in call('GET','/runtime/environments') if e['name']=='shang-pivot 本地只读验收')
request={'environmentId':env['id'],'mode':'rules','capabilities':['web'],'allowWrites':False,
         'requirement':'隔离商城首页显示尚品汇；验证真实Graph执行中Worker强杀后的失败和显式新运行恢复，不产生业务写入。',
         'webCases':[{'id':'recovery-'+str(i),'title':'首页只读恢复检查'+str(i),'path':'/','text':'尚品汇','viewport':'desktop','browser':'chromium'} for i in range(6)]}
run=call('POST','/runtime/runs',{'idempotencyKey':uuid4().hex,'request':request})
run=wait(run['id'],{'waiting_approval'});save('before-approval',run)
assert run['status']=='waiting_approval',run.get('error')
approve(run)
worker=json.loads((STATE/'worker-process.json').read_text());pid=worker['pid']
args=subprocess.check_output(['ps','-p',str(pid),'-o','args='],text=True)
if str(ROOT/'backend/.venv/bin/python') not in args or 'app.runtime.worker' not in args:
    raise RuntimeError('Worker ownership check failed')
filters=['--filter','label=quality.run='+run['id']]
deadline=time.monotonic()+30
while time.monotonic()<deadline:
    ids=subprocess.check_output(['docker','ps','-q',*filters],text=True).splitlines()
    if len(ids)==2:break
    time.sleep(.1)
else:raise TimeoutError('Could not observe active sandbox before kill')
try:
    os.kill(pid,signal.SIGKILL)
finally:
    subprocess.run([str(ROOT/'backend/.venv/bin/python'),str(ROOT/'scripts/start-platform-acceptance.py'),'--restart'],check=True)
print('Actual acceptance Worker killed and restarted; waiting for lease recovery',flush=True)
failed=wait(run['id'],{'failed'},timeout=90);save('after-worker-loss',failed)
assert failed['status']=='failed',failed
assert not failed['output'].get('verdict')=='pass'
assert any(e['kind']=='worker_lost' for e in failed['events'])
# Recovery loop may run just after failure classification.
deadline=time.monotonic()+25
while time.monotonic()<deadline:
    remaining=subprocess.check_output(['docker','ps','-aq',*filters],text=True).splitlines()
    networks=subprocess.check_output(['docker','network','ls','-q',*filters],text=True).splitlines()
    if not remaining and not networks:break
    time.sleep(.5)
assert not remaining and not networks
inputs=list((STATE/'uploads/runtime'/run['id']).glob('input-*'))
assert not inputs,inputs
retried=call('POST','/runtime/runs/'+run['id']+'/retry');assert retried['id']!=run['id']
retried=wait(retried['id'],{'waiting_approval'});save('retry-awaiting-approval',retried)
assert retried['status']=='waiting_approval'
approve(retried)
completed=wait(retried['id'],{'completed'});save('explicit-retry-completed',completed)
assert completed['status']=='completed' and completed['output']['verdict']=='pass',completed.get('error') or completed['output']
assert len(completed['output']['results'])==6,completed['output']
old=call('GET','/runtime/runs/'+run['id']);assert old['status']=='failed'
save('receipt',{'status':'passed','failedRunId':run['id'],'retryRunId':completed['id'],
                'checks':['real Worker SIGKILL in browser Graph','lease failure and resource cleanup','no automatic side-effect replay',
                          'explicit new run requires new approval','six browser cases passed after retry','old failure retained'],
                'remainingContainers':remaining,'remainingNetworks':networks,'remainingInputDirectories':[]})
print('Full Graph recovery passed: '+str(OUT),flush=True)
