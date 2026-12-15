"""套件扩展与执行记录：字段、编辑、批量删除、执行参数。"""
from __future__ import annotations

from tests.conftest import login_headers


def _headers(app_client):
    return login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")


def test_suite_executor_applies_timeout_and_retries(monkeypatch) -> None:
    from app import api_execution
    from app.routers import testing as testing_module
    from app.store import store

    suite_id = "S-RETRY-TEST"
    case_id = "TC-RETRY-TEST"
    store.put("suites", suite_id, {
        "id": suite_id, "projectId": "payment", "name": "重试套件",
        "caseIds": [case_id], "count": 1, "cron": "0 2 * * *", "status": "启用",
    })
    store.put("testCases", case_id, {
        "id": case_id, "projectId": "payment", "title": "重试用例",
        "relatedApi": "GET /api/retry-test", "caseType": "api", "archived": False,
    })
    calls: list[float | None] = []

    def fake_run(case, schema_lookup=None, force=False, env=None, timeout=None, project_id=None):
        assert project_id == "payment"
        calls.append(timeout)
        if len(calls) == 1:
            return {"verdict": "不符", "detail": "首次失败", "actual": {"http": 500}}
        return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                "request": {"headers": {"Authorization": "fixture"}}}

    monkeypatch.setattr(api_execution, "run_api_case", fake_run)
    monkeypatch.setattr(api_execution, "refresh_stale_db_check", lambda _pid, case, _db: case)
    try:
        result = testing_module._suite_executor({
            "id": "TASK-RETRY", "projectId": "payment",
            "payload": {"suiteId": suite_id, "timeoutSeconds": 7, "retries": 1},
        }, lambda *args, **kwargs: None)
        assert calls == [7, 7]
        assert "通过 1/1" in result
        report, = [item for item in store.all("reports", "payment") if item.get("suiteId") == suite_id]
        assert report["results"][0]["request"]["headers"]["Authorization"] == "***"
        assert report["details"][0]["attempts"] == 2
    finally:
        store.delete("suites", suite_id)
        store.delete("testCases", case_id)
        for report in store.all("reports", "payment"):
            if report.get("suiteId") == suite_id:
                store.delete("reports", report["id"])


def test_single_case_run_creates_execution_record(app_client, monkeypatch) -> None:
    from app.executors import registry
    from app.routers import testing as testing_module
    from app.store import store

    headers = _headers(app_client)
    case_id = "TC-EXEC-SINGLE"
    store.put("testCases", case_id, {
        "id": case_id, "projectId": "payment", "title": "单用例执行测试",
        "relatedApi": "GET /api/retry-test", "caseType": "api", "archived": False,
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
    })

    def fake_run(case, schema_lookup=None, force=False, env=None, timeout=None, project_id=None):
        return {
            "verdict": "通过", "detail": "",
            "request": {"method": "GET", "path": "/api/retry-test"},
            "response": {"http": 200, "body": "{}"},
            "assertionResults": [{"type": "状态码", "pass": True}],
            "execLog": ["→ GET /api/retry-test"], "elapsedMs": 12,
            "actual": {"http": 200, "code": 0}, "traceId": "t1", "review": {},
        }

    monkeypatch.setattr(testing_module, "run_api_case", fake_run)
    monkeypatch.setattr(registry, "for_case", lambda case: None)
    before = {item["id"] for item in store.all("reports", "payment")}
    try:
        response = app_client.post(f"/api/v1/testcases/{case_id}/run", headers=headers, json={})
        assert response.status_code == 200, response.text
        created = [item for item in store.all("reports", "payment") if item["id"] not in before]
        assert len(created) == 1
        record = created[0]
        assert record["executionType"] == "单用例"
        assert record["trigger"] == "手动"
        assert record["status"] == "通过"
        assert record["targetName"] == "单用例执行测试"
        assert record["details"][0]["request"]["path"] == "/api/retry-test"
        assert record["details"][0]["assertions"][0]["pass"] is True
    finally:
        store.delete("testCases", case_id)
        for item in store.all("reports", "payment"):
            if item["id"] not in before:
                store.delete("reports", item["id"])


def test_report_filters_and_batch_delete(app_client) -> None:
    from app.store import store

    headers = _headers(app_client)
    seed = [
        ("R-FILTER-1", "单用例", "手动", "通过", "2026-03-01"),
        ("R-FILTER-2", "套件", "计划任务", "失败", "2026-04-01"),
        ("R-FILTER-3", "单用例", "计划任务", "通过", "2026-05-01"),
    ]
    try:
        for report_id, execution_type, trigger, status, day in seed:
            store.put("reports", report_id, {
                "id": report_id, "projectId": "payment", "name": report_id,
                "executionType": execution_type, "trigger": trigger, "status": status,
                "startedAt": f"{day} 10:00", "createdAt": f"{day} 10:00",
                "result": "成功" if status == "通过" else "失败", "details": [],
            })
        filtered = app_client.get(
            "/api/v1/api-reports?executionType=单用例&trigger=手动&status=通过"
            "&from=2026-01-01&to=2026-12-31", headers=headers,
        ).json()["data"]
        ids = {item["id"] for item in filtered}
        assert "R-FILTER-1" in ids
        assert "R-FILTER-2" not in ids
        assert "R-FILTER-3" not in ids

        deleted = app_client.post("/api/v1/api-reports/batch-delete", headers=headers,
                                  json={"ids": ["R-FILTER-2", "R-FILTER-3"]}).json()["data"]
        assert deleted["deleted"] == 2
        assert store.get("reports", "R-FILTER-2", "payment") is None
    finally:
        for report_id, *_ in seed:
            store.delete("reports", report_id)


def test_suite_crud_and_batch_delete(app_client) -> None:
    from app.store import store

    headers = _headers(app_client)
    first = app_client.post("/api/v1/api-suites", headers=headers, json={
        "name": "冒烟套件", "cron": "0 2 * * *", "count": 0,
        "description": "每日冒烟", "tags": ["冒烟测试"], "status": "启用",
        "caseIds": ["TC-1", "TC-2"],
    }).json()["data"]
    second = app_client.post("/api/v1/api-suites", headers=headers, json={
        "name": "回归套件", "cron": "0 3 * * *", "count": 5,
        "description": "全量回归", "tags": ["回归测试"], "status": "停用",
    }).json()["data"]
    try:
        assert first["count"] == 2
        assert first["tags"] == ["冒烟测试"]
        assert first["description"] == "每日冒烟"
        assert first["updatedAt"]

        updated = app_client.patch(f"/api/v1/api-suites/{first['id']}", headers=headers, json={
            "description": "夜间冒烟", "tags": ["冒烟测试", "核心链路"], "caseIds": ["TC-3"],
        }).json()["data"]
        assert updated["description"] == "夜间冒烟"
        assert updated["tags"] == ["冒烟测试", "核心链路"]
        assert updated["count"] == 1

        listed = app_client.get("/api/v1/api-suites", headers=headers).json()["data"]
        assert any(item["id"] == first["id"] for item in listed)

        deleted = app_client.post("/api/v1/api-suites/batch-delete", headers=headers,
                                  json={"ids": [first["id"], second["id"]]}).json()["data"]
        assert deleted["deleted"] == 2
        assert store.get("suites", first["id"], "payment") is None
        assert store.get("suites", second["id"], "payment") is None
    finally:
        for suite_id in (first["id"], second["id"]):
            store.delete("suites", suite_id)


def test_api_execution_concurrency_preserves_order_and_isolates_failure(monkeypatch) -> None:
    import threading
    import time

    from app import api_execution
    from app.store import store

    case_ids = ["TC-CONC-1", "TC-CONC-2", "TC-CONC-3", "TC-CONC-4"]
    for case_id in case_ids:
        store.put("testCases", case_id, {
            "id": case_id, "projectId": "payment", "title": case_id,
            "relatedApi": "GET /api/retry-test", "caseType": "api", "archived": False,
        })
    lock = threading.Lock()
    active = 0
    max_active = 0

    def fake_run(case, schema_lookup=None, force=False, env=None, timeout=None, project_id=None):
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.12)
        with lock:
            active -= 1
        if case["id"] == "TC-CONC-2":
            return {"verdict": "不符", "detail": "故意失败", "actual": {"http": 500}}
        return {"verdict": "通过", "detail": "", "actual": {"http": 200}, "elapsedMs": 120}

    monkeypatch.setattr(api_execution, "run_api_case", fake_run)
    monkeypatch.setattr(api_execution, "refresh_stale_db_check", lambda _pid, case, _db: case)
    try:
        execution = api_execution.execute_api_cases(
            "payment", [store.get("testCases", case_id) for case_id in case_ids], object(),
            concurrency=4,
        )
        assert execution["passed"] == 3
        assert execution["failed"] == 1
        assert execution["skipped"] == 0
        assert execution["concurrency"] == 4
        assert [item["caseId"] for item in execution["results"]] == case_ids
        assert execution["results"][1]["verdict"] == "不符"
        assert max_active >= 2
        assert execution["elapsedMs"] < 400
        assert store.get("testCases", "TC-CONC-2", "payment")["lastRun"]["verdict"] == "不符"
    finally:
        for case_id in case_ids:
            store.delete("testCases", case_id)


def test_normalize_task_concurrency_defaults_and_bounds() -> None:
    from app.api_execution import MAX_CONCURRENCY, normalize_task_concurrency

    assert normalize_task_concurrency({}) == 4
    assert normalize_task_concurrency({"concurrency": 0}) == 1
    assert normalize_task_concurrency({"concurrency": 16}) == MAX_CONCURRENCY
    assert normalize_task_concurrency({"concurrency": "bad"}) == 4


def test_execute_api_cases_pytest_xdist_mode() -> None:
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from app.api_execution import execute_api_cases, normalize_execution_mode
    from app.case_runner import Env
    from app.store import store

    assert normalize_execution_mode({}) == "native"
    assert normalize_execution_mode({"executionMode": "pytest-xdist"}) == "pytest-xdist"
    assert normalize_execution_mode({"executionMode": "bad"}) == "native"

    from app.pytest_xdist_runner import xdist_available
    if not xdist_available()[0]:
        import pytest
        pytest.skip("pytest-xdist not installed")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def _json(self, body: dict) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            self._json({"code": 0, "data": {"accessToken": "pytest-token"}})

        def do_GET(self):
            if self.path.startswith("/hello"):
                self._json({"code": 0, "data": {"ok": True}})
            else:
                self._json({"code": 0, "data": {}})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    case_ids = ["TC-XD-1", "TC-XD-2"]
    for case_id in case_ids:
        store.put("testCases", case_id, {
            "id": case_id, "projectId": "payment", "title": f"xdist {case_id}",
            "relatedApi": "GET /hello", "caseType": "api", "archived": False,
            "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
        })
    env = Env(base_url=f"http://127.0.0.1:{port}", admin_user="admin", admin_pass="pw",
              c_phone="", c_sms="")
    try:
        execution = execute_api_cases(
            "payment", [store.get("testCases", case_id) for case_id in case_ids], env,
            concurrency=2, execution_mode="pytest-xdist",
        )
        assert execution["executionMode"] == "pytest-xdist"
        assert execution["passed"] == 2 and execution["failed"] == 0
        assert [item["caseId"] for item in execution["results"]] == case_ids
        assert all(item["verdict"] == "通过" for item in execution["results"])
        assert execution["pytest"]["workers"] == 2
    finally:
        server.shutdown()
        server.server_close()
        for case_id in case_ids:
            store.delete("testCases", case_id)
