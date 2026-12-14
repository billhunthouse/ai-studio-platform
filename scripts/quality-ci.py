"""Machine contract: 0 verified pass, 1 quality block, 2 failure/invalid evidence, 3 pending.
Credentials come only from QUALITY_API_TOKEN; this CLI never grants execution approval.
"""
from __future__ import annotations
import argparse,hashlib,json,os,sys,time
from collections import Counter
from pathlib import Path
import httpx

TERMINAL={'completed','failed','cancelled','rejected'}

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def classify(run):
    if not isinstance(run,dict):return 2,'运行响应不是对象'
    status=run.get('status')
    if status in {'queued','running','waiting_approval'}:return 3,'任务尚未产生终态质量结论'
    if status!='completed':return 2,'运行失败、取消、驳回或状态无效'
    report=run.get('output',{})
    if not isinstance(report,dict):return 2,'质量报告格式无效'
    if report.get('verdict')=='block':return 1,'质量门禁阻断'
    if report.get('verdict')!='pass':return 2,'缺少有效质量结论'
    evaluation=report.get('evaluation')
    if not isinstance(evaluation,dict):return 2,'缺少计划评价契约'
    expected=evaluation.get('expected',[]);results=report.get('results',[])
    if not isinstance(expected,list) or not isinstance(results,list) or any(not isinstance(r,dict) or not isinstance(r.get('kind'),str) or not isinstance(r.get('id'),str) for r in [*expected,*results]):
        return 2,'计划或结果格式无效'
    if not expected or report.get('planned')!=len(expected) or report.get('executed')!=len(expected):
        return 2,'计划分母或执行数量不一致'
    identities=[(r.get('kind'),r.get('id')) for r in expected]
    if len(set(identities))!=len(identities) or Counter(identities)!=Counter((r.get('kind'),r.get('id')) for r in results):
        return 2,'结果缺失、重复或包含未知用例'
    if any(r.get('outcome')!='passed' for r in results) or report.get('integrityIssues')!=[] or report.get('source')!='platform-executor':
        return 2,'未通过的结果或不可信证据来源'
    approval=run.get('approval',{});artifacts=run.get('artifacts',[])
    if not isinstance(approval,dict) or not isinstance(artifacts,list):return 2,'审批或制品格式无效'
    manifest=next((a for a in artifacts if isinstance(a,dict) and a.get('name')=='execution-manifest.json'),None)
    if approval.get('decision')!='approved' or not manifest:return 2,'缺少审批或冻结清单'
    if not isinstance(manifest.get('content'),dict):return 2,'执行清单内容无效'
    sha=manifest.get('sha256')
    if not sha or sha!=digest(manifest['content']) or sha!=approval.get('manifestSha256') or sha!=report.get('manifestSha256'):
        return 2,'执行清单哈希不一致'
    if manifest['content'].get('graphVersion')!=run.get('graphVersion'):
        return 2,'执行版本与审批清单不一致'
    return 0,'真实执行质量通过'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['submit','inspect'])
    parser.add_argument('--api',default=os.environ.get('QUALITY_API_URL','http://127.0.0.1:8001/api/v1'))
    parser.add_argument('--project',default=os.environ.get('QUALITY_PROJECT_ID'))
    parser.add_argument('--request',type=Path)
    parser.add_argument('--idempotency-key')
    parser.add_argument('--run-id')
    parser.add_argument('--wait-seconds',type=int,default=0)
    parser.add_argument('--wait-for-review',action='store_true')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    receipt={'contractVersion':'quality-ci-v1','action':args.action,'exitCode':2}
    try:
        token=os.environ.get('QUALITY_API_TOKEN')
        if not token or not args.project:raise ValueError('需要QUALITY_API_TOKEN和项目ID')
        if not 0<=args.wait_seconds<=3600:raise ValueError('等待时间必须在0到3600秒之间')
        with httpx.Client(base_url=args.api.rstrip('/'),trust_env=False,timeout=30,
                          headers={'Authorization':'Bearer '+token,'X-Project-Id':args.project}) as client:
            def call(method,path,body=None):
                response=client.request(method,path,json=body)
                if response.is_error:raise ValueError(f'平台API拒绝请求：HTTP {response.status_code}')
                payload=response.json()
                if not isinstance(payload,dict) or not isinstance(payload.get('data'),dict):raise ValueError('平台返回了无效的运行响应')
                return payload['data']
            if args.action=='submit':
                if not args.request or not args.idempotency_key:raise ValueError('提交需要请求文件和稳定的幂等键')
                body=json.loads(args.request.read_text())
                run=call('POST','/runtime/runs',{'idempotencyKey':args.idempotency_key,'request':body})
                run_id=run['id']
            else:
                if not args.run_id:raise ValueError('检查需要--run-id')
                run_id=args.run_id
            receipt['runId']=run_id;deadline=time.monotonic()+args.wait_seconds
            while True:
                run=call('GET','/runtime/runs/'+run_id)
                if run.get('status') in TERMINAL or run.get('status')=='waiting_approval' and not args.wait_for_review:break
                if time.monotonic()>=deadline:break
                time.sleep(min(1,max(0,deadline-time.monotonic())))
            code,reason=classify(run)
            receipt.update(exitCode=code,reason=reason,status=run.get('status'),verdict=run.get('output',{}).get('verdict'),
                           manifestSha256=run.get('approval',{}).get('manifestSha256'),snapshotSha256=digest(run))
    except (ValueError,KeyError,TypeError,OSError,httpx.HTTPError) as exc:
        receipt.update(exitCode=2,reason=str(exc)[:300] if not isinstance(exc,httpx.HTTPError) else '平台连接或读取失败')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(receipt,ensure_ascii=False,indent=2));args.output.chmod(0o600)
    print(json.dumps(receipt,ensure_ascii=False))
    return receipt['exitCode']

if __name__=='__main__':sys.exit(main())
