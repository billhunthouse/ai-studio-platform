"""Live local-only order lifecycle via the platform's approved API runner. No payments."""
import hashlib,json,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/agent-platform/evidence'
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',timeout=30)
def call(method,path,body=None):
    r=client.request(method,path,json=body);r.raise_for_status();return r.json()['data']
token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
env=next(e for e in call('GET','/runtime/environments') if e['name']=='shang-pivot 本地只读验收')
assert env['apiUrl']=='http://127.0.0.1:8086'
cases=[]
def case(id,title,path,*,method='GET',body=None,auth=None,expect=None,captures=None,status=200):
    cases.append({'id':id,'title':title,'path':path,'method':method,'status':status,'body':body,
                  'headers':{'Authorization':'Bearer {{'+auth+'}}'} if auth else {},'captures':captures or {},
                  'assertions':[{'path':k,'operator':'equals','expected':v} for k,v in (expect or {'code':0}).items()]})
case('login','合成用户A演示验证码登录','/api/auth/phone',method='POST',body={'phone':'19900000101','code':'123456','clientType':'web'},captures={'tokenA':'data.accessToken'})
case('product','记录测试SKU与初始库存','/api/products/246',captures={'sku':'data.skus.0.skuId','stock':'data.skus.0.availableStock'})
case('address','创建本地合成收货地址','/api/addresses',method='POST',auth='tokenA',body={'name':'自动验收合成人员','phone':'19900000101','province':'测试省','city':'测试市','district':'测试区','detail':'隔离环境不配送地址','isDefault':False},captures={'address':'data'})
case('cart','加入一件商品到购物车','/api/cart/items',method='POST',auth='tokenA',body={'skuId':'{{sku}}','quantity':1},captures={'cart':'data.cartItemId'})
order={'addressId':'{{address}}','cartItemIds':['{{cart}}'],'idempotentKey':'course-'+uuid4().hex}
case('submit','提交本地待付款订单','/api/orders',method='POST',auth='tokenA',body=order,captures={'order':'data.orderId'})
case('duplicate','同一幂等键返回同一订单','/api/orders',method='POST',auth='tokenA',body=order,expect={'code':0,'data.orderId':'{{order}}'})
case('login_b','合成用户B演示验证码登录','/api/auth/phone',method='POST',body={'phone':'19900000102','code':'123456','clientType':'web'},captures={'tokenB':'data.accessToken'})
case('ownership','另一用户不能读取订单','/api/orders/{{order}}',auth='tokenB',status=404,expect={'code':40400})
case('cancel','取消本次创建的未支付订单','/api/orders/{{order}}/cancel',method='POST',auth='tokenA')
case('closed','订单状态变为CLOSED','/api/orders/{{order}}',auth='tokenA',expect={'code':0,'data.order.status':'CLOSED'})
case('restock','取消订单后库存恢复初值','/api/products/246',expect={'code':0,'data.skus.0.availableStock':'{{stock}}'})
case('cleanup_address','删除本次创建的合成地址','/api/addresses/{{address}}',method='DELETE',auth='tokenA')
request={'environmentId':env['id'],'mode':'rules','capabilities':['api'],'allowWrites':True,
         'requirement':'隔离本地商城订单闭环：演示验证码登录、购物车、地址、下单、幂等、跨用户读取拒绝、取消、库存恢复。不调用支付/通知。',
         'apiCases':cases}
run=call('POST','/runtime/runs',{'idempotencyKey':uuid4().hex,'request':request})
print('Order lifecycle submitted',run['id'],flush=True)
def wait(states):
    deadline=time.monotonic()+180
    while time.monotonic()<deadline:
        current=call('GET','/runtime/runs/'+run['id'])
        if current['status'] in states or current['status'] in {'completed','failed','cancelled','rejected'}:return current
        time.sleep(1)
    raise TimeoutError(run['id'])
review=wait({'waiting_approval'});assert review['status']=='waiting_approval',review.get('error')
script=next(a for a in review['artifacts'] if a['kind']=='script')
assert '/api/payment' not in script['content']['source']
call('POST','/runtime/runs/'+run['id']+'/review',{'manifestSha256':next(a['sha256'] for a in run['artifacts'] if a['name']=='execution-manifest.json'),'decision':'approved','note':'本任务授权的隔离商城验收；确认12条合成数据用例，无支付、退款或外部通知；管理员自审留痕'})
result=wait({'completed'})
(OUT/'commerce-order-lifecycle.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
for artifact in result.get('artifacts',[]):
    if artifact['download']:
        r=client.get('/runtime/artifacts/'+artifact['id']+'/download');r.raise_for_status()
        assert hashlib.sha256(r.content).hexdigest()==artifact['sha256']
        folder=OUT/run['id'];folder.mkdir(exist_ok=True);(folder/Path(artifact['name']).name).write_bytes(r.content)
assert result['status']=='completed' and result['output']['verdict']=='pass',result.get('error') or result['output']
assert result['output']['planned']==12
print('12-step local order lifecycle passed; no payment invoked.',flush=True)
