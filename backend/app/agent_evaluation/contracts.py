from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CredentialInput(StrictInput):
    authorization: str = Field(min_length=1, max_length=8192)
    customerId: str | None = Field(default=None, pattern=r"^[0-9]{1,20}$")
    orderId: str | None = Field(default=None, pattern=r"^[0-9]{1,20}$")


class TargetInput(StrictInput):
    id: str | None = Field(default=None, max_length=80)
    expectedRevision: int | None = Field(default=None, ge=1)
    name: str = Field(min_length=1, max_length=120)
    agentUrl: str = Field(min_length=1, max_length=500)
    commerceUrl: str = Field(min_length=1, max_length=500)
    credential: CredentialInput | None = None
    environment: Literal["test", "production"]

    @model_validator(mode="after")
    def revision_required(self):
        if bool(self.id) != (self.expectedRevision is not None):
            raise ValueError("更新目标必须同时提供 id 与 expectedRevision")
        return self


class ChatInput(StrictInput):
    targetId: str = Field(min_length=1, max_length=80)
    sessionId: str | None = Field(default=None, max_length=80)
    message: str = Field(min_length=1, max_length=12000)
    request_id: UUID | None = None
    agent_type: Literal["auto", "product", "order", "knowledge", "supervisor"] = "auto"


class EvaluationInput(StrictInput):
    targetId: str = Field(min_length=1, max_length=80)
    datasetId: str = Field(min_length=1, max_length=80)
    idempotencyKey: str = Field(min_length=8, max_length=120)
    repetitions: int = Field(default=1, ge=1, le=3, strict=True)
    concurrency: int = Field(default=1, ge=1, le=3, strict=True)
    sourceRunId: str | None = Field(default=None, max_length=80)


class ReviewInput(StrictInput):
    caseId: str = Field(min_length=1, max_length=120)
    checkName: str = Field(min_length=1, max_length=160)
    decision: Literal["pass", "fail", "inconclusive"]
    reason: str = Field(min_length=3, max_length=4000)
    evidenceSha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    expectedRevision: int = Field(ge=0, strict=True)
