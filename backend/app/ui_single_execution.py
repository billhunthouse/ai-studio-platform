"""Shared single-case execution, evidence projection and non-destructive lastRun writes."""
from copy import deepcopy
from pathlib import Path
import re
import time
from urllib.parse import urlsplit, urlunsplit

from fastapi import HTTPException
from sqlalchemy import select

from . import ui_media
from .db import SessionLocal
from .logic import now_label, uid
from .models import Document
from .store import store
from .ui_executor import BrowserPool, run_compiled
from .ui_step_compiler import compile_case, to_playwright_script


def prepare_case(case_id, pid, force):
    case = store.get('testCases', case_id, pid)
    if not case:
        raise HTTPException(404, '项目内未找到来源用例')
    ir = compile_case(case)
    if not ir['summary'].get('uiRunnable'):
        raise HTTPException(400, '这条用例没有可执行的 UI 步骤；资产治理用例请从可信 Runtime 入口执行')
    if ir['summary'].get('writeFlow') and not force:
        raise HTTPException(409, '这条用例包含真实写操作，请确认本次操作后再执行')
    return ir


def sensitive_values(ir):
    return [str(step.get('args', {}).get('value')) for step in ir['steps']
            if step.get('keyword') == 'fill' and step.get('args', {}).get('value') not in (None, '')]


def public_text(value, secrets=()):
    text = str(value or '')
    for secret in secrets:
        text = text.replace(secret, '[已隐藏]')
    text = re.sub(r'(?i)(bearer\s+|(?:password|token|secret|authorization)\s*[=:]\s*)[^\s,;]+', r'\1[已隐藏]', text)
    text = re.sub(r'(?<![:\w])/(?:Users|home|tmp|private|var)/[^\s]+', '[本地路径]', text)
    return text[:2000]


def public_step(step, index, secrets=()):
    return {'index': index, 'raw': '填写输入（值已隐藏）' if step.get('keyword') == 'fill' else public_text(step.get('raw'), secrets),
            'keyword': step.get('keyword', ''), 'status': step.get('status', 'pending'),
            'detail': public_text(step.get('detail'), secrets),
            **({'durationMs': step['durationMs']} if 'durationMs' in step else {}),
            'shot': Path(step.get('shot') or '').name}


def public_url(value):
    try:
        parsed = urlsplit(value or '')
        host = parsed.hostname or ''
        if parsed.port:
            host += ':' + str(parsed.port)
        return urlunsplit((parsed.scheme, host, parsed.path, '', ''))
    except ValueError:
        return ''


def media_payload(run_id, media):
    media = media or {}
    shots = []
    for shot in media.get('steps', []):
        name = shot.get('name', '')
        if ui_media.file_path(run_id, name):
            shots.append({'index': shot['index'], 'name': name, 'url': ui_media.media_url(run_id, name)})
    video = media.get('video', '')
    video_url = ui_media.media_url(run_id, video) if video and ui_media.file_path(run_id, video) else ''
    return {'steps': shots, 'video': video if video_url else '', 'videoUrl': video_url,
            'bytes': int(media.get('bytes', 0))}


def execute(pid, ir, run_id, delay_ms, on_progress=None):
    started_ms = int(time.time() * 1000)
    pool = BrowserPool(isolated=True)
    try:
        report = run_compiled(ir, delay_ms=delay_ms, pool=pool, run_id=run_id, on_progress=on_progress, project_id=pid)
    finally:
        pool.close()
    secrets = sensitive_values(ir)
    steps = [public_step(step, step['index'], secrets) for step in report['steps']]
    summary = ir['summary']
    order_no = ''
    if summary.get('writeFlow'):
        from .ui_batch_runner import _order_no_for, _pay_id
        order_no = _order_no_for(_pay_id(report.get('finalUrl', '')))
    media = media_payload(run_id, report.get('media'))
    final_url = public_url(report.get('finalUrl'))
    verdict = report['verdict']
    result = {'runId': run_id, 'caseId': ir['caseId'], 'caseTitle': public_text(ir['caseTitle'], secrets),
        'module': ir.get('module', ''), 'pageObject': summary.get('pageObject', ''),
        'writeFlow': bool(summary.get('writeFlow')), 'verdict': verdict, 'steps': steps,
        'assertions': report.get('assertions', 0), 'assertionsPassed': report.get('assertionsPassed', 0),
        'finalUrl': final_url, 'pageText': public_text(report.get('pageText'), secrets), 'orderNo': order_no,
        'screenshot': media['steps'][-1]['url'] if media['steps'] else '', 'durationMs': report['durationMs'],
        'stepShots': media['steps'], 'video': media['video'], 'videoUrl': media['videoUrl'],
        'mediaBytes': media['bytes'], 'mediaUsage': {k: v for k, v in ui_media.stats().items() if k != 'root'},
        'script': to_playwright_script(ir), 'irSteps': [
            {'index': i, 'raw': public_step(step, i, secrets)['raw'], 'keyword': step['keyword'],
             'args': deepcopy(step.get('args', {})), 'note': public_text(step.get('note'), secrets)}
            for i, step in enumerate(ir['steps'], 1)]}
    store.put('uiRuns', run_id, {'id': run_id, 'projectId': pid, 'kind': 'single',
        'script': result['caseTitle'][:80], 'caseId': ir['caseId'], 'caseTitle': result['caseTitle'],
        'module': result['module'], 'pageObject': result['pageObject'], 'browser': 'Chromium(单条执行)',
        'result': '成功' if verdict == '通过' else verdict, 'verdict': verdict, 'steps': steps,
        'assertions': result['assertions'], 'assertionsPassed': result['assertionsPassed'],
        'finalUrl': final_url, 'pageText': result['pageText'], 'orderNo': order_no,
        'writeFlow': result['writeFlow'], 'screenshot': result['screenshot'],
        'media': report.get('media') or {}, 'startedAtMs': started_ms,
        'duration': f"{report['durationMs']}ms", 'durationMs': report['durationMs'], 'time': now_label()})
    with SessionLocal.begin() as db:
        row = db.scalar(select(Document).where(Document.collection == 'testCases', Document.doc_id == ir['caseId'],
            Document.data['projectId'].astext == pid).with_for_update())
        if row:
            latest = deepcopy(row.data)
            latest['lastRun'] = {'at': now_label(), 'mode': 'ui', 'verdict': verdict,
                'detail': f"UI 自动执行 {len(steps)} 步 · 断言 {result['assertionsPassed']}/{result['assertions']}",
                'caseId': ir['caseId'], 'pageObject': result['pageObject'], 'finalUrl': final_url,
                'steps': steps, 'uiAssertionCount': result['assertions'], 'assertionsPassed': result['assertionsPassed'],
                'durationMs': result['durationMs'], 'screenshot': result['screenshot'],
                'stepShots': media['steps'], 'videoUrl': media['videoUrl'], 'runId': run_id}
            row.data = latest
    result['mediaPrune'] = ui_media.prune_and_mark()
    return result


def run_one(case_id, pid, delay_ms=300, force=False):
    return execute(pid, prepare_case(case_id, pid, force), uid('UR'), delay_ms)
