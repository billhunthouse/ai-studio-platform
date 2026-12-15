"""Allure is presentation of the independent verdict, never a second verdict source."""
import json
from uuid import uuid4

import pytest

from app.db import SessionLocal
from app.runtime import service
from app.runtime.allure_report import build_results, REPORT_NAME
from app.runtime.models import Artifact, Run, Task


@pytest.mark.parametrize('verdict,status', [('PASS', 'passed'), ('FAIL', 'failed'), ('BLOCKED', 'skipped'), ('INCONCLUSIVE', 'broken')])
def test_allure_preserves_independent_verdict(tmp_path, verdict, status):
    result = build_results(tmp_path / 'allure-results', 'run-fixture', {
        'finalStatus': verdict, 'integrityIssues': ['evidence issue'] if verdict == 'INCONCLUSIVE' else [],
        'assertionResults': [{'id': 'business-status', 'status': verdict, 'required': True,
                             'oracleId': 'approved-status', 'expected': 'PENDING_SHIP', 'actual': 'CLOSED'}]},
        {'test_id': 'order-check', 'case_version': '1', 'business_domain': 'orders'}, 10, 20, [])
    assert result['status'] == status
    assert result['steps'][0]['status'] == status
    trace = json.loads(result['steps'][0]['statusDetails']['trace'])
    assert trace['expected'] == 'PENDING_SHIP' and trace['actual'] == 'CLOSED'
    assert trace['oracleId'] == 'approved-status'
    assert len(list((tmp_path / 'allure-results').glob('*-result.json'))) == 1


def test_allure_cannot_infer_pass_without_independent_result(tmp_path):
    with pytest.raises(ValueError, match='结论缺失'):
        build_results(tmp_path, 'run', {'outcome': 'passed'}, {'test_id': 'x'}, 1, 2, [])


def test_allure_rejects_symlink_attachment(tmp_path):
    actual = tmp_path / 'actual'; actual.write_text('data')
    linked = tmp_path / 'linked'; linked.symlink_to(actual)
    with pytest.raises(ValueError, match='普通文件'):
        build_results(tmp_path / 'results', 'run', {'finalStatus': 'PASS'}, {'test_id': 'x'}, 1, 2, [(linked, 'text/plain')])


def test_project_report_access_and_hash_check(app_client, admin_headers, tmp_path):
    run_id, task_id = service.identifier('QX'), service.identifier('QT')
    path = tmp_path / 'allure.html'; path.write_text('<html><head></head><body>Allure fixture</body></html>')
    with SessionLocal.begin() as db:
        db.add(Task(id=task_id, project_id='ecommerce', idempotency_key=uuid4().hex,
                    request_hash='a'*64, request={'kind': 'automation-engine'}, created_by='U-001'))
        db.flush()
        db.add(Run(id=run_id, task_id=task_id, project_id='ecommerce', graph_version='a'*64,
                   environment={}, status='completed', output={'finalStatus': 'PASS'}))
        db.flush()
        db.add(Artifact(id=service.identifier('QA'), run_id=run_id, project_id='ecommerce', name=REPORT_NAME,
            kind='allure-report', content={}, path=str(path), sha256=service.digest(path.read_bytes()), provenance={}))
    url = f'/api/v1/runtime/runs/{run_id}/allure/report'
    assert app_client.get(url).status_code == 401
    other = {**admin_headers, 'X-Project-Id': 'payment'}
    assert app_client.get(url, headers=other).status_code == 404
    response = app_client.get(url, headers=admin_headers)
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/html')
    assert 'sandbox allow-scripts' in response.headers['content-security-policy']
    assert 'no-store' in response.headers['cache-control']
    path.write_text('modified report')
    assert app_client.get(url, headers=admin_headers).status_code == 409
