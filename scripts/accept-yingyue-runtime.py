#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Real platform execution against task-owned yingyue API. No business mutations."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import time
from uuid import uuid4
import httpx

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.planning/2026-12-06-agent-platform-acceptance'


def main():
    trial = ROOT / 'docs/agent-platform/evidence' / ('yingyue-runtime-' + uuid4().hex[:12])
    trial.mkdir()
    receipt = {'target': '/Users/imac/Downloads/yingyue-cloud', 'status': 'running', 'checks': [],
               'scope': 'Anonymous tenant non-disclosure and unauthenticated order denial; not complete commerce acceptance'}
    target_build = json.loads((STATE / 'yingyue/receipt.json').read_text())
    receipt['targetBuild'] = target_build
    def save():
        (trial / 'receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
    save()
    credentials = json.loads((STATE / 'platform/credentials.json').read_text())
    with httpx.Client(base_url='http://127.0.0.1:8001/api/v1', trust_env=False, timeout=30) as client:
        def call(method, path, body=None):
            response = client.request(method, path, json=body)
            response.raise_for_status()
            return response.json()['data']
        token = call('POST', '/auth/login', {'email': credentials['email'], 'password': credentials['password']})['accessToken']
        client.headers.update({'Authorization': 'Bearer ' + token, 'X-Project-Id': 'ecommerce'})
        env = next((e for e in call('GET', '/runtime/environments') if e['name'] == 'yingyue-cloud 独立本地验收'), None)
        if env is None:
            env = call('POST', '/runtime/environments', {'name': 'yingyue-cloud 独立本地验收',
                'apiUrl': 'http://127.0.0.1:8088', 'webUrl': 'http://127.0.0.1:8088'})
        base = {'environmentId': env['id'],
            'sourceRefs': [{'kind': 'local-target-build', 'repository': target_build['repo'],
                'commit': target_build['commit'], 'jarSha256': target_build['jarSha256'],
                'workingTreeStatusSha256': target_build['sourceStatusSha256']}], 'mode': 'rules', 'capabilities': ['api'], 'allowWrites': False,
            'requirement': '时约云公开租户能力查询不得泄露租户目录；未登录读取管理订单必须被拒绝。仅执行本机只读API。',
            'apiCases': [
                {'id': 'tenant_privacy', 'title': '匿名租户列表不泄露目录', 'method': 'GET', 'path': '/auth/tenant/list', 'status': 200,
                 'assertions': [{'path': 'code', 'expected': 200}, {'path': 'data.voList', 'expected': []}]},
                {'id': 'orders_denied', 'title': '未登录管理订单拒绝', 'method': 'GET', 'path': '/yy/order/list', 'status': 200,
                 'assertions': [{'path': 'code', 'expected': 401}, {'path': 'data', 'expected': None}]}]}
        def wait(run_id):
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                run = call('GET', '/runtime/runs/' + run_id)
                if run['status'] in {'waiting_approval', 'completed', 'failed', 'cancelled', 'rejected'}:
                    return run
                time.sleep(1)
            raise TimeoutError('Run wait exceeded: ' + run_id)
        try:
            for name, verdict in [('access-controls', 'pass'), ('intentional-wrong-code', 'block')]:
                request = json.loads(json.dumps(base))
                if verdict == 'block':
                    request['apiCases'][0]['assertions'][0]['expected'] = -999
                run = call('POST', '/runtime/runs', {'idempotencyKey': uuid4().hex, 'request': request})
                check = {'name': name, 'runId': run['id'], 'expectedVerdict': verdict}
                receipt['checks'].append(check); save()
                print(name, run['id'], flush=True)
                run = wait(run['id'])
                assert run['status'] == 'waiting_approval', run.get('error')
                manifest = next(a for a in run['artifacts'] if a['name'] == 'execution-manifest.json')
                assert manifest['content']['environment']['apiUrl'] == 'http://127.0.0.1:8088'
                call('POST', '/runtime/runs/' + run['id'] + '/review', {
                    'manifestSha256': manifest['sha256'], 'decision': 'approved',
                    'note': '本任务本地只读验收：已核对yingyue 8088目标、两条GET和冻结清单；反例明确故意错误，管理员自审留痕'})
                run = wait(run['id'])
                (trial / (name + '.json')).write_text(json.dumps(run, ensure_ascii=False, indent=2))
                check.update(status=run['status'], actualVerdict=run['output'].get('verdict'), error=run['error']); save()
                assert run['status'] == 'completed' and run['output']['verdict'] == verdict, check
                assert run['output']['counts'].get('passed', 0) + run['output']['counts'].get('failed', 0) == 2
                folder = trial / run['id']; folder.mkdir()
                for artifact in run['artifacts']:
                    if artifact['download']:
                        response = client.get('/runtime/artifacts/' + artifact['id'] + '/download'); response.raise_for_status()
                        assert hashlib.sha256(response.content).hexdigest() == artifact['sha256']
                        (folder / Path(artifact['name']).name).write_bytes(response.content)
                print(name, verdict, flush=True)
            receipt['status'] = 'passed-for-declared-scope'
        except Exception as exc:
            receipt['status'] = 'failed'; receipt['errorType'] = type(exc).__name__
            raise
        finally:
            save()
    print(trial, flush=True)


if __name__ == '__main__':
    main()
