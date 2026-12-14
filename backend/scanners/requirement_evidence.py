"""Map scanner entities to requirement-recovery Evidence documents.

This adapter is deliberately side-effect free. It converts only scanner observations and
capability boundaries; it does not create candidates, approve claims, or infer business intent.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .results import ScanEntity, ScanResult


def _evidence_id(plugin: str, commit: str, evidence_type: str, entity: ScanEntity,
                 payload: dict[str, Any]) -> str:
    raw = json.dumps(
        {
            "plugin": plugin,
            "commit": commit,
            "evidenceType": evidence_type,
            "kind": entity.kind,
            "name": entity.name,
            "file": entity.file,
            "line": entity.line,
            "signature": entity.signature,
            "payload": payload,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"ev_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"


def _document(
    result: ScanResult,
    entity: ScanEntity,
    *,
    snapshot_id: str,
    repository: str,
    evidence_type: str,
    observation: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    line = max(int(entity.line or 0), 0)
    return {
        "id": _evidence_id(result.plugin, result.commit, evidence_type, entity, payload),
        "snapshotId": snapshot_id,
        "evidenceType": evidence_type,
        "sourceKind": "CODE_OBSERVED",
        "observation": observation,
        "repository": repository,
        "commit": result.commit,
        "filePath": entity.file or "",
        "symbol": entity.signature or "",
        "startLine": line,
        "endLine": line,
        "payload": payload,
    }


def _java(result: ScanResult, entity: ScanEntity, snapshot_id: str,
          repository: str) -> list[dict[str, Any]]:
    if entity.kind == "api":
        payload = {"scanner": "java", "kind": "api", "name": entity.name, **entity.extra}
        return [_document(
            result, entity, snapshot_id=snapshot_id, repository=repository,
            evidence_type="route", observation=f"Java 扫描器观察到接口 {entity.name}",
            payload=payload,
        )]
    if entity.kind == "table":
        payload = {"scanner": "java", "kind": "table", "name": entity.name, **entity.extra}
        return [_document(
            result, entity, snapshot_id=snapshot_id, repository=repository,
            evidence_type="table_mapping", observation=f"Java 扫描器观察到表映射 {entity.name}",
            payload=payload,
        )]
    return []


def _vue(result: ScanResult, entity: ScanEntity, snapshot_id: str,
         repository: str) -> list[dict[str, Any]]:
    if entity.kind != "page":
        return []
    page_payload = {
        "scanner": "vue",
        "kind": "page",
        "route": entity.name,
        "component": entity.file or "",
    }
    documents = [_document(
        result, entity, snapshot_id=snapshot_id, repository=repository,
        evidence_type="page_route", observation=f"Vue 扫描器观察到页面路由 {entity.name}",
        payload=page_payload,
    )]
    for api in sorted({str(item) for item in entity.extra.get("apis", []) if item}):
        api_payload = {**page_payload, "apiLiteral": api}
        documents.append(_document(
            result, entity, snapshot_id=snapshot_id, repository=repository,
            evidence_type="api_literal",
            observation=f"页面 {entity.name} 的源码引用 API 字面量 {api}",
            payload=api_payload,
        ))
    return documents


def to_evidence(result: ScanResult, *, snapshot_id: str,
                repository: str) -> list[dict[str, Any]]:
    """Convert supported scanner entities into deterministic Evidence documents."""
    if not result.ok or result.plugin == "go":
        return []
    mapper = {"java": _java, "vue": _vue}.get(result.plugin)
    if mapper is None:
        return []
    documents = [
        document
        for entity in result.entities
        for document in mapper(result, entity, snapshot_id, repository)
    ]
    return sorted(documents, key=lambda item: item["id"])


def capability(result: ScanResult) -> dict[str, Any]:
    """Describe actual extraction capability without upgrading unsupported results."""
    if result.plugin == "go":
        return {
            "status": "detection_only",
            "observations": [warning.message for warning in result.warnings]
            or ["go.mod detection only; no route or code evidence extracted"],
        }
    if result.plugin in {"java", "vue"}:
        observations = [
            f"{len(result.entities)} structured scanner entities available"
            if result.ok else "scanner failed; no evidence emitted"
        ]
        observations.extend(warning.message for warning in result.warnings)
        return {"status": "supported" if result.ok else "unsupported", "observations": observations}
    return {
        "status": "unsupported",
        "observations": [f"no requirement Evidence adapter for scanner {result.plugin}"],
    }
