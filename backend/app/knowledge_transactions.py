"""One PostgreSQL transaction serializes source edits, snapshots and publication per KB."""
from contextlib import contextmanager
import hashlib
from sqlalchemy import text
from .db import SessionLocal
from .store import Store


def lock_knowledge(db, project_id, kb_id):
    value = hashlib.sha256(f'knowledge:{project_id}:{kb_id}'.encode()).digest()[:8]
    key = int.from_bytes(value, 'big', signed=True)
    db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': key})


@contextmanager
def knowledge_transaction(project_id, kb_id):
    with SessionLocal.begin() as db:
        lock_knowledge(db, project_id, kb_id)
        yield Store(db)
