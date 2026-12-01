"""多仓库联动：项目一次关联多个工程、跨系统/前后端调用关系发现、影响跨仓库扩展。"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x",
    "GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin",
}


def _wait(client, headers, task_id: str, timeout: float = 40) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        cur = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
        if cur["status"] != "进行中":
            return cur
        time.sleep(0.2)
    raise AssertionError("timeout")


def _put_repo(pid: str, repo_id: str, *, name: str, path: Path, role: str = "backend", url: str = "") -> None:
    from app.store import store

    store.put("repos", repo_id, {
        "id": repo_id, "projectId": pid, "name": name, "system": name, "role": role,
        "url": url or str(path), "branch": "main", "path": str(path), "status": "已就绪",
        "commit": "abc", "error": "", "sizeMb": 0, "createdBy": "t",
        "createdAt": "2026-11-30 00:00:00", "lastSyncAt": "",
    })


def test_project_create_with_multiple_repos(app_client, admin_headers) -> None:
    resp = app_client.post("/api/v1/projects", headers=admin_headers, json={
        "name": "多仓库项目", "description": "微服务 + 前端",
        "repos": [
            {"name": "订单服务", "url": "https://git.example.com/order.git", "role": "backend", "system": "订单域"},
            {"name": "商城前端", "url": "https://git.example.com/mall-web.git", "role": "frontend", "system": "商城"},
        ],
    })
    assert resp.status_code == 200, resp.text
    project = resp.json()["data"]
    assert len(project["repos"]) == 2
    assert {r["role"] for r in project["repos"]} == {"backend", "frontend"}
    assert project["repoUrl"] == "https://git.example.com/order.git"  # 默认取第一个后端仓库
    listed = app_client.get(f"/api/v1/repos", headers={**admin_headers, "X-Project-Id": project["id"]}).json()["data"]
    assert {r["system"] for r in listed} == {"订单域", "商城"}

    dup = app_client.post("/api/v1/projects", headers=admin_headers, json={
        "name": "重名仓库项目",
        "repos": [{"name": "A", "url": "/tmp/a"}, {"name": "A", "url": "/tmp/b"}],
    })
    assert dup.status_code == 400
    bad_role = app_client.post("/api/v1/projects", headers=admin_headers, json={
        "name": "坏角色", "repos": [{"name": "X", "url": "/tmp/x", "role": "mobile"}],
    })
    assert bad_role.status_code in (400, 422)


def test_cross_repo_linkage_and_impact(app_client, admin_headers, tmp_path: Path) -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceCodeArtifact

    # 三个工程：上游服务调用、被调后端服务、前端页面
    repo_a = tmp_path / "order-client"
    (repo_a / "src/main/java/com/a").mkdir(parents=True)
    (repo_a / "src/main/java/com/a/OrderClient.java").write_text(
        'class OrderClient { String url = "/api/orders"; }', encoding="utf-8")

    repo_b = tmp_path / "order-service"
    (repo_b / "src/main/java/com/b").mkdir(parents=True)
    controller = repo_b / "src/main/java/com/b/OrderController.java"
    controller.write_text(
        "class OrderController {\n"
        "    public Object create(Long userId) {\n"
        "        return null;\n"
        "    }\n"
        "}\n", encoding="utf-8")

    repo_c = tmp_path / "mall-web"
    (repo_c / "src").mkdir(parents=True)
    (repo_c / "src/OrderPage.tsx").write_text(
        'export const api = (id) => fetch(`/api/orders`);', encoding="utf-8")

    api_id = "api:POST:/api/orders"
    with SessionLocal() as db:
        db.merge(TraceApi(id=api_id, project_id="ecommerce", method="POST", path="/api/orders",
                          summary="下单", service="order", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:order-create", project_id="ecommerce", repo="订单服务",
                                   service="order", api_id=api_id,
                                   file_path="src/main/java/com/b/OrderController.java",
                                   entry_point="OrderController#create", status="active"))
        db.commit()

    _put_repo("ecommerce", "R-UP", name="上游调用服务", path=repo_a)
    _put_repo("ecommerce", "R-BE", name="订单服务", path=repo_b)
    _put_repo("ecommerce", "R-FE", name="商城前端", path=repo_c, role="frontend")

    task = app_client.post("/api/v1/trace/callgraph/scan-all", headers=admin_headers).json()["data"]
    assert _wait(app_client, admin_headers, task["id"])["status"] == "已完成"

    link_doc = app_client.get("/api/v1/trace/callgraph/linkage", headers=admin_headers).json()["data"]
    assert link_doc["ready"] is True
    kinds = {(link["kind"], link["fromRepo"], link["toRepo"]) for link in link_doc["links"] if link["apiId"] == api_id}
    assert ("backend", "上游调用服务", "订单服务") in kinds
    assert ("frontend", "商城前端", "订单服务") in kinds

    # 修改订单服务的方法 → 影响分析应给出跨系统调用方与前端调用点
    subprocess.run(["git", "init", "-b", "main", str(repo_b)], check=True, capture_output=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(repo_b), "add", "."], check=True, capture_output=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(repo_b), "commit", "-m", "init"], check=True, capture_output=True, env=GIT_ENV)
    controller.write_text(controller.read_text(encoding="utf-8").replace(
        "return null;", "int total = 1;\n        return total;"), encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_b), "commit", "-am", "change"], check=True, capture_output=True, env=GIT_ENV)

    result = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers, json={
        "mode": "git", "repoId": "R-BE", "baseRef": "HEAD~1", "headRef": "HEAD",
    }).json()["data"]
    assert result["analyzedRepo"]["name"] == "订单服务"
    assert any(a["apiId"] == api_id for a in result["affectedApis"] + result["uncoveredApis"])
    assert any(link["fromRepo"] == "上游调用服务" for link in result["crossSystemCallers"])
    assert any(link["fromRepo"] == "商城前端" for link in result["frontendImpacts"])
    assert any(f["fromFile"].endswith("OrderPage.tsx") for f in result["frontendImpacts"])
    assert result["calledApis"] == []  # 后端仓库不是调用方

    # 前端改动 → 需要回归的后端接口
    subprocess.run(["git", "init", "-b", "main", str(repo_c)], check=True, capture_output=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(repo_c), "add", "."], check=True, capture_output=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(repo_c), "commit", "-m", "init"], check=True, capture_output=True, env=GIT_ENV)
    (repo_c / "src/OrderPage.tsx").write_text(
        'export const api = (id) => fetch(`/api/orders`, { method: "POST" });', encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_c), "commit", "-am", "fe"], check=True, capture_output=True, env=GIT_ENV)

    fe = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers, json={
        "mode": "git", "repoId": "R-FE", "baseRef": "HEAD~1", "headRef": "HEAD",
    }).json()["data"]
    assert any(item["apiId"] == api_id for item in fe["calledApis"])


def test_linkage_requires_ready_repos(app_client, admin_headers) -> None:
    resp = app_client.post("/api/v1/trace/callgraph/scan-all", headers=admin_headers)
    # 已注册仓库中若无「已就绪」则 400；有则正常派发
    assert resp.status_code in (200, 400)
