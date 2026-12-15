"""Immutable project-scoped asset snapshots; mutable verification lives separately."""
from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from ..models import Document, Project
from ..runtime.models import Artifact, Run
from ..runtime.service import digest
from .contracts import Asset

PACKAGES = "automation_packages"
VERSIONS = "automation_asset_versions"
STATES = "automation_asset_states"
CURRENT = "automation_current_package"


def content(asset):
    value = asset.model_dump() if isinstance(asset, Asset) else deepcopy(asset)
    for key in ("asset_version", "verification_status", "last_verified_at", "verification"):
        value.pop(key, None)
    value["source"].pop("commit", None)  # unrelated commits do not change content versions
    return value


def versions(assets, sources):
    """Hash the dependency closure, including source hashes, and reject cycles."""
    index = {a["asset_id"]: a for a in assets}
    files = {s["file"]: s["sha256"] for s in sources}
    if len(index) != len(assets) or len(files) != len(sources):
        raise ValueError("duplicate asset/source identity")
    result, visiting = {}, set()

    def visit(key):
        if key in visiting:
            raise ValueError("cyclic asset dependency")
        if key in result:
            return result[key]
        visiting.add(key)
        asset = index[key]
        if files.get(asset["source"]["file"]) != asset["source"]["sha256"]:
            raise ValueError("asset source hash is not in the snapshot")
        deps = {}
        for dep in asset["dependencies"]:
            if dep in index:
                deps[dep] = visit(dep)
            elif dep in files:
                deps[dep] = files[dep]
            else:
                raise ValueError(f"missing dependency: {dep}")
        result[key] = digest({"content": content(asset), "dependencies": deps})
        visiting.remove(key)
        return result[key]

    for key in index:
        visit(key)
    return result


def validate_package(package, pid):
    if package.get("projectId") != pid or not package.get("commit") or not package.get("repository"):
        raise ValueError("asset package project/source mismatch")
    assets = [Asset.model_validate(a).model_dump() for a in package.get("assets", [])]
    hashes = versions(assets, package.get("sources", []))
    for asset in assets:
        if asset["project_id"] != pid or asset["source"]["repository"] != package["repository"]:
            raise ValueError("cross-project/repository asset")
        if asset["asset_version"] != hashes[asset["asset_id"]]:
            raise ValueError("asset version does not match frozen content")
    return assets


def _key(*parts):
    return digest(list(parts))


def _read(db, collection, key, pid):
    row = db.get(Document, (collection, key))
    if row and row.data.get("projectId") != pid:
        raise ValueError("cross-project document access")
    return row


def _immutable(db, collection, key, value):
    row = _read(db, collection, key, value["projectId"])
    if row:
        if row.data != value:
            raise ValueError("immutable document cannot be overwritten")
    else:
        db.add(Document(collection=collection, doc_id=key, data=deepcopy(value)))


def _lock_project(db, pid):
    if db.scalar(select(Project).where(Project.id == pid).with_for_update()) is None:
        raise ValueError("project not found")


def save_package(db, pid, package):
    assets = validate_package(package, pid)
    frozen = {k: deepcopy(package[k]) for k in ("projectId", "repository", "commit", "sources")}
    if package.get("parseCache") is not None:
        cache = deepcopy(package["parseCache"])
        if cache.get("repository") != package["repository"] or cache.get("commit") != package["commit"]:
            raise ValueError("parse cache source identity mismatch")
        if not isinstance(cache.get("parserVersion"), str) or not isinstance(cache.get("files"), dict):
            raise ValueError("invalid parse cache contract")
        source_hashes = {source["file"]: source["sha256"] for source in package["sources"]}
        for filename, cached in cache["files"].items():
            if filename not in source_hashes or cached.get("sha256") != source_hashes[filename]:
                raise ValueError("parse cache file identity mismatch")
            if not isinstance(cached.get("blobOid"), str) or not isinstance(cached.get("facts"), dict):
                raise ValueError("invalid parse cache file record")
        frozen["parseCache"] = cache
    frozen["assets"] = []
    for asset in assets:
        asset.update(verification_status="DRAFT", last_verified_at=None, verification={})
        frozen["assets"].append(asset)
    package_id = digest(frozen)
    frozen["id"] = package_id
    with db.begin_nested():
        _lock_project(db, pid)
        old = _read(db, CURRENT, _key(pid), pid)
        active = {a["asset_id"]: a["asset_version"] for a in assets}
        if old:
            previous = _read(db, PACKAGES, old.data["packageId"], pid)
            for asset in previous.data["assets"]:
                if active.get(asset["asset_id"]) != asset["asset_version"]:
                    state = _read(db, STATES, _key(pid, asset["asset_id"], asset["asset_version"]), pid)
                    state.data = {**state.data, "status": "STALE"}
        for asset in assets:
            key = _key(pid, asset["asset_id"], asset["asset_version"])
            _immutable(db, VERSIONS, key, {"projectId": pid, "assetId": asset["asset_id"],
                                         "version": asset["asset_version"], "content": content(asset)})
            if not _read(db, STATES, key, pid):
                db.add(Document(collection=STATES, doc_id=key, data={"projectId": pid,
                    "assetId": asset["asset_id"], "version": asset["asset_version"], "status": "DRAFT"}))
        _immutable(db, PACKAGES, package_id, frozen)
        pointer = {"projectId": pid, "packageId": package_id}
        if old:
            old.data = pointer
        else:
            db.add(Document(collection=CURRENT, doc_id=_key(pid), data=pointer))
        db.flush()
    return get_package(db, pid, package_id)


def get_package(db, pid, package_id):
    row = _read(db, PACKAGES, package_id, pid)
    if row is None:
        raise ValueError("asset package not found")
    result = deepcopy(row.data)
    for asset in result["assets"]:
        state = _read(db, STATES, _key(pid, asset["asset_id"], asset["asset_version"]), pid)
        asset["verification_status"] = state.data["status"] if state else "BLOCKED"
        asset["last_verified_at"] = state.data.get("verifiedAt") if state else None
        asset["verification"] = deepcopy(state.data.get("verification", {})) if state else {}
    return result


def verify_package(db, pid, package_id, run_id, report):
    """Accept only the independent evaluator's persisted, hash-checked PASS."""
    with db.begin_nested():
        _lock_project(db, pid)
        package = get_package(db, pid, package_id)
        current = _read(db, CURRENT, _key(pid), pid)
        if not current or current.data["packageId"] != package_id:
            raise ValueError("only the current package may be verified")
        run = db.scalar(select(Run).where(Run.id == run_id, Run.project_id == pid).with_for_update())
        artifact = db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.project_id == pid,
                                                   Artifact.name == "automation-report.json"))
        if not run or run.status != "completed" or run.output.get("finalStatus") != "PASS" or run.cancel_requested:
            raise ValueError("verification requires a completed trustworthy PASS run")
        if not artifact or artifact.content != report or artifact.sha256 != digest(report):
            raise ValueError("verification report is not an immutable Runtime artifact")
        expected = {a["asset_id"]: a["asset_version"] for a in package["assets"]}
        verified = report.get("assetHashes")
        if report.get("finalStatus") != "PASS" or not isinstance(verified, dict) or not verified or any(
                expected.get(key) != version for key, version in verified.items()):
            raise ValueError("verification asset hashes do not match package")
        for asset in package["assets"]:
            if asset["asset_id"] in verified and any(dep in expected and dep not in verified for dep in asset["dependencies"]):
                raise ValueError("verification must include the executed dependency closure")
        if report.get("runId") != run_id or report.get("sourceCommit") != package["commit"]:
            raise ValueError("verification run/source mismatch")
        if not run.environment or not run.environment.get("approvedBy"):
            raise ValueError("verification environment lacks approval")
        evidence = report.get("evidenceHashes")
        if not isinstance(evidence, dict) or not evidence:
            raise ValueError("verification requires collected evidence")
        for name, sha in evidence.items():
            item = db.scalar(select(Artifact).where(Artifact.run_id == run_id, Artifact.project_id == pid,
                                                   Artifact.name == name))
            if not item or item.sha256 != sha:
                raise ValueError("verification evidence not registered in Runtime")
            raw = Path(item.path).read_bytes() if item.path else item.content
            if digest(raw) != sha:
                raise ValueError("verification evidence hash mismatch")
        verified_at = datetime.now(UTC).isoformat()
        for asset in package["assets"]:
            if asset["asset_id"] not in verified:
                continue
            key = _key(pid, asset["asset_id"], asset["asset_version"])
            state = _read(db, STATES, key, pid)
            state.data = {**state.data, "status": "VERIFIED", "verifiedAt": verified_at,
                "verification": {"runId": run_id, "reportHash": artifact.sha256,
                                 "environment": deepcopy(run.environment), "sourceCommit": package["commit"]}}
        db.flush()
    return get_package(db, pid, package_id)
