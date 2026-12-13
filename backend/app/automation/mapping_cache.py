"""Content-addressed validated action mappings with observed per-attempt model usage."""
from copy import deepcopy
from uuid import uuid4

from sqlalchemy import select

from ..models import Document
from ..runtime import model_gateway, service as runtime
from . import model_mapper
from .mapper import build_ir
from .compiler import compile_ir

CACHE = 'automation_mapping_cache'
USAGE = 'automation_model_usage'


def propose(db, pid, case, package, oracles, test_data, credential_ref=None):
    model = model_gateway.snapshot()
    snapshot = {'projectId': pid, 'caseHash': runtime.digest(case),
        'assets': {a['asset_id']: a['asset_version'] for a in package['assets']},
        'oracles': sorted(oracles, key=lambda o: o['id']), 'data': test_data,
        'credentialRef': credential_ref, 'promptHash': runtime.digest(model_mapper.PROMPT), 'model': model}
    key = runtime.digest(snapshot)
    existing = db.get(Document, (CACHE, key))
    if existing:
        cached = existing.data
        if cached.get('projectId') != pid or cached.get('input') != snapshot or runtime.digest(cached['intent']) != cached.get('intentHash'):
            raise ValueError('mapping cache integrity mismatch')
        intent = deepcopy(cached['intent'])
        ir = build_ir(case, package, oracles, test_data, credential_ref, intent=intent)
        compile_ir(ir, package, oracles)
        return intent, {'inputTokens': 0, 'outputTokens': 0, 'calls': 0, 'cacheHit': True,
                        'cacheKey': key, 'originalUsageId': cached['usageId'], 'provider': model['model']}
    trace = {}
    usage_id = 'AMU-' + uuid4().hex
    try:
        intent, trace = model_mapper.propose(case, package, oracles, test_data)
        if any(trace.get(k) != model.get(k) for k in ('model', 'modelDigest', 'endpointSha256')):
            raise ValueError('model identity changed during mapping')
        ir = build_ir(case, package, oracles, test_data, credential_ref, intent=intent)
        compile_ir(ir, package, oracles)
    except Exception as exc:
        trace = getattr(exc, 'trace', None) or trace
        db.add(Document(collection=USAGE, doc_id=usage_id, data={'id': usage_id, 'projectId': pid,
            'stage': 'mapping', 'caseId': case['id'], 'status': 'failed', 'error': type(exc).__name__ + ': ' + str(exc)[:700],
            'inputTokens': trace.get('inputTokens'), 'outputTokens': trace.get('outputTokens'),
            'calls': 1, 'trace': trace, 'cacheKey': key}))
        db.commit()
        raise
    trace = {**trace, 'calls': 1, 'cacheHit': False, 'cacheKey': key, 'usageId': usage_id}
    db.add(Document(collection=USAGE, doc_id=usage_id, data={'id': usage_id, 'projectId': pid,
        'stage': 'mapping', 'caseId': case['id'], 'status': 'validated', 'inputTokens': trace.get('inputTokens'),
        'outputTokens': trace.get('outputTokens'), 'calls': 1, 'trace': trace, 'cacheKey': key}))
    db.add(Document(collection=CACHE, doc_id=key, data={'projectId': pid, 'input': snapshot,
        'intent': intent, 'intentHash': runtime.digest(intent), 'usageId': usage_id}))
    db.commit()
    return intent, trace
