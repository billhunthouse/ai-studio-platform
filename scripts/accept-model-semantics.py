"""Real model semantic benchmark via UI; a quality block is a valid measured outcome, never a pass."""
import json,time
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/agent-platform/evidence'/('model-semantics-'+uuid4().hex[:12]);OUT.mkdir()
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=30)
def call(method,path,body=None):
    r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
def save(name,value):(OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2))
token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
receipt={'status':'running','scope':'Real local model on fixed synthetic semantic cases; no target HTTP execution'};save('receipt',receipt)
try:
 with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:8444/project/ecommerce/quality/model-evaluations')
    page.get_by_label('邮箱',exact=True).fill(creds['email']);page.get_by_label('密码',exact=True).fill(creds['password'])
    page.get_by_role('button',name='登录',exact=True).click()
    button=page.get_by_role('button',name='运行固定模型评测',exact=True);expect(button).to_be_visible(timeout=20000)
    with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/runtime/model-evaluations')) as response:button.click()
    assert response.value.status==200,response.value.text()
    run=response.value.json()['data'];receipt['runId']=run['id'];save('receipt',receipt)
    print('Submitted',run['id'],'Evidence',OUT,flush=True)
    deadline=time.monotonic()+2400;previous=-1
    while time.monotonic()<deadline:
        detail=call('GET','/runtime/runs/'+run['id']);save('run',detail)
        count=len([a for a in detail['artifacts'] if a['kind']=='semantic-scenario'])
        if count!=previous:print('Completed scenarios',count,'status',detail['status'],flush=True);previous=count
        if detail['status'] in {'completed','failed','cancelled'}:break
        page.wait_for_timeout(2000)
    assert detail['status']=='completed',detail.get('error') or detail['status']
    report=detail['output'];receipt['modelVerdict']=report['verdict'];receipt['metrics']=report['metrics'];receipt['usage']=report['usage']
    assert report['planned']==report['executed']==6
    assert report['verdict'] in {'pass','block'}
    assert report['verdict']==('pass' if all(r['passed'] for r in report['results']) else 'block')
    calls=[c for r in report['results'] for c in r['modelCalls']]
    assert calls and all(c['provider']=='ollama-local' and c['requestSha256'] and c['modelDigest']==report['modelSnapshot']['modelDigest'] for c in calls)
    assert not any(a['kind']=='execution' for a in detail['artifacts'])
    expect(page.get_by_text('场景通过率',exact=True)).to_be_visible(timeout=15000)
    page.get_by_text('场景通过率',exact=True).evaluate("el => el.scrollIntoView({block:'center'})")
    page.screenshot(path=str(OUT/'model-report-desktop.png'),full_page=True)
    with page.expect_download() as download:page.get_by_role('button',name='导出模型报告',exact=True).click()
    exported=json.loads(Path(download.value.path()).read_text());assert exported['output']==report
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_text('场景通过率',exact=True).evaluate("el => el.scrollIntoView({block:'center'})");page.screenshot(path=str(OUT/'model-report-mobile.png'),full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.set_viewport_size({'width':1440,'height':1000});page.goto('http://127.0.0.1:8444/project/ecommerce/tasks')
    row=page.get_by_role('row').filter(has=page.locator('a[href*="'+run['id']+'"]'))
    expect(row).to_contain_text('模型语义评测',timeout=10000)
    row.get_by_role('link',name='模型评测证据').click()
    expect(page.get_by_text('运行：'+run['id'],exact=True)).to_be_visible(timeout=10000)
    assert not errors,errors
    receipt.update(status='measurement-complete',browserErrors=errors,downloadVerified=True)
    save('receipt',receipt);browser.close()
except Exception as exc:
 receipt.update(status='acceptance-error',error=type(exc).__name__+': '+str(exc)[:1000]);save('receipt',receipt);raise
print(json.dumps(receipt,ensure_ascii=False),flush=True)
