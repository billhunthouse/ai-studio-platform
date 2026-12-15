"""Seed only an isolated UI-observation fixture; no business expectations are approved."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ui_progress_acceptance', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

from sqlalchemy import select
from app.db import SessionLocal
from app.models import Document, Project, ProjectMember, User
from app.ui_step_compiler import compile_case

PROJECT_ID = 'ui-progress-e2e'
CASE_ID = 'UI-PROGRESS-FAIL'


def main():
    case = {'id': CASE_ID, 'projectId': PROJECT_ID, 'title': '隔离过程观察失败反例',
        'module': '执行过程验收', 'type': '异常', 'priority': 'P2', 'status': '草稿', 'version': 'v1',
        'precondition': '仅观察隔离页面，禁止提交或业务写入；本条不代表业务用例审批。',
        'steps': ['打开 http://127.0.0.1:18087/login', '等待 6 秒',
                  '点击 UI_PROGRESS_ELEMENT_MUST_NOT_EXIST', '等待 1 秒'],
        'expected': '', 'source': 'authorized-ui-progress-observation-fixture',
        'caseType': 'functional', 'owner': '隔离验收', 'updatedAt': '2026/12/12',
        'automationImplementation': 'executable', 'automationVerification': 'never_run'}
    compiled = compile_case(case)
    assert compiled['summary']['uiRunnable'] and not compiled['summary']['writeFlow']
    assert not compiled['summary']['pageObject']
    assert [step['keyword'] for step in compiled['steps']] == ['nav', 'wait', 'click', 'wait']
    assert compiled['steps'][0]['args']['target'] == 'http://127.0.0.1:18087/login'
    with SessionLocal.begin() as db:
        reviewer = db.scalar(select(User).where(User.name == '隔离验收评审者'))
        if not reviewer:
            raise RuntimeError('Existing isolated test reviewer is required')
        project = db.get(Project, PROJECT_ID)
        if project and project.description != '当前任务专用UI过程验收，仅合成数据与隔离只读页面':
            raise RuntimeError('Refuse to reuse an unrelated project')
        if not project:
            db.add(Project(id=PROJECT_ID, name='UI执行过程隔离验收',
                           description='当前任务专用UI过程验收，仅合成数据与隔离只读页面'))
            db.flush()
        member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == PROJECT_ID,
                                                       ProjectMember.user_id == reviewer.id))
        if member and member.role != '开发者':
            raise RuntimeError('Existing isolated membership has unexpected role')
        if not member:
            db.add(ProjectMember(id='PM-ui-progress-e2e', project_id=PROJECT_ID,
                                 user_id=reviewer.id, role='开发者'))
        row = db.get(Document, ('testCases', CASE_ID))
        if row and {k: v for k, v in row.data.items() if k != 'lastRun'} != case:
            raise RuntimeError('Refuse to overwrite changed fixture')
        if not row:
            db.add(Document(collection='testCases', doc_id=CASE_ID, data=case))
    result = {'projectId': PROJECT_ID, 'caseId': CASE_ID, 'steps': 4, 'expectedFailureStep': 3,
              'target': 'http://127.0.0.1:18087/login', 'writeFlow': False,
              'businessApproval': False, 'existingProjectPermissionsChanged': False}
    acceptance.save_json(acceptance.EVIDENCE / 'ui-progress-fixture-receipt.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
