"""仓库接入：克隆/同步/删除 + 项目本地路径自动绑定 + 变更影响自动带出。"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x",
    "GIT_TERMINAL_PROMPT": "0",
    "PATH": "/usr/bin:/bin:/usr/local/bin",
}


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=GIT_ENV)


@pytest.fixture()
def source_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "source"
    repo.mkdir()
    _git("init", "-b", "main", cwd=repo)
    (repo / "A.java").write_text("class A {}", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-m", "init", cwd=repo)
    return repo


@pytest.fixture(autouse=True)
def repo_root(tmp_path: Path, monkeypatch):
    root = tmp_path / "managed"
    monkeypatch.setenv("REPO_ROOT", str(root))
    yield root


def _wait_task(client, headers, task_id: str, timeout: float = 60) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        cur = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
        if cur["status"] != "进行中":
            return cur
        time.sleep(0.3)
    raise AssertionError("task timeout")


def test_clone_binds_project_path(app_client, admin_headers, source_repo: Path) -> None:
    created = app_client.post("/api/v1/repos", headers=admin_headers,
                              json={"name": "演示仓库", "url": str(source_repo), "branch": "main"})
    assert created.status_code == 200, created.text
    repo = created.json()["data"]
    assert repo["status"] == "未克隆"
    assert repo["path"].startswith(os.environ["REPO_ROOT"])

    started = app_client.post(f"/api/v1/repos/{repo['id']}/clone", headers=admin_headers)
    assert started.status_code == 200, started.text
    final = _wait_task(app_client, admin_headers, started.json()["data"]["id"])
    assert final["status"] == "已完成", final

    listed = app_client.get("/api/v1/repos", headers=admin_headers).json()["data"]
    mine = next(r for r in listed if r["id"] == repo["id"])
    assert mine["status"] == "已就绪"
    assert mine["commit"]
    assert Path(mine["path"], "A.java").exists()

    # 克隆完成后项目绑定了本地路径（变更影响页由此自动带出）
    project = app_client.get("/api/v1/projects/ecommerce", headers=admin_headers).json()["data"]
    assert project["repoPath"] == mine["path"]
    assert project["repoUrl"] == str(source_repo)

    # 再次克隆：已有内容应备份并成功（不报目录非空）
    again = app_client.post(f"/api/v1/repos/{repo['id']}/clone", headers=admin_headers)
    assert _wait_task(app_client, admin_headers, again.json()["data"]["id"])["status"] == "已完成"


def test_sync_updates_commit(app_client, admin_headers, source_repo: Path) -> None:
    repo = app_client.post("/api/v1/repos", headers=admin_headers,
                           json={"name": "同步仓库", "url": str(source_repo)}).json()["data"]
    task = app_client.post(f"/api/v1/repos/{repo['id']}/clone", headers=admin_headers).json()["data"]
    _wait_task(app_client, admin_headers, task["id"])
    before = next(r for r in app_client.get("/api/v1/repos", headers=admin_headers).json()["data"]
                  if r["id"] == repo["id"])["commit"]

    (source_repo / "B.java").write_text("class B {}", encoding="utf-8")
    _git("add", ".", cwd=source_repo)
    _git("commit", "-m", "second", cwd=source_repo)

    sync = app_client.post(f"/api/v1/repos/{repo['id']}/sync", headers=admin_headers)
    final = _wait_task(app_client, admin_headers, sync.json()["data"]["id"])
    assert final["status"] == "已完成", final
    after = next(r for r in app_client.get("/api/v1/repos", headers=admin_headers).json()["data"]
                 if r["id"] == repo["id"])
    assert after["commit"] != before
    assert Path(after["path"], "B.java").exists()


def test_clone_failure_records_reason(app_client, admin_headers, tmp_path: Path) -> None:
    repo = app_client.post("/api/v1/repos", headers=admin_headers,
                           json={"name": "坏仓库", "url": str(tmp_path / "no-such-repo")}).json()["data"]
    task = app_client.post(f"/api/v1/repos/{repo['id']}/clone", headers=admin_headers).json()["data"]
    final = _wait_task(app_client, admin_headers, task["id"])
    assert final["status"] == "失败"
    mine = next(r for r in app_client.get("/api/v1/repos", headers=admin_headers).json()["data"]
                if r["id"] == repo["id"])
    assert mine["status"] == "失败"
    assert mine["error"]


def test_validation_and_delete(app_client, admin_headers, source_repo: Path) -> None:
    bad = app_client.post("/api/v1/repos", headers=admin_headers, json={"name": "x", "url": "ftp://x"})
    assert bad.status_code == 400
    dup = app_client.post("/api/v1/repos", headers=admin_headers,
                          json={"name": "重名", "url": str(source_repo)}).json()["data"]
    again = app_client.post("/api/v1/repos", headers=admin_headers, json={"name": "重名", "url": str(source_repo)})
    assert again.status_code == 409

    task = app_client.post(f"/api/v1/repos/{dup['id']}/clone", headers=admin_headers).json()["data"]
    _wait_task(app_client, admin_headers, task["id"])
    path = Path(next(r for r in app_client.get("/api/v1/repos", headers=admin_headers).json()["data"]
                     if r["id"] == dup["id"])["path"])
    assert path.exists()

    removed = app_client.delete(f"/api/v1/repos/{dup['id']}?removeFiles=true", headers=admin_headers)
    assert removed.status_code == 200
    assert not path.exists()
    project = app_client.get("/api/v1/projects/ecommerce", headers=admin_headers).json()["data"]
    assert project["repoPath"] == ""  # 删除时解绑


def test_project_manual_repo_path(app_client, admin_headers) -> None:
    updated = app_client.put("/api/v1/projects/ecommerce", headers=admin_headers,
                             json={"repoPath": "/tmp/manual-repo"})
    assert updated.status_code == 200
    assert updated.json()["data"]["repoPath"] == "/tmp/manual-repo"
    bad = app_client.put("/api/v1/projects/ecommerce", headers=admin_headers, json={"repoPath": "relative"})
    assert bad.status_code == 400
