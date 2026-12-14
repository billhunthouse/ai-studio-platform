"""接口版本记录、结构化 diff 与影响分析测试。"""
from __future__ import annotations

from pathlib import Path

from tests.conftest import login_headers


def _cleanup(pid: str, api_id: str) -> None:
    from app.api_versions import COLLECTION
    from app.store import store

    for item in store.all(COLLECTION, pid):
        if item.get("apiId") == api_id:
            store.delete(COLLECTION, item["id"])
    store.delete("apiDefs", api_id)


def _doc(api_id: str) -> dict:
    return {
        "id": api_id, "projectId": "payment", "method": "GET", "path": "/api/version-demo",
        "summary": "版本测试接口", "service": "payment-service", "module": "支付",
        "catalogPath": "支付/订单", "status": "启用",
        "authRequirement": "public",
        "requestSchema": {
            "params": [{"in": "query", "name": "page", "type": "integer", "required": False}],
            "bodyFields": [],
        },
        "responseSchema": {
            "wrapper": "", "shape": "object",
            "fields": [
                {"name": "id", "type": "integer", "required": True},
                {"name": "amount", "type": "string", "required": False},
            ],
        },
        "sources": [{"type": "HUMAN", "label": "手工"}],
    }


def test_api_version_diff_and_impact_route(app_client) -> None:
    from app import api_versions
    from app.store import store

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    api_id = "API-VER-TEST"
    api_versions_pid = "payment"
    doc = _doc(api_id)
    store.put("apiDefs", api_id, doc)
    try:
        initial = api_versions.record_version(api_versions_pid, doc, trigger="manual_edit")
        assert initial and initial["version"] == 1
        assert api_versions.record_version(api_versions_pid, doc, trigger="manual_edit") is None

        changed = {**doc}
        changed["requestSchema"] = {
            "params": [
                {"in": "query", "name": "page", "type": "integer", "required": False},
                {"in": "query", "name": "couponId", "type": "string", "required": True},
            ],
            "bodyFields": [],
        }
        changed["responseSchema"] = {
            "wrapper": "", "shape": "object",
            "fields": [
                {"name": "id", "type": "integer", "required": True},
                {"name": "amount", "type": "number", "required": False},
            ],
        }
        store.put("apiDefs", api_id, changed)
        second = api_versions.record_version(api_versions_pid, changed, trigger="spec_import")
        assert second and second["version"] == 2
        assert second["diffCounts"]["breaking"] >= 2
        assert any(item["field"].startswith("request.params") and item["change"] == "added" for item in second["diff"])
        assert any(item["field"].startswith("response.fields.amount.type") and item["breaking"] == "breaking" for item in second["diff"])

        listed = app_client.get(f"/api/v1/api-defs/{api_id}/versions", headers=headers).json()["data"]
        assert listed["currentVersion"] == 2
        assert len(listed["versions"]) == 2
        diff_resp = app_client.get(
            f"/api/v1/api-defs/{api_id}/versions/diff?fromVersionId={initial['id']}&toVersionId={second['id']}",
            headers=headers,
        ).json()["data"]
        assert diff_resp["from"]["version"] == 1 and diff_resp["to"]["version"] == 2
        assert any(item["breaking"] == "breaking" for item in diff_resp["diff"])
        impact = app_client.post(
            f"/api/v1/api-defs/{api_id}/versions/impact",
            headers=headers,
            json={"fromVersionId": initial["id"], "toVersionId": second["id"], "withAi": False},
        ).json()["data"]
        assert impact["impact"]["diffCounts"]["breaking"] >= 2
        assert impact["impact"]["risk"]["level"] == "high"
        assert impact["ai"]["status"] == "fallback"
        assert "v1" in impact["ai"]["summary"]
    finally:
        _cleanup(api_versions_pid, api_id)


def test_code_diff_build_for_git_repo(tmp_path: Path, monkeypatch) -> None:
    from app import impact

    monkeypatch.setenv("GIT_AUTHOR_NAME", "Test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.com")
    subprocess = __import__("subprocess")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    file = tmp_path / "app.py"
    file.write_text("def hello():\n    return 1\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    file.write_text("def hello():\n    return 2\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "change"], cwd=tmp_path, check=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()

    changed = impact.git_changes(tmp_path, base, head)
    diff = impact.build_code_diff(tmp_path, base, head, changed, "git")
    assert diff["summary"]["files"] == 1
    assert diff["files"][0]["path"] == "app.py"
    assert diff["files"][0]["hunks"]
    lines = diff["files"][0]["hunks"][0]["lines"]
    assert any(line["type"] == "add" and "return 2" in line["text"] for line in lines)
    assert any(line["type"] == "del" and "return 1" in line["text"] for line in lines)


def test_code_impact_ai_summary_fallback_route(app_client) -> None:
    from app import impact
    from app.store import store
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    run_id = "IMP-AI-TEST"
    store.put(impact.RUNS, run_id, {
        "id": run_id, "projectId": "payment", "mode": "git",
        "result": {
            "changedTotal": 1, "changed": [{"path": "app.py", "status": "M"}],
            "affectedApis": [], "uncoveredApis": [], "recommendedCases": [],
            "risk": {"level": "low", "reasons": ["仅测试"]},
            "radar": {"affectedFeatures": {"requirements": [], "pages": []}},
        },
        "summary": {"changedTotal": 1},
    })
    try:
        resp = app_client.post(f"/api/v1/trace/impact/runs/{run_id}/ai-summary",
                               headers=headers, json={"withAi": False})
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["status"] == "fallback"
        assert data["engine"] == "rule"
        assert "本次变更" in data["summary"]
    finally:
        store.delete(impact.RUNS, run_id)
