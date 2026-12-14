"""Run a configuration-driven live acceptance against a real local application.

The target repository, environment, project, API cases and negative mutation all
come from --config. This runner contains no project-specific route or name.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".planning/2026-12-06-agent-platform-acceptance"
OUT = ROOT / "docs/agent-platform/evidence"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run configured live acceptance")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--platform", default="http://127.0.0.1:8001/api/v1")
    parser.add_argument("--model", action="store_true")
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    target = config["target"]
    profile_name = config.get("name", config.get("repository", "target"))
    trial = OUT / ("trial-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:6])
    trial.mkdir(parents=True, exist_ok=False)
    creds = json.loads((STATE / "platform/credentials.json").read_text(encoding="utf-8"))
    client = httpx.Client(base_url=args.platform, trust_env=False, timeout=30)

    def call(method: str, path: str, body=None):
        response = client.request(method, path, json=body)
        response.raise_for_status()
        payload = response.json()
        if payload.get("data") is None:
            raise RuntimeError(f"platform response has no data: {method} {path}: {payload}")
        return payload["data"]

    token = call("POST", "/auth/login", {"email": creds["email"], "password": creds["password"]})["accessToken"]
    client.headers.update({"Authorization": "Bearer " + token, "X-Project-Id": target.get("projectId", "default")})
    environments = call("GET", "/runtime/environments")
    api_url = target["apiUrl"].rstrip("/")
    web_url = target["webUrl"].rstrip("/")
    env = next((item for item in environments if item.get("apiUrl", "").rstrip("/") == api_url and item.get("webUrl", "").rstrip("/") == web_url), None)
    if env is None:
        env = call("POST", "/runtime/environments", {"name": profile_name, "apiUrl": api_url, "webUrl": web_url})

    def normalize_cases(cases):
        normalized = []
        for case in cases:
            item = copy.deepcopy(case)
            if "expectedStatus" in item:
                item["status"] = item.pop("expectedStatus")
            normalized.append(item)
        return normalized

    base = {
        "environmentId": env["id"],
        "mode": "model" if args.model else "rules",
        "capabilities": ["api"],
        "allowWrites": False,
        "requirement": config.get("requirement", f"对真实项目 {profile_name} 执行只读验收，不操作支付、退款或用户数据。"),
        "apiCases": normalize_cases(target.get("apiCases", [])),
    }
    receipt = {
        "experiment": "configuration-driven-real-application-acceptance-v1",
        "profile": str(args.config),
        "repository": config.get("repository"),
        "target": target,
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "checks": [],
    }

    def save() -> None:
        (trial / ("model-acceptance.json" if args.model else "live-acceptance.json")).write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")

    def wait(run_id: str):
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            run = call("GET", "/runtime/runs/" + run_id)
            if run["status"] in {"completed", "failed", "rejected", "cancelled", "waiting_approval"}:
                return run
            time.sleep(1)
        raise TimeoutError("acceptance wait exceeded 240s: " + run_id)

    def execute(name: str, request: dict, expected: str) -> None:
        key = uuid4().hex
        run = call("POST", "/runtime/runs", {"idempotencyKey": key, "request": request})
        repeat = call("POST", "/runtime/runs", {"idempotencyKey": key, "request": request})
        assert repeat["id"] == run["id"], "idempotency violated"
        print(name, run["id"], "submitted", flush=True)
        run = wait(run["id"])
        assert run["status"] == "waiting_approval", run.get("error") or run
        script = next(item for item in run["artifacts"] if item["name"] == "test_generated.py")
        assert "test_api" in script["content"]["source"]
        assert '"method": "POST"' not in script["content"]["source"]
        assert script["provenance"]["scriptSha256"] == hashlib.sha256(script["content"]["source"].encode()).hexdigest()
        manifest = next(item for item in run["artifacts"] if item["name"] == "execution-manifest.json")
        call("POST", "/runtime/runs/" + run["id"] + "/review", {"manifestSha256": manifest["sha256"], "decision": "approved", "note": "配置驱动真实项目验收：核对只读用例、目标地址和冻结脚本哈希；管理员自审留痕"})
        run = wait(run["id"])
        (trial / (name + ".json")).write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
        actual = run.get("output", {}).get("verdict")
        receipt["checks"].append({"name": name, "runId": run["id"], "status": run["status"], "expectedVerdict": expected, "actualVerdict": actual, "error": run.get("error")})
        save()
        assert run["status"] == "completed", run.get("error")
        assert actual == expected, run.get("output")
        evidence_dir = trial / run["id"]
        evidence_dir.mkdir(exist_ok=True)
        for artifact in run["artifacts"]:
            if artifact.get("download"):
                response = client.get("/runtime/artifacts/" + artifact["id"] + "/download")
                response.raise_for_status()
                assert hashlib.sha256(response.content).hexdigest() == artifact["sha256"]
                (evidence_dir / Path(artifact["name"]).name).write_bytes(response.content)
        assert any(item["name"] == "junit.xml" for item in run["artifacts"])
        report = call("POST", "/runtime/runs/" + run["id"] + "/quality-report")
        (trial / (name + "-quality-registration.json")).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(name, "verified", expected, flush=True)

    if args.model:
        model_request = copy.deepcopy(base)
        model_request["apiCases"] = []
        model_request["requirement"] = config.get("modelRequirement", base["requirement"])
        execute("configured-model", model_request, "pass")
    else:
        execute("configured-pass", base, "pass")
        negative = copy.deepcopy(base)
        cases = negative["apiCases"]
        if not cases or not cases[0].get("assertions"):
            raise RuntimeError("negative acceptance requires at least one configured assertion")
        original = cases[0]["assertions"][0].get("expected")
        cases[0]["assertions"][0]["expected"] = "__intentional_mismatch__" if original != "__intentional_mismatch__" else "__other_mismatch__"
        execute("configured-intentional-failure", negative, "block")
        extended = copy.deepcopy(base)
        extended["capabilities"] = ["api", "performance", "security"]
        extended["maxP95Ms"] = int(config.get("performance", {}).get("maxP95Ms", 1500))
        extended["performanceRequests"] = int(config.get("performance", {}).get("requests", 10))
        execute("configured-tools", extended, "pass")

    receipt["finishedAt"] = datetime.now(timezone.utc).isoformat()
    save()
    print(json.dumps({"status": "passed", "profile": str(args.config), "evidence": str(trial)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
