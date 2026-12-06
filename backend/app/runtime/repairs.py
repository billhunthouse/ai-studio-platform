"""Reviewed test-contract corrections. Never label a changed assertion as an app fix."""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
from pydantic import Field
from fastapi import HTTPException
from sqlalchemy import select
from . import service
from .contracts import Contract, ApiCase, RunInput
from .models import Run, Task, Step, Artifact, RepairProposal


class CorrectionInput(Contract):
    rationale: str = Field(min_length=20, max_length=4000)
    basis: str = Field(min_length=20, max_length=4000)
    apiCases: list[ApiCase] = Field(min_length=1, max_length=50)


class CorrectionReview(Contract):
    decision: str = Field(pattern='^(approved|rejected)$')
    proposalSha256: str = Field(pattern='^[a-f0-9]{64}$')
    note: str = Field(min_length=10, max_length=2000)


def snapshot(db, run):
    if run.status != 'completed' or run.output.get('verdict') != 'block':
        raise HTTPException(409, '仅真实执行后质量阻断的运行可提出用例修订')
    task = db.get(Task, run.task_id)
    if task.request_hash != service.digest(task.request):
        raise HTTPException(409, '源任务输入指纹异常')
    steps = db.scalars(select(Step).where(Step.run_id == run.id)).all()
    design = next((s for s in steps if s.name == 'design' and s.status == 'completed'), None)
    execute = next((s for s in steps if s.name == 'execute' and s.status == 'completed'), None)
    if not design or not execute:
        raise HTTPException(409, '缺少真实设计或执行节点；评审阻断不能当作执行失败修订')
    artifacts = db.scalars(select(Artifact).where(Artifact.run_id == run.id)).all()
    required = {'quality-report.json', 'execution.json', 'test_generated.py', 'execution-manifest.json'}
    selected = [a for a in artifacts if a.name in required or a.kind == 'executor-evidence']
    if not required <= {a.name for a in selected} or not any(a.path for a in selected):
        raise HTTPException(409, '源运行证据不完整')
    hashes = {}
    for a in selected:
        try:
            actual = service.digest(Path(a.path).read_bytes() if a.path else a.content)
        except OSError:
            raise HTTPException(409, '源运行文件证据已不可读')
        if actual != a.sha256:
            raise HTTPException(409, '源运行证据指纹变化')
        hashes[a.name] = a.sha256
    report = next(a for a in selected if a.name == 'quality-report.json')
    execution = next(a for a in selected if a.name == 'execution.json')
    if service.digest(report.content) != service.digest(run.output) or service.digest(execute.output.get('execution')) != service.digest(execution.content):
        raise HTTPException(409, '源运行报告与执行证据不一致')
    return {'runId': run.id, 'taskHash': task.request_hash, 'graphVersion': run.graph_version,
            'environment': run.environment, 'approval': run.approval, 'artifactHashes': hashes,
            'design': design.output['design'], 'execution': execution.content}, task


def create(db, pid, actor, source_id, body):
    source = service.scoped(db, Run, source_id, pid)
    original, task = snapshot(db, source)
    design = original['design']
    old = design['apiCases']; new = [c.model_dump() for c in body.apiCases]
    if [c['id'] for c in old] != [c['id'] for c in new] or len({c['id'] for c in new}) != len(new):
        raise HTTPException(422, '保留全部用例ID与顺序，不能删除失败用例')
    failures = {r['id'] for r in original['execution'].get('results', []) if r.get('outcome') == 'failed'}
    changes = []
    for before, after in zip(old, new):
        before = ApiCase.model_validate(before).model_dump()
        if service.digest(before) == service.digest(after):
            continue
        if before['id'] not in failures:
            raise HTTPException(422, '只允许修订已断言失败的API用例；环境错误应修复环境')
        fixed = {k: v for k, v in before.items() if k not in {'status', 'assertions'}}
        if fixed != {k: v for k, v in after.items() if k not in {'status', 'assertions'}}:
            raise HTTPException(422, '用例修订不能更改路径、请求、权限或其他执行范围')
        if len(before['assertions']) != len(after['assertions']):
            raise HTTPException(422, '禁止删除或添加断言来改变检查范围')
        for a, b in zip(before['assertions'], after['assertions']):
            if a['path'] != b['path'] or a['operator'] != b['operator']:
                raise HTTPException(422, '禁止替换断言字段或操作符；这里只审阅预期契约修正')
        changes.append({'caseId': before['id'], 'before': before, 'after': after})
    if not changes:
        raise HTTPException(422, '修订没有变化')
    request = deepcopy(task.request)
    request.update(mode='rules', apiCases=new, webCases=design['webCases'])
    request = RunInput.model_validate(request).model_dump()
    payload = {'kind': 'test-contract-correction', 'applicationCodeModified': False,
               'rationale': body.rationale, 'basis': body.basis, 'basisVerification': 'human-review-required',
               'source': original, 'changes': changes, 'request': request}
    row = RepairProposal(id=service.identifier('RP'), project_id=pid, source_run_id=source.id,
                         created_by=actor, payload=payload, payload_hash=service.digest(payload))
    db.add(row); db.flush()
    service.event(db, source.id, 'correction_proposed', proposalId=row.id, actor=actor, proposalSha256=row.payload_hash)
    db.commit()
    return public(db, row)


def checked(db, row):
    if service.digest(row.payload) != row.payload_hash:
        raise HTTPException(409, '修订提案指纹变化')
    source = service.scoped(db, Run, row.source_run_id, row.project_id)
    current, _ = snapshot(db, source)
    if service.digest(current) != service.digest(row.payload['source']):
        raise HTTPException(409, '源证据变化，不能继续沿用此提案')


def review(db, row, actor, is_admin, body):
    if row.status != 'pending_review':
        raise HTTPException(409, '该提案已审核')
    checked(db, row)
    if body.proposalSha256 != row.payload_hash:
        raise HTTPException(409, '审核的提案版本不一致')
    if actor == row.created_by and not is_admin:
        raise HTTPException(403, '提案发起人不能审批自己的修订')
    row.approval = {'reviewerId': actor, 'note': body.note, 'decision': body.decision,
                    'proposalSha256': row.payload_hash, 'reviewedAt': service.now().isoformat(),
                    'mode': 'admin-self-override' if actor == row.created_by else 'independent'}
    row.status = body.decision
    service.event(db, row.source_run_id, 'correction_reviewed', proposalId=row.id, **row.approval)
    db.commit()
    return public(db, row)


def execute(db, row, actor):
    checked(db, row)
    if row.status != 'approved' or row.approval.get('proposalSha256') != row.payload_hash:
        raise HTTPException(409, '修订必须先经审核，且批准同一提案')
    if row.rerun_id:
        return service.public_run(service.scoped(db, Run, row.rerun_id, row.project_id))
    request = deepcopy(row.payload['request'])
    task = Task(id=service.identifier('QT'), project_id=row.project_id, created_by=actor,
                idempotency_key='correction-'+row.id, request_hash=service.digest(request), request=request)
    db.add(task); db.flush()
    run = Run(id=service.identifier('QX'), task_id=task.id, project_id=row.project_id,
              graph_version=service.graph_version(), environment=row.payload['source']['environment'])
    db.add(run); db.flush(); row.rerun_id = run.id
    service.event(db, run.id, 'submitted', requestHash=task.request_hash, actor=actor)
    service.event(db, run.id, 'correction_revalidation', sourceRunId=row.source_run_id,
                  proposalId=row.id, proposalSha256=row.payload_hash, applicationCodeModified=False)
    db.add(Artifact(id=service.identifier('QA'), run_id=run.id, project_id=row.project_id,
                    name='approved-correction.json', kind='test-correction', content=row.payload,
                    sha256=row.payload_hash, provenance={'origin':'reviewed-test-correction','approval':row.approval}))
    db.commit()
    return service.public_run(run)


def public(db, row):
    rerun = service.scoped(db, Run, row.rerun_id, row.project_id) if row.rerun_id else None
    return {'id':row.id, 'projectId':row.project_id, 'sourceRunId':row.source_run_id,
            'status':row.status, 'createdBy':row.created_by, 'payload':row.payload,
            'proposalSha256':row.payload_hash, 'approval':row.approval,
            'rerun':service.public_run(rerun) if rerun else None,
            'revalidationVerdict':rerun.output.get('verdict') if rerun and rerun.status=='completed' else 'unverified',
            'applicationRepairVerified':False}
