"""地基一 W3：失败聚类规则引擎 + UI 批量任务状态映射 的验收测试。"""
from __future__ import annotations

from app import failure_cluster


def _item(http=None, code=None, verdict="不符", detail=""):
    return {"http": http, "code": code, "verdict": verdict, "detail": detail}


def test_classify_rules() -> None:
    c = failure_cluster.classify
    assert c(_item(http=-1, verdict="无法执行", detail="请求失败：Connection refused")) == "网络"
    assert c(_item(http=401)) == "鉴权"
    assert c(_item(http=403)) == "鉴权"
    assert c(_item(http=None, code=40100)) == "鉴权"
    assert c(_item(http=404)) == "路由"
    assert c(_item(http=500)) == "服务端"
    assert c(_item(http=502)) == "服务端"
    assert c(_item(http=400)) == "请求参数"
    assert c(_item(http=422)) == "请求参数"
    assert c(_item(http=200, verdict="不符", detail="预期业务码 0，实际 code=50001")) == "断言"
    assert c(_item(http=None, verdict="无法执行", detail="连接超时")) == "网络"


def test_summarize_counts_and_annotates() -> None:
    results = [
        _item(http=401, verdict="不符"),
        _item(http=403, verdict="不符"),
        _item(http=-1, verdict="无法执行", detail="请求失败：timeout"),
        _item(http=200, verdict="不符", detail="断言失败"),
        _item(http=200, verdict="通过"),   # 通过不计入
        _item(verdict="跳过"),              # 跳过不计入
    ]
    counts = failure_cluster.summarize(results)
    assert counts == {"鉴权": 2, "网络": 1, "断言": 1}
    assert results[0]["category"] == "鉴权"
    assert "令牌" in results[0]["categoryHint"]
    assert "category" not in results[4]  # 通过项不打类别


def test_suite_report_contains_clusters(app_client, admin_headers) -> None:
    """W2 的套件真实执行 + W3 聚类：报告应落库聚类结果与 createdAt。"""
    app_client.post(
        "/api/v1/testcases",
        headers=admin_headers,
        json={"title": "W3 聚类验收", "relatedApi": "GET /api/w3-unreachable", "expected": "HTTP 200", "caseType": "api"},
    )
    suite = app_client.post("/api/v1/api-suites", headers=admin_headers,
                            json={"name": "W3 聚类套件", "cron": "0 2 * * *", "count": 0}).json()["data"]

    import time
    task = app_client.post(f"/api/v1/api-suites/{suite['id']}/run", headers=admin_headers).json()["data"]
    deadline = time.time() + 15
    while time.time() < deadline:
        current = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if current["status"] != "进行中":
            break
        time.sleep(0.2)
    assert current["status"] == "已完成"

    report = next(r for r in app_client.get("/api/v1/api-reports", headers=admin_headers).json()["data"]
                  if r.get("suiteId") == suite["id"])
    assert report["createdAt"]
    assert report["clusters"]  # 有失败就有聚类
    assert sum(report["clusters"].values()) == len(report["failures"])
    assert all(f["category"] for f in report["failures"])
    assert any(d["caseId"] and d["verdict"] for d in report["details"])


def test_ui_batch_status_maps_task_record(app_client, admin_headers) -> None:
    """UI 批量轮询接口：从 tasks 集合还原运行中/完成/失败三种视图（原 JOBS 结构不变）。"""
    from app import tasks as task_service
    from app.store import store

    pid_headers = admin_headers
    # 运行中：带结构化 runtime
    running = task_service.create("ecommerce", "W3 批量", "WebUI", "测试",
                                  kind="ui_batch_run", payload={"limit": 5})
    task_service.set_runtime(running, {"index": 2, "total": 5, "current": "TC-1 通过"})

    # 完成：带 output
    done = task_service.create("ecommerce", "W3 批量完成", "WebUI", "测试",
                               kind="ui_batch_run", payload={"limit": 1})
    done["output"] = {"batchId": done["id"], "passed": 1, "failed": 0, "executed": 1}
    store.put("tasks", done["id"], done)
    task_service.finish(done, True, "通过 1 / 失败 0 / 共 1 条")

    # 失败
    failed = task_service.create("ecommerce", "W3 批量失败", "WebUI", "测试",
                                 kind="ui_batch_run", payload={"limit": 1})
    task_service.finish(failed, False, "服务重启中断")

    r = app_client.get(f"/api/v1/ui/run-batch/{running['id']}", headers=pid_headers)
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    assert body["status"] == "running"
    assert body["index"] == 2 and body["total"] == 5 and body["current"] == "TC-1 通过"

    r = app_client.get(f"/api/v1/ui/run-batch/{done['id']}", headers=pid_headers)
    body = r.json()["data"]
    assert body["status"] == "finished"
    assert body["result"]["passed"] == 1

    r = app_client.get(f"/api/v1/ui/run-batch/{failed['id']}", headers=pid_headers)
    body = r.json()["data"]
    assert body["status"] == "failed"
    assert "中断" in body["error"]

    missing = app_client.get("/api/v1/ui/run-batch/T-no-such", headers=pid_headers)
    assert missing.status_code == 404
