"""预期结果可编辑 + 修正经验沉淀 + 生成复用 验收测试。"""
from __future__ import annotations

from app import case_experience
from app.case_runner import _judge, parse_expectation
from app.store import store


CASE = {
    "id": "TC-EXP-1", "projectId": "ecommerce", "title": "文件上传缺少 file",
    "module": "商品与类目", "caseType": "api", "relatedApi": "POST /admin/files/upload",
    "requirementId": "V1-FR-014", "expected": "HTTP 4xx",
}


def _cleanup(pid: str = "ecommerce") -> None:
    for item in store.all(case_experience.COLLECTION, pid):
        if item.get("caseId", "").startswith("TC-EXP-"):
            store.delete(case_experience.COLLECTION, item["id"])


def test_exact_http_and_business_code_expectation():
    exp = parse_expectation("HTTP 500，业务码 50000")
    assert exp["http"] == 500 and exp["codeExact"] == 50000
    passed, reason = _judge(exp["http"], exp["code"], exp["dataNonEmpty"], 500,
                            {"code": 50000, "msg": "系统异常"}, exp["codeExact"])
    assert passed is True and reason == ""
    failed, reason = _judge(exp["http"], exp["code"], exp["dataNonEmpty"], 500,
                            {"code": 0, "msg": "ok"}, exp["codeExact"])
    assert failed is False and "预期业务码 50000" in reason
    # 旧的 4xx 语义保持不变
    exp4 = parse_expectation("HTTP 4xx（或业务码非 0）明确提示参数缺失")
    assert exp4["http"] == "4xx" and exp4["code"] == "nonzero"


def test_record_query_and_prompt_block():
    _cleanup()
    lesson = case_experience.record_correction(
        "ecommerce", CASE, "HTTP 4xx", "HTTP 500，业务码 50000",
        note="该接口对缺失必填参数的实际契约就是 500", actor="张伟")
    assert lesson and lesson["relatedApi"] == "POST /admin/files/upload"
    found = case_experience.query("ecommerce", related_api="POST /admin/files/upload")
    assert [x["id"] for x in found] == [lesson["id"]]
    block = case_experience.prompt_block("ecommerce", requirement_id="V1-FR-014")
    assert "HTTP 500，业务码 50000" in block and "实际契约" in block
    # 同用例同修正重复保存时复用，不新增经验
    again = case_experience.record_correction(
        "ecommerce", CASE, "HTTP 4xx", "HTTP 500，业务码 50000", note="补充说明", actor="张伟")
    assert again["id"] == lesson["id"]
    assert len(case_experience.query("ecommerce", requirement_id="V1-FR-014")) == 1
    _cleanup()


def test_apply_expected_lessons_only_for_same_api():
    _cleanup()
    case_experience.record_correction(
        "ecommerce", CASE, "HTTP 4xx", "HTTP 500，业务码 50000", note="契约修正", actor="张伟")
    drafts = [
        {"title": "同接口新用例", "relatedApi": "POST /admin/files/upload", "expected": "返回明确错误"},
        {"title": "其他接口", "relatedApi": "GET /admin/reviews", "expected": "HTTP 200"},
    ]
    case_experience.apply_expected_lessons("ecommerce", drafts)
    assert drafts[0]["expected"] == "HTTP 500，业务码 50000"
    assert drafts[0]["experienceRefs"]
    assert drafts[1]["expected"] == "HTTP 200"  # 不误套
    _cleanup()


def test_update_expected_persists_lesson_via_api(app_client, admin_headers):
    _cleanup()
    created = app_client.post("/api/v1/testcases", headers=admin_headers, json={
        "title": "预期修正经验 API 用例", "module": "商品与类目", "type": "异常",
        "priority": "P1", "steps": ["调用接口"], "expected": "HTTP 4xx",
        "caseType": "api", "relatedApi": "POST /admin/files/upload",
        "requirementId": "V1-FR-014", "source": "手工", "owner": "张伟",
    })
    assert created.status_code == 200, created.text
    case_id = created.json()["data"]["id"]
    assert case_id.startswith("TC-EXP-") is False  # 平台自增 ID 正常
    updated = app_client.put(f"/api/v1/testcases/{case_id}", headers=admin_headers, json={
        "expected": "HTTP 500，业务码 50000",
        "expectedNote": "该接口对缺失 file 的实际返回就是 500",
    })
    assert updated.status_code == 200, updated.text
    data = updated.json()["data"]
    assert data["expected"] == "HTTP 500，业务码 50000"
    lesson = data.get("expectedLesson")
    assert lesson and lesson["oldExpected"] == "HTTP 4xx"
    assert lesson["note"] == "该接口对缺失 file 的实际返回就是 500"
    rows = app_client.get("/api/v1/testcases/experience", headers=admin_headers,
                          params={"relatedApi": "POST /admin/files/upload"}).json()["data"]
    assert any(row["id"] == lesson["id"] for row in rows)
    app_client.delete(f"/api/v1/testcases/{case_id}", headers=admin_headers)
    store.delete(case_experience.COLLECTION, lesson["id"])
