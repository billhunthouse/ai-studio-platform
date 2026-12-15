"""Fixed-version generation gates; synthetic DB contracts, not business acceptance."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app import trusted_case_generation as trusted
from app.db import SessionLocal
from app.models import Document, Project, Requirement
from app.requirement_recovery_models import CandidateRequirement, RequirementSnapshot, RequirementVersion
from app.routers import testing
from app.schemas import AgentCaseGenerateRequest, GenerateCasesRequest


def _claim(path, value, claim_id=None):
    return {"claimId": claim_id or f"claim-{path}", "fieldPath": path, "value": value,
            "sourceKind": "HUMAN_ASSERTED", "confidence": 1.0, "evidenceRefs": [f"ev-{path}"]}


def _claims():
    return [_claim("behavior", "查询已批准的订单状态"),
            _claim("trigger", {"precondition": "已登录", "action": ["打开订单列表", "查询指定订单"]}),
            _claim("expected", "显示已批准的订单状态")]


@pytest.fixture
def published():
    key = uuid4().hex
    scope = SimpleNamespace(pid=f"P-TG-{key}", other_pid=f"P-TO-{key}",
                            rid=f"R-TG-{key}", child_id=f"R-TC-{key}")
    snapshot_id, candidate_id = f"S-TG-{key}", f"C-TG-{key}"
    with SessionLocal.begin() as db:
        db.add_all([Project(id=scope.pid, name="可信生成契约测试"),
                    Project(id=scope.other_pid, name="另一项目契约测试")])
        db.flush()
        db.add(Requirement(id=scope.rid, project_id=scope.pid, title="合成主需求", kind="main"))
        db.flush()
        db.add(Requirement(id=scope.child_id, project_id=scope.pid, parent_id=scope.rid,
                           title="合成子需求", kind="sub"))
        db.add(RequirementSnapshot(id=snapshot_id, project_id=scope.pid))
        db.flush()
        db.add(CandidateRequirement(id=candidate_id, project_id=scope.pid, snapshot_id=snapshot_id,
                                    stable_key="synthetic-contract", title="合成候选"))
    version_number = 0

    def publish(claims=None, requirement_id=scope.rid):
        nonlocal version_number
        version_number += 1
        version_id = f"V-{uuid4().hex}"
        with SessionLocal.begin() as db:
            db.add(RequirementVersion(id=version_id, project_id=scope.pid, candidate_id=candidate_id,
                                      requirement_id=requirement_id, version=version_number,
                                      document={"claims": {}}, approved_claims=_claims() if claims is None else claims))
        return version_id

    scope.publish = publish
    yield scope
    with SessionLocal.begin() as db:
        db.execute(delete(Document).where(Document.data["projectId"].astext.in_([scope.pid, scope.other_pid])))
        db.execute(delete(RequirementVersion).where(RequirementVersion.project_id == scope.pid))
        db.execute(delete(CandidateRequirement).where(CandidateRequirement.project_id == scope.pid))
        db.execute(delete(RequirementSnapshot).where(RequirementSnapshot.project_id == scope.pid))
        db.execute(delete(Project).where(Project.id.in_([scope.pid, scope.other_pid])))


def _generate(scope, version_id, **kwargs):
    with SessionLocal() as db:
        return trusted.generate_from_version(db, scope.pid, version_id, "tester", "GEN-test", **kwargs)


def _persist(scope, drafts):
    with SessionLocal() as db:
        return trusted.persist_drafts(db, scope.pid, drafts)


def _stored(scope):
    with SessionLocal() as db:
        return db.scalars(select(Document.data).where(
            Document.collection == "testCases", Document.data["projectId"].astext == scope.pid
        )).all()


def test_unique_triad_preserves_exact_sources_and_separates_condition_from_steps(published):
    claims = _claims() + [_claim("rule", "不得充当行为"), _claim("unexpected", "不得充当预期")]
    version_id = published.publish(claims)
    result = _generate(published, version_id)
    assert result["missingInputs"] == []
    assert len(result["drafts"]) == 1
    draft = result["drafts"][0]
    assert draft["steps"] == ["打开订单列表", "查询指定订单"]
    assert draft["precondition"] == "已登录"
    assert draft["expected"] == claims[2]["value"]
    assert draft["sourceClaimRefs"] == [c["claimId"] for c in claims[:3]]
    assert set(draft["sourceEvidenceRefs"]) == {"ev-behavior", "ev-trigger", "ev-expected"}
    assert draft["sourceRequirementId"] == published.rid
    assert draft["sourceRequirementVersionId"] == version_id
    assert draft["sourceTestPoint"]["trigger"] == claims[1]["value"]
    assert draft["status"] == "草稿"
    assert _generate(published, version_id)["drafts"][0]["id"] == draft["id"]
    assert not _stored(published), "Generation alone must not write drafts"


@pytest.mark.parametrize("claims,missing", [
    ([_claim("title", "扫描标题"), _claim("interfaces", [{"path": "/orders"}]),
      _claim("actor", "用户"), _claim("overview.businessValue", None), _claim("nfr", None)], "behavior"),
    (_claims()[1:], "behavior"),
    ([_claim("behavior", "业务"), _claim("precondition", "已登录"), _claim("expected", "预期")], "trigger"),
    ([_claim("behavior", "业务"), _claim("trigger", "已登录"), _claim("expected", "预期")], "trigger:explicitAction"),
    ([_claim("behavior", "业务"), _claim("trigger", {"precondition": "已登录"}),
      _claim("expected", "预期")], "trigger:explicitAction"),
    (_claims() + [_claim("behavior", "另一行为", "claim-second-behavior")], "behavior:ambiguous"),
    (_claims() + [_claim("action", "另一操作")], "trigger:ambiguous"),
    (_claims() + [_claim("expected", "另一预期", "claim-second-expected")], "expected:ambiguous"),
    ([_claim("business.behavior", "不得猜分组"), *_claims()[1:]], "behavior"),
    ([_claim("rule", "不得兼任行为"), *_claims()[1:]], "behavior"),
    ([_claim("behavior", "业务", "same-claim"), _claims()[1],
      _claim("expected", "预期", "same-claim")], "claimIds:ambiguous"),
    ([_claims()[0], _claim("trigger", {"action": []}), _claims()[2]], "trigger:explicitAction"),
    ([_claims()[0], _claims()[1], _claim("expected", {"unknown": "不自动转换"})], "expected:text"),
])
def test_missing_or_ambiguous_triad_writes_nothing(published, claims, missing):
    result = _generate(published, published.publish(claims))
    assert missing in result["missingInputs"]
    assert result["drafts"] == result["eligibleTestPoints"] == []
    assert result["skipped"]
    assert _persist(published, result["drafts"]) == {"created": [], "reused": [], "drafts": []}
    assert not _stored(published)


def test_scanner_version_dispatch_reports_all_semantic_gaps_without_old_chain(published, monkeypatch):
    monkeypatch.setattr(testing, "_generate_cases_impl", _forbidden)
    claims = [_claim("title", "扫描标题"), _claim("interfaces", [{"path": "/orders"}]),
              _claim("actor", "用户"), _claim("overview.businessValue", None), _claim("nfr", None)]
    body = GenerateCasesRequest(requirementVersionId=published.publish(claims), requirementId=published.rid)
    with SessionLocal() as db:
        result = testing._dispatch_case_generation(body, published.pid, "tester", db)
    assert set(result["missingInputs"]) == {"behavior", "trigger", "expected"}
    assert result["created"] == result["reused"] == result["drafts"] == []
    assert not _stored(published)


def test_exact_action_claim_is_explicit_trigger(published):
    claims = [_claims()[0], _claim("action", "查询订单"), _claims()[2]]
    result = _generate(published, published.publish(claims))
    assert result["drafts"][0]["steps"] == ["查询订单"]
    assert result["drafts"][0]["precondition"] == ""


def test_version_and_requirement_project_binding_cannot_be_overridden(published):
    version_id = published.publish()
    with pytest.raises(ValueError, match="does not match"):
        _generate(published, version_id, requirement_id=published.child_id)
    with SessionLocal() as db, pytest.raises(LookupError):
        trusted.generate_from_version(db, published.other_pid, version_id, "tester", "G")
    assert "sourceRequirementId" in _generate(published, published.publish(requirement_id=None))["missingInputs"]
    foreign_rid = f"R-OF-{uuid4().hex}"
    with SessionLocal.begin() as db:
        db.add(Requirement(id=foreign_rid, project_id=published.other_pid, title="他项目需求"))
    foreign_binding = published.publish(requirement_id=foreign_rid)
    with pytest.raises(LookupError, match="source requirement"):
        _generate(published, foreign_binding)
    assert not _stored(published)


def test_serial_reuse_preserves_human_edits_review_and_unrelated_case(published):
    version_id = published.publish()
    drafts = _generate(published, version_id)["drafts"]
    first = _persist(published, drafts)
    case_id = first["created"][0]
    ordinary_id = f"TC-ordinary-{uuid4().hex}"
    ordinary = {"id": ordinary_id, "projectId": published.pid, "title": drafts[0]["title"],
                "module": drafts[0]["module"], "status": "待评审"}
    with SessionLocal.begin() as db:
        row = db.get(Document, ("testCases", case_id))
        row.data = {**row.data, "expected": "人工修改后的预期", "status": "待评审"}
        db.add(Document(collection="testCases", doc_id=ordinary_id, data=ordinary))
    repeated = _persist(published, _generate(published, version_id)["drafts"])
    assert repeated["created"] == [] and repeated["reused"] == [case_id]
    assert repeated["drafts"][0]["expected"] == "人工修改后的预期"
    assert repeated["drafts"][0]["status"] == "待评审"
    assert next(case for case in _stored(published) if case["id"] == ordinary_id) == ordinary


def test_concurrent_generation_inserts_once(published):
    version_id = published.publish()
    barrier = Barrier(2)

    def generate_and_save(index):
        with SessionLocal() as db:
            result = trusted.generate_from_version(db, published.pid, version_id, "tester", f"GEN-{index}")
            barrier.wait(timeout=10)
            return trusted.persist_drafts(db, published.pid, result["drafts"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(generate_and_save, (1, 2)))
    assert sum(len(result["created"]) for result in results) == 1
    assert sum(len(result["reused"]) for result in results) == 1
    assert results[0]["drafts"] == results[1]["drafts"]
    assert len(_stored(published)) == 1


@pytest.mark.parametrize("collision", ["projectId", "sourceRequirementVersionId", "sourceClaimRefs"])
def test_source_collision_is_rejected_without_overwrite(published, collision):
    draft = _generate(published, published.publish())["drafts"][0]
    foreign = deepcopy(draft)
    foreign[collision] = ["another-claim"] if collision == "sourceClaimRefs" else (
        published.other_pid if collision == "projectId" else "another-version")
    with SessionLocal.begin() as db:
        db.add(Document(collection="testCases", doc_id=draft["id"], data=foreign))
    with pytest.raises(ValueError, match="conflicting"):
        _persist(published, [draft])
    with SessionLocal() as db:
        assert db.get(Document, ("testCases", draft["id"])).data == foreign


def test_stable_identity_depends_on_project_and_version(published):
    one = _generate(published, published.publish())["drafts"][0]
    two = _generate(published, published.publish())["drafts"][0]
    assert one["sourceTestPointId"] == two["sourceTestPointId"]
    assert one["id"] != two["id"]
    assert trusted._case_id(published.other_pid, one["sourceRequirementVersionId"], one["sourceTestPointId"]) != one["id"]


def _forbidden(*args, **kwargs):
    raise AssertionError("Version input must not call the ordinary/model chain")


def test_initial_generation_and_retry_share_version_dispatch(published, monkeypatch):
    monkeypatch.setattr(testing, "_generate_cases_impl", _forbidden)
    payloads, descriptions = [], []

    def record(pid, name, type_, owner, fn, **kwargs):
        payloads.append(kwargs["payload"])
        result = fn({})
        descriptions.append(kwargs["describe"](result))
        return result

    def record_with_task(*args, **kwargs):
        result = record(*args, **kwargs)
        return result, {"id": "T-retry", "status": "已完成"}

    monkeypatch.setattr(testing.task_service, "record", record)
    monkeypatch.setattr(testing.task_service, "record_with_task", record_with_task)
    body = GenerateCasesRequest(requirementVersionId=published.publish(), requirementId=published.rid)
    with SessionLocal() as db:
        first = testing.generate_cases(body, published.pid, SimpleNamespace(name="tester"), db)["data"]
    task = testing._rerun_generate_cases(published.pid, body.model_dump(), "tester", {})
    assert task["id"] == "T-retry"
    assert payloads == [body.model_dump(), body.model_dump()]
    assert len(first["created"]) == 1 and len(_stored(published)) == 1
    assert "新增 0 条草稿，复用 1 条" in descriptions[1]


@pytest.mark.parametrize("version_id", ["missing-version", ""])
def test_invalid_version_never_falls_back(published, monkeypatch, version_id):
    monkeypatch.setattr(testing, "_generate_cases_impl", _forbidden)
    with SessionLocal() as db, pytest.raises(HTTPException) as error:
        testing._dispatch_case_generation(GenerateCasesRequest(requirementVersionId=version_id),
                                          published.pid, "tester", db)
    assert error.value.status_code == 404
    assert not _stored(published)


@pytest.mark.parametrize("entry", ["generate", "preview", "retry"])
@pytest.mark.parametrize("version_id", ["published-version", ""])
def test_agent_entries_reject_version_before_ordinary_work(monkeypatch, entry, version_id):
    monkeypatch.setattr(testing, "_load_skill_context", _forbidden)
    monkeypatch.setattr(testing.task_service, "record", _forbidden)
    monkeypatch.setattr(testing.task_service, "record_with_task", _forbidden)
    body = AgentCaseGenerateRequest(requirementId="R", requirementVersionId=version_id)
    with pytest.raises(HTTPException) as error:
        if entry == "generate":
            testing.agent_generate_cases(body, "P", SimpleNamespace(name="tester"))
        elif entry == "preview":
            testing.agent_preview_cases(body, "P")
        else:
            testing._rerun_agent_generate("P", body.model_dump(), "tester", {})
    assert error.value.status_code == 400


def test_list_includes_version_source_and_preserves_existing_associations(published):
    draft = _generate(published, published.publish(requirement_id=published.child_id))["drafts"][0]
    _persist(published, [draft])
    with SessionLocal.begin() as db:
        for suffix, fields in [("direct", {"requirementId": published.child_id}),
                               ("related", {"relatedRequirementIds": [published.child_id]}),
                               ("archived", {"sourceRequirementId": published.child_id, "archived": True}),
                               ("foreign", {"sourceRequirementId": published.child_id, "projectId": published.other_pid})]:
            case_id = f"TC-{suffix}-{uuid4().hex}"
            data = {"id": case_id, "projectId": published.pid, "title": suffix, **fields}
            db.add(Document(collection="testCases", doc_id=case_id, data=data))
    with SessionLocal() as db:
        child = testing.list_testcases(published.child_id, None, False, "current", published.pid, db)["data"]
        parent = testing.list_testcases(published.rid, None, False, "descendants", published.pid, db)["data"]
    assert {item["id"] for item in child} == {item["id"] for item in parent}
    assert len(child) == 3 and draft["id"] in {item["id"] for item in child}
    assert next(item for item in child if item["id"] == draft["id"])["sourceClaimRefs"] == draft["sourceClaimRefs"]


def test_published_version_to_case_to_frozen_script_contract(published, app_client):
    """Explicit synthetic DB review only, not approval of an existing business case."""
    import ast
    from app.automation import assets, preparation, service
    from app.automation.contracts import Asset
    from app.runtime.service import digest

    claims = [_claim('behavior', '查询订单页面'), _claim('action', '打开订单页面'), _claim('expected', '/orders')]
    version_id = published.publish(claims)
    generated = _generate(published, version_id)
    draft = _persist(published, generated['drafts'])['drafts'][0]
    with SessionLocal.begin() as db:
        blocked = preparation.preview(db, published.pid, draft['id'], '', [], {})
        assert blocked['status'] == 'NEEDS_REVIEW'
        assert any(g['code'] == 'CASE_REVIEW_REQUIRED' for g in blocked['gaps'])
        row = db.get(Document, ('testCases', draft['id']))
        row.data = {**row.data, 'status': 'approved'}
        db.flush()
        reviewed = deepcopy(row.data)
        source = {'repository': '/synthetic-source', 'commit': 'a' * 40, 'file': 'orders.ts',
                  'symbol': 'orders', 'sha256': digest(b'synthetic order source')}
        asset = Asset(asset_id='page.orders', asset_name='Orders', asset_type='page', project_id=published.pid,
            business_domain='orders', source=source, dependencies=['orders.ts'], asset_version='0' * 64,
            operations=[{'name': 'open', 'action': 'navigate', 'path': '/orders'}]).model_dump()
        sources = [{'file': 'orders.ts', 'sha256': source['sha256']}]
        asset['asset_version'] = assets.versions([asset], sources)['page.orders']
        package = assets.save_package(db, published.pid, {'projectId': published.pid,
            'repository': source['repository'], 'commit': source['commit'], 'sources': sources, 'assets': [asset]})
        oracle = service.approve_oracle(db, published.pid, 'synthetic-reviewer', {'id': 'expected-route',
            'project_id': published.pid, 'source_type': 'approved_case', 'source_id': draft['id'],
            'source_version': reviewed['version'], 'source_hash': digest(reviewed),
            'approved_by': 'synthetic-reviewer', 'basis': 'Explicit synthetic test contract', 'expected': '/orders'})
        intent = {'steps': [{'id': 'open', 'asset_id': 'page.orders', 'operation': 'open'}],
            'assertions': [{'id': 'route', 'kind': 'ui_url', 'operator': 'contains', 'oracle_id': 'expected-route'}],
            'coverage': {'steps': {'0': ['open']}, 'expected': {'0': ['route']}}}
        preview = preparation.preview(db, published.pid, draft['id'], package['id'], [oracle['id']], {}, intent=intent)
        assert preview['status'] == 'READY', preview
        frozen = service.prepare(db, published.pid, draft['id'], package['id'], [oracle['id']], {}, intent=intent)
        script = service.prepared_script(db, published.pid, frozen['id'])
        assert script['sha256'] == preview['scriptHash']
        assert frozen['caseSnapshot']['sourceRequirementVersionId'] == version_id
        assert frozen['caseSnapshot']['sourceClaimRefs'] == [c['claimId'] for c in claims]
        assert frozen['caseSnapshot']['sourceTestPoint'] == generated['drafts'][0]['sourceTestPoint']
        assert frozen['ir']['case_hash'] == digest(reviewed)
        assert frozen['usage']['calls'] == 0
        assert len(ast.parse(script['source']).body) == 3
        assert db.get(Document, ('testCases', draft['id'])).data == reviewed
