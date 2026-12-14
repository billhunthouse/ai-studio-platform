#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UI proposal + approval + real revalidation; retains the original negative run."""
import argparse
import tempfile
import shutil
import hashlib
import json
import time
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance'
DELIVER=ROOT/'docs/agent-platform/evidence'/('correction-'+uuid4().hex[:12])
OUT=Path(tempfile.mkdtemp(prefix='agent-correction-evidence-'))
creds=json.loads((STATE/'platform/credentials.json').read_text())
c=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=30)
def call(method,path,body=None):
 r=c.request(method,path,json=body);r.raise_for_status();return r.json()['data']
token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
c.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
source=json.loads((ROOT/'docs/agent-platform/evidence/yingyue-runtime-a60aee43ef49/intentional-wrong-code.json').read_text())
source=call('GET','/runtime/runs/'+source['id'])
assert source['output']['verdict']=='block'
original_report=next(a for a in source['artifacts'] if a['name']=='quality-report.json')['sha256']
cases=next(s for s in source['steps'] if s['name']=='design')['output']['design']['apiCases']
cases=json.loads(json.dumps(cases));cases[0]['assertions'][0]['expected']=200
parser=argparse.ArgumentParser();parser.add_argument('--proposal-id');args=parser.parse_args()
receipt={'status':'running','sourceRunId':source['id'],'applicationCodeModified':False}
def save(): (OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
save()
try:
 with sync_playwright() as p:
  browser=p.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':1100});errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime?run='+source['id'])
  page.get_by_label('邮箱',exact=True).fill(creds['email']);page.get_by_label('密码',exact=True).fill(creds['password'])
  page.get_by_role('button',name='登录',exact=True).click()
  region=page.get_by_role('region',name='测试契约修订');expect(region).to_be_visible(timeout=15000)
  if args.proposal_id:
   proposal=next(x for x in call('GET','/runtime/runs/'+source['id']+'/corrections') if x['id']==args.proposal_id)
   assert proposal['status'] in {'pending_review','approved'}
   receipt['proposalId']=proposal['id'];save()
  else:
   region.get_by_text('提出预期契约修订',exact=True).click()
   region.get_by_label('修订原因',exact=True).fill('原验收故意将成功码写成-999验证平台阻断；本次恢复已确认的原始业务契约，并明确只是用例修订。')
   region.get_by_label('修订依据',exact=True).fill('时约云AuthController.tenantList返回R.ok成功码200；先前真实正常Run相同接口已通过，原错误实验记录保留。')
   region.get_by_label('修订用例JSON',exact=True).fill(json.dumps(cases,ensure_ascii=False,indent=2))
   with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/corrections')) as response:
    region.get_by_role('button',name='提交修订提案',exact=True).click()
   assert response.value.status==200,response.value.text()
   proposal=response.value.json()['data'];receipt['proposalId']=proposal['id'];save()
  if proposal.get('rerun'):
   new=proposal['rerun'];receipt['rerunId']=new['id'];save()
   page.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime?run='+new['id'])
  else:
   expect(region.get_by_text(proposal['id'],exact=True)).to_be_visible()
   region.get_by_label('提案审核说明 '+proposal['id'],exact=True).fill('已对照原业务契约及真实正常运行，仅恢复故意错误预期，不修改应用或删除检查；管理员自审留痕。')
   page.wait_for_timeout(5500)
   assert len(region.get_by_label('提案审核说明 '+proposal['id'],exact=True).input_value()) >= 10
   # Select the proposal block by its unique id instead of an older historical proposal.
   block=region.locator('div.border-t').filter(has_text=proposal['id'])
   block.get_by_text('tenant_privacy · 查看修改前后',exact=True).click()
   block.scroll_into_view_if_needed();page.screenshot(path=str(OUT/'proposal-desktop.png'),full_page=True)
   with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/review') and '/corrections/' in r.url) as response:
    block.get_by_role('button',name='批准契约修订',exact=True).click()
   assert response.value.status==200,response.value.text()
   with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/execute') and '/corrections/' in r.url) as response:
    block.get_by_role('button',name='应用修订并创建复验',exact=True).click()
   assert response.value.status==200,response.value.text()
   new=response.value.json()['data'];receipt['rerunId']=new['id'];save()
  approve=page.get_by_role('button',name='批准冻结清单执行',exact=True)
  expect(approve).to_be_visible(timeout=90000)
  assert call('GET','/runtime/runs/'+new['id'])['status']=='waiting_approval'
  page.get_by_label('执行审核说明',exact=True).fill('核对时约云8088只读目标、两条GET、修订预期与冻结镜像；批准本次新脚本执行。')
  approve.click()
  deadline=time.monotonic()+180
  while time.monotonic()<deadline:
   result=call('GET','/runtime/runs/'+new['id'])
   if result['status'] in {'completed','failed','rejected','cancelled'}:break
   time.sleep(1)
  assert result['status']=='completed' and result['output']['verdict']=='pass',result.get('error')
  original=call('GET','/runtime/runs/'+source['id'])
  assert original['output']['verdict']=='block'
  assert next(a for a in original['artifacts'] if a['name']=='quality-report.json')['sha256']==original_report
  proposals=call('GET','/runtime/runs/'+source['id']+'/corrections')
  reviewed=next(x for x in proposals if x['id']==proposal['id'])
  assert reviewed['revalidationVerdict']=='pass' and reviewed['applicationRepairVerified'] is False
  assert call('POST','/runtime/corrections/'+proposal['id']+'/execute')['id']==new['id']
  for name,obj in [('source',original),('rerun',result),('proposal',reviewed)]:
   (OUT/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
  for a in result['artifacts']:
   if a['download']:
    r=c.get('/runtime/artifacts/'+a['id']+'/download');r.raise_for_status()
    assert hashlib.sha256(r.content).hexdigest()==a['sha256']
    (OUT/Path(a['name']).name).write_bytes(r.content)
  page.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime?run='+source['id'])
  region=page.get_by_role('region',name='测试契约修订');expect(region).to_contain_text('复验质量：pass',timeout=15000)
  region.scroll_into_view_if_needed();page.screenshot(path=str(OUT/'revalidated-desktop.png'),full_page=True)
  page.set_viewport_size({'width':390,'height':844});region.scroll_into_view_if_needed()
  assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
  page.screenshot(path=str(OUT/'revalidated-mobile.png'),full_page=True)
  assert not errors,errors
  browser.close()
 receipt.update(status='passed',sourceVerdict='block',revalidationVerdict='pass',browserErrors=errors)
except Exception as e:
 receipt.update(status='failed',error=str(e)[:1200]);raise
finally:
 save()
 shutil.copytree(OUT,DELIVER)
print(DELIVER)
