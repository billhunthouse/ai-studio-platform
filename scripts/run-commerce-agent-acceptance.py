"""Run the authorized local Commerce/Agent/platform acceptance with task-owned data.

Only replaces the specifically observed local API/Agent PIDs supplied on the CLI.
Does not touch the other acceptance worker or Java database contents directly.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from uuid import uuid4

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'
AGENT = Path('/Users/imac/Desktop/shang-pivot/agent_service')
TASK = ROOT / '.planning/2026-12-13-ecommerce-llm-independent-evaluation'
PROCESSES = TASK / 'acceptance-processes.json'
REFERENCE = TASK / 'evaluation-run.json'


def listener(port):
    result = subprocess.run(['lsof', '-t', f'-iTCP:{port}', '-sTCP:LISTEN'], capture_output=True, text=True)
    return result.stdout.strip()


def stop_port(port, expected_pid, signature):
    actual = listener(port)
    assert actual == str(expected_pid), f'Port {port} changed ownership; refusing to stop'
    command = subprocess.check_output(['ps', '-p', actual, '-o', 'args='], text=True)
    assert signature in command, 'Process command does not match expected service'
    os.kill(expected_pid, signal.SIGTERM)
    until = time.monotonic() + 15
    while listener(port):
        if time.monotonic() > until:
            raise RuntimeError(f'Port {port} did not stop')
        time.sleep(.2)


def start(command, cwd, env, log_name):
    with (TASK / log_name).open('ab') as output:
        return subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=output, stderr=output, start_new_session=True)


def ready(url, process, predicate=lambda body: True, seconds=40):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if process.poll() is not None:
            raise RuntimeError(f'Service exited with code {process.returncode}')
        try:
            response = httpx.get(url, timeout=3, trust_env=False)
            if response.status_code == 200 and predicate(response.json()):
                return response.json()
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(.4)
    raise RuntimeError('Service readiness deadline exceeded')


def save(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, default=str)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--api-pid', type=int, required=True)
    parser.add_argument('--agent-pid', type=int, required=True)
    args = parser.parse_args()
    assert BACKEND.is_dir() and AGENT.is_dir()
    if PROCESSES.exists():
        previous = json.loads(PROCESSES.read_text())
        worker_pid = previous.get('workerPid')
        if worker_pid:
            process = subprocess.run(['ps', '-p', str(worker_pid), '-o', 'args='], capture_output=True, text=True)
            if process.stdout.strip():
                raise RuntimeError('Previous task worker is still running; inspect it before another acceptance')
    stop_port(8000, args.api_pid, 'uvicorn app.main:app')
    stop_port(8088, args.agent_pid, 'app.main:create_app')
    api_env = {**os.environ, **{k: v for k, v in dotenv_values(BACKEND / '.env').items() if v is not None}}
    assert '/ai_test_platform' in api_env['DATABASE_URL'] and '127.0.0.1:55432/' in api_env['DATABASE_URL']
    api_env.update(AGENT_SERVICE_URL='http://127.0.0.1:8088', AGENT_SERVICE_TIMEOUT_SECONDS='120')
    agent_env = {**os.environ, **{k: v for k, v in dotenv_values(AGENT / '.env').items() if v is not None}}
    agent_process = start([str(AGENT / '.venv/bin/python'), '-m', 'uvicorn', 'app.main:create_app', '--factory',
                           '--host', '127.0.0.1', '--port', '8088', '--no-access-log'], AGENT, agent_env, 'agent-service.log')
    api_process = start([str(BACKEND / '.venv/bin/python'), '-m', 'uvicorn', 'app.main:app',
                         '--host', '0.0.0.0', '--port', '8000', '--log-level', 'warning'], BACKEND, api_env, 'platform-backend.log')
    save(PROCESSES, {'apiPid': api_process.pid, 'agentPid': agent_process.pid})
    health = ready('http://127.0.0.1:8088/health', agent_process,
                   lambda value: value['data']['ready'] and value['data']['rag']['ready'])
    ready('http://127.0.0.1:8000/openapi.json', api_process)
    print(json.dumps({'apiPid': api_process.pid, 'agentPid': agent_process.pid,
                      'model': health['data']['llm']['model'], 'rag': health['data']['rag']}, ensure_ascii=False), flush=True)
    # Warm the configured local embedding before the time-sensitive synthetic order is created.
    with httpx.Client(timeout=90, trust_env=False) as warm:
        r = warm.post(agent_env['AGENT_EMBEDDING_BASE_URL'].rstrip('/') + '/embeddings',
                      json={'model': agent_env['AGENT_EMBEDDING_MODEL'], 'input': ['平台退货政策']})
        r.raise_for_status()
        assert len(r.json()['data']) == 1
    subprocess.run([str(BACKEND / '.venv/bin/python'), str(ROOT / 'scripts/prepare-commerce-agent-fixture.py'), '--order'], check=True)
    account = json.loads((TASK / 'platform-fixture.json').read_text())
    commerce = json.loads((TASK / 'commerce-fixture.json').read_text())
    worker_env = {**api_env, 'COMMERCE_SERVICE_URL': 'http://127.0.0.1:8086/api',
                  'COMMERCE_EVAL_PROJECT_ID': account['projectId'],
                  'COMMERCE_EVAL_CUSTOMER_ID': commerce['accounts'][0]['customerId'],
                  'COMMERCE_EVAL_BEARER_TOKEN': commerce['accounts'][0]['token'],
                  'COMMERCE_EVAL_ORDER_ID': commerce['orderId']}
    worker = start([str(BACKEND / '.venv/bin/python'), '-m', 'app.runtime.worker'], BACKEND, worker_env, 'platform-worker.log')
    save(PROCESSES, {'apiPid': api_process.pid, 'agentPid': agent_process.pid, 'workerPid': worker.pid})
    with httpx.Client(base_url='http://127.0.0.1:8000/api/v1', timeout=20, trust_env=False) as client:
        login = client.post('/auth/login', json={'email': account['email'], 'password': account['password']})
        login.raise_for_status()
        client.headers.update({'Authorization': 'Bearer ' + login.json()['data']['accessToken'], 'X-Project-Id': account['projectId']})
        catalog = client.get('/agent-eval/datasets')
        catalog.raise_for_status()
        dataset = catalog.json()['data']['items'][0]
        created = client.post('/agent-eval/evaluations', json={'datasetId': dataset['id'], 'idempotencyKey': 'live-' + uuid4().hex})
        created.raise_for_status()
        run_id = created.json()['data']['id']
        save(REFERENCE, {'projectId': account['projectId'], 'runId': run_id,
                         'datasetVersion': dataset['version'], 'sha256': dataset['sha256'], 'orderId': commerce['orderId']})
        print(json.dumps({'runId': run_id, 'planned': dataset['caseCount'], 'workerPid': worker.pid}), flush=True)
        until, previous = time.monotonic() + 900, None
        while time.monotonic() < until:
            current = client.get('/agent-eval/runs/' + run_id)
            current.raise_for_status()
            run = current.json()['data']
            cases = [a for a in run['artifacts'] if a['kind'] == 'commerce-agent-case']
            state = (run['status'], len(cases))
            if state != previous:
                print(json.dumps({'status': state[0], 'savedCases': state[1]}, ensure_ascii=False), flush=True)
                previous = state
            if run['status'] in {'completed', 'failed', 'cancelled'}:
                report = run['output']
                save(TASK / 'latest-evaluation-report.json', report)
                print(json.dumps({'runId': run_id, 'status': run['status'], 'verdict': report.get('verdict'),
                                  'planned': report.get('planned'), 'executed': report.get('executed'),
                                  'levels': report.get('levels'), 'error': run.get('error')}, ensure_ascii=False), flush=True)
                return
            if worker.poll() is not None:
                raise RuntimeError('Evaluation worker exited while run was active')
            time.sleep(3)
    raise RuntimeError('Acceptance polling deadline; run was not automatically cancelled')


if __name__ == '__main__':
    main()
