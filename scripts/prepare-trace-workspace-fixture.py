"""Seed a dedicated synthetic trace graph in the isolated acceptance database."""
import importlib.util
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('trace_acceptance', ROOT / 'scripts/accept-automation-order-mvp.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

from sqlalchemy import select
from app.db import SessionLocal
from app.models import Project, ProjectMember, Requirement, User
from app.trace_models import TraceApi, TraceCodeArtifact, TracePage, TraceRelation, TraceTable

PID = 'trace-workspace-e2e'
REQ = 'REQ-TRACE-WORKSPACE'
REVIEW_REQ = 'REQ-TRACE-REVIEW'
PAGE = 'page:trace-workspace-e2e:orders'
API = 'api:trace-workspace-e2e:orders'
CODE = 'code:trace-workspace-e2e:orders'
TABLE = 'table:trace-workspace-e2e:orders'


def main():
    with SessionLocal.begin() as db:
        project = db.get(Project, PID)
        if project:
            if project.description != '仅用于当前任务追踪关联与复核验收的合成数据':
                raise RuntimeError('Refuse to overwrite unrelated project')
            print(json.dumps({'projectId': PID, 'alreadyPrepared': True}, ensure_ascii=False))
            return
        user = db.scalar(select(User).where(User.name == '隔离验收评审者'))
        if user is None:
            raise RuntimeError('Existing isolated acceptance user required')
        db.add(Project(id=PID, name='需求追踪闭环隔离验收', description='仅用于当前任务追踪关联与复核验收的合成数据'))
        db.flush()
        db.add(ProjectMember(id='PM-trace-workspace-e2e', project_id=PID, user_id=user.id, role='开发者'))
        db.add_all([
            Requirement(id=REQ, project_id=PID, title='追踪闭环验收：订单查询', priority='P1', status='已解析', owner_name=user.name, description='合成需求，仅验证追踪关系操作。'),
            Requirement(id=REVIEW_REQ, project_id=PID, title='追踪复核验收：候选接口', priority='P2', status='待评审', owner_name=user.name, description='合成候选与失效关系，不是业务审批。'),
            TracePage(id=PAGE, project_id=PID, name='追踪验收订单页', feature_domain='订单查询', prototype_ref='/trace-workspace/orders', description='合成页面，承载只读订单查询。'),
            TraceApi(id=API, project_id=PID, method='GET', path='/trace-workspace/orders', summary='追踪验收订单查询接口', service='synthetic-service', source='HUMAN'),
            TraceTable(id=TABLE, project_id=PID, database_name='synthetic', schema_name='public', name='trace_orders', service='synthetic-service', source='HUMAN', columns=[{'name': 'id', 'type': 'integer'}]),
        ])
        db.flush()
        db.add(TraceCodeArtifact(id=CODE, project_id=PID, repo='synthetic', service='synthetic-service', api_id=API, file_path='src/orders.py', entry_point='list_orders', commit_sha='a' * 40))
        db.flush()
        for source_type, source_id, rel, target_type, target_id, status in [
            ('page', PAGE, 'TRIGGERS', 'api', API, 'confirmed'),
            ('api', API, 'EXPOSED_BY', 'code_artifact', CODE, 'confirmed'),
            ('code_artifact', CODE, 'READS_WRITES', 'table', TABLE, 'confirmed'),
            ('requirement', REVIEW_REQ, 'TRIGGERS', 'api', API, 'stale'),
            ('requirement', REVIEW_REQ, 'SPLITS_INTO', 'page', PAGE, 'proposed'),
        ]:
            key = str(uuid5(NAMESPACE_URL, f'{PID}:{source_id}:{rel}:{target_id}'))
            db.add(TraceRelation(id=key, project_id=PID, src_type=source_type, src_id=source_id,
                rel_type=rel, dst_type=target_type, dst_id=target_id, source='HUMAN', status=status,
                confidence=90, note='当前任务专用合成关联证据：页面调用订单接口，接口由代码实现并读取订单表。'))
    result = {'projectId': PID, 'requirementId': REQ, 'reviewRequirementId': REVIEW_REQ,
              'pageId': PAGE, 'apiId': API, 'codeId': CODE, 'tableId': TABLE,
              'initialConfirmedRequirementLinks': 0, 'pending': 1, 'stale': 1,
              'originalBusinessDataChanged': False, 'applicationModelCalls': 0}
    acceptance.save_json(acceptance.EVIDENCE / 'trace-workspace-fixture.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
