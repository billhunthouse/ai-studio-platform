"""安全扫描（手册第 5 章）：规则命中、接口可达/测试标记、三维优先级、误报持久化、转缺陷草稿。"""
from __future__ import annotations

import time
from pathlib import Path


def _build_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sec"
    (repo / "src/main/java").mkdir(parents=True)
    (repo / "src/main/java/OrderController.java").write_text(
        'public class OrderController {\n'
        '    public Object query(String name) {\n'
        '        String sql = "select * from orders where name=\'" + name + "\'";\n'
        '        return db.executeQuery(sql);\n'
        '    }\n'
        '}\n', encoding="utf-8")
    (repo / "src/main/java/SecretHolder.java").write_text(
        'public class SecretHolder {\n'
        '    private String token = "AKIAABCDEFGHIJKLMNOP";\n'
        '}\n', encoding="utf-8")
    (repo / "src/main/java/TlsOff.java").write_text(
        'public class TlsOff {\n'
        '    public void init() { builder.setHostnameVerifier(new NoopHostnameVerifier()); }\n'
        '}\n', encoding="utf-8")
    (repo / "src/main/java/Safe.java").write_text(
        'public class Safe {\n'
        '    public Object q(Long id) {\n'
        '        return db.query("select * from orders where id=?", id);\n'
        '    }\n'
        '}\n', encoding="utf-8")
    return repo


def _seed(tmp_path: Path) -> None:
    import app.models  # noqa: F401
    from app import callgraph
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact

    repo = _build_repo(tmp_path)
    graph = callgraph.scan_repo(repo)
    callgraph.save_graph("ecommerce", str(repo), graph, repo_id="R-SEC", repo_name="安全演示服务")
    store.put("repos", "R-SEC", {
        "id": "R-SEC", "projectId": "ecommerce", "name": "安全演示服务", "system": "订单域",
        "role": "backend", "url": str(repo), "branch": "main", "path": str(repo),
        "status": "已就绪", "commit": "abc", "error": "", "sizeMb": 0,
        "createdBy": "t", "createdAt": "", "lastSyncAt": "",
    })
    with SessionLocal() as db:
        db.merge(TraceApi(id="api:GET:/api/orders", project_id="ecommerce", method="GET",
                          path="/api/orders", summary="查询订单", service="order",
                          status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:order-query", project_id="ecommerce", repo="安全演示服务",
                                   service="order", api_id="api:GET:/api/orders",
                                   file_path="src/main/java/OrderController.java",
                                   entry_point="OrderController#query", status="active"))
        db.commit()


def _wait(client, headers, task_id: str, timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        cur = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
        if cur["status"] != "进行中":
            return cur
        time.sleep(0.2)
    raise AssertionError("timeout")


def test_security_scan_marks_and_prioritizes(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    task = app_client.post("/api/v1/trace/security/scan", headers=admin_headers,
                           json={"repoId": "R-SEC"}).json()["data"]
    final = _wait(app_client, admin_headers, task["id"])
    assert final["status"] == "已完成", final

    scan = app_client.get("/api/v1/trace/security/latest?repoId=R-SEC", headers=admin_headers).json()["data"]
    assert scan["ready"] is True
    by_rule = {f["ruleId"]: f for f in scan["findings"]}
    assert "java-sql-concat" in by_rule
    assert "secret-aws-ak" in by_rule
    assert "java-tls-disable" in by_rule

    sql = by_rule["java-sql-concat"]
    assert sql["reachable"] is True          # 所在方法就是接口入口
    assert sql["testStatus"] == "none"       # 没有测试
    assert sql["critical"] is True           # 高危 + 可达 + 无测试
    # 排序：critical 在最前
    assert scan["findings"][0]["fingerprint"] == sql["fingerprint"]
    assert scan["stats"]["critical"] >= 1
    assert "依赖漏洞" in scan["stats"]["dependencies"] and "未检查" in scan["stats"]["dependencies"]

    # 不可达/非入口的密钥问题不是 critical
    assert by_rule["secret-aws-ak"]["reachable"] is False
    assert by_rule["secret-aws-ak"]["critical"] is False


def test_ignore_persists_across_rescan(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    task = app_client.post("/api/v1/trace/security/scan", headers=admin_headers,
                           json={"repoId": "R-SEC"}).json()["data"]
    _wait(app_client, admin_headers, task["id"])
    scan = app_client.get("/api/v1/trace/security/latest?repoId=R-SEC", headers=admin_headers).json()["data"]
    target = next(f for f in scan["findings"] if f["ruleId"] == "secret-aws-ak")

    ignored = app_client.post(f"/api/v1/trace/security/{scan['id']}/ignore", headers=admin_headers,
                              json={"fingerprint": target["fingerprint"], "reason": "演示用假 key"}).json()["data"]
    assert all(f["fingerprint"] != target["fingerprint"] for f in ignored["findings"])
    assert ignored["ignoredCount"] >= 1

    # 重新扫描：被忽略的问题不再出现
    task2 = app_client.post("/api/v1/trace/security/scan", headers=admin_headers,
                            json={"repoId": "R-SEC"}).json()["data"]
    _wait(app_client, admin_headers, task2["id"])
    scan2 = app_client.get("/api/v1/trace/security/latest?repoId=R-SEC", headers=admin_headers).json()["data"]
    assert all(f["ruleId"] != "secret-aws-ak" for f in scan2["findings"])
    ignores = app_client.get("/api/v1/trace/security/ignores", headers=admin_headers).json()["data"]
    assert any(i["fingerprint"] == target["fingerprint"] for i in ignores)


def test_convert_to_defect_draft(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    task = app_client.post("/api/v1/trace/security/scan", headers=admin_headers,
                           json={"repoId": "R-SEC"}).json()["data"]
    _wait(app_client, admin_headers, task["id"])
    scan = app_client.get("/api/v1/trace/security/latest?repoId=R-SEC", headers=admin_headers).json()["data"]
    finding = scan["findings"][0]

    draft = app_client.post(f"/api/v1/trace/security/{scan['id']}/defect", headers=admin_headers,
                            json={"fingerprint": finding["fingerprint"]}).json()["data"]
    assert draft["status"] == "待确认"           # 两阶段：先草稿
    assert draft["source"] == "评审发现"
    assert draft["title"].startswith("[安全]")
    assert draft["evidence"]["ruleId"] == finding["ruleId"]

    # 草稿确认后成为正式缺陷
    defect = app_client.post(f"/api/v1/defect-drafts/{draft['id']}/confirm", headers=admin_headers,
                             json={"severity": "P1"}).json()["data"]
    assert defect["severity"] == "P1"


def test_scan_requires_ready_repo(app_client, admin_headers) -> None:
    bad = app_client.post("/api/v1/trace/security/scan", headers=admin_headers,
                          json={"repoId": "REPO-NOPE"})
    assert bad.status_code == 404
