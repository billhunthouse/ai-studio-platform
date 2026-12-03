"""地基一 W1：运行时任务 API 的验收测试。

覆盖退出门禁的关键行为：
- 任务记录的创建 / 列表 / 详情 / 回写 / 取消 / 移除 / 清理；
- 已结束任务拒绝重复回写与取消（409）；
- 未登记重放执行器的任务类型拒绝重试（409）；
- 接入了任务记录的动作（用例生成）会在 tasks 集合留下真实执行轨迹。
"""
from __future__ import annotations


def test_task_lifecycle(app_client, admin_headers) -> None:
    created = app_client.post("/api/v1/tasks", headers=admin_headers, json={"name": "验收任务", "type": "生成"})
    assert created.status_code == 200, created.text
    task = created.json()["data"]
    assert task["status"] == "进行中"
    assert task["progress"] == 10

    listed = app_client.get("/api/v1/tasks", headers=admin_headers)
    assert listed.status_code == 200
    assert any(t["id"] == task["id"] for t in listed.json()["data"])

    finished = app_client.post(f"/api/v1/tasks/{task['id']}/finish", headers=admin_headers, json={"ok": True, "result": "产出 3 条"})
    assert finished.status_code == 200
    done = finished.json()["data"]
    assert done["status"] == "已完成"
    assert done["progress"] == 100
    assert done["result"] == "产出 3 条"
    assert done["finishedAt"]

    # 已结束任务：重复回写 / 取消 一律 409
    again = app_client.post(f"/api/v1/tasks/{task['id']}/finish", headers=admin_headers, json={"ok": True})
    assert again.status_code == 409
    cancel = app_client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=admin_headers)
    assert cancel.status_code == 409

    # 未登记重放执行器的类型：重试 409（诚实拒绝，不假跑）
    retry = app_client.post(f"/api/v1/tasks/{task['id']}/retry", headers=admin_headers)
    assert retry.status_code == 409

    removed = app_client.delete(f"/api/v1/tasks/{task['id']}", headers=admin_headers)
    assert removed.status_code == 200
    missing = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers)
    assert missing.status_code == 404


def test_task_cancel_marks_paused(app_client, admin_headers) -> None:
    created = app_client.post("/api/v1/tasks", headers=admin_headers, json={"name": "将被暂停", "type": "解析"})
    task = created.json()["data"]
    canceled = app_client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=admin_headers)
    assert canceled.status_code == 200
    data = canceled.json()["data"]
    assert data["status"] == "已暂停"
    assert data["result"] == "用户已暂停"
    # 暂停后不可重复暂停 / 不可回写完成（防止前端 action 迟到覆盖暂停状态）
    assert app_client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=admin_headers).status_code == 409
    assert app_client.post(f"/api/v1/tasks/{task['id']}/finish", headers=admin_headers,
                           json={"ok": True, "result": "迟到"}).status_code == 409


def test_clear_completed(app_client, admin_headers) -> None:
    for name in ("清理甲", "清理乙"):
        task = app_client.post("/api/v1/tasks", headers=admin_headers, json={"name": name, "type": "生成"}).json()["data"]
        app_client.post(f"/api/v1/tasks/{task['id']}/finish", headers=admin_headers, json={"ok": True})
    cleared = app_client.post("/api/v1/tasks/clear-completed", headers=admin_headers)
    assert cleared.status_code == 200
    assert cleared.json()["data"]["removed"] >= 2
    remaining = app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]
    assert all(t["status"] != "已完成" for t in remaining)


def test_generate_cases_records_task(app_client, admin_headers, fake_llm) -> None:
    """不接 requirementId 的生成请求走纯文本上下文，应留下真实任务记录。"""
    before = {t["id"] for t in app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]}
    generated = app_client.post(
        "/api/v1/testcases/generate",
        headers=admin_headers,
        json={"source": "用户登录：账号密码登录、验证码登录、异常锁定", "engine": "external"},
    )
    assert generated.status_code == 200, generated.text
    after = app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]
    new_tasks = [t for t in after if t["id"] not in before]
    assert len(new_tasks) == 1
    task = new_tasks[0]
    assert task["name"].startswith("AI 生成用例")
    assert task["status"] == "已完成"
    assert task["kind"] == "generate_cases"
    assert "payload" in task

    # 登记了重放执行器的任务：服务端重试应产生一条新任务记录
    retried = app_client.post(f"/api/v1/tasks/{task['id']}/retry", headers=admin_headers)
    assert retried.status_code == 200, retried.text
    new_task = retried.json()["data"]
    assert new_task["id"] != task["id"]
    assert new_task["status"] in ("进行中", "已完成", "失败")


def test_failed_generate_records_failure(app_client, admin_headers) -> None:
    """外部模型未配置时生成失败，任务记录应如实标记失败（不是假装成功）。"""
    before = {t["id"] for t in app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]}
    resp = app_client.post(
        "/api/v1/testcases/generate",
        headers=admin_headers,
        json={"source": "任意需求文本", "engine": "external"},
    )
    assert resp.status_code in (502, 503)
    after = app_client.get("/api/v1/tasks", headers=admin_headers).json()["data"]
    new_tasks = [t for t in after if t["id"] not in before]
    assert len(new_tasks) == 1
    assert new_tasks[0]["status"] == "失败"
