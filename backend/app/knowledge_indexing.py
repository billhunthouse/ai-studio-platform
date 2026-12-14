"""Build a private vector generation; publish only a complete, unchanged source snapshot."""
import logging
from uuid import NAMESPACE_URL, uuid5
from sqlalchemy import select
from qdrant_client import models
from qdrant_client.http.exceptions import UnexpectedResponse
from .config import settings
from .db import SessionLocal
from .models import Document
from .store import Store
from .knowledge_transactions import lock_knowledge, knowledge_transaction
from . import knowledge_jobs as jobs
from .knowledge_search import client, embed, COLLECTION
from .runtime.service import digest, now

logger = logging.getLogger(__name__)


def cleanup(q, job, index_id):
    """Only a superseded or unpublished generation can be removed; record every failure."""
    try:
        with SessionLocal.begin() as db:
            lock_knowledge(db, job.project_id, job.kb_id)
            row = db.get(Document, ('kbs', job.kb_id))
            if row and row.data.get('activeIndexId') == index_id:
                raise RuntimeError('拒绝清理当前已发布索引')
            if q.collection_exists(COLLECTION):
                q.delete(COLLECTION, points_selector=models.FilterSelector(filter=models.Filter(must=[
                    models.FieldCondition(key='projectId', match=models.MatchValue(value=job.project_id)),
                    models.FieldCondition(key='kbId', match=models.MatchValue(value=job.kb_id)),
                    models.FieldCondition(key='indexId', match=models.MatchValue(value=index_id))])), wait=True)
            current = db.get(jobs.IndexJob, job.id)
            jobs.log(current, f'已清理不可见索引代 {index_id}')
    except Exception as exc:
        logger.exception('Knowledge generation cleanup failed: %s', index_id)
        with SessionLocal.begin() as db:
            current = db.scalar(select(jobs.IndexJob).where(jobs.IndexJob.id == job.id).with_for_update())
            if current:
                jobs.log(current, f'清理失败：{index_id}（{type(exc).__name__}）；该代仍不可检索，需运维清理')
                current.output = {**current.output, 'cleanupPending': index_id}


def build_index(job, worker):
    if job.model != settings.quality_embedding_model:
        raise ValueError('索引模型配置已变化，请创建新任务')
    with knowledge_transaction(job.project_id, job.kb_id) as source:
        chunks = jobs.sources(job.project_id, job.kb_id, source)
        if jobs.fingerprint(chunks) != job.source_hash:
            raise ValueError('文档在提交后发生变化，请创建新索引任务')
    q = client(); published = False; previous = None
    try:
        for offset in range(0, len(chunks), 8):
            jobs.check(job.id, worker)
            batch = chunks[offset:offset+8]; vectors = embed([c['content'] for c in batch])
            jobs.check(job.id, worker)
            if len(vectors) != len(batch) or not vectors or any(len(v) != len(vectors[0]) for v in vectors):
                raise ValueError('嵌入向量数量或维度不完整')
            if not q.collection_exists(COLLECTION):
                try:
                    q.create_collection(COLLECTION, vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE))
                except UnexpectedResponse as exc:
                    if exc.status_code != 409:
                        raise
            vector_config = q.get_collection(COLLECTION).config.params.vectors
            if not isinstance(vector_config, models.VectorParams) or vector_config.size != len(vectors[0]) or vector_config.distance != models.Distance.COSINE:
                raise ValueError('向量集合配置与嵌入模型不匹配')
            points = [models.PointStruct(id=str(uuid5(NAMESPACE_URL, job.id + ':' + c['id'])), vector=v,
                payload={'projectId':job.project_id, 'kbId':job.kb_id, 'indexId':job.id, 'docId':c['docId'],
                         'chunkId':c['id'], 'sha256':digest(c['content'].encode()), 'model':job.model}) for c,v in zip(batch,vectors)]
            q.upsert(COLLECTION, points=points, wait=True)
            jobs.check(job.id, worker, processed=offset+len(batch))
        with SessionLocal.begin() as db:
            lock_knowledge(db, job.project_id, job.kb_id)
            current = db.scalar(select(jobs.IndexJob).where(jobs.IndexJob.id == job.id).with_for_update())
            if not current or current.worker_id != worker or not current.lease_until or current.lease_until < now() or current.status != 'running':
                raise jobs.IndexCancelled('索引发布前任务已取消或租约失效')
            row = db.scalar(select(Document).where(Document.collection == 'kbs', Document.doc_id == job.kb_id).with_for_update())
            if not row or row.data.get('projectId') != job.project_id:
                raise ValueError('知识库已删除')
            if jobs.fingerprint(jobs.sources(job.project_id, job.kb_id, Store(db))) != job.source_hash:
                raise ValueError('索引期间文档发生变化；新索引未发布，请重建')
            previous = row.data.get('activeIndexId')
            row.data = {**row.data, 'vectorStatus':'indexed', 'embeddingModel':job.model, 'indexedChunks':len(chunks),
                        'activeIndexId':job.id, 'indexedSourceHash':job.source_hash, 'updatedAt':now().isoformat()}
            current.output = {'indexed':len(chunks), 'model':job.model, 'collection':COLLECTION,
                              'indexId':job.id, 'sourceHash':job.source_hash}
            current.status = 'completed'; current.processed = len(chunks); current.finished_at = now()
            current.worker_id = None; current.lease_until = None
            jobs.log(current, '全部分块核验完成，已原子发布新索引')
        published = True
    finally:
        if not published:
            cleanup(q, job, job.id)
        elif previous and previous != job.id:
            cleanup(q, job, previous)
        q.close()
