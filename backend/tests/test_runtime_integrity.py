"""Counterexamples for false completion; does not substitute for live acceptance."""
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4
import importlib.util
from pathlib import Path
import pytest
from app.runtime.evaluation import evaluate
from app.runtime import service
from app.runtime.models import Run
from app.db import SessionLocal
BASE = '/api/v1/runtime'


def request_data(client, headers):
    response = client.post(BASE + '/environments', headers=headers, json={
        'name': 'integrity fixture', 'apiUrl': 'http://127.0.0.1:8086', 'webUrl': 'http://127.0.0.1:5274'})
    assert response.status_code == 200, response.text
    return {'environmentId': response.json()['data']['id'], 'requirement': '检查商品接口业务码，所有请求均为只读',
            'mode': 'rules', 'capabilities': ['api'], 'apiCases': [{'id': 'products', 'title': '商品接口',
            'path': '/api/products', 'assertions': [{'path': 'code', 'expected': 0}]}]}


def state():
    return {'plan': {'capabilities': ['api', 'security']},
            'design': {'apiCases': [{'id': 'a'}, {'id': 'b'}], 'webCases': []},
            'execution': {'exitCode': 0, 'results': [
                {'id': 'a', 'kind': 'api', 'outcome': 'passed'},
                {'id': 'b', 'kind': 'api', 'outcome': 'passed'}]},
            'toolResults': [{'id': 'security', 'kind': 'security', 'outcome': 'passed'}],
            'review': {'status': 'pass'}, 'approval': {'decision': 'approved'}}


def test_evaluation_requires_exact_plan_and_zero_exit():
    original = state()
    assert evaluate(original)['verdict'] == 'pass'
    mutants = []
    s = deepcopy(original); s['execution']['results'][1]['id'] = 'a'; mutants.append(s)
    s = deepcopy(original); s['execution']['results'][1]['id'] = 'other'; mutants.append(s)
    s = deepcopy(original); s['execution']['results'][0]['kind'] = 'web'; mutants.append(s)
    s = deepcopy(original); s['execution']['exitCode'] = 2; mutants.append(s)
    s = deepcopy(original); s['toolResults'] = []; mutants.append(s)
    s = deepcopy(original); s['execution']['results'][0]['outcome'] = 'skipped'; mutants.append(s)
    s = deepcopy(original); s['approval'] = {}; mutants.append(s)
    s = deepcopy(original); s['unverified'] = ['missing evidence']; mutants.append(s)
    for changed in mutants:
        report = evaluate(changed)
        assert report['verdict'] == 'block', changed
        assert report['planned'] == 3
        assert report['executionRate'] <= 100
        assert report['integrityIssues']


def test_empty_execution_is_not_a_pass():
    s = state(); s['design']['apiCases'] = []; s['plan']['capabilities'] = []
    s['execution']['results'] = []; s['toolResults'] = []
    assert evaluate(s)['verdict'] == 'block'
    assert evaluate(s)['passRate'] is None


def test_workflow_failure_is_failed_in_task_center(app_client, admin_headers):
    response = app_client.post('/api/v1/workflows/run', headers=admin_headers, json={
        'name': 'integrity-' + uuid4().hex, 'nodes': [{'id': 'bad', 'type': '不存在的节点', 'label': 'bad'}]})
    assert response.status_code == 200, response.text
    assert response.json()['data']['status'] == '失败'
    tasks = app_client.get('/api/v1/tasks', headers=admin_headers).json()['data']
    matching = next(t for t in tasks if t['name'] == response.json()['data']['workflow'])
    assert matching['status'] == '失败'


def test_runtime_visible_and_cancellation_is_authoritative(app_client, admin_headers):
    run = app_client.post(BASE + '/runs', headers=admin_headers, json={
        'idempotencyKey': uuid4().hex, 'request': request_data(app_client, admin_headers)}).json()['data']
    tasks = app_client.get('/api/v1/tasks', headers=admin_headers).json()['data']
    item = next(t for t in tasks if t['id'] == run['id'])
    assert item['kind'] == 'quality-runtime'
    assert item['runtime']['status'] == 'queued' and item['progress'] == 0
    assert app_client.post('/api/v1/tasks/' + run['id'] + '/finish', headers=admin_headers,
                           json={'ok': True}).status_code == 404
    app_client.post(BASE + '/runs/' + run['id'] + '/cancel', headers=admin_headers)
    task = next(t for t in app_client.get('/api/v1/tasks', headers=admin_headers).json()['data'] if t['id'] == run['id'])
    assert task['runtime']['status'] == 'cancelled'


def test_expired_lease_does_not_replay_side_effects(app_client, admin_headers):
    run = app_client.post(BASE + '/runs', headers=admin_headers, json={
        'idempotencyKey': uuid4().hex, 'request': request_data(app_client, admin_headers)}).json()['data']
    with SessionLocal() as db:
        row = db.get(Run, run['id']); row.status = 'running'; row.worker_id = 'lost'
        row.lease_until = service.now() - timedelta(seconds=1); db.commit()
    claimed = service.claim('replacement')
    assert claimed != run['id']
    with SessionLocal() as db:
        row = db.get(Run, run['id']); assert row.status == 'failed'; assert row.finished_at
    assert not service.heartbeat(run['id'], 'lost')
    with pytest.raises(RuntimeError): service.check_cancel(run['id'])


def test_runner_capture_substitution_preserves_body_types():
    path = Path(__file__).resolve().parents[2] / 'deploy/runner/harness.py'
    spec = importlib.util.spec_from_file_location('isolated_harness_test', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    module.VALUES.update({'quantity': 2, 'token': 'test-value'})
    assert module.substitute({'quantity': '{{quantity}}'}) == {'quantity': 2}
    assert module.substitute('Bearer {{token}}') == 'Bearer test-value'


def test_quality_registration_preserves_runtime_block(app_client, admin_headers):
    run = app_client.post(BASE + '/runs', headers=admin_headers, json={
        'idempotencyKey': uuid4().hex, 'request': request_data(app_client, admin_headers)}).json()['data']
    with SessionLocal() as db:
        row = db.get(Run, run['id']); row.status = 'completed'
        row.output = {'verdict': 'block', 'integrityIssues': ['执行器退出码2'],
                      'results': [{'id': 'products', 'kind': 'api', 'outcome': 'passed'}]}
        db.commit()
    response = app_client.post(BASE + '/runs/' + run['id'] + '/quality-report', headers=admin_headers)
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert result['provenance']['verified'] is True
    assert result['result']['status'] == 'block'
    assert any(f['rule'] == 'execution-integrity' for f in result['result']['findings'])


def test_response_path_is_not_http_route():
    from pydantic import ValidationError
    from app.runtime.contracts import Assertion
    with pytest.raises(ValidationError): Assertion(path='/api/products', expected={'code': 0})
    assert Assertion(path='data.records.0.id').path == 'data.records.0.id'


def test_runner_records_missing_capture_as_error(tmp_path):
    import json
    path = Path(__file__).resolve().parents[2] / 'deploy/runner/harness.py'
    spec = importlib.util.spec_from_file_location('capture_failure_harness', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    module.OUTPUT = tmp_path
    with pytest.raises(AssertionError):
        module.api({'id':'dependent','title':'Dependency missing','path':'/orders/{{order}}',
                    'method':'GET','status':200,'assertions':[{'path':'code','operator':'equals','expected':0}]})
    result = json.loads((tmp_path/'results.jsonl').read_text())
    assert result['outcome'] == 'error' and result['id'] == 'dependent'
    assert 'KeyError' in result['error']
