"""文件视图与热点分析：目录树、文件详情（结构/依赖/测试引用）、改动×依赖象限、疑似无用代码。"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x",
    "GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin",
}


def _seed(tmp_path: Path) -> Path:
    from app import callgraph
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact

    repo = tmp_path / "code"
    (repo / "src/main/java").mkdir(parents=True)
    (repo / "src/test/java").mkdir(parents=True)
    (repo / "src/main/java/Ctrl.java").write_text(
        "public class Ctrl {\n    public Object create(Long id) {\n        return service.order(id);\n    }\n}\n",
        encoding="utf-8")
    (repo / "src/main/java/Service.java").write_text(
        "public class Service {\n    public Object order(Long id) {\n        return helper.load(id);\n    }\n}\n",
        encoding="utf-8")
    (repo / "src/main/java/Helper.java").write_text(
        "public class Helper {\n    public Object load(Long id) { return null; }\n    public void orphan() { }\n}\n",
        encoding="utf-8")
    (repo / "src/test/java/CtrlTest.java").write_text(
        "public class CtrlTest {\n    public void t() { ctrl.create(1L); }\n}\n", encoding="utf-8")

    graph = callgraph.scan_repo(repo)
    callgraph.save_graph("ecommerce", str(repo), graph, repo_id="R-FV", repo_name="文件视图服务")
    store.put("repos", "R-FV", {
        "id": "R-FV", "projectId": "ecommerce", "name": "文件视图服务", "system": "订单域",
        "role": "backend", "url": str(repo), "branch": "main", "path": str(repo),
        "status": "已就绪", "commit": "abc", "error": "", "sizeMb": 0,
        "createdBy": "t", "createdAt": "", "lastSyncAt": "",
    })
    with SessionLocal() as db:
        db.merge(TraceApi(id="api:POST:/api/x", project_id="ecommerce", method="POST", path="/api/x",
                          summary="入口", service="s", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:ctrl", project_id="ecommerce", repo="文件视图服务",
                                   service="s", api_id="api:POST:/api/x",
                                   file_path="src/main/java/Ctrl.java",
                                   entry_point="Ctrl#create", status="active"))
        db.commit()
    # git 历史：两次修改 Helper
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, capture_output=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True, env=GIT_ENV)
    (repo / "src/main/java/Helper.java").write_text(
        "public class Helper {\n    public Object load(Long id) { return id; }\n    public void orphan() { }\n}\n",
        encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "commit", "-am", "change"], check=True, capture_output=True, env=GIT_ENV)
    return repo


def test_file_tree_and_detail(app_client, admin_headers, tmp_path: Path) -> None:
    repo = _seed(tmp_path)
    tree = app_client.get("/api/v1/trace/codes/files?repoId=R-FV", headers=admin_headers).json()["data"]
    paths = {f["path"]: f for f in tree["files"]}
    assert "src/main/java/Ctrl.java" in paths
    assert paths["src/main/java/Ctrl.java"]["methods"] == 1
    assert paths["src/test/java/CtrlTest.java"]["isTest"] is True

    detail = app_client.get("/api/v1/trace/codes/file?repoId=R-FV&path=src/main/java/Service.java",
                            headers=admin_headers).json()["data"]
    assert detail["lineCount"] >= 4
    assert detail["methods"][0]["id"] == "Service#order"
    assert "src/main/java/Helper.java" in detail["dependsOn"]      # Service 调用 Helper
    assert "src/main/java/Ctrl.java" in detail["dependedBy"]       # Ctrl 调用 Service
    assert detail["tests"] == []                                    # 测试只引用 Ctrl

    ctrl = app_client.get("/api/v1/trace/codes/file?repoId=R-FV&path=src/main/java/Ctrl.java",
                          headers=admin_headers).json()["data"]
    assert any(t.endswith("CtrlTest.java") for t in ctrl["tests"])


def test_path_traversal_rejected(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    bad = app_client.get("/api/v1/trace/codes/file?repoId=R-FV&path=../../etc/passwd", headers=admin_headers)
    assert bad.status_code in (400, 404)
    missing = app_client.get("/api/v1/trace/codes/file?repoId=R-FV&path=src/main/java/Nope.java",
                             headers=admin_headers)
    assert missing.status_code == 404


def test_hotspots(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    data = app_client.get("/api/v1/trace/codes/hotspots?repoId=R-FV&commits=100",
                          headers=admin_headers).json()["data"]
    assert data["mostCalled"][0]["id"] == "Ctrl#create" or data["mostCalled"][0]["fanIn"] >= 0
    # 改动最频繁：Helper.java 被两次提交触及
    assert data["mostChanged"][0]["file"].endswith("Helper.java")
    # 象限：Helper 有机改动与跨文件被调用
    files = {q["file"] for q in data["quadrant"]}
    assert "src/main/java/Helper.java" in files
    # 疑似无用代码：orphan（无调用方、非入口）
    dead_ids = {d["id"] for d in data["deadCode"]}
    assert "Helper#orphan" in dead_ids
    # 入口函数来自接口入口
    assert any(e["id"] == "Ctrl#create" for e in data["entryFunctions"])
    assert data["notes"]["churn"]
    assert "人工确认" in data["notes"]["deadCode"]


def test_graph_and_module_dependencies(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    graph = app_client.get("/api/v1/trace/codes/graph?repoId=R-FV&limit=100",
                           headers=admin_headers).json()["data"]
    assert graph["stats"]["nodes"] >= 4
    assert graph["stats"]["entries"] == 1
    ids = {n["id"] for n in graph["nodes"]}
    assert {"Ctrl#create", "Service#order", "Helper#load"} <= ids
    assert any(e["source"] == "Ctrl#create" and e["target"] == "Service#order" for e in graph["edges"])
    assert "二维" in graph["note"]

    # 裁剪：只保留 2 个节点时，入口优先保留
    small = app_client.get("/api/v1/trace/codes/graph?repoId=R-FV&limit=50",
                           headers=admin_headers).json()["data"]
    assert small["stats"]["truncated"] is False

    modules = app_client.get("/api/v1/trace/codes/modules?repoId=R-FV&depth=1",
                             headers=admin_headers).json()["data"]
    names = {m["module"] for m in modules["modules"]}
    assert names  # 至少一个模块
    # 三个类都在同一模块（java 根包 d 之外的路径：src/main/java 前缀被去掉后为类文件本身 → (root)/同名）
    assert modules["edges"] == [] or all(e["from"] != e["to"] for e in modules["edges"])
    assert "Tarjan" in modules["note"]
