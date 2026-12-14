"""Live UI -> durable index -> Runtime evaluation -> raw sources, with stale-source counterexample."""
import json,time,re
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/agent-platform/evidence'/('evaluation-product-'+uuid4().hex[:12]);OUT.mkdir()
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=30)
def call(method,path,body=None):
    r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
def save(name,value): (OUT/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2))
token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
receipt={'status':'running','scope':'Product retrieval evaluation using real local embeddings and vector service'};save('receipt',receipt)
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto('http://127.0.0.1:8444/project/ecommerce/quality/evaluations')
        page.get_by_label('邮箱',exact=True).fill(creds['email']);page.get_by_label('密码',exact=True).fill(creds['password'])
        page.get_by_role('button',name='登录',exact=True).click()
        prepare=page.get_by_role('button',name='准备独立实验知识库',exact=True)
        expect(prepare).to_be_visible(timeout=20000)
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/evaluation-datasets/prepare')) as response:
            prepare.click()
        assert response.value.status==200,response.value.text()
        prepared=response.value.json()['data'];receipt.update(prepared);save('receipt',receipt)
        expect(page.get_by_label('实验知识库',exact=False)).to_have_value(prepared['kbId'])
        page.reload()
        expect(page.get_by_label('实验知识库',exact=False)).to_have_value(prepared['kbId'],timeout=15000)
        deadline=time.monotonic()+300
        while time.monotonic()<deadline:
            task=call('GET','/tasks/'+prepared['indexTaskId'])
            if task['runtime']['status'] in {'completed','failed','cancelled'}:break
            page.wait_for_timeout(1000)
        assert task['runtime']['status']=='completed',task
        save('index',task)
        start=page.get_by_role('button',name='开始固定评测',exact=True)
        expect(page.get_by_label('实验知识库',exact=False)).to_have_value(prepared['kbId'])
        expect(start).to_be_enabled(timeout=15000)
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/runtime/evaluations')) as response:
            start.click()
        assert response.value.status==200,response.value.text()
        run=response.value.json()['data'];receipt['runId']=run['id'];save('receipt',receipt)
        deadline=time.monotonic()+300
        while time.monotonic()<deadline:
            detail=call('GET','/runtime/runs/'+run['id'])
            if detail['status'] in {'completed','failed','cancelled'}:break
            page.wait_for_timeout(1000)
        save('run',detail)
        assert detail['status']=='completed',detail.get('error')
        assert detail['output']['verdict']=='pass',detail['output']
        assert detail['output']['planned']==detail['output']['executed']==16
        assert len([a for a in detail['artifacts'] if a['kind']=='evaluation-query'])==16
        assert detail['output']['snapshot']['indexId']==prepared['indexTaskId']
        expect(page.get_by_text('达到门槛',exact=True).last).to_be_visible(timeout=10000)
        expect(page).to_have_url(re.compile(r'/quality/evaluations\?.*run='+run['id']))
        page.get_by_role('heading',name='评测报告',exact=True).scroll_into_view_if_needed()
        page.get_by_text('Recall@3',exact=True).scroll_into_view_if_needed()
        page.screenshot(path=str(OUT/'report-desktop.png'),full_page=True)
        with page.expect_download() as download:
            page.get_by_role('button',name='导出报告与证据',exact=True).click()
        exported=json.loads(Path(download.value.path()).read_text());assert exported['id']==run['id'] and exported['output']==detail['output']
        page.set_viewport_size({'width':390,'height':844});page.get_by_text('Recall@3',exact=True).scroll_into_view_if_needed();page.screenshot(path=str(OUT/'report-mobile.png'),full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile horizontal overflow'
        page.set_viewport_size({'width':1440,'height':1000})
        page.goto('http://127.0.0.1:8444/project/ecommerce/tasks')
        row=page.get_by_role('row').filter(has=page.locator('a[href*="'+run['id']+'"]'))
        expect(row).to_contain_text('固定检索评测',timeout=10000)
        row.get_by_role('link',name='评测结果与证据').click()
        expect(page.get_by_text('运行：'+run['id'],exact=True)).to_be_visible(timeout=10000)
        assert not errors,errors
        receipt['browserErrors']=errors;receipt['metrics']=detail['output']['metrics'];receipt['downloadVerified']=True
        # Mutate only this experiment's synthetic document; historical report remains immutable.
        docs=call('GET','/knowledge/docs?kbId='+prepared['kbId']);call('DELETE','/knowledge/docs/'+docs[0]['id'])
        retry=call('POST','/runtime/runs/'+run['id']+'/retry');deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            negative=call('GET','/runtime/runs/'+retry['id'])
            if negative['status'] in {'failed','completed','cancelled'}:break
            time.sleep(.5)
        save('stale-source',negative)
        assert negative['status']=='failed' and negative['output']=={},negative
        assert not any(a['kind']=='evaluation-report' for a in negative['artifacts'])
        assert call('GET','/runtime/runs/'+run['id'])['output']==detail['output']
        receipt['staleSourceBlocked']=True;receipt['status']='passed';save('receipt',receipt)
        browser.close()
except Exception as exc:
    receipt.update(status='failed',error=type(exc).__name__+': '+str(exc)[:500]);save('receipt',receipt);raise
print(json.dumps({'status':receipt['status'],'metrics':receipt['metrics'],'evidence':str(OUT)},ensure_ascii=False))
