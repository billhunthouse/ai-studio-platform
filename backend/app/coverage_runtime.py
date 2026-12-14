"""隔离覆盖率运行时：Docker 构建、依赖、服务、探针与清理。

安全边界：
- 只通过 Docker CLI 参数数组执行，不拼接 shell；
- 容器使用唯一运行标签、独立 network、资源与 pids 限制，端口只绑定 127.0.0.1；
- 不挂载宿主 Docker socket、根目录或生产数据卷；
- 构建/运行会执行仓库代码，配置默认关闭，只有项目编辑者可触发；
- 任何阶段失败都保留日志，由调用方统一清理容器、网络与临时卷。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from . import code_coverage
from .config import settings

LABEL_RUN = "ast-platform.coverage.run"
LABEL_ROLE = "ast-platform.coverage.role"
JACOCO_VERSION = "0.8.12"
JACOCO_AGENT_SHA256 = "115e8e6e6593ca3a9892dfef695df4d487c706e59e71e64dc0ab95716ee02622"
JACOCO_CLI_SHA256 = "594c01125b84864a7fc5a9efab19b71b7de36b27346863f6d7cd0cd45400ceb0"
JACOCO_AGENT_URL = ("https://repo1.maven.org/maven2/org/jacoco/org.jacoco.agent/"
                    f"{JACOCO_VERSION}/org.jacoco.agent-{JACOCO_VERSION}-runtime.jar")
JACOCO_CLI_URL = ("https://repo1.maven.org/maven2/org/jacoco/org.jacoco.cli/"
                  f"{JACOCO_VERSION}/org.jacoco.cli-{JACOCO_VERSION}-nodeps.jar")
KEEP_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP", "JAVA_HOME")


class RuntimeFailure(RuntimeError):
    """带阶段与可展示原因的运行时失败。"""

    def __init__(self, phase: str, message: str, *, logs: str = "") -> None:
        super().__init__(message)
        self.phase = phase
        self.message = message
        self.logs = logs


def _docker_bin() -> str:
    binary = shutil.which("docker")
    if not binary:
        raise RuntimeFailure("配置错误", "未找到 docker 命令，无法启动隔离服务")
    return binary


def _run(args: list[str], *, timeout: int = 60, input_text: str | None = None,
         check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run([_docker_bin(), *args], input=input_text, capture_output=True,
                          text=True, timeout=timeout)
    if check and proc.returncode:
        raise RuntimeFailure("Docker 操作失败", (proc.stderr or proc.stdout or "docker 命令失败")[-1200:])
    return proc


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-.")
    return (cleaned or "run")[:60]


def _tail(text: str, limit: int = 6000) -> str:
    return (text or "")[-limit:]


def _work_root() -> Path:
    """Docker 可共享的宿主工作目录（仓库 data 下，避免 /var/folders 不被 Docker Desktop 共享）。"""
    root = Path.cwd() / "data" / "coverage-runtime"
    root.mkdir(parents=True, exist_ok=True)
    return root


def image_tag(repo_id: str, run_id: str) -> str:
    return f"astcov/{_safe_name(repo_id).lower()}:{_safe_name(run_id).lower()}"


def build_image(pid: str, target: dict[str, Any], run_id: str,
                report: Callable[..., None] | None = None) -> dict[str, Any]:
    _repo, root = code_coverage._repo_root(pid, target["repoId"], ready=True)
    dockerfile = (root / target["dockerfile"]).resolve()
    context = (root / target["context"]).resolve()
    if not dockerfile.is_file():
        raise RuntimeFailure("配置错误", f"Dockerfile 不存在：{target['dockerfile']}")
    if not context.is_dir():
        raise RuntimeFailure("配置错误", f"构建上下文不存在：{target['context']}")
    tag = image_tag(target["repoId"], run_id)
    started = time.monotonic()
    if report:
        report(20, "构建隔离服务镜像")
    proc = _run(["build", "-f", str(dockerfile), "-t", tag,
                 "--label", f"{LABEL_RUN}={run_id}", "--label", f"{LABEL_ROLE}=image",
                 str(context)], timeout=int(target.get("buildTimeoutSeconds") or 600), check=False)
    duration = round(time.monotonic() - started, 2)
    if proc.returncode:
        raise RuntimeFailure("构建失败", f"镜像构建失败（exit={proc.returncode}）",
                             logs=_tail((proc.stderr or proc.stdout)))
    return {"image": tag, "durationMs": int(duration * 1000), "logTail": _tail(proc.stdout)}


def create_network(run_id: str) -> str:
    name = f"astcov-net-{_safe_name(run_id).lower()}"
    _run(["network", "create", "--label", f"{LABEL_RUN}={run_id}",
          "--label", f"{LABEL_ROLE}=network", name])
    return name


def create_report_volume(run_id: str) -> str:
    name = f"astcov-report-{_safe_name(run_id).lower()}"
    _run(["volume", "create", "--label", f"{LABEL_RUN}={run_id}",
          "--label", f"{LABEL_ROLE}=report", name])
    return name


def _random_password() -> str:
    return secrets.token_urlsafe(18)


def _dep_name(run_id: str, dep_id: str) -> str:
    return f"astcov-{_safe_name(run_id).lower()}-{_safe_name(dep_id).lower()}"


def _container_env(items: dict[str, str]) -> list[str]:
    args: list[str] = []
    for key, value in items.items():
        args.extend(["-e", f"{key}={value}"])
    return args


def _dep_env(dep: dict[str, Any], creds: dict[str, str]) -> dict[str, str]:
    kind = dep["kind"]
    if kind == "postgres":
        return {"POSTGRES_DB": creds["database"], "POSTGRES_USER": creds["user"],
                "POSTGRES_PASSWORD": creds["password"]}
    if kind == "mysql":
        return {"MYSQL_DATABASE": creds["database"], "MYSQL_USER": creds["user"],
                "MYSQL_PASSWORD": creds["password"], "MYSQL_ROOT_PASSWORD": creds["password"] + "root"}
    if kind == "redis":
        return {}
    if kind == "rabbitmq":
        return {"RABBITMQ_DEFAULT_USER": creds["user"], "RABBITMQ_DEFAULT_PASS": creds["password"]}
    if kind == "kafka":
        return {
            "KAFKA_NODE_ID": "1", "KAFKA_PROCESS_ROLES": "broker,controller",
            "KAFKA_LISTENERS": "PLAINTEXT://:9092,CONTROLLER://:9093",
            "KAFKA_ADVERTISED_LISTENERS": f"PLAINTEXT://cov-{_safe_name(dep['id']).lower()}:9092",
            "KAFKA_CONTROLLER_LISTENER_NAMES": "CONTROLLER",
            "KAFKA_LISTENER_SECURITY_PROTOCOL_MAP": "CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT",
            "KAFKA_CONTROLLER_QUORUM_VOTERS": "1@localhost:9093",
            "KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR": "1",
            "KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR": "1",
            "KAFKA_TRANSACTION_STATE_LOG_MIN_ISR": "1",
            "KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS": "0",
            "KAFKA_AUTO_CREATE_TOPICS_ENABLE": "true",
        }
    return {}


def _dep_command(dep: dict[str, Any], creds: dict[str, str]) -> list[str]:
    if dep["kind"] == "redis":
        return ["redis-server", "--requirepass", creds["password"]]
    return []


def _dep_aliases(dep_id: str) -> list[str]:
    return [f"cov-{_safe_name(dep_id).lower()}", "cov-db", "cov-redis", "cov-mq"]


def _wait_exec(container: str, command: list[str], timeout: int, check_cancel: Callable[[], None],
               label: str, user: str = "") -> None:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        check_cancel()
        prefix = ["exec"] + (["-u", user] if user else [])
        proc = _run([*prefix, container, *command], timeout=30 if label == "Kafka" else 10, check=False)
        if proc.returncode == 0:
            return
        last = (proc.stderr or proc.stdout or "").strip()
        time.sleep(2)
    raise RuntimeFailure("依赖启动失败", f"{label} 未在 {timeout}s 内就绪：{last[-500:]}")


def _health_command(dep: dict[str, Any], creds: dict[str, str]) -> tuple[list[str], str]:
    kind = dep["kind"]
    if kind == "postgres":
        return ["pg_isready", "-U", creds["user"], "-d", creds["database"]], "PostgreSQL"
    if kind == "mysql":
        return ["mysqladmin", "ping", "-h", "127.0.0.1", "-u", creds["user"],
                f"-p{creds['password']}"], "MySQL"
    if kind == "redis":
        return ["redis-cli", "-a", creds["password"], "ping"], "Redis"
    if kind == "rabbitmq":
        return ["rabbitmq-diagnostics", "-q", "ping"], "RabbitMQ"
    if kind == "kafka":
        return ["/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server", "localhost:9092", "--list"], "Kafka"
    return ["true"], kind


def _host_port(container: str, port: int) -> int:
    proc = _run(["port", container, f"{port}/tcp"], timeout=15)
    text = (proc.stdout or "").strip().splitlines()[0] if proc.stdout else ""
    match = re.search(r":(\d+)$", text)
    if not match:
        raise RuntimeFailure("依赖启动失败", f"无法解析 {container} 的主机端口")
    return int(match.group(1))


def _internal_url(kind: str, host: str, port: int, creds: dict[str, str]) -> str:
    if kind == "postgres":
        return f"postgresql://{creds['user']}:{creds['password']}@{host}:{port}/{creds['database']}"
    if kind == "mysql":
        return f"mysql://{creds['user']}:{creds['password']}@{host}:{port}/{creds['database']}"
    if kind == "redis":
        return f"redis://:{creds['password']}@{host}:{port}/0"
    if kind == "rabbitmq":
        return f"amqp://{creds['user']}:{creds['password']}@{host}:{port}/"
    if kind == "kafka":
        return f"kafka://{host}:{port}"
    return f"{host}:{port}"


def _host_url(kind: str, port: int, creds: dict[str, str]) -> str:
    return _internal_url(kind, "127.0.0.1", port, creds)


def start_dependencies(pid: str, target: dict[str, Any], run_id: str, network: str,
                       check_cancel: Callable[[], None],
                       report: Callable[..., None] | None = None) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    containers: list[str] = []
    service_env: dict[str, str] = {}
    host_env: dict[str, str] = {}
    try:
        for index, dep in enumerate(target.get("dataDependencies") or [], start=1):
            check_cancel()
            kind = dep["kind"]
            name = _dep_name(run_id, dep["id"])
            database = str(dep.get("database") or ("app" if kind in {"postgres", "mysql"} else ""))
            creds = {"database": database or "app", "user": "cov" if kind not in {"redis"} else "default",
                     "password": _random_password()}
            if kind == "mysql":
                creds["user"] = "cov"
            env = _dep_env(dep, creds)
            args = ["run", "-d", "--name", name, "--network", network,
                    "--label", f"{LABEL_RUN}={run_id}", "--label", f"{LABEL_ROLE}=dependency",
                    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                    "--memory", "1g", "--cpus", "1", "--pids-limit", "256",
                    "-p", f"127.0.0.1::{code_coverage.DEPENDENCY_PORTS[kind]}"]
            # 官方数据库/中间件镜像需要以非 root 身份启动，保留最小权限集。
            if kind in {"postgres", "mysql", "redis", "rabbitmq"}:
                for cap in ("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"):
                    args.extend(["--cap-add", cap])
            if kind == "rabbitmq":
                # 默认数据目录在部分镜像/权限组合下不可写；P0 不保留 MQ 数据，使用临时目录。
                args.extend(["--tmpfs", "/var/lib/rabbitmq:rw,size=128m,mode=1777"])
            for alias in _dep_aliases(dep["id"]):
                args.extend(["--network-alias", alias])
            args.extend(_container_env(env))
            args.append(dep.get("image") or code_coverage.DEPENDENCY_IMAGES[kind])
            args.extend(_dep_command(dep, creds))
            if report:
                report(min(30 + index, 35), f"启动隔离依赖 {kind}:{dep['id']}")
            _run(args, timeout=120)
            containers.append(name)
            health_cmd, label = _health_command(dep, creds)
            try:
                _wait_exec(name, health_cmd, 90 if kind != "kafka" else 150, check_cancel, label,
                           "rabbitmq" if kind == "rabbitmq" else "")
            except RuntimeFailure as exc:
                logs = _logs(name)
                exc.logs = logs
                if logs:
                    exc.message = f"{exc.message}；容器日志：{logs[-1200:]}"
                    exc.args = (exc.message,)
                raise
            host_port = _host_port(name, code_coverage.DEPENDENCY_PORTS[kind])
            internal_host = f"cov-{_safe_name(dep['id']).lower()}"
            internal_url = _internal_url(kind, internal_host, code_coverage.DEPENDENCY_PORTS[kind], creds)
            host_url = _host_url(kind, host_port, creds)
            service_env.update({
                f"COVERAGE_{dep['id'].upper().replace('-', '_')}_URL": internal_url,
            })
            info = {"id": dep["id"], "kind": kind, "container": name, "hostPort": host_port,
                    "internalUrl": internal_url, "hostUrl": host_url, "database": database,
                    "user": creds["user"], "password": creds["password"]}
            items.append(info)
            # 占位符字段
            values = {
                "url": internal_url, "host": internal_host,
                "port": str(code_coverage.DEPENDENCY_PORTS[kind]), "database": database,
                "user": creds["user"], "password": creds["password"],
                "bootstrapServers": f"{internal_host}:{code_coverage.DEPENDENCY_PORTS[kind]}",
            }
            if kind in {"postgres", "mysql"} and "db_url" not in host_env:
                host_env["db_url"] = host_url
            elif kind == "redis" and "redis_url" not in host_env:
                host_env["redis_url"] = host_url
            elif kind == "rabbitmq" and "mq_url" not in host_env:
                host_env.update({"mq_type": "rabbitmq", "mq_url": host_url,
                                 "mq_user": creds["user"], "mq_pass": creds["password"]})
            elif kind == "kafka" and "mq_url" not in host_env:
                host_env.update({"mq_type": "kafka", "mq_url": f"127.0.0.1:{host_port}",
                                 "mq_user": "", "mq_pass": ""})
            items[-1]["_placeholders"] = values
            # 初始化
            if kind in {"postgres", "mysql"}:
                for rel in dep.get("initSqlFiles") or []:
                    sql_path = (code_coverage._repo_root(pid, target["repoId"], ready=True)[1] / rel)
                    text = sql_path.read_text(encoding="utf-8", errors="ignore")
                    if report:
                        report(36, f"执行初始化 SQL：{rel}")
                    if kind == "postgres":
                        proc = _run(["exec", "-i", name, "psql", "-v", "ON_ERROR_STOP=1",
                                     "-U", creds["user"], "-d", database], timeout=60,
                                    input_text=text, check=False)
                    else:
                        proc = _run(["exec", "-i", "-e", f"MYSQL_PWD={creds['password']}",
                                     name, "mysql", "-u", creds["user"], database],
                                    timeout=60, input_text=text, check=False)
                    if proc.returncode:
                        raise RuntimeFailure("数据初始化失败", f"{rel}: {(proc.stderr or proc.stdout)[-800:]}")
            if kind == "kafka":
                for topic in dep.get("topics") or []:
                    proc = _run(["exec", name, "/opt/kafka/bin/kafka-topics.sh",
                                 "--bootstrap-server", "localhost:9092", "--create",
                                 "--if-not-exists", "--topic", topic, "--partitions", "1",
                                 "--replication-factor", "1"], timeout=30, check=False)
                    if proc.returncode:
                        raise RuntimeFailure("数据初始化失败", f"Kafka Topic {topic} 创建失败：{proc.stderr[-500:]}")
        return {"items": [{k: v for k, v in item.items() if k != "_placeholders"} for item in items],
                "containers": containers, "serviceEnv": service_env, "hostEnv": host_env,
                "placeholders": {item["id"]: item.pop("_placeholders", {}) for item in items}}
    except Exception:
        for name in containers:
            _run(["rm", "-f", name], timeout=20, check=False)
        raise


def _render_env(value: str, placeholders: dict[str, dict[str, str]]) -> str:
    def repl(match: re.Match[str]) -> str:
        dep_id, field = match.group(1), match.group(2)
        return str((placeholders.get(dep_id) or {}).get(field, ""))
    return re.sub(r"\$\{deps\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_.]+)\}", repl, str(value or ""))


def _ensure_jacoco() -> tuple[Path, Path]:
    root = _work_root() / "agents" / JACOCO_VERSION
    root.mkdir(parents=True, exist_ok=True)
    agent = root / "jacocoagent.jar"
    cli = root / "jacococli.jar"
    for path, url, digest in ((agent, JACOCO_AGENT_URL, JACOCO_AGENT_SHA256),
                              (cli, JACOCO_CLI_URL, JACOCO_CLI_SHA256)):
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            continue
        tmp = path.with_suffix(".download")
        try:
            with urllib.request.urlopen(url, timeout=30) as response, tmp.open("wb") as handle:
                shutil.copyfileobj(response, handle)
            if hashlib.sha256(tmp.read_bytes()).hexdigest() != digest:
                raise RuntimeFailure("探针准备失败", "JaCoCo 文件校验失败，已拒绝使用")
            tmp.replace(path)
        except Exception as exc:  # noqa: BLE001
            if tmp.exists():
                tmp.unlink()
            if isinstance(exc, RuntimeFailure):
                raise
            raise RuntimeFailure("探针准备失败", f"下载 JaCoCo 失败：{type(exc).__name__}: {exc}") from exc
    return agent, cli


def _python_preflight(image: str) -> str:
    proc = _run(["run", "--rm", "--network", "none", "--entrypoint", "python", image,
                 "-c", "import coverage; print(coverage.__version__)"], timeout=60, check=False)
    if proc.returncode:
        raise RuntimeFailure("配置错误", "镜像缺少 coverage.py，请在镜像中安装后重试",
                             logs=_tail(proc.stderr))
    return (proc.stdout or "").strip() or "unknown"


def _service_env(target: dict[str, Any], placeholders: dict[str, dict[str, str]],
                 extra: dict[str, str]) -> dict[str, str]:
    result = {item["key"]: _render_env(item.get("value", ""), placeholders)
              for item in target.get("env") or [] if not item.get("secret")}
    for key, value in code_coverage.target_secrets(target).items():
        result[key] = _render_env(value, placeholders)
    result.update({key: _render_env(value, placeholders) for key, value in extra.items()})
    return result


def start_service(pid: str, target: dict[str, Any], run_id: str, image: str, network: str,
                  volume: str, deps: dict[str, Any], check_cancel: Callable[[], None],
                  report: Callable[..., None] | None = None) -> dict[str, Any]:
    name = f"astcov-{_safe_name(run_id).lower()}-svc"
    language = target["language"]
    probe: dict[str, Any] = {"type": "jacoco" if language == "java" else "coverage-py",
                             "version": JACOCO_VERSION if language == "java" else "coverage.py",
                             "reportPath": "/coverage/jacoco.exec" if language == "java" else "/coverage/coverage.json",
                             "error": "", "warnings": []}
    env = _service_env(target, deps.get("placeholders") or {}, deps.get("serviceEnv") or {})
    extra_args: list[str] = []
    entrypoint: list[str] = []
    mounts = ["-v", f"{volume}:/coverage"]
    if language == "java":
        agent, cli = _ensure_jacoco()
        mounts.extend(["-v", f"{agent}:/opt/coverage/jacocoagent.jar:ro",
                       "-v", f"{cli}:/opt/coverage/jacococli.jar:ro"])
        previous = env.get("JAVA_TOOL_OPTIONS", "")
        env["JAVA_TOOL_OPTIONS"] = (previous + " " if previous else "") + (
            "-javaagent:/opt/coverage/jacocoagent.jar=destfile=/coverage/jacoco.exec,append=false,dumponexit=true")
    else:
        probe["version"] = _python_preflight(image)
        source = target.get("sourceRoot") or "/app"
        start = list(target["startCommand"])
        # 将 Python 应用启动命令转换为 coverage run，避免用户手工改启动脚本。
        if start and start[0] in {"python", "python3"}:
            rest = start[1:]
            if rest[:1] == ["-m"]:
                cov_args = ["run", f"--source={source}", "--data-file=/coverage/.coverage", "-m", *rest[1:]]
            else:
                cov_args = ["run", f"--source={source}", "--data-file=/coverage/.coverage", *rest]
        else:
            cov_args = ["run", f"--source={source}", "--data-file=/coverage/.coverage", "-m", *start]
        entrypoint = ["--entrypoint", "coverage"]
        extra_args = cov_args
        env.setdefault("COVERAGE_FILE", "/coverage/.coverage")
        probe["warnings"].append("Python 多进程服务需在镜像内配置 coverage 并发采集，否则可能只统计主进程")
    command = target["startCommand"] if language == "java" else extra_args
    args = ["run", "-d", "--name", name, "--network", network,
            "--label", f"{LABEL_RUN}={run_id}", "--label", f"{LABEL_ROLE}=service",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", "2g", "--cpus", "2", "--pids-limit", "512",
            "-p", f"127.0.0.1::{target['containerPort']}",
            *mounts, *entrypoint, *_container_env(env), image, *command]
    if report:
        report(45, f"启动隔离服务 {target['name']}")
    try:
        # 上一次异常退出可能留下同名容器；按唯一运行名先清理。
        _run(["rm", "-f", name], timeout=20, check=False)
        _run(args, timeout=120)
        host_port = _host_port(name, int(target["containerPort"]))
        _wait_http(name, int(host_port), target.get("healthPath") or "/",
                   int(target.get("readyTimeoutSeconds") or 300), check_cancel)
    except Exception as exc:  # noqa: BLE001
        logs = _logs(name)
        _run(["rm", "-f", name], timeout=30, check=False)
        if isinstance(exc, RuntimeFailure):
            exc.logs = logs
            if logs:
                exc.message = f"{exc.message}；容器日志：{logs[-2000:]}"
                exc.args = (exc.message,)
        raise
    return {"container": name, "hostPort": host_port, "baseUrl": f"http://127.0.0.1:{host_port}",
            "probe": probe, "image": image, "_volume": volume}


def _container_running(name: str) -> bool:
    proc = _run(["inspect", "-f", "{{.State.Running}}", name], timeout=10, check=False)
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def _http_ready(port: int, path: str) -> bool:
    url = f"http://127.0.0.1:{port}{path if path.startswith('/') else '/' + path}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=2) as response:
            return 200 <= response.status < 400
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def _logs(name: str) -> str:
    proc = _run(["logs", "--tail", "300", name], timeout=20, check=False)
    return _tail((proc.stdout or "") + (proc.stderr or ""))


def _wait_http(name: str, port: int, path: str, timeout: int, check_cancel: Callable[[], None]) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        check_cancel()
        if _http_ready(port, path):
            return
        if not _container_running(name):
            raise RuntimeFailure("服务启动失败", "服务容器提前退出", logs=_logs(name))
        time.sleep(2)
    raise RuntimeFailure("服务启动失败", f"服务在 {timeout}s 内未通过健康检查",
                         logs=_logs(name))


def stop_service(service: dict[str, Any], language: str = "") -> dict[str, Any]:
    name = service.get("container") or ""
    logs = _logs(name) if name else ""
    if name:
        if language == "python":
            # coverage.py 依赖解释器正常退出写数据；SIGTERM 不会触发 atexit，使用 SIGINT。
            _run(["kill", "--signal", "INT", name], timeout=20, check=False)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and _container_running(name):
                time.sleep(0.5)
        else:
            _run(["stop", "--time", "20", name], timeout=40, check=False)
    return {"logs": logs}


def collect_report(pid: str, target: dict[str, Any], service: dict[str, Any],
                   run_id: str, report: Callable[..., None] | None = None) -> dict[str, Any]:
    name = service["container"]
    language = target["language"]
    tmp = Path(tempfile.mkdtemp(prefix="astcov-report-", dir=_work_root()))
    if report:
        report(78, "采集覆盖率报告")
    try:
        if language == "java":
            exec_path = tmp / "jacoco.exec"
            proc = _run(["cp", f"{name}:/coverage/jacoco.exec", str(exec_path)], timeout=60, check=False)
            if proc.returncode or not exec_path.is_file():
                raise RuntimeFailure("采集失败", "没有找到 JaCoCo 执行数据",
                                     logs=_tail(proc.stderr))
            classes = tmp / "classes"
            class_rel = str(target.get("classFilesPath") or "").strip("/")
            proc = _run(["cp", f"{name}:/{class_rel}", str(classes)], timeout=120, check=False)
            if proc.returncode or not classes.exists():
                raise RuntimeFailure("采集失败", f"无法复制类文件目录：{target.get('classFilesPath')}",
                                     logs=_tail(proc.stderr))
            agent, cli = _ensure_jacoco()
            outdir = tmp / "out"
            outdir.mkdir()
            proc = _run(["run", "--rm", "--network", "none",
                         "-v", f"{classes}:/classes:ro", "-v", f"{exec_path}:/coverage/jacoco.exec:ro",
                         "-v", f"{outdir}:/out", "-v", f"{agent}:/opt/coverage/jacocoagent.jar:ro",
                         "-v", f"{cli}:/opt/coverage/jacococli.jar:ro",
                         "--entrypoint", "java", service["image"], "-jar", "/opt/coverage/jacococli.jar",
                         "report", "/coverage/jacoco.exec", "--classfiles", "/classes",
                         "--xml", "/out/jacoco.xml"], timeout=180, check=False)
            xml = outdir / "jacoco.xml"
            if proc.returncode or not xml.is_file():
                raise RuntimeFailure("采集失败", "JaCoCo XML 生成失败", logs=_tail(proc.stderr or proc.stdout))
            return {"format": "jacoco-xml", "text": xml.read_text(encoding="utf-8", errors="ignore"),
                    "probe": service.get("probe") or {}}
        volume = service.get("_volume")
        outdir = tmp / "out"
        outdir.mkdir()
        proc = _run(["run", "--rm", "--network", "none",
                     "-v", f"{volume}:/coverage", "-v", f"{outdir}:/out",
                     "--entrypoint", "python", service["image"], "-m", "coverage", "json",
                     "-o", "/out/coverage.json", "--data-file=/coverage/.coverage"],
                    timeout=180, check=False)
        data = outdir / "coverage.json"
        if proc.returncode or not data.is_file():
            raise RuntimeFailure("采集失败", "coverage.py JSON 生成失败", logs=_tail(proc.stderr or proc.stdout))
        return {"format": "coverage-json", "text": data.read_text(encoding="utf-8", errors="ignore"),
                "probe": service.get("probe") or {}}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cleanup(run_id: str, *, containers: list[str] | None = None, network: str = "",
            volume: str = "") -> dict[str, Any]:
    errors: list[str] = []
    for name in containers or []:
        proc = _run(["rm", "-f", name], timeout=30, check=False)
        if proc.returncode and "No such" not in (proc.stderr or ""):
            errors.append(_tail(proc.stderr, 300))
    if network:
        proc = _run(["network", "rm", network], timeout=30, check=False)
        if proc.returncode and "No such" not in (proc.stderr or ""):
            errors.append(_tail(proc.stderr, 300))
    if volume:
        proc = _run(["volume", "rm", "-f", volume], timeout=30, check=False)
        # 一次性报告容器退出后 Docker 可能短暂仍占用卷，重试几次再判定失败。
        for _ in range(5):
            if proc.returncode == 0 or "No such" in (proc.stderr or ""):
                break
            if "in use" not in (proc.stderr or ""):
                break
            time.sleep(1)
            proc = _run(["volume", "rm", "-f", volume], timeout=30, check=False)
        if proc.returncode and "No such" not in (proc.stderr or ""):
            errors.append(_tail(proc.stderr, 300))
    return {"status": "ok" if not errors else "failed", "error": "；".join(errors)}


def _created_epoch(kind: str, resource_id: str) -> float:
    template = "{{.Created}}" if kind != "volume" else "{{.CreatedAt}}"
    proc = _run([kind, "inspect", resource_id, "-f", template], timeout=10, check=False)
    if proc.returncode:
        return 0.0
    raw = (proc.stdout or "").strip()
    try:
        from datetime import datetime
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        try:
            # 兼容 volume 的 "2026-..." / network 的 RFC3339 变体
            return datetime.fromisoformat(raw[:19]).timestamp()
        except Exception:  # noqa: BLE001
            return 0.0


def cleanup_orphans(min_age_seconds: int | None = None) -> dict[str, Any]:
    """清理异常退出遗留的带标签资源；只清理超过宽限期的对象，避免误杀活跃运行。

    后端守护进程可能周期性重启；启动清理不能删除刚启动的测试/覆盖率容器。
    默认 15 分钟宽限期，可用 AST_COVERAGE_ORPHAN_AGE_SECONDS 覆盖。
    """
    if min_age_seconds is None:
        try:
            min_age_seconds = int(os.getenv("AST_COVERAGE_ORPHAN_AGE_SECONDS", "900"))
        except ValueError:
            min_age_seconds = 900
    min_age_seconds = max(0, int(min_age_seconds))
    now = time.time()
    removed = {"containers": 0, "networks": 0, "volumes": 0, "skippedActive": 0, "errors": []}

    def old_enough(kind: str, resource_id: str) -> bool:
        if min_age_seconds == 0:
            return True
        created = _created_epoch(kind, resource_id)
        if created <= 0:
            return False  # 无法确认年龄时不清理，优先保护活跃资源
        if now - created < min_age_seconds:
            removed["skippedActive"] += 1
            return False
        return True

    try:
        ps = _run(["ps", "-aq", "--filter", f"label={LABEL_RUN}"], timeout=20, check=False)
        for cid in (ps.stdout or "").split():
            if not old_enough("container", cid):
                continue
            proc = _run(["rm", "-f", cid], timeout=20, check=False)
            if proc.returncode:
                removed["errors"].append(_tail(proc.stderr, 200))
            else:
                removed["containers"] += 1
        nets = _run(["network", "ls", "-q", "--filter", f"label={LABEL_RUN}"], timeout=20, check=False)
        for nid in (nets.stdout or "").split():
            if not old_enough("network", nid):
                continue
            proc = _run(["network", "rm", nid], timeout=20, check=False)
            if proc.returncode:
                removed["errors"].append(_tail(proc.stderr, 200))
            else:
                removed["networks"] += 1
        vols = _run(["volume", "ls", "-q", "--filter", f"label={LABEL_RUN}"], timeout=20, check=False)
        for vid in (vols.stdout or "").split():
            if not old_enough("volume", vid):
                continue
            proc = _run(["volume", "rm", "-f", vid], timeout=20, check=False)
            if proc.returncode:
                removed["errors"].append(_tail(proc.stderr, 200))
            else:
                removed["volumes"] += 1
    except Exception as exc:  # noqa: BLE001
        removed["errors"].append(f"{type(exc).__name__}: {exc}")
    return removed
