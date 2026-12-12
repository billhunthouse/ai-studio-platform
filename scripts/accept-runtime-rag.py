"""Live retrieval experiment with explicit expected sources. Uses local services only."""
import json,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/agent-platform/evidence'/('rag-trial-'+uuid4().hex[:12]);OUT.mkdir(parents=True)
creds=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',timeout=180)
def call(method,path,**kw):
    response=client.request(method,path,**kw);response.raise_for_status();return response.json()['data']
token=call('POST','/auth/login',json={'email':creds['email'],'password':creds['password']})['accessToken']
client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
kb=call('POST','/knowledge',json={'name':'检索实验-'+uuid4().hex[:6],'description':'课程合成规则样本，不代表商城源码事实'})
samples=[('取消规则.md','未发货的订单取消后，已预占的商品库存应释放，恢复可售数量。','取消未发货订单如何处理库存'),
         ('物流规则.md','已发货订单不能直接取消；需要发起售后申请，商家确认收货后退款。','已经发货是否允许直接取消'),
         ('登录规则.md','登录状态失效时，用户查询订单将收到HTTP401，需要重新登录取得令牌。','未登录查询订单会怎样')]
docs=[]
for filename,content,query in samples:
    doc=call('POST','/knowledge/docs',data={'kbId':kb['id']},files={'file':(filename,content.encode(),'text/markdown')})
    docs.append(doc)
print('Uploaded synthetic golden corpus',flush=True)
def wait_index(task):
    observations=[]
    deadline=time.monotonic()+240
    while time.monotonic()<deadline:
        task=call('GET','/tasks/'+task['id'])
        observations.append({'status':task['runtime']['status'],'processed':task['runtime']['processed']})
        if task['runtime']['status'] in {'completed','failed','cancelled'}:
            (OUT/(task['id']+'.json')).write_text(json.dumps({'task':task,'observations':observations},ensure_ascii=False,indent=2))
            assert task['runtime']['status']=='completed',task
            return task
        time.sleep(1)
    raise TimeoutError('Index job did not finish within 240 seconds')
indexed=wait_index(call('POST','/knowledge/'+kb['id']+'/index'))
receipt={'datasetVersion':'commerce-rules-synthetic-v1','kbId':kb['id'],'index':indexed,'samples':[],'scope':'3条合成规则的检索冒烟实验；非生产准确率'}
for (filename,content,query),doc in zip(samples,docs):
    started=time.perf_counter();hits=call('POST','/knowledge/recall',json={'kbId':kb['id'],'query':query,'mode':'hybrid','topK':3,'rerank':False})
    rank=next((i for i,h in enumerate(hits,1) if h['docId']==doc['id']),None)
    receipt['samples'].append({'query':query,'expectedDocId':doc['id'],'rank':rank,'durationMs':round((time.perf_counter()-started)*1000),
                               'hits':[{'docId':h['docId'],'id':h['id'],'scoreType':h['scoreType'],'sourceSha256':h['sourceSha256']} for h in hits]})
    assert rank is not None,receipt['samples'][-1]
# The same KB identifier in another project must never retrieve its sources.
projects=call('GET','/projects');other=next(p['id'] for p in projects if p['id']!='ecommerce')
client.headers['X-Project-Id']=other
foreign=client.post('/knowledge/recall',json={'kbId':kb['id'],'query':'订单取消','mode':'hybrid','topK':3})
assert foreign.status_code==404,foreign.text
client.headers['X-Project-Id']='ecommerce'
# Explicit deletion of the synthetic experiment document only; stale vectors must be excluded.
call('DELETE','/knowledge/docs/'+docs[0]['id'])
stale=client.post('/knowledge/recall',json={'kbId':kb['id'],'query':'订单取消','mode':'hybrid','topK':3})
assert stale.status_code==409,stale.text
reindexed=wait_index(call('POST','/knowledge/'+kb['id']+'/index'))
assert reindexed['id']!=indexed['id']
receipt['reindex']=reindexed
after=call('POST','/knowledge/recall',json={'kbId':kb['id'],'query':samples[0][2],'mode':'hybrid','topK':3})
assert all(h['docId']!=docs[0]['id'] for h in after)
receipt.update(crossProjectIsolation='passed',deletedSourceExcluded='passed',recallAt3=sum(s['rank'] is not None for s in receipt['samples'])/len(samples),
               mrrAt3=sum(1/s['rank'] if s['rank'] else 0 for s in receipt['samples'])/len(samples))
(OUT/'rag-acceptance.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
print('Live retrieval evaluation passed: '+str(OUT),flush=True)
