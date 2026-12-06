"""Real Docker browser/visual acceptance; requires the browser runner image."""
import hashlib,json,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/agent-platform/evidence'
trial=OUT/('web-trial-'+uuid4().hex[:12]);trial.mkdir(parents=True)
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',timeout=30)
def call(method,path,body=None):
 r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
env=next(e for e in call('GET','/runtime/environments') if e['name']=='shang-pivot 本地只读验收')
base={'environmentId':env['id'],'mode':'rules','capabilities':['web'],'requirement':'本地商城首页在Chromium桌面、移动视口和Firefox显示尚品汇，无页面脚本异常。',
      'webCases':[{'id':'desktop','title':'Chromium桌面','path':'/','text':'尚品汇','viewport':'desktop','browser':'chromium'},
                  {'id':'mobile','title':'Chromium移动视口','path':'/','text':'尚品汇','viewport':'mobile','browser':'chromium'},
                  {'id':'firefox','title':'Firefox桌面','path':'/','text':'尚品汇','viewport':'desktop','browser':'firefox'}]}
def execute(name,request):
 run=call('POST','/runtime/runs',{'idempotencyKey':uuid4().hex,'request':request});print(name,run['id'],flush=True)
 def wait(states):
  end=time.monotonic()+240
  while time.monotonic()<end:
   item=call('GET','/runtime/runs/'+run['id'])
   if item['status'] in states or item['status'] in {'completed','failed','cancelled','rejected'}:return item
   time.sleep(1)
  raise TimeoutError(run['id'])
 review=wait({'waiting_approval'});assert review['status']=='waiting_approval',review.get('error')
 source=next(a['content']['source'] for a in review['artifacts'] if a['name']=='test_generated.py')
 assert 'test_web' in source and 'test_api' not in source
 call('POST','/runtime/runs/'+run['id']+'/review',{'manifestSha256':next(a['sha256'] for a in run['artifacts'] if a['name']=='execution-manifest.json'),'decision':'approved','note':'核对三个浏览器/视口只读首页用例及本地目标，批准真实截图验收'})
 run=wait({'completed'});(trial/(name+'.json')).write_text(json.dumps(run,ensure_ascii=False,indent=2))
 files=trial/name;files.mkdir()
 for a in run.get('artifacts',[]):
  if a['download']:
   r=client.get('/runtime/artifacts/'+a['id']+'/download');r.raise_for_status();assert hashlib.sha256(r.content).hexdigest()==a['sha256']
   (files/Path(a['name']).name).write_bytes(r.content)
 print(name,run['status'],run['output'].get('verdict'),run.get('error'),flush=True)
 return run
run=execute('web-baseline',base)
assert run['status']=='completed' and run['output']['verdict']=='pass',run['output']
print('Baseline ready for visual inspection; approve via separate command before comparison. Evidence:',trial,flush=True)
(ROOT/'.planning/2026-12-06-agent-platform-acceptance/web-baseline.json').write_text(json.dumps({'runId':run['id'],'evidence':str(trial),'request':base},ensure_ascii=False,indent=2))
