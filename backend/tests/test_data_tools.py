"""数据工厂工具箱：注册表、执行器、工具正确性、变量解析、自定义函数、AI 造数 DSL。"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.data_tools import ai as df_ai
from app.data_tools import custom_functions, executor, registry
from app.data_tools import variable_resolver as vr


# ---------------------------------------------------------------- 注册表
def test_catalog_route_requires_project_access(app_client, admin_headers):
    path = "/api/v1/data-tools/catalog"
    assert app_client.get(path).status_code == 401
    assert app_client.get(path, headers=admin_headers).json()["data"]["total"] == 83


def test_catalog_has_83_tools_in_8_categories():
    cat = registry.catalog()
    assert cat["total"] == 83
    counts = {group["category"]: len(group["tools"]) for group in cat["categories"]}
    assert counts == {
        "testdata": 11, "json": 10, "text": 9, "encode": 15,
        "random": 11, "crypto": 9, "cron": 4, "mock": 14,
    }


def test_hidden_time_functions_not_in_catalog_but_callable():
    keys = {tool["key"] for group in registry.catalog()["categories"] for tool in group["tools"]}
    assert "timestamp" not in keys
    assert registry.get("timestamp") is not None
    assert registry.get("timestamp").hidden is True
    assert sum(1 for spec in registry.all_tools(include_hidden=True) if spec.hidden) == 6


def test_unavailable_tools_report_missing_dependency(monkeypatch):
    spec = registry.get("qrcode_decode")  # 依赖 pyzbar，本机通常未安装
    monkeypatch.setattr(registry, "_module_present", lambda name: False)
    ok, missing = registry.availability(spec)
    assert ok is False
    assert missing


# ---------------------------------------------------------------- 执行器
def test_execute_requires_required_param():
    with pytest.raises(executor.ToolError):
        executor.execute("json_format", {})


def test_execute_rejects_wrong_type():
    with pytest.raises(executor.ToolError):
        executor.execute("random_int", {"min": "abc"})


def test_batch_rejects_out_of_range():
    with pytest.raises(executor.ToolError):
        executor.batch("random_int", {}, 2000)
    with pytest.raises(executor.ToolError):
        executor.batch("random_int", {}, 0)


def test_batch_returns_requested_count():
    values = executor.batch("td_phone", {"prefix": "138"}, 5)
    assert len(values) == 5
    assert all(str(v).startswith("138") for v in values)


def test_missing_dependency_gives_readable_error(monkeypatch):
    monkeypatch.setattr(registry, "_module_present", lambda name: False)
    with pytest.raises(executor.ToolError) as exc:
        executor.execute("qrcode_gen", {"text": "x"})
    assert "依赖未安装" in str(exc.value)


def test_unknown_param_rejected():
    with pytest.raises(executor.ToolError):
        executor.execute("td_phone", {"nope": 1})


# ---------------------------------------------------------------- 工具正确性
def test_id_card_has_valid_checksum():
    from app.data_tools.tools_testdata import ID_CHECKS, ID_WEIGHTS

    value = executor.execute("td_id_card", {})["value"]
    assert len(value) == 18
    total = sum(int(value[i]) * ID_WEIGHTS[i] for i in range(17))
    assert value[17] == ID_CHECKS[total % 11]


def test_bank_card_passes_luhn():
    value = str(executor.execute("td_bank_card", {})["value"])
    digits = [int(ch) for ch in value]
    total = 0
    for index, digit in enumerate(reversed(digits[:-1])):
        if index % 2 == 0:
            doubled = digit * 2
            total += doubled - 9 if doubled > 9 else doubled
        else:
            total += digit
    assert (10 - total % 10) % 10 == digits[-1]


def test_uscc_length_and_charset():
    value = executor.execute("td_business_license", {})["value"]
    assert len(value) == 18
    assert value[-1] in "0123456789ABCDEFGHJKLMNPQRTUWXY"


def test_hash_known_vector():
    assert executor.execute("hash_md5", {"text": "abc"})["value"] == "900150983cd24fb0d6963f7d28e17f72"
    assert executor.execute("hash_sha256", {"text": "abc"})["value"].startswith("ba7816bf")


def test_aes_roundtrip():
    encrypted = executor.execute("aes_encrypt", {"text": "订单123", "key": "0123456789abcdef"})["value"]
    decrypted = executor.execute("aes_decrypt", {"cipher": encrypted, "key": "0123456789abcdef"})["value"]
    assert decrypted == "订单123"


def test_jsonpath_and_flatten():
    text = '{"data":{"items":[{"id":1},{"id":2}]}}'
    assert executor.execute("json_path", {"text": text, "path": "$.data.items[1].id"})["value"] == 2
    flat = executor.execute("json_flatten", {"text": text})["value"]
    assert flat["data.items[0].id"] == 1


def test_json_diff_reports_paths():
    left = '{"a":1,"b":2}'
    right = '{"a":1,"b":3,"c":4}'
    diffs = executor.execute("json_diff", {"left": left, "right": right})["value"]
    paths = {item["path"]: item["kind"] for item in diffs}
    assert paths["$.b"] == "changed"
    assert paths["$.c"] == "added"


def test_base64_roundtrip_and_limits():
    encoded = executor.execute("base64_encode", {"text": "你好"})["value"]
    assert executor.execute("base64_decode", {"text": encoded})["value"] == "你好"
    with pytest.raises(executor.ToolError):
        executor.execute("base64_decode", {"text": "!!!not-base64!!!"})


def test_cron_next_and_validate():
    assert executor.execute("cron_validate", {"expression": "0 9 * * 1-5"})["value"]["valid"] is True
    nxt = executor.execute("cron_next", {"expression": "0 9 * * 1-5"})["value"]
    assert len(nxt) == 19 and nxt[11:13] == "09" and nxt[14:16] == "00"


def test_text_case_and_count():
    assert executor.execute("text_case", {"text": "Hello World", "mode": "snake"})["value"] == "hello_world"
    stats = executor.execute("text_count", {"text": "你好 world\n第二行"})["value"]
    assert stats["chinese"] == 5
    assert stats["lines"] == 2


def test_radix_convert_with_keyword_style_args():
    assert executor.execute("radix_convert", {"value": "255", "fromBase": 10, "toBase": 16})["value"] == "ff"


# ---------------------------------------------------------------- 变量解析
def test_resolve_function_call():
    assert vr.resolve("${hash_md5(text='abc')}") == "900150983cd24fb0d6963f7d28e17f72"


def test_resolve_mixed_text_and_variables():
    assert vr.resolve("用户${name}-${text_case(text='AB', mode='lower')}", {"name": "张三"}) == "用户张三-ab"


def test_resolve_unclosed_brace_reports_position():
    with pytest.raises(vr.VariableError) as exc:
        vr.resolve("abc${td_phone()")
    assert "没有闭合" in str(exc.value)


def test_resolve_unknown_function_errors():
    with pytest.raises(vr.VariableError):
        vr.resolve("${not_a_tool()}")


def test_resolve_unknown_bare_variable_kept_as_is():
    assert vr.resolve("${unknown}") == "${unknown}"


def test_resolve_nested_expression():
    value = vr.resolve("${hash_md5(text='${td_phone()}')}")
    assert len(value) == 32


def test_resolve_argument_type_error():
    with pytest.raises(vr.VariableError):
        vr.resolve("${random_int(min='abc')}")


def test_compile_cache_avoids_reparsing():
    vr.resolve("${td_phone()}")
    before = vr.COMPILE_STATS["compiles"]
    vr.resolve("${td_phone()}")
    assert vr.COMPILE_STATS["compiles"] == before


def test_env_placeholder_after_function():
    assert vr.resolve("${td_phone()}|{{env}}", {"env": "test"}).endswith("|test")


# ---------------------------------------------------------------- 自定义函数
VALID_SCRIPT = "import random\nreturn f'{prefix}-{random.randint(1, 9)}'\n"


def test_custom_function_validation_rules():
    assert custom_functions.validate_source(VALID_SCRIPT, ["prefix"]) is None
    assert "不允许调用" in custom_functions.validate_source("return open('/etc/passwd').read()", [])
    assert "不允许导入" in custom_functions.validate_source("import os\nreturn 1", [])
    assert "语法错误" in custom_functions.validate_source("return (", [])
    assert "return" in custom_functions.validate_source("x = 1", [])
    assert "不允许" in custom_functions.validate_source("return ().__class__", [])


def test_custom_function_call_and_lookup(monkeypatch):
    from app.store import store

    def fake_all(collection, project_id=None):
        if collection == custom_functions.FUNCTIONS:
            return [{"id": "DVF-1", "projectId": "p1", "name": "my_prefix", "enabled": True,
                     "params": [{"name": "prefix"}], "script": VALID_SCRIPT}]
        return []

    monkeypatch.setattr(store, "all", fake_all)
    caller = custom_functions.lookup("p1", "my_prefix")
    assert caller is not None
    assert caller(prefix="A").startswith("A-")
    assert vr.resolve("${my_prefix(prefix='B')}", {}, project_id="p1").startswith("B-")


def test_custom_function_timeout_guard():
    slow = "while True:\n    pass\nreturn 1\n"
    assert custom_functions.validate_source(slow, []) is None  # 语法上合法
    from app.store import store

    def fake_all(collection, project_id=None):
        return [{"id": "DVF-2", "name": "slow", "enabled": True, "params": [], "script": slow}]

    import app.data_tools.custom_functions as cf

    original = store.all
    store.all = fake_all
    try:
        with pytest.raises(Exception):
            cf.debug("p1", "DVF-2", {})
    finally:
        store.all = original


# ---------------------------------------------------------------- AI 造数 DSL
def _dsl() -> dict:
    return {
        "version": 1, "rootType": "array", "count": 5,
        "fields": [
            {"name": "orderNo", "kind": "template", "value": "ORD-{index}"},
            {"name": "amount", "kind": "tool", "tool": "random_float", "args": {"min": 10, "max": 500}},
            {"name": "status", "kind": "enum", "values": ["待支付", "已支付"]},
        ],
        "unique": ["orderNo"],
    }


def test_dsl_validate_ok_and_rejects_bad():
    assert df_ai.validate_dsl(_dsl()) == []
    bad = _dsl()
    bad["fields"][1]["tool"] = "no_such_tool"
    assert any("工具不存在" in e for e in df_ai.validate_dsl(bad))
    bad2 = _dsl()
    bad2["fields"][1]["args"] = {"nope": 1}
    assert any("不支持参数" in e for e in df_ai.validate_dsl(bad2))
    bad3 = _dsl()
    bad3["count"] = 99999
    assert any("count" in e for e in df_ai.validate_dsl(bad3))


def test_dsl_execute_generates_rows():
    rows, columns = df_ai.execute_dsl(_dsl())
    assert len(rows) == 5
    assert columns == ["orderNo", "amount", "status"]
    assert len({row["orderNo"] for row in rows}) == 5
    assert all(10 <= row["amount"] <= 500 for row in rows)


def test_dsl_nested_array_depth_limit():
    deep = {"rootType": "array", "count": 1, "fields": [{
        "name": "a", "kind": "array", "count": 2,
        "of": {"name": "b", "kind": "array", "count": 2,
               "of": {"name": "c", "kind": "array", "count": 2,
                      "of": {"name": "d", "kind": "literal", "value": 1}}},
    }]}
    assert any("嵌套" in e for e in df_ai.validate_dsl(deep))


def test_csv_export_has_header_and_rows():
    rows, columns = df_ai.execute_dsl(_dsl())
    text = df_ai.export_csv(rows, columns)
    assert text.splitlines()[0] == "orderNo,amount,status"
    assert len(text.splitlines()) == 6


# ---------------------------------------------------------------- 历史与掩码
def test_history_masks_sensitive_output(monkeypatch):
    from app.data_tools import history

    captured = {}

    def fake_put(collection, doc_id, data):
        captured["doc"] = data
        return data

    monkeypatch.setattr("app.data_tools.history.store.put", fake_put)
    monkeypatch.setattr("app.data_tools.history.store.all", lambda *a, **k: [])
    record = history.save("p1", "td_id_card", {}, "110101199001011234", ["证件"])
    public = history._public(record)
    assert record["output"] == "110101199001011234"
    assert "*" in str(public["output"])
    assert public["masked"] is True


def test_history_keeps_plain_output_for_insensitive_tool(monkeypatch):
    from app.data_tools import history

    monkeypatch.setattr("app.data_tools.history.store.put", lambda *a, **k: None)
    monkeypatch.setattr("app.data_tools.history.store.all", lambda *a, **k: [])
    record = history.save("p1", "hash_md5", {"text": "abc"}, "900150983cd24fb0d6963f7d28e17f72")
    assert history._public(record)["output"] == record["output"]


# ---------------------------------------------------------------- 全量冒烟：每个工具都能被调用
@pytest.mark.parametrize("key", [spec.key for spec in registry.all_tools()])
def test_every_tool_executes_or_fails_readably(key):
    spec = registry.get(key)
    kwargs = {}
    for param in spec.params:
        if param.example is not None:
            kwargs[param.name] = param.example
        elif param.default is not None:
            kwargs[param.name] = param.default
        elif param.type == "int":
            kwargs[param.name] = 1
        elif param.type == "number":
            kwargs[param.name] = 1.0
        elif param.type == "bool":
            kwargs[param.name] = False
        else:
            kwargs[param.name] = "测试"
    available, _missing = registry.availability(spec)
    if not available:
        with pytest.raises(executor.ToolError) as exc:
            executor.execute(key, kwargs)
        assert "依赖未安装" in str(exc.value)
        return
    try:
        result = executor.execute(key, kwargs)
    except executor.ToolError as exc:  # 语义不合适的输入允许报可读错误
        assert str(exc), f"{key} 抛出了空错误信息"
        return
    assert "value" in result and result["kind"] in ("text", "json", "list", "bool", "number", "image")


# ---------------------------------------------------------------- 造数模板接入
def test_template_field_resolves_function_per_row():
    from app import data_factory

    rows = data_factory.build_dataset_rows(
        [{"name": "phone", "type": "template", "value": "${td_phone()}"}], 3, project_id="p1")
    assert len(rows) == 3
    assert len({row["phone"] for row in rows}) == 3


def test_template_row_failure_does_not_block_others():
    from app import data_factory

    errors: list[str] = []
    rows = data_factory.build_dataset_rows([
        {"name": "ok", "type": "template", "value": "${td_phone()}"},
    ], 2, project_id="p1", errors=errors)
    assert len(rows) == 2 and errors == []

    errors2: list[str] = []
    rows2 = data_factory.build_dataset_rows([
        {"name": "bad", "type": "template", "value": "${nope()}"},
    ], 2, project_id="p1", errors=errors2)
    assert rows2 == [] and len(errors2) == 2


# ---------------------------------------------------------------- AI 造数（假模型）
def test_ai_compile_retries_then_succeeds(monkeypatch):
    from app import llm

    attempts = {"n": 0}

    def fake_chat(system, user):
        attempts["n"] += 1
        if attempts["n"] == 1:
            return {"fields": [{"name": "x", "kind": "tool", "tool": "no_such_tool"}]}
        return _dsl()

    monkeypatch.setattr(llm, "chat_json", fake_chat)
    result = df_ai.compile_dsl("p1", "text", "生成 5 条订单")
    assert result["attempts"] == 2
    assert df_ai.validate_dsl(result["dsl"]) == []


def test_ai_compile_unavailable_model(monkeypatch):
    from app import llm

    def boom(system, user):
        raise llm.LLMUnavailable("未配置 LLM API Key")

    monkeypatch.setattr(llm, "chat_json", boom)
    with pytest.raises(HTTPException) as exc:
        df_ai.compile_dsl("p1", "text", "生成数据")
    assert "未配置" in exc.value.detail


def test_register_dsl_as_function(monkeypatch):
    from app.store import store

    monkeypatch.setattr(store, "all", lambda *a, **k: [])
    monkeypatch.setattr(store, "put", lambda *a, **k: None)
    doc = custom_functions.create_from_dsl("p1", "ai_order", _dsl(), "订单造数")
    assert doc["name"] == "ai_order"
    value = custom_functions._call(doc, {})
    assert isinstance(value, dict) and "orderNo" in value


def test_dsl_saves_as_perf_dataset(monkeypatch):
    from app.store import store

    monkeypatch.setattr(store, "all", lambda *a, **k: [])
    monkeypatch.setattr(store, "put", lambda *a, **k: None)
    rows, columns = df_ai.execute_dsl(_dsl())
    doc = df_ai.save_as_perf_dataset("p1", rows, columns, "压测数据")
    assert doc["id"].startswith("PFD-")
    assert doc["rowCount"] == 5 and doc["columns"] == columns


# ---------------------------------------------------------------- 接口用例执行接入
def test_case_runner_resolves_variables_before_request(monkeypatch):
    from app import case_runner

    captured: list[dict] = []

    class StubTokens:
        def for_path(self, path, env):
            return "stub-token"

    def fake_call(method, path, token="", body=None, query="", env=None, extra_headers=None, timeout=None):
        assert timeout == 7
        captured.append({"query": query, "body": body})
        return 200, {"code": 0, "data": {}}, {}

    monkeypatch.setattr(case_runner, "TOKENS", StubTokens())
    monkeypatch.setattr(case_runner, "_call", fake_call)

    case = {
        "title": "变量用例",
        "relatedApi": "GET /api/v1/demo/perf",
        "requestQuery": "v=${td_phone()}&twice=${td_phone()}",
        "assertions": [],
    }
    first = case_runner.run_case(case, project_id="p1", timeout=7)
    second = case_runner.run_case(case, project_id="p1", timeout=7)
    assert first["verdict"] != "无法执行" or "变量" not in (first.get("detail") or "")
    assert len(captured) == 2
    query1, query2 = captured[0]["query"], captured[1]["query"]
    assert "${" not in query1
    # 每个表达式各自求值：两个占位互不相同，两次执行也不同
    left, right = query1.lstrip("?").split("&")
    assert left != right.replace("twice", "v")
    assert query1 != query2
