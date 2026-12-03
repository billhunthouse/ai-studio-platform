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


_PLACEHOLDER = re.compile(r"\{\{\s*(body|response)\.([A-Za-z0-9_]+)\s*\}\}")


def _render_sql(sql: str, request_body: Any, response_data: Any) -> str:
    """把 {{body.字段}} / {{response.id|data}} 替换为本次请求的实参（字符串安全转义）。"""
    def repl(m: re.Match) -> str:
        scope, key = m.group(1), m.group(2)
        value = None
        if scope == "body" and isinstance(request_body, dict):
            value = request_body.get(key)
        elif scope == "response":
            if isinstance(response_data, dict):
                value = response_data.get(key)
            elif key in ("id", "data") and response_data is not None:
                value = response_data  # 创建接口常直接返回 id 字符串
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
        ok = str(actual) == str(expected) if expected is not None else actual is None
        out.append({"type": "数据库字段一致", "expression": f"{col} = {key}",
                    "expected": str(expected), "actual": str(actual), "pass": ok})
    return out


def run_full(case: dict[str, Any], env_db_url: str,
             request_body: Any = None, response_data: Any = None) -> dict[str, Any] | None:
    """执行 dbCheck（支持本次请求实参插值）并返回完整结果；非 SQL 返回 None。"""
    sql = (case.get("dbCheck") or "").strip()
    if not sql or not env_db_url:
        return None
    if not re.match(r"^(select|with)\b", sql, re.I):
        return None
    rendered = _render_sql(sql, request_body, response_data)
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
