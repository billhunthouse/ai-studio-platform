"""Versioned, server-owned retrieval fixtures. No client-defined scores or thresholds."""
import json
from pathlib import Path
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from .. import knowledge_jobs
from ..config import settings
from ..knowledge_transactions import lock_knowledge
from ..parsing import chunk_text
from ..store import Store
from . import service

DATASET = Path(__file__).parent / 'datasets/commerce-retrieval-synthetic-v2.json'

class EvaluationInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    idempotencyKey: str = Field(min_length=8, max_length=120)
    datasetId: str
    kbId: str = Field(min_length=1, max_length=80)

class PrepareInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    idempotencyKey: str = Field(min_length=8, max_length=120)
    datasetId: str

def load(dataset_id=None):
    raw = DATASET.read_bytes(); data = json.loads(raw)
    if dataset_id is not None and dataset_id != data['version']:
        raise HTTPException(404, '固定评测集不存在')
    return {**data, 'sha256': service.digest(raw)}

def catalog():
    data = load()
    return [{k: data[k] for k in ('version', 'scope', 'topK', 'thresholds', 'sha256')} |
            {'documents': len(data['documents']), 'queries': len(data['queries'])}]

def prepare(db, pid, actor, body):
    """Create an isolated fixture KB and enqueue the existing durable indexer atomically."""
    from ..kb import index_text
    data = load(body.datasetId)
    kb_id = 'KB-EVAL-' + service.digest([pid, body.idempotencyKey])[:24]
    lock_knowledge(db, pid, kb_id); source = Store(db)
    existing = source.get('kbs', kb_id, pid)
    if existing:
        if existing.get('evaluationDatasetSha256') != data['sha256']:
            raise HTTPException(409, '相同准备键对应不同评测集')
        return {'kbId': kb_id, 'indexTaskId': existing['evaluationIndexTaskId']}
    folder = Path(settings.upload_dir) / pid / 'kb' / kb_id
    folder.mkdir(parents=True, exist_ok=True)
    source.put('kbs', kb_id, {'id': kb_id, 'projectId': pid, 'name': '固定检索实验 ' + kb_id[-8:],
        'description': data['scope'], 'docs': len(data['documents']), 'chunks': 0, 'status': '可用',
        'updatedAt': service.now().isoformat(), 'evaluationDatasetSha256': data['sha256']})
    total = 0
    for doc in data['documents']:
        doc_id = service.identifier('DOC'); path = folder / (doc_id + '.md')
        content = doc['content'].encode(); path.write_bytes(content)
        count = index_text(source, pid, kb_id, doc_id, doc['content']); total += count
        source.put('kbDocs', doc_id, {'id': doc_id, 'projectId': pid, 'kbId': kb_id, 'filename': doc['filename'],
            'size': len(content), 'mime': 'text/markdown', 'storedPath': str(path.relative_to(settings.upload_dir)),
            'parseStatus': '已解析', 'chunks': count, 'uploadedAt': service.now().isoformat()})
    # submit commits the same transaction: fixture sources and queued job become visible together.
    task_id = service.identifier('KI')
    chunks = knowledge_jobs.sources(pid, kb_id, source)
    job = knowledge_jobs.IndexJob(id=task_id, project_id=pid, kb_id=kb_id, name='索引：固定检索实验',
        created_by=actor, model=settings.quality_embedding_model, source_hash=knowledge_jobs.fingerprint(chunks),
        total=total, status='queued', logs=[], processed=0, output={}, error='')
    knowledge_jobs.log(job, '固定合成数据集准备完成；等待真实嵌入与索引')
    row = source.get('kbs', kb_id, pid)
    source.put('kbs', kb_id, {**row, 'chunks': total, 'evaluationIndexTaskId': task_id})
    db.add(job); db.commit()
    return {'kbId': kb_id, 'indexTaskId': task_id}

def snapshot(db, pid, kb_id, dataset):
    lock_knowledge(db, pid, kb_id); source = Store(db)
    kb = source.get('kbs', kb_id, pid)
    if not kb: raise HTTPException(404, '项目内不存在该知识库')
    chunks = knowledge_jobs.sources(pid, kb_id, source)
    fingerprint = knowledge_jobs.fingerprint(chunks)
    if (kb.get('vectorStatus') != 'indexed' or not kb.get('activeIndexId') or
        kb.get('indexedSourceHash') != fingerprint or kb.get('embeddingModel') != settings.quality_embedding_model):
        raise HTTPException(409, '来源或索引尚未就绪，请先完成真实索引')
    documents = [d for d in source.all('kbDocs', pid) if d['kbId'] == kb_id]
    if len(documents) != len(dataset['documents']): raise HTTPException(409, '评测知识库文档数与固定语料不一致')
    mapping = {}
    for expected in dataset['documents']:
        contents = [c.strip()[:4000] for c in chunk_text(expected['content'], size=900, overlap=80) if c.strip()]
        matches = [d['id'] for d in documents if d['filename'] == expected['filename'] and
                   [c['content'] for c in sorted(chunks, key=lambda c:c['index']) if c['docId'] == d['id']] == contents]
        if len(matches) != 1: raise HTTPException(409, '固定语料缺失、内容变化或映射不唯一：' + expected['id'])
        mapping[expected['id']] = matches[0]
    return {'kbId': kb_id, 'indexId': kb['activeIndexId'], 'sourceHash': fingerprint,
            'model': kb['embeddingModel'], 'documentMap': mapping,
            'chunks': {c['id']: {'docId': c['docId'], 'sha256': service.digest(c['content'].encode())} for c in chunks}}
