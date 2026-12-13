"""Verify existing trace APIs against this task's isolated synthetic graph only."""
import importlib.util
import json
import os
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('trace_acceptance', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()
PID = 'trace-workspace-e2e'
REQ = 'REQ-TRACE-WORKSPACE'
PAGE = 'page:trace-workspace-e2e:orders'


def main():
    with httpx.Client(base_url=acceptance.API_ROOT, timeout=20) as client:
        login = client.post('/auth/login', json={
            'email': 'zhangwei@corp.com', 'password': os.environ['SEED_ADMIN_PASSWORD']})
        login.raise_for_status()
        client.headers.update({'Authorization': 'Bearer ' + login.json()['data']['accessToken'],
                               'X-Project-Id': PID})

        def request(method, path, body=None):
            response = client.request(method, path, json=body)
            response.raise_for_status()
            return response.json()['data']

        before = request('GET', '/trace/overview')
        search = request('GET', '/trace/search?q=追踪验收订单页&entity_type=page')
        assert any(hit['id'] == PAGE for hit in search['hits'])
        assert all(hit['type'] == 'page' for hit in search['hits'])
        relation_path = f'/trace/relations?entity_type=requirement&entity_id={REQ}&direction=forward&status=all'
        relations = request('GET', relation_path)['items']
        existing = next((item for item in relations if item['dst']['id'] == PAGE), None)
        if existing is None:
            created = request('POST', '/trace/relations', {
                'src_type': 'requirement', 'src_id': REQ, 'rel_type': 'SPLITS_INTO',
                'dst_type': 'page', 'dst_id': PAGE,
                'note': '当前任务隔离合成验收：该页面承载只读订单查询，验证追踪关联刷新。'})
            relation_id = created['relationId']
        else:
            assert existing['status'] == 'confirmed'
            relation_id = existing['relationId']
        linked = request('GET', '/trace/overview')
        row = next(item for item in request('GET', '/trace/matrix')['rows'] if item['id'] == REQ)
        assert row['coverage'] == 100 and row['missing'] == []
        assert all(row[key] == 1 for key in ('page', 'api', 'code_artifact', 'table'))
        chain = request('GET', f'/trace/impact/forward?entity_type=requirement&entity_id={REQ}&max_hops=5')
        assert {'page', 'api', 'code_artifact', 'table'} <= {item['type'] for item in chain['items']}
        stale = request('GET', '/trace/relations/pending?status=stale')['items']
        for item in stale:
            denied = client.post(f"/trace/relations/{item['relationId']}/confirm", headers={'X-Project-Id': 'ecommerce'})
            assert denied.status_code == 404
            request('POST', f"/trace/relations/{item['relationId']}/confirm")
        assert request('GET', '/trace/overview')['staleRelationCount'] == 0
        pending = request('GET', '/trace/relations/pending?status=proposed')['items']
        if pending:
            confirmed = request('POST', '/trace/relations/batch-confirm', {'ids': [item['relationId'] for item in pending]})
            assert confirmed['confirmed'] == len(pending)
        final = request('GET', '/trace/overview')
        assert final['pendingRelationCount'] == 0
        assert final['linkedRate'] == final['coverageRate'] == 1
        receipt = {'projectId': PID, 'status': 'VERIFIED', 'relationId': relation_id,
            'before': before, 'afterLink': linked, 'final': final,
            'requirementMatrixRow': row, 'chainLayers': sorted({item['type'] for item in chain['items']}),
            'staleConfirmed': len(stale), 'pendingConfirmed': len(pending),
            'applicationModelCalls': 0, 'applicationModelTokens': 0,
            'note': '真实API与数据库，全部为专用合成追踪数据；不是业务功能或测试PASS证明。'}
        acceptance.save_json(acceptance.EVIDENCE / 'trace-workspace-live-receipt.json', receipt)
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
