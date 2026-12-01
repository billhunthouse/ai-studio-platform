"""P2 补齐（对照代码分析手册）：符号详情、调用关系、路径、覆盖估算、用例↔代码关联、按函数影响。"""
from __future__ import annotations

import time
from pathlib import Path

JAVA = {
    "Ctrl.java": "package d;\npublic class Ctrl {\n    private Service service;\n    public Object create(Long id) {\n        return service.createOrder(id);\n    }\n}\n",
    "Service.java": "package d;\npublic class Service {\n    private Repo repo;\n    public Object createOrder(Long id) {\n        lock(id);\n        return repo.insert(id);\n    }\n    private void lock(Long id) { }\n}\n",
    "Repo.java": "package d;\npublic class Repo {\n    public Object insert(Long id) { return null; }\n}\n",
    "ServiceTest.java": "package d;\npublic class ServiceTest {\n    public void t() {\n        service.createOrder(1L);\n    }\n}\n",
}


def _build(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    for name, text in JAVA.items():
        folder = repo / ("src/test/java" if "Test" in name else "src/main/java")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    return repo


def _seed(pid: str = "ecommerce", repo_id: str = "R-T") -> None:
    from app import callgraph
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceCodeArtifact
    from app.store import store

    graph = callgraph.scan_repo(Path("/tmp/__nonexistent__")) if False else None  # noqa: F841
    with SessionLocal() as db:
        db.merge(TraceApi(id="api:POST:/api/orders", project_id=pid, method="POST", path="/api/orders",
                          summary="下单", service="order", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:ctrl-create", project_id=pid, repo="测试服务", service="order",
                                   api_id="api:POST:/api/orders", file_path="src/main/java/Ctrl.java",
                                   entry_point="Ctrl#create", status="active"))
        db.commit()
    store.put("repos", repo_id, {
        "id": repo_id, "projectId": pid, "name": "测试服务", "system": "订单域", "role": "backend",
        "url": "/tmp/x", "branch": "main", "path": "/tmp/x", "status": "已就绪", "commit": "abc",
        "error": "", "sizeMb": 0, "createdBy": "t", "createdAt": "", "lastSyncAt": "",
    })
    store.put("testCases", "TC-LINK-1", {
        "id": "TC-LINK-1", "projectId": pid, "title": "下单链路用例",
        "relatedApi": "", "caseType": "functional", "expected": "",
    })


def test_symbol_calls_path_coverage(app_client, admin_headers, tmp_path: Path) -> None:
    from app import callgraph

    repo = _build(tmp_path)
    _seed()
    graph = callgraph.scan_repo(repo)
    callgraph.save_graph("ecommerce", str(repo), graph, repo_id="R-T", repo_name="测试服务")

    sym = app_client.get("/api/v1/trace/callgraph/symbol?repoId=R-T&methodId=Service%23createOrder",
                         headers=admin_headers).json()["data"]
    assert sym["callers"] == ["Ctrl#create"]
    assert sym["callees"] == ["Repo#insert", "Service#lock"]
    assert sym["directTest"] is True  # 测试里 service.createOrder 精确引用
    assert sym["testStatus"] == "direct"
    assert sym["fanIn"] == 1

    indirect = app_client.get("/api/v1/trace/callgraph/symbol?repoId=R-T&methodId=Repo%23insert",
                              headers=admin_headers).json()["data"]
    assert indirect["testStatus"] == "indirect"  # 仅被走通（createOrder→insert），无直接测试

    calls = app_client.get("/api/v1/trace/callgraph/calls?repoId=R-T&method=Service%23createOrder&up=2&down=2",
                           headers=admin_headers).json()["data"]
    assert calls["up"][0][0]["id"] == "Ctrl#create"
    assert {c["id"] for c in calls["down"][0]} == {"Repo#insert", "Service#lock"}

    path = app_client.get("/api/v1/trace/callgraph/path?repoId=R-T&fromMethod=Ctrl%23create&toMethod=Repo%23insert",
                          headers=admin_headers).json()["data"]
    assert path["path"] == ["Ctrl#create", "Service#createOrder", "Repo#insert"]
    assert path["steps"] == 2

    cov = app_client.get("/api/v1/trace/callgraph/coverage?repoId=R-T", headers=admin_headers).json()["data"]
    assert cov["methods"] == 4  # 只统计主代码：Ctrl / Service(2) / Repo
    assert cov["directTest"] == 1  # 仅 createOrder 被测试直接引用
    # 入口 Ctrl#create 没有被测试直接走到，也没有从被测试方法反向可达 → 接口未覆盖
    assert cov["apis"] == 1 and cov["apisCovered"] == 0
    assert "不执行代码" in cov["note"]
    # 未测函数按被调用次数排序：lock 被 createOrder 调用
    assert any(item["id"] == "Ctrl#create" for item in cov["untested"])

    runs = app_client.get("/api/v1/trace/callgraph/runs", headers=admin_headers).json()["data"]
    assert runs and runs[0]["repoName"] == "测试服务"


def test_case_link_and_function_impact(app_client, admin_headers, tmp_path: Path) -> None:
    from app import callgraph

    repo = _build(tmp_path)
    _seed()
    graph = callgraph.scan_repo(repo)
    callgraph.save_graph("ecommerce", str(repo), graph, repo_id="R-T", repo_name="测试服务")

    linked = app_client.post("/api/v1/trace/case-links", headers=admin_headers, json={
        "caseId": "TC-LINK-1", "repoId": "R-T", "methodId": "Service#createOrder",
    })
    assert linked.status_code == 200, linked.text
    assert linked.json()["data"]["codeLinks"][0]["methodId"] == "Service#createOrder"

    # 关联不存在的方法 → 400
    bad = app_client.post("/api/v1/trace/case-links", headers=admin_headers, json={
        "caseId": "TC-LINK-1", "repoId": "R-T", "methodId": "No#such",
    })
    assert bad.status_code == 400

    # 按一个函数分析：假设改 Service#createOrder → Ctrl 接口受影响 + 代码关联用例被推荐
    resp = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers, json={
        "mode": "function", "repoId": "R-T", "methodId": "Service#createOrder",
    })
    assert resp.status_code == 200, resp.text
    result = resp.json()["data"]
    assert result["methodLevel"] is True
    assert result["changedMethods"][0]["id"] == "Service#createOrder"
    affected = {a["apiId"]: a for a in result["affectedApis"] + result["uncoveredApis"]}
    assert "api:POST:/api/orders" in affected
    assert {c["caseId"] for c in result["recommendedCases"]} >= {"TC-LINK-1"}
    assert any("代码关联" in c["reason"] for c in result["recommendedCases"])
    # 受影响但没有测试保护：入口 Ctrl#create 没被测试走到（downstream 不算「受影响」）
    untested = {m["method"] for m in result["untestedAffectedMethods"]}
    assert "Ctrl#create" in untested

    # 解绑
    removed = app_client.delete("/api/v1/trace/case-links?caseId=TC-LINK-1&repoId=R-T&methodId=Service%23createOrder",
                                headers=admin_headers)
    assert removed.status_code == 200
    assert removed.json()["data"]["codeLinks"] == []
