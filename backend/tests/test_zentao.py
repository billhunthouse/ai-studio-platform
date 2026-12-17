from __future__ import annotations

from app import defect_service, zentao
from app.store import store


SYSTEM = {
    "id": "DS-ZT", "projectId": "ecommerce", "name": "本地禅道", "type": "禅道",
    "provider": "zentao", "baseUrl": "http://127.0.0.1:8088", "account": "admin",
    "productId": "1", "autoPush": True, "autoPushEnvironment": True,
}


def _cleanup(draft_id: str) -> None:
    store.delete("defect_drafts", draft_id)


def test_bug_payload_maps_environment_and_links():
    payload = zentao._write_bug_payload(
        "ecommerce",
        {"title": "登录接口超时", "caseId": "TC-9001", "requirementId": "V1-FR-002",
         "failureCause": "environment", "failureCauseLabel": "环境不稳定",
         "zentaoStoryId": "88",
         "evidence": {"http": -1, "reportId": "R-1"}},
        SYSTEM,
    )
    assert payload["title"] == "[环境不稳定] 登录接口超时"
    assert payload["type"] == "config"
    assert payload["severity"] == 3 and payload["pri"] == 2
    assert payload["product"] == 1 and payload["story"] == 88
    assert "TC-9001" in payload["keywords"] and "V1-FR-002" in payload["keywords"]
    assert "testcases/TC-9001" in payload["steps"]
    assert "requirements/V1-FR-002" in payload["steps"]
    assert "HTTP" in payload["steps"]


def test_push_draft_success_records_external_bug(monkeypatch):
    monkeypatch.setattr(zentao, "_requirement", lambda pid, rid: None)
    seen = {}
    monkeypatch.setattr(zentao, "_api_call",
                        lambda system, method, path, json=None, retry_auth=True:
                        seen.update({"method": method, "path": path, "payload": json}) or {"id": 7})
    draft = {"id": "DFT-ZT-1", "projectId": "ecommerce", "title": "接口 500", "caseId": "TC-9002",
             "requirementId": "V1-FR-003", "failureCause": "bug", "failureCauseLabel": "疑似缺陷"}
    result = zentao.push_draft("ecommerce", draft, SYSTEM)
    assert result["ok"] is True and result["bugId"] == "7"
    assert result["url"].endswith("/bug-view-7.html")
    assert seen["method"] == "POST" and "/products/1/bugs" in seen["path"]
    stored = store.get("defect_drafts", "DFT-ZT-1", "ecommerce")
    assert stored and stored["externalBug"]["ok"] is True
    _cleanup("DFT-ZT-1")


def test_push_failure_does_not_raise(monkeypatch):
    monkeypatch.setattr(zentao, "_requirement", lambda pid, rid: None)

    def boom(*_args, **_kwargs):
        raise RuntimeError("connect refused")

    monkeypatch.setattr(zentao, "_api_call", boom)
    draft = {"id": "DFT-ZT-2", "projectId": "ecommerce", "title": "失败", "failureCause": "unknown"}
    result = zentao.push_draft("ecommerce", draft, SYSTEM)
    assert result["ok"] is False and "connect refused" in result["error"]
    assert store.get("defect_drafts", "DFT-ZT-2", "ecommerce")["externalPushError"]
    _cleanup("DFT-ZT-2")


def test_create_draft_auto_submits_environment_failure(monkeypatch):
    monkeypatch.setattr(zentao, "_requirement", lambda pid, rid: None)
    calls = []
    monkeypatch.setattr(zentao, "systems", lambda pid: [SYSTEM])
    monkeypatch.setattr(zentao, "_api_call",
                        lambda system, method, path, json=None, retry_auth=True:
                        calls.append(json) or {"id": 21})
    draft = defect_service.create_draft(
        "ecommerce", title="环境不可达自动提单", source="执行失败", trigger="测试",
        case_id="TC-9003", requirement_id="V1-FR-004", environment="http://127.0.0.1:8086",
        detail="Connection refused", evidence={"http": -1, "reportId": "R-2"}, dedupe=False,
    )
    assert draft["failureCause"] == "environment"
    assert draft["externalBug"]["ok"] is True and draft["externalBug"]["bugId"] == "21"
    assert calls and calls[0]["type"] == "config"
    _cleanup(draft["id"])


def test_environment_push_can_be_disabled(monkeypatch):
    monkeypatch.setattr(zentao, "_requirement", lambda pid, rid: None)
    system = {**SYSTEM, "autoPushEnvironment": False}
    calls = []
    monkeypatch.setattr(zentao, "systems", lambda pid: [system])
    monkeypatch.setattr(zentao, "_api_call", lambda *a, **k: calls.append(1) or {"id": 1})
    draft = defect_service.create_draft(
        "ecommerce", title="环境失败不推禅道", source="执行失败", trigger="测试",
        case_id="TC-9004", detail="Connection refused", evidence={"http": -1}, dedupe=False,
    )
    assert draft["failureCause"] == "environment"
    assert "externalBug" not in draft and calls == []
    _cleanup(draft["id"])


def test_push_links_native_zentao_case(monkeypatch):
    monkeypatch.setattr(zentao, "_requirement", lambda pid, rid: None)
    store.put("testCases", "TC-9100", {
        "id": "TC-9100", "projectId": "ecommerce", "title": "来源用例映射",
        "steps": ["打开页面", "提交请求"], "expected": "返回 4xx", "priority": "P2",
    })
    calls = []

    def fake(system, method, path, json=None, retry_auth=True):
        calls.append((path, json))
        return {"id": 55} if path.endswith("/testcases") else {"id": 56}

    monkeypatch.setattr(zentao, "_api_call", fake)
    draft = {"id": "DFT-ZT-3", "projectId": "ecommerce", "title": "500", "caseId": "TC-9100",
             "requirementId": "V1-FR-003", "failureCause": "bug", "failureCauseLabel": "疑似缺陷"}
    result = zentao.push_draft("ecommerce", draft, SYSTEM)
    assert result["ok"] and result["bugId"] == "56"
    bug_payload = next(payload for path, payload in calls if path.endswith("/bugs"))
    assert bug_payload["case"] == 55 and bug_payload["caseVersion"] == 1
    case_payload = next(payload for path, payload in calls if path.endswith("/testcases"))
    assert isinstance(case_payload["steps"], list) and case_payload["steps"][0]["step"] == "打开页面"
    mapping = store.get(zentao.CASE_MAP, "ecommerce:TC-9100", "ecommerce")
    assert mapping and mapping["zentaoCaseId"] == "55"
    store.delete("defect_drafts", "DFT-ZT-3")
    store.delete("testCases", "TC-9100")
    store.delete(zentao.CASE_MAP, "ecommerce:TC-9100")


def test_push_links_native_zentao_story(monkeypatch):
    store.put("testCases", "TC-9101", {
        "id": "TC-9101", "projectId": "ecommerce", "title": "来源需求映射",
        "steps": ["提交非法请求"], "expected": "返回 4xx", "priority": "P1",
    })
    monkeypatch.setattr(zentao, "_requirement", lambda pid, rid: {
        "id": rid, "title": "文件上传", "description": "上传图片并返回 URL", "priority": "P0",
    })
    calls = []

    def fake(system, method, path, json=None, retry_auth=True):
        calls.append((method, path, json))
        if method == "GET" and path.endswith("/stories?limit=500"):
            return {"stories": []}
        if method == "POST" and path.endswith("/stories"):
            return {"id": 66}
        if path.endswith("/testcases"):
            return {"id": 67}
        return {"id": 68}

    monkeypatch.setattr(zentao, "_api_call", fake)
    draft = {"id": "DFT-ZT-4", "projectId": "ecommerce", "title": "500", "caseId": "TC-9101",
             "requirementId": "V1-FR-014", "failureCause": "bug", "failureCauseLabel": "疑似缺陷"}
    result = zentao.push_draft("ecommerce", draft, SYSTEM)
    assert result["ok"] and result["bugId"] == "68" and result["storyId"] == "66"
    story_payload = next(payload for method, path, payload in calls
                         if method == "POST" and path.endswith("/stories"))
    assert story_payload["title"] == "[V1-FR-014] 文件上传" and story_payload["pri"] == 1
    case_payload = next(payload for method, path, payload in calls if path.endswith("/testcases"))
    assert case_payload["story"] == 66
    bug_payload = next(payload for method, path, payload in calls if path.endswith("/bugs"))
    assert bug_payload["story"] == 66 and bug_payload["case"] == 67
    mapping = store.get(zentao.STORY_MAP, "ecommerce:V1-FR-014", "ecommerce")
    assert mapping and mapping["zentaoStoryId"] == "66"
    store.delete("defect_drafts", "DFT-ZT-4")
    store.delete("testCases", "TC-9101")
    store.delete(zentao.CASE_MAP, "ecommerce:TC-9101")
    store.delete(zentao.STORY_MAP, "ecommerce:V1-FR-014")


def test_ensure_story_reuses_existing_story(monkeypatch):
    calls = []

    def fake(system, method, path, json=None, retry_auth=True):
        calls.append((method, path, json))
        if method == "GET" and path.endswith("/stories?limit=500"):
            return {"stories": [{"id": 60, "title": "[V1-FR-014] 文件上传"}]}
        return {"id": 99}

    monkeypatch.setattr(zentao, "_api_call", fake)
    monkeypatch.setattr(zentao, "_requirement", lambda pid, rid: {
        "id": rid, "title": "文件上传", "description": "", "priority": "P0",
    })
    story_id = zentao._ensure_story("ecommerce", {"requirementId": "V1-FR-014"}, SYSTEM)
    assert story_id == 60
    assert not any(method == "POST" and path.endswith("/stories") for method, path, _ in calls)
    mapping = store.get(zentao.STORY_MAP, "ecommerce:V1-FR-014", "ecommerce")
    assert mapping and mapping["zentaoStoryId"] == "60"
    store.delete(zentao.STORY_MAP, "ecommerce:V1-FR-014")
