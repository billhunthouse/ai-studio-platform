"""Retrieval evaluation runs on the existing Runtime, with frozen sources and real retrieval."""
import time
from fastapi import HTTPException
from langgraph.graph import StateGraph, START, END
from sqlalchemy import select
from ..db import SessionLocal
from .. import knowledge_search
from . import service
from .evaluation_dataset import load, snapshot
from .graph import State, tracked
from .models import Task, Run

KIND = 'retrieval-evaluation'

def submit(db, pid, actor, body):
    fingerprint = service.digest(body.model_dump(exclude={'idempotencyKey'}))
    existing = db.scalar(select(Task).where(Task.project_id == pid, Task.idempotency_key == body.idempotencyKey))
    if existing:
        if existing.request_hash != fingerprint: raise HTTPException(409, '相同幂等键对应不同输入')
        return db.scalar(select(Run).where(Run.task_id == existing.id).order_by(Run.created_at.desc()))
    dataset = load(body.datasetId); frozen = snapshot(db, pid, body.kbId, dataset)
    request = {'kind': KIND, 'mode': 'hybrid', 'requirement': '固定检索评测：' + dataset['version'],
               'dataset': dataset, 'snapshot': frozen}
    return service.submit_snapshot(db, pid, actor, body.idempotencyKey, request, fingerprint,
        {'kind': KIND, 'name': '只读检索评测', 'kbId': body.kbId})

def verify(state):
    service.check_cancel(state['run_id'])
    request = state['request']
    with SessionLocal.begin() as db:
        current = snapshot(db, state['project_id'], request['snapshot']['kbId'], request['dataset'])
        if current != request['snapshot']: raise ValueError('评测期间来源、索引或模型已变化，请创建新评测')
    service.check_cancel(state['run_id'])

def score(query, hits, frozen, top_k):
    if not isinstance(hits, list) or len(hits) > top_k: raise ValueError('检索结果结构或数量无效')
    seen = set(); ranked = []; sources = []; reverse = {v:k for k,v in frozen['documentMap'].items()}
    for hit in hits:
        chunk_id = hit.get('id'); expected = frozen['chunks'].get(chunk_id)
        if (chunk_id in seen or not expected or hit.get('docId') != expected['docId'] or
            hit.get('sourceSha256') != expected['sha256'] or hit.get('retrievalMode') != 'hybrid'):
            raise ValueError('检索返回重复、未知、过期或非混合检索证据')
        seen.add(chunk_id); ranked.append(reverse[hit['docId']])
        sources.append({'id': chunk_id, 'docId': hit['docId'], 'sha256': hit['sourceSha256']})
    expected_ids = set(query['expectedDocumentIds']); ranks = [i for i,d in enumerate(ranked,1) if d in expected_ids]
    return {'id':query['id'], 'query':query['query'], 'expected':sorted(expected_ids), 'actual':ranked,
            'recall':len(expected_ids.intersection(ranked))/len(expected_ids),
            'reciprocalRank':1/min(ranks) if ranks else 0, 'sources':sources}

def evaluate(state):
    request = state['request']; dataset = request['dataset']; frozen = request['snapshot']; results = []
    verify(state)
    service.artifact(state['run_id'], 'evaluation-input.json', 'evaluation-input', request,
                     provenance={'origin':'fixed-evaluation-input', 'datasetSha256':dataset['sha256']})
    for query in dataset['queries']:
        verify(state); started = time.monotonic()
        hits = knowledge_search.search(state['project_id'], query['query'], dataset['topK'], frozen['kbId'], False)
        verify(state)
        result = {**score(query, hits, frozen, dataset['topK']), 'durationMs':round((time.monotonic()-started)*1000)}
        service.artifact(state['run_id'], 'retrieval-'+query['id']+'.json', 'evaluation-query', result,
            provenance={'origin':'platform-retriever', 'indexId':frozen['indexId'], 'model':frozen['model']})
        results.append(result)
    verify(state)
    metrics = {'recallAtK':sum(r['recall'] for r in results)/len(dataset['queries']),
               'mrrAtK':sum(r['reciprocalRank'] for r in results)/len(dataset['queries'])}
    report = {'kind':KIND, 'verdict':'pass' if all(metrics[k] >= v for k,v in dataset['thresholds'].items()) else 'block',
        'scope':dataset['scope'], 'datasetVersion':dataset['version'], 'datasetSha256':dataset['sha256'],
        'snapshot':frozen, 'topK':dataset['topK'], 'thresholds':dataset['thresholds'], 'metrics':metrics,
        'planned':len(dataset['queries']), 'executed':len(results), 'results':results}
    service.artifact(state['run_id'], 'retrieval-evaluation.json', 'evaluation-report', report,
        provenance={'origin':'platform-evaluator', 'datasetSha256':dataset['sha256']})
    return {'report':report}

def build(checkpointer):
    graph = StateGraph(State)
    graph.add_node('retrieval_evaluation', tracked('retrieval_evaluation', evaluate))
    graph.add_edge(START, 'retrieval_evaluation'); graph.add_edge('retrieval_evaluation', END)
    return graph.compile(checkpointer=checkpointer)
