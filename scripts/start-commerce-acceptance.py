"""Start a configured local application for isolated acceptance.

The runner is project-agnostic. A JSON profile supplies the repository,
build command, services, ports, environment variables and health URLs.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".planning/2026-12-06-agent-platform-acceptance/commerce"


def listening(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def command_value(value: str) -> str:
    return str(Path(value).expanduser()) if value.startswith("~") else value


def main() -> None:
    parser = argparse.ArgumentParser(description="Start a configured acceptance target")
    parser.add_argument("--config", type=Path, required=True, help="JSON acceptance profile")
    parser.add_argument("--no-build", action="store_true", help="Reuse an already built target")
    parser.add_argument("--no-start", action="store_true", help="Only prepare dependencies and validate config")
    args = parser.parse_args()
    config: dict[str, Any] = json.loads(args.config.read_text(encoding="utf-8"))
    repo = Path(config["repository"]).expanduser().resolve()
    if not repo.is_dir():
        raise SystemExit(f"repository does not exist: {repo}")
    for required in config.get("requiredFiles", []):
        if not (repo / required).is_file():
            raise SystemExit(f"required file missing: {repo / required}")

    STATE.mkdir(parents=True, exist_ok=True)
    profile_name = config.get("name", repo.name)
    state_dir = STATE / config.get("stateKey", repo.name)
    state_dir.mkdir(parents=True, exist_ok=True)
    env_file = state_dir / "runtime.env"
    if not env_file.exists():
        env_file.write_text("ACCEPTANCE_DB_PASSWORD=" + secrets.token_urlsafe(24) + "\n", encoding="utf-8")
        env_file.chmod(0o600)
    runtime_env = dict(os.environ)
    runtime_env.update({key: str(value) for key, value in config.get("environment", {}).items()})
    runtime_env["ACCEPTANCE_DB_PASSWORD"] = env_file.read_text(encoding="utf-8").split("=", 1)[1].strip()

    compose = config.get("dependencies")
    if compose:
        compose_cmd = ["docker", "compose", *compose.get("args", []), "--env-file", str(env_file), *compose["fileArgs"]]
        subprocess.run([*compose_cmd, "up", "-d", "--wait", *compose.get("services", [])], cwd=repo, env=runtime_env, check=True)

    build = config.get("build")
    build_log = state_dir / "build.log"
    if build and not args.no_build:
        executable = shutil.which(build.get("executable", "mvn")) or build.get("fallbackExecutable")
        if not executable:
            raise SystemExit(f"build executable unavailable: {build.get('executable')}")
        with build_log.open("w", encoding="utf-8") as log:
            subprocess.run([executable, *build.get("args", [])], cwd=repo / build.get("cwd", "."), env=runtime_env, stdout=log, stderr=subprocess.STDOUT, check=True)

    if args.no_start:
        print(json.dumps({"status": "prepared", "profile": profile_name, "repository": str(repo), "stateDir": str(state_dir)}, ensure_ascii=False))
        return

    processes: dict[str, Any] = {}
    for service in config.get("services", []):
        name = service["name"]
        port = int(service["port"])
        host = service.get("host", "127.0.0.1")
        if listening(host, port):
            print(f"{name}: port {port} already listening; retained existing process", flush=True)
            continue
        service_env = dict(runtime_env)
        service_env.update({key: str(value) for key, value in service.get("environment", {}).items()})
        command = [command_value(x) for x in service["command"]]
        log_path = state_dir / f"{name}.log"
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=repo / service.get("cwd", "."), env=service_env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        processes[name] = {"pid": process.pid, "port": port, "log": str(log_path)}
        print(f"Started {name}: pid={process.pid}, port={port}", flush=True)
    (state_dir / "processes.json").write_text(json.dumps(processes, ensure_ascii=False, indent=2), encoding="utf-8")

    deadline = time.monotonic() + float(config.get("startupTimeoutSeconds", 60))
    while time.monotonic() < deadline:
        if all(listening(service.get("host", "127.0.0.1"), int(service["port"])) for service in config.get("services", [])):
            print(json.dumps({"status": "ready", "profile": profile_name, "repository": str(repo), "stateDir": str(state_dir)}, ensure_ascii=False), flush=True)
            return
        time.sleep(0.5)
    raise RuntimeError(f"configured services did not become ready; inspect {state_dir}")


if __name__ == "__main__":
    main()
