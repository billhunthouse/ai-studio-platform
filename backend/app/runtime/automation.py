"""Asset-backed execution graph on the existing persistent Runtime and Docker boundary."""
from __future__ import annotations

import json
from pathlib import Path

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt

from ..automation import service as automation
from ..automation.compiler import compile_ir
from ..automation.evaluator import evaluate
from ..crypto import decrypt_json
from ..store import store
from . import service, sandbox
from .graph import State, tracked
from .models import Task, Run

HARNESS = Path(__file__).resolve().parents[3] / 'deploy' / 'runner' / 'automation_harness.py'


def credentials(pid, ref, environment):
    if not ref:
        return {}, None
    row = store.get('environments', ref, pid)
    if not row or row.get('baseUrl', '').rstrip('/') != environment['apiUrl'].rstrip('/'):
        raise ValueError('凭据引用必须属于当前项目且绑定相同API环境')
    if not row.get('credentials'):
        raise ValueError('凭据引用缺少加密数据')
    return decrypt_json(row['credentials']), service.digest(row['credentials'])


def prepare(state):
    request = state['request']
    with service.SessionLocal() as db:
        run = db.get(Run, state['run_id'])
        task = db.get(Task, run.task_id)
        if service.digest(request) != task.request_hash:
            raise RuntimeError('冻结任务输入变化')
        prepared, package = automation.checked_prepared(db, state['project_id'], request['preparedId'])
    if prepared != request['prepared']:
        raise RuntimeError('冻结编译记录变化')
    source = compile_ir(prepared['ir'], package, prepared['oracles'])
    if service.digest(source.encode()) != prepared['scriptHash']:
        raise RuntimeError('确定性编译结果与冻结脚本不一致')
    _, credential_hash = credentials(state['project_id'], prepared['ir']['execution_policy']['credential_ref'], state['environment'])
    manifest = {'schemaVersion': 'automation-manifest-v1', 'graphVersion': service.graph_version(),
                'environment': state['environment'], 'capabilities': ['web'], 'allowWrites': False,
                'scripts': {'test_generated.py': service.digest(source.encode())},
                'executors': {'pytest': sandbox.freeze_executor(allure=True)}, 'policy': sandbox.policy(),
                'irHash': prepared['irHash'], 'oracleHash': service.digest(prepared['oracles']),
                'assetHashes': {a['asset_id']: a['version'] for a in prepared['ir']['asset_references']},
                'harnessHash': service.digest(HARNESS.read_bytes()), 'credentialHash': credential_hash}
    for name, kind, content in [('test-ir.json', 'test-ir', prepared['ir']),
                                ('oracle.json', 'oracle', prepared['oracles']),
                                ('asset-package.json', 'asset-package', package),
                                ('test_generated.py', 'script', {'source': source, 'status': 'needs_review'}),
                                ('execution-manifest.json', 'execution-manifest', manifest)]:
        service.artifact(state['run_id'], name, kind, content)
    return {'script': source, 'scriptHash': prepared['scriptHash'], 'executionManifest': manifest,
            'manifestHash': service.digest(manifest)}


def approval(state):
    decision = interrupt({'kind': 'automation_execution_approval', 'manifestSha256': state['manifestHash'],
                          'scriptSha256': state['scriptHash'], 'irHash': state['executionManifest']['irHash'],
                          'assertions': len(state['request']['prepared']['ir']['assertions']), 'allowWrites': False})
    if decision.get('manifestSha256') != state['manifestHash'] or decision.get('scriptSha256') != state['scriptHash']:
        raise RuntimeError('审批版本不匹配')
    return {'approval': decision}


def verify(state):
    manifest = state['executionManifest']
    if state['approval'].get('decision') != 'approved' or state['approval'].get('manifestSha256') != service.digest(manifest):
        raise RuntimeError('执行清单未经有效审批')
    if manifest['graphVersion'] != service.graph_version() or manifest['environment'] != state['environment'] or manifest['policy'] != sandbox.policy():
        raise RuntimeError('Graph/环境/执行策略已变化')
    if manifest['harnessHash'] != service.digest(HARNESS.read_bytes()) or state['scriptHash'] != service.digest(state['script'].encode()):
        raise RuntimeError('Runner/脚本已变化')
    with service.SessionLocal() as db:
        prepared, package = automation.checked_prepared(db, state['project_id'], state['request']['preparedId'])
    if compile_ir(prepared['ir'], package, prepared['oracles']) != state['script']:
        raise RuntimeError('资产或编译器已变化')
    secret, fingerprint = credentials(state['project_id'], prepared['ir']['execution_policy']['credential_ref'], state['environment'])
    if fingerprint != manifest['credentialHash']:
        raise RuntimeError('审批后凭据发生变化')
    return secret


def execute(state):
    secret = verify(state)
    ir = state['request']['prepared']['ir']
    output = sandbox.execute(state['run_id'], state['script'], state['environment'],
        lambda: service.check_cancel(state['run_id']), executor=state['executionManifest']['executors']['pytest'],
        timeout=ir['execution_policy']['timeout_seconds'],
        input_files={'automation_harness.py': HARNESS.read_text(), 'credentials.json': json.dumps(secret)})
    root = sandbox.output_root(state['run_id'])
    hashes = {}
    for filename in output.pop('files'):
        path = Path(filename)
        name = path.relative_to(root).as_posix()
        hashes[name] = service.digest(path.read_bytes())
        service.artifact(state['run_id'], name, 'executor-evidence', {}, path=path,
                         provenance={'origin': 'platform-executor', 'executor': output['executor']})
    return {'execution': {**output, 'evidenceHashes': hashes}}


def report(state):
    prepared = state['request']['prepared']
    output = state['execution']
    root = sandbox.output_root(state['run_id'])
    try: observation = json.loads((root / 'observations.json').read_text())
    except (OSError, ValueError): observation = {}
    manifest = {**state['executionManifest'],
                'scriptHash': state['executionManifest']['scripts']['test_generated.py'],
                'runnerImageId': state['executionManifest']['executors']['pytest']['imageId'],
                'evidenceHashes': output['evidenceHashes']}
    execution = {'exitCode': output['exitCode'], 'scriptHash': state['scriptHash'],
                 'runnerImageId': output['executor']['imageId'], 'approved': state['approval'].get('decision') == 'approved'}
    result = evaluate(prepared['ir'], prepared['oracles'], observation, root, execution, manifest)
    result.update(runId=state['run_id'], sourceCommit=prepared['ir']['source_commit'],
                  assetHashes=manifest['assetHashes'], evidenceHashes=output['evidenceHashes'],
                  irHash=manifest['irHash'], oracleHash=manifest['oracleHash'], scriptHash=state['scriptHash'],
                  environment=state['environment'], usage=prepared['usage'])
    service.artifact(state['run_id'], 'automation-report.json', 'report', result,
                     provenance={'origin': 'independent-evaluator', 'version': 'automation-evaluator-v1'})
    return {'report': result}


def rejected(state):
    result = {'finalStatus': 'BLOCKED', 'integrityIssues': ['执行审批已驳回'], 'assertionResults': []}
    service.artifact(state['run_id'], 'automation-report.json', 'report', result)
    return {'report': result}


def build(checkpointer):
    graph = StateGraph(State)
    for name, function in [('automation_prepare', prepare), ('automation_execute', execute), ('automation_report', report)]:
        graph.add_node(name, tracked(name, function))
    graph.add_node('approval', approval)
    graph.add_node('rejected', rejected)
    graph.add_edge(START, 'automation_prepare')
    graph.add_edge('automation_prepare', 'approval')
    graph.add_conditional_edges('approval', lambda state: 'automation_execute' if state['approval'].get('decision') == 'approved' else 'rejected')
    from .allure_report import node as generate_allure
    graph.add_node('allure_report', tracked('allure_report', generate_allure))
    graph.add_edge('automation_execute', 'automation_report')
    graph.add_edge('automation_report', 'allure_report')
    graph.add_edge('allure_report', END)
    graph.add_edge('rejected', END)
    return graph.compile(checkpointer=checkpointer)
