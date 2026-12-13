"""Immutable project contracts; fixture authorization is separate from model advice."""
from copy import deepcopy
from sqlalchemy import select

from ..models import Document
from ..runtime import service as runtime
from ..runtime.models import Environment, Task, Run
from .assets import get_package
from .compiler import compile_ir
from .contracts import Oracle
from .mapper import build_ir

ORACLES = 'automation_oracles'
FIXTURES = 'automation_fixtures'
APPROVALS = 'automation_fixture_approvals'
PREPARED = 'automation_prepared'


def immutable(db, collection, value):
    if 'id' in value:
        raise ValueError('immutable content must not supply its storage ID')
    key = runtime.digest(value)
    existing = db.get(Document, (collection, key))
    document = {**deepcopy(value), 'id': key}
    if existing and existing.data != document:
        raise ValueError('immutable automation document changed')
    if not existing:
        db.add(Document(collection=collection, doc_id=key, data=document))
        db.flush()
    return document


def read(db, collection, key, pid):
    row = db.get(Document, (collection, key))
    if not row or row.data.get('projectId') != pid:
        raise LookupError('项目内未找到自动化记录')
    value = deepcopy(row.data)
    if runtime.digest({k: v for k, v in value.items() if k != 'id'}) != key:
        raise ValueError('自动化记录完整性异常')
    return value


def register_fixture(db, pid, contract):
    allowed = {'status', 'source', 'fixtureId', 'fixtureVersion', 'caseId', 'title', 'basis',
               'authority', 'sourceManifestHash', 'steps', 'checks', 'intent', 'assertions'}
    if set(contract) - allowed:
        raise ValueError('unknown fixture contract fields')
    if contract.get('status') != 'authorized_fixture' or contract.get('source') != 'authorized-acceptance-fixture':
        raise ValueError('fixture must be explicitly identified, not an approved business case')
    for key in ('fixtureId', 'fixtureVersion', 'caseId', 'basis', 'authority', 'sourceManifestHash'):
        if not isinstance(contract.get(key), str) or not contract[key].strip():
            raise ValueError('fixture source identity, hash and authorization basis required')
    assertions = contract.get('assertions', [])
    if not assertions or len({a['id'] for a in assertions}) != len(assertions):
        raise ValueError('fixture requires unique predeclared expectations')
    for item in assertions:
        if set(item) != {'id', 'basis', 'expected'} or not item['basis']:
            raise ValueError('fixture assertion requires identity, expectation and source basis')
    if not isinstance(contract.get('intent'), dict):
        raise ValueError('fixture requires explicit acceptance intent')
    return immutable(db, FIXTURES, {'projectId': pid, **deepcopy(contract),
                                  'fixtureHash': runtime.digest(contract)})


def fixtures(db, pid):
    return [row.data for row in db.scalars(select(Document).where(
        Document.collection == FIXTURES)) if row.data.get('projectId') == pid]


def _approval(db, pid, fixture):
    row = db.scalar(select(Document).where(Document.collection == APPROVALS,
        Document.data['projectId'].astext == pid, Document.data['fixtureId'].astext == fixture['id']))
    if not row:
        raise ValueError('fixture requires an explicit reviewer authorization record')
    approval = read(db, APPROVALS, row.doc_id, pid)
    if approval['fixtureHash'] != fixture['fixtureHash'] or approval['version'] != fixture['fixtureVersion']:
        raise ValueError('fixture approval identity mismatch')
    return approval


def approve_fixture_oracles(db, pid, fixture_id, actor, note):
    if not isinstance(note, str) or len(note.strip()) < 12:
        raise ValueError('fixture approval requires an explicit authorization note')
    fixture = read(db, FIXTURES, fixture_id, pid)
    existing = db.scalar(select(Document).where(Document.collection == APPROVALS,
        Document.data['projectId'].astext == pid, Document.data['fixtureId'].astext == fixture_id))
    if existing:
        return _approval(db, pid, fixture)
    return immutable(db, APPROVALS, {'projectId': pid, 'fixtureId': fixture_id,
        'version': fixture['fixtureVersion'], 'fixtureVersion': fixture['fixtureVersion'], 'fixtureHash': fixture['fixtureHash'],
        'reviewedBy': actor, 'reviewedAt': runtime.now().isoformat(), 'note': note,
        'scope': 'authorized-synthetic-acceptance-not-business-approval'})


def _fixture_case(fixture, pid):
    case = {'id': fixture['caseId'], 'projectId': pid, 'title': fixture.get('title', '隔离订单验收'),
        'module': '订单交易', 'status': 'authorized_fixture', 'source': 'authorized-acceptance-fixture',
        'fixtureId': fixture['id'], 'fixtureHash': fixture['fixtureHash'],
        'version': fixture['fixtureVersion'], 'fixtureVersion': fixture['fixtureVersion'],
        'steps': fixture.get('steps', []), 'assertions': fixture.get('checks', []),
        'preconditions': [fixture['basis']]}
    if fixture['intent']:
        case['automationIntent'] = fixture['intent']
    return case


def fixture_case_record(db, pid, fixture_id):
    fixture = read(db, FIXTURES, fixture_id, pid)
    _approval(db, pid, fixture)
    case = _fixture_case(fixture, pid)
    row = db.get(Document, ('testCases', case['id']))
    if row and row.data != case:
        raise ValueError('fixture cannot overwrite an existing case; use a new case identity')
    if not row:
        db.add(Document(collection='testCases', doc_id=case['id'], data=case))
        db.flush()
    return case


def register_fixture_oracles(db, pid, actor, fixture_id):
    fixture = read(db, FIXTURES, fixture_id, pid)
    approval = _approval(db, pid, fixture)
    result = []
    for item in fixture['assertions']:
        oracle = Oracle(id=item['id'], project_id=pid, source_type='authorized_fixture',
            source_id=fixture_id, source_version=fixture['fixtureVersion'], source_hash=fixture['fixtureHash'],
            approved_by=approval['reviewedBy'], basis=item['basis'], expected=item['expected']).model_dump()
        result.append(immutable(db, ORACLES, {'projectId': pid, 'oracle': oracle}))
    return result


def approve_oracle(db, pid, actor, value):
    oracle = Oracle.model_validate({**value, 'project_id': pid, 'approved_by': actor}).model_dump()
    if oracle['source_type'] == 'approved_case':
        case = _case(db, pid, oracle['source_id'])
        if not case or case.get('status') not in {'通过', 'approved', '已审核'}:
            raise ValueError('Oracle来源用例未审核')
        if runtime.digest(case) != oracle['source_hash'] or str(case.get('version')) != oracle['source_version']:
            raise ValueError('Oracle来源用例版本不符')
    elif oracle['source_type'] == 'authorized_fixture':
        fixture = read(db, FIXTURES, oracle['source_id'], pid)
        _approval(db, pid, fixture)
        declared = next((i for i in fixture['assertions'] if i['id'] == oracle['id']), None)
        if (oracle['source_version'] != fixture['fixtureVersion'] or oracle['source_hash'] != fixture['fixtureHash']
                or not declared or runtime.digest(declared['expected']) != runtime.digest(oracle['expected'])):
            raise ValueError('Oracle differs from approved fixture')
    else:
        raise ValueError('confirmed_rule source integration is not available in this MVP')
    return immutable(db, ORACLES, {'projectId': pid, 'oracle': oracle})


def _case(db, pid, case_id):
    row = db.get(Document, ('testCases', case_id))
    if not row or row.data.get('projectId') != pid:
        raise LookupError('项目内未找到来源用例')
    case = deepcopy(row.data)
    if case.get('status') == 'authorized_fixture':
        fixture = read(db, FIXTURES, case.get('fixtureId'), pid)
        _approval(db, pid, fixture)
        if _fixture_case(fixture, pid) != case:
            raise ValueError('fixture case changed after authorization')
    return case


def compile_case(db, pid, case_id, package_id, oracle_ids, test_data, credential_ref=None, intent=None):
    case = _case(db, pid, case_id)
    package = get_package(db, pid, package_id)
    oracles = [read(db, ORACLES, key, pid)['oracle'] for key in oracle_ids]
    for oracle in oracles:
        if oracle['source_type'] == 'confirmed_rule':
            raise ValueError('confirmed_rule source integration is not available in this MVP')
        if oracle['source_type'] == 'authorized_fixture':
            fixture = read(db, FIXTURES, oracle['source_id'], pid)
            _approval(db, pid, fixture)
            declared = next((item for item in fixture['assertions'] if item['id'] == oracle['id']), None)
            if not declared or runtime.digest(declared['expected']) != runtime.digest(oracle['expected']):
                raise ValueError('Oracle differs from approved fixture')
    ir = build_ir(case, package, oracles, test_data, credential_ref, intent=intent)
    oracles = sorted([o for o in oracles if o['id'] in ir['oracle_references']], key=lambda o: o['id'])
    source = compile_ir(ir, package, oracles)
    return case, ir, oracles, source


def prepare(db, pid, case_id, package_id, oracle_ids, test_data, credential_ref=None, intent=None, model_trace=None):
    case, ir, oracles, source = compile_case(db, pid, case_id, package_id, oracle_ids,
                                          test_data, credential_ref, intent)
    usage = {'inputTokens': model_trace.get('inputTokens') if model_trace else 0,
             'outputTokens': model_trace.get('outputTokens') if model_trace else 0,
             'calls': model_trace.get('calls', 1) if model_trace else 0,
             'cacheHit': bool(model_trace and model_trace.get('cacheHit'))}
    return immutable(db, PREPARED, {'projectId': pid, 'caseId': case_id, 'caseSnapshot': case,
        'packageId': package_id, 'oracleIds': oracle_ids, 'oracles': oracles, 'ir': ir,
        'irHash': runtime.digest(ir), 'scriptHash': runtime.digest(source.encode()),
        'mappingIntent': deepcopy(intent if intent is not None else case.get('automationIntent')),
        'modelTrace': model_trace, 'usage': usage})


def checked_prepared(db, pid, key):
    prepared = read(db, PREPARED, key, pid)
    current = _case(db, pid, prepared['caseId'])
    if runtime.digest(current) != prepared['ir']['case_hash']:
        raise ValueError('来源用例在编译后变化，请重新编译')
    if not prepared.get('mappingIntent'):
        raise ValueError('冻结记录缺少原始覆盖映射，请重新编译')
    _, ir, oracles, source = compile_case(db, pid, prepared['caseId'], prepared['packageId'],
        prepared['oracleIds'], prepared['ir']['test_data'],
        prepared['ir']['execution_policy']['credential_ref'], prepared['mappingIntent'])
    if (ir != prepared['ir'] or oracles != prepared['oracles']
            or runtime.digest(ir) != prepared['irHash']
            or runtime.digest(source.encode()) != prepared['scriptHash']):
        raise ValueError('冻结IR、Oracle或脚本完整性异常，请重新编译')
    package = get_package(db, pid, prepared['packageId'])
    return prepared, package


def prepared_script(db, pid, key):
    prepared, package = checked_prepared(db, pid, key)
    source = compile_ir(prepared['ir'], package, prepared['oracles'])
    return {'preparedId': key, 'caseId': prepared['caseId'], 'source': source,
            'sha256': prepared['scriptHash'], 'irHash': prepared['irHash']}


def submit(db, pid, actor, prepared_id, environment_id, key):
    prepared, package = checked_prepared(db, pid, prepared_id)
    env = runtime.scoped(db, Environment, environment_id, pid)
    request = {'kind': 'automation-engine', 'mode': 'rules', 'requirement': '可信自动化 · ' + prepared['caseId'],
               'preparedId': prepared_id, 'prepared': prepared, 'package': package,
               'allowWrites': False, 'capabilities': ['web'], 'environmentId': env.id}
    fingerprint = runtime.digest(request)
    existing = db.scalar(select(Task).where(Task.project_id == pid, Task.idempotency_key == key))
    if existing:
        if existing.request_hash != fingerprint:
            raise ValueError('幂等键已用于不同输入')
        return db.scalar(select(Run).where(Run.task_id == existing.id).order_by(Run.created_at.desc()))
    return runtime.submit_snapshot(db, pid, actor, key, request, fingerprint,
        {'id': env.id, 'name': env.name, 'apiUrl': env.api_url, 'webUrl': env.web_url, 'approvedBy': env.approved_by})
