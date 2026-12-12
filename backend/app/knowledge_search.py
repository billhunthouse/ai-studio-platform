"""Permission-filtered lexical/vector fusion with explicit model reranking."""
from __future__ import annotations
import hashlib,json
from fastapi import HTTPException
from qdrant_client import QdrantClient,models
from pydantic import BaseModel,Field
from .config import settings
from .net_policy import checked_post
from .store import store
from . import kb

COLLECTION='quality_knowledge_'+hashlib.sha256(settings.quality_embedding_model.encode()).hexdigest()[:12]

def client(): return QdrantClient(url=settings.quality_vector_url,timeout=30)

def embed(texts):
    response=checked_post(settings.quality_model_url.rstrip('/')+'/api/embed',trust_env=False,timeout=120,
                          json={'model':settings.quality_embedding_model,'input':texts,'truncate':True})
    response.raise_for_status();vectors=response.json()['embeddings']
    if len(vectors)!=len(texts) or not vectors or not vectors[0]:raise ValueError('向量响应不完整')
    return vectors

class Ranking(BaseModel):
    ids:list[str]=Field(max_length=20)

def search(project_id,query,top_k=5,kb_id=None,rerank=False):
    libraries=[k for k in store.all('kbs',project_id) if (not kb_id or k['id']==kb_id)]
    if kb_id and not libraries: raise HTTPException(404, '项目内不存在该知识库')
    active=[k['activeIndexId'] for k in libraries if k.get('activeIndexId') and k.get('vectorStatus') == 'indexed' and k.get('embeddingModel')==settings.quality_embedding_model]
    if not active: raise HTTPException(409, '所选知识库索引未发布或来源已更新，请完成索引任务')
    q=client()
    try:
        if not q.collection_exists(COLLECTION):raise ValueError('尚未建立向量索引，请先执行知识库索引')
        conditions=[models.FieldCondition(key='projectId',match=models.MatchValue(value=project_id)),
                    models.FieldCondition(key='indexId',match=models.MatchAny(any=active))]
        if kb_id:conditions.append(models.FieldCondition(key='kbId',match=models.MatchValue(value=kb_id)))
        vector=embed([query])[0]
        matches=q.query_points(COLLECTION,query=vector,query_filter=models.Filter(must=conditions),limit=20).points
    finally:q.close()
    active_kbs = {k['id'] for k in libraries if k.get('activeIndexId') in active}
    ranked={};lexical=kb.search(project_id,query,20,kb_id)
    # Resolve all vector hits against current authorized source data, excluding stale/deleted chunks.
    for rank,point in enumerate(matches,1):
        payload=point.payload or {}
        if payload.get('indexId') not in active: continue
        chunk=store.get('kbChunks',payload.get('chunkId',''),project_id)
        if not chunk or chunk.get('kbId') not in active_kbs or hashlib.sha256(chunk['content'].encode()).hexdigest()!=payload.get('sha256'):continue
        doc=store.get('kbDocs',chunk['docId'],project_id)
        if not doc:continue
        key=chunk['id']
        ranked[key]={'id':chunk['id'],'docId':chunk['docId'],'doc':doc['filename'],'chunkIndex':chunk['index'],
                     'content':chunk['content'][:1600],'score':1/(60+rank),'sourceSha256':payload['sha256'],
                     'retrievalMode':'hybrid','scoreType':'reciprocal-rank-fusion'}
    for rank,hit in enumerate(lexical,1):
        chunk = store.get('kbChunks', hit['id'], project_id)
        if not chunk or chunk.get('kbId') not in active_kbs: continue
        key=hit['id']
        if key in ranked:ranked[key]['score']+=1/(60+rank)
        else:ranked[key]={**hit,'score':1/(60+rank),'retrievalMode':'hybrid','scoreType':'reciprocal-rank-fusion'}
    fresh = {k['id'] for k in store.all('kbs', project_id) if k.get('activeIndexId') in active and k.get('vectorStatus') == 'indexed'}
    ranked = {key:hit for key,hit in ranked.items() if (store.get('kbChunks', key, project_id) or {}).get('kbId') in fresh}
    hits=sorted(ranked.values(),key=lambda r:r['score'],reverse=True)[:12]
    if rerank and hits:
        from .runtime.model_gateway import call
        output,trace=call('按与查询的相关性重排证据ID。只能返回给定ID；不相关的片段不选。',{'query':query,'hits':hits},Ranking.model_json_schema())
        selected=Ranking.model_validate(output).ids;by_id={h['id']:h for h in hits}
        if len(selected)!=len(set(selected)) or any(key not in by_id for key in selected):raise ValueError('重排模型输出了未知或重复来源')
        hits=[{**by_id[key],'reranker':trace['model']} for key in selected]
    return hits[:max(1,min(top_k,20))]
