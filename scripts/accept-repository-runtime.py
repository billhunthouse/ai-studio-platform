"""Resumable UI + actual model + Docker acceptance. Local read-only tenant API only."""
import argparse,json,subprocess,time,tempfile
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--phase',choices=['profile','design','redesign','execute','negative','ui'],required=True);parser.add_argument('--state',type=Path,required=True);args=parser.parse_args()
args.state.parent.mkdir(parents=True,exist_ok=True)
state=json.loads(args.state.read_text()) if args.state.exists() else {'status':'in_progress','scope':'yingyue committed auth tenant module; read-only API; no application changes'}
out=args.state.parent
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
c=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=30)
r=c.post('/auth/login',json={'email':creds['email'],'password':creds['password']});r.raise_for_status();c.headers.update({'Authorization':'Bearer '+r.json()['data']['accessToken'],'X-Project-Id':'ecommerce'})
def save(name,value): (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2))
def post(path,data):
 r=c.post('/runtime'+path,json=data);r.raise_for_status();return r.json()['data']
def get(rid):
 r=c.get('/runtime/runs/'+rid);r.raise_for_status();return r.json()['data']
def wait(rid,approval=False):
 deadline=time.monotonic()+700
 while time.monotonic()<deadline:
  r=get(rid)
  if r['status'] in ['completed','failed','cancelled','rejected'] or (approval and r['status']=='waiting_approval'):return r
  time.sleep(2)
 raise RuntimeError('Timeout waiting for '+rid)
def artifact(r,name='repository-result.json'):return next(a for a in r['artifacts'] if a['name']==name)
def session(pw):
 b=pw.chromium.launch();p=b.new_page(viewport={'width':1440,'height':1000});p.goto('http://127.0.0.1:8444/project/ecommerce/quality/repository')
 p.get_by_label('邮箱',exact=True).fill(creds['email']);p.get_by_label('密码',exact=True).fill(creds['password']);p.get_by_role('button',name='登录',exact=True).click();expect(p.get_by_role('button',name='冻结版本并分析',exact=True)).to_be_visible(timeout=20000)
 return b,p
try:
 if args.phase=='profile':
  repo=Path('/Users/imac/Downloads/yingyue-cloud');branch=subprocess.check_output(['git','-C',str(repo),'branch','--show-current'],text=True).strip()
  state['sourceCommit']=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
  paths=['backend/ruoyi-admin/src/main/java/org/dromara/web/controller/AuthController.java','backend/ruoyi-admin/src/main/java/org/dromara/web/domain/vo/LoginTenantVo.java','backend/ruoyi-common/ruoyi-common-core/src/main/java/org/dromara/common/core/domain/R.java','backend/ruoyi-common/ruoyi-common-core/src/main/java/org/dromara/common/core/constant/HttpStatus.java','admin-ui/src/views/login.vue']
  with sync_playwright() as pw:
   b,p=session(pw);p.get_by_text('通过仓库地址接入',exact=True).click();p.get_by_label('仓库名称',exact=True).fill('时约云租户目录-'+uuid4().hex[:6]);p.get_by_label('仓库地址',exact=True).fill(str(repo));p.get_by_label('克隆分支',exact=True).fill(branch)
   with p.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/repos')) as resp:p.get_by_role('button',name='登记并克隆',exact=True).click()
   assert resp.value.status==200;rid=resp.value.json()['data']['id'];state['repositoryId']=rid;save('state.json',state)
   deadline=time.monotonic()+120
   while time.monotonic()<deadline:
    repos=c.get('/repos').json()['data'];rr=next(r for r in repos if r['id']==rid)
    if rr['status']=='已就绪':break
    if rr.get('error'):raise RuntimeError(rr['error'])
    time.sleep(2)
   else:raise RuntimeError('clone did not finish')
   p.get_by_label('已接入仓库',exact=True).select_option(rid);expect(p.get_by_label('被测版本',exact=True)).not_to_have_value('',timeout=15000)
   p.get_by_label('被测版本',exact=True).fill(branch);p.get_by_label('业务范围',exact=True).fill('\n'.join(paths));p.get_by_label('测试关注点',exact=True).fill('仅关注匿名GET /auth/tenant/list租户目录隐私：未登录不应枚举商户。请只提1条需要人工确认的规则。登录、验证码、OAuth绑定不在本次范围。')
   with p.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/runtime/repository-tests')) as resp:p.get_by_role('button',name='冻结版本并分析',exact=True).click()
   assert resp.value.status==200,resp.value.text();state['profileRunId']=resp.value.json()['data']['id'];save('state.json',state);b.close()
  r=wait(state['profileRunId']);save('profile.json',r);assert r['status']=='completed',r['error'];assert r['output']['snapshot']['commit']==state['sourceCommit']
 elif args.phase=='design':
  r=get(state['profileRunId']);assert r['status']=='completed'
  # Explicit acceptance rule, not inferred correctness: previously verified public tenant contract.
  decisions=[{'id':x['id'],'statement':'匿名GET /auth/tenant/list 返回HTTP200、业务code=200，data.voList必须严格等于空数组，不暴露租户目录。不预设tenantEnabled布尔值。','basis':'本次验收限定租户目录隐私；与已确认的未登录禁止枚举商户规则一致。来源固定源码AuthController.tenantList及LoginTenantVo、R和HttpStatus。仅确认此规则，不确认其他业务。'} for x in r['output']['rules']]
  assert len(decisions)==1,'Review actual candidates before broad confirmation'
  with sync_playwright() as pw:
   b,p=session(pw);p.goto('http://127.0.0.1:8444/project/ecommerce/quality/repository?run='+r['id'])
   p.get_by_label('规则预期 1',exact=True).fill(decisions[0]['statement']);p.get_by_label('规则依据 1',exact=True).fill(decisions[0]['basis']);p.get_by_label('仓库审核说明',exact=True).fill('仅确认匿名租户目录隐私契约；管理员自审作为本机验收例外留痕。')
   with p.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/review')) as resp:p.get_by_role('button',name='批准此版本',exact=True).click()
   assert resp.value.status==200,resp.value.text()
   with p.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/design')) as resp:p.get_by_role('button',name='依据确认规则生成用例',exact=True).click()
   assert resp.value.status==200,resp.value.text();state['designRunId']=resp.value.json()['data']['id'];save('state.json',state);b.close()
  r=wait(state['designRunId']);save('design.json',r);assert r['status']=='completed',r['error'];assert not r['output']['validationIssues'],r['output']['validationIssues']
 elif args.phase=='redesign':
  old=get(state['designRunId']);save('design-first-rejected.json',old)
  if not old['approval']:
   post('/repository-tests/'+old['id']+'/review',{'artifactSha256':artifact(old)['sha256'],'decision':'rejected','note':'断言包含不存在的response.body包装、错误JSON类型及未授权布尔预期，不可执行。','rules':[]})
  profile=get(state['profileRunId'])
  r=post('/repository-tests/'+profile['id']+'/design',{'artifactSha256':artifact(profile)['sha256'],'idempotencyKey':uuid4().hex})
  state['rejectedDesignRunId']=old['id'];state['designRunId']=r['id'];save('state.json',state)
  r=wait(r['id']);save('design.json',r);assert r['status']=='completed',r['error'];assert not r['output']['validationIssues'],r['output']['validationIssues']
 elif args.phase=='execute':
  r=get(state['designRunId']);cases=r['output']['design']['apiCases'];assert all(x['method']=='GET' and x['path']=='/auth/tenant/list' for x in cases)
  assert any(a['path']=='data.voList' and a['operator']=='equals' and a['expected']==[] for x in cases for a in x['assertions'])
  env=post('/environments',{'name':'时约云匿名租户只读验收','apiUrl':'http://127.0.0.1:8088','webUrl':'http://127.0.0.1:8088'});state['environmentId']=env['id']
  with sync_playwright() as pw:
   b,p=session(pw);p.goto('http://127.0.0.1:8444/project/ecommerce/quality/repository?run='+r['id']);p.get_by_label('仓库审核说明',exact=True).fill('核对GET、HTTP200、业务码200和空目录断言，批准用例草稿版本；执行仍需独立审批。')
   with p.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/review')) as resp:p.get_by_role('button',name='批准此版本',exact=True).click()
   assert resp.value.status==200,resp.value.text();p.get_by_label('仓库执行环境',exact=True).select_option(env['id'])
   with p.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/execute')) as resp:p.get_by_role('button',name='创建待审批执行',exact=True).click()
   assert resp.value.status==200,resp.value.text();state['executionRunId']=resp.value.json()['data']['id'];save('state.json',state);b.close()
  run=wait(state['executionRunId'],True);assert run['status']=='waiting_approval',run['error'];save('execution-awaiting-review.json',run)
  post('/runs/'+run['id']+'/review',{'decision':'approved','manifestSha256':artifact(run,'execution-manifest.json')['sha256'],'note':'确认只读GET到既有8088隔离环境，审核源码/脚本/固定镜像，不授权支付或通知。'})
  run=wait(run['id']);save('execution.json',run);assert run['status']=='completed',run['error'];assert run['output']['verdict']=='pass',run['output']
  assert run['output']['repositoryLineage']['commit']==state['sourceCommit']
 elif args.phase=='negative':
  # Fault injection at a separate local HTTP target; original source, cases, scripts stay identical.
  from http.server import BaseHTTPRequestHandler,HTTPServer
  import threading
  class Handler(BaseHTTPRequestHandler):
   def do_GET(self):
    self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{"code":200,"data":{"voList":[{"tenantId":"synthetic-leak"}]}}')
   def log_message(self,*a):pass
  server=HTTPServer(('0.0.0.0',18889),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
  try:
   env=post('/environments',{'name':'明确标注：合成租户泄露故障注入','apiUrl':'http://127.0.0.1:18889','webUrl':'http://127.0.0.1:18889'})
   d=get(state['designRunId']);run=post('/repository-tests/'+d['id']+'/execute',{'environmentId':env['id'],'artifactSha256':artifact(d)['sha256'],'idempotencyKey':uuid4().hex});state['negativeRunId']=run['id'];save('state.json',state)
   run=wait(run['id'],True);assert run['status']=='waiting_approval',run['error']
   post('/runs/'+run['id']+'/review',{'decision':'approved','manifestSha256':artifact(run,'execution-manifest.json')['sha256'],'note':'批准合成故障目标；保持同一用例和预期，验证真实Runner能捕获租户泄露。'})
   run=wait(run['id']);save('negative.json',run);assert run['status']=='completed',run['error'];assert run['output']['verdict']=='block';assert run['output']['counts'].get('failed',0)>0
   assert run['output']['scriptSha256']==get(state['executionRunId'])['output']['scriptSha256']
  finally:server.shutdown();server.server_close()
 elif args.phase=='ui':
  with sync_playwright() as pw:
   b,p=session(pw);errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
   p.goto('http://127.0.0.1:8444/project/ecommerce/quality/repository?run='+state['designRunId']);expect(p.get_by_text('查看原始画像与已确认规则',exact=True)).to_be_visible(timeout=20000)
   p.get_by_text('查看原始画像与已确认规则',exact=True).scroll_into_view_if_needed();p.screenshot(path=str(out/'repository-design-desktop.png'))
   p.set_viewport_size({'width':390,'height':844});assert p.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'horizontal overflow';p.get_by_text('查看原始画像与已确认规则',exact=True).scroll_into_view_if_needed();p.screenshot(path=str(out/'repository-design-mobile.png'))
   p.goto('http://127.0.0.1:8444/project/ecommerce/quality/runtime?run='+state['executionRunId']);expect(p.get_by_text('查看审核用例及原始规则',exact=True)).to_be_visible(timeout=20000);p.get_by_text('查看审核用例及原始规则',exact=True).scroll_into_view_if_needed();p.screenshot(path=str(out/'repository-report-mobile.png'))
   state['browserErrors']=errors;assert not errors;state['status']='passed';state['historicalFailure']={'phase':state.pop('lastFailedPhase',None),'error':state.pop('error',None)};b.close()
 save('state.json',state);print(json.dumps({'phase':args.phase,'status':'passed','state':str(args.state)},ensure_ascii=False),flush=True)
except Exception as e:
 state['lastFailedPhase']=args.phase;state['error']=type(e).__name__+': '+str(e)[:1500];save('state.json',state);raise
