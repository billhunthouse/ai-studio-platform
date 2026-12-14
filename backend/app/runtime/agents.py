"""Agents transform explicit inputs; tools own side effects and evidence."""
from __future__ import annotations
import ast,json,re,subprocess
from pathlib import Path
from typing import Literal
from pydantic import BaseModel,Field
from ..store import store
from . import service,model_gateway
from .contracts import ApiCase,WebCase

REQUIREMENT_PROMPT='你是需求分析Agent。提取可验证业务规则、风险及待确认项，不臆造系统行为。'
DESIGN_PROMPT='你是测试设计Agent。依据需求设计少量高价值API或Web用例。只用来源明确给出的路径和预期。每个API用例必须显式填写method和status，status是HTTP状态码，不能把401/403省略为默认200。path必须完整保留来源中的查询参数，例如/api/items?q=empty，禁止只保留/api/items。不得发明端点；信息不足返回空用例和rationale说明。默认只读GET。ApiCase.path是HTTP路由。assertions.path是响应JSON字段名（如code或data.total），绝不能填HTTP路由。验证根字段code为数字0时使用{"path":"code","operator":"equals","expected":0}。'

class RequirementAnalysis(BaseModel):
    summary:str
    rules:list[str]=Field(min_length=1,max_length=15)
    risks:list[str]=Field(default_factory=list,max_length=15)
    questions:list[str]=Field(default_factory=list,max_length=10)

class ModelApiCase(ApiCase):
    # Model output must state transport semantics explicitly; defaults can hide missing 401/403.
    method: Literal['GET','POST','PUT','PATCH','DELETE']
    status: int = Field(ge=100, le=599)


class TestDesign(BaseModel):
    apiCases:list[ModelApiCase]=Field(default_factory=list,max_length=20)
    webCases:list[WebCase]=Field(default_factory=list,max_length=10)
    rationale:str


def intake(state):
    request=state['request']; sources=[]
    if request.get('repositoryExecution'):
        from .repository_testing import execution_origin, lineage
        origin=execution_origin(state); evidence={'sources':origin['result']['snapshot']['sources'], 'lineage':lineage(origin)}
        service.artifact(state['run_id'],'input-evidence.json','source',evidence)
        service.artifact(state['run_id'],'repository-lineage.json','lineage',lineage(origin))
        return {'evidence':evidence}
    repo_id=request.get('repositoryId')
    if repo_id:
        # Repository collection is defined by the existing service, not guessed by clients.
        from .. import repos
        repo=store.get(repos.COLLECTION,repo_id,state['project_id'])
        if not repo: raise ValueError('项目未登记该代码仓库')
        root=Path(repo['path']).resolve()
        commit=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True,timeout=5).strip()
        for ref in request.get('sourceRefs',[]):
            name=ref.get('path','');file=(root/name).resolve()
            if root not in file.parents or not file.is_file() or file.suffix not in {'.md','.java','.ts','.json','.py','.vue'}:
                raise ValueError('来源文件必须位于登记仓库内且为受支持文本')
            raw=file.read_bytes()
            if len(raw)>100000: raise ValueError('来源文件超过100KB，请选择具体业务材料')
            sources.append({'path':name,'commit':commit,'sha256':service.digest(raw),'text':raw.decode('utf-8')})
    else:
        sources=[{'kind':'submitted-requirement','sha256':service.digest(request['requirement']),'text':request['requirement']}]
    evidence={'sources':sources,'requirementSha256':service.digest(request['requirement'])}
    service.artifact(state['run_id'],'input-evidence.json','source',evidence)
    return {'evidence':evidence}


def requirement(state):
    request=state['request']; calls=[]
    if request.get('repositoryExecution'):
        rules=request['repositoryExecution']['result']['upstream']['approval']['rules']
        return {'analysis':{'summary':'使用已审核仓库规则，不重新推理','rules':[r['statement'] for r in rules],'risks':[],'questions':[]},'modelCalls':[]}
    if request['mode']=='model':
        payload,call=model_gateway.call(REQUIREMENT_PROMPT,
            {'requirement':request['requirement'],'sources':state['evidence']['sources']},RequirementAnalysis.model_json_schema())
        analysis=RequirementAnalysis.model_validate(payload).model_dump();calls=[call]
    else:
        rules=[s.strip('- *\t') for s in request['requirement'].splitlines() if len(s.strip())>3][:15]
        analysis={'summary':'依据提交材料建立规则清单，未执行模型语义推理。','rules':rules,'risks':[],'questions':[]}
    return {'analysis':analysis,'modelCalls':calls}


def plan(state):
    request=state['request']
    capabilities=list(dict.fromkeys(request['capabilities']))
    history=store.all('qualityFeedback',state['project_id'])[-20:]
    return {'plan':{'capabilities':capabilities,'strategy':'先验证功能契约，再验证非功能门槛',
                    'riskSignals':[r.get('summary','') for r in history if r.get('summary')],
                    'requiresApproval':True,'allowWrites':request['allowWrites']}}


def design(state):
    request=state['request']; api=request['apiCases']; web=request['webCases'];calls=list(state.get('modelCalls',[]))
    if request['mode']=='model' and not (api or web):
        payload,call=model_gateway.call(DESIGN_PROMPT,
            {'analysis':state['analysis'],'requirement':request['requirement'],'sources':state['evidence']['sources'],
             'capabilities':state['plan']['capabilities']},TestDesign.model_json_schema())
        parsed=TestDesign.model_validate(payload);api=[v.model_dump() for v in parsed.apiCases];web=[v.model_dump() for v in parsed.webCases];calls.append(call)
        reason=parsed.rationale
    else: reason='采用显式提交的结构化用例；不把模板映射描述为模型推理。'
    return {'design':{'apiCases':api,'webCases':web,'rationale':reason},'modelCalls':calls}


def review(state):
    design=state['design'];request=state['request'];issues=[]
    cases=[*design['apiCases'],*design['webCases']]
    ids=[c['id'] for c in cases]
    if len(ids)!=len(set(ids)): issues.append('用例ID重复')
    for c in design['apiCases']:
        ApiCase.model_validate(c)
        if c['method']!='GET' and not request['allowWrites']: issues.append(c['id']+'：写请求未授权')
    for c in design['webCases']: WebCase.model_validate(c)
    if 'api' in request['capabilities'] and not design['apiCases']: issues.append('API测试没有可执行用例')
    if any(k in request['capabilities'] for k in ['web','visual']) and not design['webCases']: issues.append('Web/视觉测试没有可执行用例')
    if 'performance' in request['capabilities'] and not any(c['method']=='GET' for c in design['apiCases']): issues.append('性能测试需要已授权的GET用例')
    if 'visual' in request['capabilities'] and not request.get('baselineRunId'): issues.append('视觉比较需要已审批基线运行')
    result={'status':'block' if issues else 'pass','issues':issues,'checks':['Schema','唯一ID','必要断言','写授权','能力输入完整性']}
    service.artifact(state['run_id'],'design-review.json','review',result)
    return {'review':result}


def script(state):
    design=state['design']; caps=state['plan']['capabilities']
    api=design['apiCases'] if 'api' in caps else []
    web=design['webCases'] if 'web' in caps or 'visual' in caps else []
    source='import json\nimport pytest\nfrom harness import api, web\n\n'
    for name,cases in [('api',api),('web',web)]:
        if not cases: continue
        source+=f"@pytest.mark.parametrize('case', json.loads({json.dumps(cases,ensure_ascii=False)!r}), ids=lambda c: c['id'])\ndef test_{name}(case):\n    {name}(case)\n\n"
    ast.parse(source)
    sha=service.digest(source.encode())
    service.artifact(state['run_id'],'test_generated.py','script',{'source':source,'status':'needs_review'},provenance={'source':'structured-cases','scriptSha256':sha})
    from .execution_manifest import build
    manifest,performance=build(state,source)
    if performance is not None:
        service.artifact(state['run_id'],'performance.js','script',{'source':performance,'status':'needs_review'})
    service.artifact(state['run_id'],'execution-manifest.json','execution-manifest',manifest)
    return {'script':source,'scriptHash':sha,'executionManifest':manifest,
            'manifestHash':service.digest(manifest),'performanceScript':performance}


def diagnose(state):
    results=state.get('execution',{}).get('results',[])
    failures=[]
    for r in results:
        if r['outcome']=='passed': continue
        message=r.get('error','')
        category='环境问题' if r['outcome']=='error' else '业务断言不符'
        failures.append({'caseId':r['id'],'category':category,'fact':message,'hypothesis':'需结合请求、截图和源码复核，不能仅凭失败断言判定产品缺陷',
                         'repairProposal':'核对预期与业务规则；修订用例或应用后创建新运行验证，不自动放宽断言'})
    for f in failures:
        from ..defect_service import create_draft
        create_draft(state['project_id'],title=f['caseId']+' 自动化失败',source='执行失败',trigger='执行诊断Agent',
                     case_id=f['caseId'],run_id=state['run_id'],detail=f['fact'],evidence={'runId':state['run_id'],'category':f['category']})
    return {'diagnosis':failures}


def report(state):
    from .evaluation import evaluate
    output={**evaluate(state), 'diagnosis':state.get('diagnosis',[]),'modelCalls':state.get('modelCalls',[]),
            'scriptSha256':state.get('scriptHash'),'manifestSha256':state.get('manifestHash'),'capabilities':state['plan']['capabilities'],
            'source':'platform-executor' if state.get('execution') or state.get('toolResults') else 'no-execution',
            'designReview':state.get('review',{}),'unverified':state.get('unverified',[])}
    if state['request'].get('repositoryExecution'):
        from .repository_testing import lineage
        output['repositoryLineage']=lineage(state['request']['repositoryExecution'])
    service.artifact(state['run_id'],'quality-report.json','report',output,provenance={'origin':'platform-executor'})
    return {'report':output}


def feedback(state):
    output=state['report']
    proposal={'id':state['run_id'],'projectId':state['project_id'],'runId':state['run_id'],
              'summary':f"{output['counts'].get('failed',0)}条断言失败，{output['counts'].get('error',0)}条环境错误",
              'status':'pending_review','kind':'regression-priority','automaticModification':False,
              'recommendations':state.get('diagnosis',[])}
    store.put('qualityFeedback',state['run_id'],proposal)
    service.artifact(state['run_id'],'feedback-proposal.json','feedback',proposal)
    return {'feedback':proposal}
