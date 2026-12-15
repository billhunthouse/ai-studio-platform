"""Trace workspace integration uses isolated synthetic graph records."""
from uuid import uuid4

from sqlalchemy import delete

from app.db import SessionLocal
from app.models import Project, Requirement
from app.trace_models import TraceApi, TraceAuditLog, TraceCodeArtifact, TracePage, TraceRelation, TraceTable


def test_matrix_covers_more_than_200_requirements(app_client, admin_headers):
    pid = 'matrix-' + uuid4().hex[:16]
    with SessionLocal.begin() as db:
        db.add(Project(id=pid, name='Matrix completeness contract'))
        db.flush()
        db.add_all([Requirement(id=f'{pid}-{index:03}', project_id=pid, title=f'Requirement {index}') for index in range(205)])
    try:
        response = app_client.get('/api/v1/trace/matrix', headers={**admin_headers, 'X-Project-Id': pid})
        assert response.status_code == 200
        rows = response.json()['data']['rows']
        assert len(rows) == 205
        assert [row['id'] for row in rows] == sorted(row['id'] for row in rows)
        assert all(len(row['missing']) == 4 for row in rows)
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(Project).where(Project.id == pid))


def test_manual_link_and_stale_confirmation_refresh_real_coverage(app_client, admin_headers):
    pid = 'trace-' + uuid4().hex[:16]
    req, page, api, code, table = [pid + '-' + name for name in ('req', 'page', 'api', 'code', 'table')]
    stale_id = str(uuid4())
    headers = {**admin_headers, 'X-Project-Id': pid}
    with SessionLocal.begin() as db:
        db.add(Project(id=pid, name='Trace workspace contract'))
        db.flush()
        db.add(Requirement(id=req, project_id=pid, title='Synthetic trace requirement'))
        db.add(TracePage(id=page, project_id=pid, name='Workspace evidence page', feature_domain='orders'))
        db.add(TraceApi(id=api, project_id=pid, method='GET', path='/workspace-orders', service='test', summary='Workspace evidence API'))
        db.add(TraceTable(id=table, project_id=pid, database_name='synthetic', schema_name='public', name='orders', service='test'))
        db.flush()
        db.add(TraceCodeArtifact(id=code, project_id=pid, repo='test', service='test', api_id=api, file_path='orders.py', entry_point='list_orders'))
        for src_type, src_id, rel, dst_type, dst_id in [('page', page, 'TRIGGERS', 'api', api), ('api', api, 'EXPOSED_BY', 'code_artifact', code), ('code_artifact', code, 'READS_WRITES', 'table', table)]:
            db.add(TraceRelation(id=str(uuid4()), project_id=pid, src_type=src_type, src_id=src_id, rel_type=rel, dst_type=dst_type, dst_id=dst_id, status='confirmed', source='HUMAN'))
        db.add(TraceRelation(id=stale_id, project_id=pid, src_type='requirement', src_id=req, rel_type='TRIGGERS', dst_type='api', dst_id=api, status='stale', source='CODE_SCAN', note='Synthetic changed-source evidence'))
    try:
        def get(path):
            response = app_client.get('/api/v1/trace/' + path, headers=headers)
            assert response.status_code == 200, response.text
            return response.json()['data']
        assert get('overview')['linkedRate'] == 0
        assert get('relations/pending?status=stale')['total'] == 1
        search = get('search?q=Workspace&entity_type=page')
        assert search['hits'] == [{'type': 'page', 'id': page, 'name': 'Workspace evidence page'}]
        created = app_client.post('/api/v1/trace/relations', headers=headers, json={
            'src_type': 'requirement', 'src_id': req, 'rel_type': 'SPLITS_INTO', 'dst_type': 'page', 'dst_id': page, 'note': 'Synthetic explicit link evidence'})
        assert created.status_code == 200, created.text
        overview = get('overview')
        assert overview['coverageRate'] == 1 and overview['linkedRate'] == 1
        row = get('matrix')['rows'][0]
        assert row['coverage'] == 100 and row['missing'] == []
        assert all(row[key] == 1 for key in ('page', 'api', 'code_artifact', 'table'))
        assert app_client.post(f'/api/v1/trace/relations/{stale_id}/confirm', headers={**admin_headers, 'X-Project-Id': 'ecommerce'}).status_code == 404
        response = app_client.post(f'/api/v1/trace/relations/{stale_id}/confirm', headers=headers)
        assert response.status_code == 200
        assert get('relations/pending?status=stale')['total'] == 0
        assert get('overview')['staleRelationCount'] == 0
        assert app_client.get('/api/v1/trace/search?q=Workspace&entity_type=invalid', headers=headers).status_code == 422
    finally:
        with SessionLocal.begin() as db:
            for model in (TraceRelation, TraceAuditLog, TraceCodeArtifact, TraceApi, TracePage, TraceTable, Requirement):
                db.execute(delete(model).where(model.project_id == pid))
            db.execute(delete(Project).where(Project.id == pid))
