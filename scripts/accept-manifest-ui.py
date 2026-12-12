"""Approve the exact execution manifest through the real UI and verify its persisted hash."""
import json,time
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/agent-platform/evidence'/('manifest-ui-'+uuid4().hex[:12]);OUT.mkdir()
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=20)
def call(method,path,body=None):
    r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
env=next(e for e in call('GET','/runtime/environments') if e['name']=='shang-pivot 本地只读验收')
run=call('POST','/runtime/runs',{'idempotencyKey':uuid4().hex,'request':{
    'environmentId':env['id'],'requirement':'审批UI验证：只读商品列表返回业务码0。','mode':'rules','capabilities':['api'],
    'apiCases':[{'id':'products','title':'只读商品','path':'/api/products','assertions':[{'path':'code','expected':0}]}]}})
deadline=time.monotonic()+60
while time.monotonic()<deadline:
    run=call('GET','/runtime/runs/'+run['id'])
    if run['status']=='waiting_approval':break
    if run['status'] in {'failed','completed','cancelled'}:raise RuntimeError(run.get('error') or 'Unexpected terminal state')
    time.sleep(.5)
else:raise TimeoutError('Approval did not become ready')
manifest=next(a for a in run['artifacts'] if a['name']=='execution-manifest.json')
assert manifest['content']['environment']['apiUrl']=='http://127.0.0.1:8086'
assert manifest['content']['allowWrites'] is False
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime?run='+run['id'])
    page.get_by_label('邮箱',exact=True).fill(creds['email']);page.get_by_label('密码',exact=True).fill(creds['password'])
    page.get_by_role('button',name='登录',exact=True).click()
    expect(page.get_by_role('button',name='批准冻结清单执行',exact=True)).to_be_visible(timeout=15000)
    summary=page.get_by_role('region',name='本次执行范围')
    expect(summary).to_contain_text('仅允许只读用例')
    expect(summary).to_contain_text('http://127.0.0.1:8086')
    summary.scroll_into_view_if_needed();page.screenshot(path=str(OUT/'approval-summary.png'),full_page=True)
    detail=page.locator('details').filter(has=page.locator('summary').filter(has_text='execution-manifest.json'))
    detail.locator('summary').click()
    expect(detail).to_contain_text(manifest['content']['executors']['pytest']['imageId'])
    detail.scroll_into_view_if_needed();page.screenshot(path=str(OUT/'manifest-review.png'),full_page=True)
    page.get_by_label('审核说明',exact=False).fill('已核对只读商品用例、冻结镜像ID和本机目标，批准本次验收')
    with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/runtime/runs/'+run['id']+'/review')) as response:
        page.get_by_role('button',name='批准冻结清单执行',exact=True).click()
    assert response.value.status==200
    approved=response.value.json()['data'];assert approved['approval']['manifestSha256']==manifest['sha256']
    assert not errors,errors
    browser.close()
deadline=time.monotonic()+90
while time.monotonic()<deadline:
    run=call('GET','/runtime/runs/'+run['id'])
    if run['status'] in {'completed','failed','cancelled'}:break
    time.sleep(.5)
assert run['status']=='completed' and run['output']['verdict']=='pass',run.get('error') or run['output']
(OUT/'run.json').write_text(json.dumps(run,ensure_ascii=False,indent=2))
(OUT/'receipt.json').write_text(json.dumps({'status':'passed','runId':run['id'],'manifestSha256':manifest['sha256'],
    'checks':['readable scope and target summary','visible frozen manifest','browser submits exact reviewed hash','real execution passes'],'pageErrors':errors},ensure_ascii=False,indent=2))
print('Manifest UI acceptance passed: '+str(OUT))
