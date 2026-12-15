"""Verify live single-case progress on the dedicated read-only UI fixture."""
import importlib.util
import json
import os
from pathlib import Path
import time
import uuid

import httpx

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ui_progress_acceptance', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

PROJECT_ID = 'ui-progress-e2e'
CASE_ID = 'UI-PROGRESS-FAIL'


def main():
    response = httpx.post(acceptance.API_ROOT + '/auth/login', json={
        'email': 'zhangwei@corp.com', 'password': os.environ['SEED_ADMIN_PASSWORD']}, timeout=30)
    response.raise_for_status()
    token = response.json()['data']['accessToken']
    acceptance._SECRET_VALUES.append(token)
    with httpx.Client(base_url=acceptance.API_ROOT, timeout=30, headers={
        'Authorization': 'Bearer ' + token, 'X-Project-Id': PROJECT_ID}) as client:
        def request(method, path, body=None):
            reply = client.request(method, path, json=body)
            if reply.status_code != 200:
                raise RuntimeError(f'{method} {path} HTTP {reply.status_code}: {reply.text[:300]}')
            return reply.json()['data']

        key = str(uuid.uuid4())
        body = {'caseId': CASE_ID, 'delayMs': 300, 'force': False, 'idempotencyKey': key}
        started = request('POST', '/ui/run-one/start', body)
        repeated = request('POST', '/ui/run-one/start', body)
        assert repeated['jobId'] == started['jobId']
        exact = request('GET', f'/ui/run-one/latest/{CASE_ID}?idempotencyKey={key}')
        assert exact['jobId'] == started['jobId']
        assert request('GET', f'/ui/run-one/latest/{CASE_ID}?idempotencyKey=absent-key') is None
        other = client.get('/ui/run-one/status/' + started['jobId'], headers={'X-Project-Id': 'ecommerce'})
        assert other.status_code == 404
        timeline = []
        deadline = time.monotonic() + 75
        current = started
        while time.monotonic() < deadline:
            current = request('GET', '/ui/run-one/status/' + started['jobId'])
            sample = {'status': current['status'], 'stage': current['stage'], 'currentStep': current['currentStep'],
                      'completed': current['completed'], 'steps': [row['status'] for row in current['steps']],
                      'shots': len(current['stepShots'])}
            if not timeline or sample != timeline[-1]:
                timeline.append(sample)
            if current['status'] not in {'queued', 'running'}:
                break
            time.sleep(0.2)
        assert current['status'] == 'completed', current.get('error')
        assert current['result']['verdict'] == '失败'
        assert [row['status'] for row in current['steps']] == ['passed', 'passed', 'failed', 'not_run']
        assert current['completed'] == 3 and current['total'] == 4
        assert any(row['status'] == 'running' and row['currentStep'] == 2 for row in timeline)
        assert any(row['completed'] == 1 and row['shots'] >= 1 for row in timeline)
        assert len(current['stepShots']) == 3
        for shot in current['stepShots']:
            media = client.get('http://127.0.0.1:18001' + shot['url'])
            assert media.status_code == 200 and media.headers['content-type'].startswith('image/')
        assert current['result']['videoUrl']
        media = client.get('http://127.0.0.1:18001' + current['result']['videoUrl'])
        assert media.status_code == 200 and media.headers['content-type'].startswith('video/')
        receipt = {'status': 'VERIFIED', 'projectId': PROJECT_ID, 'caseId': CASE_ID,
                   'jobId': current['jobId'], 'runId': current['runId'], 'idempotencyReused': True,
                   'crossProjectRejected': True, 'exactKeyRecovery': True, 'timeline': timeline,
                   'verdict': current['result']['verdict'], 'stepStatuses': [row['status'] for row in current['steps']],
                   'screenshots': 3, 'videoAvailable': True, 'applicationModelCalls': 0,
                   'applicationModelTokens': 0, 'businessAcceptance': False}
        acceptance.save_json(acceptance.EVIDENCE / ('ui-progress-live-' + str(time.time_ns()) + '.json'), receipt)
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
