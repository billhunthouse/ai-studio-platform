"""列表接口数据库校验：COUNT 数量一致性 + 请求参数动态替换。"""
from __future__ import annotations

from types import SimpleNamespace

from app import db_check
from app.api_case_gen import _consistency_db
from app.case_runner import DEMO_ENV, review_run


def test_response_id_extracts_scalar_data() -> None:
    assert db_check._response_id({"code": 0, "data": "2131336095208632321"}) == "2131336095208632321"
    assert db_check._response_id({"code": 0, "data": {"id": 9}}) == "9"
    assert db_check._response_id({"id": 7}) == "7"
    assert db_check._response_id({"code": 0}) == ""


def test_list_endpoint_uses_page_sql_from_input() -> None:
    api = SimpleNamespace(
        path="/admin/products", summary="分页查询商品",
        request_schema={"params": [
            {"in": "query", "name": "page"}, {"in": "query", "name": "size"},
        ]},
        response_schema={"shape": "page", "fields": [{"name": "id"}, {"name": "name"}]},
    )
    sql, verify = _consistency_db(api, ["commerce.spu"])
    assert "{{soft_delete}}" in sql
    assert "{{query_filters}}" in sql
    assert "{{order_by}}" in sql
    assert "LIMIT {{query.size}}" in sql
    assert "COUNT(*)" not in sql
    assert "response_ids" not in sql
    assert verify["mode"] == "list_page"
    assert verify["key"] == "id"


def test_list_endpoint_without_pagination_queries_all_rows() -> None:
    """仓库等不分页接口返回全量，DB 校验也不能加默认 LIMIT，否则数量一致性假失败。"""
    api = SimpleNamespace(
        path="/admin/warehouses", summary="获取仓库列表",
        request_schema={"params": []},
        response_schema={"shape": "page", "fields": [{"name": "id"}, {"name": "name"}]},
    )
    sql, verify = _consistency_db(api, ["commerce.warehouse"])
    assert "LIMIT" not in sql
    assert "OFFSET" not in sql
    assert verify["mode"] == "list_page"


def test_list_page_clauses() -> None:
    columns = ("id", "name", "status", "deleted", "created_at")
    assert db_check._soft_delete_clause(columns) == "AND deleted = false"
    assert db_check._order_clause(columns) == "created_at DESC"
    filters = db_check._query_filter_clause(
        {"page": "1", "size": "5", "status": "ON", "name": "手机"}, columns)
    assert "status = 'ON'" in filters
    assert "name ILIKE '%手机%'" in filters
    assert "page" not in filters


def test_run_full_list_page_renders_from_columns_and_params(monkeypatch) -> None:
    captured: dict[str, str] = {}
    monkeypatch.setattr(db_check, "table_columns", lambda url, table: (
        "id", "name", "status", "deleted", "created_at"))

    def fake_run(url, sql):
        captured["sql"] = sql
        return {"ok": True, "sql": sql, "columns": ["id", "name"],
                "rows": [["1", "A"], ["2", "B"]], "rowCount": 2, "error": ""}

    monkeypatch.setattr(db_check, "run_check", fake_run)
    out = db_check.run_full(
        {"dbCheck": ("SELECT * FROM commerce.spu WHERE 1=1 {{soft_delete}} {{query_filters}} "
                     "ORDER BY {{order_by}} LIMIT {{query.size}} "
                     "OFFSET (({{query.page}} - 1) * {{query.size}})"),
         "verifyDb": {"mode": "list_page", "key": "id", "fields": ["id", "name"]}},
        "postgresql://x",
        response_data={"data": {"records": [{"id": "1", "name": "A"}, {"id": "2", "name": "B"}]}},
        request_query="page=1&size=5&status=ON",
    )
    assert "deleted = false" in captured["sql"]
    assert "status = 'ON'" in captured["sql"]
    assert "LIMIT 5" in captured["sql"]
    assert "OFFSET ((1 - 1) * 5)" in captured["sql"]
    assert "ORDER BY created_at DESC" in captured["sql"]
    assert out["fieldAssertions"][0]["pass"] is True


def test_list_rows_assertions_compare_same_page() -> None:
    response = {"code": 0, "data": {
        "total": "58",
        "records": [{"id": "1", "name": "A"}, {"id": "2", "name": "B"}],
    }}
    verify = {"mode": "list_rows", "key": "id", "fields": ["id", "name"]}
    assertions = db_check._list_rows_assertions(
        verify, response, ["id", "name"], [["1", "A"], ["2", "B"]])
    assert assertions[0]["type"] == "数量一致性"
    assert assertions[0]["pass"] is True
    assert all(item["pass"] for item in assertions[1:])

    mismatch = db_check._list_rows_assertions(
        verify, response, ["id", "name"], [["1", "A"], ["2", "X"]])
    assert any(not item["pass"] for item in mismatch[1:])


def test_response_ids_from_records() -> None:
    response = {"data": {"records": [{"id": "1"}, {"id": "2"}]}}
    assert db_check._response_ids(response, {"key": "id"}) == ["1", "2"]


def test_run_full_list_rows_replaces_response_ids(monkeypatch) -> None:
    captured: dict[str, str] = {}

    def fake_run(url, sql):
        captured["sql"] = sql
        return {"ok": True, "sql": sql, "columns": ["id", "name"],
                "rows": [["1", "A"]], "rowCount": 1, "error": ""}

    monkeypatch.setattr(db_check, "run_check", fake_run)
    out = db_check.run_full(
        {"dbCheck": "SELECT * FROM t WHERE id IN ({{response_ids}})",
         "verifyDb": {"mode": "list_rows", "key": "id", "fields": ["id", "name"]}},
        "postgresql://x", response_data={"data": {"records": [{"id": "1", "name": "A"}]}},
    )
    assert "'1'" in captured["sql"]
    assert out["fieldAssertions"][0]["pass"] is True


def test_count_assertions_pass_and_fail() -> None:
    verify = {"mode": "count"}
    ok = db_check._count_assertions(
        verify, {"code": 0, "data": {"total": "58", "records": [{"id": 1}]}},
        {"ok": True, "sql": "SELECT COUNT(*) FROM commerce.spu", "rows": [["58"]], "rowCount": 1},
    )[0]
    assert ok["pass"] is True
    assert ok["actual"] == 58

    mismatch = db_check._count_assertions(
        verify, {"code": 0, "data": {"total": "58", "records": [{"id": 1}]}},
        {"ok": True, "sql": "SELECT COUNT(*) FROM commerce.spu", "rows": [["1"]], "rowCount": 1},
    )[0]
    assert mismatch["pass"] is False
    assert mismatch["expected"] == 58 and mismatch["actual"] == 1


def test_count_uses_records_when_total_missing() -> None:
    result = db_check._count_assertions(
        {"mode": "count"}, {"code": 0, "data": {"records": [{"id": 1}, {"id": 2}]}},
        {"ok": True, "sql": "SELECT COUNT(*)", "rows": [["2"]], "rowCount": 1},
    )[0]
    assert result["pass"] is True


def test_render_sql_query_placeholder() -> None:
    sql = db_check._render_sql(
        "SELECT * FROM t WHERE page_no = {{query.page}} AND name = {{body.name}}",
        {"name": "abc"}, {}, query_params={"page": "2"},
    )
    assert "page_no = 2" in sql
    assert "name = 'abc'" in sql


def test_run_full_count_mode(monkeypatch) -> None:
    monkeypatch.setattr(db_check, "run_check", lambda url, sql: {
        "ok": True, "sql": sql, "columns": ["cnt"], "rows": [["58"]], "rowCount": 1, "error": "",
    })
    out = db_check.run_full(
        {"dbCheck": "SELECT COUNT(*) AS cnt FROM commerce.spu", "verifyDb": {"mode": "count"}},
        "postgresql://x", response_data={"code": 0, "data": {"total": "58"}},
    )
    assert out["fieldAssertions"][0]["type"] == "数量一致性"
    assert out["fieldAssertions"][0]["pass"] is True


def test_review_fails_on_count_mismatch() -> None:
    db_full = {
        "ok": True, "rowCount": 1,
        "fieldAssertions": [{
            "type": "数量一致性", "expression": "接口返回数量 vs DB COUNT(*)",
            "expected": "58", "actual": "1", "pass": False,
        }],
    }
    review = review_run(
        {"dbCheck": "SELECT COUNT(*) AS cnt FROM commerce.spu", "verifyDb": {"mode": "count"}},
        env=DEMO_ENV, status=200, verdict="通过", detail="", db_full=db_full)
    assert review["verdict"] == "不符"
    assert review["needsAttention"] is True
