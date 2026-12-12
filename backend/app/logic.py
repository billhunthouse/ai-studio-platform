from __future__ import annotations

import json
import random
import re
import string
from datetime import datetime
from typing import Any


def now_label() -> str:
    return datetime.now().strftime("%Y/%m/%d %H:%M:%S")


def uid(prefix: str) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return f"{prefix}-{''.join(random.choices(alphabet, k=6))}"


def next_version(value: str) -> str:
    try:
        return f"v{int(str(value).replace('v', '')) + 1}"
    except ValueError:
        return "v2"


def next_numeric_id(items: list[dict[str, Any]], field: str, prefix: str, start: int = 1) -> int:
    numbers = []
    for item in items:
        raw = str(item.get(field, ""))
        match = re.search(r"(\d+)$", raw)
        if match:
            numbers.append(int(match.group(1)))
    return max(numbers + [start - 1]) + 1


def generate_artifact(requirement: dict[str, Any], kind: str) -> dict[str, Any]:
    version = next_version(requirement.get("version", "v1"))
    result: dict[str, Any] = {
        "id": uid("GEN"),
        "kind": kind,
        "version": version,
        "createdAt": now_label(),
    }
    from .artifact_generation import generate
    generated = generate(requirement, kind)
    result.update(generated)
    if kind == "prototype":
        requirement["prototype"] = generated["prototype"]
    else:
        requirement["apiYaml"] = generated["yaml"]
    requirement["version"] = version
    requirement["updatedAt"] = now_label()
    requirement.setdefault("generations", []).insert(0, result)
    return result


def parse_openapi(content: str) -> list[dict[str, str]]:
    import yaml
    try:
        document = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ValueError("OpenAPI YAML 无法解析") from exc
    if not isinstance(document, dict) or not isinstance(document.get("paths"), dict):
        raise ValueError("OpenAPI 缺少 paths")
    out = []
    for path, methods in document["paths"].items():
        if not isinstance(methods, dict):
            continue
        for method, operation in methods.items():
            if method.lower() in {"get", "post", "put", "delete", "patch", "head", "options"}:
                out.append({"method": method.upper(), "path": path, "summary": (operation or {}).get("summary", "")})
    return out
