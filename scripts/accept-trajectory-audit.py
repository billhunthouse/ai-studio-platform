"""Audit preserved real commerce runs through the API, then inspect the UI entry."""
import json
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/agent-platform/evidence'/('trajectory-audit-'+uuid4().hex[:12]);OUT.mkdir()
source=ROOT/'docs/agent-platform/evidence/trial-20261206T073005-98c8cc'
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=30)
def call(method,path,body=None):
 r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
results=[]
for name in ('commerce-pass','commerce-intentional-failure','commerce-tools'):
 run=json.loads((source/(name+'.json')).read_text())
 report=call('POST','/runtime/runs/'+run['id']+'/trajectory-audit')
 (OUT/(name+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2))
 assert report['verdict']=='pass',report
 assert report['qualityVerdict']==('block' if name=='commerce-intentional-failure' else 'pass')
 assert all(report['fileChecks'].values())
 results.append({'name':name,'runId':run['id'],'auditVerdict':report['verdict'],'qualityVerdict':report['qualityVerdict'],'artifactId':report['artifactId']})
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
 page.on('pageerror',lambda error:errors.append(str(error)))
 page.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime?run='+results[-1]['runId'])
 page.get_by_label('邮箱',exact=True).fill(creds['email']);page.get_by_label('密码',exact=True).fill(creds['password'])
 page.get_by_role('button',name='登录',exact=True).click()
 button=page.get_by_role('button',name='审计工具执行轨迹',exact=True);expect(button).to_be_visible(timeout=15000)
 with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/trajectory-audit')) as response:button.click()
 assert response.value.status==200 and response.value.json()['data']['verdict']=='pass'
 aid=response.value.json()['data']['artifactId']
 detail=call('GET','/runtime/runs/'+results[-1]['runId'])
 artifact=next(a for a in detail['artifacts'] if a['id']==aid)
 summary=page.locator('summary').filter(has_text=artifact['name']);expect(summary).to_be_visible(timeout=10000)
 summary.click()
 region=page.get_by_role('region',name='执行轨迹审计结果')
 expect(region).to_contain_text('冻结脚本后审批且审批后才执行')
 expect(region).to_contain_text('轨迹核验通过')
 region.scroll_into_view_if_needed();page.screenshot(path=str(OUT/'trajectory-ui.png'),full_page=True)
 assert not errors,errors
 browser.close()
receipt={'status':'passed','scope':'Audits persisted real commerce traces and current evidence hashes; does not rerun target tests','runs':results,'browserErrors':errors}
(OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2));print(json.dumps({'status':'passed','evidence':str(OUT)}))
