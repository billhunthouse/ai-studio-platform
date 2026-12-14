#!/usr/bin/env python3
"""Real local-model/UI acceptance for independent capabilities; no business target execution."""
import argparse, hashlib, json, shutil, tempfile, time
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
PLAN=ROOT/'.planning/2026-12-06-agent-platform-acceptance'
OUT=Path(tempfile.mkdtemp(prefix='capability-acceptance-'))
DEST=ROOT/'docs/agent-platform/evidence'/('independent-capabilities-'+uuid4().hex[:12])
creds=json.loads((PLAN/'platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1', trust_env=False, timeout=30)
login=client.post('/auth/login',json={'email':creds['email'],'password':creds['password']});login.raise_for_status()
client.headers.update({'Authorization':'Bearer '+login.json()['data']['accessToken'],'X-Project-Id':'ecommerce'})
def get(rid):
 r=client.get('/runtime/runs/'+rid);r.raise_for_status();return r.json()['data']
def wait(rid):
 deadline=time.monotonic()+660
 while time.monotonic()<deadline:
  value=get(rid)
  if value['status'] in {'completed','failed','cancelled','rejected'}:return value
  time.sleep(2)
 raise AssertionError('capability task did not finish in time: '+rid)
def save(name,obj): (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
parser=argparse.ArgumentParser();parser.add_argument('--analysis-run');parser.add_argument('--design-run');args=parser.parse_args()
receipt={'status':'running','scope':'independent capabilities with actual local model; no target API execution'}
try:
 with sync_playwright() as pw:
  browser=pw.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
  page.on('pageerror',lambda e: errors.append(str(e)))
  url='http://127.0.0.1:8444/project/ecommerce/quality/capabilities'
  page.goto(url)
  page.get_by_label('邮箱',exact=True).fill(creds['email']);page.get_by_label('密码',exact=True).fill(creds['password'])
  page.get_by_role('button',name='登录',exact=True).click()
  expect(page.get_by_role('button',name='仅分析需求',exact=True)).to_be_visible(timeout=20000)
  if args.analysis_run:
   analysis=get(args.analysis_run)
  else:
   source=ROOT/'backend/app/main.py'
   lines=source.read_text().splitlines();start=next(i for i,l in enumerate(lines) if '@app.get("/healthz")' in l)
   excerpt='\n'.join(lines[start:start+3])+'\n响应封装backend/app/response.py：\n'+(ROOT/'backend/app/response.py').read_text()
   requirement='以下为本地测试平台源码契约，仅分析和设计，不调用接口。来源backend/app/main.py：\n'+excerpt+'\n请设计只读健康检查用例，只使用上述真实路径和响应字段。'
   page.get_by_label('需求材料',exact=True).fill(requirement)
   save('source.json',{'path':'backend/app/main.py','sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'excerpt':excerpt})
   with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/runtime/capabilities')) as response:
    page.get_by_role('button',name='仅分析需求',exact=True).click()
   assert response.value.status==200,response.value.text()
   analysis=response.value.json()['data'];receipt['analysisRunId']=analysis['id'];save('receipt.json',receipt)
  analysis=wait(analysis['id']);save('analysis.json',analysis)
  assert analysis['status']=='completed',analysis.get('error')
  assert analysis['output']['executionVerified'] is False and 'verdict' not in analysis['output']
  assert len(analysis['output']['modelCalls'])==1 and analysis['output']['modelCalls'][0]['provider']=='ollama-local'
  receipt['analysisRunId']=analysis['id']
  # The unreviewed output cannot be used to bypass review.
  if not analysis['approval']:
   denied=client.post('/runtime/capabilities',json={'idempotencyKey':uuid4().hex,'capability':'design','upstreamRunId':analysis['id']})
   assert denied.status_code==409
   receipt['unreviewedDesignHttpStatus']=409
   page.goto(url+'?run='+analysis['id'])
   expect(page.get_by_label('产物审核说明',exact=True)).to_be_visible(timeout=15000)
   page.get_by_label('产物审核说明',exact=True).fill('核对main.py健康接口源码，分析结果仅用于后续草稿设计；管理员自审例外留痕。')
   with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/review')) as reviewed:
    page.get_by_role('button',name='批准此产物版本',exact=True).click()
   assert reviewed.value.status==200,reviewed.value.text()
  original=get(analysis['id']);save('analysis-reviewed.json',original)
  page.goto(url+'?run='+analysis['id'])
  expect(page.get_by_label('上游需求分析版本',exact=True).locator('option[value="'+analysis['id']+'"]')).to_have_count(1,timeout=15000)
  page.get_by_label('上游需求分析版本',exact=True).select_option(analysis['id'])
  if args.design_run:
   design=get(args.design_run)
  else:
   with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/runtime/capabilities')) as response:
    page.get_by_role('button',name='仅生成用例',exact=True).click()
   assert response.value.status==200,response.value.text()
   design=response.value.json()['data']
  receipt['designRunId']=design['id'];save('receipt.json',receipt)
  design=wait(design['id']);save('design.json',design)
  assert design['status']=='completed',design.get('error')
  assert design['output']['upstream']['runId']==analysis['id']
  assert design['output']['validationIssues']==[]
  cases=design['output']['result']['apiCases']
  assert cases and all(c['path']=='/healthz' and c['method']=='GET' and c['status']==200 for c in cases),cases
  assertions=[a for c in cases for a in c['assertions']]
  # Compare concrete values; whole-object equality is a valid, stronger check too.
  def matches(assertion, response):
   value=response
   for field in assertion['path'].split('.') if assertion['path'] else []:
    if not isinstance(value,dict) or field not in value:return False
    value=value[field]
   return assertion['operator']=='equals' and json.dumps(value,sort_keys=True)==json.dumps(assertion['expected'],sort_keys=True)
  expected={'code':0,'message':'success','data':{'status':'ok'}}
  changed={'code':0,'message':'success','data':{'status':'broken'}}
  assert assertions and all(matches(a,expected) for a in assertions),cases
  assert not all(matches(a,changed) for a in assertions), 'Generated assertions miss changed health status'
  receipt['semanticCheck']='expected response accepted; changed health status rejected by generated equality assertions'
  assert len(design['output']['modelCalls'])==1 and design['output']['modelCalls'][0]['provider']=='ollama-local'
  assert [s['name'] for s in design['steps']]==['capability_input','capability_generate']
  assert not any(a['kind']=='executor-evidence' for a in design['artifacts'])
  assert get(analysis['id'])==original
  denied=client.post('/runtime/runs/'+design['id']+'/quality-report');assert denied.status_code==409
  receipt['draftQualityReportHttpStatus']=denied.status_code
  page.goto(url+'?run='+design['id'])
  expect(page.get_by_text(design['id']+' · Graph',exact=False)).to_be_visible(timeout=15000)
  page.get_by_label('产物审核说明',exact=True).scroll_into_view_if_needed()
  page.screenshot(path=str(OUT/'design-desktop.png'),full_page=True)
  page.reload();expect(page.get_by_text(design['id']+' · Graph',exact=False)).to_be_visible(timeout=15000)
  page.set_viewport_size({'width':390,'height':844})
  assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
  page.get_by_label('产物审核说明',exact=True).scroll_into_view_if_needed()
  page.screenshot(path=str(OUT/'design-mobile.png'),full_page=True)
  page.goto('http://127.0.0.1:8444/project/ecommerce/tasks')
  link=page.get_by_role('link',name='产物、审核与来源',exact=True).filter(has_text='产物、审核与来源')
  expect(link.first).to_be_visible(timeout=15000)
  assert any(design['id'] in href for href in link.evaluate_all('(els)=>els.map(e=>e.getAttribute("href"))'))
  assert not errors,errors
  browser.close()
 receipt.update(status='passed',browserErrors=errors,independentModelCalls=2,sourceAnalysisUnchanged=True,executionVerified=False)
except Exception as exc:
 receipt.update(status='failed',error=str(exc)[:2000]);raise
finally:
 save('receipt.json',receipt);shutil.copytree(OUT,DEST)
print(DEST)
