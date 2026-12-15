"""Platform-owned golden corpus. Expected answers never enter Agent requests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

DATASET_ID = "commerce-agent-v1"
DATASET_SHA256 = "ea8e1314bebfe426611aef89ef9a712d15e24279dc5ff8740eb4c8c94d14f8c1"


class EvaluationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datasetId: str = Field(min_length=1, max_length=80)
    idempotencyKey: str = Field(min_length=8, max_length=120)


def load(dataset_id=DATASET_ID):
    if dataset_id != DATASET_ID:
        raise HTTPException(404, "评测集不存在")
    raw = (Path(__file__).parent / "datasets" / (DATASET_ID + ".json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DATASET_SHA256:
        raise ValueError("固定评测集哈希变化，请发布新版本")
    data = json.loads(raw)
    return {**data, "sha256": DATASET_SHA256}


def catalog():
    data = load()
    return {"items": [{"id": data["id"], "title": data["title"], "version": data["version"],
                       "sha256": data["sha256"], "levels": data["levels"], "caseCount": len(data["cases"])}]}
