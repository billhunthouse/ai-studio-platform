"""Allure 3 presentation derived from independently verified execution results."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select, text

from . import service, sandbox
from .models import Artifact, Run, Task

VERSION = '3.34.1'
REPORT_NAME = 'allure3-report.html'
METADATA_NAME = 'allure3-report.json'
CLI = Path(__file__).resolve().parents[3] / 'deploy/allure/node_modules/allure/cli.js'
STATUS = {'PASS': 'passed', 'FAIL': 'failed', 'BLOCKED': 'skipped', 'INCONCLUSIVE': 'broken'}
_LOCK = threading.Lock()


def _json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def _ms(value):
    return int(value.timestamp() * 1000) if isinstance(value, datetime) else 0


def build_results(destination, run_id, report, ir, start, stop, attachment_files):
    """One business case, assertion steps; raw pytest pass is never the verdict."""
    destination.mkdir(parents=True, exist_ok=True)
    final = report.get('finalStatus')
    if final not in STATUS:
        raise ValueError('独立测试结论缺失，不能生成成功报告')
    attachments = []
    for path, mime in attachment_files:
        if path.is_symlink() or not path.is_file():
            raise ValueError('Allure附件不是可信普通文件')
        name = hashlib.sha256(path.name.encode()).hexdigest()[:16] + '-attachment' + path.suffix
        shutil.copyfile(path, destination / name)
        attachments.append({'name': path.name, 'source': name, 'type': mime})
    detail = destination / 'independent-evaluation-attachment.json'
    _json(detail, report)
    attachments.append({'name': '独立验证器最终报告', 'source': detail.name, 'type': 'application/json'})
    steps = []
    for assertion in report.get('assertionResults', []):
        status = STATUS.get(assertion.get('status'), 'broken')
        steps.append({'name': assertion.get('id', 'unknown assertion'), 'status': status,
            'statusDetails': {'message': assertion.get('error', ''), 'trace': json.dumps({
                'expected': assertion.get('expected'), 'actual': assertion.get('actual'),
                'oracleId': assertion.get('oracleId'), 'required': assertion.get('required'),
                'evidence': assertion.get('source')}, ensure_ascii=False, indent=2)},
            'start': start, 'stop': stop})
    case_id = ir.get('test_id', run_id)
    result = {'uuid': str(uuid5(NAMESPACE_URL, run_id)), 'historyId': service.digest([case_id, ir.get('case_version')]),
        'testCaseId': service.digest(case_id), 'name': case_id, 'fullName': f'automation.{case_id}',
        'status': STATUS[final], 'stage': 'finished', 'start': start, 'stop': max(stop, start),
        'description': f'Run {run_id}; independent finalStatus={final}. Pytest only collects observations; final verdict is computed outside the test process.',
        'statusDetails': {'message': '\n'.join(report.get('integrityIssues', []) + report.get('executionIssues', []))},
        'labels': [{'name': 'suite', 'value': '可信自动化'}, {'name': 'framework', 'value': 'pytest'},
                   {'name': 'feature', 'value': ir.get('business_domain', 'automation')},
                   {'name': 'tag', 'value': final}, {'name': 'host', 'value': 'Docker isolated Runner'}],
        'parameters': [{'name': 'runId', 'value': run_id}, {'name': 'finalStatus', 'value': final},
                       {'name': 'sourceCommit', 'value': report.get('sourceCommit', '')}],
        'steps': steps, 'attachments': attachments}
    _json(destination / (result['uuid'] + '-result.json'), result)
    _json(destination / 'environment.json', {'Runtime': 'AI Studio', 'Evaluator': 'automation-evaluator-v1',
        'Run ID': run_id, 'Independent verdict': final, 'Script SHA256': report.get('scriptHash', '')})
    return result


def _verify_file(item):
    path = Path(item.path or '')
    if not item.path or path.is_symlink() or not path.is_file() or service.digest(path.read_bytes()) != item.sha256:
        raise ValueError('Allure来源证据缺失或哈希不匹配：' + item.name)
    return path


def metadata(db, pid, run_id):
    service.scoped(db, Run, run_id, pid)
    item = db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.name == METADATA_NAME))
    if not item:
        return {'status': 'not_generated', 'version': VERSION}
    if service.digest(item.content) != item.sha256:
        raise ValueError('Allure报告元数据完整性异常')
    return item.content


def generate(run_id, *, allow_running=False):
    with _LOCK, service.SessionLocal() as db:
        # Serialize builders across API/Worker processes without a new scheduler.
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'), {'key': 'allure:' + run_id})
        run = db.get(Run, run_id)
        if not run or (run.status != 'completed' and not (allow_running and run.status == 'running')):
            raise ValueError('只有完成独立判定的运行才能生成Allure报告')
        existing = db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.name == REPORT_NAME))
        if existing:
            _verify_file(existing)
            return metadata(db, run.project_id, run_id)
        evaluated = db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.name == 'automation-report.json'))
        task = db.get(Task, run.task_id)
        if not evaluated or service.digest(evaluated.content) != evaluated.sha256 or task.request.get('kind') != 'automation-engine':
            raise ValueError('缺少可信独立判定产物')
        if run.status == 'completed' and evaluated.content != run.output:
            raise ValueError('运行结果与独立判定产物不一致')
        report = evaluated.content
        evidence = {a.name: a for a in db.scalars(select(Artifact).where(Artifact.run_id == run_id, Artifact.kind == 'executor-evidence'))}
        for name, expected in report.get('evidenceHashes', {}).items():
            if name not in evidence or evidence[name].sha256 != expected:
                raise ValueError('报告证据清单不一致：' + name)
            _verify_file(evidence[name])
        raw = [a for name, a in evidence.items() if name.startswith('allure-raw/') and name.endswith('-result.json')]
        node = shutil.which('node')
        if not node or not CLI.is_file():
            raise RuntimeError('Allure 3依赖未安装，请运行 npm ci --prefix deploy/allure')
        version = subprocess.run([node, str(CLI), '--version'], capture_output=True, text=True, timeout=20, check=True).stdout.strip()
        if version != VERSION:
            raise RuntimeError('Allure版本不符合锁定版本：' + version)
        root = sandbox.output_root(run_id)
        with tempfile.TemporaryDirectory(prefix='allure-build-', dir=root) as temp:
            work = Path(temp); results = work / 'results'; output = work / 'report'
            selected = []
            for name, mime in [('page.png', 'image/png'), ('dom.html', 'text/html'), ('network.json', 'application/json'),
                               ('console.json', 'application/json'), ('junit.xml', 'application/xml'), ('trace.zip', 'application/zip')]:
                if name in evidence:
                    selected.append((_verify_file(evidence[name]), mime))
            ir = task.request['prepared']['ir']
            result = build_results(results, run_id, report, ir, _ms(run.created_at),
                                   _ms(run.finished_at or service.now()), selected)
            completed = subprocess.run([node, str(CLI), 'awesome', str(results), '--single-file',
                '--output', str(output), '--report-name', 'AI Studio · ' + ir['test_id']],
                cwd=work, capture_output=True, text=True, timeout=120)
            if completed.returncode:
                raise RuntimeError('Allure 3生成失败：' + completed.stderr[-1000:])
            index = output / 'index.html'
            if not index.is_file() or index.stat().st_size == 0 or index.stat().st_size > 64 * 1024 * 1024:
                raise RuntimeError('Allure 3未生成有效的单文件报告')
            target = root / REPORT_NAME
            if target.exists():
                raise RuntimeError('报告文件已存在但未登记，保留现场，不覆盖')
            shutil.copyfile(index, target)
            for path in results.iterdir():
                stored = root / 'allure-results' / path.name
                stored.parent.mkdir(exist_ok=True)
                shutil.copyfile(path, stored)
                service.artifact(run_id, 'allure-results/' + path.name, 'allure-result', {}, path=stored,
                                 provenance={'origin': 'independent-evaluator', 'allureVersion': VERSION})
            artifact_id = service.artifact(run_id, REPORT_NAME, 'allure-report', {}, path=target,
                provenance={'origin': 'allure3', 'version': VERSION, 'evaluationSha256': evaluated.sha256})
            data = {'status': 'ready', 'version': VERSION, 'artifactId': artifact_id,
                'sha256': service.digest(target.read_bytes()), 'finalStatus': report['finalStatus'],
                'allureStatus': result['status'], 'rawPytestAvailable': bool(raw),
                'businessVerdictSource': 'independent-evaluator', 'generatedAt': service.now().isoformat()}
            service.artifact(run_id, METADATA_NAME, 'allure-report-metadata', data)
            service.event(db, run_id, 'allure_report_generated', **data)
            db.commit()
            return data


def node(state):
    try:
        generate(state['run_id'], allow_running=True)
    except Exception as exc:
        with service.SessionLocal() as db:
            service.event(db, state['run_id'], 'allure_report_failed', error=str(exc)[:1000])
            db.commit()
    return {}
