"""Audit persisted execution order and tool evidence; quality failures can have valid trajectories."""
from collections import Counter
import json
from ..runtime.service import digest

VERSION='execution-trajectory-v1'


def evaluate(run, file_checks, raw_evidence):
    checks=[]
    def check(name,passed):checks.append({'name':name,'passed':bool(passed)})
    steps=run.get('steps',[]);events=run.get('events',[]);artifacts=run.get('artifacts',[])
    by_step={s['name']:s for s in steps};by_art={a['name']:a for a in artifacts}
    def output(name):return by_step.get(name,{}).get('output',{})
    review=output('review').get('review',{});full=review.get('status')=='pass'
    sequence=['intake','requirement','plan','design','review']
    if full:sequence+=['script','execute','tools','diagnose']
    sequence+=['report','feedback']
    check('运行完成并具有设计评审',run.get('status')=='completed' and review.get('status') in {'pass','block'})
    check('节点集合完整且无重复',Counter(s['name'] for s in steps)==Counter(sequence))
    check('节点均完成且版本属于本运行',all(s.get('status')=='completed' and s.get('version')==run['graphVersion'] for s in steps))
    starts=[e.get('detail',{}).get('node') for e in events if e['kind']=='node_started']
    ends=[e.get('detail',{}).get('node') for e in events if e['kind']=='node_completed']
    check('节点开始和完成顺序符合固定Graph',starts==sequence and ends==sequence)
    positions={}
    for i,e in enumerate(events):positions.setdefault((e['kind'],e.get('detail',{}).get('node')),[]).append(i)
    ordered=all(len(positions.get(('node_started',n),[]))==1 and len(positions.get(('node_completed',n),[]))==1
                and positions[('node_started',n)][0]<positions[('node_completed',n)][0] for n in sequence)
    if ordered:
        ordered=all(positions[('node_completed',a)][0]<positions[('node_started',b)][0] for a,b in zip(sequence,sequence[1:]))
    check('节点无提前完成或交叉执行',ordered)
    check('所有证据内容及二进制哈希有效',bool(artifacts) and all(file_checks.get(a['id']) is True for a in artifacts))
    report=run.get('output',{})
    check('运行报告与报告节点/制品一致',output('report').get('report')==report and by_art.get('quality-report.json',{}).get('content')==report)
    caps=output('plan').get('plan',{}).get('capabilities',[])
    if full:
        approval=run.get('approval',{});manifest=by_art.get('execution-manifest.json',{});content=manifest.get('content',{})
        check('审批绑定执行清单/目标/Graph',approval.get('decision')=='approved' and bool(manifest)
            and manifest.get('sha256')==digest(content)==approval.get('manifestSha256')==report.get('manifestSha256')
            and content.get('environment')==run.get('environment') and content.get('graphVersion')==run.get('graphVersion'))
        approved=[i for i,e in enumerate(events) if e['kind']=='reviewed' and e.get('detail')==approval]
        script_end=positions.get(('node_completed','script'),[]);execute_start=positions.get(('node_started','execute'),[])
        check('冻结脚本后审批且审批后才执行',len(approved)==len(script_end)==len(execute_start)==1 and script_end[0]<approved[0]<execute_start[0])
        scripts={a['name']:digest(a['content'].get('source','').encode()) for a in artifacts if a['kind']=='script'}
        check('全部执行脚本与清单一致',bool(scripts) and scripts==content.get('scripts'))
        execution=output('execute').get('execution',{});tools=output('tools').get('toolResults',[])
        check('实际工具结果完整进入报告',report.get('results')==[*execution.get('results',[]),*tools])
        expected_tools=[c for c in ('performance','security','visual') if c in caps]
        check('专项工具调用集合与计划一致',Counter((t.get('kind'),t.get('id')) for t in tools)==Counter((c,c) for c in expected_tools))
        if any(c in caps for c in ('api','web','visual')):
            evidence=by_art.get('execution.json',{});executor=execution.get('executor',{});frozen=content.get('executors',{}).get('pytest',{})
            check('pytest来自真实执行器且镜像匹配审批',evidence.get('content')==execution and evidence.get('provenance',{}).get('origin')=='platform-executor'
                and executor.get('kind')=='docker-pytest' and bool(frozen) and all(executor.get(k)==frozen.get(k) for k in ('imageId','proxyImageId')))
            check('pytest原始结果与JUnit存在',all(n in by_art and by_art[n].get('download') for n in ('results.jsonl','junit.xml','.exit-code')))
            try:
                raw_results=[json.loads(line) for line in raw_evidence['results.jsonl'].splitlines() if line.strip()]
                exit_code=int(raw_evidence['.exit-code'].strip())
                same=raw_results==execution.get('results') and exit_code==execution.get('exitCode')
            except (KeyError,ValueError,TypeError):same=False
            check('原始JSONL及退出码与执行结果一致',same)
        if 'performance' in caps:
            tool=next((t for t in tools if t.get('kind')=='performance'),{});executor=tool.get('executor',{});frozen=content.get('executors',{}).get('k6',{})
            check('k6实际镜像匹配且原始指标存在',executor.get('kind')=='docker-k6' and bool(frozen)
                and all(executor.get(k)==frozen.get(k) for k in ('imageId','proxyImageId'))
                and by_art.get('performance/k6.json',{}).get('download') is True)
        if 'security' in caps:check('安全工具保留真实扫描报告',by_art.get('security-report.json',{}).get('provenance',{}).get('origin')=='platform-scanner')
        if 'visual' in caps:check('视觉工具保留比较结果',by_art.get('visual-report.json',{}).get('kind')=='visual')
    else:
        check('评审阻断后无脚本执行',not any(a['kind'] in {'execution','executor-evidence','performance-evidence'} for a in artifacts)
              and not run.get('approval') and report.get('verdict')=='block')
    return {'version':VERSION,'runId':run['id'],'verdict':'pass' if all(c['passed'] for c in checks) else 'block',
            'qualityVerdict':report.get('verdict'),'checks':checks,'expectedNodes':sequence,
            'scope':'数据库持久轨迹与当前证据文件一致性；不代表目标业务质量通过、未知调用不存在或生产安全认证'}
