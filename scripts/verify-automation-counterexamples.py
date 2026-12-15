"""Real isolated negative acceptance; never changes the source repository or platform code.

Run with backend/.venv/bin/python -I scripts/verify-automation-counterexamples.py.
Default checks raw evidence and a separately committed Git clone. --environment
also submits the EXACT original prepared object with its API URL unchanged and
only its Web URL unreachable; credential environment binding is never bypassed.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
# The existing acceptance module loads private acceptance.env BEFORE app imports.
spec = importlib.util.spec_from_file_location("order_acceptance", ROOT / "scripts/accept-automation-order-mvp.py")
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
acceptance.ensure_isolated_database()

from sqlalchemy import select
from app.db import SessionLocal
from app.models import Document, Project
from app.runtime.models import Run, Task
from app.automation import assets, service
from app.automation.evaluator import evaluate
from app.automation.scanner import scan_project

BASELINE = "QX-abf8664f5ee645b19eb7add4f1d06080"
SCOPE = ("User-authorized isolated synthetic negative acceptance only; "
         "not human business-case approval; no payment, shipping, notification, or source writes.")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    acceptance.save_json(path, acceptance.safe(value))


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], check=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=90)
    return result.stdout.strip()


def source_snapshot():
    with SessionLocal() as db:
        run = db.get(Run, BASELINE)
        if run is None or run.status != "completed" or run.output.get("finalStatus") != "PASS":
            raise RuntimeError("baseline must be a real completed PASS")
        task = db.get(Task, run.task_id)
        return copy.deepcopy(task.request), copy.deepcopy(run.output), copy.deepcopy(run.approval)


def current_pointer():
    with SessionLocal() as db:
        rows = db.scalars(select(Document).where(Document.collection == assets.CURRENT)).all()
        return [copy.deepcopy(row.data) for row in rows if row.data.get("projectId") == acceptance.PROJECT_ID]


def evidence_checks(out, request, report, approval):
    run_record = json.loads((acceptance.PLAN / "automation-evidence" /
                           f"automation-run-{BASELINE}.json").read_text())
    manifest_artifact = next(a for a in run_record["artifacts"] if a["name"] == "execution-manifest.json")
    frozen = manifest_artifact["content"]
    if acceptance.digest(json.dumps(frozen, ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":")).encode()) != manifest_artifact["sha256"]:
        raise RuntimeError("original approved manifest hash mismatch")
    original = Path(os.environ["UPLOAD_DIR"]).resolve() / "runtime" / BASELINE
    expected = report["evidenceHashes"]
    before = {name: sha(original / name) for name in expected}
    if before != expected:
        raise RuntimeError("original raw evidence no longer matches platform collection hashes")
    manifest = {**copy.deepcopy(frozen), "scriptHash": report["scriptHash"],
                "runnerImageId": frozen["executors"]["pytest"]["imageId"],
                "evidenceHashes": copy.deepcopy(expected)}
    execution = {"exitCode": int((original / ".exit-code").read_text()),
                 "scriptHash": report["scriptHash"], "runnerImageId": manifest["runnerImageId"],
                 "approved": approval.get("decision") == "approved"}
    prepared = request["prepared"]
    observation = json.loads((original / "observations.json").read_text())
    baseline = evaluate(prepared["ir"], prepared["oracles"], observation, original, execution, manifest)
    write(out / "baseline-evaluation.json", baseline)
    if baseline["finalStatus"] != "PASS":
        raise RuntimeError("independent reevaluation of original raw evidence did not PASS")
    target = next("api-" + a["id"] + ".json" for a in prepared["ir"]["assertions"]
                  if a["required"] and a["kind"] == "api_json")
    checks = {}
    for variant in ("missing-required-api", "tampered-api-body"):
        destination = out / variant
        destination.mkdir(mode=0o700)  # Must be new and empty; never reuse an evidence directory.
        for name in expected:
            src, dst = original / name, destination / name
            if not src.resolve().is_relative_to(original) or src.is_symlink():
                raise RuntimeError("unsafe original evidence path")
            dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copyfile(src, dst)
            dst.chmod(0o600)
        target_path = destination / target
        if variant == "missing-required-api":
            target_path.unlink()
            changed_hash = None
        else:
            payload = json.loads(target_path.read_text())
            payload["body"] = {"counterexample": "tampered after collection"}
            target_path.write_text(json.dumps(payload, ensure_ascii=False) + "\n")
            changed_hash = sha(target_path)
        # Do not recompute or approve hashes after the mutation.
        result = evaluate(prepared["ir"], prepared["oracles"], observation,
                          destination, execution, manifest)
        write(out / f"{variant}-evaluation.json", result)
        checks[variant] = {"finalStatus": result["finalStatus"], "target": target,
                           "originalSha256": expected[target], "modifiedSha256": changed_hash,
                           "integrityIssues": result["integrityIssues"],
                           "approvedManifestSha256": manifest_artifact["sha256"],
                           "evidenceHashesUnchanged": manifest["evidenceHashes"] == expected}
        if result["finalStatus"] != "INCONCLUSIVE":
            raise RuntimeError(f"{variant} incorrectly produced {result['finalStatus']}")
    if before != {name: sha(original / name) for name in expected}:
        raise RuntimeError("original evidence changed during checks")
    write(out / "frozen-evaluator-inputs.json", {"manifest": manifest, "execution": execution,
          "ir": prepared["ir"], "oracles": prepared["oracles"], "originalRoot": str(original),
          "originalHashes": expected})
    return {"baseline": baseline["finalStatus"], "checks": checks, "originalUnchanged": True,
            "rawEvidenceRestriction": "0700 directories/0600 files; may contain synthetic credentials; do not publish raw copies"}


def incremental_checks(out):
    pid = "ce-" + uuid.uuid4().hex[:24]
    clone = out / "source-clone"
    clone.mkdir(mode=0o700)
    original_head = git(acceptance.SOURCE_REPO, "rev-parse", "HEAD")
    original_status = git(acceptance.SOURCE_REPO, "status", "--porcelain")
    subprocess.run(["git", "clone", "--no-hardlinks", "--no-checkout", str(acceptance.SOURCE_REPO), str(clone)],
                   check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    git(clone, "checkout", "--detach", acceptance.SOURCE_COMMIT)
    cold = scan_project(pid, str(clone), acceptance.SOURCE_COMMIT)
    hot = scan_project(pid, str(clone), acceptance.SOURCE_COMMIT, previous=cold)
    write(out / "scan-cold.json", cold)
    write(out / "scan-hot.json", hot)
    if hot["usage"]["filesRead"] != 0 or hot["usage"]["filesParsed"] != 0 or hot["usage"]["cacheHits"] <= 0:
        raise RuntimeError("same-commit scan failed cache reuse expectations")
    order_asset = next(a for a in cold["assets"] if a["asset_id"] == "page.orders")
    target = clone / order_asset["source"]["file"]
    if target.name != "OrdersView.vue" or not target.resolve().is_relative_to(clone):
        raise RuntimeError("unexpected page.orders source")
    text = target.read_text()
    if text.count('class="order-card"') != 1:
        raise RuntimeError("unexpected order-card source; refusing unrelated edits")
    target.write_text(text.replace('class="order-card"', 'class="order-card-v2"', 1))
    relative = target.relative_to(clone).as_posix()
    git(clone, "add", "--", relative)
    git(clone, "-c", "user.name=Isolated acceptance", "-c", "user.email=acceptance@example.invalid",
        "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "commit", "-m",
        "Synthetic negative acceptance: change order-card class")
    changed_commit = git(clone, "rev-parse", "HEAD")
    changed = scan_project(pid, str(clone), changed_commit, previous=hot)
    write(out / "scan-changed.json", changed)
    if changed["usage"]["filesRead"] != 1 or changed["usage"]["filesParsed"] != 1:
        raise RuntimeError("single-file change did not read and parse exactly one file")
    old_versions = {a["asset_id"]: a["asset_version"] for a in cold["assets"]}
    new_versions = {a["asset_id"]: a["asset_version"] for a in changed["assets"]}
    if old_versions.get("page.orders") == new_versions.get("page.orders"):
        raise RuntimeError("OrdersView change did not invalidate page.orders")
    before = current_pointer()
    receipt = json.loads((acceptance.TARGET / "receipt.json").read_text())
    contract = acceptance.make_contract(receipt["source_sha256"], "counterexample-unused-credential", pid + "-case")
    with SessionLocal() as db:
        db.add(Project(id=pid, name="Isolated incremental counterexample", repo_path=str(clone)))
        db.flush()
        package = assets.save_package(db, pid, cold)
        fixture = service.register_fixture(db, pid, contract)
        service.approve_fixture_oracles(db, pid, fixture["id"], "authorized-synthetic-acceptance", SCOPE)
        case = service.fixture_case_record(db, pid, fixture["id"])
        oracles = service.register_fixture_oracles(db, pid, "authorized-synthetic-acceptance", fixture["id"])
        db.commit()
    with SessionLocal() as db:
        prepared = service.prepare(db, pid, case["id"], package["id"], [o["id"] for o in oracles],
            {"fixtureId": fixture["id"], "fixtureVersion": fixture["fixtureVersion"],
             "fixtureHash": fixture["fixtureHash"], "id": str(acceptance.ORDER_ID),
             "status": acceptance.ORDER_STATUS, "page": 1, "size": 50}, "counterexample-unused-credential")
        service.checked_prepared(db, pid, prepared["id"])
        db.commit()
    with SessionLocal() as db:
        changed_package = assets.save_package(db, pid, changed)
        db.commit()
    with SessionLocal() as db:
        old_package = assets.get_package(db, pid, package["id"])
        stale = {a["asset_id"]: a["verification_status"] for a in old_package["assets"]}
        try:
            service.checked_prepared(db, pid, prepared["id"])
        except ValueError as exc:
            rejection = str(exc)
        else:
            raise RuntimeError("old prepared unexpectedly accepted after changed package was committed")
    if current_pointer() != before:
        raise RuntimeError("main PASS project current package changed during independent-project checks")
    if git(acceptance.SOURCE_REPO, "rev-parse", "HEAD") != original_head or git(acceptance.SOURCE_REPO, "status", "--porcelain") != original_status:
        raise RuntimeError("original source repository changed")
    return {"projectId": pid, "sourceCommit": acceptance.SOURCE_COMMIT, "changedCommit": changed_commit,
            "changedFile": relative, "clone": str(clone), "originalSourceUnchanged": True,
            "mainProjectPointerUnchanged": True, "usage": {"cold": cold["usage"], "hot": hot["usage"], "changed": changed["usage"]},
            "versionDifferences": {k: {"old": old_versions.get(k), "new": new_versions.get(k)}
                                   for k in old_versions.keys() | new_versions.keys() if old_versions.get(k) != new_versions.get(k)},
            "changes": changed["changes"], "oldPreparedId": prepared["id"], "oldPackageId": package["id"],
            "newPackageId": changed_package["id"], "oldAssetStates": stale, "staleRejected": True,
            "rejection": rejection, "persistence": "committed in a separate synthetic project, not the PASS project"}


def environment_check(out, request):
    import httpx
    response = httpx.post(acceptance.API_ROOT + "/auth/login", json={
        "email": "zhangwei@corp.com", "password": os.environ["SEED_ADMIN_PASSWORD"]}, timeout=45)
    response.raise_for_status()
    token = response.json()["data"]["accessToken"]
    acceptance._SECRET_VALUES.append(token)
    platform = acceptance.Platform(token)
    try:
        environment = platform.request("POST", "/runtime/environments", {
            "name": "隔离合成反例：不可达Web环境", "apiUrl": acceptance.TARGET_API, "webUrl": "http://127.0.0.1:9"})
        run = platform.request("POST", "/automation/runs", {"preparedId": request["preparedId"],
            "environmentId": environment["id"], "idempotencyKey": uuid.uuid4().hex})
        run_id = run["id"]
        write(out / "environment-created.json", {"runId": run_id, "preparedId": request["preparedId"],
              "environment": environment, "scope": SCOPE})
        acceptance.run_worker("counterexample-prepare", run_id)
        current = acceptance.wait_for(platform, run_id, {"waiting_approval"}, 180)
        reached_docker = False
        if current["status"] == "waiting_approval":
            manifest = next(a for a in current["artifacts"] if a["name"] == "execution-manifest.json")
            platform.request("POST", f"/runtime/runs/{run_id}/review", {
                "decision": "approved", "note": SCOPE, "manifestSha256": manifest["sha256"]})
            acceptance.run_worker("counterexample-execute", run_id)
            current = acceptance.wait_for(platform, run_id, {"completed"}, 240)
            reached_docker = any(a.get("kind") == "executor-evidence" for a in current.get("artifacts", []))
        write(out / "environment-run.json", current)
        return {"runId": run_id, "status": current.get("status"), "finalStatus": current.get("output", {}).get("finalStatus"),
                "error": current.get("error"), "expected": "BLOCKED", "reachedDocker": reached_docker,
                "exactOriginalPrepared": True, "scope": SCOPE}
    finally:
        platform.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", action="store_true", help="Run only the exact-prepared unreachable-environment check after platform stability confirmation")
    args = parser.parse_args()
    os.umask(0o077)
    out = acceptance.EVIDENCE / "counterexamples" / ("environment-" if args.environment else "contracts-")
    out = out.with_name(out.name + uuid.uuid4().hex[:12])
    out.mkdir(parents=True, mode=0o700)
    acceptance.EVIDENCE = out
    summary = {"baselineRun": BASELINE, "scope": SCOPE, "evidenceDirectory": str(out),
               "command": [sys.executable, "-I", str(Path(__file__).resolve()), *sys.argv[1:]],
               "scriptSha256": sha(Path(__file__)), "pytestStarted": False,
               "limits": ["No production authorization", "No original repository mutation", "No backend/runner changes",
                          "Raw evidence copies can contain synthetic secrets and must remain private"]}
    try:
        request, report, approval = source_snapshot()
        if args.environment:
            summary["environment"] = environment_check(out, request)
        else:
            summary["evidence"] = evidence_checks(out, request, report, approval)
            write(out / "summary.json", summary)
            summary["incremental"] = incremental_checks(out)
            summary["environment"] = {"status": "WAITING_FOR_PLATFORM_STABILITY",
                "limitation": "API remains 18086 for exact prepared credential binding; only Web will use :9 after coordinator stability signal"}
        summary["completed"] = True
    except Exception as exc:
        summary["completed"] = False
        summary["error"] = {"type": type(exc).__name__, "message": acceptance.safe(str(exc))}
    write(out / "summary.json", summary)
    index = {p.relative_to(out).as_posix(): sha(p) for p in out.rglob("*") if p.is_file() and "source-clone" not in p.parts}
    write(out / "evidence-hashes.json", index)
    print(json.dumps({"completed": summary["completed"], "summary": str(out / "summary.json"),
        "summarySha256": sha(out / "summary.json"), "result": summary}, ensure_ascii=False))
    return 0 if summary["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
