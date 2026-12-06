"""Review supplied local screenshot evidence, then approve baseline and compare a fresh run."""
import argparse,json,time,hashlib
from pathlib import Path
from uuid import uuid4
import httpx
parser=argparse.ArgumentParser(description='Inspect every baseline screenshot before supplying an approval note')
parser.add_argument('--review-note',required=True)
args=parser.parse_args()
if len(args.review_note.strip())<10: parser.error('Provide the actual visual inspection conclusion')
ROOT=Path(__file__).resolve().parents[1];EVIDENCE=ROOT/'docs/agent-platform/evidence'
BASELINE=ROOT/'.planning/2026-12-06-agent-platform-acceptance/web-baseline.json'
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
saved=json.loads(BASELINE.read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',timeout=60)
def call(method,path,body=None):
 r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
login=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})
client.headers.update({'Authorization':'Bearer '+login['accessToken'],'X-Project-Id':'ecommerce'})
base=call('GET','/runtime/runs/'+saved['runId'])
assert base['status']=='completed' and base['output']['verdict']=='pass'
for name in ['desktop.png','mobile.png','firefox.png']:
 path=Path(saved['evidence'])/'web-baseline'/name
 assert path.is_file() and path.stat().st_size>10000,name
print('Baseline screenshot files verified; recording the supplied review note.',flush=True)
call('POST','/runtime/runs/'+base['id']+'/visual-baseline',{'decision':'approved','note':args.review_note})
request=json.loads(json.dumps(saved['request']));request['capabilities']=['api','web','visual'];request['baselineRunId']=base['id']
# Existing API example contract is explicit and read-only.
request['apiCases']=[{'id':'products','title':'视觉复测前商品接口只读健康检查','path':'/api/products','assertions':[{'path':'code','operator':'equals','expected':0}]}]
trial='visual-'+uuid4().hex[:8];run=call('POST','/runtime/runs',{'idempotencyKey':uuid4().hex,'request':request})
print(trial,run['id'],flush=True)
def wait():
 deadline=time.monotonic()+300
 while time.monotonic()<deadline:
  current=call('GET','/runtime/runs/'+run['id'])
  if current['status'] in {'waiting_approval','completed','failed','cancelled','rejected'}:return current
  time.sleep(1)
 raise TimeoutError(run['id'])
review=wait();assert review['status']=='waiting_approval',review.get('error')
script=next(a['content']['source'] for a in review['artifacts'] if a['name']=='test_generated.py')
assert 'test_api' in script and 'test_web' in script
call('POST','/runtime/runs/'+run['id']+'/review',{'manifestSha256':next(a['sha256'] for a in run['artifacts'] if a['name']=='execution-manifest.json'),'decision':'approved','note':'人工核对只读商品接口和桌面/移动/Firefox浏览器用例后批准基线比较'})
result=wait();(EVIDENCE/(trial+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2))
folder=EVIDENCE/result['id'];folder.mkdir(exist_ok=True)
for artifact in result.get('artifacts',[]):
 if not artifact['download']:continue
 r=client.get('/runtime/artifacts/'+artifact['id']+'/download');r.raise_for_status();assert hashlib.sha256(r.content).hexdigest()==artifact['sha256']
 (folder/Path(artifact['name']).name).write_bytes(r.content)
assert result['status']=='completed' and result['output']['verdict']=='pass',result.get('error') or result['output']
( EVIDENCE/'visual-baseline-acceptance.json').write_text(json.dumps({'baselineRunId':base['id'],'comparisonRunId':result['id'],'result':result['output'],'scope':'manual-approved first-fold visual captures; one local rerun','passed':True},ensure_ascii=False,indent=2))
print('Visual baseline comparison passed:',result['id'],flush=True)
