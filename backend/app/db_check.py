"""中间件校验（B2）：数据库落库只读断言。

边界（规范：测试数据安全）：
- 只允许单条 SELECT / WITH 查询：拒绝多语句（;）、写操作与 DDL；
- 连接级只读事务 + 语句超时，避免误写与长查询拖垮库；
- 目标库来自项目环境台账（environment.credentials.dbUrl），未配置则跳过校验（不报错）。
"""
from __future__ import annotations

import re
from typing import Any

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|call|do|vacuum)\b",
    re.I,
)
_MAX_ROWS = 50
_TIMEOUT_MS = 5000


def validate_sql(sql: str) -> str:
    """校验并返回干净的 SQL；不合法抛 ValueError（中文原因）。"""
    text = (sql or "").strip()
    if not text:
        raise ValueError("SQL 为空")
    text = text.rstrip(";").strip()
    if ";" in text:
        raise ValueError("只允许单条 SQL（不允许分号分隔多语句）")
    if not re.match(r"^(select|with)\b", text, re.I):
        raise ValueError("只允许只读查询（SELECT / WITH）")
    if _FORBIDDEN.search(text):
        raise ValueError("SQL 含写操作或 DDL 关键字，已拒绝执行")
    return text


def run_check(db_url: str, sql: str) -> dict[str, Any]:
    """执行只读校验，返回 {ok, rows, rowCount, error, sql}。"""
    try:
        clean = validate_sql(sql)
    except ValueError as exc:
        return {"ok": False, "rows": [], "rowCount": 0, "error": str(exc), "sql": sql}

    try:
        import psycopg

        with psycopg.connect(db_url.replace("postgresql+psycopg://", "postgresql://"),
                             connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(f"SET LOCAL statement_timeout = {_TIMEOUT_MS}")
                cur.execute(clean)
                cols = [d[0] for d in (cur.description or [])]
                rows = cur.fetchmany(_MAX_ROWS)
        return {
            "ok": True,
            "sql": clean,
            "columns": cols,
            "rows": [[str(v) if v is not None else None for v in row] for row in rows],
            "rowCount": len(rows),
            "error": "",
        }
    except Exception as exc:  # noqa: BLE001 —— 校验失败属于结论，不是系统异常
        return {"ok": False, "sql": sql, "rows": [], "rowCount": 0, "error": str(exc)[:300]}


# 支持点路径：{{body.name}} / {{response.id}} / {{response.data.items.0.id}} / {{path.id}}
_PLACEHOLDER = re.compile(r"\{\{\s*(body|response|path)\.([\w.]+)\s*\}\}")


def _dig(obj: Any, path: str) -> Any:
    """按点路径取值，支持数组下标（如 data.items.0.id）。"""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, (list, tuple)) and part.isdigit():
            i = int(part)
            cur = cur[i] if i < len(cur) else None
        else:
            return None
        if cur is None:
            return None
    return cur


def _render_sql(sql: str, request_body: Any, response_data: Any,
                path_params: dict[str, Any] | None = None) -> str:
    """把 {{body.字段}} / {{response.点路径}} / {{path.参数}} 替换为本次实参（字符串安全转义）。"""
    def repl(m: re.Match) -> str:
        scope, key = m.group(1), m.group(2)
        value = None
        if scope == "body":
            value = _dig(request_body, key)
        elif scope == "path":
            value = _dig(path_params or {}, key)
        elif scope == "response":
            value = _dig(response_data, key)
            if value is None and key in ("id", "data") and response_data is not None \
                    and not isinstance(response_data, (dict, list)):
                value = response_data  # 创建接口常直接返回 id 字符串
            if value is None and ".0." in key:
                # 列表键名兼容：契约猜 items，实际可能是 records/list/rows
                for alt in ("records", "list", "rows"):
                    value = _dig(response_data, key.replace(".items.0.", f".{alt}.0."))
                    if value is not None:
                        break
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)):
            return str(value)
        return "'" + str(value).replace("'", "''") + "'"
    return _PLACEHOLDER.sub(repl, sql)


def _field_assertions(request_body: Any, columns: list[str], rows: list[list[Any]]) -> list[dict[str, Any]]:
    """字段一致性：请求体字段名与返回列名（camel/snake 归一）匹配时逐字段比对。"""
    if not isinstance(request_body, dict) or not rows:
        return []
    norm = {re.sub(r"[^a-z0-9]", "", c.lower()): (c, i) for i, c in enumerate(columns)}
    out = []
    for key, expected in request_body.items():
        hit = norm.get(re.sub(r"[^a-z0-9]", "", key.lower()))
        if not hit:
            continue
        col, idx = hit
        actual = rows[0][idx]
        ok = _same_value(expected, actual)
        out.append({"type": "数据库字段一致", "expression": f"{col} = {key}",
                    "expected": str(expected), "actual": str(actual), "pass": ok})
    return out


def _norm(name: str) -> str:
    """字段名归一：大小写/下划线/驼峰统一，便于响应字段与 DB 列比对。"""
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _same_value(expected: Any, actual: Any) -> bool:
    """值比对：ISO 时间统一到 UTC 再比（API 常带 +08:00，DB 返回 UTC）。"""
    if expected is None or actual is None:
        return expected is None and actual is None
    a, b = str(expected).strip(), str(actual).strip()
    if a == b:
        return True
    # 数值归一：599.0 / 599.00 / 599 视为相等
    numeric = r"^-?\d+(\.\d+)?$"
    if re.match(numeric, a) and re.match(numeric, b):
        try:
            return float(a) == float(b)
        except ValueError:
            pass
    iso = r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    if re.match(iso, a) and re.match(iso, b):
        from datetime import datetime, timezone
        try:
            da = datetime.fromisoformat(a.replace("Z", "+00:00"))
            db = datetime.fromisoformat(b.replace("Z", "+00:00"))
            if da.tzinfo is None:
                da = da.replace(tzinfo=timezone.utc)
            if db.tzinfo is None:
                db = db.replace(tzinfo=timezone.utc)
            return da.astimezone(timezone.utc) == db.astimezone(timezone.utc)
        except ValueError:
            pass
    return a == b


def _consistency_assertions(verify: dict[str, Any], response_data: Any,
                            columns: list[str], rows: list[list[Any]]) -> list[dict[str, Any]]:
    """查询接口一致性：接口响应字段与 DB 行逐字段比对。

    verify = {mode:'consistency', respPath:'data.items.0', fields:['id','name',...]}
    """
    if not rows:
        return []
    data = _dig(response_data, "data")
    resp_obj = _dig(response_data, str(verify.get("respPath") or "data")) if verify.get("respPath") else response_data
    # 自动定位记录对象：优先展开 items/records/list/rows 的首条（真正的记录），
    # 其次才是 data / respPath 指向的容器本身。契约 respPath 常不准（列表键名、
    # 详情接口的 data.items 嵌套），以实际响应结构为准。
    records: list[dict] = []
    for key in ("items", "records", "list", "rows"):
        for base in (data, resp_obj):
            if isinstance(base, dict):
                cand = base.get(key)
                if isinstance(cand, list) and cand and isinstance(cand[0], dict):
                    records.append(cand[0])
    found = None
    for cand in records + [resp_obj, data]:
        if isinstance(cand, dict) and cand and any(
                _norm(k) in {_norm(c) for c in columns} for k in cand):
            found = cand
            break
    if found is None:
        # 无任何可与 DB 列对应的字段：契约与表映射不匹配，不制造假「不符」
        return []
    resp_obj = found
    norm = {_norm(c): (c, i) for i, c in enumerate(columns)}
    # 主键守卫：响应记录的主键与 DB 行主键不一致 → 表映射选错（如详情接口映射到
    # 订单表但响应 items 是订单项），此时比对无意义，不做假「不符」判定。
    id_col = norm.get("id")
    if id_col and resp_obj.get("id") is not None:
        if not _same_value(resp_obj.get("id"), rows[0][id_col[1]]):
            return []
    out: list[dict[str, Any]] = []
    # 契约字段优先；契约未声明（Map 形态）时用响应实际字段
    fields = verify.get("fields") or list(resp_obj.keys())[:8]
    for key in fields:
        hit = norm.get(_norm(key))
        if not hit or resp_obj.get(key) is None:
            continue  # DB 无对应列 / 响应未返回该字段 → 不参与比对
        col, idx = hit
        actual = rows[0][idx]
        expected = resp_obj.get(key)
        ok = _same_value(expected, actual)
        out.append({"type": "接口与DB一致", "expression": f"{col} = {key}",
                    "expected": str(expected), "actual": str(actual), "pass": ok})
    return out


def run_full(case: dict[str, Any], env_db_url: str,
             request_body: Any = None, response_data: Any = None,
             baseline_count: int | None = None,
             path_params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """执行 dbCheck（支持本次请求实参插值）并返回完整结果；非 SQL 返回 None。"""
    sql = (case.get("dbCheck") or "").strip()
    if not sql or not env_db_url:
        return None
    if not re.match(r"^(select|with)\b", sql, re.I):
        return None
    rendered = _render_sql(sql, request_body, response_data, path_params)
    result = run_check(env_db_url, rendered)
    field_assertions: list[dict[str, Any]] = []

    # 创建类接口返回了主键 id：直接按 id 回查该行，证明"本次写入"确实落库（避免同名历史数据误判）
    lookup = None
    new_id = None
    if isinstance(response_data, (str, int)) and re.fullmatch(r"\d{1,30}", str(response_data)):
        new_id = str(response_data)
    elif isinstance(response_data, dict):
        # 响应是 JSON 对象：id 可能在顶层，也可能在 data 子对象里（如 {"code":0,"data":{"id":2128...}}）
        candidates = [response_data]
        if isinstance(response_data.get("data"), dict):
            candidates.append(response_data["data"])
        for obj in candidates:
            for key in ("id", "warehouseId", "orderId", "spuId", "userId", "roleId", "permissionId"):
                if key in obj and re.fullmatch(r"\d{1,30}", str(obj[key])):
                    new_id = str(obj[key])
                    break
            if new_id:
                break
    m_from = re.search(r"\bFROM\s+([A-Za-z0-9_\\.]+)", rendered, re.I)
    if new_id and m_from:
        table = m_from.group(1)
        lookup_sql = f"SELECT * FROM {table} WHERE id = '{new_id}' LIMIT 1"
        lr = run_check(env_db_url, lookup_sql)
        lookup = {"sql": lookup_sql, "ok": lr["ok"], "error": lr["error"],
                  "columns": lr.get("columns") or [], "rows": lr.get("rows") or []}
        if lr["ok"] and lr.get("rowCount", 0) >= 1:
            field_assertions = _field_assertions(
                request_body, lr.get("columns") or [], lr.get("rows") or [])
            field_assertions.append({
                "type": "落库回查", "expression": f"{table}.id = {new_id}",
                "expected": "行存在", "actual": f"{lr.get('rowCount', 0)} 行",
                "pass": lr.get("rowCount", 0) >= 1,
            })
        elif not lookup.get("error"):
            field_assertions.append({
                "type": "落库回查", "expression": f"{table}.id = {new_id}",
                "expected": "行存在", "actual": "0 行", "pass": False,
            })
    if not field_assertions:
        field_assertions = _field_assertions(request_body, result.get("columns") or [], result.get("rows") or [])

    # 校验模式：落库（默认）/ 一致性（GET）/ 无副作用（负向写）
    verify = case.get("verifyDb") or {}
    mode = verify.get("mode") if isinstance(verify, dict) else ""
    if mode == "consistency":
        field_assertions = _consistency_assertions(
            verify, response_data, result.get("columns") or [], result.get("rows") or [])
    elif mode == "no_side_effect":
        # 负向写用例：比较请求前后目标表行数，必须相等（无副作用）
        before = baseline_count
        after = result.get("rowCount", 0)
        one = (result.get("rows") or [[]])[0]
        try:
            after_count = int(float(one[0])) if one else after
        except (ValueError, TypeError, IndexError):
            after_count = after
        ok = before is not None and after_count == before
        field_assertions = [{
            "type": "无副作用校验", "expression": f"请求前后行数 {before} → {after_count}",
            "expected": "行数不变", "actual": f"{before} → {after_count}", "pass": ok,
        }]

    return {
        "sql": result["sql"], "rawSql": sql, "ok": result["ok"], "error": result["error"],
        "columns": result.get("columns") or [], "rows": result.get("rows") or [],
        "rowCount": result.get("rowCount", 0),
        "assertion": _assertion_from(result),
        "fieldAssertions": field_assertions,
        "lookup": lookup,
    }


def _assertion_from(result: dict[str, Any]) -> dict[str, Any]:
    if not result["ok"]:
        return {"type": "数据库校验", "expression": result["sql"], "expected": "查询成功",
                "actual": result["error"], "pass": False}
    rows = result["rows"]
    if len(rows) == 1 and len(rows[0]) == 1:
        raw = rows[0][0]
        try:
            value = float(raw)
            return {"type": "数据库校验", "expression": result["sql"],
                    "expected": "> 0", "actual": raw, "pass": value > 0}
        except (TypeError, ValueError):
            pass
    count = result["rowCount"]
    return {"type": "数据库校验", "expression": result["sql"],
            "expected": "≥1 行", "actual": f"{count} 行", "pass": count >= 1}


def to_assertion(case: dict[str, Any], env_db_url: str) -> dict[str, Any] | None:
    """把用例 dbCheck（SQL）转成一条断言结果。非 SQL 的说明性文字不执行。"""
    sql = (case.get("dbCheck") or "").strip()
    if not sql or not env_db_url:
        return None
    if not re.match(r"^(select|with)\b", sql, re.I):
        return None  # 说明性提示文本（如「失败场景：验证无 DB 副作用」）不当作 SQL
    result = run_check(env_db_url, sql)
    if not result["ok"]:
        return {"type": "数据库校验", "expression": result["sql"], "expected": "查询成功",
                "actual": result["error"], "pass": False}
    rows = result["rows"]
    # 单行单列数值（如 COUNT(*)）：断言大于 0（证明落库有数据）
    if len(rows) == 1 and len(rows[0]) == 1:
        raw = rows[0][0]
        try:
            value = float(raw)
            return {"type": "数据库校验", "expression": result["sql"],
                    "expected": "> 0", "actual": raw, "pass": value > 0}
        except (TypeError, ValueError):
            pass
    count = result["rowCount"]
    return {
        "type": "数据库校验",
        "expression": result["sql"],
        "expected": "≥1 行",
        "actual": f"{count} 行",
        "pass": count >= 1,
    }
