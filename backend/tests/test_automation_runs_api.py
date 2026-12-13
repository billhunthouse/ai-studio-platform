"""Automation history contains only this project's automation-engine runs."""
from uuid import uuid4

from app.db import SessionLocal
from app.routers import automation
from app.runtime.models import Run, Task


def add_run(db, project_id, kind):
    key = uuid4().hex
    task = Task(id='QT-' + key, project_id=project_id, idempotency_key=key,
                request_hash=key.ljust(64, '0')[:64], request={'kind': kind}, created_by='developer')
    run = Run(id='QX-' + key, task_id=task.id, project_id=project_id, status='completed',
              stage='automation_report', graph_version='test', environment={},
              output={'finalStatus': 'PASS'} if kind == 'automation-engine' else {})
    db.add(task)
    db.flush()
    db.add(run)
    db.flush()
    return run


def test_history_filters_kind_and_project(app_client):
    with SessionLocal() as db:
        expected = add_run(db, 'ecommerce', 'automation-engine')
        add_run(db, 'ecommerce', 'repository-profile')
        add_run(db, 'payment', 'automation-engine')
        response = automation.runs('ecommerce', db)
        assert [row['id'] for row in response['data']] == [expected.id]
        assert response['data'][0]['output']['finalStatus'] == 'PASS'
        db.rollback()
