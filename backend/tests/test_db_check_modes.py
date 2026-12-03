"""DB 校验三种模式验收：落库 / 无副作用 / 读取一致性。"""
from __future__ import annotations

from app.db_check import _dig, _render_sql, _consistency_assertions, run_full


def test_render_sql_supports_all_scopes():
    sql = ("SELECT * FROM t WHERE id = {{path.id}} AND name = {{body.name}} "
           "AND code = {{response.data.items.0.code}}")
    out = _render_sql(sql, {"name": "张三"}, {"data": {"items": [{"code": 7}]}},
                      {"id": "42"})
    assert "id = '42'" in out
    assert "name = '张三'" in out
    assert "code = 7" in out


def test_render_sql_escapes_quotes():
    out = _render_sql("SELECT * FROM t WHERE name = {{body.name}}",
                      {"name": "O'Reilly"}, None, None)
    assert "O''Reilly" in out


def test_dig_handles_list_index():
    assert _dig({"data": {"items": [{"id": 9}]}}, "data.items.0.id") == 9
    assert _dig({"data": {}}, "data.items.0.id") is None


def test_consistency_assertions_compare_response_to_db():
    verify = {"mode": "consistency", "respPath": "data", "fields": ["id", "name", "ignored"]}
    rows = [["7", "手机", "x"]]
    out = _consistency_assertions(verify, {"data": {"id": 7, "name": "手机", "ignored": "y"}},
                                  ["id", "name", "score"], rows)
    by_type = {a["expression"]: a for a in out}
    assert by_type["id = id"]["pass"] is True
    assert by_type["name = name"]["pass"] is True
    assert "ignored" not in by_type  # DB 无对应列，不参与比对


def test_iso_timestamp_timezone_normalized():
    """API 返回 +08:00、DB 返回 UTC：同一时刻应判一致，不误报。"""
    from app.db_check import _same_value
    assert _same_value("2026-11-12T18:31:36.662273+08:00",
                       "2026-11-12 10:31:36.662273+00:00") is True
    assert _same_value("2026-11-12T18:31:36+08:00",
                       "2026-11-12T10:31:37+00:00") is False


def test_consistency_assertion_detects_mismatch():
    verify = {"mode": "consistency", "respPath": "data", "fields": ["name"]}
    out = _consistency_assertions(verify, {"data": {"name": "接口值"}}, ["name"], [["库里值"]])
    assert out[0]["pass"] is False


def test_run_full_no_side_effect(monkeypatch):
    """无副作用用例：请求前后行数相同才算通过；无基线必须判失败。"""
    case = {"dbCheck": "SELECT COUNT(*) AS cnt FROM demo.table",
            "verifyDb": {"mode": "no_side_effect"}}
    calls: list[dict] = []

    def fake_run_check(_url, sql):
        calls.append({"sql": sql})
        # 请求后行数：11（比基线 10 多一行）
        return {"ok": True, "sql": sql, "columns": ["cnt"], "rows": [["11"]],
                "rowCount": 1, "error": ""}

    monkeypatch.setattr("app.db_check.run_check", fake_run_check)
    r = run_full(case, "postgresql://x", baseline_count=10)
    assert r["fieldAssertions"][0]["pass"] is False  # 10 → 11，有副作用
    assert "10 → 11" in r["fieldAssertions"][0]["expression"]

    r2 = run_full(case, "postgresql://x", baseline_count=11)
    assert r2["fieldAssertions"][0]["pass"] is True  # 11 → 11，无副作用

    r3 = run_full(case, "postgresql://x", baseline_count=None)
    assert r3["fieldAssertions"][0]["pass"] is False  # 无基线不能判通过


def test_generator_emits_executable_sql():
    """生成器不再产出说明文字，三种模式都给可执行 SQL。"""
    from app.api_case_gen import _consistency_db, _write_db

    class Api:
        request_schema = {"params": [{"in": "path", "name": "id"}],
                          "bodyFields": [{"name": "name", "required": True}]}
        response_schema = {"shape": "page",
                           "fields": [{"name": "id"}, {"name": "name"}]}

    detail_sql, detail_v = _consistency_db(Api(), ["commerce.order"])
    assert detail_sql.startswith("SELECT")
    assert "{{path.id}}" in detail_sql
    assert detail_v["mode"] == "consistency"

    write_sql, write_v = _write_db(True, ["commerce.warehouse"], Api.request_schema["bodyFields"])
    assert "{{body.name}}" in write_sql and write_v["mode"] == "landing"

    neg_sql, neg_v = _write_db(True, ["commerce.warehouse"], Api.request_schema["bodyFields"], negative=True)
    assert neg_sql.startswith("SELECT COUNT")
    assert neg_v["mode"] == "no_side_effect"
