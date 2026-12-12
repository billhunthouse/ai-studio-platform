"""Independent model capabilities with reviewed, immutable upstream artifacts."""
from copy import deepcopy
from typing import Literal
from fastapi import HTTPException
from pydantic import Field, model_validator, ConfigDict
from sqlalchemy import select
from langgraph.graph import StateGraph, START, END
from . import agents, service, model_gateway
from .contracts import Contract, ReviewInput
from .models import Task, Run, Artifact
from .graph import State, tracked

KIND = 'agent-capability'
ARTIFACT = 'capability-result.json'


class CapabilityInput(Contract):
    idempotencyKey: str = Field(min_length=8, max_length=120)
    capability: Literal['requirement', 'design']
    requirement: str = Field(default='', max_length=20000)
    upstreamRunId: str | None = None
    repositoryId: str | None = None
    sourceRefs: list[dict[str, str]] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def inputs(self):
        if self.capability == 'requirement':
            if len(self.requirement.strip()) < 10 or self.upstreamRunId:
                raise ValueError('需求分析需要至少10字材料，不能绑定上游运行')
            if self.sourceRefs and not self.repositoryId:
                raise ValueError('文件来源需要已登记仓库')
            if self.repositoryId and not self.sourceRefs:
                raise ValueError('登记仓库必须指定来源文件')
        elif not self.upstreamRunId or self.requirement or self.repositoryId or self.sourceRefs:
            raise ValueError('用例设计只接受已审核需求分析的运行ID，不允许悄悄替换材料')
        return self


class CapabilityReview(ReviewInput):
    artifactSha256: str = Field(pattern=r'^[a-f0-9]{64}$')


class Analysis(agents.RequirementAnalysis):
    model_config = ConfigDict(extra='forbid')


class Design(agents.TestDesign):
    model_config = ConfigDict(extra='forbid')


def checked_result(db, run):
    task = db.get(Task, run.task_id)
    if task.request.get('kind') != KIND or run.status != 'completed':
        raise HTTPException(409, '需要已完成的独立能力运行')
    if service.digest(task.request) != task.request_hash:
        raise HTTPException(409, '源任务指纹变化')
    artifact = db.scalar(select(Artifact).where(Artifact.run_id == run.id, Artifact.name == ARTIFACT))
    if not artifact or service.digest(artifact.content) != artifact.sha256 or service.digest(run.output) != artifact.sha256:
        raise HTTPException(409, '产物缺失、被修改或与运行结果不一致')
    return task, artifact


def source_snapshot(db, pid, run_id):
    run = service.scoped(db, Run, run_id, pid)
    task, artifact = checked_result(db, run)
    if task.request['capability'] != 'requirement':
        raise HTTPException(409, '用例设计的上游必须是需求分析')
    if run.approval.get('decision') != 'approved' or run.approval.get('artifactSha256') != artifact.sha256:
        raise HTTPException(409, '上游分析产物尚未审核通过')
    return {'runId': run.id, 'artifactSha256': artifact.sha256, 'taskHash': task.request_hash,
            'approval': deepcopy(run.approval), 'result': deepcopy(artifact.content)}


def submit(db, pid, actor, body):
    intent = body.model_dump(exclude={'idempotencyKey'})
    existing = db.scalar(select(Task).where(Task.project_id == pid, Task.idempotency_key == body.idempotencyKey))
    if existing:
        if existing.request.get('intent') != intent or service.digest(existing.request) != existing.request_hash:
            raise HTTPException(409, '相同幂等键对应不同输入或记录已变化')
        return db.scalar(select(Run).where(Run.task_id == existing.id).order_by(Run.created_at.desc()))
    upstream = source_snapshot(db, pid, body.upstreamRunId) if body.capability == 'design' else None
    requirement = upstream['result']['requirement'] if upstream else body.requirement
    request = {'kind': KIND, 'capability': body.capability, 'mode': 'model', 'intent': intent,
               'requirement': requirement, 'repositoryId': body.repositoryId, 'sourceRefs': body.sourceRefs,
               'upstream': upstream}
    return service.submit_snapshot(db, pid, actor, body.idempotencyKey, request, service.digest(request),
                                   {'kind': KIND, 'name': '独立需求分析' if body.capability == 'requirement' else '独立用例设计'})


def review(db, pid, actor, is_admin, run_id, body):
    run = service.scoped(db, Run, run_id, pid, lock=True)
    task, artifact = checked_result(db, run)
    if run.approval:
        raise HTTPException(409, '此产物已有审核决定，请新建运行修订')
    if actor == task.created_by and not is_admin:
        raise HTTPException(403, '发起人不能审批自己的产物')
    if body.artifactSha256 != artifact.sha256:
        raise HTTPException(409, '审核产物版本不一致')
    if body.decision == 'approved' and run.output.get('validationIssues'):
        raise HTTPException(409, '产物存在结构或可执行性问题，不能批准')
    run.approval = {'decision': body.decision, 'note': body.note, 'reviewerId': actor,
                    'artifactSha256': artifact.sha256, 'reviewedAt': service.now().isoformat(),
                    'mode': 'admin-self-override' if actor == task.created_by else 'independent'}
    service.event(db, run.id, 'capability_reviewed', **run.approval)
    db.commit()
    return run


def prepare(state):
    request = state['request']
    with service.SessionLocal() as db:
        task = db.get(Task, db.get(Run, state['run_id']).task_id)
        if service.digest(request) != task.request_hash:
            raise RuntimeError('任务输入指纹变化')
        if request['upstream']:
            current = source_snapshot(db, state['project_id'], request['upstream']['runId'])
            if service.digest(current) != service.digest(request['upstream']):
                raise RuntimeError('上游产物或审核发生变化，禁止沿用旧快照')
            evidence = current['result']['evidence']
            service.artifact(state['run_id'], 'input-evidence.json', 'source', evidence,
                             provenance={'origin': 'reviewed-upstream-snapshot', 'upstreamRunId': current['runId'],
                                         'upstreamArtifactSha256': current['artifactSha256']})
            return {'evidence': evidence}
    return agents.intake(state)


def generate(state):
    request = state['request']; capability = request['capability']
    if capability == 'requirement':
        schema = Analysis; prompt = agents.REQUIREMENT_PROMPT
        payload = {'requirement': request['requirement'], 'sources': state['evidence']['sources']}
    else:
        schema = Design; prompt = agents.DESIGN_PROMPT
        payload = {'requirement': request['requirement'], 'sources': state['evidence']['sources'],
                   'analysis': request['upstream']['result']['result'], 'capabilities': ['api', 'web']}
    try:
        raw, trace = model_gateway.call(prompt, payload, schema.model_json_schema())
    except model_gateway.ModelOutputError as exc:
        service.artifact(state['run_id'], 'model-call.json', 'model-trace', exc.trace)
        raise
    service.artifact(state['run_id'], 'model-call.json', 'model-trace', trace)
    result = schema.model_validate(raw).model_dump()
    issues = []
    if capability == 'design':
        checks = agents.review({'run_id': state['run_id'], 'design': result, 'request': {'capabilities': ['api'] if not result['webCases'] else ['web'], 'allowWrites': False}})
        issues = checks['review']['issues']
    report = {'kind': KIND, 'capability': capability, 'status': 'draft', 'executionVerified': False,
              'requirement': request['requirement'], 'evidence': state['evidence'], 'result': result,
              'validationIssues': issues, 'modelCalls': [trace],
              'upstream': {k: v for k, v in request['upstream'].items() if k != 'result'} if request['upstream'] else None}
    service.artifact(state['run_id'], ARTIFACT, 'capability-result', report,
                     provenance={'origin': 'model-generated-draft', 'executionVerified': False})
    return {'report': report}


def build(checkpointer):
    graph = StateGraph(State)
    graph.add_node('capability_input', tracked('capability_input', prepare))
    graph.add_node('capability_generate', tracked('capability_generate', generate))
    graph.add_edge(START, 'capability_input'); graph.add_edge('capability_input', 'capability_generate')
    graph.add_edge('capability_generate', END)
    return graph.compile(checkpointer=checkpointer)
