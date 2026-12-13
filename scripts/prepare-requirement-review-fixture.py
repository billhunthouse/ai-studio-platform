"""Create synthetic requirements only in the guarded isolated acceptance database."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('review_acceptance', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

from sqlalchemy import select
from app.db import SessionLocal
from app.models import Project, ProjectMember, Requirement, User

PROJECT_ID = 'requirement-review-e2e'
REQUIREMENT_ID = 'REQ-REVIEW-E2E'


def main():
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.name == '隔离验收评审者'))
        if not user:
            raise RuntimeError('Existing isolated acceptance account required')
        project = db.get(Project, PROJECT_ID)
        if project and project.description != '本任务合成需求导航与提交评审验收，不含业务审批':
            raise RuntimeError('Refuse to overwrite an unrelated project')
        if not project:
            db.add(Project(id=PROJECT_ID, name='需求评审与返回隔离验收',
                           description='本任务合成需求导航与提交评审验收，不含业务审批'))
            db.flush()
        member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == PROJECT_ID,
                                                       ProjectMember.user_id == user.id))
        if member and member.role != '开发者':
            raise RuntimeError('Unexpected test membership role')
        if not member:
            db.add(ProjectMember(id='PM-req-review-e2e', project_id=PROJECT_ID, user_id=user.id, role='开发者'))
        items = [
            (REQUIREMENT_ID, '合成验收：需求返回与提交评审', 'P1', None),
            ('REQ-REVIEW-OTHER', '合成对照：筛选排除项', 'P2', None),
            ('REQ-REVIEW-CHILD', '合成子需求：返回主需求', 'P1', REQUIREMENT_ID),
        ]
        for key, title, priority, parent_id in items:
            existing = db.get(Requirement, key)
            if existing:
                if existing.project_id != PROJECT_ID or existing.title != title:
                    raise RuntimeError('Refuse to overwrite changed requirement fixture')
                continue
            db.add(Requirement(id=key, project_id=PROJECT_ID, title=title, priority=priority,
                kind='sub' if parent_id else 'main', parent_id=parent_id, status='已解析',
                owner_id=user.id, owner_name=user.name, version='v1',
                description='仅用于验证导航和提交评审功能的合成需求，不代表真实业务批准。'))
            db.flush()
    result = {'projectId': PROJECT_ID, 'requirementId': REQUIREMENT_ID,
              'businessApproval': False, 'originalProjectPermissionsChanged': False}
    acceptance.save_json(acceptance.EVIDENCE / 'requirement-review-fixture.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
