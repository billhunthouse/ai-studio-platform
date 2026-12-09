"""真实单测运行与行覆盖率（手册 4.2）：默认关闭、开启后真实执行、覆盖率、失败/无测试/环境缺失分类、环境变量清洗。"""
from __future__ import annotations

import time
from pathlib import Path


def _repo_doc(pid: str, repo_id: str, path: Path, name: str = "Python 测试仓库") -> None:
    import app.models  # noqa: F401
    from app.store import store

    store.put("repos", repo_id, {
        "id": repo_id, "projectId": pid, "name": name, "system": name, "role": "backend",
        "url": str(path), "branch": "main", "path": str(path), "status": "已就绪",
        "commit": "abc", "error": "", "sizeMb": 0, "createdBy": "t",
        "createdAt": "", "lastSyncAt": "",
    })


def _make_repo(tmp_path: Path, *, body: str, extra: str = "") -> Path:
    root = tmp_path / "py"
    root.mkdir()
    (root / "calc.py").write_text("def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n",
                                  encoding="utf-8")
    (root / "test_calc.py").write_text(body, encoding="utf-8")
    if extra:
        (root / "broken.py").write_text(extra, encoding="utf-8")
    return root


def _wait(client, headers, task_id: str, timeout: float = 90) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        cur = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
        if cur["status"] != "进行中":
            return cur
        time.sleep(0.3)
    raise AssertionError("timeout")


def _enable(client, headers, enabled=True):
    return client.put("/api/v1/trace/tests/config", headers=headers,
                      json={"enabled": enabled, "runner": "pytest", "timeoutSeconds": 120})


def test_runner_detection_and_config_guard(app_client, admin_headers, tmp_path: Path) -> None:
    """运行器配置：auto/pytest/maven 均可选；按仓库 pom.xml 自动识别。"""
    from app.test_runner import detect_runner, effective_runner

    java = tmp_path / "java"
    java.mkdir()
    (java / "pom.xml").write_text("<project/>", encoding="utf-8")
    py = tmp_path / "py"
    py.mkdir()
    (py / "test_x.py").write_text("def test_x(): pass\n", encoding="utf-8")
    assert detect_runner({"path": str(java)}) == "maven"
    assert detect_runner({"path": str(py)}) == "pytest"
    assert effective_runner({"path": str(java)}, "auto") == "maven"
    assert effective_runner({"path": str(java)}, "pytest") == "pytest"

    saved = app_client.put("/api/v1/trace/tests/config", headers=admin_headers,
                           json={"enabled": False, "runner": "maven", "timeoutSeconds": 120})
    assert saved.status_code == 200
    assert saved.json()["data"]["runner"] == "maven"
    assert "repoRunners" in saved.json()["data"]
    # 恢复默认，避免影响后续用例
    app_client.put("/api/v1/trace/tests/config", headers=admin_headers,
                   json={"enabled": False, "runner": "auto", "timeoutSeconds": 180})


def test_maven_report_parsing(tmp_path: Path) -> None:
    """surefire XML 汇总用例数/失败详情；JaCoCo XML 汇总行覆盖率。"""
    from app.test_runner import _classify_maven, _jacoco_coverage, _surefire_counts

    reports = tmp_path / "mod" / "target"
    surefire = reports / "surefire-reports"
    surefire.mkdir(parents=True)
    (surefire / "TEST-demo.xml").write_text(
        '<testsuite tests="3" failures="1" errors="0" skipped="1">'
        '<testcase classname="demo.T" name="ok"/>'
        '<testcase classname="demo.T" name="bad"><failure message="assert 1 == 2"/></testcase>'
        '<testcase classname="demo.T" name="skip"><skipped/></testcase></testsuite>', encoding="utf-8")
    counts, failures = _surefire_counts(tmp_path)
    assert counts == {"passed": 1, "failed": 1, "errors": 0, "skipped": 1}
    assert failures[0]["test"] == "demo.T.bad"

    jacoco = reports / "site" / "jacoco"
    jacoco.mkdir(parents=True)
    (jacoco / "jacoco.xml").write_text(
        '<report name="mod"><package name="demo"><sourcefile name="T.java">'
        '<counter type="LINE" missed="8" covered="2"/></sourcefile></package>'
        '<counter type="LINE" missed="8" covered="2"/></report>', encoding="utf-8")
    cov = _jacoco_coverage(tmp_path)
    assert cov["percent"] == 20.0
    assert cov["files"][0]["file"].endswith("T.java")

    assert _classify_maven(0, counts, "", 1)[0] == "failed"
    assert _classify_maven(0, {"passed": 0, "failed": 0, "errors": 1, "skipped": 0},
                           "Unable to obtain connection from database", 1)[0] == "env-issue"
    assert _classify_maven(0, {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}, "", 0)[0] == "no-tests"


def test_default_disabled_and_runner_guard(app_client, admin_headers, tmp_path: Path) -> None:
    root = _make_repo(tmp_path, body="def test_add():\n    assert True\n")
    _repo_doc("ecommerce", "R-TR-DIS", root)
    _enable(app_client, admin_headers, False)
    config = app_client.get("/api/v1/trace/tests/config", headers=admin_headers).json()["data"]
    assert config["enabled"] is False

    blocked = app_client.post("/api/v1/trace/tests/run", headers=admin_headers, json={"repoId": "R-TR-DIS"})
    assert blocked.status_code == 400
    assert "未开启" in blocked.json()["message"]

    node = app_client.put("/api/v1/trace/tests/config", headers=admin_headers,
                          json={"enabled": True, "runner": "jest", "timeoutSeconds": 120})
    assert node.status_code == 400
    bad_timeout = app_client.put("/api/v1/trace/tests/config", headers=admin_headers,
                                 json={"enabled": True, "runner": "pytest", "timeoutSeconds": 5})
    assert bad_timeout.status_code == 400


def test_real_run_with_coverage_and_env_scrub(app_client, admin_headers, tmp_path: Path) -> None:
    body = (
        "import os\n"
        "from calc import add\n\n\n"
        "def test_add():\n"
        "    assert add(1, 2) == 3\n\n"
        "def test_env_is_scrubbed():\n"
        "    assert 'LLM_API_KEY' not in os.environ\n"
        "    assert 'DATABASE_URL' not in os.environ\n"
    )
    root = _make_repo(tmp_path, body=body)
    _repo_doc("ecommerce", "R-TR-OK", root)
    assert _enable(app_client, admin_headers, True).status_code == 200

    task = app_client.post("/api/v1/trace/tests/run", headers=admin_headers,
                           json={"repoId": "R-TR-OK"}).json()["data"]
    final = _wait(app_client, admin_headers, task["id"])
    assert final["status"] == "已完成", final

    run = app_client.get("/api/v1/trace/tests/latest?repoId=R-TR-OK", headers=admin_headers).json()["data"]
    assert run["ready"] is True
    assert run["status"] == "passed"
    assert run["counts"]["passed"] >= 2
    assert run["counts"]["failed"] == 0
    assert run["coverage"]["percent"] > 0
    assert any(f["file"].endswith("calc.py") for f in run["coverage"]["files"])
    assert "passed" in run["outputTail"]
    # 列表接口
    runs = app_client.get("/api/v1/trace/tests/runs?repoId=R-TR-OK", headers=admin_headers).json()["data"]
    assert runs and runs[0]["id"] == run["id"]


def test_failing_tests_classified_as_failed(app_client, admin_headers, tmp_path: Path) -> None:
    root = _make_repo(tmp_path, body="def test_bad():\n    assert 1 == 2\n")
    _repo_doc("ecommerce", "R-TR-FAIL", root)
    _enable(app_client, admin_headers, True)
    task = app_client.post("/api/v1/trace/tests/run", headers=admin_headers,
                           json={"repoId": "R-TR-FAIL"}).json()["data"]
    _wait(app_client, admin_headers, task["id"])
    run = app_client.get("/api/v1/trace/tests/latest?repoId=R-TR-FAIL", headers=admin_headers).json()["data"]
    assert run["status"] == "failed"
    assert run["counts"]["failed"] >= 1


def test_no_tests_and_env_issue(app_client, admin_headers, tmp_path: Path) -> None:
    _enable(app_client, admin_headers, True)
    # 没有测试
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    _repo_doc("ecommerce", "R-TR-EMPTY", empty)
    task = app_client.post("/api/v1/trace/tests/run", headers=admin_headers,
                           json={"repoId": "R-TR-EMPTY"}).json()["data"]
    _wait(app_client, admin_headers, task["id"])
    run = app_client.get("/api/v1/trace/tests/latest?repoId=R-TR-EMPTY", headers=admin_headers).json()["data"]
    assert run["status"] == "no-tests"

    # 依赖缺失 → 环境问题，而非代码失败
    root = _make_repo(tmp_path, body="import missing_dep_xyz\n\n\ndef test_x():\n    assert True\n")
    _repo_doc("ecommerce", "R-TR-ENV", root)
    task2 = app_client.post("/api/v1/trace/tests/run", headers=admin_headers,
                            json={"repoId": "R-TR-ENV"}).json()["data"]
    _wait(app_client, admin_headers, task2["id"])
    run2 = app_client.get("/api/v1/trace/tests/latest?repoId=R-TR-ENV", headers=admin_headers).json()["data"]
    assert run2["status"] == "env-issue"
    assert run2["envIssues"]
