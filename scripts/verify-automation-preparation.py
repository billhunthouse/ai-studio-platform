"""Verify source preparation against the existing authorized isolated fixture only."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('acceptance_preparation', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

from sqlalchemy import select
from app.db import SessionLocal
from app.models import Document
from app.runtime.models import Run, Task
from app.runtime.service import digest

BASE_RUN = 'QX-abf8664f5ee645b19eb7add4f1d06080'


def business_snapshot():
    with SessionLocal() as db:
        return digest([(row.collection, row.doc_id, row.data) for row in db.scalars(
            select(Document).where(Document.collection != 'audits').order_by(Document.collection, Document.doc_id))])


def main():
    with SessionLocal() as db:
        base = db.get(Run, BASE_RUN)
        if not base or base.output.get('finalStatus') != 'PASS':
            raise RuntimeError('Existing authorized fixture PASS is required')
        task = db.get(Task, base.task_id)
        original = task.request['prepared']
        case = original['caseSnapshot']
        if case.get('status') != 'authorized_fixture' or not case.get('automationIntent'):
            raise RuntimeError('Only an existing authorized fixture with explicit intent is permitted')
        draft = next((row.data for row in db.scalars(select(Document).where(
            Document.collection == 'testCases', Document.data['projectId'].astext == 'ecommerce'))
            if row.data.get('status') == '待评审' and row.data.get('source') != 'authorized-acceptance-fixture'), None)
        if not draft:
            raise RuntimeError('An existing unreviewed ordinary case is required for the blocking check')
    response = httpx.post(acceptance.API_ROOT + '/auth/login', json={
        'email': 'zhangwei@corp.com', 'password': os.environ['SEED_ADMIN_PASSWORD']}, timeout=30)
    response.raise_for_status()
    token = response.json()['data']['accessToken']
    acceptance._SECRET_VALUES.append(token)
    platform = acceptance.Platform(token)
    try:
        before = business_snapshot()
        blocked = platform.request('POST', '/automation/preview', {'caseId': draft['id']})
        assert blocked['status'] == 'NEEDS_REVIEW' and 'script' not in blocked
        assert any(gap['code'] == 'CASE_REVIEW_REQUIRED' for gap in blocked['gaps'])
        body = {'caseId': case['id'], 'packageId': original['packageId'], 'oracleIds': original['oracleIds'],
                'testData': original['ir']['test_data'], 'credentialRef': original['ir']['execution_policy']['credential_ref'],
                'intent': case['automationIntent']}
        preview = platform.request('POST', '/automation/preview', body)
        assert preview['status'] == 'READY', preview.get('gaps')
        assert business_snapshot() == before, 'Preview changed non-audit documents'
        assert preview['usage'] == {'calls': 0, 'inputTokens': 0, 'outputTokens': 0}
        frozen = platform.request('POST', '/automation/prepare', body)
        script = platform.request('GET', f"/automation/prepared/{frozen['id']}/script")
        assert frozen['irHash'] == preview['irHash'] and script['sha256'] == preview['scriptHash']
        assert digest(script['source'].encode()) == script['sha256']
        assert frozen['caseSnapshot'] == case
        assert len(frozen['ir']['assertions']) == 13
        result = {'status': 'VERIFIED_PREPARATION', 'baseRunId': BASE_RUN, 'caseId': case['id'],
            'ordinaryCaseId': draft['id'], 'ordinaryCaseStatus': blocked['status'],
            'ordinaryCaseGaps': blocked['gaps'], 'previewBusinessDataUnchanged': True,
            'preparedId': frozen['id'], 'irHash': frozen['irHash'], 'scriptHash': script['sha256'],
            'assertionCount': 13, 'usage': preview['usage'], 'executionVerified': False,
            'note': 'Preparation and script access verified; no ordinary case approval or Runtime execution performed.'}
        acceptance.save_json(acceptance.EVIDENCE / ('preparation-live-' + str(time.time_ns()) + '.json'), result)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    finally:
        platform.close()


if __name__ == '__main__':
    sys.exit(main())
