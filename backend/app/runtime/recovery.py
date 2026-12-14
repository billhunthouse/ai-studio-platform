"""Reap only labelled sandbox resources belonging to this database and upload root."""
import hashlib
import logging
import re
import shutil
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.engine import make_url
from ..config import settings
from ..db import SessionLocal
from .models import Run
from . import service

logger = logging.getLogger(__name__)
MANAGED = 'ai-quality-runtime'


def scope():
    url = make_url(settings.database_url)
    identity = f'{url.host}:{url.port}/{url.database}:{Path(settings.upload_dir).resolve()}'
    return hashlib.sha256(identity.encode()).hexdigest()[:24]


def labels(run_id):
    return ['--label', f'quality.managed={MANAGED}', '--label', f'quality.scope={scope()}',
            '--label', f'quality.run={run_id}']


def abandoned(run_id):
    with SessionLocal.begin() as db:
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
        if not run:
            return False
        if run.status == 'running' and (run.lease_until is None or run.lease_until < service.now()):
            run.status = 'failed'; run.finished_at = service.now()
            run.error = '执行Worker租约过期；隔离资源待回收，需核对副作用后显式重跑'
            service.event(db, run.id, 'worker_lost', worker=run.worker_id)
            run.worker_id = None; run.lease_until = None
        return run.status in service.TERMINAL


def reap_orphans():
    from .sandbox import command
    filters = ['--filter', f'label=quality.managed={MANAGED}', '--filter', f'label=quality.scope={scope()}']
    removed = []
    # Containers must be removed before their internal networks.
    for kind in ('container', 'network'):
        args = ['ps', '-aq', *filters] if kind == 'container' else ['network', 'ls', '-q', *filters]
        for resource_id in command(args).splitlines():
            import json
            try:
                data = json.loads(command([kind, 'inspect', resource_id]))[0]
            except RuntimeError:
                # The executor can finish cleanup between list and inspect. Confirm absence;
                # do not suppress daemon/permission failures for a resource still present.
                if resource_id not in command(args).splitlines():
                    continue
                raise
            metadata = data.get('Config', {}).get('Labels', {}) if kind == 'container' else data.get('Labels', {})
            if metadata.get('quality.managed') != MANAGED or metadata.get('quality.scope') != scope():
                continue
            run_id = metadata.get('quality.run', '')
            if not abandoned(run_id):
                continue
            try:
                command(['rm', '-f', resource_id] if kind == 'container' else ['network', 'rm', resource_id])
            except RuntimeError:
                logger.exception('Unable to reap %s %s for run %s', kind, resource_id, run_id)
                continue
            removed.append({'runId':run_id, 'kind':kind, 'resourceId':resource_id})
            with SessionLocal.begin() as db:
                service.event(db, run_id, 'sandbox_reaped', resourceKind=kind, resourceId=resource_id)
    root=Path(settings.upload_dir).resolve()/'runtime'
    if root.is_dir():
        for folder in root.iterdir():
            if folder.is_symlink() or not folder.is_dir() or not re.fullmatch(r'QX-[a-f0-9]{32}',folder.name):
                continue
            inputs=[p for p in folder.glob('input-*') if p.is_dir() and not p.is_symlink()]
            if not inputs or not abandoned(folder.name):continue
            for path in inputs:
                shutil.rmtree(path)
                removed.append({'runId':folder.name,'kind':'input-directory','resourceId':path.name})
                with SessionLocal.begin() as db:
                    service.event(db,folder.name,'sandbox_reaped',resourceKind='input-directory',resourceId=path.name)
    return removed
