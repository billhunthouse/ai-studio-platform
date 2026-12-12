"""Regression of duplicate filenames and stale vector sources; vector transport is a unit fixture."""
from types import SimpleNamespace
from uuid import uuid4
from app import knowledge_search as retrieval
from app.store import store


def test_hybrid_keeps_same_name_documents_and_excludes_stale_vectors(app_client, monkeypatch):
    pid='ecommerce';kb_id='KB-'+uuid4().hex
    generation='KI-'+uuid4().hex
    store.put('kbs',kb_id,{'id':kb_id,'projectId':pid,'activeIndexId':generation,'vectorStatus':'indexed','embeddingModel':retrieval.settings.quality_embedding_model})
    chunks=[]
    for n,content in enumerate(['订单取消后恢复库存，商品重新可售。', '订单发货后不能取消，联系商家处理。']):
        doc_id='DOC-'+uuid4().hex;chunk_id='CH-'+uuid4().hex
        store.put('kbDocs',doc_id,{'id':doc_id,'projectId':pid,'kbId':kb_id,'filename':'rules.md'})
        chunk={'id':chunk_id,'projectId':pid,'kbId':kb_id,'docId':doc_id,'index':1,'content':content}
        store.put('kbChunks',chunk_id,chunk);chunks.append(chunk)
    import hashlib
    points=[SimpleNamespace(payload={'indexId':generation,'chunkId':c['id'],'sha256':hashlib.sha256(c['content'].encode()).hexdigest()}) for c in chunks]
    points.append(SimpleNamespace(payload={'indexId':generation,'chunkId':'deleted-source','sha256':'missing'}))
    class VectorFixture:
        def collection_exists(self, _): return True
        def query_points(self,*args,**kwargs):
            fields={c.key:(c.match.any if c.key=='indexId' else c.match.value) for c in kwargs['query_filter'].must}
            assert fields=={'projectId':pid,'kbId':kb_id,'indexId':[generation]}
            return SimpleNamespace(points=points)
        def close(self): pass
    monkeypatch.setattr(retrieval,'client',VectorFixture)
    monkeypatch.setattr(retrieval,'embed',lambda texts:[[1.0,0.0]])
    hits=retrieval.search(pid,'订单取消',kb_id=kb_id)
    assert len(hits)==2
    assert len({h['docId'] for h in hits})==2
    assert all(h['sourceSha256'] for h in hits)
    store.delete('kbDocs',chunks[0]['docId'])
    hits=retrieval.search(pid,'订单取消',kb_id=kb_id)
    assert len(hits)==1 and hits[0]['docId']==chunks[1]['docId']
