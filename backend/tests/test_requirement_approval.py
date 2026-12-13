from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select

from app.auth import create_access_token
from app.db import SessionLocal
from app.models import ProjectMember, Requirement, RequirementApproval, User
from app.trace_models import TraceAuditLog


def _member_headers(role: str, project_id: str = "ecommerce") -> dict[str, str]:
    key = uuid4().hex
    with SessionLocal() as db:
        user = User(
            id=key,
            email=f"requirement-approval-{key}@example.invalid",
            name=f"{role}验收用户",
            role=role,
        )
        db.add(user)
        db.flush()
        db.add(ProjectMember(
            id=f"PM-{key}",
            project_id=project_id,
            user_id=user.id,
            role=role,
        ))
        token = create_access_token(user)
        db.commit()
    return {
        "Authorization": f"Bearer {token}",
        "X-Project-Id": project_id,
    }


def _create_requirement(app_client, admin_headers) -> str:
    response = app_client.post(
        "/api/v1/requirements",
        headers=admin_headers,
        json={
            "title": f"人工评审验收需求-{uuid4().hex[:8]}",
            "priority": "P1",
            "description": "用于验证人工需求评审状态机、权限、隔离与审计。",
            "owner": "张伟",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


def test_requirement_approval_state_machine_permissions_and_audit(app_client, admin_headers):
    requirement_id = _create_requirement(app_client, admin_headers)
    developer = _member_headers("开发者")
    reviewer = _member_headers("评审者")
    viewer = _member_headers("只读")
    base = f"/api/v1/requirements/{requirement_id}/approval"

    initial = app_client.get(base, headers=viewer)
    assert initial.status_code == 200
    assert initial.json()["data"] == {
        "id": None,
        "requirementId": requirement_id,
        "status": "未提交",
        "round": 0,
        "submittedBy": "",
        "submittedAt": "",
        "decidedBy": "",
        "decidedAt": "",
        "decisionComment": "",
        "events": [],
    }

    assert app_client.post(
        base + "/submit", headers=viewer, json={"comment": "只读用户提交"}
    ).status_code == 403
    assert app_client.post(
        base + "/decision", headers=developer,
        json={"action": "通过", "comment": "开发者越权审批"},
    ).status_code == 403
    assert app_client.post(
        base + "/decision", headers=reviewer,
        json={"action": "通过", "comment": "尚未提交"},
    ).status_code == 409

    submitted = app_client.post(
        base + "/submit", headers=developer, json={"comment": "首轮提交"}
    )
    assert submitted.status_code == 200, submitted.text
    data = submitted.json()["data"]
    assert data["status"] == "待评审"
    assert data["round"] == 1
    assert data["events"][-1]["action"] == "提交评审"
    assert app_client.post(
        base + "/submit", headers=developer, json={"comment": "重复提交"}
    ).status_code == 409

    comment = app_client.post(
        base + "/comments", headers=viewer, json={"comment": "只读成员补充评审意见"}
    )
    assert comment.status_code == 200
    assert comment.json()["data"]["status"] == "待评审"
    assert comment.json()["data"]["events"][-1]["action"] == "评审意见"
    assert app_client.post(
        base + "/comments", headers=viewer, json={"comment": "  "}
    ).status_code == 400

    missing_reason = app_client.post(
        base + "/decision", headers=reviewer,
        json={"action": "驳回", "comment": ""},
    )
    assert missing_reason.status_code == 400

    rejected = app_client.post(
        base + "/decision", headers=reviewer,
        json={"action": "驳回", "comment": "验收标准缺少异常分支"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["status"] == "驳回"
    assert rejected.json()["data"]["decisionComment"] == "验收标准缺少异常分支"

    assert app_client.post(
        base + "/submit", headers=reviewer, json={"comment": "评审者越权重提"}
    ).status_code == 403
    resubmitted = app_client.post(
        base + "/submit", headers=developer, json={"comment": "已补充异常分支"}
    )
    assert resubmitted.status_code == 200
    assert resubmitted.json()["data"]["status"] == "待评审"
    assert resubmitted.json()["data"]["round"] == 2
    assert resubmitted.json()["data"]["events"][-1]["action"] == "重新提交"

    approved = app_client.post(
        base + "/decision", headers=reviewer,
        json={"action": "通过", "comment": "第二轮评审通过"},
    )
    assert approved.status_code == 200
    result = approved.json()["data"]
    assert result["status"] == "通过"
    assert result["round"] == 2
    assert [event["action"] for event in result["events"]] == [
        "提交评审", "评审意见", "驳回", "重新提交", "通过",
    ]
    assert app_client.post(
        base + "/decision", headers=reviewer,
        json={"action": "通过", "comment": "重复决策"},
    ).status_code == 409

    with SessionLocal() as db:
        approval = db.scalar(select(RequirementApproval).where(
            RequirementApproval.requirement_id == requirement_id
        ))
        assert approval is not None
        assert approval.status == "通过"
        assert approval.round == 2
        actions = db.scalars(select(TraceAuditLog.action).where(
            TraceAuditLog.project_id == "ecommerce",
            TraceAuditLog.entity_id == requirement_id,
        ).order_by(TraceAuditLog.id)).all()
        assert actions == [
            "requirement_approval_submit",
            "requirement_approval_comment",
            "requirement_approval_decision",
            "requirement_approval_submit",
            "requirement_approval_decision",
        ]


def test_requirement_approval_project_isolation(app_client, admin_headers):
    requirement_id = _create_requirement(app_client, admin_headers)
    projects = app_client.get("/api/v1/projects", headers=admin_headers).json()["data"]
    other_project = next(item["id"] for item in projects if item["id"] != "ecommerce")
    other_admin = {**admin_headers, "X-Project-Id": other_project}
    base = f"/api/v1/requirements/{requirement_id}/approval"

    assert app_client.get(base, headers=other_admin).status_code == 404
    assert app_client.post(
        base + "/comments", headers=other_admin, json={"comment": "跨项目评论"}
    ).status_code == 404

    outsider = _member_headers("开发者", other_project)
    assert app_client.get(base, headers=outsider).status_code == 404
    forbidden = {**outsider, "X-Project-Id": "ecommerce"}
    assert app_client.get(base, headers=forbidden).status_code == 403

    with SessionLocal() as db:
        assert db.get(Requirement, requirement_id) is not None
        assert db.scalar(select(RequirementApproval).where(
            RequirementApproval.requirement_id == requirement_id
        )) is None


def test_empty_submission_comment_is_valid(app_client, admin_headers):
    requirement_id = _create_requirement(app_client, admin_headers)
    response = app_client.post(f'/api/v1/requirements/{requirement_id}/approval/submit',
                              headers=admin_headers, json={})
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert result['status'] == '待评审' and result['round'] == 1
    assert len(result['events']) == 1 and result['events'][0]['content'] == '提交评审'


def test_concurrent_first_submit_has_one_round_and_controlled_conflict(app_client, admin_headers):
    from app.models import RequirementApprovalEvent
    from app.routers.testing import RequirementApprovalInput, submit_requirement_approval
    requirement_id = _create_requirement(app_client, admin_headers)
    barrier = Barrier(2)

    def submit(index):
        with SessionLocal() as db:
            user = db.get(User, 'U-001')
            barrier.wait(timeout=5)
            try:
                result = submit_requirement_approval(requirement_id, RequirementApprovalInput(comment=f'并发{index}'),
                                                     'ecommerce', user, db)
                return 200, result['data']
            except HTTPException as error:
                db.rollback()
                return error.status_code, error.detail

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, [1, 2]))
    assert sorted(code for code, _ in results) == [200, 409]
    with SessionLocal() as db:
        record = db.scalar(select(RequirementApproval).where(RequirementApproval.requirement_id == requirement_id))
        assert record.round == 1 and record.status == '待评审'
        assert db.scalar(select(func.count()).select_from(RequirementApprovalEvent).where(
            RequirementApprovalEvent.requirement_id == requirement_id)) == 1
        assert db.scalar(select(func.count()).select_from(TraceAuditLog).where(
            TraceAuditLog.entity_id == requirement_id, TraceAuditLog.action == 'requirement_approval_submit')) == 1
