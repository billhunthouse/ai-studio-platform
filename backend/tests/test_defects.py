"""地基二：缺陷管理（草稿两阶段 / 状态机 / 统计口径 / SLA / 执行失败自动提单）验收测试。"""
from __future__ import annotations

from app import defect_service


def _create_draft(client, headers, title="登录接口执行失败", detail="HTTP 500", case_id="TC-900"):
    resp = client.post("/api/v1/defect-drafts", headers=headers,
                       json={"title": title, "detail": detail, "caseId": case_id})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def test_draft_two_phase_commit(app_client, admin_headers) -> None:
    draft = _create_draft(app_client, admin_headers)
    assert draft["status"] == "待确认"

    # 草稿不进正式缺陷统计
    stats = app_client.get("/api/v1/defects/stats", headers=admin_headers).json()["data"]
    assert stats["draftsPending"] >= 1
    total_before = stats["total"]

    # 级别非法 → 400
    bad = app_client.post(f"/api/v1/defect-drafts/{draft['id']}/confirm", headers=admin_headers,
                          json={"severity": "P9"})
    assert bad.status_code == 400

    # 确认转正 → 正式缺陷，SLA 自动计算
    defect = app_client.post(f"/api/v1/defect-drafts/{draft['id']}/confirm", headers=admin_headers,
                             json={"severity": "P1", "assignee": "张三"}).json()["data"]
    assert defect["id"].startswith("DEF-")
    assert defect["status"] == "新建"
    assert defect["severity"] == "P1"
    assert defect["slaDueAt"]
    assert defect["caseId"] == "TC-900"
    assert defect["origin"] == "测试发现"

    stats = app_client.get("/api/v1/defects/stats", headers=admin_headers).json()["data"]
    assert stats["total"] == total_before + 1

    # 已转正草稿不能重复确认 / 取消
    again = app_client.post(f"/api/v1/defect-drafts/{draft['id']}/confirm", headers=admin_headers,
                            json={"severity": "P1"})
    assert again.status_code == 400
    cancel = app_client.post(f"/api/v1/defect-drafts/{draft['id']}/cancel", headers=admin_headers)
    assert cancel.status_code == 400


def test_state_machine_rejects_illegal(app_client, admin_headers) -> None:
    defect = app_client.post("/api/v1/defects", headers=admin_headers,
                             json={"title": "状态机验收", "severity": "P2"}).json()["data"]

    # 新建 → 待回归 非法（必须先确认、修复）
    illegal = app_client.post(f"/api/v1/defects/{defect['id']}/transition", headers=admin_headers,
                              json={"to": "待回归"})
    assert illegal.status_code == 400
    assert "非法状态流转" in illegal.json()["message"]

    # 合法链路：新建→已确认→修复中→待回归→已关闭
    for to in ("已确认", "修复中", "待回归", "已关闭"):
        resp = app_client.post(f"/api/v1/defects/{defect['id']}/transition", headers=admin_headers,
                               json={"to": to})
        assert resp.status_code == 200, f"{to}: {resp.text}"
    closed = resp.json()["data"]
    assert closed["status"] == "已关闭"
    assert closed["closedAt"]

    # 重开：已关闭 → 新建，reopenCount+1
    reopened = app_client.post(f"/api/v1/defects/{defect['id']}/transition", headers=admin_headers,
                               json={"to": "新建"}).json()["data"]
    assert reopened["reopenCount"] == 1
    # 流转记录写入 comments
    assert any(c["kind"] == "transition" for c in reopened["comments"])


def test_comments(app_client, admin_headers) -> None:
    defect = app_client.post("/api/v1/defects", headers=admin_headers,
                             json={"title": "备注验收", "severity": "P3"}).json()["data"]
    updated = app_client.post(f"/api/v1/defects/{defect['id']}/comments", headers=admin_headers,
                              json={"text": "已定位为配置问题"}).json()["data"]
    assert updated["comments"][-1]["text"] == "已定位为配置问题"
    empty = app_client.post(f"/api/v1/defects/{defect['id']}/comments", headers=admin_headers,
                            json={"text": "  "})
    assert empty.status_code == 400


def test_sla_overdue(app_client, admin_headers) -> None:
    defect = app_client.post("/api/v1/defects", headers=admin_headers,
                             json={"title": "逾期验收", "severity": "P0"}).json()["data"]
    # 手工把 SLA 截止改到过去（直接改库，模拟逾期）
    from app.store import store
    defect["slaDueAt"] = "2020-01-01 00:00:00"
    store.put(defect_service.DEFECTS, defect["id"], defect)

    overdue = app_client.get("/api/v1/defects/overdue", headers=admin_headers).json()["data"]
    assert any(d["id"] == defect["id"] for d in overdue)
    stats = app_client.get("/api/v1/defects/stats", headers=admin_headers).json()["data"]
    assert stats["overdue"] >= 1

    # 关闭后不再逾期
    for to in ("已确认", "修复中", "待回归", "已关闭"):
        app_client.post(f"/api/v1/defects/{defect['id']}/transition", headers=admin_headers, json={"to": to})
    overdue = app_client.get("/api/v1/defects/overdue", headers=admin_headers).json()["data"]
    assert all(d["id"] != defect["id"] for d in overdue)


def test_execution_failure_auto_draft(app_client, admin_headers) -> None:
    """套件真实执行失败 → 自动生成缺陷草稿（同因去重，确认后转正并回链）。"""
    import time
    app_client.post("/api/v1/testcases", headers=admin_headers,
                    json={"title": "地基二自动提单验收", "relatedApi": "GET /api/defects-auto-draft",
                          "expected": "HTTP 200", "caseType": "api"})
    case = next(c for c in app_client.get("/api/v1/testcases", headers=admin_headers).json()["data"]
                if c["title"] == "地基二自动提单验收")
    suite = app_client.post("/api/v1/api-suites", headers=admin_headers,
                            json={"name": "地基二提单套件", "cron": "0 3 * * *", "count": 0}).json()["data"]

    before = len(app_client.get("/api/v1/defect-drafts?status=待确认", headers=admin_headers).json()["data"])
    task = app_client.post(f"/api/v1/api-suites/{suite['id']}/run", headers=admin_headers).json()["data"]
    deadline = time.time() + 20
    while time.time() < deadline:
        current = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if current["status"] != "进行中":
            break
        time.sleep(0.2)
    assert current["status"] == "已完成"

    drafts = app_client.get("/api/v1/defect-drafts?status=待确认", headers=admin_headers).json()["data"]
    mine = [d for d in drafts if d.get("caseId") == case["id"]]
    assert len(mine) >= 1
    draft = mine[0]
    assert draft["source"] == "执行失败"
    assert draft["runId"] == task["id"]
    assert draft["evidence"].get("reportId")
    assert len(drafts) > before

    # 确认转正后回链草稿
    defect = app_client.post(f"/api/v1/defect-drafts/{draft['id']}/confirm", headers=admin_headers,
                             json={"severity": "P2"}).json()["data"]
    assert defect["draftId"] == draft["id"]
    after = app_client.get("/api/v1/defect-drafts", headers=admin_headers).json()["data"]
    converted = next(d for d in after if d["id"] == draft["id"])
    assert converted["status"] == "已转正"
    assert converted["defectId"] == defect["id"]


def test_manual_run_failure_auto_draft(app_client, admin_headers) -> None:
    """单条用例手动执行失败也自动提草稿。"""
    case = app_client.post("/api/v1/testcases", headers=admin_headers,
                           json={"title": "单条执行提单验收", "relatedApi": "GET /api/single-run-fail",
                                 "expected": "HTTP 200", "caseType": "api"}).json()["data"]
    resp = app_client.post(f"/api/v1/testcases/{case['id']}/run", headers=admin_headers, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["verdict"] in ("不符", "无法执行")
    drafts = app_client.get("/api/v1/defect-drafts?status=待确认", headers=admin_headers).json()["data"]
    assert any(d.get("caseId") == case["id"] and d["source"] == "执行失败" for d in drafts)
