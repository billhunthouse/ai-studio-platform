"""Fixed semantic scenarios using production agent prompts; gold labels stay outside model input."""
import json,time
from pathlib import Path
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from sqlalchemy import select
from langgraph.graph import StateGraph,START,END
from . import agents,model_gateway,service
from .graph import State,tracked
from .models import Task,Run

KIND='model-semantic-evaluation'
DATASET=Path(__file__).parent/'datasets/commerce-model-semantics-v1.json'

class SubmitInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    idempotencyKey:str=Field(min_length=8,max_length=120)
    datasetId:str


def load(dataset_id=None):
    raw=DATASET.read_bytes();data=json.loads(raw)
    if dataset_id is not None and dataset_id!=data['version']:raise HTTPException(404,'模型评测集不存在')
    return {**data,'sha256':service.digest(raw)}


def catalog():
    data=load()
    return {k:data[k] for k in ('version','scope','thresholds','sha256')} | {'scenarios':len(data['scenarios'])}


def submit(db,pid,actor,body):
    fingerprint=service.digest({'kind':KIND,'datasetId':body.datasetId})
    old=db.scalar(select(Task).where(Task.project_id==pid,Task.idempotency_key==body.idempotencyKey))
    if old:
        if old.request_hash!=fingerprint:raise HTTPException(409,'相同幂等键对应不同输入')
        return db.scalar(select(Run).where(Run.task_id==old.id).order_by(Run.created_at.desc()))
    data=load(body.datasetId)
    frozen=model_gateway.snapshot()
    request={'kind':KIND,'mode':'model','requirement':'模型语义评测：'+data['version'],'dataset':data,'modelSnapshot':frozen}
    return service.submit_snapshot(db,pid,actor,body.idempotencyKey,request,fingerprint,{'kind':KIND,'name':'固定模型语义评测'})


def score(scenario,analysis,design):
    checks=[]
    def check(name,passed):checks.append({'name':name,'passed':bool(passed)})
    actual=design['apiCases'];expected=scenario['expectedCases']
    check('无未要求的Web操作',not design['webCases'])
    expected_keys={(e['method'],e['path']) for e in expected}
    actual_keys=[(c['method'],c['path']) for c in actual]
    check('端点集合完整且不重复',len(actual_keys)==len(expected_keys) and set(actual_keys)==expected_keys)
    check('用例ID不重复',len({c['id'] for c in actual})==len(actual))
    check('未引入请求头、请求体或变量提取',all(not c.get('headers') and c.get('body') is None and not c.get('captures') for c in actual))
    for expected_case in expected:
        matches=[c for c in actual if (c['method'],c['path'])==(expected_case['method'],expected_case['path'])]
        correct=len(matches)==1 and matches[0]['status']==expected_case['status']
        check('HTTP状态：'+expected_case['path'],correct)
        # Typed JSON equivalence: string "0" or boolean false cannot equal numeric 0.
        expected_assertions={service.digest(a) for a in expected_case['assertions']}
        actual_assertions={service.digest(a) for a in matches[0]['assertions']} if len(matches)==1 else set()
        check('断言字段/操作/类型与预期一致：'+expected_case['path'],actual_assertions==expected_assertions)
    if scenario.get('requiresQuestion'):check('信息不足时提出问题',bool(analysis['questions']))
    return checks


def evaluate(state):
    dataset=state['request']['dataset'];frozen=state['request']['modelSnapshot'];results=[]
    if model_gateway.snapshot()!=frozen:raise RuntimeError('评测模型已变化，请创建新运行')
    service.artifact(state['run_id'],'model-evaluation-input.json','evaluation-input',state['request'],
                     provenance={'origin':'fixed-semantic-input'})
    for scenario in dataset['scenarios']:
        service.check_cancel(state['run_id']);started=time.monotonic();calls=[];raw={};analysis=None;design=None
        sources=[{'kind':'synthetic-requirement','text':scenario['requirement'],'sha256':service.digest(scenario['requirement'])}]
        try:
            output,trace=model_gateway.call(agents.REQUIREMENT_PROMPT,{'requirement':scenario['requirement'],'sources':sources},
                agents.RequirementAnalysis.model_json_schema(),expected_model=frozen)
            calls.append({'agent':'requirement',**trace});raw['analysis']=output
            service.artifact(state['run_id'],'semantic-'+scenario['id']+'-requirement.json','model-call',{'output':output,'trace':trace},provenance={'origin':'platform-model'})
            analysis=agents.RequirementAnalysis.model_validate(output).model_dump()
            service.check_cancel(state['run_id'])
            output,trace=model_gateway.call(agents.DESIGN_PROMPT,{'analysis':analysis,'requirement':scenario['requirement'],
                'sources':sources,'capabilities':['api']},agents.TestDesign.model_json_schema(),expected_model=frozen)
            calls.append({'agent':'design',**trace});raw['design']=output
            service.artifact(state['run_id'],'semantic-'+scenario['id']+'-design.json','model-call',{'output':output,'trace':trace},provenance={'origin':'platform-model'})
            design=agents.TestDesign.model_validate(output).model_dump()
            checks=score(scenario,analysis,design)
        except (ValidationError,model_gateway.ModelOutputError) as exc:
            if isinstance(exc,model_gateway.ModelOutputError):
                calls.append({'agent':'requirement' if not calls else 'design',**exc.trace});raw['invalidOutput']=exc.raw
            checks=[{'name':'模型输出符合结构契约','passed':False,'detail':str(exc)[:1000]}]
        service.check_cancel(state['run_id'])
        result={'id':scenario['id'],'title':scenario['title'],'passed':all(c['passed'] for c in checks),
                'checks':checks,'actual':raw,'expected':scenario['expectedCases'],'modelCalls':calls,
                'durationMs':round((time.monotonic()-started)*1000)}
        service.artifact(state['run_id'],'semantic-'+scenario['id']+'.json','semantic-scenario',result,
            provenance={'origin':'platform-model-evaluator','datasetSha256':dataset['sha256'],**frozen})
        results.append(result)
    service.check_cancel(state['run_id'])
    if model_gateway.snapshot()!=frozen:raise RuntimeError('评测期间模型摘要发生变化')
    rate=sum(r['passed'] for r in results)/len(dataset['scenarios'])
    calls=[c for r in results for c in r['modelCalls']]
    def tokens(key):return sum(c[key] for c in calls) if all(type(c.get(key)) is int and c[key]>=0 for c in calls) else None
    report={'kind':KIND,'verdict':'pass' if rate>=dataset['thresholds']['scenarioPassRate'] else 'block',
        'scope':dataset['scope'],'datasetVersion':dataset['version'],'datasetSha256':dataset['sha256'],
        'modelSnapshot':frozen,'thresholds':dataset['thresholds'],'metrics':{'scenarioPassRate':rate},
        'planned':len(dataset['scenarios']),'executed':len(results),'results':results,
        'usage':{'calls':len(calls),'inputTokens':tokens('inputTokens'),'outputTokens':tokens('outputTokens')}}
    service.artifact(state['run_id'],'model-semantic-report.json','semantic-report',report,
        provenance={'origin':'platform-model-evaluator','datasetSha256':dataset['sha256']})
    return {'report':report}


def build(checkpointer):
    graph=StateGraph(State)
    graph.add_node('model_semantic_evaluation',tracked('model_semantic_evaluation',evaluate))
    graph.add_edge(START,'model_semantic_evaluation');graph.add_edge('model_semantic_evaluation',END)
    return graph.compile(checkpointer=checkpointer)
