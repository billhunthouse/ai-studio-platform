from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta, date
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import (
    ROLE_ADMIN,
    ROLE_DEVELOPER,
    get_current_user,
    hash_password,
    hash_token,
    project_scope,
    require_roles,
    verify_password,
)
from ..codex_quota import QuotaUnavailable, subscription_quota
from ..config import settings
from ..db import get_db
from ..logic import now_label
from ..models import Invite, Project, ProjectMember, RefreshToken, User
from ..quality.engine import CATALOG, MARKET_SKILLS
from ..quality.market import market_entry
from ..response import ok
from pydantic import BaseModel
from ..schemas import (
    ApiKeyCreate, InviteMember, PasswordChange, PermissionsUpdate, ProfileUpdate, RoleUpdate, SkillUpdate,
)
from ..store import store
from .projects import project_public

router = APIRouter()


def must(collection: str, doc_id: str, project_id: str | None = None) -> dict[str, Any]:
    item = store.get(collection, doc_id, project_id)
    if not item:
        raise HTTPException(404, f"{collection} 不存在: {doc_id}")
    return item


def project_ids_for(user: User, db: Session) -> list[Project]:
    if user.role == ROLE_ADMIN:
        return db.scalars(select(Project).where(Project.status != "已归档").order_by(Project.created_at)).all()
    return db.scalars(
        select(Project)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == user.id, Project.status != "已归档")
        .order_by(Project.created_at)
    ).all()


def user_public(user: User, db: Session) -> dict[str, Any]:
    project_count = db.scalar(
        select(func.count(ProjectMember.id)).where(ProjectMember.user_id == user.id)
    ) or 0
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "dept": user.dept,
        "phone": user.phone,
        "title": user.title,
        "bio": user.bio,
        "status": user.status,
        "projectCount": project_count,
        "lastLogin": user.last_login.strftime("%Y-%m-%d %H:%M") if user.last_login else "-",
    }


# ---------------- dashboard ----------------
def can_read_subscription(user: User) -> bool:
    return bool(settings.codex_quota_account_id and user.id == settings.codex_quota_viewer_id and user.role == ROLE_ADMIN)


@router.get("/profile/codex-quota")
async def codex_quota(response: Response, user: User = Depends(get_current_user)) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    if not can_read_subscription(user):
        raise HTTPException(403, "当前账号未绑定此订阅")
    try:
        return ok(await subscription_quota())
    except QuotaUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """工作台真实统计：全部从 store / 关系库现算，不再返回 seed 里的静态假数。

    保留 seed 中的版式字段（如提示文案），但所有数字指标按真实数据覆盖。
    """
    data = dict(store.single("dashboard", {}) or {})
    projects = project_ids_for(user, db)
    project_records = [project_public(project, db) for project in projects]
    project_keys = {str(p.get("id")) for p in project_records}

    def in_user_projects(item: dict[str, Any]) -> bool:
        pid = str(item.get("projectId") or item.get("project_id") or "")
        return not pid or pid in project_keys

    requirements = [r for r in store.all("requirements") if in_user_projects(r)]
    cases = [c for c in store.all("testCases") if in_user_projects(c)]
    tasks = [t for t in store.all("taskHistory") if in_user_projects(t)]
    reports = [r for r in store.all("reports") if in_user_projects(r)]
    api_defs = [a for a in store.all("apiDefs") if in_user_projects(a)]

    # 状态值可能是中文或英文，统一归一
    passed = sum(1 for c in cases if str(c.get("status", "")).lower() in {"passed", "通过", "approved"})
    failed = sum(1 for c in cases if str(c.get("status", "")).lower() in {"failed", "失败", "rejected"})
    executed = passed + failed
    pass_rate = round(passed * 100 / executed, 1) if executed else 0.0

    running = [t for t in tasks if str(t.get("status", "")).lower() in {"running", "进行中", "处理中"}]
    pending = [t for t in tasks if str(t.get("status", "")).lower() in {"pending", "待处理", "待评审"}]

    # 前端汇总卡读 data.stats，按同一口径覆盖成真实值
    stats = [
        {"label": "我的项目", "value": len(project_records)},
        {"label": "本周生成用例", "value": len(cases)},
        {"label": "测试通过率", "value": f"{pass_rate}%"},
        {"label": "本月 Token 消耗", "value": "-"},
    ]

    data.update({
        "projectCount": len(project_records),
        "requirementCount": len(requirements),
        "caseCount": len(cases),
        "apiCount": len(api_defs),
        "taskCount": len(tasks),
        "runningTaskCount": len(running),
        "pendingCount": len(pending),
        "reportCount": len(reports),
        "passRate": pass_rate,
        "stats": stats,
        "projects": project_records,
        "recentTasks": list(reversed(tasks))[:5],
        "recentReports": list(reversed(reports))[:5],
        # main 引入：按订阅状态决定是否可见 Codex 额度
        "canReadCodexQuota": can_read_subscription(user),
    })
    return ok(data)


# ---------------- 内网文件传输 ----------------
@router.get("/fileshare")
def list_shares(
    project_id: str = "",
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    from .. import fileshare

    return ok(fileshare.list_files(project_id))


@router.post("/fileshare")
async def upload_share(
    file: UploadFile = File(...),
    ttlHours: int = Form(24),
    note: str = Form(""),
    projectId: str = Form(""),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    from .. import fileshare

    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"文件超过 {settings.max_upload_mb}MB")
    return ok(fileshare.upload(
        file.filename or "file", content,
        ttl_hours=ttlHours, uploaded_by=user.name, note=note, project_id=projectId,
    ))


@router.get("/fileshare/{code}/download")
def download_share(code: str, _: User = Depends(get_current_user)):
    from .. import fileshare

    found = fileshare.get_file(code)
    if not found:
        raise HTTPException(404, "文件不存在或已过期")
    item, path = found
    return FileResponse(path, filename=item.get("fileName") or "file")


@router.delete("/fileshare/{code}")
def delete_share(code: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    from .. import fileshare

    return ok(fileshare.remove(code))


# ---------------- skills ----------------
@router.get("/skills")
def list_skills(kind: str | None = None, _: User = Depends(get_current_user)) -> dict[str, Any]:
    items = [item for item in store.all("skills")
             if (item.get("id"), item.get("name")) != ("SK-2", "边界值分析")]
    if kind in (None, "Skill"):
        items.extend(market_entry(skill) for skill in MARKET_SKILLS)
    if kind:
        items = [item for item in items if item.get("kind") == kind]
    return ok(items)


@router.get("/skills/{skill_id}")
def get_skill(skill_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    if skill_id in CATALOG:
        return ok(market_entry(CATALOG[skill_id], details=True))
    return ok(must("skills", skill_id))


@router.post("/skills/{skill_id}/use")
def use_skill(skill_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    if skill_id in CATALOG:
        return ok(market_entry(CATALOG[skill_id]))
    skill = must("skills", skill_id)
    skill["calls"] = int(skill.get("calls", 0)) + 1
    store.put("skills", skill_id, skill)
    return ok(skill)


@router.put("/skills/{skill_id}")
def update_skill(
    skill_id: str,
    body: SkillUpdate,
    _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER)),
) -> dict[str, Any]:
    if skill_id in CATALOG:
        raise HTTPException(409, "内置质量 Skill 由项目注册表维护")
    skill = must("skills", skill_id)
    skill.update({key: value for key, value in body.model_dump().items() if value is not None})
    store.put("skills", skill_id, skill)
    return ok(skill)


# ---------------- team ----------------
@router.get("/team/members")
def list_members(
    _: User = Depends(require_roles(ROLE_ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    users = db.scalars(select(User).order_by(User.created_at)).all()
    return ok([user_public(user, db) for user in users])


@router.post("/team/members")
def invite_member(
    body: InviteMember,
    admin: User = Depends(require_roles(ROLE_ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = db.scalar(select(User).where(User.email == body.email))
    if existing and existing.password_hash:
        raise HTTPException(409, "该邮箱已激活")
    raw = secrets.token_urlsafe(32)
    invite = Invite(
        id=f"INV-{secrets.token_hex(6)}",
        email=body.email,
        role=body.role,
        token_hash=hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(days=7),
        created_by=admin.id,
    )
    db.add(invite)
    db.commit()
    link = f"{settings.frontend_url.rstrip('/')}/accept-invite?token={raw}"
    return ok({"invite": {"id": invite.id, "email": invite.email, "role": invite.role}, "link": link, "token": raw})


@router.patch("/team/members/{member_id}")
def update_member_role(
    member_id: str,
    body: RoleUpdate,
    _: User = Depends(require_roles(ROLE_ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, member_id)
    if not user:
        raise HTTPException(404, "用户不存在")
    if user.role == ROLE_ADMIN and body.role != ROLE_ADMIN:
        admins = db.scalar(select(func.count(User.id)).where(User.role == ROLE_ADMIN)) or 0
        if admins <= 1:
            raise HTTPException(400, "至少保留一个平台管理员")
    user.role = body.role
    db.commit()
    return ok([user_public(item, db) for item in db.scalars(select(User).order_by(User.created_at)).all()])


@router.delete("/team/members/{member_id}")
def remove_member(
    member_id: str,
    admin: User = Depends(require_roles(ROLE_ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if member_id == admin.id:
        raise HTTPException(400, "不能删除自己")
    user = db.get(User, member_id)
    if not user:
        raise HTTPException(404, "用户不存在")
    if user.role == ROLE_ADMIN:
        admins = db.scalar(select(func.count(User.id)).where(User.role == ROLE_ADMIN)) or 0
        if admins <= 1:
            raise HTTPException(400, "至少保留一个平台管理员")
    db.delete(user)
    db.commit()
    return ok([user_public(item, db) for item in db.scalars(select(User).order_by(User.created_at)).all()])


@router.get("/team/roles")
def list_roles(_: User = Depends(require_roles(ROLE_ADMIN))) -> dict[str, Any]:
    return ok(store.all("roles"))


@router.put("/team/roles/{name}")
def save_role(
    name: str,
    body: PermissionsUpdate,
    _: User = Depends(require_roles(ROLE_ADMIN)),
) -> dict[str, Any]:
    role = must("roles", name)
    role["permissions"] = body.permissions
    store.put("roles", name, role)
    return ok(store.all("roles"))


# ---------------- profile ----------------
@router.get("/profile")
def get_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    return ok(user_public(user, db))


@router.put("/profile")
def update_profile(
    body: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    for key, value in body.model_dump().items():
        if value is not None and hasattr(user, key):
            setattr(user, key, value)
    db.commit()
    return ok(user_public(user, db))


@router.post("/profile/password")
def change_password(
    body: PasswordChange,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not verify_password(body.oldPassword, user.password_hash):
        raise HTTPException(400, "当前密码错误")
    if len(body.newPassword) < 8:
        raise HTTPException(400, "新密码至少 8 位")
    user.password_hash = hash_password(body.newPassword)
    db.commit()
    return ok(None)


@router.get("/profile/assets")
def list_assets(user: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok([item for item in store.all("assets") if item.get("userId") in (None, user.id)])


class AssetRegister(BaseModel):
    name: str
    type: str  # 文档 / 表格 / 脚本 / 报告
    project: str = ""
    size: str = ""
    # 对话产物：内容不重复存储，记录来源坐标，下载时从会话重新提取
    sourceConversationId: str | None = None
    sourceMessageId: str | None = None
    sourceBlock: str | None = None  # table:<序号> / code:<序号>


@router.post("/profile/assets")
def register_asset(body: AssetRegister, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """登记产物元数据（批次 3 产物中心）：内容不重复存储，仅存来源坐标。"""
    record = {
        "id": f"AS-{secrets.token_hex(5)}",
        "name": body.name,
        "type": body.type,
        "project": body.project,
        "size": body.size or "—",
        "createdAt": now_label(),
        "userId": user.id,
        "source": {
            "conversationId": body.sourceConversationId,
            "messageId": body.sourceMessageId,
            "block": body.sourceBlock,
        },
    }
    store.put("assets", record["id"], record)
    return ok(record)


@router.get("/profile/keys")
def list_keys(user: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok([item for item in store.all("apiKeys") if item.get("userId") in (None, user.id)])


@router.post("/profile/keys")
def create_key(body: ApiKeyCreate, user: User = Depends(get_current_user)) -> dict[str, Any]:
    secret = f"ast_live_{secrets.token_urlsafe(24)}"
    record = {
        "id": f"AK-{secrets.token_hex(5)}",
        "name": body.name,
        "prefix": secret[:13],
        # 存哈希用于 X-Api-Key 鉴权（此前只存前缀，Key 无法真正用于接口调用）
        "secretHash": hashlib.sha256(secret.encode("utf-8")).hexdigest(),
        "createdAt": date.today().isoformat(),
        "lastUsed": "-",
        "status": "启用",
        "userId": user.id,
    }
    store.put("apiKeys", record["id"], record)
    return ok({"record": record, "secret": secret})


@router.post("/profile/keys/{key_id}/revoke")
def revoke_key(key_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    key = must("apiKeys", key_id)
    if key.get("userId") not in (None, user.id):
        raise HTTPException(403, "无权操作该 Key")
    key["status"] = "停用"
    store.put("apiKeys", key_id, key)
    return ok([item for item in store.all("apiKeys") if item.get("userId") in (None, user.id)])


# ---------------- versions ----------------
# 任务相关端点已迁移至 routers/tasks.py（地基一 W1：真实任务记录）


@router.get("/versions")
def list_versions(kind: str | None = None, pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = store.all("versions", pid)
    if kind:
        items = [item for item in items if item.get("kind") == kind]
    return ok(items)


@router.get("/versions/compare")
def compare_versions(a: str, b: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok({"left": must("versions", a, pid), "right": must("versions", b, pid)})
