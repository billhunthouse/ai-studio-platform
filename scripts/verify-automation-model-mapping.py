"""Measure real local model action matching and validated cache reuse, never infer oracles."""
from pathlib import Path
import importlib.util
import json
import sys
import time
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('acceptance_environment', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

from app.db import SessionLocal
from app.runtime.models import Run, Task
from app.runtime import service as runtime
from app.automation import service, assets, mapping_cache
from app.automation.compiler import compile_ir

OUT = acceptance.EVIDENCE / 'model-mapping'
OUT.mkdir(exist_ok=True)
BASE_RUN = 'QX-abf8664f5ee645b19eb7add4f1d06080'


def main():
    with SessionLocal() as db:
        run = db.get(Run, BASE_RUN)
        assert run.status == 'completed' and run.output['finalStatus'] == 'PASS'
        task = db.get(Task, run.task_id)
        original = task.request['prepared']
        fixture = service.read(db, service.FIXTURES, original['caseSnapshot']['fixtureId'], run.project_id)
        contract = {k: deepcopy(v) for k, v in fixture.items() if k not in {'id', 'projectId', 'fixtureHash'}}
        contract.update(caseId='AUTO-ORDER-MODEL-ACTIONS-V3', fixtureVersion='3', intent={}, steps=[
            '使用授权合成手机号和验证码登录商城', '打开我的订单列表', '点击待发货筛选标签',
            '调用订单列表API，status=PENDING_SHIP，page=1，size=50',
            '从订单列表点击订单91212101进入详情', '复用订单详情业务方法读取订单91212101的页面与API数据'])
        contract['basis'] += '；只将既有动作改写为自然语言以验证资产自动匹配，保留全部13项独立断言。'
        registered = service.register_fixture(db, run.project_id, contract)
        service.approve_fixture_oracles(db, run.project_id, registered['id'], 'U-001',
            'Current task authorized synthetic acceptance; identical values and assertions to v2, only action mapping experiment.')
        case = service.fixture_case_record(db, run.project_id, registered['id'])
        oracles = service.register_fixture_oracles(db, run.project_id, 'U-001', registered['id'])
        db.commit()
        package = assets.get_package(db, run.project_id, original['packageId'])
        data = {**original['ir']['test_data'], 'fixtureId': registered['id'], 'fixtureVersion': '3', 'fixtureHash': registered['fixtureHash']}
        credential = original['ir']['execution_policy']['credential_ref']
        inputs = (db, run.project_id, case, package, [o['oracle'] for o in oracles], data, credential)
        started = time.monotonic()
        try:
            intent, cold = mapping_cache.propose(*inputs)
            prepared = service.prepare(db, run.project_id, case['id'], package['id'], [o['id'] for o in oracles], data, credential, intent, cold)
            db.commit()
            reused, hot = mapping_cache.propose(*inputs)
            db.commit()
            assert intent == reused and hot['calls'] == 0
            script = compile_ir(prepared['ir'], package, prepared['oracles'])
            assert runtime.digest(script.encode()) == prepared['scriptHash']
            result = {'status': 'VALIDATED_MAPPING', 'preparedId': prepared['id'], 'caseId': case['id'],
                'baseRunId': BASE_RUN, 'modelUsage': {'cold': cold, 'reuse': hot},
                'scriptHash': prepared['scriptHash'], 'oracleHash': runtime.digest(prepared['oracles']),
                'intent': intent, 'durationSeconds': round(time.monotonic()-started, 2),
                'executionVerified': False, 'note': 'Real model plus compiler validation; not a new business execution.'}
        except Exception as exc:
            result = {'status': 'NEEDS_REVIEW', 'error': type(exc).__name__ + ': ' + str(exc),
                      'trace': getattr(exc, 'trace', None), 'executionVerified': False}
        acceptance.save_json(OUT / ('attempt-' + str(time.time_ns()) + '.json'), result)
        acceptance.save_json(OUT / 'latest.json', result)
        print(json.dumps({k: v for k, v in result.items() if k not in {'intent', 'modelUsage'}}, ensure_ascii=False))
        return 0 if result['status'] == 'VALIDATED_MAPPING' else 1


if __name__ == '__main__':
    sys.exit(main())
