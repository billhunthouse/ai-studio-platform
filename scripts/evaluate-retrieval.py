"""Evaluate a fixed versioned retrieval dataset through real indexing and recall APIs."""
import argparse,hashlib,json,os,time
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',type=Path,default=ROOT/'docs/agent-platform/datasets/commerce-retrieval-synthetic-v2.json')
    parser.add_argument('--api',default='http://127.0.0.1:8001/api/v1')
    parser.add_argument('--project',default='ecommerce')
    parser.add_argument('--local-acceptance-login',action='store_true')
    args=parser.parse_args();raw=args.dataset.read_bytes();dataset=json.loads(raw)
    ids={d['id'] for d in dataset['documents']}
    assert len(ids)==len(dataset['documents']) and len({q['id'] for q in dataset['queries']})==len(dataset['queries'])
    assert all(q['expectedDocumentIds'] and set(q['expectedDocumentIds'])<=ids for q in dataset['queries'])
    out=ROOT/'docs/agent-platform/evidence'/('retrieval-eval-'+uuid4().hex[:12]);out.mkdir()
    receipt={'datasetVersion':dataset['version'],'datasetSha256':hashlib.sha256(raw).hexdigest(),
             'scope':dataset['scope'],'thresholds':dataset['thresholds'],'topK':dataset['topK'],'queries':[], 'status':'running'}
    def save():(out/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
    save()
    try:
        with httpx.Client(base_url=args.api,trust_env=False,timeout=180) as client:
            def call(method,path,**kw):
                r=client.request(method,path,**kw);r.raise_for_status();return r.json()['data']
            token=os.environ.get('QUALITY_API_TOKEN')
            if args.local_acceptance_login:
                if args.api!='http://127.0.0.1:8001/api/v1':raise ValueError('Local credentials cannot be sent to another endpoint')
                credentials=json.loads((ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform/credentials.json').read_text())
                token=call('POST','/auth/login',json={'email':credentials['email'],'password':credentials['password']})['accessToken']
            if not token:raise ValueError('QUALITY_API_TOKEN required')
            client.headers.update({'Authorization':'Bearer '+token,'X-Project-Id':args.project})
            kb=call('POST','/knowledge',json={'name':dataset['version']+'-'+uuid4().hex[:6],'description':dataset['scope']})
            receipt['kbId']=kb['id'];doc_map={}
            for doc in dataset['documents']:
                saved=call('POST','/knowledge/docs',data={'kbId':kb['id']},files={'file':(doc['filename'],doc['content'].encode(),'text/markdown')})
                doc_map[doc['id']]=saved['id']
            receipt['documentMap']=doc_map;save()
            job=call('POST','/knowledge/'+kb['id']+'/index');deadline=time.monotonic()+300
            while job['runtime']['status'] not in {'completed','failed','cancelled'} and time.monotonic()<deadline:
                time.sleep(1);job=call('GET','/tasks/'+job['id'])
            receipt['indexTask']=job;save()
            if job['runtime']['status']!='completed':raise RuntimeError('Real index did not publish')
            reverse={v:k for k,v in doc_map.items()}
            for query in dataset['queries']:
                started=time.monotonic()
                hits=call('POST','/knowledge/recall',json={'kbId':kb['id'],'query':query['query'],'mode':'hybrid','topK':dataset['topK'],'rerank':False})
                ranked=[reverse.get(h['docId'],'unknown') for h in hits]
                expected=set(query['expectedDocumentIds']);matched=expected.intersection(ranked)
                ranks=[i for i,d in enumerate(ranked,1) if d in expected]
                receipt['queries'].append({'id':query['id'],'query':query['query'],'expected':sorted(expected),'actual':ranked,
                    'recall':len(matched)/len(expected),'reciprocalRank':1/min(ranks) if ranks else 0,
                    'durationMs':round((time.monotonic()-started)*1000),'sources':[{'id':h['id'],'docId':h['docId'],'sha256':h['sourceSha256']} for h in hits]})
                save()
            n=len(receipt['queries'])
            receipt['metrics']={'recallAtK':sum(q['recall'] for q in receipt['queries'])/n,
                                'mrrAtK':sum(q['reciprocalRank'] for q in receipt['queries'])/n,
                                'queries':n,'documents':len(doc_map)}
            receipt['status']='passed' if all(receipt['metrics'][k]>=v for k,v in dataset['thresholds'].items()) else 'blocked'
            save();print(json.dumps({'status':receipt['status'],'metrics':receipt['metrics'],'evidence':str(out)},ensure_ascii=False))
            return 0 if receipt['status']=='passed' else 1
    except Exception as exc:
        receipt.update(status='error',error=type(exc).__name__+': '+str(exc)[:300]);save();raise

if __name__=='__main__':raise SystemExit(main())
