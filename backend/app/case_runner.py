"""用例运行引擎：把用例真正打到目标后端上执行。

目标环境（地基一 W2）：base_url 与两类身份的凭证通过 ``Env`` 注入，
由 ``environments.get_env(pid)`` 按项目解析（凭证加密存储）；
缺省回落到 ``DEMO_ENV``（shang-pivot 演示环境 127.0.0.1:8086，待地基三环境台账上线后移除）。

双身份体系（与 verify_cases_sample.py 口径一致）：
  管理端 /admin/**  → admin 账号密码登录
  C 端    /api/**   → 手机号 + 验证码登录

判定口径（三要素）：
  协议层 HTTP 状态码；业务层响应 code（0 成功 / 非 0 失败）；数据层 data 非空。
预期从用例 expected 文本解析：HTTP 200 / HTTP 4xx / 业务码为 0 / 业务码非 0。

安全策略：GET/POST/PUT 真实执行；DELETE 为保护演示库默认跳过（可 force）。
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, unquote
from typing import Any

TIMEOUT = 8

CODE_HINTS = {  # 业务词条 → 数值（领域词典）
    "SUCCESS": 0, "UNAUTHORIZED": 40100, "FORBIDDEN": 40300, "NOT_FOUND": 40400,
}


@dataclass(frozen=True)
class Env:
    """被测目标环境：地址 + 双身份凭证。"""

    base_url: str
    admin_user: str
    admin_pass: str
    c_phone: str
    c_sms: str
    db_url: str = ""  # 落库校验用的只读库连接（环境台账 credentials.dbUrl）
    redis_url: str = ""  # Redis 校验连接（credentials.redisUrl）
    mq_type: str = ""  # rabbitmq / kafka（credentials.mqType）
    mq_url: str = ""  # AMQP / Kafka bootstrap 地址（credentials.mqUrl）
    mq_user: str = ""
    mq_pass: str = ""
    credential_error: str = ""  # 凭证解密/读取失败原因：DB 校验将不可用，运行结论需据此降级


# 演示环境默认值（shang-pivot 演示库种子账号）。仅作未配置环境时的回落，
# 地基三环境台账上线后应移除该默认值并强制显式配置。
DEMO_ENV = Env(
    base_url="http://127.0.0.1:8086",
    admin_user="admin",
    admin_pass="Admin@123",
    c_phone="13800000001",
    c_sms="123456",
)


# ---------------------------------------------------------------- HTTP 基础
def _encode_query(query: str) -> str:
    """查询串按 UTF-8 编码，避免中文/变量值导致 urllib 的 ascii 编码错误。"""
    raw = str(query or "")
    if not raw:
        return raw
    prefix = "?" if raw.startswith("?") else ""
    pairs: list[str] = []
    for pair in raw.lstrip("?").split("&"):
        if not pair:
            continue
        key, sep, value = pair.partition("=")
        pairs.append(f"{quote(unquote(key), safe='[]')}={quote(unquote(value), safe='')}" if sep
                     else quote(pair, safe=""))
    return prefix + "&".join(pairs)


def _call(method: str, path: str, token: str = "", body: dict | None = None,
          query: str = "", env: Env = DEMO_ENV,
          extra_headers: dict[str, str] | None = None,
          timeout: float | None = None) -> tuple[int, dict, dict[str, str]]:
    """真实调用目标环境。返回 (状态码, 响应体 dict, 响应头 dict)。"""
    url = f"{env.base_url}{path}{_encode_query(query)}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    for k, v in (extra_headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as r:
            text = r.read().decode("utf-8", "ignore")
            headers = {k.lower(): v for k, v in r.headers.items()}
            return r.status, json.loads(text) if text.startswith("{") else {}, headers
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "ignore")
        headers = {k.lower(): v for k, v in (e.headers or {}).items()}
        try:
            return e.code, json.loads(text), headers
        except Exception:
            return e.code, {}, headers
    except Exception as e:  # 连接失败等
        return -1, {"msg": str(e)}, {}


# ---------------------------------------------------------------- 身份
class _Tokens:
    """按环境惰性登录并缓存两类身份的 JWT（键：环境 + 身份）。"""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, str], str] = {}
        self._lock = threading.RLock()

    def admin(self, env: Env = DEMO_ENV) -> str:
        key = (env.base_url, "admin")
        with self._lock:
            if not self._cache.get(key):
                _, d, _h = _call("POST", "/admin/auth/login",
                             body={"username": env.admin_user, "password": env.admin_pass}, env=env)
                self._cache[key] = self._extract(d)
            return self._cache[key]

    def c(self, env: Env = DEMO_ENV) -> str:
        key = (env.base_url, "customer")
        with self._lock:
            if not self._cache.get(key):
                _, d, _h = _call("POST", "/api/auth/login",
                             body={"phone": env.c_phone, "code": env.c_sms, "clientType": "web"}, env=env)
                self._cache[key] = self._extract(d)
            return self._cache[key]

    def invalidate(self, path: str, env: Env = DEMO_ENV) -> None:
        with self._lock:
            self._cache.pop((env.base_url, "admin" if not path.startswith("/api/") else "customer"), None)

    @staticmethod
    def _extract(d: dict) -> str:
        data = d.get("data") or {}
        if isinstance(data, dict):
            return str(data.get("accessToken") or data.get("token") or "")
        return ""

    def for_path(self, path: str, env: Env = DEMO_ENV) -> str:
        return self.c(env) if path.startswith("/api/") else self.admin(env)


TOKENS = _Tokens()


# ---------------------------------------------------------------- 预期解析
# ---------------------------------------------------------------- 断言引擎（分层，规范 §5）
_SENSITIVE = re.compile(r"(password|passwd|token|secret)", re.I)
_PHONE_KEY = re.compile(r"(phone|mobile)", re.I)


def mask_value(value, key: str = ""):
    """日志/证据脱敏：token/密码整值打码；手机号保留前后位（规范：敏感数据自动脱敏）。"""
    if isinstance(value, dict):
        return {k: mask_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_value(v, key) for v in value]
    if isinstance(value, str):
        if _PHONE_KEY.search(key) and re.fullmatch(r"1\d{9}", value):
            return value[:3] + "****" + value[-4:]
        if _SENSITIVE.search(key):
            return "****"
        if re.fullmatch(r"1\d{10}", value):
            return value[:3] + "****" + value[-4:]
        if len(value) > 24 and re.fullmatch(r"[A-Za-z0-9._\-]+", value):
            return value[:6] + "****"
    return value


def json_path(data, expr: str):
    """极简 JSONPath：$.a.b[0].c 与 $.a.b.0.c（裸数字段，与 db_check._dig 口径一致）。"""
    cur = data
    for part in expr.removeprefix("$.").split("."):
        # 裸数字段：数组下标（data.items.0.id）
        if part.isdigit() and isinstance(cur, (list, tuple)):
            i = int(part)
            if i >= len(cur):
                return _MISSING
            cur = cur[i]
            continue
        m = re.match(r"^([^\[\]]+)(?:\[(\d+)\])?$", part)
        if not m:
            return _MISSING
        key, idx = m.group(1), m.group(2)
        if not isinstance(cur, dict) or key not in cur:
            return _MISSING
        cur = cur[key]
        if idx is not None:
            if not isinstance(cur, list) or int(idx) >= len(cur):
                return _MISSING
            cur = cur[int(idx)]
    return cur


def json_path_values(data, expr: str) -> list:
    """带通配的 JSONPath 取值：支持 $.data[*].id / $.data.records[*].id / $.data[0].id。"""
    path = str(expr or "").strip()
    if path.startswith("$"):
        path = path[1:]
    path = path.lstrip(".")
    if not path:
        return [data]
    current = [data]
    for token in re.findall(r"\[[^\]]*\]|[^.\[\]]+", path):
        nxt: list = []
        if token == "[*]":
            for item in current:
                if isinstance(item, list):
                    nxt.extend(item)
                elif isinstance(item, dict):
                    nxt.extend(item.values())
            current = nxt
            continue
        indexed = re.fullmatch(r"\[(\d+)\]", token)
        if indexed:
            index = int(indexed.group(1))
            for item in current:
                if isinstance(item, (list, tuple)) and index < len(item):
                    nxt.append(item[index])
            current = nxt
            continue
        if token.startswith("["):
            return []
        for item in current:
            if isinstance(item, dict) and token in item:
                nxt.append(item[token])
            elif token.isdigit() and isinstance(item, (list, tuple)):
                index = int(token)
                if index < len(item):
                    nxt.append(item[index])
        current = nxt
    return current


class _Missing:
    def __repr__(self) -> str:
        return "<不存在>"


_MISSING = _Missing()


def evaluate_assertions(assertions: list[dict], status: int, headers: dict[str, str],
                        resp: dict, elapsed_ms: int, status_text: str = "") -> list[dict]:
    """逐条断言判定（规范 §5 分层）：返回 [{type, expression, expected, actual, pass}]。"""
    results = []
    for a in assertions:
        kind = str(a.get("type", ""))
        expr = str(a.get("expression", "") or "")
        expected = str(a.get("expected", "") or "")
        actual: object = ""
        ok = False
        if kind == "状态码":
            actual = str(status)
            ok = str(status) == expected
        elif kind == "JSONPath":
            v = json_path(resp, expr)
            actual = "<不存在>" if v is _MISSING else str(v)
            ok = (v is not _MISSING) and str(v) == expected
        elif kind == "gRPC状态":
            actual = status_text or str(status)
            ok = expected.upper() in actual.upper() or expected == str(status)
        elif kind == "Thrift状态":
            actual = status_text or str(status)
            ok = expected.upper() == actual.upper()
        elif kind == "Dubbo状态":
            actual = status_text or str(status)
            ok = expected.upper() == actual.upper()
        elif kind == "消息数量":
            actual = len(resp.get("messages") or []) if isinstance(resp, dict) else 0
            ok = str(actual) == expected
        elif kind == "响应包含":
            values: list = []
            for candidate in str(expr or "").split("|"):
                if candidate.strip():
                    values.extend(json_path_values(resp, candidate.strip()))
            rendered = [item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
                        for item in values]
            matched = [item for item in rendered if expected and expected in item]
            actual = "；".join((matched or rendered)[:5]) if rendered else "<不存在>"
            ok = bool(matched)
        elif kind == "响应字段存在":
            v = json_path(resp, expr)
            actual = "<不存在>" if v is _MISSING else "存在"
            ok = v is not _MISSING and (expected != "非空" or v not in (None, "", []))
        elif kind == "响应头包含":
            actual = headers.get(expr.lower(), "<无该响应头>")
            ok = expected.lower() in str(actual).lower()
        elif kind == "被拒绝":
            # 规范 §5：参数错误可能是 400+40000，也可能是 HTTP 200 + 业务错误码
            code_v = resp.get("code")
            rejected = (400 <= status < 500) or (status == 200 and str(code_v) not in ("0", "None"))
            actual = f"HTTP {status} code={code_v}"
            ok = rejected
        elif kind == "响应体包含":
            body_text = json.dumps(resp, ensure_ascii=False)
            actual = body_text[:120]
            ok = expected in body_text
        elif kind == "响应时间":
            limit = int("".join(ch for ch in expected if ch.isdigit()) or "500")
            actual = f"{elapsed_ms}ms"
            ok = elapsed_ms < limit
        results.append({"type": kind, "expression": expr, "expected": expected,
                        "actual": str(actual), "pass": ok})
    return results


def parse_expectation(expected: str) -> dict:
    """从预期文本提取机器可判定条件（支持精确 HTTP 状态码与精确业务码）。"""
    exp: dict[str, Any] = {"http": None, "code": None, "codeExact": None, "dataNonEmpty": None}
    if not expected:
        return exp
    m = re.search(r"HTTP\s*(\d{3})", expected)
    if m:
        exp["http"] = int(m.group(1))
    elif re.search(r"HTTP\s*4xx|4xx", expected):
        exp["http"] = "4xx"
    elif re.search(r"HTTP\s*2xx|2xx", expected):
        exp["http"] = "2xx"
    # 精确业务码优先：「业务码为 50000」「code=50000」；0 仍走通用成功码规则。
    exact = re.search(r"(?:业务码|code)\s*(?:为|=|是|:)?\s*(-?\d{1,6})(?!\d)", expected, re.I)
    if exact:
        value = int(exact.group(1))
        if value == 0:
            exp["code"] = 0
        else:
            exp["codeExact"] = value
    elif re.search(r"业务码为?0|业务码.{0,4}为\s*0|code\s*=?\s*0(?!0)", expected):
        exp["code"] = 0
    elif re.search(r"业务码非?0|业务码.{0,6}非\s*0|非\s*0", expected):
        exp["code"] = "nonzero"
    if re.search(r"data.{0,6}非空|返回.{0,8}(数据|列表|记录)", expected):
        exp["dataNonEmpty"] = True
    return exp


def _judge(exp_http: Any, exp_code: Any, exp_data: Any, status: int, body: dict,
           exp_code_exact: int | None = None) -> tuple[bool, str]:
    """返回 (通过, 不通过原因)。"""
    actual_code = body.get("code")
    if exp_http is not None:
        if exp_http == "4xx":
            if not (400 <= status < 500 or (isinstance(actual_code, int) and 40000 <= actual_code < 50000)):
                return False, f"预期 4xx 类拒绝，实际 HTTP={status}/code={actual_code}"
        elif exp_http == "2xx":
            if not (200 <= status < 300):
                return False, f"预期 2xx，实际 HTTP={status}"
        elif status != exp_http:
            return False, f"预期 HTTP={exp_http}，实际 HTTP={status}"
    if exp_code_exact is not None:
        if actual_code != exp_code_exact:
            return False, f"预期业务码 {exp_code_exact}，实际 code={actual_code}/msg={str(body.get('msg'))[:40]}"
    elif exp_code == 0:
        if actual_code != 0:
            return False, f"预期业务码 0，实际 code={actual_code}/msg={str(body.get('msg'))[:40]}"
        if exp_data and not body.get("data"):
            return False, "预期返回非空数据，实际 data 为空"
    elif exp_code == "nonzero":
        if actual_code in (0, None) and status < 400:
            return False, f"预期失败（业务码非 0），实际 HTTP={status}/code={actual_code}"
    return True, ""


# ---------------------------------------------------------------- 运行结论评审
def _has_db_check(case: dict) -> bool:
    """用例是否声明了应执行的 DB 落库校验 SQL（说明性文字不算）。"""
    sql = str(case.get("dbCheck") or "").strip()
    return bool(re.match(r"^(select|with)\b", sql, re.I))


def review_run(case: dict, *, env: Env, status: int, verdict: str, detail: str,
               db_full: dict | None, request_ok: bool = True,
               middleware_results: list[dict] | None = None) -> dict:
    """对自动化运行结果做二次评审，给出可信结论，杜绝「假通过」。

    规则（任一命中即降级，不再以协议层「通过」作为最终结论）：
      1. 请求未成功（status<0）：无法执行；
      2. 用例声明 DB 校验 SQL，但环境凭证解密失败/未配 dbUrl 导致校验未执行：无法执行；
         —— 这是最典型的假通过：HTTP 200 + code=0，但根本没查库证明落库。
      3. DB 校验执行了但查询失败：无法执行；
      4. DB 校验执行了、行数为 0：不符（落库断言本身 pass=False，已在断言里体现，这里固化结论）；
      5. 其他：沿用协议层判定。

    返回 {verdict, detail, checkpoints:[{layer,status,note}], needsAttention}。
    """
    checkpoints: list[dict] = [{
        "layer": "协议层",
        "status": "通过" if status > 0 and verdict == "通过" else ("失败" if status < 0 else verdict),
        "note": f"HTTP {status}",
    }]
    final = verdict
    reason = ""
    needs_attention = False

    if status < 0 or not request_ok:
        final = "无法执行"
        reason = f"请求未成功：{detail or f'HTTP {status}'}"
    elif _has_db_check(case):
        layer = {"layer": "落库校验", "status": "待执行", "note": ""}
        if db_full is None:
            # 用例要求查库，但没有结果：区分「未配置 dbUrl」与「凭证解密失败」
            cred_err = getattr(env, "credential_error", "") or ""
            reason = (cred_err or "环境未配置只读库连接 dbUrl，DB 落库校验未执行") + \
                     "；HTTP 200 仅证明接口受理，不能证明数据落库，判定为无法执行（非通过）"
            final = "无法执行"
            needs_attention = True
            layer["status"] = "未执行"
            layer["note"] = cred_err or "未配置 dbUrl"
        elif not db_full.get("ok"):
            reason = f"DB 校验查询失败：{str(db_full.get('error'))[:120]}"
            final = "无法执行"
            needs_attention = True
            layer["status"] = "失败"
            layer["note"] = str(db_full.get("error"))[:160]
        elif (db_full.get("rowCount") or 0) < 1:
            reason = f"DB 校验查询成功但命中 0 行（HTTP {status}）：未查到落库记录，判定为不符"
            final = "不符"
            needs_attention = True
            layer["status"] = "失败"
            layer["note"] = "查询命中 0 行"
        else:
            layer["status"] = "通过"
            layer["note"] = f"命中 {db_full.get('rowCount')} 行"
        failed_fields = [a for a in ((db_full or {}).get("fieldAssertions") or []) if not a.get("pass")]
        if failed_fields and layer["status"] == "通过":
            layer["status"] = "失败"
            layer["note"] = "；".join(
                f"{a.get('type')} 期望 {a.get('expected')} 实际 {a.get('actual')}" for a in failed_fields[:2])
            final = "不符"
            needs_attention = True
            reason = (reason + "；" if reason else "") + f"落库/数量校验未通过：{layer['note']}"
        checkpoints.append(layer)

    # Redis / MQ 中间件检查点：有执行结果时按真实结果判定；否则按配置透出「未执行」。
    if middleware_results is None:
        for check in case.get("middlewareChecks") or []:
            if not isinstance(check, dict) or not check.get("enabled", True):
                continue
            check_type = str(check.get("type") or "").lower()
            if check_type not in ("redis", "mq"):
                continue
            label = "Redis" if check_type == "redis" else "MQ"
            target = str(check.get("target") or "")
            expectation = str(check.get("expectation") or "")
            note = f"{target} → {expectation}".strip(" →")
            checkpoints.append({"layer": f"{label}校验", "status": "未执行", "note": note})
            if check.get("required"):
                final = "无法执行"
                needs_attention = True
                reason = (reason + "；" if reason else "") + \
                         f"{label} 校验 {target or '未指定目标'} 需要环境接入，未执行（非通过）"
    else:
        for result in middleware_results:
            label = "Redis" if result.get("type") == "redis" else "MQ"
            status_text = str(result.get("status") or "未执行")
            note = (f"{result.get('target') or ''} {result.get('command') or ''} "
                    f"期望 {result.get('expected') or '—'} 实际 {result.get('actual') or '—'}").strip()
            if result.get("note"):
                note += f"（{result['note']}）"
            checkpoints.append({"layer": f"{label}校验", "status": status_text, "note": note})
            if status_text == "失败":
                final = "不符"
                needs_attention = True
                reason = (reason + "；" if reason else "") + f"{label} 校验未通过：{note}"
            elif status_text == "错误":
                final = "无法执行"
                needs_attention = True
                reason = (reason + "；" if reason else "") + f"{label} 校验执行错误：{note}"
            elif status_text == "未执行" and result.get("required"):
                final = "无法执行"
                needs_attention = True
                reason = (reason + "；" if reason else "") + f"{label} 必检未执行：{note}"

    if needs_attention:
        checkpoints.append({"layer": "评审结论", "status": final, "note": reason})
        detail = (detail + "；" if detail else "") + reason
    return {"verdict": final, "detail": detail, "checkpoints": checkpoints,
            "needsAttention": needs_attention, "reviewer": "自动运行评审"}


# ---------------------------------------------------------------- 造数
def _probe_id(path: str, env: Env = DEMO_ENV) -> str:
    """把 {id} 换成真实样本：取最近一个无占位符的资源列表接口第一条记录 id。"""
    parent = path.rsplit("/", 1)[0]
    if "{" in parent:  # /admin/orders/{id}/ship → 探测 /admin/orders
        parent = re.sub(r"\{[^}]+\}.*$", "", parent).rstrip("/")
    token = TOKENS.for_path(parent, env)
    status, d, _h = _call("GET", parent, token, query="?page=1&size=1", env=env)
    if status != 200:
        return ""
    data = d.get("data")
    if isinstance(data, list):
        records = data[:1]      # 部分接口直接返回数组（非分页包装）
    elif isinstance(data, dict):
        records = data.get("records") or data.get("items") or []
    else:
        return ""
    if records and isinstance(records[0], dict):
        for key in ("id", "afterSaleId", "orderId", "spuId", "userId", "roleId", "permissionId"):
            if key in records[0]:
                return str(records[0][key])
    return ""


def _env_prefix(env: Env | None) -> str:
    """从环境 base_url 提取短标识，作为测试数据前缀（保证跨环境可区分）。"""
    if not env or not env.base_url:
        return "demo"
    host = re.sub(r"^https?://", "", env.base_url).split(":")[0].split(".")[0]
    return host or "demo"


def _unique_suffix() -> str:
    """生成时间戳后缀（纳秒级 + 短随机），保证同一次批量执行内也唯一。"""
    ns = time.time_ns()
    rand = ns % 100000
    return f"{time.strftime('%m%d%H%M%S')}-{ns % 1000000:06d}-{rand:05d}"


_SHORT_SEQ = 0  # 进程内递增序号：极短字段的后缀防碰撞


def _base36(n: int) -> str:
    """纳秒时间戳转 base36，短且词法有序，用作受限字段的唯一后缀。"""
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = alphabet[r] + out
    return out or "0"


def _norm_field(name: str) -> str:
    """camelCase / snake_case 归一，用于按字段名匹配 DB 列长度。"""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _field_max_length(field: dict | None, schema: dict | None) -> int | None:
    """推导字段长度上限：接口契约 maxLength / 描述中的 varchar(N) / DB 列 varchar(N)，取最小。

    DB 列长度由调用方（router）在 schema['fieldLimits'] 中按归一化字段名注入。
    无任何来源时返回 None（不限制）。
    """
    f = field or {}
    limits: list[int] = []
    for key in ("maxLength", "max_length", "length", "max"):
        v = f.get(key)
        if isinstance(v, int) and 0 < v < 10000:
            limits.append(v)
    text = f"{f.get('description') or ''} {f.get('type') or ''}"
    for pattern in (r"varchar\s*\(\s*(\d+)\s*\)", r"(?:长度|最多|不超过|最大)[^0-9]{0,6}(\d+)"):
        for m in re.finditer(pattern, text, re.I):
            limits.append(int(m.group(1)))
    db_limits = ((schema or {}).get("fieldLimits") or {})
    db_v = db_limits.get(_norm_field(f.get("name") or ""))
    if isinstance(db_v, int) and 0 < db_v < 10000:
        limits.append(db_v)
    return min(limits) if limits else None


def _unique_name(prefix: str, max_length: int | None) -> str:
    """生成唯一名称；有长度上限时逐级压缩，但始终保留环境前缀与唯一后缀。

    降级顺序：完整可读串 → 去中文修饰 → base36 纳秒 → 前缀缩写+唯一尾码。
    这样即使 varchar(8) 这类极短字段也能保持环境可区分 + 全局唯一。
    """
    ns = time.time_ns()
    readable = f"{time.strftime('%m%d%H%M%S')}-{ns % 1000000:06d}-{ns % 100000:05d}"
    full = f"{prefix}-测试数据-{readable}"
    if max_length is None or len(full) <= max_length:
        return full
    compact = f"{prefix}-{readable}"
    if len(compact) <= max_length:
        return compact
    short = f"{prefix}-{_base36(ns)}"
    if len(short) <= max_length:
        return short
    # 极短字段：用「纳秒高位 + 进程内递增序号」的 base36，末位足够分散，
    # 避免连续两次调用因时间戳低位未变而生成相同值（见 _SHORT_SEQ）。
    global _SHORT_SEQ
    _SHORT_SEQ = (_SHORT_SEQ + 1) % (36 ** 4)
    token = _base36((ns // 1000) % (36 ** 6) * (36 ** 4) + _SHORT_SEQ)
    tail = token[-max_length:]
    if prefix and max_length > 3:
        keep = min(len(prefix), max_length - 4)
        return f"{prefix[:keep]}-{tail}"[:max_length]
    return tail[:max_length]


def _sample_value(ftype: str, desc: str, name: str, env: Env | None = None,
                  *, field: dict | None = None, schema: dict | None = None) -> Any:
    """按字段类型/描述造一个合法值。

    name/title/nick 等业务名称字段带「环境前缀 + 时间戳后缀」，保证测试数据唯一，
    避免同名历史数据导致 DB 校验误命中旧记录（详见 db_check 落库回查）。
    若字段声明了长度上限（接口 maxLength / DB varchar(n)），自动压缩中间修饰词，
    保留环境前缀和唯一后缀（见 _unique_name）。
    """
    raw_type = str(ftype or "").strip()
    lower = raw_type.lower()
    lower_name = name.lower()
    # 结构化类型优先：按 JSON 类型造值，避免把 List/对象/时间塞成字符串导致反序列化 500
    if (lower.startswith(("list", "array", "set", "collection", "java.util.list", "java.util.set"))
            or lower.endswith("[]")):
        return []
    if "map" in lower or lower.startswith(("object", "jsonobject")):
        return {}
    if any(token in lower for token in ("offsetdatetime", "localdatetime", "timestamp", "instant", "datetime")):
        moment = datetime.now(timezone(timedelta(hours=8))) + timedelta(days=1)
        if "offsetdatetime" in lower or "timestamp" in lower:
            return moment.strftime("%Y-%m-%dT%H:%M:%S+08:00")
        if "instant" in lower:
            return moment.isoformat()
        return moment.strftime("%Y-%m-%dT%H:%M:%S")
    if "localdate" in lower or lower in ("date", "java.util.date"):
        return (date.today() + timedelta(days=1)).isoformat()
    if "localtime" in lower or lower in ("time", "java.time.localtime"):
        return "10:00:00"
    if lower in ("bigdecimal", "double", "float", "number", "decimal") or "decimal" in lower:
        return 1.0
    if lower in ("long", "integer", "int", "long", "bigint", "short", "int32", "int64"):
        return 1
    if lower in ("boolean", "bool"):
        return True
    if lower not in ("string", "char", "charsequence", "text", ""):
        # 自定义对象/枚举类名：给空对象，避免字符串反序列化失败
        return {}
    enums = re.findall(r"[A-Z][A-Z_]{2,}", desc or "")
    if enums and re.search(r"[:：]", desc or ""):
        return enums[0]
    if any(key in lower_name for key in ("name", "title", "nick")):
        limit = _field_max_length(field or {"name": name, "type": ftype, "description": desc}, schema)
        return _unique_name(_env_prefix(env), limit)
    if any(key in lower_name for key in ("url", "pic", "image", "video", "logo", "avatar")):
        return "https://example.com/test.png"
    if "email" in lower_name:
        return "test@example.com"
    if any(key in lower_name for key in ("phone", "mobile")):
        return "13800138000"
    return "test-case"


def attach_db_field_limits(schema: dict | None, project_id: str, db_session=None) -> dict | None:
    """把项目表结构中 varchar(N) 列长度注入 schema['fieldLimits']（归一化字段名 → N）。

    接口契约常不声明 maxLength，但 DB 列是 varchar(20)/varchar(32) 时超长会直接报 500，
    造成用例「假失败」。这里按字段名跨表取最小长度，作为造数时的硬上限。
    任何异常都降级为原 schema（长度信息缺失比阻断执行好）。
    """
    if not schema:
        return schema
    if db_session is None:
        from .db import SessionLocal
        ctx = SessionLocal()
    else:
        ctx = None
    session = ctx or db_session
    try:
        from sqlalchemy import select as _select
        from .trace_models import TraceTable
        rows = session.scalars(
            _select(TraceTable).where(TraceTable.project_id == project_id, TraceTable.status == "active")
        ).all()
        limits: dict[str, int] = {}
        for row in rows:
            for col in (row.columns or []):
                m = re.search(r"varchar\s*\(\s*(\d+)\s*\)", str(col.get("type") or ""), re.I)
                if not m:
                    continue
                key = _norm_field(str(col.get("name") or ""))
                n = int(m.group(1))
                if key and (key not in limits or n < limits[key]):
                    limits[key] = n
        if limits:
            return {**schema, "fieldLimits": limits}
        return schema
    except Exception:  # noqa: BLE001 —— 元数据查询失败不应阻断用例执行
        if ctx is not None:
            ctx.close()
        return schema
    finally:
        if ctx is not None:
            ctx.close()


def build_body(schema: dict | None, negative: bool, env: Env | None = None) -> dict:
    """从 trace_apis 的 bodyFields 构造请求体；negative=True 时构造缺参/非法体。"""
    fields = ((schema or {}).get("bodyFields")) or []
    if negative:
        return {}  # 缺失全部必填 → 触发参数校验
    body: dict[str, Any] = {}
    for f in fields:
        name = f.get("name") or ""
        if not f.get("required", False):
            continue
        body[name] = _sample_value(f.get("type", "String"), f.get("description", ""), name, env,
                                   field=f, schema=schema)
    return body


# ---------------------------------------------------------------- 样本探测（调试面板用）
def probe_sample(method: str, path: str, schema: dict | None, env: Env = DEMO_ENV) -> dict:
    """为调试面板生成真实样本：替换 {id} 占位、构造合法请求体、建议分页参数。

    只做探测与造数，不发起被测请求本身（探测内部会调一次父列表接口取样本 id）。
    """
    negative = False
    filled = path
    notes: list[str] = []
    if "{" in path:
        real = _probe_id(path, env)
        if real:
            filled = re.sub(r"\{[^}]+\}", real, path)
            notes.append(f"路径参数已替换为真实样本 id：{real}")
        else:
            notes.append("未能取到真实样本 id（父列表接口无数据），占位符保留待手动填写")
    query = ""
    if method == "GET" and re.search(
        r"/(orders|products|-sales|reviews|users|roles|logs|stocks|permissions|dict|depts|files|addresses|favorites)$", filled):
        query = "?page=1&size=5"
        notes.append("列表类接口自动附加分页参数")
    body = None
    if method in ("POST", "PUT", "PATCH"):
        body = build_body(schema, negative, env)
        if body:
            notes.append("请求体已按接口契约必填字段自动构造")
        else:
            notes.append("契约中无必填字段，请求体为空")
    auth = "customer" if path.startswith("/api/") else "admin"
    return {"filledPath": filled, "query": query, "body": body, "auth": auth, "notes": notes}


# ---------------------------------------------------------------- 主入口
def run_case(case: dict, schema_lookup=None, force: bool = False, env: Env | None = None,
             project_id: str | None = None, timeout: float | None = None) -> dict:
    """执行一条用例，返回运行报告。schema_lookup(path,method)->schema|None 由调用方注入。"""
    env = env or DEMO_ENV
    related = (case.get("relatedApi") or "").strip()
    if not related:
        return {"verdict": "不支持", "detail": "功能测试用例无被测接口，请使用人工执行并按步骤记录结果"}

    m = re.match(r"(GET|POST|PUT|DELETE|PATCH)\s+(\S+)", related)
    if not m:
        return {"verdict": "无法执行", "detail": f"被测接口格式无法解析：{related}"}
    method, path = m.group(1), m.group(2)
    template_path = path  # trace_apis 里存的是带 {id} 的模板，查契约用

    if method == "DELETE" and not force:
        return {"verdict": "跳过", "detail": "删除类写操作为保护演示数据默认不执行，可勾选「强制执行」后重跑"}

    # 占位符替换（记录实参供 DB 校验模板 {{path.xxx}} 使用）
    query = ""
    path_params: dict[str, str] = {}
    if "{" in path:
        real = _probe_id(path, env)
        if not real:
            return {"verdict": "无法执行", "detail": f"取不到 {path} 的样本 id（父列表无数据）"}
        names = re.findall(r"\{([^}]+)\}", template_path)
        for name in names:
            path_params[name] = real
        path = re.sub(r"\{[^}]+\}", real, path, count=1)
    if method == "GET" and re.search(r"/(orders|products|-sales|reviews|users|roles|logs|stocks|permissions|dict|depts|files|addresses|favorites)$", path):
        query = "?page=1&size=5"
    # 用例显式指定的 query（义务定向生成的分页边界用例）优先于默认探测
    if case.get("requestQuery"):
        query = "?" + str(case["requestQuery"]).lstrip("?")

    # 请求体：用例显式配置优先，否则按契约构造
    body = None
    if method in ("POST", "PUT", "PATCH"):
        explicit = case.get("requestBody")
        if explicit is not None:
            if isinstance(explicit, str):
                try:
                    body = json.loads(explicit) if explicit.strip() else None
                except json.JSONDecodeError:
                    body = explicit
            else:
                body = explicit
        else:
            negative = bool(re.search(r"缺失|缺少|缺省|未传|不传|非法|为空|空提交|超长|缺参", (case.get("title") or "") + (case.get("designMethod") or "")))
            schema = schema_lookup(template_path, method) if schema_lookup else None
            body = build_body(schema, negative, env)
            # 负向用例发空 JSON「{}」（缺必填字段）——完全无 body 会被部分框架判为畸形报文 500，
            # 那属于服务端缺陷，不应混淆进「参数校验」用例的主路径
            if not body and not negative:
                body = None

    # 契约未声明请求体字段（如 Map<String,Object>）且用例未补测试数据：明确无法执行，不臆造字段
    if method in ("POST", "PUT", "PATCH") and body is None and case.get("needsTestData"):
        return {"verdict": "无法执行",
                "detail": "请求体字段未在契约中声明（如 Map 参数），请先补充测试数据后再执行",
                "request": {"method": method, "path": path + query, "body": None},
                "actual": {"http": 0, "code": None, "msg": "未发送请求（缺测试数据）", "dataPreview": ""},
                "assertionResults": [], "execLog": ["× 已跳过：契约缺请求体字段，需人工补充测试数据"],
                "traceId": "", "elapsedMs": 0}

    # 负向写用例的「无副作用」校验：请求前先取目标表行数作为基线
    from . import db_check as _db_check
    verify_db = case.get("verifyDb") or {}
    baseline_count = None
    if isinstance(verify_db, dict) and verify_db.get("mode") == "no_side_effect" \
            and getattr(env, "db_url", ""):
        _before = _db_check.run_check(env.db_url, str(case.get("dbCheck") or ""))
        if _before.get("ok") and _before.get("rows"):
            try:
                baseline_count = int(float(_before["rows"][0][0]))
            except (ValueError, TypeError, IndexError):
                baseline_count = None

    # 变量函数：请求体 / 查询串 / 断言期望值在发出前求值（每次执行各自求值）
    if project_id:
        from .data_tools import variable_resolver

        try:
            if body:
                body = variable_resolver.resolve_deep(body, {}, project_id)
            if query:
                query = variable_resolver.resolve(query, {}, project_id)
            if case.get("assertions"):
                case = dict(case)
                case["assertions"] = [
                    {**item, **({"expected": variable_resolver.resolve(str(item["expected"]), {}, project_id)}
                                if isinstance(item.get("expected"), str) else {})}
                    for item in case["assertions"]
                ]
        except variable_resolver.VariableError as exc:
            return {"verdict": "无法执行", "detail": f"变量解析失败：{exc}"}

    token = TOKENS.for_path(path, env)
    import uuid as _uuid
    trace_id = f"aitp-{_uuid.uuid4().hex[:16]}"
    no_token = "鉴权缺失" in (case.get("designMethod") or "")
    started = time.perf_counter()
    extra_headers = {"X-Request-Id": trace_id}
    for key, value in (case.get("requestHeaders") or {}).items():
        if key:
            extra_headers[str(key)] = str(value)
    status, resp, resp_headers = _call(method, path, "" if no_token else token, body, query,
                                       env=env, extra_headers=extra_headers, timeout=timeout)
    # 401 且带了令牌：可能是缓存令牌被新登录踢下线（单点登录环境）——刷新令牌重试一次
    if status == 401 and not no_token and token:
        TOKENS.invalidate(path, env)
        token = TOKENS.for_path(path, env)
        status, resp, resp_headers = _call(method, path, token, body, query,
                                           env=env, extra_headers=extra_headers, timeout=timeout)
    elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))

    # 执行日志（脱敏）：请求 → 响应 → 判定全过程
    exec_log = [
        f"→ {method} {path}{query}（traceId {trace_id}）",
        f"  入参: {json.dumps(mask_value(body), ensure_ascii=False)[:200] if body is not None else '（无）'}",
        f"← HTTP {status} · {elapsed_ms}ms · code={resp.get('code')} msg={str(resp.get('msg') or '')[:60]}",
    ]

    exp = parse_expectation(case.get("expected") or "")
    assertions = case.get("assertions") or []
    assertion_results: list[dict] = []
    # 中间件校验：用例带真实 SQL 且环境配置了只读库连接时，执行落库断言
    from . import db_check
    # 传完整响应对象：run_full 内部会从顶层或 data 字段提取创建接口返回的主键 id，
    # 按 id 精确回查「本次写入」的行，避免同名历史数据误判
    db_full = db_check.run_full(case, getattr(env, "db_url", "") or "",
                                request_body=body, response_data=resp,
                                baseline_count=baseline_count, path_params=path_params,
                                request_query=query)
    db_result = db_full["assertion"] if db_full else None
    db_field_assertions = db_full.get("fieldAssertions") if db_full else []
    if assertions:
        # 断言分层驱动（规范 §5）：全部通过才算通过
        assertion_results = evaluate_assertions(assertions, status, resp_headers, resp, elapsed_ms)
        if db_result:
            assertion_results.append(db_result)
            assertion_results.extend(db_field_assertions or [])
            exec_log.append(f"数据库校验：{db_result['actual']}"
                            + (f"（字段一致 {len(db_field_assertions)} 项）" if db_field_assertions else ""))
        failed = [r for r in assertion_results if not r["pass"]]
        verdict = "通过" if not failed else "不符"
        detail = "" if not failed else (
            f"校验点未过 {len(failed)}/{len(assertion_results)}："
            + "；".join(f"{r['type']} {r['expression']} 期望 {r['expected']} 实际 {r['actual']}" for r in failed[:2]))
        exec_log.append(f"断言 {len(assertion_results) - len(failed)}/{len(assertion_results)} 通过")
    else:
        has_expectation = (exp["http"] is not None or exp["code"] is not None
                           or exp.get("codeExact") is not None)
        if has_expectation:
            passed, reason = _judge(exp["http"], exp["code"], exp["dataNonEmpty"], status, resp,
                                    exp.get("codeExact"))
            verdict = "通过" if passed else "不符"
            detail = "" if passed else reason
        else:
            verdict = "已执行"
            detail = "用例预期无机器可判定条件，请人工核对响应"
    if status == -1:
        verdict, detail = "无法执行", f"请求失败：{resp.get('msg', '网络错误')}"
        exec_log.append(f"× 请求异常：{detail}")

    # Redis / MQ 真实校验（连接信息来自环境台账；未配置则返回「未执行」）
    from . import middleware_check

    middleware_results = middleware_check.run_checks(env, case)
    for item in middleware_results:
        exec_log.append(
            f"中间件 {item['type']} {item['target'] or ''} {item['command'] or ''}："
            f"{item['status']}（期望 {item['expected'] or '—'} 实际 {item['actual'] or '—'}）"
        )

    # 运行结论评审：声明 DB 落库校验却未执行/查无记录时，杜绝「假通过」
    review = review_run(case, env=env, status=status, verdict=verdict, detail=detail,
                        db_full=db_full, middleware_results=middleware_results)
    verdict, detail = review["verdict"], review["detail"]
    if review["needsAttention"]:
        exec_log.append(f"× 运行评审：{verdict} — {review['checkpoints'][-1]['note']}")
    else:
        exec_log.append("✓ 运行评审通过（协议层 + 落库校验口径一致）")

    return {
        "verdict": verdict, "detail": detail, "review": review,
        "request": {"method": method, "path": path + query, "body": mask_value(body)},
        "actual": {
            "http": status, "code": resp.get("code"), "msg": str(resp.get("msg") or "")[:80],
            "dataPreview": json.dumps(mask_value(resp.get("data")), ensure_ascii=False)[:300] if resp.get("data") is not None else "",
        },
        "expectation": {k: v for k, v in exp.items() if v is not None},
        "assertionResults": assertion_results,
        "middlewareResults": middleware_results,
        "execLog": exec_log,
        "traceId": trace_id,
        "elapsedMs": elapsed_ms,
        # 详情页展示用：完整请求/响应 + DB 校验真实返回（已脱敏）
        "request": {"method": method, "path": path + query,
                    "query": query, "body": mask_value(body),
                    "headers": {"Authorization": "Bearer ****" if token else ""}},
        "response": {"http": status, "code": resp.get("code"),
                     "msg": str(resp.get("msg") or "")[:200],
                     # 保留完整响应体用于格式化查看；列表类接口 4k 会被截断成非法 JSON
                     "body": json.dumps(mask_value(resp), ensure_ascii=False)[:200_000]},
        "dbResult": db_full,
    }
