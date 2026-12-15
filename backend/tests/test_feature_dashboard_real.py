"""文炫 17 项 · row32 数据看板：工作台统计必须现算，不许回放种子假数。

对应 Excel「展示测试执行、通过率和统计数据 / 支持 ECharts 可视化」。
种子里的 486 / 92.4% / 12.8M 是演示数字，改版要求全部由 store + 关系库现算。
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest


def _headers_for(user_id: str, role: str = "开发者") -> dict[str, str]:
    from app.config import settings

    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": user_id, "role": role, "type": "access", "iat": now,
         "exp": now + timedelta(minutes=10)},
        settings.app_secret, algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}", "X-Project-Id": "ecommerce"}


def _dashboard(app_client, headers) -> dict:
    resp = app_client.get("/api/v1/dashboard", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def test_seed_fake_numbers_are_gone(app_client, admin_headers) -> None:
    """种子里的 486 / 92.4% / 12.8M 必须被真实统计覆盖。"""
    data = _dashboard(app_client, admin_headers)
    values = [str(s.get("value")) for s in data["stats"]]
    assert "486" not in values, "假用例数 486 仍在返回"
    assert "92.4%" not in values, "假通过率 92.4% 仍在返回"
    assert "12.8M" not in values, "假 Token 消耗 12.8M 仍在返回"


def test_stats_labels_preserved(app_client, admin_headers) -> None:
    """版式字段（label 顺序）保持不变，只换数值来源。"""
    data = _dashboard(app_client, admin_headers)
    labels = [s["label"] for s in data["stats"]]
    assert labels == ["我的项目", "本周生成用例", "测试通过率", "本月 Token 消耗"]


def test_stats_match_store_counts(app_client, admin_headers) -> None:
    """每个指标都能和 store 里的真实条数对上。"""
    from app.store import store

    data = _dashboard(app_client, admin_headers)
    by_label = {s["label"]: s["value"] for s in data["stats"]}

    cases = store.all("testCases")
    projects = data["projects"]
    assert by_label["我的项目"] == len(projects)
    assert by_label["本周生成用例"] == len(cases)
    assert data["caseCount"] == len(cases)
    assert data["projectCount"] == len(projects)


def test_pass_rate_computed_from_real_statuses(app_client, admin_headers) -> None:
    """通过率 = 通过 / (通过 + 失败)，按真实 status 现算。"""
    from app.store import store

    data = _dashboard(app_client, admin_headers)
    cases = store.all("testCases")
    passed = sum(1 for c in cases if str(c.get("status", "")).lower() in {"passed", "通过", "approved"})
    failed = sum(1 for c in cases if str(c.get("status", "")).lower() in {"failed", "失败", "rejected"})
    executed = passed + failed
    expected = round(passed * 100 / executed, 1) if executed else 0.0

    assert data["passRate"] == expected
    assert f"{expected}%" in [str(s["value"]) for s in data["stats"]]


def test_pass_rate_reacts_to_new_data(app_client, admin_headers) -> None:
    """写入一条失败用例后通过率必须下降，证明不是常量。"""
    from app.store import store

    before = _dashboard(app_client, admin_headers)["passRate"]
    store.put("testCases", "TC-PASSRATE-PROBE", {
        "id": "TC-PASSRATE-PROBE", "title": "通过率探针用例",
        "status": "失败", "projectId": "ecommerce",
    })
    try:
        after = _dashboard(app_client, admin_headers)["passRate"]
        assert after < before, f"新增失败用例后通过率应下降：{before} → {after}"
    finally:
        store.delete("testCases", "TC-PASSRATE-PROBE")

    restored = _dashboard(app_client, admin_headers)["passRate"]
    assert restored == before, "删掉探针后通过率应恢复"


def test_counts_react_to_new_requirement(app_client, admin_headers) -> None:
    """需求数、任务数、报告数都随 store 变化，不是写死。"""
    from app.store import store

    before = _dashboard(app_client, admin_headers)
    store.put("requirements", "REQ-DASH-PROBE", {
        "id": "REQ-DASH-PROBE", "title": "看板探针需求",
        "status": "待解析", "projectId": "ecommerce",
    })
    store.put("taskHistory", "T-DASH-PROBE", {
        "id": "T-DASH-PROBE", "name": "看板探针任务",
        "status": "进行中", "projectId": "ecommerce",
    })
    try:
        after = _dashboard(app_client, admin_headers)
        assert after["requirementCount"] == before["requirementCount"] + 1
        assert after["taskCount"] == before["taskCount"] + 1
        assert after["runningTaskCount"] == before["runningTaskCount"] + 1
    finally:
        store.delete("requirements", "REQ-DASH-PROBE")
        store.delete("taskHistory", "T-DASH-PROBE")


def test_pending_and_running_status_normalized(app_client, admin_headers) -> None:
    """中英文状态都要归一到 running / pending 口径。"""
    from app.store import store

    before = _dashboard(app_client, admin_headers)
    probes = {
        "T-NORM-EN-RUN": {"status": "running", "name": "英文运行中"},
        "T-NORM-CN-RUN": {"status": "进行中", "name": "中文进行中"},
        "T-NORM-EN-PEND": {"status": "pending", "name": "英文待处理"},
        "T-NORM-CN-PEND": {"status": "待评审", "name": "中文待评审"},
    }
    for tid, extra in probes.items():
        store.put("taskHistory", tid, {"id": tid, "projectId": "ecommerce", **extra})
    try:
        after = _dashboard(app_client, admin_headers)
        assert after["runningTaskCount"] == before["runningTaskCount"] + 2
        assert after["pendingCount"] == before["pendingCount"] + 2
    finally:
        for tid in probes:
            store.delete("taskHistory", tid)


def test_recent_lists_are_real_and_bounded(app_client, admin_headers) -> None:
    """最近任务/报告取真实数据，最多 5 条。"""
    from app.store import store

    data = _dashboard(app_client, admin_headers)
    assert len(data["recentTasks"]) <= 5
    assert len(data["recentReports"]) <= 5
    task_ids = {t["id"] for t in store.all("taskHistory")}
    for item in data["recentTasks"]:
        assert item["id"] in task_ids


def test_project_scoped_items_are_filtered(app_client, admin_headers) -> None:
    """不属于当前用户可见项目的记录不计入统计。"""
    from app.store import store

    before = _dashboard(app_client, admin_headers)
    store.put("testCases", "TC-FOREIGN-PROBE", {
        "id": "TC-FOREIGN-PROBE", "title": "别的项目用例",
        "status": "通过", "projectId": "不存在的项目",
    })
    try:
        after = _dashboard(app_client, admin_headers)
        assert after["caseCount"] == before["caseCount"], "外部项目用例不应计入"
    finally:
        store.delete("testCases", "TC-FOREIGN-PROBE")


def test_unassigned_items_counted(app_client, admin_headers) -> None:
    """无 projectId 的历史数据（种子里大量如此）仍要计入，否则看板会归零。"""
    from app.store import store

    before = _dashboard(app_client, admin_headers)
    store.put("testCases", "TC-NOPID-PROBE", {
        "id": "TC-NOPID-PROBE", "title": "无项目用例", "status": "通过",
    })
    try:
        after = _dashboard(app_client, admin_headers)
        assert after["caseCount"] == before["caseCount"] + 1
    finally:
        store.delete("testCases", "TC-NOPID-PROBE")


def test_non_admin_sees_own_projects_only(app_client, admin_headers) -> None:
    """开发者只看自己参与的项目，项目数小于管理员。"""
    admin_data = _dashboard(app_client, admin_headers)
    dev_data = _dashboard(app_client, _headers_for("U-002"))
    assert dev_data["projectCount"] <= admin_data["projectCount"]
    dev_projects = {p["id"] for p in dev_data["projects"]}
    admin_projects = {p["id"] for p in admin_data["projects"]}
    assert dev_projects <= admin_projects


def test_dashboard_layout_fields_kept(app_client, admin_headers) -> None:
    """版式字段（tokenTrend / alerts / todos / activities）保留，供 ECharts 与卡片渲染。"""
    data = _dashboard(app_client, admin_headers)
    for key in ("tokenTrend", "alerts", "todos", "activities", "stats"):
        assert key in data, f"缺少版式字段 {key}"
    assert isinstance(data["tokenTrend"], list)


def test_dashboard_requires_login(app_client) -> None:
    assert app_client.get("/api/v1/dashboard").status_code == 401
