"""Execute the explicitly authorized synthetic order query through isolated Runtime."""
from __future__ import annotations

# Must be set before importing app.*. Refuse all implicit/default database configuration.
import os
from pathlib import Path, PurePosixPath
import sys

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / ".planning/2026-12-12-untitled-31e40306"
EVIDENCE = PLAN / "automation-evidence"
TARGET = PLAN / "automation-target"
BACKEND = ROOT / "backend"
API_ROOT = "http://127.0.0.1:18001/api/v1"
TARGET_API = "http://127.0.0.1:18086"
TARGET_UI = "http://127.0.0.1:18087"
SOURCE_REPO = Path("/Users/imac/Downloads/E_commerce/shang-pivot")
SOURCE_COMMIT = "9d03ee3e95b2f9e2b1fe41cc95792afc0fbe1d50"
ACCEPTANCE_ENV = EVIDENCE / "acceptance.env"
_ALLOWED_ENV_KEYS = {"DATABASE_URL", "APP_ENV", "APP_SECRET", "SEED_ADMIN_PASSWORD", "FRONTEND_URL",
                     "LLM_API_KEY", "LLM_BASE_URL", "QUALITY_MODEL_URL", "QUALITY_MODEL_NAME", "UPLOAD_DIR",
                     "PLATFORM_HOST"}
if not ACCEPTANCE_ENV.is_file() or ACCEPTANCE_ENV.stat().st_mode & 0o077:
    raise RuntimeError("isolated acceptance.env missing or permissions are not private")
_env_values = {}
for _line in ACCEPTANCE_ENV.read_text(encoding="utf-8").splitlines():
    _line = _line.strip()
    if not _line or _line.startswith("#") or "=" not in _line:
        continue
    _key, _value = _line.split("=", 1)
    if _key not in _ALLOWED_ENV_KEYS:
        raise RuntimeError("acceptance.env contains an unexpected key")
    _env_values[_key] = _value
if not _ALLOWED_ENV_KEYS - {"LLM_API_KEY", "LLM_BASE_URL", "PLATFORM_HOST"} <= _env_values.keys():
    raise RuntimeError("acceptance.env is missing required isolated settings")
os.environ.update(_env_values)
os.environ.setdefault("QUALITY_MODEL_URL", "http://127.0.0.1:11434")
os.environ.setdefault("QUALITY_MODEL_NAME", "qwen3:1.7b")
os.environ.setdefault("UPLOAD_DIR", str(EVIDENCE / "platform-uploads"))
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(ROOT / "scripts"))

import hashlib
import io
import json
import re
import subprocess
import zipfile
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
from app.db import engine
from app.crypto import encrypt_json
from app.store import store
from automation_acceptance_cases import CASE_ID, FIXTURE_ID, FIXTURE_VERSION, ORDER_ID, ORDER_NO, ORDER_STATUS, ORDER_AMOUNT, CUSTOMER_ID, make_contract

PROJECT_ID = "ecommerce"
REPO_ID = "automation-order-source-9d03ee3"
CREDENTIAL_REF = "env-automation-order-" + uuid.uuid4().hex[:12]
_SECRET_VALUES: list[str] = [os.environ["SEED_ADMIN_PASSWORD"]]


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def save_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(payload)
    path.chmod(0o600)


def safe(value):
    if isinstance(value, dict):
        hidden = {"authorization", "accesstoken", "refreshtoken", "token", "password", "secret",
                  "credentials", "cphone", "csms", "phone", "sms", "cookie", "jwt", "dburl"}
        return {key: "[REDACTED]" if key.lower().replace("_", "") in hidden else safe(item)
                for key, item in value.items()}
    if isinstance(value, list):
        return [safe(item) for item in value]
    if isinstance(value, str):
        for secret in _SECRET_VALUES:
            if secret:
                value = value.replace(secret, "[REDACTED]")
        return value
    return value


def safe_artifact_name(value: str) -> str:
    candidate = PurePosixPath(value)
    if (not value or candidate.is_absolute() or "\\" in value or "\0" in value or "//" in value
            or any(part in {"", ".", ".."} for part in candidate.parts)):
        raise RuntimeError("unsafe Runtime artifact name")
    return candidate.as_posix()


def record_request(method: str, path: str, status: int, request_data, response_data) -> None:
    row = {"at": datetime.now(timezone.utc).isoformat(), "method": method, "path": path,
           "status": status, "request": safe(request_data), "response": safe(response_data)}
    log = EVIDENCE / "automation-http.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    log.chmod(0o600)


class Platform:
    def __init__(self, token: str):
        self.client = httpx.Client(base_url=API_ROOT, timeout=45,
            headers={"Authorization": f"Bearer {token}", "X-Project-Id": PROJECT_ID})

    def request(self, method: str, path: str, body=None, *, expected=(200, 201)):
        try:
            response = self.client.request(method, path, json=body)
        except httpx.HTTPError as exc:
            record_request(method, path, 0, body, {"error": type(exc).__name__})
            raise RuntimeError(f"平台请求无法连接：{method} {path} ({type(exc).__name__})") from None
        try:
            payload = response.json()
        except ValueError:
            payload = {"body": response.text[:1000]}
        record_request(method, path, response.status_code, body, payload)
        if response.status_code not in expected:
            raise RuntimeError(f"平台请求失败：{method} {path} HTTP {response.status_code}")
        if not isinstance(payload, dict) or payload.get("code") not in (0, None):
            raise RuntimeError(f"平台返回错误：{method} {path} HTTP {response.status_code}")
        return payload.get("data")

    def download_evidence(self, run_id: str, run: dict) -> dict:
        folder = EVIDENCE / ("run-" + run_id)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        folder.chmod(0o700)
        index = []
        for artifact in run.get("artifacts", []):
            if not artifact.get("download"):
                continue
            name = safe_artifact_name(artifact.get("name", ""))
            response = self.client.get(f"/runtime/artifacts/{artifact['id']}/download")
            record_request("GET", f"/runtime/artifacts/{artifact['id']}/download", response.status_code,
                           None, {"name": name, "sha256": hashlib.sha256(response.content).hexdigest()})
            if response.status_code != 200:
                raise RuntimeError(f"Runtime evidence download failed: {name} HTTP {response.status_code}")
            server_hash = hashlib.sha256(response.content).hexdigest()
            if server_hash != artifact.get("sha256"):
                raise RuntimeError(f"Runtime evidence hash mismatch: {name}")
            raw = response.content
            if name == "trace.zip":
                source = zipfile.ZipFile(io.BytesIO(raw))
                buffer = io.BytesIO()
                with source, zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
                    for member in source.infolist():
                        content = source.read(member.filename)
                        try:
                            text = content.decode("utf-8")
                            for secret in _SECRET_VALUES:
                                if secret:
                                    text = text.replace(secret, "[REDACTED]")
                            content = text.encode()
                        except UnicodeDecodeError:
                            pass
                        target.writestr(member, content)
                raw = buffer.getvalue()
            else:
                for secret in _SECRET_VALUES:
                    if secret:
                        raw = raw.replace(secret.encode(), b"[REDACTED]")
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
            index.append({"name": name, "serverSha256": server_hash,
                          "storedSha256": hashlib.sha256(raw).hexdigest(), "redacted": raw != response.content})
        save_json(folder / "artifact-index.json", {"runId": run_id, "artifacts": index})
        return {row["name"]: row["serverSha256"] for row in index}

    def close(self):
        self.client.close()


def ensure_isolated_database() -> None:
    parsed = urlsplit(str(engine.url))
    if parsed.hostname != "127.0.0.1" or parsed.port != 55435 or parsed.path.lstrip("/") != "automation_platform":
        raise RuntimeError("DB isolation guard rejected non-automation_platform database")


def target_fixture(receipt: dict) -> tuple[dict, dict]:
    fixture_path = TARGET / "fixture.json"
    source_identity_path = TARGET / "source-identity.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    identity = json.loads(source_identity_path.read_text(encoding="utf-8"))
    if digest(fixture_path.read_bytes()) != receipt.get("fixture_sha256"):
        raise RuntimeError("synthetic fixture file hash differs from frozen receipt")
    if identity.get("commit") != SOURCE_COMMIT or receipt.get("source_commit") != SOURCE_COMMIT:
        raise RuntimeError("source commit differs from the authorized receipt")
    if fixture.get("fixture_id") != FIXTURE_ID:
        raise RuntimeError("synthetic fixture identity mismatch")
    order = next((row for row in fixture.get("orders", []) if row.get("id") == str(ORDER_ID)), None)
    if not order or (order.get("orderNo"), order.get("status"), float(order.get("payAmount")), fixture.get("account_id")) != (
            ORDER_NO, ORDER_STATUS, ORDER_AMOUNT, str(CUSTOMER_ID)):
        raise RuntimeError("fixed synthetic order manifest differs from acceptance constants")
    return fixture, identity


def bootstrap_local_records(receipt: dict, cphone: str, csms: str) -> None:
    """Only register the read-only repository and minimal encrypted C credentials."""
    with subprocess.Popen(["git", "-C", str(SOURCE_REPO), "rev-parse", "HEAD"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as proc:
        head, _ = proc.communicate(timeout=15)
        if proc.returncode or head.strip() != SOURCE_COMMIT:
            raise RuntimeError("read-only source repository is not at the frozen commit")
    repo = {"id": REPO_ID, "projectId": PROJECT_ID, "name": "isolated-order-source",
            "url": str(SOURCE_REPO), "path": str(SOURCE_REPO), "branch": SOURCE_COMMIT,
            "role": "frontend", "system": "isolated-synthetic-order-query", "status": "已就绪",
            "commit": SOURCE_COMMIT, "error": "", "sizeMb": 0}
    previous = store.get("repos", REPO_ID, PROJECT_ID)
    if previous and previous != repo:
        raise RuntimeError("repository ledger ID already exists with different content")
    if not previous:
        store.put("repos", REPO_ID, repo)
    ledger = {"id": CREDENTIAL_REF, "projectId": PROJECT_ID, "name": "隔离合成订单只读验收",
              "baseUrl": TARGET_API, "purpose": "只读HTTP业务查询；不含数据库/JWT凭据",
              "owner": "authorized-acceptance", "credentials": encrypt_json({"cPhone": cphone, "cSms": csms})}
    prior_ledger = store.get("environments", CREDENTIAL_REF, PROJECT_ID)
    if prior_ledger:
        from app.crypto import decrypt_json
        if prior_ledger.get("baseUrl") != TARGET_API or decrypt_json(prior_ledger.get("credentials")) != {"cPhone": cphone, "cSms": csms}:
            raise RuntimeError("credential ledger reference conflicts; refusing overwrite")
    else:
        store.put("environments", CREDENTIAL_REF, ledger)


def run_worker(label: str, run_id: str) -> None:
    log = EVIDENCE / f"worker-{label}.log"
    env = dict(os.environ)
    process = subprocess.run([sys.executable, "-m", "app.runtime.worker", "--once"], cwd=BACKEND,
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240, check=False, text=True)
    text = process.stdout
    for secret in _SECRET_VALUES:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    save_json(log, {"returncode": process.returncode, "output": text[-20000:], "runId": run_id})
    if process.returncode:
        raise RuntimeError(f"isolated Runtime worker {label} exited {process.returncode}; see {log.name}")


def wait_for(platform: Platform, run_id: str, wanted: set[str], timeout: int) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = platform.request("GET", f"/runtime/runs/{run_id}")
        status = last.get("status")
        if status in wanted or status in {"failed", "cancelled", "rejected", "completed"}:
            return last
        time.sleep(1)
    raise TimeoutError(f"run {run_id} status wait exceeded {timeout}s; last={safe(last or {})}")


def main() -> int:
    ensure_isolated_database()
    EVIDENCE.mkdir(parents=True, exist_ok=True, mode=0o700)
    receipt = json.loads((TARGET / "receipt.json").read_text(encoding="utf-8"))
    fixture_manifest, source_identity = target_fixture(receipt)
    credentials = json.loads((TARGET / "private/credentials.json").read_text(encoding="utf-8"))
    # Intentionally retain only the two required C-side values; never access DB/JWT secrets.
    cphone, csms = credentials["phone"], credentials["code"]
    if not isinstance(cphone, str) or not isinstance(csms, str) or not cphone or not csms:
        raise RuntimeError("isolated C credentials are missing")
    _SECRET_VALUES.extend([cphone, csms])
    bootstrap_local_records(receipt, cphone, csms)

    with httpx.Client(base_url="http://127.0.0.1:18001", timeout=45) as anonymous:
        health = anonymous.get("/healthz")
    if health.status_code != 200:
        raise RuntimeError(f"isolated platform health check failed: HTTP {health.status_code}")
    record_request("GET", "/healthz", health.status_code, None, health.json())

    login = httpx.post(API_ROOT + "/auth/login", json={
        "email": "zhangwei@corp.com", "password": os.environ["SEED_ADMIN_PASSWORD"]}, timeout=45)
    try:
        login_body = login.json()
    except ValueError:
        login_body = {}
    record_request("POST", "/auth/login", login.status_code,
                   {"email": "zhangwei@corp.com", "password": "[REDACTED]"}, login_body)
    if login.status_code != 200 or not isinstance(login_body.get("data"), dict):
        raise RuntimeError(f"isolated administrator login failed: HTTP {login.status_code}")
    token = login_body["data"].get("accessToken")
    if not token:
        raise RuntimeError("isolated administrator response missing access token")
    _SECRET_VALUES.append(token)
    platform = Platform(token)
    run_id = None
    try:
        environment = platform.request("POST", "/runtime/environments", {
            "name": "隔离合成订单只读验收", "apiUrl": TARGET_API, "webUrl": TARGET_UI})
        environment_id = environment["id"]

        package_response = platform.request("POST", "/automation/scan", {
            "repositoryId": REPO_ID, "ref": SOURCE_COMMIT})
        package_id = package_response["id"]
        assets = {asset["asset_id"]: asset for asset in package_response.get("assets", [])}
        required_assets = {"api.orders", "page.orders", "business.orders", "page.login", "business.login"}
        if not required_assets <= assets.keys():
            raise RuntimeError("scanner package is missing required read-only order/login assets")
        if any(asset["source"]["commit"] != SOURCE_COMMIT for asset in assets.values()):
            raise RuntimeError("scanner asset source commit differs from frozen source")
        api_ops = {op["name"]: op for op in assets["api.orders"]["operations"]}
        if api_ops.get("list", {}).get("action") != "api_get" or api_ops.get("detail", {}).get("action") != "api_get":
            raise RuntimeError("orders list/detail assets are not read-only GET operations")

        case_id = f"{CASE_ID}-{CREDENTIAL_REF.rsplit('-', 1)[-1]}"
        contract = make_contract(receipt["source_sha256"], CREDENTIAL_REF, case_id)
        # Build once; persist the exact contract bytes/hash for reproducible acceptance evidence.
        contract_bytes = json.dumps(contract, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        save_json(EVIDENCE / "fixture-contract.json", contract)
        fixture = platform.request("POST", "/automation/fixtures", {"contract": contract})
        fixture_content_id = fixture["id"]
        if fixture["fixtureHash"] != hashlib.sha256(contract_bytes).hexdigest():
            raise RuntimeError("registered fixture content hash differs from the declared contract")
        approval_note = "User-authorized synthetic order read-only acceptance only; no business-case approval or mutation."
        platform.request("POST", "/automation/fixtures/approve", {
            "fixtureId": fixture_content_id, "note": approval_note})
        registered_case = platform.request("POST", "/automation/fixtures/case", {
            "fixtureId": fixture_content_id, "note": approval_note})
        if registered_case.get("id") != case_id:
            raise RuntimeError("independent authorized fixture case was not persisted")
        oracle_rows = platform.request("POST", "/automation/fixtures/register-oracles", {
            "fixtureId": fixture_content_id, "note": approval_note})
        oracle_ids = [row["id"] for row in oracle_rows]
        if len(oracle_ids) != len(contract["assertions"]) or len(set(oracle_ids)) != len(oracle_ids):
            raise RuntimeError("fixture Oracle registration is incomplete or ambiguous")

        test_data = {"fixtureId": fixture_content_id, "fixtureVersion": FIXTURE_VERSION,
                     "fixtureHash": fixture["fixtureHash"], "id": str(ORDER_ID),
                     "status": ORDER_STATUS, "page": 1, "size": 50}
        prepared = platform.request("POST", "/automation/prepare", {
            "caseId": case_id, "packageId": package_id, "oracleIds": oracle_ids,
            "testData": test_data, "credentialRef": CREDENTIAL_REF, "useModel": False})
        run = platform.request("POST", "/automation/runs", {
            "preparedId": prepared["id"], "environmentId": environment_id,
            "idempotencyKey": uuid.uuid4().hex})
        run_id = run["id"]
        save_json(EVIDENCE / "automation-run-created.json", {"runId": run_id, "status": run.get("status"),
            "fixtureContentId": fixture_content_id, "fixtureHash": fixture["fixtureHash"],
            "fixtureVersion": FIXTURE_VERSION, "packageId": package_id, "environmentId": environment_id,
            "useModel": False})

        run_worker("prepare", run_id)
        current = wait_for(platform, run_id, {"waiting_approval"}, 180)
        if current.get("status") != "waiting_approval":
            save_json(EVIDENCE / f"automation-run-{run_id}-failure.json", safe(current))
            raise RuntimeError(f"run did not reach approval; status={current.get('status')}")
        manifest = next((item for item in current.get("artifacts", [])
                         if item.get("name") == "execution-manifest.json"), None)
        if not manifest or not re.fullmatch(r"[a-f0-9]{64}", manifest.get("sha256", "")):
            raise RuntimeError("waiting run lacks a valid frozen execution manifest")
        script = next((item for item in current.get("artifacts", []) if item.get("name") == "test_generated.py"), None)
        if not script or script.get("content", {}).get("status") != "needs_review":
            raise RuntimeError("waiting run lacks the frozen automation script")
        platform.request("POST", f"/runtime/runs/{run_id}/review", {
            "decision": "approved", "note": "批准本任务明确授权的隔离synthetic订单只读IR与冻结Oracle；不批准业务用例。",
            "manifestSha256": manifest["sha256"]})
        run_worker("execute", run_id)
        result = wait_for(platform, run_id, {"completed"}, 240)
        save_json(EVIDENCE / f"automation-run-{run_id}.json", safe(result))
        if result.get("status") != "completed" or result.get("output", {}).get("finalStatus") != "PASS":
            raise RuntimeError(f"Runtime acceptance did not PASS; status={result.get('status')}, finalStatus={result.get('output', {}).get('finalStatus')}")
        artifact_hashes = {item["name"]: item.get("sha256") for item in result.get("artifacts", [])}
        downloaded = platform.download_evidence(run_id, result)
        summary = {"status": "PASS", "runId": run_id, "finalStatus": result["output"]["finalStatus"],
                   "assertions": result["output"].get("counts"), "artifactHashes": artifact_hashes,
                   "downloadedEvidenceHashes": downloaded,
                   "fixtureVersion": FIXTURE_VERSION,
                   "fixtureHash": fixture["fixtureHash"], "sourceCommit": SOURCE_COMMIT,
                   "environmentId": environment_id, "useModel": False,
                   "scope": "synthetic order list/filter/detail read-only; no payment, shipping, notification, or source writes"}
        save_json(EVIDENCE / f"automation-acceptance-{run_id}.json", summary)
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as exc:
        failure = {"status": "FAILED", "runId": run_id, "error": safe(f"{type(exc).__name__}: {exc}"),
                   "time": datetime.now(timezone.utc).isoformat()}
        if run_id:
            try:
                current = platform.request("GET", f"/runtime/runs/{run_id}")
                downloaded = platform.download_evidence(run_id, current)
                failure["downloadedEvidenceHashes"] = downloaded
                save_json(EVIDENCE / f"automation-run-{run_id}-failure.json", safe(current))
                failure["runStatus"] = current.get("status")
                failure["finalStatus"] = current.get("output", {}).get("finalStatus")
            except Exception:
                pass
        save_json(EVIDENCE / "automation-last-failure.json", failure)
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        platform.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        error = {"status": "BLOCKED", "error": f"{type(exc).__name__}: {exc}"}
        try:
            save_json(EVIDENCE / "automation-last-failure.json", error)
        except Exception:
            pass
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
