from __future__ import annotations
import hashlib,json
from datetime import UTC,datetime,timedelta
from pathlib import Path
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..db import Base,engine,SessionLocal
from .models import Environment,Task,Run,Step,Artifact,Event,RepairProposal
from .contracts import RunInput

TERMINAL={'completed','failed','cancelled','rejected'}

def now(): return datetime.now(UTC)
def identifier(prefix): return prefix+'-'+uuid4().hex

def digest(value):
    raw=value if isinstance(value,bytes) else json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()

def graph_version():
    root=Path(__file__).parent
    sources = [*root.glob('*.py'), *(root.parent / 'automation').glob('*.py')]
    runner = root.parents[2] / 'deploy' / 'runner' / 'automation_harness.py'
    if runner.is_file(): sources.append(runner)
    return digest(b''.join(p.read_bytes() for p in sorted(sources)))

def initialize():
    from ..knowledge_jobs import IndexJob
    Base.metadata.create_all(engine,tables=[m.__table__ for m in (Environment,Task,Run,Step,Artifact,Event,RepairProposal,IndexJob)])

def event(db,run_id,kind,**detail): db.add(Event(run_id=run_id,kind=kind,detail=detail))

def scoped(db:Session,model,key,pid,lock=False):
    query=select(model).where(model.id==key,model.project_id==pid)
    item=db.scalar(query.with_for_update() if lock else query)
    if item is None: raise HTTPException(404,'项目内未找到记录')
    return item

def public_run(run):
    return {'id':run.id,'taskId':run.task_id,'projectId':run.project_id,'status':run.status,'stage':run.stage,
            'graphVersion':run.graph_version,'environment':run.environment,'approval':run.approval,
            'output':run.output,'error':run.error,'createdAt':run.created_at,'finishedAt':run.finished_at}

def submit(db,pid,actor,key,request:RunInput):
    data=request.model_dump(); fingerprint=digest(data)
    existing=db.scalar(select(Task).where(Task.project_id==pid,Task.idempotency_key==key))
    if existing:
        if existing.request_hash!=fingerprint: raise HTTPException(409,'相同幂等键对应不同输入')
        return db.scalar(select(Run).where(Run.task_id==existing.id).order_by(Run.created_at.desc()))
    env=scoped(db,Environment,request.environmentId,pid)
    return submit_snapshot(db,pid,actor,key,data,fingerprint,
        {'id':env.id,'name':env.name,'apiUrl':env.api_url,'webUrl':env.web_url,'approvedBy':env.approved_by})


def submit_snapshot(db,pid,actor,key,data,fingerprint,environment):
    task=Task(id=identifier('QT'),project_id=pid,idempotency_key=key,request_hash=fingerprint,request=data,created_by=actor)
    run=Run(id=identifier('QX'),task_id=task.id,project_id=pid,graph_version=graph_version(),
            environment=environment)
    try:
        db.add(task);db.flush();db.add(run);db.flush();event(db,run.id,'submitted',requestHash=fingerprint,actor=actor);db.commit()
    except IntegrityError:
        db.rollback()
        existing=db.scalar(select(Task).where(Task.project_id==pid,Task.idempotency_key==key))
        if not existing: raise
        if existing.request_hash!=fingerprint: raise HTTPException(409,'相同幂等键对应不同输入')
        return db.scalar(select(Run).where(Run.task_id==existing.id).order_by(Run.created_at.desc()))
    return run

def claim(worker_id):
    with SessionLocal() as db:
        expired=db.scalars(select(Run).where(Run.status=='running',Run.lease_until<now()).with_for_update(skip_locked=True)).all()
        for old in expired:
            old.status='failed';old.error='执行Worker租约过期，需核对副作用后显式重跑';old.finished_at=now()
            event(db,old.id,'worker_lost',worker=old.worker_id)
            old.worker_id=None;old.lease_until=None
        run=db.scalar(select(Run).where(Run.status=='queued').order_by(Run.created_at).with_for_update(skip_locked=True))
        if not run: db.commit();return None
        run.status='running';run.worker_id=worker_id;run.lease_until=now()+timedelta(seconds=45)
        event(db,run.id,'claimed',worker=worker_id);db.commit();return run.id

def heartbeat(run_id,worker_id):
    with SessionLocal() as db:
        run=db.scalar(select(Run).where(Run.id==run_id).with_for_update())
        if not run or run.worker_id!=worker_id or run.status!='running' or not run.lease_until or run.lease_until<now(): return False
        run.lease_until=now()+timedelta(seconds=45);db.commit();return not run.cancel_requested

def check_cancel(run_id):
    with SessionLocal() as db:
        run=db.get(Run,run_id)
        if not run or run.cancel_requested or run.status not in {'running','waiting_approval'} or (run.status=='running' and (not run.lease_until or run.lease_until<now())):
            raise RuntimeError('任务已取消或执行租约失效')

def artifact(run_id,name,kind,content,*,path=None,provenance=None):
    raw=Path(path).read_bytes() if path else None
    sha=digest(raw if raw is not None else content)
    with SessionLocal() as db:
        run=db.get(Run,run_id)
        old=db.scalar(select(Artifact).where(Artifact.run_id==run_id,Artifact.name==name))
        if old:
            if old.sha256!=sha: raise RuntimeError('同一执行的制品不可覆盖；请新建运行')
            return old.id
        record=Artifact(id=identifier('QA'),run_id=run_id,project_id=run.project_id,name=name,kind=kind,
            content=content,path=str(path) if path else None,sha256=sha,
            provenance={'origin':'platform','graphVersion':run.graph_version,**(provenance or {})})
        db.add(record);db.commit();return record.id
