"""项目空间动态添加：任何登录用户可建、创建者成为项目管理员、仓库地址校验与更新。"""
from __future__ import annotations


def _new_user(client, admin_headers, email: str, role: str = "开发者") -> dict[str, str]:
    invite = client.post("/api/v1/auth/invites",
                         headers={"Authorization": admin_headers["Authorization"]},
                         json={"email": email, "role": role}).json()["data"]
    accepted = client.post("/api/v1/auth/invites/accept",
                           json={"token": invite["token"], "name": email.split("@")[0],
                                 "password": "Passw0rd!"}).json()["data"]
    return {"Authorization": f"Bearer {accepted['accessToken']}"}


def test_any_user_can_create_project_space(app_client, admin_headers) -> None:
    headers = _new_user(app_client, admin_headers, "pytest-space@corp.com")

    created = app_client.post("/api/v1/projects", headers=headers, json={
        "name": "星辰支付项目", "description": "支付链路", "repoUrl": "https://git.example.com/pay/core.git",
    })
    assert created.status_code == 200, created.text
    project = created.json()["data"]
    assert project["name"] == "星辰支付项目"
    assert project["repoUrl"] == "https://git.example.com/pay/core.git"
    # 创建者自动成为项目管理员
    roles = {m["name"]: m["role"] for m in project["members"]}
    assert "管理员" in roles.values()

    # 新用户的项目列表里能看到，且可直接访问该项目
    listed = app_client.get("/api/v1/projects", headers=headers).json()["data"]
    assert any(p["id"] == project["id"] for p in listed)
    detail = app_client.get(f"/api/v1/projects/{project['id']}", headers=headers)
    assert detail.status_code == 200

    # 创建者可修改仓库地址
    updated = app_client.put(f"/api/v1/projects/{project['id']}", headers=headers,
                             json={"repoUrl": "/Users/me/pay-core"})
    assert updated.status_code == 200
    assert updated.json()["data"]["repoUrl"] == "/Users/me/pay-core"

    # 清空仓库地址
    cleared = app_client.put(f"/api/v1/projects/{project['id']}", headers=headers, json={"repoUrl": ""})
    assert cleared.json()["data"]["repoUrl"] == ""


def test_repo_url_validation(app_client, admin_headers) -> None:
    bad = app_client.post("/api/v1/projects", headers=admin_headers,
                          json={"name": "坏地址项目", "repoUrl": "ftp://x/repo"})
    assert bad.status_code == 400
    assert "http(s)" in bad.json()["message"]

    ssh = app_client.post("/api/v1/projects", headers=admin_headers,
                          json={"name": "ssh 地址项目", "repoUrl": "git@git.example.com:team/repo.git"})
    assert ssh.status_code == 200
    assert ssh.json()["data"]["repoUrl"].startswith("git@")

    empty_name = app_client.post("/api/v1/projects", headers=admin_headers, json={"name": "   "})
    assert empty_name.status_code in (400, 422)


def test_project_isolation_for_non_member(app_client, admin_headers) -> None:
    """新建的项目默认只有创建者：其他用户访问应 403/404。"""
    owner = _new_user(app_client, admin_headers, "pytest-space-owner@corp.com")
    outsider = _new_user(app_client, admin_headers, "pytest-space-outsider@corp.com")
    project = app_client.post("/api/v1/projects", headers=owner, json={"name": "隔离项目"}).json()["data"]

    denied = app_client.get(f"/api/v1/projects/{project['id']}", headers=outsider)
    assert denied.status_code in (403, 404)
    assert all(p["id"] != project["id"] for p in app_client.get("/api/v1/projects", headers=outsider).json()["data"])