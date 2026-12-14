"""Browser acceptance for the local platform; credentials remain in private state."""
import json,re
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/agent-platform/images';OUT.mkdir(parents=True,exist_ok=True)
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
run=json.loads((ROOT/'docs/agent-platform/evidence/commerce-pass.json').read_text())
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1100})
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime')
    page.get_by_label('邮箱',exact=True).fill(creds['email'])
    page.get_by_label('密码',exact=True).fill(creds['password'])
    page.get_by_role('button',name='登录',exact=True).click()
    expect(page.get_by_text('快速添加只读 API 检查',exact=True)).to_be_visible(timeout=20000)
    page.get_by_role('button',name='载入商城只读验收示例',exact=True).click()
    expect(page.get_by_role('status').filter(has_text='已载入')).to_be_visible()
    expect(page.get_by_label(re.compile('^需求与验收标准'))).to_have_value(re.compile(r'GET /api/products'))
    page.screenshot(path=str(OUT/'01-runtime-start.png'),full_page=True)
    page.get_by_label(re.compile('^预期值（JSON）')).fill('未加引号')
    page.get_by_role('button',name='添加到用例列表',exact=True).click()
    expect(page.get_by_role('alert')).to_be_visible()
    page.get_by_label(re.compile('^预期值（JSON）')).fill('0')
    page.get_by_role('button',name='添加到用例列表',exact=True).click()
    expect(page.get_by_role('status').filter(has_text='已添加用例')).to_be_visible()
    page.goto('http://127.0.0.1:8444/project/ecommerce/tasks')
    link=page.get_by_role('link',name='运行、审批与证据').first
    expect(link).to_be_visible(timeout=10000)
    link.click()
    expect(page.get_by_text('运行详情与证据',exact=True)).to_be_visible(timeout=10000)
    page.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime?run='+run['id'])
    expect(page.get_by_text('运行详情与证据',exact=True)).to_be_visible(timeout=10000)
    page.get_by_text('运行详情与证据',exact=True).scroll_into_view_if_needed()
    page.screenshot(path=str(OUT/'02-runtime-evidence.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_role('button',name='导航',exact=True).click()
    expect(page.locator('#project-navigation')).to_be_visible()
    page.get_by_role('button',name='收起导航',exact=True).click()
    expect(page.locator('#project-navigation')).to_be_hidden()
    page.screenshot(path=str(OUT/'03-runtime-mobile.png'),full_page=True)
    width=page.evaluate('({scroll:document.documentElement.scrollWidth,viewport:innerWidth})')
    assert width['scroll']<=width['viewport'],width
    assert not errors,errors
    browser.close()
(ROOT/'docs/agent-platform/evidence/ui-acceptance.json').write_text(json.dumps({
    'browser':'chromium','checks':['UI登录','示例加载','错误JSON提示','表单添加用例','任务中心真实运行跳转','运行详情深链接','390px无横向溢出'],
    'pageErrors':errors,'width':width,'status':'passed'},ensure_ascii=False,indent=2))
print('UI acceptance passed; screenshots saved')
