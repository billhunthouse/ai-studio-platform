"""Single UI jobs reuse the existing task dispatcher and persist real step observations."""
from copy import deepcopy

from fastapi import HTTPException
from sqlalchemy import select, text

from . import task_runner, tasks, ui_media
from .crypto import decrypt_json, encrypt_json
from .db import SessionLocal
from .logic import uid
from .models import Document
from .runtime.service import digest
from .store import store
from .ui_single_execution import execute, media_payload, prepare_case, public_step, public_text, sensitive_values, run_one

KIND = 'ui_single_run'
REQUESTS = 'ui_single_requests'


def _tasks(db, pid, case_id=None):
    query = select(Document).where(Document.collection == 'tasks',
        Document.data['projectId'].astext == pid, Document.data['kind'].astext == KIND)
    if case_id is not None:
        query = query.where(Document.data['payload']['caseId'].astext == case_id)
    return db.scalars(query.order_by(Document.seq.desc())).all()


def _request_id(pid, key):
    return digest([pid, key])


def start_job(pid, case_id, delay_ms, force, idempotency_key, trigger):
    request_hash = digest({'caseId': case_id, 'delayMs': delay_ms, 'force': force})
    request_id = _request_id(pid, idempotency_key)
    with SessionLocal.begin() as db:
        # Project admission serializes both key uniqueness and per-case active reuse across API processes.
        db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'), {'key': 'ui-single:' + pid})
        previous = db.get(Document, (REQUESTS, request_id))
        rows = _tasks(db, pid)
        original = next((row.data for row in rows if row.data.get('payload', {}).get('idempotencyKey') == idempotency_key), None)
        if previous or original:
            record = previous.data if previous else {'requestHash': original['payload']['requestHash'], 'jobId': original['id']}
            if record['requestHash'] != request_hash:
                raise HTTPException(409, '相同请求键对应不同的执行输入')
            snapshot = job_status(record['jobId'], pid)
            if snapshot is None:
                raise HTTPException(409, '该请求对应的历史任务已被清理；请先核对历史执行，不自动重放')
            return snapshot
        ir = prepare_case(case_id, pid, force)
        active = next((row.data for row in rows if row.data.get('payload', {}).get('caseId') == case_id
                       and row.data.get('status') == tasks.STATUS_RUNNING), None)
        if active:
            job_id = active['id']
        else:
            secrets = sensitive_values(ir)
            payload = {'caseId': case_id, 'caseTitle': public_text(ir['caseTitle'], secrets),
                'runId': uid('UR'), 'delayMs': delay_ms, 'force': force, 'idempotencyKey': idempotency_key,
                'requestHash': request_hash, 'compiled': encrypt_json(ir),
                'steps': [public_step(step, index, secrets) for index, step in enumerate(ir['steps'], 1)]}
            task = task_runner.dispatch(pid, 'UI 执行 · ' + case_id, 'WebUI', trigger,
                                        kind=KIND, payload=payload)
            job_id = task['id']
        db.add(Document(collection=REQUESTS, doc_id=request_id,
            data={'projectId': pid, 'caseId': case_id, 'requestHash': request_hash, 'jobId': job_id}))
    return job_status(job_id, pid)


def job_status(job_id, pid):
    task = tasks.get(pid, job_id)
    if not task or task.get('kind') != KIND:
        return None
    payload = task.get('payload') or {}
    runtime = task.get('runtime') or {}
    status = {tasks.STATUS_RUNNING: 'running' if runtime else 'queued', tasks.STATUS_DONE: 'completed',
              tasks.STATUS_FAILED: 'failed', tasks.STATUS_PAUSED: 'cancelled'}.get(task.get('status'), 'failed')
    result = deepcopy(task.get('output')) if status == 'completed' else None
    error = public_text(task.get('result')) if status in {'failed', 'cancelled'} else ''
    if status == 'completed' and not result:
        status, error = 'failed', '任务已结束但完整执行结果缺失'
    terminal = status not in {'queued', 'running'}
    observed = {item['index']: item for item in runtime.get('steps', [])}
    steps = []
    for original in payload.get('steps', []):
        step = deepcopy(observed.get(original['index'], original))
        if terminal and step['status'] in {'pending', 'running'}:
            step['status'] = 'not_run'
            step['detail'] = '执行已结束，本步骤未完成' if original['index'] in observed else '前序步骤失败或执行中断，未执行'
        steps.append(step)
    shots = media_payload(payload['runId'], {'steps': [
        {'index': step['index'], 'name': step['shot']} for step in steps if step.get('shot')]})['steps']
    if result:
        result['stepShots'] = shots
        result['screenshot'] = shots[-1]['url'] if shots else ''
        video = result.get('video')
        result['videoUrl'] = ui_media.media_url(payload['runId'], video) if video and ui_media.file_path(payload['runId'], video) else ''
    return {'jobId': job_id, 'runId': payload['runId'], 'projectId': pid,
        'caseId': payload['caseId'], 'caseTitle': payload['caseTitle'], 'idempotencyKey': payload['idempotencyKey'],
        'status': status, 'stage': runtime.get('stage', 'queued'), 'total': len(steps),
        'completed': sum(step['status'] in {'passed', 'failed', 'blocked'} for step in steps),
        'currentStep': 0 if terminal else int(runtime.get('currentStep', 0)),
        'steps': steps, 'stepShots': shots, 'logs': task.get('logs', []), 'error': error,
        'startedAt': task.get('startedAt', ''), 'finishedAt': task.get('finishedAt'), 'result': result}


def latest_job(case_id, pid, idempotency_key=None):
    with SessionLocal() as db:
        if idempotency_key is not None:
            record = db.get(Document, (REQUESTS, _request_id(pid, idempotency_key)))
            if record:
                if record.data.get('projectId') != pid or record.data.get('caseId') != case_id:
                    return None
                snapshot = job_status(record.data['jobId'], pid)
                if snapshot is not None:
                    snapshot['lookupIdempotencyKey'] = idempotency_key
                return snapshot
            rows = _tasks(db, pid, case_id)
            found = next((row for row in rows if row.data.get('payload', {}).get('idempotencyKey') == idempotency_key), None)
        else:
            rows = _tasks(db, pid, case_id)
            found = next((row for row in rows if row.data.get('status') == tasks.STATUS_RUNNING), None)
            if found is None:
                found = next(iter(rows), None)
        return job_status(found.doc_id, pid) if found else None


def single_executor(task, report):
    payload = task['payload']
    ir = decrypt_json(payload['compiled'])
    secrets = sensitive_values(ir)
    steps = deepcopy(payload['steps'])

    def progress(event):
        stage = event['event']
        index = event.get('index', 0)
        if event.get('step'):
            steps[index - 1] = public_step(event['step'], index, secrets)
        completed = sum(step['status'] in {'passed', 'failed', 'blocked'} for step in steps)
        label = {'browser_start': '正在启动浏览器', 'step_start': f'开始步骤 {index}',
                 'step_finish': f"步骤 {index}：{event.get('step', {}).get('status', '')}",
                 'finalizing': '正在保存截图与录屏'}[stage]
        report(int(99 * completed / max(1, len(steps))), label,
               runtime={'stage': stage, 'currentStep': index, 'steps': deepcopy(steps)})

    try:
        result = execute(task['projectId'], ir, payload['runId'], payload['delayMs'], progress)
        # The process view does not expose executable source or fill arguments.
        result['script'] = ''
        result['irSteps'] = []
        task['output'] = result
        return '执行器判定：' + result['verdict']
    except task_runner.TaskCancelled:
        raise
    except Exception as exc:
        raise RuntimeError(public_text(str(exc), secrets)) from None


task_runner.register(KIND, single_executor)
