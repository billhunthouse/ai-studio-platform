"""Project-scoped execution API. Runs are immutable; approval resumes checkpoints."""
from __future__ import annotations
from pathlib import Path
from typing import Annotated
from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import HTMLResponse
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..auth import get_current_user,project_scope,project_editor_scope,project_reviewer_scope,ROLE_ADMIN
from ..db import get_db
from ..models import User
from ..response import ok
from ..runtime import service
from ..runtime.models import Environment,Task,Run,Step,Artifact,Event
from ..runtime.contracts import ExecutionReviewInput, EnvironmentInput,SubmitInput,ReviewInput

from ..runtime.evaluation_dataset import EvaluationInput, PrepareInput
from ..runtime.model_semantic_evaluation import SubmitInput as SemanticInput

router=APIRouter(prefix='/runtime',tags=['quality-runtime'])
Read=Annotated[str,Depends(project_scope)]
Edit=Annotated[str,Depends(project_editor_scope)]
Review=Annotated[str,Depends(project_reviewer_scope)]
Actor=Annotated[User,Depends(get_current_user)]
DB=Annotated[Session,Depends(get_db)]

@router.get('/environments')
def environments(pid:Read,db:DB):
    return ok([{'id':r.id,'name':r.name,'apiUrl':r.api_url,'webUrl':r.web_url,'approvedBy':r.approved_by}
        for r in db.scalars(select(Environment).where(Environment.project_id==pid))])

@router.post('/environments')
def create_environment(body:EnvironmentInput,pid:Edit,user:Actor,db:DB):
    row=Environment(id=service.identifier('QE'),project_id=pid,name=body.name,api_url=body.apiUrl,
                    web_url=body.webUrl,approved_by=user.id)
    db.add(row);db.commit();return ok({'id':row.id,'name':row.name})

@router.get('/runs')
def runs(pid:Read,db:DB):
    return ok([service.public_run(r) for r in db.scalars(select(Run).where(Run.project_id==pid).order_by(Run.created_at.desc()).limit(100))])

@router.post('/runs')
def submit(body:SubmitInput,pid:Edit,user:Actor,db:DB):
    return ok(service.public_run(service.submit(db,pid,user.id,body.idempotencyKey,body.request)))

@router.get('/runs/{run_id}')
def detail(run_id:str,pid:Read,db:DB):
    run=service.scoped(db,Run,run_id,pid)
    steps=db.scalars(select(Step).where(Step.run_id==run.id).order_by(Step.started_at)).all()
    artifacts=db.scalars(select(Artifact).where(Artifact.run_id==run.id).order_by(Artifact.created_at)).all()
    events=db.scalars(select(Event).where(Event.run_id==run.id).order_by(Event.id).limit(500)).all()
    return ok({**service.public_run(run),
        'steps':[{'id':s.id,'name':s.name,'version':s.agent_version,'mode':s.mode,'status':s.status,'output':s.output,
                  'startedAt':s.started_at,'finishedAt':s.finished_at} for s in steps],
        'artifacts':[{'id':a.id,'name':a.name,'kind':a.kind,'sha256':a.sha256,'provenance':a.provenance,
                      'content':a.content,'download':bool(a.path)} for a in artifacts],
        'events':[{'id':e.id,'kind':e.kind,'detail':e.detail,'createdAt':e.created_at} for e in events]})

@router.post('/runs/{run_id}/review')
def review(run_id:str,body:ExecutionReviewInput,pid:Review,user:Actor,db:DB):
    run=service.scoped(db,Run,run_id,pid,lock=True)
    if run.status!='waiting_approval': raise HTTPException(409,'只有等待审批的运行可以审核')
    task=db.get(Task,run.task_id)
    if task.created_by==user.id and user.role!=ROLE_ADMIN:
        raise HTTPException(403,'执行发起人不能审批自己的脚本')
    script=db.scalar(select(Artifact).where(Artifact.run_id==run.id,Artifact.name=='test_generated.py'))
    if not script: raise HTTPException(409,'缺少冻结脚本')
    manifest=db.scalar(select(Artifact).where(Artifact.run_id==run.id,Artifact.name=='execution-manifest.json'))
    if not manifest or manifest.sha256!=body.manifestSha256 or service.digest(manifest.content)!=body.manifestSha256:
        raise HTTPException(409,'审批清单缺失或已变化，请重新加载并核对')
    scripts=db.scalars(select(Artifact).where(Artifact.run_id==run.id,Artifact.kind=='script')).all()
    hashes={a.name:service.digest(a.content['source'].encode()) for a in scripts}
    if hashes!=manifest.content['scripts'] or manifest.content['graphVersion']!=run.graph_version or manifest.content['environment']!=run.environment:
        raise HTTPException(409,'冻结脚本或Graph与审批清单不一致')
    run.approval={'manifestSha256':body.manifestSha256,'decision':body.decision,'note':body.note,'reviewerId':user.id,'reviewedAt':service.now().isoformat(),
                  'scriptSha256':service.digest(script.content['source'].encode()),
                  'mode':'admin-self-override' if task.created_by==user.id else 'independent'}
    run.status='queued' if body.decision=='approved' else 'rejected'
    if body.decision=='rejected': run.finished_at=service.now()
    service.event(db,run.id,'reviewed',**run.approval);db.commit();return ok(service.public_run(run))

@router.post('/runs/{run_id}/cancel')
def cancel(run_id:str,pid:Edit,user:Actor,db:DB):
    run=service.scoped(db,Run,run_id,pid,lock=True)
    if run.status in service.TERMINAL: raise HTTPException(409,'运行已结束')
    run.cancel_requested=True
    if run.status!='running': run.status='cancelled';run.finished_at=service.now()
    service.event(db,run.id,'cancel_requested',actor=user.id);db.commit();return ok(service.public_run(run))

@router.post('/runs/{run_id}/retry')
def retry(run_id:str,pid:Edit,user:Actor,db:DB):
    old=service.scoped(db,Run,run_id,pid,lock=True)
    if old.status not in service.TERMINAL: raise HTTPException(409,'运行未结束，不能重复执行')
    new=Run(id=service.identifier('QX'),task_id=old.task_id,project_id=pid,graph_version=service.graph_version(),environment=old.environment)
    db.add(new);db.flush();service.event(db,new.id,'retry_created',previousRunId=old.id,actor=user.id)
    db.commit();return ok(service.public_run(new))

@router.post('/runs/{run_id}/visual-baseline')
def approve_baseline(run_id:str,body:ReviewInput,pid:Review,user:Actor,db:DB):
    run=service.scoped(db,Run,run_id,pid)
    if body.decision!='approved' or run.status!='completed' or run.output.get('verdict')!='pass':
        raise HTTPException(409,'只有真实执行通过的运行可以批准为视觉基线')
    if not db.scalar(select(Artifact).where(Artifact.run_id==run.id,Artifact.name.like('%.png'))):
        raise HTTPException(409,'运行没有真实截图')
    aid=service.artifact(run.id,'visual-baseline-approval.json','visual-baseline-approval',
        {'reviewerId':user.id,'note':body.note,'reviewedAt':service.now().isoformat()})
    return ok({'artifactId':aid})

@router.get('/artifacts/{artifact_id}/download')
def download(artifact_id:str,pid:Read,db:DB):
    item=service.scoped(db,Artifact,artifact_id,pid)
    if not item.path: raise HTTPException(404,'该制品没有二进制文件')
    file=Path(item.path)
    if not file.is_file(): raise HTTPException(410,'证据文件已不可用')
    if service.digest(file.read_bytes())!=item.sha256: raise HTTPException(409,'证据哈希校验失败')
    return FileResponse(file,filename=Path(item.name).name)


@router.get('/runs/{run_id}/allure')
def allure_status(run_id: str, pid: Read, db: DB):
    from ..runtime import allure_report
    try:
        return ok(allure_report.metadata(db, pid, run_id))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post('/runs/{run_id}/allure')
def generate_allure(run_id: str, pid: Edit, db: DB):
    from ..runtime import allure_report
    service.scoped(db, Run, run_id, pid)
    try:
        return ok(allure_report.generate(run_id))
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get('/runs/{run_id}/allure/report')
def view_allure(run_id: str, pid: Read, db: DB):
    from ..runtime import allure_report
    service.scoped(db, Run, run_id, pid)
    item = db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.project_id == pid,
                                           Artifact.name == allure_report.REPORT_NAME))
    if not item or not item.path:
        raise HTTPException(404, 'Allure 3报告尚未生成')
    try:
        file = allure_report._verify_file(item)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return HTMLResponse(file.read_bytes(), headers={'Cache-Control': 'private, no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src blob: data:; worker-src blob:; frame-src blob: data:"})


@router.post('/runs/{run_id}/quality-report')
def register_quality_report(run_id: str, pid: Edit, user: Actor, db: DB):
    service.scoped(db, Run, run_id, pid)
    from .quality import Run as QualityInput, create_run
    return create_run(QualityInput(skill='quality-report-generation', input={}, executionRunIds=[run_id]), pid, user, db)


@router.get('/evaluation-datasets')
def evaluation_datasets(pid:Read):
    from ..runtime.evaluation_dataset import catalog
    return ok(catalog())

@router.post('/evaluation-datasets/prepare')
def prepare_evaluation_dataset(body:PrepareInput,pid:Edit,user:Actor,db:DB):
    from ..runtime.evaluation_dataset import prepare
    return ok(prepare(db,pid,user.id,body))

@router.post('/evaluations')
def submit_evaluation(body:EvaluationInput,pid:Edit,user:Actor,db:DB):
    from ..runtime.retrieval_evaluation import submit
    return ok(service.public_run(submit(db,pid,user.id,body)))


@router.get('/model-evaluation-dataset')
def model_evaluation_dataset(pid:Read):
    from ..runtime.model_semantic_evaluation import catalog
    return ok(catalog())

@router.post('/model-evaluations')
def submit_model_evaluation(body:SemanticInput,pid:Edit,user:Actor,db:DB):
    from ..runtime.model_semantic_evaluation import submit
    return ok(service.public_run(submit(db,pid,user.id,body)))


@router.post('/runs/{run_id}/trajectory-audit')
def audit_trajectory(run_id:str,pid:Edit,user:Actor,db:DB):
    from fastapi.encoders import jsonable_encoder
    from ..quality.trajectory_audit import evaluate
    run=service.scoped(db,Run,run_id,pid)
    task=db.get(Task,run.task_id)
    if task.request.get('kind'):raise HTTPException(422,'此轨迹审计仅适用于工具执行闭环，不能把模型/检索评测当成工具执行')
    if run.status not in service.TERMINAL:raise HTTPException(409,'请等待运行结束后核对轨迹')
    data=jsonable_encoder(detail(run_id,pid,db)['data'])
    data['artifacts']=[a for a in data['artifacts'] if a['kind']!='trajectory-audit']
    file_checks={};raw_evidence={}
    for item in db.scalars(select(Artifact).where(Artifact.run_id==run_id,Artifact.kind!='trajectory-audit')):
        try:
            raw=Path(item.path).read_bytes() if item.path else item.content
            file_checks[item.id]=service.digest(raw)==item.sha256
            if item.path and item.name in {"results.jsonl",".exit-code"}:
                raw_evidence[item.name]=raw.decode("utf-8")
        except (OSError,UnicodeError):file_checks[item.id]=False
    report={**evaluate(data,file_checks,raw_evidence),'sourceSnapshotSha256':service.digest(data),
            'fileChecks':file_checks,'checkedAt':service.now().isoformat(),'checkedBy':user.id}
    name='trajectory-audit-'+service.identifier('TA')+'.json'
    aid=service.artifact(run_id,name,'trajectory-audit',report,provenance={'origin':'platform-trajectory-auditor'})
    return ok({**report,'artifactId':aid})


from ..runtime import repairs
from ..runtime.models import RepairProposal


@router.get('/runs/{run_id}/corrections')
def corrections(run_id: str, pid: Read, db: DB):
    service.scoped(db, Run, run_id, pid)
    rows = db.scalars(select(RepairProposal).where(RepairProposal.project_id == pid,
        RepairProposal.source_run_id == run_id).order_by(RepairProposal.created_at.desc())).all()
    return ok([repairs.public(db, row) for row in rows])


@router.post('/runs/{run_id}/corrections')
def propose_correction(run_id: str, body: repairs.CorrectionInput, pid: Edit, user: Actor, db: DB):
    return ok(repairs.create(db, pid, user.id, run_id, body))


@router.post('/corrections/{proposal_id}/review')
def review_correction(proposal_id: str, body: repairs.CorrectionReview, pid: Review, user: Actor, db: DB):
    row = service.scoped(db, RepairProposal, proposal_id, pid, lock=True)
    return ok(repairs.review(db, row, user.id, user.role == ROLE_ADMIN, body))


@router.post('/corrections/{proposal_id}/execute')
def execute_correction(proposal_id: str, pid: Edit, user: Actor, db: DB):
    row = service.scoped(db, RepairProposal, proposal_id, pid, lock=True)
    return ok(repairs.execute(db, row, user.id))


from ..runtime import capabilities


@router.post('/capabilities')
def submit_capability(body: capabilities.CapabilityInput, pid: Edit, user: Actor, db: DB):
    return ok(service.public_run(capabilities.submit(db, pid, user.id, body)))


@router.get('/capabilities')
def list_capabilities(pid: Read, db: DB):
    rows = db.scalars(select(Run).join(Task, Run.task_id == Task.id).where(
        Run.project_id == pid, Task.request['kind'].astext == capabilities.KIND).order_by(Run.created_at.desc()).limit(100))
    return ok([service.public_run(row) for row in rows])


@router.post('/capabilities/{run_id}/review')
def review_capability(run_id: str, body: capabilities.CapabilityReview, pid: Review, user: Actor, db: DB):
    return ok(service.public_run(capabilities.review(db, pid, user.id, user.role == ROLE_ADMIN, run_id, body)))


from ..runtime import repository_testing as repository

@router.get('/repository-tests')
def repository_runs(pid: Read, db: DB):
    rows = db.scalars(select(Run).join(Task, Run.task_id == Task.id).where(
        Run.project_id == pid, Task.request['kind'].astext.in_(repository.KINDS)).order_by(Run.created_at.desc()).limit(100))
    return ok([service.public_run(r) for r in rows])

@router.post('/repository-tests')
def repository_profile(body: repository.ProfileInput, pid: Edit, user: Actor, db: DB):
    return ok(service.public_run(repository.submit_profile(db, pid, user.id, body)))

@router.post('/repository-tests/{run_id}/review')
def repository_review(run_id: str, body: repository.Review, pid: Review, user: Actor, db: DB):
    return ok(service.public_run(repository.review(db, pid, user.id, user.role == ROLE_ADMIN, run_id, body)))

@router.post('/repository-tests/{run_id}/design')
def repository_design(run_id: str, body: repository.Reference, pid: Edit, user: Actor, db: DB):
    return ok(service.public_run(repository.submit_design(db, pid, user.id, run_id, body)))

@router.post('/repository-tests/{run_id}/execute')
def repository_execute(run_id: str, body: repository.ExecutionInput, pid: Edit, user: Actor, db: DB):
    return ok(service.public_run(repository.execute(db, pid, user.id, run_id, body)))

@router.get('/repository-refs/{repo_id}')
def repository_refs(repo_id: str, pid: Read):
    from .. import repos
    from ..runtime.repository_snapshot import git
    repo = repos.get_repo(pid, repo_id)
    refs = git(repo['path'], 'for-each-ref', '--format=%(refname:short)', 'refs/heads', 'refs/remotes', 'refs/tags').decode().splitlines()
    return ok({'refs': refs, 'head': git(repo['path'], 'rev-parse', 'HEAD').decode().strip()})
