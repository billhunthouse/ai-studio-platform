"""Lease fencing and labelled resource selection; Docker inventory is an explicit unit fixture."""
import json
from datetime import timedelta
from uuid import uuid4
import pytest
from app.db import SessionLocal
from app.runtime import service,recovery,sandbox
from app.runtime.models import Run,Task


@pytest.fixture
def running(app_client):
    with SessionLocal.begin() as db:
        task=Task(id=service.identifier('QT'),project_id='ecommerce',idempotency_key=uuid4().hex,
                  request_hash='fixture',request={'requirement':'租约故障回收测试'},created_by='test')
        db.add(task);db.flush()
        run=Run(id=service.identifier('QX'),task_id=task.id,project_id='ecommerce',status='running',
                graph_version=service.graph_version(),environment={},worker_id='owner',lease_until=service.now()+timedelta(seconds=45))
        db.add(run);db.flush();run_id=run.id
    yield run_id
    with SessionLocal.begin() as db:
        r=db.get(Run,run_id);r.status='failed';r.worker_id=None;r.lease_until=None


def test_expired_heartbeat_cannot_resurrect_before_claim(running):
    with SessionLocal.begin() as db:db.get(Run,running).lease_until=service.now()-timedelta(seconds=1)
    assert not service.heartbeat(running,'owner')
    with pytest.raises(RuntimeError):service.check_cancel(running)
    assert recovery.abandoned(running)
    with SessionLocal() as db:
        r=db.get(Run,running)
        assert r.status=='failed' and r.worker_id is None and r.lease_until is None


def test_active_and_unknown_runs_are_not_abandoned(running):
    assert not recovery.abandoned(running)
    assert not recovery.abandoned('QX-'+uuid4().hex)
    service.check_cancel(running)
    assert not service.heartbeat(running,'other-worker')
    assert service.heartbeat(running,'owner')


def test_reaper_respects_scope_labels_and_lease(running,monkeypatch):
    removed=[]
    correct={'quality.managed':recovery.MANAGED,'quality.scope':recovery.scope(),'quality.run':running}
    inventories={'owned':correct,'foreign':{**correct,'quality.scope':'another-database'},'unlabelled':{}}
    def command(args,**kw):
        if args[0]=='ps':
            assert f'label=quality.scope={recovery.scope()}' in args
            return '\n'.join(inventories)
        if args[:2]==['network','ls']:return 'network-owned'
        if args[1]=='inspect':
            metadata=correct if args[0]=='network' else inventories[args[2]]
            return json.dumps([{'Labels':metadata}] if args[0]=='network' else [{'Config':{'Labels':metadata}}])
        removed.append(args);return ''
    monkeypatch.setattr(sandbox,'command',command)
    assert recovery.reap_orphans()==[] and removed==[]
    with SessionLocal.begin() as db:db.get(Run,running).lease_until=service.now()-timedelta(seconds=1)
    swept=recovery.reap_orphans()
    assert [r['resourceId'] for r in swept]==['owned','network-owned']
    assert removed==[['rm','-f','owned'],['network','rm','network-owned']]


def test_reaper_removes_only_owned_terminal_input_directories(running,monkeypatch,tmp_path):
    monkeypatch.setattr(recovery.settings,'upload_dir',str(tmp_path))
    monkeypatch.setattr(sandbox,'command',lambda *args,**kw:'')
    folder=tmp_path/'runtime'/running;folder.mkdir(parents=True)
    disposable=folder/'input-test';disposable.mkdir();(disposable/'test_generated.py').write_text('synthetic')
    evidence=folder/'junit.xml';evidence.write_text('preserve')
    outside=tmp_path/'unrelated';outside.mkdir();(outside/'keep').write_text('preserve')
    (folder/'input-link').symlink_to(outside,target_is_directory=True)
    assert recovery.reap_orphans()==[] and disposable.exists()
    with SessionLocal.begin() as db:db.get(Run,running).status='failed'
    swept=recovery.reap_orphans()
    assert len(swept)==1 and swept[0]['kind']=='input-directory'
    assert not disposable.exists() and evidence.exists() and (outside/'keep').exists()


def test_reaper_handles_concurrent_executor_cleanup(monkeypatch, tmp_path):
    from app.runtime import recovery, sandbox
    monkeypatch.setattr(recovery.settings, 'upload_dir', str(tmp_path))
    lists = []
    def command(args):
        if args[:2] == ['ps', '-aq']:
            lists.append(1)
            return 'already-removed' if len(lists) == 1 else ''
        if args[:2] == ['container', 'inspect']:
            raise RuntimeError('Resource disappeared')
        if args[:3] == ['network', 'ls', '-q']: return ''
        raise AssertionError(args)
    monkeypatch.setattr(sandbox, 'command', command)
    assert recovery.reap_orphans() == []
    assert len(lists) == 2


def test_reaper_does_not_hide_inspection_failure(monkeypatch, tmp_path):
    from app.runtime import recovery, sandbox
    import pytest
    monkeypatch.setattr(recovery.settings, 'upload_dir', str(tmp_path))
    def command(args):
        if args[:2] == ['ps', '-aq']: return 'still-present'
        raise RuntimeError('Daemon permission error')
    monkeypatch.setattr(sandbox, 'command', command)
    with pytest.raises(RuntimeError, match='permission'):
        recovery.reap_orphans()
