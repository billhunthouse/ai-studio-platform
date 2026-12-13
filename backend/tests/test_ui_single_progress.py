"""Single UI process APIs use project gates and real callback-backed task snapshots."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app import task_runner, tasks, ui_media, ui_single_runner as single
from app.store import store


@pytest.fixture
def case(app_client):
    key = 'UI-' + uuid4().hex
    item = {'id': key, 'projectId': 'ecommerce', 'title': 'isolated progress contract',
            'module': 'process-contract', 'steps': ['等待 1 毫秒', '等待 1 毫秒', '等待 1 毫秒'],
            'expected': '', 'version': 'v1', 'status': '草稿'}
    store.put('testCases', key, item)
    yield item
    store.delete('testCases', key)


@pytest.fixture
def queued(monkeypatch):
    calls = []

    def dispatch(pid, name, type_, trigger, **kwargs):
        calls.append(kwargs)
        return tasks.create(pid, name, type_, trigger, **kwargs)

    monkeypatch.setattr(task_runner, 'dispatch', dispatch)
    return calls


def test_same_key_and_active_case_do_not_dispatch_twice(case, queued):
    key = uuid4().hex
    first = single.start_job('ecommerce', case['id'], 300, False, key, 'test')
    assert first['status'] == 'queued' and first['completed'] == 0
    assert all(step['status'] == 'pending' for step in first['steps'])
    again = single.start_job('ecommerce', case['id'], 300, False, key, 'test')
    alias = uuid4().hex
    another = single.start_job('ecommerce', case['id'], 300, False, alias, 'test')
    assert first['jobId'] == again['jobId'] == another['jobId']
    assert len(queued) == 1
    recovered = single.latest_job(case['id'], 'ecommerce', alias)
    assert recovered['jobId'] == first['jobId']
    assert recovered['idempotencyKey'] == key
    assert recovered['lookupIdempotencyKey'] == alias
    assert single.latest_job(case['id'], 'ecommerce', 'absent-key') is None
    with pytest.raises(HTTPException) as error:
        single.start_job('ecommerce', case['id'], 500, False, key, 'test')
    assert error.value.status_code == 409


def test_concurrent_start_uses_database_admission_lock(case, queued):
    barrier = Barrier(2)

    def start(_):
        barrier.wait(timeout=5)
        return single.start_job('ecommerce', case['id'], 300, False, uuid4().hex, 'test')

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(start, range(2)))
    assert results[0]['jobId'] == results[1]['jobId']
    assert len(queued) == 1


def test_project_and_kind_filter_and_api_gates(case, queued, app_client, admin_headers):
    body = {'caseId': case['id'], 'idempotencyKey': uuid4().hex}
    assert app_client.post('/api/v1/ui/run-one/start', json=body).status_code == 401
    response = app_client.post('/api/v1/ui/run-one/start', json=body, headers=admin_headers)
    assert response.status_code == 200, response.text
    job = response.json()['data']
    path = '/api/v1/ui/run-one/status/' + job['jobId']
    assert app_client.get(path, headers={**admin_headers, 'X-Project-Id': 'payment'}).status_code == 404
    assert app_client.get(path, headers=admin_headers).json()['data']['caseId'] == case['id']
    other = tasks.create('ecommerce', 'Other kind', 'test', 'test', kind='other')
    assert app_client.get('/api/v1/ui/run-one/status/' + other['id'], headers=admin_headers).status_code == 404
    missing = app_client.get('/api/v1/ui/run-one/latest/' + case['id'] + '?idempotencyKey=absent-key', headers=admin_headers)
    assert missing.status_code == 200 and missing.json()['data'] is None


def test_governed_and_write_cases_fail_before_dispatch(case, queued):
    governed = {**case, 'source': 'authorized-acceptance-fixture'}
    store.put('testCases', case['id'], governed)
    with pytest.raises(HTTPException):
        single.start_job('ecommerce', case['id'], 300, False, uuid4().hex, 'test')
    store.put('testCases', case['id'], {**case, 'title': '下单流程'})
    with pytest.raises(HTTPException) as error:
        single.start_job('ecommerce', case['id'], 300, False, uuid4().hex, 'test')
    assert error.value.status_code == 409
    assert not queued


@pytest.mark.parametrize('state', [tasks.STATUS_FAILED, tasks.STATUS_PAUSED])
def test_interruption_preserves_completed_steps_and_marks_remaining_not_run(case, queued, state):
    job = single.start_job('ecommerce', case['id'], 300, False, uuid4().hex, 'test')
    task = tasks.get('ecommerce', job['jobId'])
    steps = deepcopy(task['payload']['steps'])
    steps[0]['status'] = 'passed'; steps[1]['status'] = 'running'
    task.update(status=state, result='服务重启中断' if state == tasks.STATUS_FAILED else '用户已暂停',
                runtime={'stage': 'step_start', 'currentStep': 2, 'steps': steps})
    store.put('tasks', task['id'], task)
    snapshot = single.job_status(job['jobId'], 'ecommerce')
    assert snapshot['status'] == ('failed' if state == tasks.STATUS_FAILED else 'cancelled')
    assert [step['status'] for step in snapshot['steps']] == ['passed', 'not_run', 'not_run']
    assert snapshot['completed'] == 1 and snapshot['result'] is None


def test_process_payload_keeps_fill_secrets_encrypted(case, queued):
    store.put('testCases', case['id'], {**case, 'steps': ['输入 任意字段 synthetic-private-value']})
    snapshot = single.start_job('ecommerce', case['id'], 300, False, uuid4().hex, 'test')
    task = tasks.get('ecommerce', snapshot['jobId'])
    assert 'synthetic-private-value' not in str(task)
    assert 'synthetic-private-value' not in str(snapshot)
    assert snapshot['steps'][0]['raw'] == '填写输入（值已隐藏）'


def test_core_merges_last_run_without_overwriting_user_edits(case, monkeypatch, tmp_path):
    from app import ui_single_execution as core

    class Pool:
        def __init__(self, **kwargs): pass
        def close(self): pass

    def run(ir, **kwargs):
        store.put('testCases', case['id'], {**case, 'title': 'User edit during execution'})
        return {'verdict': '失败', 'steps': [{'index': 1, 'raw': 'step', 'keyword': 'wait', 'status': 'failed', 'detail': 'failed'}],
                'assertions': 0, 'assertionsPassed': 0, 'durationMs': 10, 'media': {}, 'finalUrl': ''}

    monkeypatch.setattr(core, 'BrowserPool', Pool)
    monkeypatch.setattr(core, 'run_compiled', run)
    monkeypatch.setattr(ui_media, 'MEDIA_ROOT', tmp_path)
    result = single.run_one(case['id'], 'ecommerce')
    saved = store.get('testCases', case['id'], 'ecommerce')
    assert saved['title'] == 'User edit during execution'
    assert saved['lastRun']['runId'] == result['runId']
    assert result['verdict'] == '失败'
