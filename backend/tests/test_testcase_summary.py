"""用例列表摘要：大字段不进列表，详情按需读取。"""
from __future__ import annotations


def test_summary_omits_script_and_detail_returns_full(app_client, admin_headers):
    created = app_client.post("/api/v1/testcases", headers=admin_headers, json={
        "title": "摘要视图脚本字段验证", "module": "商品与类目", "type": "异常",
        "priority": "P1", "steps": ["调用接口"], "expected": "HTTP 4xx",
        "caseType": "api", "relatedApi": "POST /admin/files/upload",
        "requirementId": "V1-FR-014", "source": "手工", "owner": "张伟",
    })
    assert created.status_code == 200, created.text
    case_id = created.json()["data"]["id"]

    summary = app_client.get("/api/v1/testcases?view=summary", headers=admin_headers)
    assert summary.status_code == 200, summary.text
    payload = summary.json()["data"]
    row = next(item for item in payload["items"] if item["id"] == case_id)
    assert "script" not in row
    assert row["hasScript"] is True
    assert row["relatedApi"] == "POST /admin/files/upload"
    assert row["automationImplementation"] == "executable"
    assert row["automationFeasibility"] == "feasible"

    detail = app_client.get(f"/api/v1/testcases/detail/{case_id}", headers=admin_headers)
    assert detail.status_code == 200, detail.text
    assert "script" in detail.json()["data"]
    app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)
