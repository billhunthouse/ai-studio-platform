"""Durable knowledge indexing. API queues; the independent worker owns execution."""
from __future__ import annotations
from datetime import datetime, timedelta
from typing import Any
import threading
from fastapi import HTTPException
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, SessionLocal
from .models import Document
from .runtime.service import now, identifier, digest
from .store import store, Store
from .knowledge_transactions import lock_knowledge, knowledge_transaction

ACTIVE = {'queued', 'running', 'cancelling'}
TERMINAL = {'completed', 'failed', 'cancelled'}
LABELS = {'queued': '排队等待索引', 'running': '索引中', 'cancelling': '等待当前批次停止',
          'completed': '索引已发布', 'failed': '索引失败', 'cancelled': '已取消索引'}


class IndexJob(Base):
    __tablename__ = 'knowledge_index_jobs'
    __table_args__ = (Index('uq_knowledge_active_index', 'project_id', 'kb_id', unique=True,
                           postgresql_where=text("status IN ('queued','running','cancelling')")),)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey('projects.id'), index=True)
    kb_id: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(30), default='queued')
    model: Mapped[str] = mapped_column(String(120))
    source_hash: Mapped[str] = mapped_column(String(64))
    processed: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer)
    worker_id: Mapped[str | None] = mapped_column(String(80))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    logs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IndexCancelled(RuntimeError): pass


def sources(pid, kb_id, source=store):
    docs = {d['id'] for d in source.all('kbDocs', pid) if d.get('kbId') == kb_id}
    return sorted([c for c in source.all('kbChunks', pid) if c['kbId'] == kb_id and c['docId'] in docs], key=lambda c: c['id'])


def fingerprint(chunks):
    return digest([{'id': c['id'], 'docId': c['docId'], 'sha256': digest(c['content'].encode())} for c in chunks])


def log(job, message):
    job.logs = [*job.logs[-199:], {'time': now().isoformat(), 'message': message}]


def scoped(db, task_id, pid, lock=False):
    stmt = select(IndexJob).where(IndexJob.id == task_id, IndexJob.project_id == pid)
    job = db.scalar(stmt.with_for_update() if lock else stmt)
    if not job: raise HTTPException(404, '项目内未找到索引任务')
    return job


def public(job):
    return {'id': job.id, 'projectId': job.project_id, 'kbId': job.kb_id, 'name': job.name,
            'type': '知识索引', 'kind': 'knowledge-index', 'status': '已完成' if job.status == 'completed' else
            '失败' if job.status == 'failed' else '已暂停' if job.status == 'cancelled' else '进行中',
            'progress': 100 if job.status == 'completed' else min(99, int(job.processed / job.total * 100)) if job.total else 0,
            'trigger': job.created_by, 'startedAt': job.created_at.isoformat(),
            'finishedAt': job.finished_at.isoformat() if job.finished_at else None,
            'logs': [f"{entry['time']} {entry['message']}" for entry in job.logs],
            'result': job.error or LABELS[job.status], 'output': job.output,
            'runtime': {'status': job.status, 'statusLabel': LABELS[job.status], 'processed': job.processed,
                        'total': job.total, 'sourceHash': job.source_hash, 'model': job.model, 'kbId': job.kb_id}}


def submit(db, pid, kb_id, actor):
    from .config import settings
    lock_knowledge(db, pid, kb_id)
    # Source writes and publication use the same transaction lock.
    row = db.scalar(select(Document).where(Document.collection == 'kbs', Document.doc_id == kb_id).with_for_update())
    if not row or row.data.get('projectId') != pid: raise HTTPException(404, '项目内不存在该知识库')
    old = db.scalar(select(IndexJob).where(IndexJob.project_id == pid, IndexJob.kb_id == kb_id, IndexJob.status.in_(ACTIVE)))
    if old: return public(old)
    chunks = sources(pid, kb_id, Store(db))
    if not chunks: raise HTTPException(422, '知识库没有已解析分块，请先上传文档')
    job = IndexJob(id=identifier('KI'), project_id=pid, kb_id=kb_id, name='索引：' + row.data['name'],
                   created_by=actor, model=settings.quality_embedding_model, source_hash=fingerprint(chunks),
                   total=len(chunks), status='queued', logs=[], processed=0, output={}, error='')
    log(job, f'已入队，共 {len(chunks)} 个分块；完成前不发布新索引')
    db.add(job); db.commit(); return public(job)


def list_tasks(pid):
    with SessionLocal() as db:
        return [public(j) for j in db.scalars(select(IndexJob).where(IndexJob.project_id == pid).order_by(IndexJob.created_at.desc()).limit(100))]


def cancel(db, task_id, pid):
    job = scoped(db, task_id, pid, lock=True)
    if job.status in TERMINAL: raise HTTPException(409, '索引任务已结束')
    job.status = 'cancelled' if job.status == 'queued' else 'cancelling'
    if job.status == 'cancelled': job.finished_at = now()
    log(job, '已请求取消；正在执行的模型请求将在批次检查点停止')
    db.commit(); return public(job)


def claim(worker):
    with SessionLocal() as db:
        expired = db.scalars(select(IndexJob).where(IndexJob.status.in_(['running', 'cancelling']),
            IndexJob.lease_until < now()).with_for_update(skip_locked=True)).all()
        for job in expired:
            job.status = 'failed'; job.error = '索引Worker租约失效；旧索引保持不变，请创建新任务重试'
            job.finished_at = now(); job.worker_id = None; job.lease_until = None; log(job, job.error)
        job = db.scalar(select(IndexJob).where(IndexJob.status == 'queued').order_by(IndexJob.created_at).with_for_update(skip_locked=True))
        if job:
            job.status = 'running'; job.worker_id = worker; job.lease_until = now() + timedelta(seconds=45)
            log(job, '独立Worker已领取')
        db.commit(); return job.id if job else None


def check(job_id, worker, *, processed=None):
    with SessionLocal() as db:
        job = db.scalar(select(IndexJob).where(IndexJob.id == job_id).with_for_update())
        if not job or job.worker_id != worker or job.status not in {'running', 'cancelling'} or job.lease_until is None or job.lease_until < now():
            raise RuntimeError('索引执行租约失效')
        if job.status == 'cancelling': raise IndexCancelled('用户取消索引')
        job.lease_until = now() + timedelta(seconds=45)
        if processed is not None:
            job.processed = processed; log(job, f'已建立 {processed}/{job.total} 个分块，尚未发布')
        db.commit()


def process(job_id, worker):
    from .knowledge_indexing import build_index
    stopped = threading.Event()
    def renew():
        while not stopped.wait(10):
            try: check(job_id, worker)
            except RuntimeError: break
    thread = threading.Thread(target=renew, daemon=True); thread.start()
    try:
        with SessionLocal() as db: job = db.get(IndexJob, job_id)
        build_index(job, worker)
    except Exception as exc:
        with SessionLocal() as db:
            job = db.scalar(select(IndexJob).where(IndexJob.id == job_id).with_for_update())
            if job and job.worker_id == worker and job.status in {'running', 'cancelling'}:
                job.status = 'cancelled' if isinstance(exc, IndexCancelled) or job.status == 'cancelling' else 'failed'
                job.error = str(exc)[:1500]; job.finished_at = now(); job.worker_id = None; job.lease_until = None
                log(job, job.error); db.commit()
    finally:
        stopped.set(); thread.join(timeout=2)
