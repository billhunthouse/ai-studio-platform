"""row30 独立测试计划：CRUD / 状态机 / 进度现算 / 版本聚合。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import test_plan as plans
from app.main import app
from app.store import store


@pytest.fixture(autouse=True)
def _clean():
    for row in store.all(plans.COLLECTION):
        if row.get("id"):
            store.delete(plans.COLLECTION, row["id"])
    # 每个测试独立：清掉执行结果，避免串扰
    for row in store.all("testResults"):
        if row.get("id") and str(row.get("caseId") or "").startswith("TC"):
            store.delete("testResults", row["id"])
    yield
    for row in store.all(plans.COLLECTION):
        if row.get("id"):
            store.delete(plans.COLLECTION, row["id"])


@pytest.fixture()
def client(admin_headers):
    return TestClient(app, headers=admin_headers)


def _create(pid: str = "ecommerce", **patch: object) -> dict:
    body = {
        "name": "回归测试计划", "version": "v2.1", "suite": "电商核心",
        "description": "版本回归", "cases": ["TC-1", "TC-2", "TC-3"],
        "assignees": ["张三"], "tags": ["回归"],
    }
    body.update(patch)
    return plans.create_plan(pid, body)


# ---------------- 创建与校验 ----------------

def test_create_plan_sets_defaults():
    plan = _create()
    assert plan["status"] == "草稿"
    assert plan["projectId"] == "ecommerce"
    assert plan["version"] == "v2.1"
    assert len(plan["cases"]) == 3
    assert plan["id"].startswith("TP-")


def test_create_rejects_empty_name():
    with pytest.raises(Exception) as exc:
        _create(name="")
    assert "名称" in str(exc.value)


def test_create_rejects_bad_status():
    with pytest.raises(Exception) as exc:
        _create(status="未知状态")
    assert "状态" in str(exc.value)


def test_create_dedupes_cases():
    plan = _create(cases=["TC-1", "TC-2", "TC-1", "TC-3", "TC-2"])
    assert plan["cases"] == ["TC-1", "TC-2", "TC-3"]


def test_create_rejects_too_many_cases():
    with pytest.raises(Exception) as exc:
        _create(cases=[f"TC-{i}" for i in range(5001)])
    assert "5000" in str(exc.value)


# ---------------- 查询 / 更新 / 删除 ----------------

def test_get_and_list():
    _create(name="计划A", version="v1")
    _create(name="计划B", version="v2")
    assert len(plans.list_plans("ecommerce")) == 2
    assert len(plans.list_plans("ecommerce", version="v1")) == 1
    row = plans.list_plans("ecommerce")[0]
    assert plans.get_plan("ecommerce", row["id"])["id"] == row["id"]


def test_get_missing_raises():
    with pytest.raises(Exception) as exc:
        plans.get_plan("ecommerce", "TP-NOPE")
    assert "不存在" in str(exc.value)


def test_project_isolation():
    _create(pid="p1", name="P1计划")
    assert plans.list_plans("p1")
    assert plans.list_plans("p2") == []


def test_update_plan():
    plan = _create()
    updated = plans.update_plan("ecommerce", plan["id"], {
        "name": "改名", "cases": ["TC-9"], "tags": ["冒烟"],
    })
    assert updated["name"] == "改名"
    assert updated["cases"] == ["TC-9"]
    assert updated["tags"] == ["冒烟"]
    assert updated["version"] == "v2.1"  # 未传字段保留


def test_update_rejects_status_change():
    plan = _create()
    with pytest.raises(Exception) as exc:
        plans.update_plan("ecommerce", plan["id"], {"status": "进行中"})
    assert "/status" in str(exc.value)


def test_remove_plan():
    plan = _create()
    assert plans.remove_plan("ecommerce", plan["id"]) is True
    assert plans.remove_plan("ecommerce", plan["id"]) is False


# ---------------- 状态机 ----------------

@pytest.mark.parametrize("sequence", [
    ["就绪", "进行中", "已完成"],
    ["就绪", "草稿", "已归档"],
    ["就绪", "进行中", "已归档"],
])
def test_valid_transitions(sequence):
    plan = _create()  # 初始状态为「草稿」，所以序列从「就绪」开始
    for target in sequence:
        plan = plans.transition("ecommerce", plan["id"], target)
        assert plan["status"] == target


@pytest.mark.parametrize("bad", ["进行中", "已完成", "不存在"])
def test_invalid_transitions(bad):
    plan = _create()  # 草稿只能到 就绪 / 已归档
    with pytest.raises(Exception) as exc:
        plans.transition("ecommerce", plan["id"], bad)
    assert "不允许" in str(exc.value) or "未知状态" in str(exc.value)


# ---------------- 进度现算 ----------------

def test_progress_all_not_run():
    plan = _create()
    result = plans.progress("ecommerce", plan["id"])
    assert result["total"] == 3
    assert result["notRun"] == 3
    assert result["executed"] == 0
    assert result["progressPercent"] == 0.0
    assert result["passRate"] == 0.0


def test_progress_uses_real_test_results():
    plan = _create()
    store.put("testResults", "R-1", {"id": "R-1", "projectId": "ecommerce", "caseId": "TC-1",
                                     "verdict": "通过", "at": "2026-12-12T10:00:00Z"})
    store.put("testResults", "R-2", {"id": "R-2", "projectId": "ecommerce", "caseId": "TC-2",
                                     "verdict": "失败", "at": "2026-12-12T10:01:00Z"})
    result = plans.progress("ecommerce", plan["id"])
    assert result["executed"] == 2
    assert result["passed"] == 1
    assert result["failed"] == 1
    assert result["notRun"] == 1
    assert result["passRate"] == 50.0
    assert result["progressPercent"] == round(2 / 3 * 100, 1)


def test_progress_normalizes_english_verdict():
    plan = _create()
    store.put("testResults", "R-3", {"id": "R-3", "projectId": "ecommerce", "caseId": "TC-1",
                                     "verdict": "passed", "at": "2026-12-12T10:00:00Z"})
    result = plans.progress("ecommerce", plan["id"])
    assert result["passed"] == 1


def test_progress_ignores_unrelated_cases():
    plan = _create()
    store.put("testResults", "R-X", {"id": "R-X", "projectId": "ecommerce", "caseId": "TC-OTHER",
                                     "verdict": "通过", "at": "2026-12-12T10:00:00Z"})
    result = plans.progress("ecommerce", plan["id"])
    assert result["executed"] == 0  # 不在计划里的用例不算


def test_progress_empty_plan():
    plan = _create(cases=[])
    result = plans.progress("ecommerce", plan["id"])
    assert result["total"] == 0
    assert result["progressPercent"] == 0.0


# ---------------- 版本聚合 ----------------

def test_version_summary():
    _create(name="A", version="v1", cases=["1", "2"])
    _create(name="B", version="v1", cases=["3"])
    _create(name="C", version="v2", cases=["4"])
    summary = plans.version_summary("ecommerce")
    assert len(summary) == 2
    v1 = next(v for v in summary if v["version"] == "v1")
    assert v1["plans"] == 2
    assert v1["cases"] == 3
    assert v1["byStatus"]["草稿"] == 2


def test_version_summary_handles_missing_version():
    _create(version="")
    summary = plans.version_summary("ecommerce")
    assert summary[0]["version"] == "未指定版本"


# ---------------- 路由 ----------------

def test_crud_endpoints(client):
    r = client.post("/api/v1/test-plans", json={
        "name": "接口建的计划", "version": "v3", "cases": ["TC-1", "TC-2"],
    })
    assert r.status_code == 200
    plan = r.json()["data"]
    pid = plan["id"]

    assert client.get("/api/v1/test-plans").json()["data"]
    assert client.get(f"/api/v1/test-plans/{pid}").json()["data"]["name"] == "接口建的计划"
    assert client.put(f"/api/v1/test-plans/{pid}", json={"name": "改过"}).status_code == 200
    assert client.get(f"/api/v1/test-plans/{pid}/progress").status_code == 200
    assert client.delete(f"/api/v1/test-plans/{pid}").status_code == 200


def test_status_endpoint(client):
    plan = _create()
    r = client.post(f"/api/v1/test-plans/{plan['id']}/status", json={"status": "就绪"})
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "就绪"

    r = client.post(f"/api/v1/test-plans/{plan['id']}/status", json={"status": "已完成"})
    assert r.status_code == 400


def test_filter_and_versions_endpoints(client):
    _create(version="v1")
    _create(version="v2")
    assert len(client.get("/api/v1/test-plans?version=v1").json()["data"]) == 1
    versions = client.get("/api/v1/test-plans/versions").json()["data"]["versions"]
    assert len(versions) == 2


def test_endpoints_require_admin():
    anon = TestClient(app)
    assert anon.get("/api/v1/test-plans").status_code in (401, 403)
    assert anon.post("/api/v1/test-plans", json={"name": "x"}).status_code in (401, 403)
