"""Project runtime rows into the task center without duplicating mutable state."""
from sqlalchemy import select
from ..db import SessionLocal
from .models import Run, Task

LABELS = {'queued': '排队等待 Worker', 'running': '执行中', 'waiting_approval': '等待脚本审批',
          'completed': '流程完成', 'failed': '运行失败', 'cancelled': '已取消', 'rejected': '已驳回'}


def list_tasks(pid):
    with SessionLocal() as db:
        rows = db.execute(select(Run, Task).join(Task, Run.task_id == Task.id)
                          .where(Run.project_id == pid).order_by(Run.created_at.desc()).limit(100)).all()
        return [project(run, task) for run, task in rows]


def project(run, task):
    status = '进行中'
    if run.status == 'completed': status = '已完成' if task.request.get('kind') in {'agent-capability', 'repository-profile', 'repository-design'} or run.output.get('verdict') == 'pass' or run.output.get('finalStatus') == 'PASS' else '失败'
    elif run.status in {'failed', 'rejected'}: status = '失败'
    elif run.status == 'cancelled': status = '已暂停'
    label = LABELS.get(run.status, run.status)
    if task.request.get('kind') in {'agent-capability', 'repository-profile', 'repository-design'} and run.status == 'completed':
        label = '产物已生成 · ' + {'approved':'审核通过','rejected':'审核驳回'}.get(run.approval.get('decision'), '待审核')
    return {'id': run.id, 'projectId': run.project_id, 'name': task.request['requirement'].splitlines()[0][:80],
            'type': {'repository-profile':'仓库画像', 'repository-design':'仓库用例设计', 'agent-capability': '独立Agent能力', 'retrieval-evaluation': '固定检索评测', 'model-semantic-evaluation': '模型语义评测'}.get(task.request.get('kind'), 'Agent 闭环'),
            'kind': task.request.get('kind', 'quality-runtime'), 'progress': 100 if run.status == 'completed' else 0,
            'status': status, 'trigger': task.created_by, 'startedAt': run.created_at.isoformat(),
            'finishedAt': run.finished_at.isoformat() if run.finished_at else None,
            'logs': [label, '当前阶段：' + run.stage], 'result': run.error or label,
            'runtime': {'runId': run.id, 'status': run.status, 'statusLabel': label,
                        'verdict': run.output.get('verdict'), 'stage': run.stage}}
