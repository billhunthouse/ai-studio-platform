"""Repository profile -> confirmed rules -> reviewed design -> governed execution."""
from copy import deepcopy
from typing import Literal
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from langgraph.graph import StateGraph, START, END
from . import service, agents, model_gateway
from .contracts import Contract, ReviewInput, RunInput, ApiCase
from .models import Task, Run, Artifact, Environment
from .graph import State, tracked
from .repository_snapshot import freeze, facts

ARTIFACT = 'repository-result.json'
KINDS = {'repository-profile', 'repository-design'}

class ProfileInput(Contract):
    idempotencyKey: str = Field(min_length=8, max_length=120)
    repositoryId: str
    focus: str = Field(default="", max_length=1000)
    ref: str = Field(min_length=1, max_length=160)
    scopes: list[str] = Field(min_length=1, max_length=8)

class Rule(Contract):
    statement: str = Field(min_length=5, max_length=1000)
    question: str = Field(min_length=5, max_length=1000)
    sourceIds: list[str] = Field(min_length=1, max_length=10)

class ProfileModel(Contract):
    summary: str = Field(min_length=5, max_length=2000)
    rules: list[Rule] = Field(min_length=1, max_length=8)

class RuleDecision(Contract):
    id: str
    statement: str = Field(min_length=5, max_length=1000)
    basis: str = Field(min_length=5, max_length=2000)

class Review(ReviewInput):
    artifactSha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    rules: list[RuleDecision] = Field(default_factory=list, max_length=8)

class Reference(Contract):
    idempotencyKey: str = Field(min_length=8, max_length=120)
    artifactSha256: str = Field(pattern=r'^[a-f0-9]{64}$')

class ExecutionInput(Reference):
    environmentId: str

class LinkedCase(ApiCase):
    method: Literal['GET']
    status: int = Field(ge=100, le=599)
    ruleIds: list[str] = Field(min_length=1, max_length=8)

class DesignModel(Contract):
    apiCases: list[LinkedCase] = Field(min_length=1, max_length=20)
    rationale: str = Field(min_length=5, max_length=2000)


def checked(db, pid, rid, kind=None, approved=False):
    run = service.scoped(db, Run, rid, pid); task = db.get(Task, run.task_id)
    if task.request.get('kind') not in KINDS or (kind and task.request['kind'] != kind) or run.status != 'completed':
        raise HTTPException(409, '需要已完成的对应仓库任务')
    artifact = db.scalar(select(Artifact).where(Artifact.run_id == rid, Artifact.name == ARTIFACT))
    if service.digest(task.request) != task.request_hash or not artifact or service.digest(artifact.content) != artifact.sha256 or service.digest(run.output) != artifact.sha256:
        raise HTTPException(409, '任务或产物完整性校验失败')
    if approved and (run.approval.get('decision') != 'approved' or run.approval.get('artifactSha256') != artifact.sha256):
        raise HTTPException(409, '产物尚未审核通过或批准版本不一致')
    if approved:
        audit = db.scalar(select(Artifact).where(Artifact.run_id == rid, Artifact.name == 'repository-review.json'))
        if not audit or service.digest(audit.content) != audit.sha256 or audit.content != run.approval:
            raise HTTPException(409, '审核记录完整性校验失败')
    return {'runId': rid, 'artifactSha256': artifact.sha256, 'approval': deepcopy(run.approval), 'result': deepcopy(artifact.content)}


def verify_origin(db, pid, origin):
    current = checked(db, pid, origin['runId'], approved=True)
    if service.digest(current) != service.digest(origin): raise HTTPException(409, '上游版本或审核已变化')
    upstream = current['result'].get('upstream')
    if upstream: verify_origin(db, pid, upstream)
    return current


def submit_once(db, pid, actor, key, intent, make):
    task = db.scalar(select(Task).where(Task.project_id == pid, Task.idempotency_key == key))
    if task:
        if task.request.get('intent') != intent or service.digest(task.request) != task.request_hash:
            raise HTTPException(409, '幂等键对应不同输入或记录已变化')
        return db.scalar(select(Run).where(Run.task_id == task.id).order_by(Run.created_at.desc()))
    data, env = make()
    data['intent'] = intent
    return service.submit_snapshot(db, pid, actor, key, data, service.digest(data), env)


def submit_profile(db, pid, actor, body):
    intent = body.model_dump(exclude={'idempotencyKey'})
    def make():
        snapshot = freeze(pid, body.repositoryId, body.ref, body.scopes)
        return {'kind': 'repository-profile', 'mode': 'model', 'requirement': '仓库画像 · '+snapshot['repositoryName'], 'snapshot': snapshot, 'focus':body.focus}, {'kind': 'repository-profile', 'name': '仓库画像'}
    return submit_once(db, pid, actor, body.idempotencyKey, intent, make)


def submit_design(db, pid, actor, rid, body):
    origin = checked(db, pid, rid, 'repository-profile', approved=True)
    if origin['artifactSha256'] != body.artifactSha256: raise HTTPException(409, '上游版本不一致')
    def make():
        return {'kind': 'repository-design', 'mode': 'model', 'requirement': '仓库用例 · '+rid, 'upstream': origin}, {'kind':'repository-design', 'name':'关联规则用例'}
    return submit_once(db, pid, actor, body.idempotencyKey, {'profileRunId':rid, 'artifactSha256':body.artifactSha256}, make)


def review(db, pid, actor, admin, rid, body):
    run = service.scoped(db, Run, rid, pid, lock=True)
    value = checked(db, pid, rid)
    if run.approval: raise HTTPException(409, '已有审核决定；请创建新运行')
    if actor == db.get(Task, run.task_id).created_by and not admin: raise HTTPException(403, '发起人不能自审')
    if value['artifactSha256'] != body.artifactSha256: raise HTTPException(409, '审核版本不一致')
    if value['result'].get('upstream'): verify_origin(db, pid, value['result']['upstream'])
    if body.decision == 'approved':
        if value['result'].get('validationIssues'): raise HTTPException(409, '产物存在阻断问题，不能批准')
        required = {r['id'] for r in value['result'].get('rules', [])}
        if len(body.rules) != len(required) or {r.id for r in body.rules} != required:
            raise HTTPException(422, '必须逐条确认全部规则及预期依据；设计审核不提交规则')
    approval = {'decision':body.decision, 'artifactSha256':body.artifactSha256, 'note':body.note,
                'rules':[r.model_dump() for r in body.rules], 'reviewerId':actor, 'reviewedAt':service.now().isoformat(),
                'mode':'admin-self-override' if actor == db.get(Task, run.task_id).created_by else 'independent'}
    run.approval = approval
    db.add(Artifact(id=service.identifier('QA'), run_id=rid, project_id=pid, name='repository-review.json', kind='review',
                    content=approval, sha256=service.digest(approval), provenance={'origin':'human-review'}))
    service.event(db, rid, 'repository_reviewed', **approval); db.commit()
    return run


def execute(db, pid, actor, rid, body):
    origin = checked(db, pid, rid, 'repository-design', approved=True); verify_origin(db, pid, origin)
    if origin['artifactSha256'] != body.artifactSha256: raise HTTPException(409, '设计版本不一致')
    env = service.scoped(db, Environment, body.environmentId, pid)
    def make():
        cases = [{k:v for k,v in c.items() if k != 'ruleIds'} for c in origin['result']['design']['apiCases']]
        data = RunInput(environmentId=env.id, requirement='已审核仓库用例执行 · '+rid, mode='rules', apiCases=cases, capabilities=['api']).model_dump()
        data['repositoryExecution'] = origin
        return data, {'id':env.id, 'name':env.name, 'apiUrl':env.api_url, 'webUrl':env.web_url, 'approvedBy':env.approved_by}
    return submit_once(db, pid, actor, body.idempotencyKey, {'designRunId':rid, 'artifactSha256':body.artifactSha256, 'environmentId':env.id}, make)


def generate(state):
    req = state['request']
    with service.SessionLocal() as db:
        task = db.get(Task, db.get(Run, state['run_id']).task_id)
        if service.digest(req) != task.request_hash: raise RuntimeError('冻结输入已变化')
        if req.get('upstream'): verify_origin(db, state['project_id'], req['upstream'])
    if req['kind'] == 'repository-profile':
        snapshot = req['snapshot']; profile = facts(snapshot)
        service.artifact(state['run_id'], 'repository-source.json', 'source', snapshot)
        prompt = '依据Java/Spring及Vue源码，描述限定范围业务并提出1至5条待确认测试规则。每条给出源码sourceIds、候选业务预期statement和必须向用户确认的问题question。不能把实现等同正确需求，不臆造路径。聚焦可用GET接口验证的规则。'
        schema = ProfileModel; payload = {'sources':snapshot['sources'], 'facts':profile, 'testingFocus':req.get('focus','')}
    else:
        upstream = req['upstream']; snapshot = upstream['result']['snapshot']; profile = facts(snapshot)
        prompt = agents.DESIGN_PROMPT + ' 每个API用例ruleIds必须引用已确认规则id；覆盖全部规则。只生成GET，不附带认证凭据、请求体或变量提取。不得将源码行为替代用户确认的预期。assertions.path从真实JSON根开始，如code、data.voList，不存在response.body包装。expected必须是正确JSON类型：空数组用[]而非字符串"[]"，数字200而非"200"。不要对用户明确未预设的字段推断值。只添加已确认规则要求的断言。'
        schema = DesignModel; rules = upstream['approval']['rules']
        # Design consumes confirmed contracts, not an entire repository a second time.
        payload = {'rules':rules, 'interfaces':[{'sourceId':a['sourceId'], 'method':a['fact']['method'], 'path':a['fact']['path'], 'responseContract':a['fact'].get('responseContract',{})} for a in profile['springApis']],
                   'outputExample':{'id':'case-1','title':'示例而非实际用例','method':'GET','path':'/example','status':200,'ruleIds':['必须替换为已确认规则ID'],'assertions':[{'path':'code','operator':'equals','expected':200},{'path':'data.voList','operator':'equals','expected':[]}]}}

    if len(str(payload)) > 26000: raise ValueError('模型材料超出首版上下文预算，请缩小业务范围')
    try: raw, trace = model_gateway.call(prompt, payload, schema.model_json_schema(), context_tokens=16384)
    except model_gateway.ModelOutputError as exc:
        service.artifact(state['run_id'], 'model-call.json', 'model-trace', exc.trace); raise
    service.artifact(state['run_id'], 'model-call.json', 'model-trace', trace)
    parsed = schema.model_validate(raw).model_dump()
    result = {'kind':req['kind'], 'status':'draft', 'executionVerified':False, 'snapshot':snapshot,
              'profile':profile, 'modelCalls':[trace], 'validationIssues':[]}
    if req['kind'] == 'repository-profile':
        ids = {s['id'] for s in snapshot['sources']}
        for index, r in enumerate(parsed['rules'], 1):
            if not set(r['sourceIds']) <= ids: raise ValueError('模型引用了不存在的来源')
            r['id'] = 'R-' + service.digest({'snapshot':snapshot['snapshotSha256'], 'index':index, 'rule':r})[:12]
            r['status'] = 'needs_confirmation'
        result.update(parsed)
    else:
        rules = upstream['approval']['rules']; ids = {r['id'] for r in rules}; cases = parsed['apiCases']
        linked = {r for c in cases for r in c['ruleIds']}
        from urllib.parse import urlsplit
        endpoints = {(a['fact']['method'], a['fact']['path']) for a in profile['springApis']}
        if any((c['method'], urlsplit(c['path']).path) not in endpoints for c in cases): result['validationIssues'].append('用例端点不在所选源码识别的接口中')
        for case in cases:
            matches = [a['fact'] for a in profile['springApis'] if (a['fact']['method'], a['fact']['path']) == (case['method'], urlsplit(case['path']).path)]
            fields = matches[0].get('responseContract', {}) if matches else {}
            for assertion in case['assertions']:
                path = assertion['path']; value = assertion['expected']; typ = fields.get(path, '')
                if fields and path and path.split('.')[0] not in fields:
                    result['validationIssues'].append(case['id']+'：断言根字段不在来源响应契约中：'+path)
                if assertion['operator'] == 'equals':
                    if ('List<' in typ or typ.endswith('[]')) and not isinstance(value, list):
                        result['validationIssues'].append(case['id']+'：数组断言预期必须是JSON数组')
                    if typ in {'int','Integer','long','Long'} and type(value) is not int:
                        result['validationIssues'].append(case['id']+'：数字断言预期类型错误')
        if linked != ids: result['validationIssues'].append('规则覆盖不完整或包含未知规则ID')
        if len({c['id'] for c in cases}) != len(cases): result['validationIssues'].append('用例ID重复')
        if any(c['headers'] or c['body'] or c['captures'] for c in cases): result['validationIssues'].append('首版仅支持无凭据只读请求')
        result.update(design=parsed, upstream=upstream, coverage={'ruleIds':sorted(ids), 'coveredRuleIds':sorted(linked & ids)})
    service.artifact(state['run_id'], ARTIFACT, 'repository-result', result)
    return {'report':result}


def build(checkpointer):
    graph = StateGraph(State); graph.add_node('repository_generate', tracked('repository_generate', generate))
    graph.add_edge(START, 'repository_generate'); graph.add_edge('repository_generate', END)
    return graph.compile(checkpointer=checkpointer)


def execution_origin(state):
    origin = state['request']['repositoryExecution']
    with service.SessionLocal() as db:
        run = db.get(Run, state['run_id']); task = db.get(Task, run.task_id)
        if service.digest(state['request']) != task.request_hash: raise RuntimeError('执行任务输入指纹变化')
        verify_origin(db, state['project_id'], origin)
    return origin


def lineage(origin):
    design = origin['result']; profile = design['upstream']; snapshot = design['snapshot']
    return {'repositoryId':snapshot['repositoryId'], 'commit':snapshot['commit'], 'ref':snapshot['ref'],
            'scopes':snapshot['scopes'], 'snapshotSha256':snapshot['snapshotSha256'],
            'profileRunId':profile['runId'], 'profileSha256':profile['artifactSha256'],
            'designRunId':origin['runId'], 'designSha256':origin['artifactSha256'],
            'confirmedRules':profile['approval']['rules'], 'caseRules':{c['id']:c['ruleIds'] for c in design['design']['apiCases']},
            'targetBuildVerification':'unverified', 'scopeNote':'报告证明所选用例的执行结果；尚未验证目标部署制品与源码Commit一致，不代表全部项目需求通过。'}
