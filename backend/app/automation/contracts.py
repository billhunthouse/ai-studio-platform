"""Strict, versioned contracts shared by compilation and independent evaluation."""
from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Source(Contract):
    repository: str = Field(min_length=1)
    commit: str = Field(min_length=1)
    file: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Locator(Contract):
    strategy: Literal["css", "role", "placeholder", "text", "label"]
    value: str = Field(min_length=1, max_length=500)
    name: str | None = None
    exact: bool = True


class Operation(Contract):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    action: Literal["navigate", "fill", "click", "api_get", "compose"]
    path: str | None = None
    locator: Locator | None = None
    parameters: list[str] = Field(default_factory=list)
    calls: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def executable_contract(self):
        if self.action in {"fill", "click"} and not self.locator:
            raise ValueError("element operation requires locator")
        if self.action in {"navigate", "api_get"}:
            parts = urlsplit(self.path or "")
            if not self.path or not self.path.startswith("/") or self.path.startswith("//") or parts.netloc or parts.scheme:
                raise ValueError("operation requires an environment-relative path")
        if self.action == "compose" and not self.calls:
            raise ValueError("business operation requires referenced calls")
        return self


class Asset(Contract):
    asset_id: str = Field(pattern=r"^[A-Za-z0-9_.:-]+$")
    asset_name: str = Field(min_length=1)
    asset_type: Literal["page", "api", "business"]
    project_id: str
    business_domain: str
    source: Source
    dependencies: list[str] = Field(default_factory=list)
    operations: list[Operation] = Field(min_length=1)
    asset_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    verification_status: Literal["DRAFT", "VERIFIED", "STALE", "BLOCKED"] = "DRAFT"
    last_verified_at: str | None = None
    verification: dict[str, Any] = Field(default_factory=dict)


class AssetRef(Contract):
    asset_id: str
    version: str = Field(pattern=r"^[a-f0-9]{64}$")


class Step(Contract):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    asset_id: str
    operation: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class Oracle(Contract):
    id: str = Field(pattern=r"^[A-Za-z0-9_.:-]+$")
    project_id: str
    source_type: Literal["approved_case", "confirmed_rule", "authorized_fixture"]
    source_id: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved_by: str = Field(min_length=1)
    basis: str = Field(min_length=3)
    expected: Any


class Assertion(Contract):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    kind: Literal["ui_text", "ui_url", "ui_count", "api_json", "api_status"]
    required: bool = True
    oracle_id: str
    operator: Literal["equals", "contains", "not_contains", "gte"] = "equals"
    locator: Locator | None = None
    api_asset_id: str | None = None
    api_operation: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    json_path: str = Field(default="", pattern=r"^(?:[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)?$")
    authenticated: bool = True

    @model_validator(mode="after")
    def observation_contract(self):
        if self.kind in {"ui_text", "ui_count"} and not self.locator:
            raise ValueError("UI observation requires a locator")
        if self.kind.startswith("api_") and not (self.api_asset_id and self.api_operation):
            raise ValueError("API observation requires a versioned API operation")
        return self


class EvidenceRequirements(Contract):
    files: list[str] = Field(default_factory=lambda: ["observations.json", "dom.html", "page.png", "trace.zip", "console.json", "network.json", "runner.log", "junit.xml"])


class ExecutionPolicy(Contract):
    allow_writes: Literal[False] = False
    timeout_seconds: int = Field(default=90, ge=10, le=180)
    credential_ref: str | None = None
    login: bool = False
    auth_token_path: str = "data.token"
    auth_storage_key: str = ""


class TestIR(Contract):
    schema_version: Literal["automation-ir-v1"] = "automation-ir-v1"
    test_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    project_id: str
    case_version: str
    case_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_commit: str
    business_domain: str
    preconditions: list[str] = Field(default_factory=list)
    steps: list[Step] = Field(min_length=1)
    asset_references: list[AssetRef] = Field(min_length=1)
    test_data: dict[str, Any] = Field(default_factory=dict)
    assertions: list[Assertion] = Field(min_length=1)
    oracle_references: list[str] = Field(min_length=1)
    execution_policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)
    evidence_requirements: EvidenceRequirements = Field(default_factory=EvidenceRequirements)

    @model_validator(mode="after")
    def complete(self):
        for items in ([s.id for s in self.steps], [a.id for a in self.assertions], [a.asset_id for a in self.asset_references], self.oracle_references):
            if len(items) != len(set(items)):
                raise ValueError("duplicate contract identity")
        assets = {a.asset_id for a in self.asset_references}
        if any(s.asset_id not in assets for s in self.steps):
            raise ValueError("step asset is not frozen")
        if any(a.api_asset_id and a.api_asset_id not in assets for a in self.assertions):
            raise ValueError("assertion API asset is not frozen")
        if not any(a.required for a in self.assertions):
            raise ValueError("at least one required assertion is necessary")
        if {a.oracle_id for a in self.assertions} != set(self.oracle_references):
            raise ValueError("Oracle references do not exactly match assertions")
        return self
