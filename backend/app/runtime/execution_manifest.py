"""Freeze every executable input before human approval; no Docker access in Web handlers."""
import importlib.metadata
import json
from . import service


def performance_source(state):
    request=state['request']
    case=next(c for c in state['design']['apiCases'] if c['method']=='GET')
    source="import http from 'k6/http';\nimport {check} from 'k6';\n"
    source+='export const options = '+json.dumps({'vus':1,'iterations':request['performanceRequests'],
        'thresholds':{'http_req_duration':[f"p(95)<={request['maxP95Ms']}"],
                      'http_req_failed':[f"rate<={request['maxErrorRate']}"],'checks':['rate==1']}})+';\n'
    source+=f"export default function() {{ const r=http.get(__ENV.API_TARGET+{json.dumps(case['path'])}); check(r, {{'HTTP status': r=>r.status==={case['status']} }}); }}\n"
    return source


def build(state, source):
    from .sandbox import freeze_executor, policy
    caps=state['plan']['capabilities'];scripts={'test_generated.py':service.digest(source.encode())};executors={};tools={}
    if any(c in caps for c in ('api','web','visual')):
        executors['pytest']=freeze_executor(needs_browser=any(c in caps for c in ('web','visual')))
    performance=performance_source(state) if 'performance' in caps else None
    if performance is not None:
        scripts['performance.js']=service.digest(performance.encode())
        executors['k6']=freeze_executor(kind='k6')
    for capability,package in [('security','bandit'),('visual','Pillow')]:
        if capability in caps:tools[package]=importlib.metadata.version(package)
    manifest={'schemaVersion':1,'graphVersion':service.graph_version(),'environment':state['environment'],
              'capabilities':caps,'allowWrites':state['request']['allowWrites'],'scripts':scripts,
              'executors':executors,'tools':tools,'policy':policy()}
    if state['request'].get('repositoryExecution'):
        manifest['repositoryDesignSha256']=service.digest(state['request']['repositoryExecution'])
    return manifest,performance


def verify(state):
    if state['request'].get('repositoryExecution'):
        from .repository_testing import execution_origin
        execution_origin(state)
    from .sandbox import policy
    manifest=state['executionManifest']
    if state['request'].get('repositoryExecution') and manifest.get('repositoryDesignSha256')!=service.digest(state['request']['repositoryExecution']):
        raise RuntimeError('仓库设计来源与审批清单不一致')
    if service.digest(manifest)!=state['manifestHash'] or state['approval'].get('manifestSha256')!=state['manifestHash']:
        raise RuntimeError('执行清单与已审批哈希不匹配')
    if manifest['graphVersion']!=service.graph_version() or manifest['environment']!=state['environment'] or manifest['policy']!=policy():
        raise RuntimeError('Graph、目标环境或执行策略在审批后变化，请创建新运行')
    sources={'test_generated.py':state['script']}
    if state.get('performanceScript') is not None:sources['performance.js']=state['performanceScript']
    if {name:service.digest(source.encode()) for name,source in sources.items()}!=manifest['scripts']:
        raise RuntimeError('执行脚本与审批清单不一致')
    for package,version in manifest['tools'].items():
        if importlib.metadata.version(package)!=version:
            raise RuntimeError('已审批的工具版本发生变化：'+package)
