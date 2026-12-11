"""中间件真实校验：Redis（内置 RESP）、RabbitMQ（pika）、Kafka（kafka-python）。

设计边界：
- 连接信息来自项目环境台账的 credentials（redisUrl / mqType / mqUrl / mqUser / mqPass）；
- 未配置连接或客户端缺失时返回「未执行」，由运行评审决定是否降级（必检 → 无法执行）；
- 只做读操作：Redis GET/HGET/TTL/EXISTS，RabbitMQ passive declare + basic_get，Kafka list_topics + 末条消息读取。
"""
from __future__ import annotations

import socket
import ssl
from typing import Any
from urllib.parse import unquote, urlparse


def _compare(actual: Any, expected: str, *, numeric: bool = False) -> bool:
    exp = str(expected or "").strip()
    if not exp:
        return False
    text = "" if actual is None else str(actual)
    if exp in ("非空", "non_empty"):
        return text not in ("", "None", "null", "[]", "{}")
    if exp in ("空", "empty"):
        return text in ("", "None", "null", "[]", "{}")
    if exp.startswith("包含:"):
        return exp[3:] in text
    if exp.startswith(">="):
        return _num(text) >= _num(exp[2:])
    if exp.startswith("<="):
        return _num(text) <= _num(exp[2:])
    if exp.startswith(">") and not exp.startswith(">="):
        return _num(text) > _num(exp[1:])
    if exp.startswith("<") and not exp.startswith("<="):
        return _num(text) < _num(exp[1:])
    if numeric:
        return _num(text) == _num(exp)
    return text == exp


def _num(value: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _result(*, check: dict[str, Any], status: str, actual: Any = None, note: str = "") -> dict[str, Any]:
    return {
        "type": str(check.get("type") or ""),
        "target": str(check.get("target") or ""),
        "command": str(check.get("command") or ""),
        "expected": str(check.get("expectation") or ""),
        "actual": "" if actual is None else str(actual),
        "status": status,
        "note": note,
        "required": bool(check.get("required")),
    }


# ---------------------------------------------------------------- Redis（RESP 协议）
def _redis_parts(url: str) -> tuple[str, int, int, str, str, bool]:
    parsed = urlparse(url)
    if parsed.scheme not in ("redis", "rediss"):
        raise ValueError("Redis 连接必须是 redis:// 或 rediss://")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 6379
    db = int((parsed.path or "/0").strip("/") or 0)
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    return host, port, db, username, password, parsed.scheme == "rediss"


def _read_reply(stream) -> Any:
    line = stream.readline()
    if not line:
        raise ConnectionError("Redis 连接已关闭")
    prefix, body = line[:1], line[1:].rstrip(b"\r\n")
    if prefix == b"+":
        return body.decode("utf-8", "replace")
    if prefix == b"-":
        raise RuntimeError(body.decode("utf-8", "replace"))
    if prefix == b":":
        return int(body)
    if prefix == b"$":
        size = int(body)
        if size == -1:
            return None
        data = stream.read(size)
        stream.read(2)
        return data.decode("utf-8", "replace")
    if prefix == b"*":
        size = int(body)
        if size == -1:
            return None
        return [_read_reply(stream) for _ in range(size)]
    raise RuntimeError(f"无法解析 Redis 响应：{line[:40]!r}")


def _redis_send(sock, *args: str) -> None:
    payload = f"*{len(args)}\r\n".encode()
    for arg in args:
        raw = str(arg).encode()
        payload += f"${len(raw)}\r\n".encode() + raw + b"\r\n"
    sock.sendall(payload)


def _redis_command(url: str, *args: str) -> Any:
    host, port, db, username, password, use_tls = _redis_parts(url)
    raw = socket.create_connection((host, port), timeout=5)
    if use_tls:
        raw = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
    with raw:
        stream = raw.makefile("rb")
        try:
            if password:
                auth_args = ("AUTH", username, password) if username else ("AUTH", password)
                _redis_send(raw, *auth_args)
                _read_reply(stream)
            if db:
                _redis_send(raw, "SELECT", str(db))
                _read_reply(stream)
            _redis_send(raw, *args)
            return _read_reply(stream)
        finally:
            stream.close()


def run_redis_check(check: dict[str, Any], env: Any) -> dict[str, Any]:
    if not getattr(env, "redis_url", ""):
        return _result(check=check, status="未执行", note="环境未配置 Redis 连接（redisUrl）")
    command = str(check.get("command") or "GET").upper()
    target = str(check.get("target") or "")
    try:
        if command == "GET":
            actual = _redis_command(env.redis_url, "GET", target)
            numeric = False
        elif command == "HGET":
            field = str(check.get("field") or "")
            if not field:
                return _result(check=check, status="错误", note="HGET 需要填写 field")
            actual = _redis_command(env.redis_url, "HGET", target, field)
            numeric = False
        elif command == "TTL":
            actual = _redis_command(env.redis_url, "TTL", target)
            numeric = True
        elif command == "EXISTS":
            actual = _redis_command(env.redis_url, "EXISTS", target)
            numeric = True
        else:
            return _result(check=check, status="错误", note=f"不支持的 Redis 命令：{command}")
        passed = _compare(actual, str(check.get("expectation") or ""), numeric=numeric)
        return _result(check=check, status="通过" if passed else "失败", actual=actual)
    except Exception as exc:  # noqa: BLE001 —— 校验失败属于结论
        return _result(check=check, status="错误", note=f"{type(exc).__name__}: {exc}"[:300])


# ---------------------------------------------------------------- MQ
def _mq_kind(env: Any) -> str:
    kind = str(getattr(env, "mq_type", "") or "").lower()
    if kind:
        return kind
    url = str(getattr(env, "mq_url", "") or "").lower()
    if url.startswith("amqp"):
        return "rabbitmq"
    if url.startswith("kafka"):
        return "kafka"
    return ""


def _kafka_servers(env: Any) -> str:
    url = str(getattr(env, "mq_url", "") or "")
    if url.startswith("kafka://"):
        url = url[len("kafka://"):]
    return url


def _rabbit_check(check: dict[str, Any], env: Any) -> dict[str, Any]:
    try:
        import pika
    except Exception:  # noqa: BLE001 —— 依赖缺失属于未执行
        return _result(check=check, status="未执行", note="未安装 pika，无法连接 RabbitMQ")
    url = str(getattr(env, "mq_url", "") or "")
    if not url:
        return _result(check=check, status="未执行", note="环境未配置 MQ 地址（mqUrl）")
    command = str(check.get("command") or "断言存在")
    target = str(check.get("target") or "")
    try:
        params = pika.URLParameters(url)
        user = str(getattr(env, "mq_user", "") or "")
        if user:
            params.credentials = pika.PlainCredentials(user, str(getattr(env, "mq_pass", "") or ""))
        connection = pika.BlockingConnection(params)
        channel = connection.channel()
        try:
            if command in ("断言存在", "断言数量"):
                try:
                    declared = channel.queue_declare(queue=target, passive=True)
                except Exception as exc:  # noqa: BLE001
                    return _result(check=check, status="失败", actual="队列不存在", note=str(exc)[:200])
                count = int(declared.method.message_count)
                if command == "断言存在":
                    return _result(check=check, status="通过", actual=f"{count} 条消息")
                passed = _compare(count, str(check.get("expectation") or ""), numeric=True)
                return _result(check=check, status="通过" if passed else "失败", actual=count)
            if command == "消费一条":
                method, _props, body = channel.basic_get(queue=target, auto_ack=True)
                if method is None:
                    return _result(check=check, status="失败", actual="无消息", note="队列中没有可消费消息")
                actual = body.decode("utf-8", "replace")
                passed = _compare(actual, str(check.get("expectation") or ""))
                return _result(check=check, status="通过" if passed else "失败", actual=actual[:500])
            return _result(check=check, status="错误", note=f"不支持的 MQ 命令：{command}")
        finally:
            connection.close()
    except Exception as exc:  # noqa: BLE001
        return _result(check=check, status="错误", note=f"{type(exc).__name__}: {exc}"[:300])


def _kafka_check(check: dict[str, Any], env: Any) -> dict[str, Any]:
    try:
        from kafka import KafkaConsumer, TopicPartition
        from kafka.admin import KafkaAdminClient
    except Exception:  # noqa: BLE001
        return _result(check=check, status="未执行", note="未安装 kafka-python，无法连接 Kafka")
    servers = _kafka_servers(env)
    if not servers:
        return _result(check=check, status="未执行", note="环境未配置 MQ 地址（mqUrl）")
    command = str(check.get("command") or "断言存在")
    target = str(check.get("target") or "")
    user = str(getattr(env, "mq_user", "") or "")
    common: dict[str, Any] = {"bootstrap_servers": servers, "request_timeout_ms": 6000}
    if user:
        common.update({
            "sasl_plain_username": user,
            "sasl_plain_password": str(getattr(env, "mq_pass", "") or ""),
            "security_protocol": "SASL_PLAINTEXT",
        })
    try:
        if command == "断言存在":
            admin = KafkaAdminClient(client_id="aitp-middleware-check", **common)
            try:
                topics = admin.list_topics()
            finally:
                admin.close()
            passed = target in topics
            return _result(check=check, status="通过" if passed else "失败",
                           actual="存在" if passed else "不存在")
        if command == "断言数量":
            return _result(check=check, status="未执行", note="Kafka 暂不支持消息数量断言")
        if command == "消费一条":
            consumer = KafkaConsumer(
                consumer_timeout_ms=6000, auto_offset_reset="latest",
                enable_auto_commit=False, client_id="aitp-middleware-check", **common,
            )
            try:
                partition = TopicPartition(target, 0)
                consumer.assign([partition])
                end = consumer.end_offsets([partition]).get(partition, 0)
                if end <= 0:
                    return _result(check=check, status="失败", actual="无消息", note="分区没有消息")
                consumer.seek(partition, max(0, end - 1))
                records = [record for batch in consumer.poll(timeout_ms=4000).values() for record in batch]
                if not records:
                    return _result(check=check, status="失败", actual="无消息", note="未读取到消息")
                actual = records[0].value.decode("utf-8", "replace") if records[0].value else ""
                passed = _compare(actual, str(check.get("expectation") or ""))
                return _result(check=check, status="通过" if passed else "失败", actual=actual[:500])
            finally:
                consumer.close()
        return _result(check=check, status="错误", note=f"不支持的 MQ 命令：{command}")
    except Exception as exc:  # noqa: BLE001
        return _result(check=check, status="错误", note=f"{type(exc).__name__}: {exc}"[:300])


def run_checks(env: Any, case: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for check in case.get("middlewareChecks") or []:
        if not isinstance(check, dict) or not check.get("enabled", True):
            continue
        check_type = str(check.get("type") or "").lower()
        if check_type == "redis":
            results.append(run_redis_check(check, env))
        elif check_type == "mq":
            kind = _mq_kind(env)
            if kind == "rabbitmq":
                results.append(_rabbit_check(check, env))
            elif kind == "kafka":
                results.append(_kafka_check(check, env))
            else:
                results.append(_result(check=check, status="未执行", note="环境未配置 MQ 类型（rabbitmq / kafka）"))
    return results
