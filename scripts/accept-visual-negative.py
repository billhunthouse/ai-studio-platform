"""Counterexample: changed viewport must fail the approved visual baseline."""
import json,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/agent-platform/evidence'
saved=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/web-baseline.json').read_text())
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
c=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',timeout=30)
def call(method,path,body=None):
 r=c.request(method,path,json=body);r.raise_for_status();return r.json()['data']
login=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})
c.headers.update({'Authorization':'Bearer '+login['accessToken'],'X-Project-Id':'ecommerce'})
request=saved['request'];request['capabilities']=['web','visual'];request['baselineRunId']=saved['runId']
request['webCases'][0]['viewport']='mobile'
run=call('POST','/runtime/runs',{'idempotencyKey':uuid4().hex,'request':request});print(run['id'],flush=True)
def wait():
 deadline=time.monotonic()+240
 while time.monotonic()<deadline:
  item=call('GET','/runtime/runs/'+run['id'])
  if item['status'] in {'waiting_approval','completed','failed','cancelled','rejected'}:return item
  time.sleep(1)
 raise TimeoutError(run['id'])
review=wait();assert review['status']=='waiting_approval',review
call('POST','/runtime/runs/'+run['id']+'/review',{'manifestSha256':next(a['sha256'] for a in run['artifacts'] if a['name']=='execution-manifest.json'),'decision':'approved','note':'视觉负向实验：仅将desktop用例改成移动视口，预期尺寸差异导致阻断，目标仍为本地商城'})
result=wait();(OUT/'visual-negative.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
visual=next(r for r in result['output']['results'] if r['kind']=='visual')
assert result['status']=='completed' and result['output']['verdict']=='block'
assert visual['outcome']=='failed'
assert any(x['name']=='desktop.png' and x.get('reason')=='图像尺寸不一致' for x in visual['comparisons'])
print('Visual negative experiment correctly blocked the changed viewport.',flush=True)
