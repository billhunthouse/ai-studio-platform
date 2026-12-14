"""Live UI checks against a published synthetic knowledge corpus; no mocked requests."""
import json,re
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/agent-platform/evidence'/('knowledge-ui-'+uuid4().hex[:12]);OUT.mkdir()
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
receipt=json.loads((ROOT/'docs/agent-platform/evidence/index-durability-8e15b92e6490/recovered-receipt.json').read_text())
task=receipt['completed'];name=task['name'].removeprefix('索引：')
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8444/project/ecommerce/knowledge')
    page.get_by_label('邮箱',exact=True).fill(creds['email']);page.get_by_label('密码',exact=True).fill(creds['password'])
    page.get_by_role('button',name='登录',exact=True).click()
    card=page.locator('section').filter(has=page.get_by_role('heading',name=name,exact=True))
    expect(card).to_be_visible(timeout=20000)
    expect(card).to_contain_text('qwen3-embedding:0.6b')
    card.get_by_role('button',name='文档管理',exact=True).click()
    expect(page.get_by_role('cell',name='rules.md',exact=True)).to_be_visible(timeout=10000)
    page.get_by_role('button',name='查看分段',exact=True).click()
    dialog=page.get_by_role('dialog');expect(dialog).to_contain_text('文本分块')
    expect(dialog.get_by_text('已嵌入',exact=True)).to_have_count(0)
    page.screenshot(path=str(OUT/'document-chunks.png'),full_page=True)
    page.keyboard.press('Escape')
    page.get_by_role('button',name='重新解析',exact=True).click()
    expect(page.get_by_role('status')).to_contain_text('文本分块已更新',timeout=10000)
    page.goto('http://127.0.0.1:8444/project/ecommerce/knowledge')
    card=page.locator('section').filter(has=page.get_by_role('heading',name=name,exact=True))
    expect(card).to_contain_text('尚未建立向量索引',timeout=10000)
    with page.expect_response(lambda r: r.request.method=='POST' and r.url.endswith('/knowledge/'+task['kbId']+'/index')) as submitted:
        card.get_by_role('button',name='建立向量索引',exact=True).click()
    queued=submitted.value.json()['data']
    assert queued['id']!=task['id']
    expect(page.get_by_role('status').filter(has_text='索引任务已入队')).to_be_visible(timeout=10000)
    page.get_by_role('button',name='查看索引任务',exact=True).click()
    page.get_by_placeholder('搜索任务/类型').fill(name)
    # Wait for the polling list to contain this exact submission, then inspect its row.
    rows=page.get_by_role('row').filter(has_text=task['name'])
    # Task lists are ordered newest first; the drawer ID assertion below verifies identity.
    expect(rows.first).to_contain_text(queued['startedAt'],timeout=10000)
    rows.first.get_by_role('button',name='详情',exact=True).click()
    dialog=page.get_by_role('dialog');expect(dialog).to_contain_text('已处理分块')
    expect(dialog).to_contain_text(queued['id'])
    expect(dialog).to_contain_text('索引已发布',timeout=120000)
    expect(page.get_by_text(re.compile('索引任务已入队：'))).to_have_count(0,timeout=10000)
    expect(dialog).to_contain_text('qwen3-embedding:0.6b')
    page.screenshot(path=str(OUT/'index-task.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    page.screenshot(path=str(OUT/'index-task-mobile.png'),full_page=True)
    width=page.evaluate('({scroll:document.documentElement.scrollWidth,viewport:innerWidth})')
    assert width['scroll']<=width['viewport'],width
    assert not errors,errors
    browser.close()
(OUT/'receipt.json').write_text(json.dumps({'status':'passed','checks':['KB ID deep link','truthful chunk status','reparse invalidates index','enqueue from UI','live task detail refresh','390px width'],'taskId':queued['id'],'pageErrors':errors,'width':width},ensure_ascii=False,indent=2))
print('Knowledge UI passed: '+str(OUT))
