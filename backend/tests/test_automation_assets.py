from copy import deepcopy
from pathlib import Path
import subprocess
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.automation import scanner
from app.automation.assets import (PACKAGES, VERSIONS, content, get_package, save_package,
                                   validate_package, verify_package, versions)
from app.automation.contracts import Asset
from app.automation.scanner import scan_project
from app.db import SessionLocal
from app.models import Document, Project
from app.runtime.models import Artifact, Run, Task
from app.runtime.service import digest


def package_fixture(pid="assets-test"):
    source = {"repository": "/frozen", "commit": "a" * 40, "file": "page.vue", "symbol": "page", "sha256": digest(b"page")}
    assets = [Asset(asset_id="page.orders", asset_name="Orders", asset_type="page", project_id=pid,
        business_domain="orders", source=source, dependencies=["page.vue"],
        operations=[{"name": "open", "action": "navigate", "path": "/orders"}], asset_version="0" * 64).model_dump()]
    result = {"projectId": pid, "repository": "/frozen", "commit": "a" * 40,
              "sources": [{"file": "page.vue", "sha256": source["sha256"]}], "assets": assets}
    assets[0]["asset_version"] = versions(assets, result["sources"])["page.orders"]
    return result


def test_versions_ignore_verification_and_unrelated_commit():
    original = package_fixture()
    modified = deepcopy(original)
    modified["assets"][0].update(verification_status="VERIFIED", last_verified_at="later", verification={"runId": "r"})
    modified["assets"][0]["source"]["commit"] = "b" * 40
    assert content(original["assets"][0]) == content(modified["assets"][0])
    assert versions(original["assets"], original["sources"]) == versions(modified["assets"], modified["sources"])


def test_dependency_hashes_propagate_and_cycles_reject():
    package = package_fixture()
    child = deepcopy(package["assets"][0])
    child.update(asset_id="business.orders", asset_type="business", dependencies=["page.orders"])
    package["assets"].append(child)
    before = versions(package["assets"], package["sources"])
    package["assets"][0]["operations"][0]["path"] = "/changed"
    after = versions(package["assets"], package["sources"])
    assert all(before[key] != after[key] for key in before)
    package["assets"][0]["dependencies"].append("business.orders")
    with pytest.raises(ValueError, match="cyclic"):
        versions(package["assets"], package["sources"])


def test_project_and_forged_hash_rejected():
    package = package_fixture()
    with pytest.raises(ValueError, match="project"):
        validate_package(package, "other")
    package["assets"][0]["operations"][0]["path"] = "/changed"
    with pytest.raises(ValueError, match="version"):
        validate_package(package, package["projectId"])


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def source_repo(tmp_path):
    # Deliberately nonstandard filenames prove that routes/imports/AST drive discovery.
    repo = tmp_path / "source"
    repo.mkdir()
    git(repo, "init", "-q")
    files = {
        "routing.ts": "const routes = { routes: [{path:'/orders',name:'orders',component:()=>import('@/views/Alpha.vue')},"
                      "{path:'/orders/:id',name:'detail',component:()=>import('@/views/Beta.vue')}] };",
        "api/read.ts": "import {http} from '../transport'; export function query(params?: {status?:string;page?:number;size?:number})"
                       "{ return http({url:'/api/orders',method:'GET',params}) } "
                       "export function detail(id:string){return http({url:`/api/orders/${id}`,method:'GET'})}",
        "transport.ts": "export const http = () => {};",
        "views/Alpha.vue": '<script setup lang="ts">import {query} from "@/api/read"; '
                           'const STATUS_TABS=[{name:"",title:"全部"},{name:"COMPLETED",title:"已完成"}] as const;</script>'
                           '<template><van-tab v-for="t in STATUS_TABS" :title="t.title" />'
                           '<RouterLink class="order-card" :to="`/orders/${o.id}`">详情</RouterLink></template>',
        "views/Beta.vue": '<script setup lang="ts">import {detail} from "@/api/read";</script><template>detail</template>',
    }
    for name, text in files.items():
        file = repo / "shang-mall/src" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    git(repo, "add", "--", "shang-mall")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    return repo


def test_frozen_scan_ast_and_unchanged_reuse(source_repo):
    first = scan_project("source-test", source_repo)
    index = {a["asset_id"]: a for a in first["assets"]}
    assert {"api.orders", "page.orders", "page.order_detail", "business.orders"} == index.keys()
    assert index["page.orders"]["source"]["file"].endswith("Alpha.vue")
    assert "filter_completed" in {op["name"] for op in index["page.orders"]["operations"]}
    (source_repo / "shang-mall/src/views/Alpha.vue").write_text("uncommitted corruption")
    second = scan_project("source-test", source_repo, previous=first)
    assert second["assets"] == first["assets"]
    assert second["usage"]["calls"] == 0
    assert second["changes"]["unchanged"] == sorted(index)


def test_incremental_only_affected_versions_and_removed_assets(source_repo):
    first = scan_project("source-test", source_repo)
    page = source_repo / "shang-mall/src/views/Alpha.vue"
    page.write_text(page.read_text().replace("已完成", "完成订单"))
    git(source_repo, "add", "--", "shang-mall/src/views/Alpha.vue")
    git(source_repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "locator")
    second = scan_project("source-test", source_repo, previous=first)
    assert second["changes"]["modified"] == ["business.orders", "page.orders"]
    assert second["changes"]["unchanged"] == ["api.orders", "page.order_detail"]
    git(source_repo, "rm", "--", "shang-mall/src/views/Alpha.vue")
    git(source_repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "remove")
    third = scan_project("source-test", source_repo, previous=second)
    assert third["changes"]["removed"] == ["business.orders", "page.orders"]


def _commit_all(repo, message):
    git(repo, "add", "--", "shang-mall")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", message)


def test_incremental_reads_and_parses_only_changed_file(source_repo, monkeypatch):
    first = scan_project("source-test", source_repo)
    reads, parses = [], []
    real_read, real_parse = scanner._read_blob, scanner._parse

    def read_spy(repo, oid):
        reads.append(oid)
        return real_read(repo, oid)

    def parse_spy(texts):
        parses.extend(texts)
        return real_parse(texts)

    monkeypatch.setattr(scanner, "_read_blob", read_spy)
    monkeypatch.setattr(scanner, "_parse", parse_spy)
    page = source_repo / "shang-mall/src/views/Alpha.vue"
    page.write_text(page.read_text().replace("已完成", "完成订单"))
    _commit_all(source_repo, "locator")
    second = scan_project("source-test", source_repo, previous=first)
    assert second["usage"]["filesRead"] == second["usage"]["filesParsed"] == 1
    assert second["usage"]["cacheHits"] == 4
    assert parses == ["shang-mall/src/views/Alpha.vue"]
    assert reads == [git(source_repo, "rev-parse", "HEAD:shang-mall/src/views/Alpha.vue")]
    assert second["usage"]["calls"] == 0
    assert second["changes"]["modified"] == ["business.orders", "page.orders"]
    assert second["changes"]["unchanged"] == ["api.orders", "page.order_detail"]


def test_unrelated_file_change_does_not_change_asset_versions(source_repo):
    first = scan_project("source-test", source_repo)
    unrelated = source_repo / "shang-mall/src/unrelated.ts"
    unrelated.write_text("export const unrelated = true;")
    _commit_all(source_repo, "unrelated")
    second = scan_project("source-test", source_repo, previous=first)
    assert second["usage"]["filesRead"] == second["usage"]["filesParsed"] == 1
    assert second["usage"]["cacheHits"] == 5
    assert second["changes"]["modified"] == []
    assert second["changes"]["removed"] == []
    assert second["changes"]["added"] == []
    assert {asset["asset_id"]: asset["asset_version"] for asset in first["assets"]} == {
        asset["asset_id"]: asset["asset_version"] for asset in second["assets"]}
    unrelated.write_text("export const unrelated = false;")
    _commit_all(source_repo, "modify unrelated")
    third = scan_project("source-test", source_repo, previous=second)
    assert third["usage"]["filesRead"] == third["usage"]["filesParsed"] == 1
    assert third["usage"]["cacheHits"] == 5
    assert third["changes"]["modified"] == []
    assert third["changes"]["unchanged"] == second["changes"]["unchanged"]


def test_incremental_removal_invalidates_dependent_asset_versions(source_repo):
    first = scan_project("source-test", source_repo)
    git(source_repo, "rm", "--", "shang-mall/src/transport.ts")
    _commit_all(source_repo, "remove dependency")
    second = scan_project("source-test", source_repo, previous=first)
    assert second["usage"]["filesRead"] == second["usage"]["filesParsed"] == 0
    assert second["usage"]["cacheHits"] == 4
    assert "api.orders" not in {asset["asset_id"] for asset in second["assets"]}
    assert "api.orders" in second["changes"]["removed"]
    assert "page.orders" in second["changes"]["removed"]
    assert "business.orders" in second["changes"]["removed"]
    assert "shang-mall/src/transport.ts" not in second["parseCache"]["files"]
    # Further commits must not resurrect dangling-import assets once the deleted path
    # is no longer in the immediately previous source manifest.
    (source_repo / "shang-mall/src/unrelated.ts").write_text("export const unrelated = 1")
    _commit_all(source_repo, "after removal")
    third = scan_project("source-test", source_repo, previous=second)
    assert third["assets"] == []
    assert third["usage"]["filesParsed"] == 1
    assert scan_project("source-test", source_repo)["assets"] == []


def test_legacy_or_old_commit_cache_cannot_fake_incremental_reuse(source_repo):
    first = scan_project("source-test", source_repo)
    page = source_repo / "shang-mall/src/views/Alpha.vue"
    page.write_text(page.read_text().replace("已完成", "完成订单"))
    _commit_all(source_repo, "advance")
    malformed = deepcopy(first)
    malformed.pop("parseCache")
    legacy_rescan = scan_project("source-test", source_repo, previous=malformed)
    assert legacy_rescan["usage"]["filesRead"] == legacy_rescan["usage"]["filesParsed"] == 5
    assert legacy_rescan["usage"]["cacheHits"] == 0
    old_ref = git(source_repo, "rev-parse", "HEAD~1")
    old_commit_rescan = scan_project("source-test", source_repo, ref=old_ref, previous=legacy_rescan)
    assert old_commit_rescan["commit"] == first["commit"]
    assert old_commit_rescan["usage"]["filesRead"] == old_commit_rescan["usage"]["filesParsed"] == 5
    assert old_commit_rescan["usage"]["cacheHits"] == 0


def test_parser_version_change_invalidates_parse_cache(source_repo, monkeypatch):
    first = scan_project("source-test", source_repo)
    monkeypatch.setattr(scanner, "PARSER_IMPLEMENTATION_VERSION", "changed-parser-implementation")
    second = scan_project("source-test", source_repo, previous=first)
    assert first["parseCache"]["parserVersion"] != second["parseCache"]["parserVersion"]
    assert second["usage"]["filesRead"] == second["usage"]["filesParsed"] == 5
    assert second["usage"]["cacheHits"] == 0


def test_hot_cache_does_not_read_or_parse_source(source_repo, monkeypatch):
    first = scan_project("source-test", source_repo)
    assert first["usage"]["filesRead"] == first["usage"]["filesParsed"] == 5

    def unexpected(*args, **kwargs):
        pytest.fail("unchanged frozen files must not be read or parsed")

    monkeypatch.setattr(scanner, "_read_blob", unexpected)
    monkeypatch.setattr(scanner, "_parse", unexpected)
    second = scan_project("source-test", source_repo, previous=first)
    assert second["usage"]["filesRead"] == second["usage"]["filesParsed"] == 0
    assert second["usage"]["cacheHits"] == 5
    assert second["parseCache"] == first["parseCache"]


def test_old_commit_cache_cannot_be_relabelled_as_current(source_repo):
    first = scan_project("source-test", source_repo)
    page = source_repo / "shang-mall/src/views/Alpha.vue"
    page.write_text(page.read_text().replace("已完成", "完成订单"))
    _commit_all(source_repo, "new locator")
    stale = deepcopy(first)
    stale["commit"] = git(source_repo, "rev-parse", "HEAD")
    stale["parseCache"]["commit"] = stale["commit"]
    # Even relabelling both envelopes cannot make stale blob identities match Git.
    current = scan_project("source-test", source_repo, previous=stale)
    assert current["usage"]["cacheHits"] == 0
    assert current["usage"]["filesParsed"] == 5
    assert current["changes"]["modified"] == ["business.orders", "page.orders"]


def test_previous_parse_cache_cross_project_is_rejected(source_repo):
    first = scan_project("source-test", source_repo)
    with pytest.raises(ValueError, match="project"):
        scan_project("other-project", source_repo, previous=first)


def test_persistence_immutable_project_scope_and_stale():
    pid = "asset-" + uuid4().hex[:12]
    with SessionLocal() as db:
        db.add(Project(id=pid, name="Asset test"))
        db.flush()
        original = save_package(db, pid, package_fixture(pid))
        assert save_package(db, pid, package_fixture(pid))["id"] == original["id"]
        with pytest.raises(ValueError, match="cross-project"):
            get_package(db, "other", original["id"])
        changed = package_fixture(pid)
        changed["assets"][0]["operations"][0]["path"] = "/orders/new"
        changed["assets"][0]["asset_version"] = versions(changed["assets"], changed["sources"])["page.orders"]
        save_package(db, pid, changed)
        assert get_package(db, pid, original["id"])["assets"][0]["verification_status"] == "STALE"
        assert db.scalar(select(Document).where(Document.collection == PACKAGES, Document.doc_id == original["id"])).data["assets"][0]["operations"][0]["path"] == "/orders"
        rows = db.scalars(select(Document).where(Document.collection == VERSIONS)).all()
        assert len([r for r in rows if r.data["projectId"] == pid]) == 2
        db.rollback()


def test_deleted_source_dependency_marks_persisted_assets_stale(source_repo):
    pid = "deleted-dependency-" + uuid4().hex[:12]
    with SessionLocal() as db:
        db.add(Project(id=pid, name="Deleted dependency test"))
        db.flush()
        first = save_package(db, pid, scan_project(pid, source_repo))
        git(source_repo, "rm", "--", "shang-mall/src/transport.ts")
        _commit_all(source_repo, "remove imported transport")
        second = scan_project(pid, source_repo, previous=first)
        assert second["usage"]["filesRead"] == second["usage"]["filesParsed"] == 0
        save_package(db, pid, second)
        stale = get_package(db, pid, first["id"])
        assert stale["assets"]
        assert all(asset["verification_status"] == "STALE" for asset in stale["assets"])
        db.rollback()


def test_parse_cache_is_persisted_inside_immutable_package_hash(source_repo):
    pid = "parse-cache-" + uuid4().hex[:12]
    with SessionLocal() as db:
        db.add(Project(id=pid, name="Parse cache test"))
        db.flush()
        package = scan_project(pid, source_repo)
        first = save_package(db, pid, package)
        persisted = db.scalar(select(Document).where(Document.collection == PACKAGES, Document.doc_id == first["id"]))
        assert persisted.data["parseCache"] == package["parseCache"]
        hot = scan_project(pid, source_repo, previous=get_package(db, pid, first["id"]))
        assert hot["usage"]["filesRead"] == hot["usage"]["filesParsed"] == 0
        assert hot["usage"]["cacheHits"] == len(package["sources"])
        assert "usage" not in persisted.data
        assert save_package(db, pid, hot)["id"] == first["id"]
        changed = deepcopy(package)
        changed["parseCache"]["parserVersion"] = "parser-v2"
        second = save_package(db, pid, changed)
        assert second["id"] != first["id"]
        db.rollback()


def test_verified_requires_registered_run_report_and_evidence():
    pid, run_id = "asset-" + uuid4().hex[:12], "run-" + uuid4().hex
    with SessionLocal() as db:
        db.add(Project(id=pid, name="Verification test"))
        db.flush()
        package = save_package(db, pid, package_fixture(pid))
        report = {"finalStatus": "PASS", "runId": run_id, "sourceCommit": package["commit"],
                  "assetHashes": {a["asset_id"]: a["asset_version"] for a in package["assets"]},
                  "evidenceHashes": {"observations.json": digest({"actual": 1})}}
        with pytest.raises(ValueError, match="completed"):
            verify_package(db, pid, package["id"], run_id, report)
        task = Task(id="task-" + uuid4().hex, project_id=pid, idempotency_key=run_id,
                    request_hash=digest({}), request={}, created_by="test")
        db.add(task)
        db.flush()
        run = Run(id=run_id, task_id=task.id, project_id=pid, status="completed", graph_version="test",
                  environment={"id": "isolated", "approvedBy": "tester"}, output={"finalStatus": "PASS"})
        db.add(run)
        db.flush()
        db.add(Artifact(id="artifact-" + uuid4().hex, run_id=run_id, project_id=pid, name="automation-report.json",
                        kind="report", content=report, sha256=digest(report), provenance={}))
        db.flush()
        with pytest.raises(ValueError, match="evidence"):
            verify_package(db, pid, package["id"], run_id, report)
        db.add(Artifact(id="artifact-" + uuid4().hex, run_id=run_id, project_id=pid, name="observations.json",
                        kind="evidence", content={"actual": 1}, sha256=digest({"actual": 1}), provenance={}))
        db.flush()
        verified = verify_package(db, pid, package["id"], run_id, report)
        assert verified["assets"][0]["verification_status"] == "VERIFIED"
        assert verified["assets"][0]["asset_version"] == package["assets"][0]["asset_version"]
        forged = deepcopy(report)
        forged["assetHashes"]["page.orders"] = "0" * 64
        with pytest.raises(ValueError, match="immutable"):
            verify_package(db, pid, package["id"], run_id, forged)
        db.rollback()
