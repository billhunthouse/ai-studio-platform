"""App 用例重复执行拦截：以任务状态为准，连点不会生成第二个任务。"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app import app_executor, tasks as task_service
from app.routers import app_runner as router


class FakeStore:
    def __init__(self):
        self.data: dict[tuple[str, str], dict] = {}

    def get(self, collection, doc_id, project_id=None):
        return self.data.get((collection, doc_id))

    def put(self, collection, doc_id, value):
        self.data[(collection, doc_id)] = value
        return value

    def all(self, collection, project_id=None):
        return [v for (c, _), v in self.data.items() if c == collection]


def test_running_cases_and_duplicate_guard(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(router, "store", fake)
    monkeypatch.setattr(task_service, "list_tasks", lambda pid: [
        {"id": "T-RUN", "status": task_service.STATUS_RUNNING, "kind": app_executor.KIND,
         "name": "App 自动化：登录冒烟", "payload": {"caseId": "AC-1", "runId": "AR-1"}},
        {"id": "T-DONE", "status": task_service.STATUS_DONE, "kind": app_executor.KIND,
         "name": "App 自动化：已结束", "payload": {"caseId": "AC-2", "runId": "AR-2"}},
    ])

    items = router.running_cases("P-1")["data"]
    assert [item["caseId"] for item in items] == ["AC-1"]
    assert items[0]["runId"] == "AR-1"

    fake.put("devices", "D-1", {"id": "D-1", "name": "测试机", "status": "在线", "occupancy": "空闲"})
    fake.put("appCases", "AC-1", {
        "id": "AC-1", "projectId": "P-1", "title": "登录冒烟",
        "irSteps": [{"keyword": "click", "args": {"value": "id=login"}, "raw": "点击登录"}],
    })

    with pytest.raises(HTTPException) as raised:
        router.start_run(router.StartBody(caseId="AC-1", deviceId="D-1"), "P-1")
    assert raised.value.status_code == 409
    assert "正在执行中" in raised.value.detail
    assert "AR-1" in raised.value.detail
