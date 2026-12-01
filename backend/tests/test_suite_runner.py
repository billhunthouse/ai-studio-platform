"""地基一 W2：执行器注册表 / 套件真实执行 / 环境配置 的验收测试。

退出门禁对应：
- API 套件执行真实发请求并产出报告（失败用例可见明细），不再直接写「成功」；
- 目标环境凭证加密存储、按项目解析；
- 后台任务真实推进到终态；服务重启后进行中任务如实标记中断。
"""
from __future__ import annotations

import time


def _wait_task(client, headers, task_id: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
        if task["status"] != "进行中":
            return task
        time.sleep(0.2)
    raise AssertionError(f"任务 {task_id} 未在 {timeout}s 内到达终态")


def test_suite_run_executes_for_real(app_client, admin_headers) -> None:
    """创建一条指向不可达环境的 API 用例 → 套件执行应真实跑出失败，而不是假成功。"""
    case = app_client.post(
        "/api/v1/testcases",
        headers=admin_headers,
        json={
            "title": "W2 验收：不可达接口",
            "relatedApi": "GET /api/definitely-not-reachable-w2",
            "expected": "HTTP 200，业务码为 0",
            "caseType": "api",
        },
    )
    assert case.status_code == 200, case.text
    case_id = case.json()["data"]["id"]

    suite = app_client.post(
        "/api/v1/api-suites",
        headers=admin_headers,
        json={"name": "W2 验收套件", "cron": "0 2 * * *", "count": 0},
    )
    assert suite.status_code == 200
    suite_id = suite.json()["data"]["id"]

    started = app_client.post(f"/api/v1/api-suites/{suite_id}/run", headers=admin_headers)
    assert started.status_code == 200, started.text
    task = started.json()["data"]
    assert task["kind"] == "api_suite_run"
    assert task["status"] == "进行中"

    final = _wait_task(app_client, admin_headers, task["id"])
    # 执行本身正常完成（任务成功），但用例判定为失败 → 套件结果必须是「失败」，不是假「成功」
    assert final["status"] == "已完成"
    assert "失败" in (final.get("result") or "")

    suites = app_client.get("/api/v1/api-suites", headers=admin_headers).json()["data"]
    updated = next(s for s in suites if s["id"] == suite_id)
    assert updated["lastResult"] == "失败"
    assert updated["count"] >= 1

    reports = app_client.get("/api/v1/api-reports", headers=admin_headers).json()["data"]
    mine = [r for r in reports if r.get("suiteId") == suite_id]
    assert len(mine) == 1
    report = mine[0]
    assert report["result"] == "失败"
    assert report["total"] >= 1
    assert any("W2 验收" in f["case"] for f in report["failures"])
    assert any(d["caseId"] == case_id for d in report["details"])

    # 用例本身也留下了真实执行痕迹
    cases = app_client.get("/api/v1/testcases", headers=admin_headers).json()["data"]
    mine_case = next(c for c in cases if c["id"] == case_id)
    assert mine_case["lastRun"]["verdict"] in ("无法执行", "不符")

    # 套件任务已登记重放：服务端重试应立即派发一条新的后台任务
    retried = app_client.post(f"/api/v1/tasks/{task['id']}/retry", headers=admin_headers)
    assert retried.status_code == 200, retried.text
    retry_task = retried.json()["data"]
    assert retry_task["id"] != task["id"]
    _wait_task(app_client, admin_headers, retry_task["id"])


def test_environment_credentials_encrypted(app_client, admin_headers) -> None:
    """环境凭证加密落库、读取解密还原；未配置项目回落演示默认值。"""
    from app import environments
    from app.case_runner import DEMO_ENV
    from app.store import store

    doc = environments.save_env(
        "PRJ-W2", "http://10.0.0.8:9000/",
        admin_user="root", admin_pass="s3cret", c_phone="13900000000", c_sms="888888",
    )
    assert "credentials" not in doc  # 返回值不含密文/明文凭证

    raw = store.get("environments", "env-PRJ-W2")
    assert raw["credentials"] != ""
    assert "s3cret" not in raw["credentials"]  # 落库为密文

    env = environments.get_env("PRJ-W2")
    assert env.base_url == "http://10.0.0.8:9000"  # 尾斜杠归一化
    assert env.admin_pass == "s3cret"
    assert env.c_sms == "888888"

    assert environments.get_env("PRJ-NO-SUCH") == DEMO_ENV  # 未配置 → 演示回落


def test_mark_interrupted_sweeps_running_tasks() -> None:
    """服务重启清扫：残留的进行中任务标记为失败（result=服务重启中断）。"""
    from app import task_runner, tasks as task_service

    task = task_service.create("PRJ-W2-SWEEP", "遗留任务", "测试执行", "测试")
    swept = task_runner.mark_interrupted()
    assert swept >= 1
    after = task_service.get("PRJ-W2-SWEEP", task["id"])
    assert after["status"] == "失败"
    assert after["result"] == "服务重启中断"
