"""Live acceptance against the isolated platform and local shang-pivot; no mocks.
Run with backend/.venv/bin/python scripts/accept-runtime-commerce.py.
Only read-only target API cases are approved by this experiment.
"""
from __future__ import annotations
import argparse,hashlib,json,time
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
import httpx

ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance'
OUT=ROOT/'docs/agent-platform/evidence'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--model', action='store_true', help='Run real local model analysis and case design')
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    # Every experiment has its own evidence directory; never overwrite older trials.
    global_out = OUT
    trial = global_out / ('trial-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid4().hex[:6])
    trial.mkdir()
    creds=json.loads((STATE/'platform/credentials.json').read_text())
    client=httpx.Client(base_url='http://127.0.0.1:8001/api/v1',timeout=30)
    def call(method,path,body=None):
        response=client.request(method,path,json=body)
        response.raise_for_status()
        return response.json()['data']
    token=call('POST','/auth/login',{'email':creds['email'],'password':creds['password']})['accessToken']
    client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
    environments=call('GET','/runtime/environments')
    env=next((e for e in environments if e['name']=='shang-pivot 本地只读验收'),None)
    if not env: env=call('POST','/runtime/environments',{'name':'shang-pivot 本地只读验收',
        'apiUrl':'http://127.0.0.1:8086','webUrl':'http://127.0.0.1:5274'})
    base={'environmentId':env['id'],'mode':'rules','capabilities':['api'],'allowWrites':False,
          'requirement':'商品列表业务码为0；未登录查询订单必须被拒绝。本次只读检查，不操作支付或用户数据。',
          'apiCases':[
            {'id':'products','title':'商品列表业务成功','path':'/api/products','assertions':[{'path':'code','expected':0}]},
            {'id':'orders_unauthenticated','title':'未登录拒绝订单查询','path':'/api/orders','status':401,
             'assertions':[{'path':'code','expected':40100}]}]}
    receipt={'experiment':'commerce-read-only-v1','startedAt':datetime.now(timezone.utc).isoformat(),'checks':[]}
    # Persist each result so a later failure cannot erase earlier evidence.
    def save(): (trial/('model-acceptance.json' if args.model else 'live-acceptance.json')).write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
    def wait(run_id,statuses):
        deadline=time.monotonic()+240
        while time.monotonic()<deadline:
            run=call('GET','/runtime/runs/'+run_id)
            if run['status'] in statuses or run['status'] in {'completed','failed','rejected','cancelled'}: return run
            time.sleep(1)
        raise TimeoutError('Acceptance wait exceeded 240s: '+run_id)
    def execute(name,request,expected):
        key=uuid4().hex
        run=call('POST','/runtime/runs',{'idempotencyKey':key,'request':request})
        repeat=call('POST','/runtime/runs',{'idempotencyKey':key,'request':request})
        assert repeat['id']==run['id'],'idempotency violated'
        print(name,run['id'],'submitted',flush=True)
        run=wait(run['id'],{'waiting_approval'})
        assert run['status']=='waiting_approval',run.get('error') or run
        script=next(a for a in run['artifacts'] if a['name']=='test_generated.py')
        # Reviewer verifies exact target contract and read-only generated source before approval.
        assert 'test_api' in script['content']['source']
        assert '"method": "POST"' not in script['content']['source']
        assert script['provenance']['scriptSha256']==hashlib.sha256(script['content']['source'].encode()).hexdigest()
        call('POST','/runtime/runs/'+run['id']+'/review',{'manifestSha256':next(a['sha256'] for a in run['artifacts'] if a['name']=='execution-manifest.json'),'decision':'approved','note':'本地验收：核对GET用例、指定商城和冻结脚本哈希；管理员自审留痕'})
        run=wait(run['id'],{'completed'})
        (trial/(name+'.json')).write_text(json.dumps(run,ensure_ascii=False,indent=2))
        receipt['checks'].append({'name':name,'runId':run['id'],'status':run['status'],'expectedVerdict':expected,
                                 'actualVerdict':run['output'].get('verdict'),'error':run['error']})
        save()
        assert run['status']=='completed',run['error']
        assert run['output']['verdict']==expected,run['output']
        if args.model: assert len(run['output']['modelCalls']) == 2
        evidence_dir=trial/run['id']; evidence_dir.mkdir(exist_ok=True)
        for artifact in run['artifacts']:
            if artifact['download']:
                response=client.get('/runtime/artifacts/'+artifact['id']+'/download');response.raise_for_status()
                assert hashlib.sha256(response.content).hexdigest()==artifact['sha256']
                (evidence_dir/Path(artifact['name']).name).write_bytes(response.content)
        assert any(a['name']=='junit.xml' for a in run['artifacts'])
        report=call('POST','/runtime/runs/'+run['id']+'/quality-report')
        (trial/(name+'-quality-registration.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(name,'verified',expected,flush=True)
    if args.model:
        base['mode']='model';base['apiCases']=[]
        base['requirement']='只测试商品列表。GET /api/products 应返回 HTTP 200，JSON 根字段 code 等于数字 0。设计一条只读API用例。不要测试其他接口。'
        execute('commerce-model',base,'pass')
    else:
        execute('commerce-pass',base,'pass')
        negative=json.loads(json.dumps(base));negative['apiCases'][0]['assertions'][0]['expected']=-999
        execute('commerce-intentional-failure',negative,'block')
        extended=json.loads(json.dumps(base));extended['capabilities']=['api','performance','security']
        extended['maxP95Ms']=1500;extended['performanceRequests']=10
        execute('commerce-tools',extended,'pass')
    receipt['finishedAt']=datetime.now(timezone.utc).isoformat();save()
    print('Live acceptance completed; evidence saved at', trial, flush=True)

if __name__=='__main__': main()
