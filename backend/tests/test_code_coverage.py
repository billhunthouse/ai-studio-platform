from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException

from app import code_coverage, db_check
from app.store import store

FIXTURES = Path(__file__).parent / "fixtures" / "coverage"


def test_parse_jacoco_xml() -> None:
    report = code_coverage.parse_jacoco_xml(
        (FIXTURES / "jacoco.xml").read_text(), "order-service")
    assert report["format"] == "jacoco-xml"
    assert report["overall"]["lines"] == {"covered": 8, "total": 11}
    assert report["overall"]["methods"] == {"covered": 1, "total": 2}
    assert report["files"][0]["path"] == "com/acme/OrderService.java"
    assert report["files"][0]["lines"]["coveredLines"] == [10, 11, 35, 40]
    assert report["files"][0]["lines"]["lineStatuses"]["35"] == "partial"
    assert report["files"][0]["lines"]["lineStatuses"]["30"] == "uncovered"
    assert report["methods"][0]["klass"] == "OrderService"


def test_parse_coverage_json() -> None:
    report = code_coverage.parse_coverage_json(
        (FIXTURES / "coverage.json").read_text(), "order-service")
    assert report["format"] == "coverage-json"
    assert report["overall"]["lines"] == {"covered": 5, "total": 8}
    assert report["overall"]["methods"] == {"covered": 1, "total": 2}
    assert report["files"][0]["path"] == "src/order.py"
    assert report["files"][0]["lines"]["coveredLines"] == [1, 2, 10, 11, 20]
    assert report["methods"][1]["covered"] is False


def test_parse_normalized_and_merge() -> None:
    report = code_coverage.parse_normalized_json(
        (FIXTURES / "normalized.json").read_text(), "app")
    assert report["overall"]["lines"]["covered"] == 3
    merged = code_coverage.merge_reports([report, report])
    assert merged["lines"] == {"covered": 6, "total": 10, "ratio": 0.6}
    assert merged["methods"]["covered"] == 2


def test_map_report_to_callgraph_java() -> None:
    report = code_coverage.parse_jacoco_xml((FIXTURES / "jacoco.xml").read_text())
    methods = {
        "OrderService#create": {"file": "src/main/java/com/acme/OrderService.java",
                                "klass": "OrderService", "name": "create", "line": 10},
        "OrderService#cancel": {"file": "src/main/java/com/acme/OrderService.java",
                                "klass": "OrderService", "name": "cancel", "line": 30},
    }
    reported, covered, unmatched = code_coverage.map_report_to_callgraph(report, methods)
    assert reported == {"OrderService#create", "OrderService#cancel"}
    assert covered == {"OrderService#create"}
    assert unmatched == []


def test_map_report_to_callgraph_python() -> None:
    report = code_coverage.parse_coverage_json((FIXTURES / "coverage.json").read_text())
    methods = {
        "src/order.py::create_order": {"file": "src/order.py", "klass": "", "name": "create_order", "line": 10},
        "src/order.py::cancel_order": {"file": "src/order.py", "klass": "", "name": "cancel_order", "line": 21},
    }
    reported, covered, _ = code_coverage.map_report_to_callgraph(report, methods)
    assert reported == {"src/order.py::create_order", "src/order.py::cancel_order"}
    assert covered == {"src/order.py::create_order"}


def test_target_validation_and_secret_roundtrip(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    (tmp_path / "init.sql").write_text("CREATE TABLE t(id int);\n")
    repo_id = "REPO-CV-TEST"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-test",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    try:
        target = code_coverage.save_target("ecommerce", {
            "name": "订单服务", "service": "order-service", "repoId": repo_id,
            "language": "python", "dockerfile": "Dockerfile", "context": ".",
            "startCommand": ["python", "app.py"], "containerPort": 8080,
            "healthPath": "/health", "sourceRoot": "/app",
            "env": [{"key": "TOKEN", "value": "secret-value", "secret": True},
                    {"key": "MODE", "value": "test", "secret": False}],
            "dataDependencies": [{"id": "db", "kind": "mysql", "database": "app",
                                  "initSqlFiles": ["init.sql"]}],
            "enabled": True,
        })
        assert target["env"][0]["value"] == "********"
        assert target["hasSecrets"] is True
        raw = code_coverage.get_target("ecommerce", target["id"])
        assert code_coverage.target_secrets(raw)["TOKEN"] == "secret-value"
        assert raw["dataDependencies"][0]["image"] == "mysql:8.0"

        with pytest.raises(HTTPException) as exc:
            code_coverage.save_target("ecommerce", {
                "name": "bad", "service": "svc", "repoId": repo_id,
                "language": "python", "dockerfile": "/etc/passwd", "context": ".",
                "startCommand": ["python", "app.py"], "containerPort": 8080,
            })
        assert "仓库内" in str(exc.value.detail)
        with pytest.raises(HTTPException):
            code_coverage.save_target("ecommerce", {
                "name": "bad", "service": "svc", "repoId": repo_id,
                "language": "python", "dockerfile": "Dockerfile", "context": ".",
                "startCommand": "python app.py", "containerPort": 8080,
            })
    finally:
        store.delete("repos", repo_id)


def test_mysql_dialect(monkeypatch) -> None:
    captured: list[str] = []

    def fake_run_check(_url: str, sql: str):
        captured.append(sql)
        return {"ok": True, "rows": [["name"]], "columns": ["column_name"], "rowCount": 1, "error": ""}

    monkeypatch.setattr(db_check, "run_check", fake_run_check)
    db_check.table_columns.cache_clear()
    assert db_check.table_columns("mysql+pymysql://u:p@127.0.0.1/db", "orders") == ("name",)
    assert "DATABASE()" in captured[-1]
    assert "LIKE" in db_check._query_filter_clause({"name": "abc"}, ("name",), "mysql")
    assert "ILIKE" in db_check._query_filter_clause({"name": "abc"}, ("name",), "postgres")


def test_coverage_target_api(app_client, admin_headers, tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    repo_id = "REPO-CV-API"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-api",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    try:
        created = app_client.post("/api/v1/coverage/targets", headers=admin_headers, json={
            "name": "API 隔离服务", "service": "order-service", "repoId": repo_id,
            "language": "python", "dockerfile": "Dockerfile", "context": ".",
            "startCommand": ["python", "app.py"], "containerPort": 8080,
            "healthPath": "/health", "sourceRoot": "/app", "enabled": False,
        })
        assert created.status_code == 200, created.text
        target = created.json()["data"]
        assert target["enabled"] is False
        listed = app_client.get("/api/v1/coverage/targets", headers=admin_headers)
        assert any(item["id"] == target["id"] for item in listed.json()["data"])
        runtime = app_client.get("/api/v1/coverage/runtime", headers=admin_headers)
        assert "available" in runtime.json()["data"]["docker"]
        blocked = app_client.post("/api/v1/coverage/run", headers=admin_headers, json={
            "targetId": target["id"], "scope": "full",
        })
        assert blocked.status_code == 400
        assert "未启用" in blocked.json()["message"]
        updated = app_client.put(f"/api/v1/coverage/targets/{target['id']}", headers=admin_headers, json={
            "name": target["name"], "service": target["service"], "repoId": repo_id,
            "language": "python", "dockerfile": "Dockerfile", "context": ".",
            "startCommand": ["python", "app.py"], "containerPort": 8080,
            "healthPath": "/health", "sourceRoot": "/app", "enabled": True,
        })
        assert updated.status_code == 200, updated.text
        assert updated.json()["data"]["enabled"] is True
        empty_partial = app_client.post("/api/v1/coverage/run", headers=admin_headers, json={
            "targetId": target["id"], "scope": "partial", "caseIds": [],
        })
        assert empty_partial.status_code == 400
        assert "请选择" in empty_partial.json()["message"]
        missing_target = app_client.post("/api/v1/coverage/run", headers=admin_headers, json={
            "scope": "full",
        })
        assert missing_target.status_code == 422
        anonymous = app_client.post("/api/v1/coverage/targets", json={})
        assert anonymous.status_code in {401, 403}
        api_key = app_client.post("/api/v1/coverage/targets", headers={"X-Api-Key": "readonly"}, json={})
        assert api_key.status_code == 403
    finally:
        store.delete("repos", repo_id)


def test_docker_python_runtime_probe(tmp_path: Path) -> None:
    import pytest
    from app import coverage_runtime

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    repo_id = "REPO-CV-DOCKER"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-docker",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target = {
        "id": "CVT-DOCKER", "name": "fixture", "service": "fixture", "repoId": repo_id,
        "language": "python", "dockerfile": "Dockerfile", "context": ".",
        "startCommand": ["python", "app.py"], "containerPort": 8000, "healthPath": "/health",
        "readyTimeoutSeconds": 90, "buildTimeoutSeconds": 300, "sourceRoot": "/app",
        "classFilesPath": "", "env": [], "dataDependencies": [],
    }
    run_id = "CV-DOCKER-TEST"
    network = coverage_runtime.create_network(run_id)
    volume = coverage_runtime.create_report_volume(run_id)
    service: dict = {}
    try:
        build = coverage_runtime.build_image("ecommerce", target, run_id)
        deps = coverage_runtime.start_dependencies("ecommerce", target, run_id, network, lambda: None)
        service = coverage_runtime.start_service(
            "ecommerce", target, run_id, build["image"], network, volume, deps, lambda: None)
        import urllib.request
        assert urllib.request.urlopen(service["baseUrl"] + "/hello", timeout=5).read() == b"hello"
        coverage_runtime.stop_service(service, "python")
        report = coverage_runtime.collect_report("ecommerce", target, service, run_id)
        parsed = code_coverage.parse_report(report["text"], report["format"], "fixture")
        assert parsed["overall"]["lines"]["total"] > 0
        assert any(item["path"].endswith("app.py") for item in parsed["files"])
    finally:
        coverage_runtime.cleanup(run_id, containers=[service.get("container", "")], network=network, volume=volume)
        store.delete("repos", repo_id)


def test_coverage_run_end_to_end_python(app_client, admin_headers) -> None:
    import time

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    repo_id = "REPO-CV-E2E"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-e2e",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target = None
    case_id = ""
    try:
        target_resp = app_client.post("/api/v1/coverage/targets", headers=admin_headers, json={
            "name": "fixture-e2e", "service": "fixture", "repoId": repo_id,
            "language": "python", "dockerfile": "Dockerfile", "context": ".",
            "startCommand": ["python", "app.py"], "containerPort": 8000,
            "healthPath": "/health", "sourceRoot": "/app", "enabled": True,
        })
        assert target_resp.status_code == 200, target_resp.text
        target = target_resp.json()["data"]
        case = app_client.post("/api/v1/testcases", headers=admin_headers, json={
            "title": "覆盖率 fixture hello", "relatedApi": "GET /hello",
            "expected": "HTTP 200", "caseType": "api",
        })
        assert case.status_code == 200, case.text
        case_id = case.json()["data"]["id"]
        started = app_client.post("/api/v1/coverage/run", headers=admin_headers, json={
            "targetId": target["id"], "scope": "partial", "caseIds": [case_id],
        })
        assert started.status_code == 200, started.text
        task_id = started.json()["data"]["id"]
        deadline = time.time() + 90
        final = None
        while time.time() < deadline:
            final = app_client.get(f"/api/v1/tasks/{task_id}", headers=admin_headers).json()["data"]
            if final["status"] != "进行中":
                break
            time.sleep(0.5)
        assert final and final["status"] == "已完成", final
        runs = app_client.get("/api/v1/coverage/runs", headers=admin_headers).json()["data"]
        run = runs[0]
        assert run["status"] == "已完成", run
        assert run["overall"]["lines"]["total"] > 0
        assert run["baselineEligible"] is False
        assert run["probe"]["type"] == "coverage-py"
        assert run["probe"]["warnings"]
        assert run["reportId"]
        targets = app_client.get("/api/v1/coverage/targets", headers=admin_headers).json()["data"]
        saved_target = next(item for item in targets if item["id"] == target["id"])
        assert saved_target["lastRun"]["status"] == run["status"]
        reports = app_client.get("/api/v1/api-reports", headers=admin_headers).json()["data"]
        report = next(item for item in reports if item["id"] == run["reportId"])
        assert report["coverageRunId"] == run["id"]
        assert report["coverageScope"] == "部分"
        assert report["executionType"] == "单用例"
    finally:
        if target:
            app_client.delete(f"/api/v1/coverage/targets/{target['id']}", headers=admin_headers)
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)
        store.delete("repos", repo_id)


def test_mysql_dependency_init_and_db_check() -> None:
    import subprocess

    from app import coverage_runtime

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    probe = subprocess.run(["docker", "image", "inspect", "mysql:8.0"],
                           capture_output=True, text=True)
    if probe.returncode:
        pytest.skip("本地没有 mysql:8.0 镜像")
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    repo_id = "REPO-CV-MYSQL"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-mysql",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target = {"repoId": repo_id, "dataDependencies": [
        {"id": "mysql", "kind": "mysql", "database": "app", "initSqlFiles": ["init_mysql.sql"], "topics": []},
    ]}
    run_id = "CV-MYSQL-TEST"
    network = coverage_runtime.create_network(run_id)
    deps: dict = {}
    try:
        deps = coverage_runtime.start_dependencies("ecommerce", target, run_id, network, lambda: None)
        url = deps["hostEnv"]["db_url"]
        result = db_check.run_check(url, "SELECT name FROM orders WHERE id = 1")
        assert result["ok"] is True, result
        assert result["rows"] == [["demo-order"]]
        db_check.table_columns.cache_clear()
        assert "name" in db_check.table_columns(url, "orders")
    finally:
        coverage_runtime.cleanup(run_id, containers=[item["container"] for item in deps.get("items", [])],
                                 network=network)
        store.delete("repos", repo_id)


def test_source_overlay_and_method_range(tmp_path: Path) -> None:
    from app import callgraph as cg

    (tmp_path / "app.py").write_text("def health():\n    return 'ok'\n\ndef other():\n    return 1\n")
    repo_id = "REPO-CV-SOURCE"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-source",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    target_id = "CVT-SOURCE"
    run_id = "CVR-SOURCE"
    store.put(code_coverage.TARGETS, target_id, {
        "id": target_id, "projectId": "ecommerce", "name": "source", "service": "source",
        "repoId": repo_id, "language": "python", "enabled": True,
    })
    store.put(code_coverage.RUNS, run_id, {
        "id": run_id, "projectId": "ecommerce", "targetId": target_id,
        "finishedAt": "2026-12-14 10:00",
    })
    store.put(code_coverage.REPORTS, f"{run_id}-{target_id}", {
        "id": f"{run_id}-{target_id}", "runId": run_id, "targetId": target_id,
        "files": [{"path": "app.py", "lines": {"coveredLines": [2, 3], "lineStatuses": {"1": "covered", "2": "partial", "3": "uncovered"}}}],
    })
    cg.save_graph("ecommerce", str(tmp_path), {
        "methods": {"app.py::health": {"id": "app.py::health", "name": "health", "file": "app.py",
                                       "klass": "", "line": 1, "endLine": 2}},
        "stats": {"methods": 1},
    }, repo_id=repo_id, repo_name="cv-source")
    try:
        result = code_coverage.run_source("ecommerce", run_id, "app.py", "app.py::health")
        assert result["startLine"] == 1 and result["endLine"] == 2
        assert result["coveredLines"] == [2]
        assert [item["status"] for item in result["lineDetails"]] == ["covered", "partial"]
        assert result["methodStatus"] == "partial"
        with pytest.raises(Exception):
            code_coverage.run_source("ecommerce", run_id, "../outside.py", "")
    finally:
        store.delete("repos", repo_id)
        store.delete(code_coverage.TARGETS, target_id)
        store.delete(code_coverage.RUNS, run_id)
        store.delete(code_coverage.REPORTS, f"{run_id}-{target_id}")


def test_chain_and_source_routes(app_client, admin_headers, tmp_path: Path) -> None:
    from app import callgraph as cg

    (tmp_path / "app.py").write_text("def health():\n    return 'ok'\n")
    repo_id = "REPO-CV-CHAIN"
    target_id = "CVT-CHAIN"
    run_id = "CVR-CHAIN"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-chain",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    store.put(code_coverage.TARGETS, target_id, {
        "id": target_id, "projectId": "ecommerce", "name": "chain", "service": "chain",
        "repoId": repo_id, "language": "python", "enabled": True,
    })
    store.put(code_coverage.RUNS, run_id, {
        "id": run_id, "projectId": "ecommerce", "targetId": target_id,
        "endpoints": [{"apiId": "API-CHAIN", "method": "GET", "path": "/health",
                       "entryMethod": "app.py::health", "entryCovered": True,
                       "chainCovered": 1, "chainTotal": 1, "chainRatio": 1.0,
                       "chainTruncated": False, "status": "已覆盖", "missingReason": ""}],
        "finishedAt": "2026-12-14 10:00",
    })
    store.put(code_coverage.REPORTS, f"{run_id}-{target_id}", {
        "id": f"{run_id}-{target_id}", "runId": run_id, "targetId": target_id,
        "files": [{"path": "app.py", "lines": {"coveredLines": [2]}}],
        "methods": [{"id": "app.py::health", "name": "health", "file": "app.py",
                     "klass": "", "line": 1, "covered": True,
                     "lines": {"covered": 1, "total": 1}}],
    })
    cg.save_graph("ecommerce", str(tmp_path), {
        "methods": {"app.py::health": {"id": "app.py::health", "name": "health", "file": "app.py",
                                       "klass": "", "line": 1, "endLine": 2, "resolved": []}},
        "stats": {"methods": 1},
    }, repo_id=repo_id, repo_name="cv-chain")
    try:
        chain = app_client.get(f"/api/v1/coverage/runs/{run_id}/chain?apiId=API-CHAIN", headers=admin_headers)
        assert chain.status_code == 200, chain.text
        assert chain.json()["data"]["nodes"][0]["covered"] is True
        assert chain.json()["data"]["coverage"]["covered"] == 1
        assert chain.json()["data"]["tree"]["id"] == "app.py::health"
        source = app_client.get(
            f"/api/v1/coverage/runs/{run_id}/source?file=app.py&methodId=app.py::health",
            headers=admin_headers)
        assert source.status_code == 200, source.text
        assert source.json()["data"]["coveredLines"] == [2]
    finally:
        store.delete("repos", repo_id)
        store.delete(code_coverage.TARGETS, target_id)
        store.delete(code_coverage.RUNS, run_id)
        store.delete(code_coverage.REPORTS, f"{run_id}-{target_id}")


def test_full_run_updates_baseline(app_client, admin_headers) -> None:
    import time
    from app.db import SessionLocal
    from app.models import Project

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    pid = "cvproj-test"
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    repo_id = "REPO-CV-FULL"
    target_id = ""
    case_id = ""
    run_id = ""
    with SessionLocal() as db:
        db.merge(Project(id=pid, name="覆盖率全量测试"))
        db.commit()
    headers = {**admin_headers, "X-Project-Id": pid}
    store.put("repos", repo_id, {"id": repo_id, "projectId": pid, "name": "cv-full",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    try:
        target_resp = app_client.post("/api/v1/coverage/targets", headers=headers, json={
            "name": "full", "service": "fixture", "repoId": repo_id, "language": "python",
            "dockerfile": "Dockerfile", "context": ".", "startCommand": ["python", "app.py"],
            "containerPort": 8000, "healthPath": "/health", "sourceRoot": "/app", "enabled": True,
        })
        assert target_resp.status_code == 200, target_resp.text
        target_id = target_resp.json()["data"]["id"]
        case = app_client.post("/api/v1/testcases", headers=headers, json={
            "title": "full hello", "relatedApi": "GET /hello", "expected": "HTTP 200", "caseType": "api",
        })
        case_id = case.json()["data"]["id"]
        started = app_client.post("/api/v1/coverage/run", headers=headers, json={
            "targetId": target_id, "scope": "full",
        })
        assert started.status_code == 200, started.text
        task_id = started.json()["data"]["id"]
        final = None
        deadline = time.time() + 90
        while time.time() < deadline:
            final = app_client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
            if final["status"] != "进行中":
                break
            time.sleep(0.5)
        assert final and final["status"] == "已完成", final
        overview = app_client.get("/api/v1/coverage/overview", headers=headers).json()["data"]
        assert overview["baseline"] is not None
        run_id = overview["baseline"]["runId"]
        assert overview["latestRun"]["scope"] == "full"
        assert overview["latestRun"]["baselineEligible"] is True
    finally:
        if target_id:
            app_client.delete(f"/api/v1/coverage/targets/{target_id}", headers=headers)
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=headers)
        for run in store.all(code_coverage.RUNS, pid):
            store.delete(code_coverage.RUNS, run["id"])
        store.delete(code_coverage.BASELINES, f"baseline-{pid}")
        store.delete("repos", repo_id)
        with SessionLocal() as db:
            row = db.get(Project, pid)
            if row:
                db.delete(row)
                db.commit()


def test_docker_command_is_argv(monkeypatch) -> None:
    from app import coverage_runtime
    captured: list[list[str]] = []

    def fake_run(args, **_kwargs):
        captured.append(args)
        class P:
            returncode = 0
            stdout = ""
            stderr = ""
        return P()

    monkeypatch.setattr(coverage_runtime.subprocess, "run", fake_run)
    coverage_runtime._run(["ps", "-a"])
    assert captured[0][-2:] == ["ps", "-a"]
    assert captured[0][0].endswith("docker")


def test_env_placeholder_rendering() -> None:
    from app import coverage_runtime
    text = "${deps.db.url}|${deps.db.host}|${deps.kafka.bootstrapServers}"
    rendered = coverage_runtime._render_env(text, {
        "db": {"url": "postgresql://u:p@cov-db:5432/app", "host": "cov-db"},
        "kafka": {"bootstrapServers": "cov-mq:9092"},
    })
    assert rendered == "postgresql://u:p@cov-db:5432/app|cov-db|cov-mq:9092"


def test_health_timeout(monkeypatch) -> None:
    from app import coverage_runtime
    monkeypatch.setattr(coverage_runtime, "_http_ready", lambda *_args: False)
    monkeypatch.setattr(coverage_runtime, "_container_running", lambda *_args: True)
    with pytest.raises(coverage_runtime.RuntimeFailure) as exc:
        coverage_runtime._wait_http("svc", 8080, "/health", 1, lambda: None)
    assert "健康检查" in str(exc.value)


def test_environment_failure_has_no_report(app_client, admin_headers, tmp_path: Path) -> None:
    import time

    from app.db import SessionLocal
    from app.models import Project

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    pid = "cvproj-fail"
    repo_id = "REPO-CV-FAIL"
    target_id = ""
    case_id = ""
    with SessionLocal() as db:
        db.merge(Project(id=pid, name="覆盖率失败测试"))
        db.commit()
    headers = {**admin_headers, "X-Project-Id": pid}
    store.put("repos", repo_id, {"id": repo_id, "projectId": pid, "name": "cv-fail",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    try:
        target_resp = app_client.post("/api/v1/coverage/targets", headers=headers, json={
            "name": "fail", "service": "fail", "repoId": repo_id, "language": "python",
            "dockerfile": "Dockerfile", "context": ".", "startCommand": ["python", "app.py"],
            "containerPort": 8000, "healthPath": "/health", "sourceRoot": "/app", "enabled": True,
        })
        assert target_resp.status_code == 200, target_resp.text
        target_id = target_resp.json()["data"]["id"]
        case = app_client.post("/api/v1/testcases", headers=headers, json={
            "title": "fail hello", "relatedApi": "GET /hello", "expected": "HTTP 200", "caseType": "api",
        })
        case_id = case.json()["data"]["id"]
        started = app_client.post("/api/v1/coverage/run", headers=headers, json={
            "targetId": target_id, "scope": "partial", "caseIds": [case_id],
        })
        task_id = started.json()["data"]["id"]
        final = None
        deadline = time.time() + 60
        while time.time() < deadline:
            final = app_client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
            if final["status"] != "进行中":
                break
            time.sleep(0.4)
        assert final and final["status"] == "失败", final
        runs = app_client.get("/api/v1/coverage/runs", headers=headers).json()["data"]
        assert runs and runs[0]["status"] in {"环境启动失败", "配置错误"}
        assert runs[0]["reportId"] in (None, "")
        reports = app_client.get("/api/v1/api-reports", headers=headers).json()["data"]
        assert not any(item.get("coverageRunId") == runs[0]["id"] for item in reports)
    finally:
        if target_id:
            app_client.delete(f"/api/v1/coverage/targets/{target_id}", headers=headers)
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=headers)
        for run in store.all(code_coverage.RUNS, pid):
            store.delete(code_coverage.RUNS, run["id"])
        store.delete("repos", repo_id)
        with SessionLocal() as db:
            row = db.get(Project, pid)
            if row:
                db.delete(row)
                db.commit()


def test_jacoco_agent_cache_and_checksum() -> None:
    import hashlib

    from app import coverage_runtime

    agent, cli = coverage_runtime._ensure_jacoco()
    assert hashlib.sha256(agent.read_bytes()).hexdigest() == coverage_runtime.JACOCO_AGENT_SHA256
    assert hashlib.sha256(cli.read_bytes()).hexdigest() == coverage_runtime.JACOCO_CLI_SHA256


def test_cleanup_orphans_by_label() -> None:
    import subprocess

    from app import coverage_runtime

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    if subprocess.run(["docker", "image", "inspect", "python:3.12-slim"],
                      capture_output=True).returncode:
        pytest.skip("本地没有 python:3.12-slim 镜像")
    run_label = "ORPHAN-TEST"
    subprocess.run(["docker", "run", "-d", "--name", "astcov-orphan-test",
                    "--label", f"ast-platform.coverage.run={run_label}",
                    "python:3.12-slim", "sleep", "300"], capture_output=True, text=True, check=True)
    subprocess.run(["docker", "network", "create", "--label", f"ast-platform.coverage.run={run_label}",
                    "astcov-orphan-net"], capture_output=True, text=True, check=True)
    subprocess.run(["docker", "volume", "create", "--label", f"ast-platform.coverage.run={run_label}",
                    "astcov-orphan-vol"], capture_output=True, text=True, check=True)
    try:
        result = coverage_runtime.cleanup_orphans(min_age_seconds=0)
        assert result["containers"] >= 1
        assert result["networks"] >= 1
        assert result["volumes"] >= 1
        assert not subprocess.run(["docker", "ps", "-aq", "--filter",
                                   f"label=ast-platform.coverage.run={run_label}"],
                                  capture_output=True, text=True).stdout.strip()
    finally:
        subprocess.run(["docker", "rm", "-f", "astcov-orphan-test"], capture_output=True)
        subprocess.run(["docker", "network", "rm", "astcov-orphan-net"], capture_output=True)
        subprocess.run(["docker", "volume", "rm", "-f", "astcov-orphan-vol"], capture_output=True)


def test_jacoco_checksum_rejects_tampered_file(monkeypatch, tmp_path: Path) -> None:
    from app import coverage_runtime

    monkeypatch.setattr(coverage_runtime, "_work_root", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()

    class FakeResponse:
        def __init__(self):
            self.data = b"tampered"
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False
        def read(self, *_args):
            chunk, self.data = self.data, b""
            return chunk
    monkeypatch.setattr(coverage_runtime.urllib.request, "urlopen", lambda *_a, **_k: FakeResponse())
    with pytest.raises(coverage_runtime.RuntimeFailure) as exc:
        coverage_runtime._ensure_jacoco()
    assert "校验失败" in str(exc.value)


def test_run_logs_route(app_client, admin_headers, tmp_path: Path) -> None:
    run_id = "CVR-LOGS"
    store.put(code_coverage.RUNS, run_id, {
        "id": run_id, "projectId": "ecommerce", "status": "环境启动失败",
        "build": {"logTail": "build failed"}, "runtime": {"serviceLogTail": "service log"},
        "error": "boom", "cleanup": {"status": "ok"},
    })
    try:
        result = app_client.get(f"/api/v1/coverage/runs/{run_id}/logs", headers=admin_headers)
        assert result.status_code == 200, result.text
        assert result.json()["data"]["build"] == "build failed"
        assert result.json()["data"]["service"] == "service log"
        assert result.json()["data"]["error"] == "boom"
    finally:
        store.delete(code_coverage.RUNS, run_id)


def test_endpoint_entry_mapping(app_client, tmp_path: Path) -> None:
    from app import callgraph as cg
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceCodeArtifact

    repo_id = "REPO-CV-ENTRY"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-entry",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    with SessionLocal() as db:
        db.merge(TraceApi(id="TAPI-CV", project_id="ecommerce", method="GET", path="/hello",
                          summary="hello", service="fixture", status="active"))
        db.merge(TraceCodeArtifact(id="TCA-CV", project_id="ecommerce", repo=repo_id,
                                   service="fixture", api_id="TAPI-CV", file_path="app.py",
                                   entry_point="app.py::health", status="active"))
        db.commit()
    store.put("apiDefs", "API-CV", {
        "id": "API-CV", "projectId": "ecommerce", "method": "GET", "path": "/hello",
        "summary": "hello", "service": "fixture", "module": "fixture", "traceId": "TAPI-CV",
    })
    cg.save_graph("ecommerce", str(tmp_path), {
        "methods": {"app.py::health": {"id": "app.py::health", "name": "health", "file": "app.py",
                                       "klass": "", "line": 1, "endLine": 2, "resolved": []}},
        "stats": {"methods": 1},
    }, repo_id=repo_id, repo_name="cv-entry")
    report = {"service": "fixture", "files": [], "methods": [
        {"id": "app.py::health", "name": "health", "file": "app.py", "klass": "",
         "line": 1, "covered": True, "lines": {"covered": 1, "total": 1}},
    ]}
    try:
        rows = code_coverage.endpoint_coverage("ecommerce", {
            "service": "fixture", "repoId": repo_id,
        }, [report])
        row = next(item for item in rows if item["apiId"] == "API-CV")
        assert row["entryMethod"] == "app.py::health"
        assert row["chainCovered"] == 1 and row["chainTotal"] == 1
    finally:
        store.delete("repos", repo_id)
        store.delete("apiDefs", "API-CV")
        with SessionLocal() as db:
            artifact = db.get(TraceCodeArtifact, "TCA-CV")
            api = db.get(TraceApi, "TAPI-CV")
            if artifact:
                db.delete(artifact)
            if api:
                db.delete(api)
            db.commit()


def test_java_runtime_probe(tmp_path: Path) -> None:
    import subprocess
    import urllib.request

    from app import coverage_runtime

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    if subprocess.run(["docker", "image", "inspect", "eclipse-temurin:21-jdk"],
                      capture_output=True).returncode:
        pytest.skip("本地没有 eclipse-temurin:21-jdk 镜像")
    fixture = Path(__file__).parent / "fixtures" / "coverage_service_java"
    repo_id = "REPO-CV-JAVA"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-java",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target = {
        "id": "CVT-JAVA", "name": "java-fixture", "service": "java-fixture", "repoId": repo_id,
        "language": "java", "dockerfile": "Dockerfile", "context": ".",
        "startCommand": ["java", "-cp", "/app/classes", "CoverageFixture"],
        "containerPort": 8000, "healthPath": "/health",
        "readyTimeoutSeconds": 120, "buildTimeoutSeconds": 300,
        "sourceRoot": "", "classFilesPath": "/app/classes", "env": [], "dataDependencies": [],
    }
    run_id = "CV-JAVA-TEST"
    network = coverage_runtime.create_network(run_id)
    volume = coverage_runtime.create_report_volume(run_id)
    service: dict = {}
    try:
        build = coverage_runtime.build_image("ecommerce", target, run_id)
        deps = coverage_runtime.start_dependencies("ecommerce", target, run_id, network, lambda: None)
        service = coverage_runtime.start_service(
            "ecommerce", target, run_id, build["image"], network, volume, deps, lambda: None)
        assert urllib.request.urlopen(service["baseUrl"] + "/hello", timeout=5).read() == b"hello"
        coverage_runtime.stop_service(service, "java")
        report = coverage_runtime.collect_report("ecommerce", target, service, run_id)
        parsed = code_coverage.parse_report(report["text"], report["format"], "java-fixture")
        assert parsed["overall"]["lines"]["total"] > 0
        assert any(item["path"].endswith("CoverageFixture.java") for item in parsed["files"])
        assert any("CoverageFixture" in item["klass"] for item in parsed["methods"])
    finally:
        coverage_runtime.cleanup(run_id, containers=[service.get("container", "")], network=network, volume=volume)
        store.delete("repos", repo_id)


def test_kafka_dependency_topic_and_env_injection() -> None:
    import subprocess

    from app import coverage_runtime

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    if subprocess.run(["docker", "image", "inspect", "apache/kafka:3.8.0"],
                      capture_output=True).returncode:
        pytest.skip("本地没有 apache/kafka:3.8.0 镜像")
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    repo_id = "REPO-CV-KAFKA"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-kafka",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target = {
        "repoId": repo_id,
        "env": [{"key": "KAFKA_BOOTSTRAP", "value": "${deps.kafka.bootstrapServers}", "secret": False}],
        "dataDependencies": [{"id": "kafka", "kind": "kafka", "topics": ["orders"], "initSqlFiles": []}],
    }
    run_id = "CV-KAFKA-TEST"
    network = coverage_runtime.create_network(run_id)
    deps: dict = {}
    try:
        deps = coverage_runtime.start_dependencies("ecommerce", target, run_id, network, lambda: None)
        assert deps["hostEnv"]["mq_type"] == "kafka"
        env = coverage_runtime._service_env(target, deps["placeholders"], deps["serviceEnv"])
        assert env["KAFKA_BOOTSTRAP"] == "cov-kafka:9092"
        container = deps["items"][0]["container"]
        listed = subprocess.run(
            ["docker", "exec", container, "/opt/kafka/bin/kafka-topics.sh",
             "--bootstrap-server", "localhost:9092", "--list"],
            capture_output=True, text=True, timeout=30)
        assert listed.returncode == 0, listed.stderr
        assert "orders" in listed.stdout.split()
    finally:
        coverage_runtime.cleanup(run_id, containers=[item["container"] for item in deps.get("items", [])],
                                 network=network)
        store.delete("repos", repo_id)


def test_postgres_dependency_init_and_db_check() -> None:
    import subprocess

    from app import coverage_runtime

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    if subprocess.run(["docker", "image", "inspect", "postgres:16"],
                      capture_output=True).returncode:
        pytest.skip("本地没有 postgres:16 镜像")
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    repo_id = "REPO-CV-PG"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-pg",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target = {"repoId": repo_id, "dataDependencies": [
        {"id": "pg", "kind": "postgres", "database": "app", "initSqlFiles": ["init_postgres.sql"]},
    ]}
    run_id = "CV-PG-TEST"
    network = coverage_runtime.create_network(run_id)
    deps: dict = {}
    try:
        deps = coverage_runtime.start_dependencies("ecommerce", target, run_id, network, lambda: None)
        result = db_check.run_check(deps["hostEnv"]["db_url"], "SELECT name FROM orders WHERE id = 1")
        assert result["ok"] is True, result
        assert result["rows"] == [["demo-order"]]
    finally:
        coverage_runtime.cleanup(run_id, containers=[item["container"] for item in deps.get("items", [])],
                                 network=network)
        store.delete("repos", repo_id)


def _fake_runtime(monkeypatch, *, collect_error: str = "", cleanup_calls: list | None = None):
    from app import coverage_runner, coverage_runtime

    monkeypatch.setattr(coverage_runner.code_coverage, "docker_status",
                        lambda: {"available": True, "version": "test", "error": ""})
    monkeypatch.setattr(coverage_runner.coverage_runtime, "build_image",
                        lambda *_args, **_kwargs: {"image": "fake-image", "durationMs": 1, "logTail": ""})
    monkeypatch.setattr(coverage_runner.coverage_runtime, "create_network", lambda _run_id: "fake-net")
    monkeypatch.setattr(coverage_runner.coverage_runtime, "create_report_volume", lambda _run_id: "fake-vol")
    monkeypatch.setattr(coverage_runner.coverage_runtime, "start_dependencies",
                        lambda *_args, **_kwargs: {"items": [], "containers": [], "serviceEnv": {},
                                                    "hostEnv": {}, "placeholders": {}})
    monkeypatch.setattr(coverage_runner.coverage_runtime, "start_service",
                        lambda *_args, **_kwargs: {"container": "fake-svc", "hostPort": 1,
                                                    "baseUrl": "http://127.0.0.1:1",
                                                    "probe": {"type": "coverage-py", "version": "7.0",
                                                              "warnings": []},
                                                    "image": "fake-image", "_volume": "fake-vol"})
    monkeypatch.setattr(coverage_runner.coverage_runtime, "stop_service", lambda *_args, **_kwargs: {"logs": ""})

    def collect(*_args, **_kwargs):
        if collect_error:
            raise coverage_runtime.RuntimeFailure("采集失败", collect_error)
        return {"format": "coverage-json", "text": (FIXTURES / "coverage.json").read_text(),
                "probe": {"type": "coverage-py", "version": "7.0", "warnings": []}}

    monkeypatch.setattr(coverage_runner.coverage_runtime, "collect_report", collect)
    cleanup = cleanup_calls if cleanup_calls is not None else []

    def do_cleanup(*_args, **_kwargs):
        cleanup.append("called")
        return {"status": "ok", "error": ""}

    monkeypatch.setattr(coverage_runner.coverage_runtime, "cleanup", do_cleanup)
    monkeypatch.setattr(coverage_runner, "execute_api_cases",
                        lambda *_args, **_kwargs: {"results": [{
                            "caseId": "CASE-FAKE", "title": "fake", "verdict": "通过",
                            "endpoint": "GET /hello", "protocol": "http", "detail": "",
                            "http": 200, "code": 0, "attempts": 1, "request": None,
                            "response": None, "assertions": [], "execLog": [], "elapsedMs": 1,
                            "review": None, "middlewareResults": [], "dbResult": None,
                        }], "passed": 1, "failed": 0, "skipped": 0, "elapsedMs": 1})
    monkeypatch.setattr(coverage_runner.code_coverage, "endpoint_coverage", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(coverage_runner, "_repo_commit", lambda _target: "fake-commit")


def _fake_project(pid: str, tmp_path: Path) -> str:
    from app.db import SessionLocal
    from app.models import Project

    with SessionLocal() as db:
        db.merge(Project(id=pid, name="覆盖率编排测试"))
        db.commit()
    repo_id = f"REPO-{pid}"
    store.put("repos", repo_id, {"id": repo_id, "projectId": pid, "name": "fake",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    store.put("coverageTargets", f"CVT-{pid}", {
        "id": f"CVT-{pid}", "projectId": pid, "name": "fake", "service": "fake",
        "repoId": repo_id, "language": "python", "enabled": True,
        "startCommand": ["python", "app.py"], "classFilesPath": "",
    })
    store.put("testCases", f"CASE-{pid}", {
        "id": f"CASE-{pid}", "projectId": pid, "title": "fake", "caseType": "api",
        "relatedApi": "GET /hello", "archived": False,
    })
    return repo_id


def _cleanup_fake_project(pid: str, repo_id: str) -> None:
    from app.db import SessionLocal
    from app.models import Project

    for run in store.all("coverageRuns", pid):
        store.delete("coverageRuns", run["id"])
    for report in store.all("coverageReports"):
        store.delete("coverageReports", report["id"])
    store.delete("coverageBaselines", f"baseline-{pid}")
    store.delete("coverageTargets", f"CVT-{pid}")
    store.delete("testCases", f"CASE-{pid}")
    store.delete("repos", repo_id)
    with SessionLocal() as db:
        row = db.get(Project, pid)
        if row:
            db.delete(row)
            db.commit()


def test_coverage_runner_success_and_baseline(monkeypatch, tmp_path: Path, app_client) -> None:
    from app import coverage_runner

    pid = "cvproj-orchestrate"
    repo_id = _fake_project(pid, tmp_path)
    _fake_runtime(monkeypatch)
    task = {"id": f"T-{pid}", "projectId": pid, "payload": {
        "targetId": f"CVT-{pid}", "scope": "full"}}
    try:
        result = coverage_runner.run_coverage(task, lambda *_args, **_kwargs: None)
        assert "已完成" in (result or "")
        runs = store.all("coverageRuns", pid)
        assert runs and runs[0]["status"] == "已完成"
        baseline = code_coverage.get_baseline(pid)
        assert baseline and baseline["runId"] == runs[0]["id"]
        assert runs[0]["probe"]["version"] == "7.0"
    finally:
        _cleanup_fake_project(pid, repo_id)


def test_coverage_runner_collection_failure_keeps_baseline(monkeypatch, tmp_path: Path, app_client) -> None:
    from app import coverage_runner

    pid = "cvproj-orchestrate-fail"
    repo_id = _fake_project(pid, tmp_path)
    _fake_runtime(monkeypatch, collect_error="report missing")
    store.put("coverageBaselines", f"baseline-{pid}", {
        "id": f"baseline-{pid}", "projectId": pid, "runId": "OLD-RUN", "capturedAt": "old",
    })
    task = {"id": f"T-{pid}", "projectId": pid, "payload": {
        "targetId": f"CVT-{pid}", "scope": "full"}}
    try:
        coverage_runner.run_coverage(task, lambda *_args, **_kwargs: None)
        runs = store.all("coverageRuns", pid)
        assert runs and runs[0]["status"] == "采集失败"
        assert runs[0]["baselineEligible"] is False
        assert code_coverage.get_baseline(pid)["runId"] == "OLD-RUN"
    finally:
        _cleanup_fake_project(pid, repo_id)


def test_coverage_runner_cancel_cleans_up(monkeypatch, tmp_path: Path, app_client) -> None:
    from app import coverage_runner, task_runner

    pid = "cvproj-orchestrate-cancel"
    repo_id = _fake_project(pid, tmp_path)
    calls: list[str] = []
    _fake_runtime(monkeypatch, cleanup_calls=calls)
    task = {"id": f"T-{pid}", "projectId": pid, "payload": {
        "targetId": f"CVT-{pid}", "scope": "partial", "caseIds": [f"CASE-{pid}"]}}

    def cancel_report(*_args, **_kwargs):
        raise task_runner.TaskCancelled("cancel")

    try:
        with pytest.raises(task_runner.TaskCancelled):
            coverage_runner.run_coverage(task, cancel_report)
        runs = store.all("coverageRuns", pid)
        assert runs and runs[0]["status"] == "已取消"
        assert calls == ["called"]
    finally:
        _cleanup_fake_project(pid, repo_id)


def test_coverage_task_registration_and_rerun_entry() -> None:
    from app import coverage_runner, task_runner, tasks as task_service

    assert task_runner.has_executor("api_coverage_run")
    assert "api_coverage_run" in task_service.RERUNNABLE


def test_real_service_cancel_cleanup(monkeypatch, app_client, tmp_path: Path) -> None:
    import subprocess

    from app import coverage_runner, task_runner
    from app.db import SessionLocal
    from app.models import Project

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    pid = "cvproj-cancel-real"
    repo_id = "REPO-CV-CANCEL"
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    with SessionLocal() as db:
        db.merge(Project(id=pid, name="覆盖率取消测试"))
        db.commit()
    store.put("repos", repo_id, {"id": repo_id, "projectId": pid, "name": "cv-cancel",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target_id = "CVT-CANCEL"
    store.put(code_coverage.TARGETS, target_id, {
        "id": target_id, "projectId": pid, "name": "cancel", "service": "fixture",
        "repoId": repo_id, "language": "python", "enabled": True,
        "dockerfile": "Dockerfile", "context": ".", "startCommand": ["python", "app.py"],
        "containerPort": 8000, "healthPath": "/health", "sourceRoot": "/app",
        "classFilesPath": "", "env": [], "dataDependencies": [],
    })
    store.put("testCases", "CASE-CANCEL", {
        "id": "CASE-CANCEL", "projectId": pid, "title": "cancel", "caseType": "api",
        "relatedApi": "GET /hello", "archived": False,
    })
    task = {"id": "T-CANCEL", "projectId": pid, "payload": {
        "targetId": target_id, "scope": "partial", "caseIds": ["CASE-CANCEL"]}}
    orig_cleanup = coverage_runner.coverage_runtime.cleanup

    def debug_cleanup(*args, **kwargs):
        print("CLEANUP ARGS", args, kwargs)
        result = orig_cleanup(*args, **kwargs)
        print("CLEANUP RESULT", result)
        return result

    monkeypatch.setattr(coverage_runner.coverage_runtime, "cleanup", debug_cleanup)

    def cancel_report(value, *_args, **_kwargs):
        if value >= 55:
            raise task_runner.TaskCancelled("cancel after service start")

    try:
        with pytest.raises(task_runner.TaskCancelled):
            coverage_runner.run_coverage(task, cancel_report)
        runs = store.all(code_coverage.RUNS, pid)
        assert runs and runs[0]["status"] == "已取消"
        leftover = subprocess.run(
            ["docker", "ps", "-aq", "--filter", f"label=ast-platform.coverage.run={runs[0]['id']}"],
            capture_output=True, text=True).stdout.strip()
        assert leftover == ""
    finally:
        for run in store.all(code_coverage.RUNS, pid):
            store.delete(code_coverage.RUNS, run["id"])
        store.delete(code_coverage.TARGETS, target_id)
        store.delete("testCases", "CASE-CANCEL")
        store.delete("repos", repo_id)
        with SessionLocal() as db:
            row = db.get(Project, pid)
            if row:
                db.delete(row)
                db.commit()


def test_dependency_init_failure_cleans_containers() -> None:
    import subprocess

    from app import coverage_runtime

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    if subprocess.run(["docker", "image", "inspect", "mysql:8.0"],
                      capture_output=True).returncode:
        pytest.skip("本地没有 mysql:8.0 镜像")
    fixture = Path(__file__).parent / "fixtures" / "coverage_service"
    repo_id = "REPO-CV-BADINIT"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "cv-badinit",
                                "path": str(fixture), "status": "已就绪", "role": "backend"})
    target = {"repoId": repo_id, "dataDependencies": [
        {"id": "mysql", "kind": "mysql", "database": "app", "initSqlFiles": ["bad_init.sql"]},
    ]}
    run_id = "CV-BADINIT"
    network = coverage_runtime.create_network(run_id)
    try:
        with pytest.raises(coverage_runtime.RuntimeFailure) as exc:
            coverage_runtime.start_dependencies("ecommerce", target, run_id, network, lambda: None)
        assert exc.value.phase == "数据初始化失败"
        leftover = subprocess.run(
            ["docker", "ps", "-aq", "--filter", f"label=ast-platform.coverage.run={run_id}"],
            capture_output=True, text=True).stdout.strip()
        assert leftover == ""
    finally:
        coverage_runtime.cleanup(run_id, network=network)
        store.delete("repos", repo_id)


def test_build_failure_is_reported_without_report(app_client, admin_headers, tmp_path: Path) -> None:
    import time

    from app.db import SessionLocal
    from app.models import Project

    if not code_coverage.docker_status().get("available"):
        pytest.skip("Docker 不可用")
    (tmp_path / "Dockerfile").write_text("FROM scratch\nRUN echo broken\n")
    pid = "cvproj-build-fail"
    repo_id = "REPO-CV-BUILDFAIL"
    with SessionLocal() as db:
        db.merge(Project(id=pid, name="覆盖率构建失败测试"))
        db.commit()
    headers = {**admin_headers, "X-Project-Id": pid}
    store.put("repos", repo_id, {"id": repo_id, "projectId": pid, "name": "cv-buildfail",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    target_id = ""
    case_id = ""
    try:
        target_resp = app_client.post("/api/v1/coverage/targets", headers=headers, json={
            "name": "buildfail", "service": "buildfail", "repoId": repo_id, "language": "python",
            "dockerfile": "Dockerfile", "context": ".", "startCommand": ["python", "app.py"],
            "containerPort": 8000, "healthPath": "/health", "sourceRoot": "/app", "enabled": True,
        })
        target_id = target_resp.json()["data"]["id"]
        case = app_client.post("/api/v1/testcases", headers=headers, json={
            "title": "build fail", "relatedApi": "GET /hello", "expected": "HTTP 200", "caseType": "api",
        })
        case_id = case.json()["data"]["id"]
        task = app_client.post("/api/v1/coverage/run", headers=headers, json={
            "targetId": target_id, "scope": "partial", "caseIds": [case_id],
        }).json()["data"]
        final = None
        deadline = time.time() + 60
        while time.time() < deadline:
            final = app_client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()["data"]
            if final["status"] != "进行中":
                break
            time.sleep(0.4)
        assert final and final["status"] == "失败", final
        runs = app_client.get("/api/v1/coverage/runs", headers=headers).json()["data"]
        assert runs[0]["status"] == "环境启动失败"
        assert runs[0]["reportId"] in (None, "")
    finally:
        if target_id:
            app_client.delete(f"/api/v1/coverage/targets/{target_id}", headers=headers)
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=headers)
        for run in store.all(code_coverage.RUNS, pid):
            store.delete(code_coverage.RUNS, run["id"])
        store.delete("repos", repo_id)
        with SessionLocal() as db:
            row = db.get(Project, pid)
            if row:
                db.delete(row)
                db.commit()


def test_coverage_suggestions_and_supplement_cases(app_client, admin_headers) -> None:
    run_id = "CVR-SUGGEST"
    store.put(code_coverage.RUNS, run_id, {
        "id": run_id, "projectId": "ecommerce", "status": "已完成",
        "endpoints": [{
            "apiId": "API-SUGGEST", "method": "GET", "path": "/hello", "service": "fixture",
            "entryMethod": "Handler#do_GET", "entryCovered": False,
            "chainCovered": 0, "chainTotal": 1, "chainRatio": 0.0,
            "uncoveredMethods": [
                {"id": "Handler#do_GET", "name": "do_GET", "file": "app.py", "line": 5},
                {"id": "Service#load", "name": "load", "file": "service.py", "line": 12},
            ],
        }],
    })
    created_ids: list[str] = []
    try:
        suggestion = app_client.get(
            f"/api/v1/coverage/runs/{run_id}/suggestions?apiId=API-SUGGEST",
            headers=admin_headers)
        assert suggestion.status_code == 200, suggestion.text
        data = suggestion.json()["data"]
        assert data["canGenerate"] is True
        assert len(data["suggestions"]) == 1
        assert len(data["suggestions"][0]["methodIds"]) == 2
        assert "未覆盖 2 个方法" in data["suggestions"][0]["reason"]
        created = app_client.post(
            f"/api/v1/coverage/runs/{run_id}/supplement-cases",
            headers=admin_headers, json={"apiId": "API-SUGGEST"})
        assert created.status_code == 200, created.text
        body = created.json()["data"]
        assert body["created"] == 1
        case = body["cases"][0]
        created_ids.append(case["id"])
        assert case["coverageMethodId"] == "Handler#do_GET"
        assert case["coverageMethodIds"] == ["Handler#do_GET", "Service#load"]
        assert case["relatedApi"] == "GET /hello"
        # 幂等：同一 run + method 不重复生成，并明确说明“已生成过”
        after = app_client.get(
            f"/api/v1/coverage/runs/{run_id}/suggestions?apiId=API-SUGGEST",
            headers=admin_headers).json()["data"]
        assert after["canGenerate"] is False
        assert after["pendingCount"] == 0
        assert after["suggestions"][0]["generated"] is True
        again = app_client.post(
            f"/api/v1/coverage/runs/{run_id}/supplement-cases",
            headers=admin_headers, json={"apiId": "API-SUGGEST"})
        assert again.json()["data"]["created"] == 0
        assert "已生成过" in again.json()["data"]["message"]
    finally:
        for case_id in created_ids:
            store.delete("testCases", case_id)
        store.delete(code_coverage.RUNS, run_id)


def test_source_falls_back_when_report_has_no_line_statuses(tmp_path: Path) -> None:
    from app import callgraph as cg

    (tmp_path / "app.py").write_text("def health():\n    return 'ok'\n\ndef other():\n    return 1\n")
    repo_id = "REPO-CV-OLDREPORT"
    target_id = "CVT-OLDREPORT"
    run_id = "CVR-OLDREPORT"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "old",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    store.put(code_coverage.TARGETS, target_id, {
        "id": target_id, "projectId": "ecommerce", "name": "old", "service": "old",
        "repoId": repo_id, "language": "python", "enabled": True,
    })
    store.put(code_coverage.RUNS, run_id, {"id": run_id, "projectId": "ecommerce",
                                           "targetId": target_id, "finishedAt": "now"})
    store.put(code_coverage.REPORTS, f"{run_id}-{target_id}", {
        "id": f"{run_id}-{target_id}", "runId": run_id, "targetId": target_id,
        "files": [{"path": "app.py", "lines": {"coveredLines": [2]}}],
    })
    cg.save_graph("ecommerce", str(tmp_path), {
        "methods": {
            "app.py::health": {"id": "app.py::health", "name": "health", "file": "app.py",
                               "klass": "", "line": 1, "endLine": 2},
            "app.py::other": {"id": "app.py::other", "name": "other", "file": "app.py",
                              "klass": "", "line": 4, "endLine": 5},
        },
        "stats": {"methods": 2},
    }, repo_id=repo_id, repo_name="old")
    try:
        health = code_coverage.run_source("ecommerce", run_id, "app.py", "app.py::health")
        assert [item["status"] for item in health["lineDetails"]] == ["uncovered", "covered"]
        other = code_coverage.run_source("ecommerce", run_id, "app.py", "app.py::other")
        assert [item["status"] for item in other["lineDetails"]] == ["uncovered", "uncovered"]
    finally:
        store.delete("repos", repo_id)
        store.delete(code_coverage.TARGETS, target_id)
        store.delete(code_coverage.RUNS, run_id)
        store.delete(code_coverage.REPORTS, f"{run_id}-{target_id}")


def test_source_method_status_overrides_stale_file_lines(tmp_path: Path) -> None:
    """方法计数为未覆盖时，不能因文件级 coveredLines 残留而把方法体显示成绿色。"""
    from app import callgraph as cg

    (tmp_path / "app.py").write_text("def health():\n    return 'ok'\n\ndef other():\n    return 1\n")
    repo_id = "REPO-CV-CONSIST"
    target_id = "CVT-CONSIST"
    run_id = "CVR-CONSIST"
    store.put("repos", repo_id, {"id": repo_id, "projectId": "ecommerce", "name": "consist",
                                "path": str(tmp_path), "status": "已就绪", "role": "backend"})
    store.put(code_coverage.TARGETS, target_id, {
        "id": target_id, "projectId": "ecommerce", "name": "consist", "service": "consist",
        "repoId": repo_id, "language": "python", "enabled": True,
    })
    store.put(code_coverage.RUNS, run_id, {"id": run_id, "projectId": "ecommerce",
                                           "targetId": target_id, "finishedAt": "now"})
    store.put(code_coverage.REPORTS, f"{run_id}-{target_id}", {
        "id": f"{run_id}-{target_id}", "runId": run_id, "targetId": target_id,
        "files": [{"path": "app.py", "lines": {"coveredLines": [2, 4]}}],
        "methods": [{"id": "app.py::other", "name": "other", "file": "app.py",
                     "klass": "", "line": 4, "covered": False,
                     "lines": {"covered": 0, "total": 1}}],
    })
    cg.save_graph("ecommerce", str(tmp_path), {
        "methods": {"app.py::other": {"id": "app.py::other", "name": "other", "file": "app.py",
                                      "klass": "", "line": 4, "endLine": 5}},
        "stats": {"methods": 1},
    }, repo_id=repo_id, repo_name="consist")
    try:
        result = code_coverage.run_source("ecommerce", run_id, "app.py", "app.py::other")
        assert result["methodStatus"] == "uncovered"
        assert [item["status"] for item in result["lineDetails"]] == ["uncovered", "uncovered"]
    finally:
        store.delete("repos", repo_id)
        store.delete(code_coverage.TARGETS, target_id)
        store.delete(code_coverage.RUNS, run_id)
        store.delete(code_coverage.REPORTS, f"{run_id}-{target_id}")


def test_callgraph_resolves_field_receiver_calls(tmp_path: Path) -> None:
    from app import callgraph as cg

    (tmp_path / "ProductService.java").write_text(
        "public class ProductService {\n"
        "    public Object page(int page, int size) { return null; }\n"
        "}\n")
    (tmp_path / "ProductController.java").write_text(
        "public class ProductController {\n"
        "    private final ProductService productService;\n"
        "    public Object page(int page, int size) {\n"
        "        return productService.page(page, size);\n"
        "    }\n"
        "}\n")
    graph = cg.scan_repo(tmp_path)
    entry = graph["methods"]["ProductController#page"]
    assert "ProductService#page" in entry["resolved"]


def test_endpoint_workspace_defaults_to_baseline_and_lists_runs() -> None:
    pid = "cvproj-ws"
    base_id, latest_id = "CVR-WS-BASE", "CVR-WS-LATEST"
    endpoint_row = {
        "apiId": "API-WS", "method": "GET", "path": "/ws", "service": "svc",
        "entryMethod": "Svc#get", "entryCovered": True, "chainCovered": 1,
        "chainPartial": 0, "chainHit": 1, "chainTotal": 1, "chainRatio": 1.0,
        "chainTruncated": False, "status": "已覆盖", "missingReason": "",
        "uncoveredMethods": [], "partialMethods": [],
    }
    store.put("apiDefs", "API-WS", {
        "id": "API-WS", "projectId": pid, "method": "GET", "path": "/ws",
        "summary": "工作台接口", "service": "svc", "module": "svc", "sources": [],
    })
    store.put(code_coverage.RUNS, base_id, {
        "id": base_id, "projectId": pid, "scope": "full", "status": "已完成",
        "startedAt": "2026/12/14 10:00", "finishedAt": "2026/12/14 10:01",
        "overall": {"lines": {"covered": 9, "total": 10, "ratio": 0.9}}, "endpoints": [endpoint_row],
    })
    store.put(code_coverage.RUNS, latest_id, {
        "id": latest_id, "projectId": pid, "scope": "partial", "status": "已完成",
        "startedAt": "2026/12/14 11:00", "finishedAt": "2026/12/14 11:01",
        "overall": {"lines": {"covered": 1, "total": 10, "ratio": 0.1}}, "endpoints": [endpoint_row],
    })
    store.put(code_coverage.BASELINES, f"baseline-{pid}", {
        "id": f"baseline-{pid}", "projectId": pid, "runId": base_id,
        "capturedAt": "2026/12/14 10:01", "overall": {},
    })
    try:
        summaries = code_coverage.endpoint_summaries(pid)
        assert summaries["runId"] == base_id and summaries["isBaseline"] is True
        assert summaries["items"][0]["apiId"] == "API-WS"
        workspace = code_coverage.endpoint_workspace(pid, api_id="API-WS")
        assert workspace["selectedRun"]["id"] == base_id
        assert workspace["selectedRun"]["isBaseline"] is True
        assert workspace["endpoint"]["status"] == "已覆盖"
        assert len(workspace["runs"]) == 2
        switched = code_coverage.endpoint_workspace(pid, api_id="API-WS", run_id=latest_id)
        assert switched["selectedRun"]["id"] == latest_id
        assert switched["selectedRun"]["isBaseline"] is False
    finally:
        store.delete("apiDefs", "API-WS")
        store.delete(code_coverage.RUNS, base_id)
        store.delete(code_coverage.RUNS, latest_id)
        store.delete(code_coverage.BASELINES, f"baseline-{pid}")
