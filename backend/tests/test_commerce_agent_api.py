from __future__ import annotations

from uuid import uuid4

from app.auth import create_access_token
from app.db import SessionLocal
from app.models import Project, ProjectMember, User
from app.runtime.models import Task


def test_dataset_submission_is_idempotent_and_reports_are_project_scoped(app_client, admin_headers, monkeypatch):
    from app.agent_evaluation.schema import initialize
    from app.agent_evaluation import manifests
    from app.agent_evaluation.client import TargetClient
    from app.db import engine
    initialize(engine)  # Explicit test setup; application startup never creates these tables.
    async def health(_self):
        return {"status": "up", "ready": True,
                "deployment": {"codeSha256": "a" * 64, "promptSha256": "b" * 64, "configSha256": "c" * 64},
                "knowledgeSnapshot": {"id": "synthetic", "manifestSha256": "d" * 64}}
    monkeypatch.setattr(TargetClient, "health", health)
    monkeypatch.setattr(manifests, "frozen_snapshot", lambda: {"status": "unavailable", "model": None})
    headers = {**admin_headers, 'X-Project-Id': 'ecommerce'}
    target = app_client.post('/api/v1/agent-eval/targets', headers=headers, json={
        'name': 'Synthetic target', 'agentUrl': 'http://127.0.0.1:8991',
        'commerceUrl': 'http://127.0.0.1:8992/api', 'environment': 'test'})
    assert target.status_code == 200, target.text
    catalog = app_client.get('/api/v1/agent-eval/datasets', headers=headers)
    assert catalog.status_code == 200
    body = {'targetId': target.json()['data']['id'], 'datasetId': catalog.json()['data']['items'][0]['id'],
            'idempotencyKey': 'eval-' + uuid4().hex, 'repetitions': 1, 'concurrency': 1}
    first = app_client.post('/api/v1/agent-eval/evaluations', headers=headers, json=body)
    assert first.status_code == 200, first.text
    run = first.json()['data']
    assert run['status'] == 'queued' and run['projectId'] == 'ecommerce'
    again = app_client.post('/api/v1/agent-eval/evaluations', headers=headers, json=body)
    assert again.json()['data']['id'] == run['id']
    assert any(r['id'] == run['id'] for r in app_client.get('/api/v1/agent-eval/runs', headers=headers).json()['data'])
    with SessionLocal() as db:
        task = db.get(Task, run['taskId'])
        assert task.request['kind'] == 'commerce-agent-evaluation-v2'
        assert 'Bearer' not in str(task.request) and 'conversation_key' not in str(task.request)
        db.add(Project(id='agent-other', name='Synthetic other project'))
        db.commit()
    denied = app_client.get('/api/v1/agent-eval/runs/' + run['id'], headers={**headers, 'X-Project-Id': 'agent-other'})
    assert denied.status_code == 404


def test_readonly_user_cannot_call_or_start_evaluation(app_client):
    with SessionLocal() as db:
        user = User(id='agent-readonly', email='agent-readonly@example.invalid', name='Synthetic reader', role='只读', status='启用')
        db.add(user)
        db.flush()
        db.add(ProjectMember(id='agent-readonly-member', project_id='ecommerce', user_id=user.id, role='只读'))
        db.commit()
        token = create_access_token(user)
    headers = {'Authorization': 'Bearer ' + token, 'X-Project-Id': 'ecommerce'}
    assert app_client.get('/api/v1/agent-eval/datasets', headers=headers).status_code == 200
    assert app_client.post('/api/v1/agent-eval/chat', headers=headers, json={'message': 'hello'}).status_code == 403
    assert app_client.post('/api/v1/agent-eval/evaluations', headers=headers,
                           json={'datasetId': 'commerce-agent-v1', 'idempotencyKey': 'readonly-block'}).status_code == 403
    assert app_client.get('/api/v1/agent-eval/runs', headers={**headers, 'X-Project-Id': 'agent-other'}).status_code == 403
