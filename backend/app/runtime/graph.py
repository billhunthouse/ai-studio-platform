from __future__ import annotations
from typing import Any,TypedDict
from langgraph.graph import StateGraph,START,END
from langgraph.types import interrupt
from sqlalchemy import select
from ..db import SessionLocal
from . import agents,service,sandbox
from .models import Run,Step

class State(TypedDict,total=False):
    run_id:str
    project_id:str
    request:dict[str,Any]
    environment:dict[str,Any]
    evidence:dict[str,Any]
    analysis:dict[str,Any]
    plan:dict[str,Any]
    design:dict[str,Any]
    review:dict[str,Any]
    script:str
    scriptHash:str
    executionManifest:dict[str,Any]
    manifestHash:str
    performanceScript:str|None
    approval:dict[str,Any]
    execution:dict[str,Any]
    toolResults:list[dict[str,Any]]
    modelCalls:list[dict[str,Any]]
    diagnosis:list[dict[str,Any]]
    report:dict[str,Any]
    feedback:dict[str,Any]
    unverified:list[str]


def tracked(name,fn):
    def node(state):
        service.check_cancel(state['run_id'])
        fingerprint=service.digest(state)
        with SessionLocal() as db:
            run=db.get(Run,state['run_id']);run.stage=name
            step=db.scalar(select(Step).where(Step.run_id==run.id,Step.name==name))
            if step and step.status=='completed':
                if step.input_hash!=fingerprint: raise RuntimeError('节点输入已变化，禁止复用旧产物')
                return step.output
            if not step:
                step=Step(id=service.identifier('QS'),run_id=run.id,name=name,agent_version=run.graph_version,
                    mode=state['request']['mode'] if name in {'requirement','design','capability_generate','repository_generate'} else 'deterministic',
                    status='running',input_hash=fingerprint)
                db.add(step)
            service.event(db,run.id,'node_started',node=name);db.commit()
        try:
            output=fn(state)
        except Exception as exc:
            with SessionLocal() as db:
                step=db.scalar(select(Step).where(Step.run_id==state['run_id'],Step.name==name))
                step.status='failed';step.output={'error':str(exc)[:2000]};step.finished_at=service.now()
                service.event(db,state['run_id'],'node_failed',node=name,error=str(exc)[:1000]);db.commit()
            raise
        with SessionLocal() as db:
            step=db.scalar(select(Step).where(Step.run_id==state['run_id'],Step.name==name))
            step.status='completed';step.output=output;step.finished_at=service.now()
            service.event(db,state['run_id'],'node_completed',node=name);db.commit()
        return output
    return node


def approval(state):
    decision=interrupt({'kind':'execution_approval','scriptSha256':state['scriptHash'],'manifestSha256':state['manifestHash'],
                        'planned':len(state['design']['apiCases'])+len(state['design']['webCases']),
                        'allowWrites':state['request']['allowWrites']})
    if decision.get('scriptSha256')!=state['scriptHash']:
        raise RuntimeError('审批脚本哈希不匹配')
    from .execution_manifest import verify
    verify({**state,'approval':decision})
    return {'approval':decision}


def execute(state):
    if state['approval'].get('decision')!='approved': raise RuntimeError('执行未经审批')
    from .execution_manifest import verify
    verify(state)
    caps=state['plan']['capabilities']
    if not any(c in caps for c in ['api','web','visual']): return {'execution':{'results':[],'files':[]}}
    output=sandbox.execute(state['run_id'],state['script'],state['environment'],lambda:service.check_cancel(state['run_id']),
                           executor=state['executionManifest']['executors']['pytest'])
    for path in output.pop('files'):
        from pathlib import Path
        file=Path(path)
        service.artifact(state['run_id'],str(file.relative_to(sandbox.output_root(state['run_id']))),'executor-evidence',{},path=file,
                         provenance={'origin':'platform-executor','executor':output['executor']})
    service.artifact(state['run_id'],'execution.json','execution',output,provenance={'origin':'platform-executor'})
    return {'execution':output}


def tools(state):
    from .tools import run_tools
    return {'toolResults':run_tools(state)}


def build(checkpointer):
    graph=StateGraph(State)
    nodes={'intake':agents.intake,'requirement':agents.requirement,'plan':agents.plan,'design':agents.design,
           'review':agents.review,'script':agents.script,'execute':execute,'tools':tools,
           'diagnose':agents.diagnose,'report':agents.report,'feedback':agents.feedback}
    for name,fn in nodes.items(): graph.add_node(name,tracked(name,fn))
    graph.add_node('approval',approval)
    graph.add_edge(START,'intake')
    for a,b in [('intake','requirement'),('requirement','plan'),('plan','design'),('design','review'),
                ('script','approval'),('execute','tools'),('tools','diagnose'),('diagnose','report'),
                ('report','feedback'),('feedback',END)]: graph.add_edge(a,b)
    graph.add_conditional_edges('review',lambda state:'script' if state['review']['status']=='pass' else 'report')
    graph.add_conditional_edges('approval',lambda state:'execute' if state['approval'].get('decision')=='approved' else 'report')
    return graph.compile(checkpointer=checkpointer)
