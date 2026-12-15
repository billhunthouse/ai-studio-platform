"""Progress comes from real executor boundaries, not frontend timers."""
from copy import deepcopy
from pathlib import Path

import pytest

from app import task_runner, tasks, ui_executor
from app.ui_step_compiler import StepIR


class Page:
    url = 'http://isolated.test/read-only'
    video = None

    def screenshot(self, path):
        Path(path).write_bytes(b'fixture-image')

    def locator(self, selector):
        return self

    def inner_text(self, timeout):
        return 'Isolated execution fixture'


class Pool:
    def __init__(self):
        self.released = False
        self.acquired = False

    def acquire(self, video_dir=None, storage_state=None):
        self.acquired = True
        return object(), Page(), self.release

    def release(self):
        self.released = True

    def maybe_recycle(self):
        pass


def compiled():
    return {'caseId': 'case', 'baseUrl': 'http://isolated.test',
            'steps': [StepIR('wait', {'durationMs': 1}, f'step {i}') for i in range(1, 4)]}


def test_callback_order_contains_completed_screenshot_and_stops_on_failure(monkeypatch, tmp_path):
    pool, events, executed = Pool(), [], []
    monkeypatch.setattr(ui_executor.ui_media, 'run_dir', lambda _: tmp_path)

    def execute(page, ir, index, base_url, delay_ms):
        executed.append(index)
        return ui_executor.StepResult(index, ir.raw, ir.keyword, 'failed' if index == 2 else 'passed',
                                      'missing element' if index == 2 else '', 12)

    def observe(event):
        if event['event'] == 'step_finish':
            assert (tmp_path / event['step']['shot']).is_file()
            assert event['completed'] == len(executed)
        if event['event'] == 'finalizing':
            assert not pool.released
        events.append(deepcopy(event))

    monkeypatch.setattr(ui_executor, 'execute_step', execute)
    result = ui_executor.run_compiled(compiled(), pool=pool, run_id='run', record_video=False, on_progress=observe)
    assert [item['event'] for item in events] == [
        'browser_start', 'step_start', 'step_finish', 'step_start', 'step_finish', 'finalizing']
    assert [item['step']['status'] for item in events if item['event'] == 'step_finish'] == ['passed', 'failed']
    assert executed == [1, 2] and pool.released
    assert result['verdict'] == '失败' and len(result['steps']) == 2
    assert all(item['total'] == 3 for item in events)


@pytest.mark.parametrize('failure', [RuntimeError('progress storage failed'), task_runner.TaskCancelled('cancelled')])
def test_callback_exception_propagates_after_context_release(monkeypatch, tmp_path, failure):
    pool, executed = Pool(), []
    monkeypatch.setattr(ui_executor.ui_media, 'run_dir', lambda _: tmp_path)

    def execute(page, ir, index, base_url, delay_ms):
        executed.append(index)
        return ui_executor.StepResult(index, ir.raw, ir.keyword, 'passed')

    def observe(event):
        if event['event'] == 'step_finish':
            raise failure

    monkeypatch.setattr(ui_executor, 'execute_step', execute)
    with pytest.raises(type(failure), match=str(failure)):
        ui_executor.run_compiled(compiled(), pool=pool, run_id='run', record_video=False, on_progress=observe)
    assert pool.released and executed == [1]


def test_project_variables_and_progress_share_execution(monkeypatch, tmp_path):
    pool, events, values = Pool(), [], []
    monkeypatch.setattr(ui_executor.ui_media, 'run_dir', lambda _: tmp_path)
    expression = "${text_case(text='AB', mode='lower')}"
    case = compiled()
    case['steps'] = [StepIR('fill', {'value': expression}, 'fill'),
                     {'keyword': 'fill', 'args': {'value': expression}, 'raw': 'fill'}]

    def execute(page, ir, index, base_url, delay_ms):
        values.append(ir.args['value'])
        return ui_executor.StepResult(index, ir.raw, ir.keyword, 'passed')

    monkeypatch.setattr(ui_executor, 'execute_step', execute)
    ui_executor.run_compiled(case, pool=pool, record_video=False, project_id='ecommerce',
                             on_progress=events.append)
    assert values == ['ab', 'ab'] and pool.released
    assert case['steps'][0].args['value'] == case['steps'][1]['args']['value'] == expression
    assert [e['completed'] for e in events if e['event'] == 'step_finish'] == [1, 2]


def test_invalid_project_variable_stops_before_browser_start():
    pool = Pool()
    case = compiled()
    case['steps'][0].args['value'] = '${missing_merge_function()}'
    result = ui_executor.run_compiled(case, pool=pool, project_id='ecommerce')
    assert result['verdict'] == '无法执行' and '变量解析失败' in result['detail']
    assert not pool.acquired


def test_cancel_before_browser_start_never_acquires_context():
    pool = Pool()

    def observe(event):
        raise task_runner.TaskCancelled('cancelled before browser')

    with pytest.raises(task_runner.TaskCancelled):
        ui_executor.run_compiled(compiled(), pool=pool, on_progress=observe)
    assert not pool.acquired


@pytest.mark.parametrize('raises', [False, True])
def test_task_terminal_write_preserves_latest_step_runtime_and_logs(app_client, monkeypatch, raises):
    monkeypatch.setattr('app.webhooks.dispatch', lambda *args, **kwargs: None)

    class InlineThread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(task_runner.threading, 'Thread', InlineThread)

    def execute(task, report):
        report(50, 'actual step 1 finished', runtime={'currentStep': 2, 'completed': 1, 'steps': [{'index': 1, 'status': 'passed'}]})
        if raises:
            raise RuntimeError('actual failure')
        task['output'] = {'verdict': '失败'}
        return 'executor completed with business failure'

    monkeypatch.setitem(task_runner.EXECUTORS, 'progress-contract-test', execute)
    started = task_runner.dispatch('ecommerce', 'Progress contract', 'WebUI', 'test',
                                   kind='progress-contract-test', payload={})
    current = tasks.get('ecommerce', started['id'])
    assert current['runtime']['completed'] == 1
    assert current['runtime']['steps'] == [{'index': 1, 'status': 'passed'}]
    assert any('actual step 1 finished' in line for line in current['logs'])
    assert current['status'] == (tasks.STATUS_FAILED if raises else tasks.STATUS_DONE)
    if not raises:
        assert current['output']['verdict'] == '失败'
