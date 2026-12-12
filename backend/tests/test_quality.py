from __future__ import annotations

import pytest
from jsonschema import ValidationError

from app.quality.engine import AGENTS, CATALOG, CATALOG_DIGESTS, execute

BASE = "/api/v1/quality"
SAMPLES = [(key, item) for key, skill in CATALOG.items() for item in skill["examples"]]


@pytest.mark.parametrize("key,sample", SAMPLES, ids=[key + "-" + item["name"] for key, item in SAMPLES])
def test_skill_contract(key, sample):
    expected = sample["expected_status"]
    if expected == "invalid":
        with pytest.raises(ValidationError):
            execute(key, sample["input"])
        return
    upstream = []
    if key == "release-readiness-check" and expected == "pass":
        for source_key in ("quality-report-generation", "defect-risk-analysis"):
            sample_input = CATALOG[source_key]["examples"][0]["input"]
            upstream.append({"skill": source_key, "review": "approved", "result": execute(source_key, sample_input)})
    output = execute(key, sample["input"], upstream)
    assert output["status"] == expected
    if sample["finding"]:
        assert any(f["rule"] == sample["finding"] for f in output["findings"])


def test_quality_project_workflow(app_client, admin_headers):
    def checked(response):
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def post(path, data, headers=admin_headers):
        return checked(app_client.post(BASE + path, json=data, headers=headers))

    def get(path, headers=admin_headers):
        return checked(app_client.get(BASE + path, headers=headers))

    assert app_client.get(BASE + "/workspace").status_code == 401
    catalog = get("/catalog")
    assert len(catalog["skills"]) == len(CATALOG)
    assert set(k["agent"] for k in catalog["skills"]) == set(AGENTS)
    project_id = admin_headers["X-Project-Id"]
    other = next(p["id"] for p in checked(app_client.get("/api/v1/projects", headers=admin_headers))
                 if p["id"] != project_id)
    other_headers = {**admin_headers, "X-Project-Id": other}

    app_url = "https://quality.example.invalid"
    checked(app_client.put(BASE + "/target", json={"appUrl": app_url}, headers=admin_headers))
    assert get("/workspace")["appUrl"] == app_url
    assert get("/workspace", other_headers)["appUrl"] != app_url

    source = get("/sources")[0]
    snapshot = post("/sources/" + source["id"] + "?kind=requirement", {})
    assert snapshot["source"]["version"] == source["version"]
    performance = post("/evidence", {"kind": "performance", "title": "本地性能摘要",
        "body": '{"requests":12,"p95_ms":200,"failure_rate":0,"max_p95_ms":200,"max_failure_rate":0.01}'})
    assert get("/evidence/" + performance["id"])["analysis"]["passed"]
    ci = post("/evidence", {"kind": "execution", "title": "单元测试报告",
        "body": '<testsuite><testcase name="ok"/><testcase name="skip"><skipped/></testcase></testsuite>'})
    assert app_client.get(BASE + "/evidence/" + ci["id"], headers=other_headers).status_code == 404
    assert len(ci["sha256"]) == 64 and ci["sensitiveHints"] == []
    payload = get("/evidence/" + ci["id"] + "/junit")
    # 跳过用例不再被静默丢弃（Q-07）
    assert [(row["id"], row["outcome"]) for row in payload["executions"]] == [("1: ok", "passed"), ("2: skip", "skipped")]
    skipped_report = post("/runs", {"skill": "quality-report-generation", "input": payload, "evidenceIds": [ci["id"]]})
    metrics = skipped_report["result"]["artifacts"][0]["content"]
    assert (metrics["pass_rate"], metrics["executed_pass_rate"],
            metrics["execution_rate"], metrics["skip_rate"]) == (50, 100, 50, 50)
    assert skipped_report["result"]["status"] == "review"
    assert skipped_report["evidenceRefs"] == [{"id": ci["id"], "sha256": ci["sha256"],
                                               "title": "单元测试报告", "kind": "execution"}]
    assert skipped_report["skillSnapshot"]["sha256"] == CATALOG_DIGESTS["quality-report-generation"]
    assert app_client.get(BASE + "/runs/" + skipped_report["id"], headers=other_headers).status_code == 404
    invalid_link = app_client.post(BASE + "/runs", headers=other_headers, json={
        "skill": "quality-report-generation", "input": payload, "evidenceIds": [ci["id"]],
    })
    assert invalid_link.status_code == 404
    tasks = checked(app_client.get("/api/v1/tasks", headers=admin_headers))
    assert next(item for item in tasks if item["id"] == skipped_report["id"])["type"] == "质量 Skill"

    clean = post("/evidence", {"kind": "execution", "title": "回归报告",
        "body": '<testsuite><testcase name="a"/><testcase name="b"/></testsuite>'})
    report = post("/runs", {"skill": "quality-report-generation", "input": get("/evidence/" + clean["id"] + "/junit"),
                            "evidenceIds": [clean["id"]]})
    assert get("/runs/" + report["id"])["createdById"]
    assert app_client.get(BASE + "/runs/" + report["id"], headers=other_headers).status_code == 404

    risk = post("/runs", {"skill": "defect-risk-analysis", "input": {"defects": []}})
    gate = {"skill": "release-readiness-check", "input": {"minimum_pass_rate": 95},
            "upstreamIds": [report["id"], risk["id"]]}
    assert post("/runs", gate)["result"]["status"] == "block"
    for item in (report, risk):
        path = "/runs/" + item["id"] + "/review"
        decision = {"decision": "approved", "note": "核对提交证据"}
        reviewed = post(path, decision)
        assert reviewed["reviewerId"] == report["createdById"]
        assert reviewed["reviewMode"] == "admin-self-override"
        assert app_client.post(BASE + path, json=decision, headers=admin_headers).status_code == 409
    final = post("/runs", gate)
    assert final["result"]["status"] == "block"
    assert any(f["rule"] == "unverified-source" for f in final["result"]["findings"])
    assert final["review"] == "pending"
    approvals = final["result"]["artifacts"][0]["content"]["approvals"]
    assert [(row["skill"], row["reviewMode"]) for row in approvals] == [
        ("quality-report-generation", "admin-self-override"), ("defect-risk-analysis", "admin-self-override")]


def test_quality_role_boundaries(app_client, admin_headers):
    from app.auth import create_access_token
    from app.db import SessionLocal
    from app.models import ProjectMember, User
    from uuid import uuid4

    pid = admin_headers["X-Project-Id"]
    tokens = {}
    with SessionLocal() as db:
        for role in ("只读", "评审者"):
            key = uuid4().hex
            user = User(id=key, email=key + "@example.invalid", name=role, role=role)
            db.add(user)
            db.flush()
            db.add(ProjectMember(id="PM-" + key, project_id=pid, user_id=key, role=role))
            tokens[role] = create_access_token(user)
        db.commit()

    test_run = app_client.post(BASE + "/runs", headers=admin_headers, json={
        "skill": "boundary-value-analysis", "input": {"minimum": 2, "maximum": 4},
    }).json()["data"]
    review = BASE + "/runs/" + test_run["id"] + "/review"
    for role, token in tokens.items():
        headers = {"Authorization": "Bearer " + token, "X-Project-Id": pid}
        assert app_client.get(BASE + "/workspace", headers=headers).status_code == 200
        assert app_client.post(BASE + "/evidence", headers=headers, json={
            "title": "不能导入", "body": "测试", "kind": "other"}).status_code == 403
        response = app_client.post(review, headers=headers, json={"decision": "approved", "note": "核对"})
        assert response.status_code == (200 if role == "评审者" else 403)


def test_quality_registry_visible_in_market(app_client, admin_headers):
    path = "/api/v1/skills"
    skills = app_client.get(path, params={"kind": "Skill"}, headers=admin_headers).json()["data"]
    builtin = [row for row in skills if row.get("source") == "quality"]
    assert {row["id"] for row in builtin} == ({*CATALOG} - {k for s in CATALOG.values() for k in s.get("members", [])})
    assert len(builtin) == 20
    assert all(row["name"] != "边界值分析" for row in skills)
    assert all(row["kind"] == "Skill" for row in skills)
    assert any(row.get("source") != "quality" for row in skills)
    mcp = app_client.get(path, params={"kind": "MCP"}, headers=admin_headers).json()["data"]
    assert all(row["kind"] == "MCP" and row.get("source") != "quality" for row in mcp)
    slug = "boundary-value-analysis"
    detail = app_client.get(path + "/" + slug, headers=admin_headers).json()["data"]
    assert detail["contract"]["input"] == CATALOG[slug]["schema"]
    assert detail["contract"]["examples"] == CATALOG[slug]["examples"]
    assert app_client.post(path + "/" + slug + "/use", headers=admin_headers).status_code == 200


@pytest.mark.parametrize("key,collection", [
    ("test-case-generation", "criteria"),
    ("negative-test-generation", "constraints"),
])
def test_case_artifact_preserves_reproduction_steps(key, collection):
    payload = CATALOG[key]["examples"][0]["input"]
    source = payload[collection][0]
    case = execute(key, payload)["artifacts"][0]["content"][0]
    assert case["source"] == source["id"]
    assert case["precondition"] == source["precondition"]
    assert case["steps"] == source["steps"]
    assert case["expected"] == source.get("expectation", source.get("expected_error"))
    assert case["review"] == "pending"


def test_combined_artifacts_preserve_sources_and_results():
    review = execute("requirements-review", {"text": "用户希望尽快完成操作"})
    checks = review["artifacts"][0]["content"]
    assert [row["skill"] for row in checks] == CATALOG["requirements-review"]["members"]
    assert next(row for row in checks if row["skill"] == "requirement-ambiguity")["findings"][0]["evidence"] == "尽快"
    cases = execute("case-suite-generation", CATALOG["case-suite-generation"]["examples"][1]["input"])
    rows = cases["artifacts"][0]["content"]
    assert [(row["id"], row["type"]) for row in rows] == [("TC-001", "正向"), ("TC-002", "负向")]
    assert all(row["steps"] and row["source"] and row["expected"] for row in rows)


def test_integrated_design_derives_traceable_cases():
    payload = CATALOG["case-suite-generation"]["examples"][0]["input"]
    result = execute("case-suite-generation", payload)
    cases, analyses = [artifact["content"] for artifact in result["artifacts"]]
    assert len(analyses) == 4 and len(cases) == 10
    assert len({c["id"] for c in cases}) == 10
    boundaries = [c for c in cases if c["method"] == "boundary-value-analysis"]
    assert [c["input"]["每页数量"] for c in boundaries] == [0, 1, 2, 4, 5, 6]
    assert [c["type"] for c in boundaries] == ["负向", "正向", "正向", "正向", "正向", "负向"]
    assert all(c["expected"] and c["source"] and c["steps"] for c in cases)
    invalid = {**payload, "interval": {**payload["interval"], "maximum": 0}}
    assert execute("case-suite-generation", invalid)["status"] == "block"


# ---- 2026-12-05 ChatGPT 评审整改 ----

def test_quality_report_distinguishes_planned_and_executed_rates():
    """Q-07：80 通过 / 10 失败 / 10 跳过 → 计划通过率 80%，已执行通过率 88.89%。"""
    outcomes = ["passed"] * 80 + ["failed"] * 10 + ["skipped"] * 10
    output = execute("quality-report-generation", {"executions": [
        {"id": f"E{i}", "outcome": outcome} for i, outcome in enumerate(outcomes, 1)]})
    metrics = output["artifacts"][0]["content"]
    assert (metrics["pass_rate"], metrics["executed_pass_rate"],
            metrics["execution_rate"], metrics["skip_rate"]) == (80.0, 88.89, 90.0, 10.0)
    assert metrics["counts"] == {"planned": 100, "executed": 90, "passed": 80, "failed": 10, "error": 0, "skipped": 10}
    assert output["status"] == "review"
    assert {f["rule"] for f in output["findings"]} == {"执行失败", "跳过用例"}


def test_quality_report_folds_long_finding_lists():
    executions = [{"id": f"E{i}", "outcome": "skipped"} for i in range(600)]
    output = execute("quality-report-generation", {"executions": executions})
    assert len(output["findings"]) == 51  # 50 条逐条 + 1 条汇总，不超出输出契约的 200 条上限
    assert output["artifacts"][0]["content"]["counts"]["skipped"] == 600


def _approved(skill, payload, **extra):
    return {"skill": skill, "review": "approved", "result": execute(skill, payload),
            "id": "QR-" + skill[:6], "version": CATALOG[skill]["version"], "reviewer": "评审者",
            "reviewMode": "independent", **extra}


def test_release_gate_requires_execution_coverage():
    """Q-08：被跳过的用例不能静默计入质量结论；放宽阈值必须显式配置。"""
    upstream = [
        _approved("quality-report-generation", {"executions": [
            {"id": "a", "outcome": "passed"}, {"id": "b", "outcome": "skipped"}]}),
        _approved("defect-risk-analysis", {"defects": []}),
    ]
    gate = execute("release-readiness-check", {"minimum_pass_rate": 95}, upstream)
    assert gate["status"] == "block"
    assert {"pass-rate", "execution-rate"} <= {f["rule"] for f in gate["findings"]}
    relaxed = execute("release-readiness-check", {"minimum_pass_rate": 50, "minimum_execution_rate": 50}, upstream)
    assert relaxed["status"] == "pass"
    evidence = relaxed["artifacts"][0]["content"]
    assert evidence["thresholds"] == {"minimum_pass_rate": 50, "minimum_execution_rate": 50}
    assert [row["reviewMode"] for row in evidence["approvals"]] == ["independent", "independent"]


def test_release_gate_rejects_blocked_or_unapproved_upstream():
    critical = _approved("defect-risk-analysis", {"defects": [
        {"id": "D1", "severity": "critical", "resolved": False}]})
    gate = execute("release-readiness-check", {"minimum_pass_rate": 95}, [
        _approved("quality-report-generation", {"executions": [{"id": "a", "outcome": "passed"}]}), critical])
    assert gate["status"] == "block"
    assert "上游报告自身状态为阻断" in {f["evidence"] for f in gate["findings"]}

    tampered = {**_approved("quality-report-generation", {"executions": []}), "review": "rejected"}
    gate = execute("release-readiness-check", {"minimum_pass_rate": 95}, [
        tampered, _approved("defect-risk-analysis", {"defects": []})])
    assert any(f["rule"] == "quality-report" for f in gate["findings"])
    with pytest.raises(ValidationError):  # 超出契约的阈值在 Schema 层被拒绝
        execute("release-readiness-check", {"minimum_pass_rate": 95, "minimum_execution_rate": 101}, [])


def test_junit_record_limit_is_configurable(monkeypatch):
    """Q-23：记录上限配置化，默认 1000。"""
    from app.quality import imports

    body = "<testsuite>" + "".join(f'<testcase name="t{i}"/>' for i in range(150)) + "</testsuite>"
    assert len(imports.junit_quality_input(body)["executions"]) == 150
    monkeypatch.setattr(imports, "MAX_EXECUTION_RECORDS", 100)
    with pytest.raises(ValueError, match="最多 100 条"):
        imports.junit_quality_input(body)
    errors = '<testsuite><testcase name="e"><error/></testcase><testcase name="f"><failure/></testcase></testsuite>'
    assert [row["outcome"] for row in imports.junit_quality_input(errors)["executions"]] == ["error", "failed"]


def test_rag_eval_handles_empty_relevant_gracefully():
    """Q-04：API 路径由 Schema 的 minItems 拦截；直调函数也不应除零。"""
    from app.quality import engine

    output = engine.rag_eval({"k": 3, "samples": [{"relevant": [], "retrieved": ["a"]}]})
    assert output["status"] == "review"
    assert output["artifacts"][0]["content"][0]["recall"] == 0.0
    assert "规则化" in output["summary"]


@pytest.mark.parametrize("key", ["api-test-generation", "playwright-script-generation"])
def test_generated_scripts_are_marked_draft(key):
    """Q-26：模板脚本默认是草稿，不能当作已验证的自动化用例。"""
    sample = next(item for item in CATALOG[key]["examples"] if item["expected_status"] == "pass")
    output = execute(key, sample["input"])
    manifest = output["artifacts"][-1]
    assert manifest["name"] == "script-manifest.json"
    assert manifest["content"]["status"] == "draft" and manifest["content"]["executable"] is False
    assert "草稿" in output["summary"]


def test_high_risk_run_cannot_be_self_reviewed_by_developer(app_client, admin_headers):
    """Q-11：执行人 ≠ 审批人；管理员自审留痕为 override。"""
    from uuid import uuid4

    from app.auth import create_access_token
    from app.db import SessionLocal
    from app.models import ProjectMember, User

    pid = admin_headers["X-Project-Id"]
    tokens = {}
    with SessionLocal() as db:
        for role in ("开发者", "评审者"):
            key = uuid4().hex
            user = User(id=key, email=key + "@example.invalid", name=role + "乙", role=role)
            db.add(user)
            db.flush()
            db.add(ProjectMember(id="PM-" + key, project_id=pid, user_id=key, role=role))
            tokens[role] = {"Authorization": "Bearer " + create_access_token(user), "X-Project-Id": pid}
        db.commit()
    dev, reviewer = tokens["开发者"], tokens["评审者"]
    run = app_client.post(BASE + "/runs", headers=dev, json={
        "skill": "quality-report-generation",
        "input": {"executions": [{"id": "a", "outcome": "passed"}]}}).json()["data"]
    path = BASE + "/runs/" + run["id"] + "/review"
    decision = {"decision": "approved", "note": "自审"}
    assert app_client.post(path, headers=dev, json=decision).status_code == 403
    low_risk = app_client.post(BASE + "/runs", headers=dev, json={
        "skill": "boundary-value-analysis", "input": {"minimum": 1, "maximum": 3}}).json()["data"]
    own = app_client.post(BASE + "/runs/" + low_risk["id"] + "/review", headers=dev, json=decision).json()["data"]
    assert own["reviewMode"] == "self-review"
    approved = app_client.post(path, headers=reviewer, json=decision)
    assert approved.status_code == 200
    assert approved.json()["data"]["reviewMode"] == "independent"
    assert approved.json()["data"]["executorId"] == run["createdById"]


def test_cross_project_access_is_denied_for_every_object(app_client, admin_headers):
    """Q-10：服务端按项目成员 + 对象归属校验，改 X-Project-Id 或猜 key 都拿不到。"""
    from uuid import uuid4

    from app.auth import create_access_token
    from app.db import SessionLocal
    from app.models import ProjectMember, User

    pid = admin_headers["X-Project-Id"]
    outsider = app_client.post(BASE + "/evidence", headers=admin_headers,
                               json={"kind": "other", "title": "A 项目证据", "body": "x"}).json()["data"]
    with SessionLocal() as db:
        key = uuid4().hex
        user = User(id=key, email=key + "@example.invalid", name="非成员", role="开发者")
        db.add(user)
        db.flush()
        projects = [p for p in app_client.get("/api/v1/projects", headers=admin_headers).json()["data"]
                    if p["id"] != pid]
        assert projects, "需要至少两个项目才能验证跨项目隔离"
        other = projects[0]["id"]
        db.add(ProjectMember(id="PM-" + key, project_id=other, user_id=key, role="开发者"))
        db.commit()
        token = create_access_token(user)
    headers = {"Authorization": f"Bearer {token}", "X-Project-Id": other}
    assert app_client.get(BASE + "/evidence/" + outsider["id"], headers=headers).status_code == 404
    assert app_client.post(BASE + "/runs", headers=headers, json={
        "skill": "quality-report-generation", "input": {"executions": []},
        "evidenceIds": [outsider["id"]]}).status_code == 404
    assert app_client.put(BASE + "/target", headers=headers, json={"appUrl": "https://x.example.invalid"}).status_code == 200
    stranger = {"Authorization": f"Bearer {token}", "X-Project-Id": pid}
    assert app_client.get(BASE + "/workspace", headers=stranger).status_code == 403
    assert app_client.post(BASE + "/evidence", headers=stranger,
                           json={"title": "x", "body": "y", "kind": "other"}).status_code == 403
    assert app_client.put(BASE + "/target", headers=stranger,
                          json={"appUrl": "https://x.example.invalid"}).status_code == 403
    guessed = app_client.post(BASE + "/runs/QR-" + uuid4().hex + "/review", headers=stranger,
                              json={"decision": "approved", "note": "x"})
    assert guessed.status_code == 403


def test_sensitive_evidence_is_flagged_without_echoing_secret(app_client, admin_headers):
    """Q-14：疑似密钥/连接串只报告类别，不回显内容。"""
    body = "DATABASE_URL=postgres://app:SuperSecret123@10.0.0.5:5432/db\nOPENAI=sk-" + "a1B2" * 12
    item = app_client.post(BASE + "/evidence", headers=admin_headers, json={
        "kind": "other", "title": "部署笔记", "body": body}).json()["data"]
    assert set(item["sensitiveHints"]) == {"模型服务密钥", "数据库连接串"}
    assert set(item) >= {"sha256", "bodyLength"}
    listed = app_client.get(BASE + "/workspace", headers=admin_headers).json()["data"]["evidence"]
    assert next(row for row in listed if row["id"] == item["id"])["sensitiveHints"] == item["sensitiveHints"]


def test_quality_target_rejects_metadata_address(app_client, admin_headers):
    """Q-13：被测应用地址不得指向云元数据/链路本地地址。"""
    response = app_client.put(BASE + "/target", headers=admin_headers,
                              json={"appUrl": "http://169.254.169.254/latest/meta-data"})
    assert response.status_code == 400
    assert app_client.put(BASE + "/target", headers=admin_headers,
                          json={"appUrl": "http://127.0.0.1:5173"}).status_code == 200
