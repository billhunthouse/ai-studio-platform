"""Run the CI CLI as a subprocess against actual pass, block, pending and missing-token cases."""
import json,os,subprocess,sys,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/agent-platform/evidence'/('ci-contract-'+uuid4().hex[:12]);OUT.mkdir()
credentials=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
with httpx.Client(base_url='http://127.0.0.1:8001/api/v1',trust_env=False,timeout=20) as client:
    r=client.post('/auth/login',json={'email':credentials['email'],'password':credentials['password']});r.raise_for_status()
    token=r.json()['data']['accessToken'];client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':'ecommerce'})
    origin=ROOT/'docs/agent-platform/evidence/trial-20261206T064932-d9566f'
    cases=[('pass',json.loads((origin/'commerce-pass.json').read_text())['id'],0),
           ('block',json.loads((origin/'commerce-intentional-failure.json').read_text())['id'],1)]
    environments=client.get('/runtime/environments').json()['data']
    request={'environmentId':environments[0]['id'],'requirement':'CI机器契约待审批状态实验，不自动执行。','mode':'rules','capabilities':['api'],
             'apiCases':[{'id':'products','title':'只读商品','path':'/api/products','assertions':[{'path':'code','expected':0}]}]}
    response=client.post('/runtime/runs',json={'idempotencyKey':uuid4().hex,'request':request});response.raise_for_status()
    pending=response.json()['data']['id'];cases.append(('pending',pending,3))
    receipt={'checks':[],'scope':'Real local CLI subprocess and platform API, not a remote hosted CI deployment'}
    try:
        for name,run_id,expected in cases:
            env={**os.environ,'QUALITY_API_TOKEN':token,'QUALITY_PROJECT_ID':'ecommerce'}
            command=[sys.executable,str(ROOT/'scripts/quality-ci.py'),'inspect','--run-id',run_id,'--output',str(OUT/(name+'.json'))]
            result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=40)
            assert result.returncode==expected,(name,result.returncode,result.stdout,result.stderr)
            assert token not in result.stdout and token not in result.stderr
            receipt['checks'].append({'name':name,'runId':run_id,'expectedExit':expected,'actualExit':result.returncode})
        env={**os.environ,'QUALITY_PROJECT_ID':'ecommerce'};env.pop('QUALITY_API_TOKEN',None)
        result=subprocess.run([sys.executable,str(ROOT/'scripts/quality-ci.py'),'inspect','--run-id',pending,'--output',str(OUT/'missing-token.json')],env=env,capture_output=True,text=True,timeout=40)
        assert result.returncode==2
        receipt['checks'].append({'name':'missing-token','expectedExit':2,'actualExit':2})
        receipt['status']='passed'
        (OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
        print('Real CI contract passed: '+str(OUT))
    finally:
        current=client.get('/runtime/runs/'+pending).json()['data']
        if current['status'] not in {'completed','failed','cancelled','rejected'}:
            response=client.post('/runtime/runs/'+pending+'/cancel');response.raise_for_status()
