"""Execute a previously validated synthetic prepared object in the isolated acceptance environment."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
import uuid

import httpx

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('acceptance', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

from app.db import SessionLocal
from app.runtime.models import Run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepared', required=True)
    parser.add_argument('--base-run', default='QX-abf8664f5ee645b19eb7add4f1d06080')
    args = parser.parse_args()
    import os
    response = httpx.post(acceptance.API_ROOT + '/auth/login', json={
        'email': 'zhangwei@corp.com', 'password': os.environ['SEED_ADMIN_PASSWORD']}, timeout=30)
    response.raise_for_status()
    token = response.json()['data']['accessToken']
    acceptance._SECRET_VALUES.append(token)
    platform = acceptance.Platform(token)
    run_id = None
    try:
        with SessionLocal() as db:
            base = db.get(Run, args.base_run)
            if not base or base.output.get('finalStatus') != 'PASS':
                raise ValueError('base environment must belong to a real synthetic PASS')
            environment_id = base.environment['id']
        run = platform.request('POST', '/automation/runs', {'preparedId': args.prepared,
            'environmentId': environment_id, 'idempotencyKey': uuid.uuid4().hex})
        run_id = run['id']
        acceptance.run_worker('mapped-prepare', run_id)
        current = acceptance.wait_for(platform, run_id, {'waiting_approval'}, 180)
        if current['status'] != 'waiting_approval':
            raise RuntimeError('mapped run did not reach approval: ' + current.get('error', ''))
        manifest = next(a for a in current['artifacts'] if a['name'] == 'execution-manifest.json')
        platform.request('POST', f'/runtime/runs/{run_id}/review', {'decision': 'approved',
            'note': 'Current task authorized isolated synthetic acceptance; model selected actions only, all 13 independent assertions retained.',
            'manifestSha256': manifest['sha256']})
        acceptance.run_worker('mapped-execute', run_id)
        current = acceptance.wait_for(platform, run_id, {'completed'}, 240)
        hashes = platform.download_evidence(run_id, current)
        acceptance.save_json(acceptance.EVIDENCE / f'automation-run-{run_id}.json', acceptance.safe(current))
        summary = {'runId': run_id, 'status': current['status'], 'finalStatus': current.get('output', {}).get('finalStatus'),
            'counts': current.get('output', {}).get('counts'), 'usage': current.get('output', {}).get('usage'),
            'evidenceHashes': hashes, 'preparedId': args.prepared}
        acceptance.save_json(acceptance.EVIDENCE / f'model-execution-{run_id}.json', summary)
        print(json.dumps(summary, ensure_ascii=False))
        return 0 if summary['finalStatus'] == 'PASS' else 1
    except Exception:
        if run_id:
            current = platform.request('GET', f'/runtime/runs/{run_id}')
            acceptance.save_json(acceptance.EVIDENCE / f'model-execution-{run_id}-failure.json', acceptance.safe(current))
        raise
    finally:
        platform.close()


if __name__ == '__main__':
    sys.exit(main())
