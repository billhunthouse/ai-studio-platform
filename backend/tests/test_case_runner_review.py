"""case_runner 造数长度约束 + 运行结论评审（防假通过）验收测试。"""
from __future__ import annotations

from app.case_runner import (
    DEMO_ENV, Env, _env_prefix, _field_max_length, _sample_value, review_run,
)

# DEMO_ENV.base_url = http://127.0.0.1:8086 → 环境前缀为 "127"
PREFIX = _env_prefix(DEMO_ENV)


# ---------------- 造数长度约束 ----------------

def test_sample_value_respects_interface_max_length():
    """接口契约 maxLength=12 时，名称字段不超长且仍带环境前缀。"""
    field = {"name": "name", "type": "String", "description": "仓库名称", "maxLength": 12}
    value = _sample_value("String", "仓库名称", "name", DEMO_ENV, field=field)
    assert len(value) <= 12
    assert value.startswith(f"{PREFIX}-")  # 前缀保留，保证环境可区分


def test_sample_value_respects_db_varchar_length():
    """DB 列 varchar(8) 注入 fieldLimits 后，值不超长且保留前缀 + 唯一后缀。"""
    schema = {"fieldLimits": {"name": 8}}
    a = _sample_value("String", "仓库名称", "name", DEMO_ENV, schema=schema)
    b = _sample_value("String", "仓库名称", "name", DEMO_ENV, schema=schema)
    assert len(a) <= 8 and len(b) <= 8
    assert a.startswith(f"{PREFIX}-")
    assert a != b  # 唯一性仍在


def test_field_max_length_takes_minimum_source():
    """maxLength 与 DB varchar 同时存在时取更小值。"""
    field = {"name": "title", "maxLength": 30, "description": "varchar(16)"}
    schema = {"fieldLimits": {"title": 20}}
    assert _field_max_length(field, schema) == 16
    assert _field_max_length({"name": "title"}, None) is None


def test_no_limit_keeps_full_readable_value():
    """无长度限制时保留完整可读串（环境前缀 + 测试数据 + 时间戳）。"""
    value = _sample_value("String", "仓库名称", "name", DEMO_ENV)
    assert "测试数据" in value and value.startswith(f"{PREFIX}-")


def test_sample_value_structured_types():
    """List/时间/小数/对象按 JSON 类型造值，避免字符串反序列化导致 500。"""
    assert _sample_value("List<String>", "主图 URL 列表", "pics") == []
    assert _sample_value("List<SkuSave>", "SKU 列表", "skus") == []
    moment = _sample_value("java.time.OffsetDateTime", "定时上架时间", "scheduleOnAt")
    assert moment.endswith("+08:00") and "T" in moment
    assert _sample_value("BigDecimal", "价格", "price") == 1.0
    assert _sample_value("ProductService.SkuSave", "", "sku") == {}
    assert _sample_value("Boolean", "", "clearScheduleOnAt") is True


def test_build_body_product_schema():
    from app.case_runner import build_body
    schema = {"bodyFields": [
        {"name": "pics", "type": "List<String>", "required": True},
        {"name": "skus", "type": "List<SkuSave>", "required": True},
        {"name": "scheduleOnAt", "type": "java.time.OffsetDateTime", "required": True},
        {"name": "clearScheduleOnAt", "type": "Boolean", "required": True},
        {"name": "name", "type": "String", "required": True},
    ]}
    body = build_body(schema, False, DEMO_ENV)
    assert body["pics"] == [] and body["skus"] == []
    assert body["scheduleOnAt"].endswith("+08:00")
    assert body["clearScheduleOnAt"] is True
    assert "测试数据" in body["name"]


# ---------------- 运行结论评审（防假通过） ----------------

def _case_with_dbcheck() -> dict:
    return {"dbCheck": "SELECT * FROM commerce.warehouse WHERE name = {{body.name}} LIMIT 5"}


def test_review_downgrades_pass_when_db_check_not_executed():
    """声明了 DB 校验但 dbUrl 缺失（db_full=None）：协议层的「通过」必须降级为无法执行。"""
    review = review_run(
        _case_with_dbcheck(), env=DEMO_ENV, status=200,
        verdict="通过", detail="", db_full=None,
    )
    assert review["verdict"] == "无法执行"
    assert review["needsAttention"] is True
    assert any(cp["layer"] == "落库校验" and cp["status"] == "未执行" for cp in review["checkpoints"])
    assert "不能证明" in review["detail"]


def test_review_reports_credential_error():
    """凭证解密失败的原因必须进入评审结论，提示用户重新保存凭证。"""
    env = Env(base_url="http://127.0.0.1:8086", admin_user="a", admin_pass="b",
              c_phone="1", c_sms="2", credential_error="环境凭证解密失败（InvalidToken）")
    review = review_run(_case_with_dbcheck(), env=env, status=200, verdict="通过",
                        detail="", db_full=None)
    assert "InvalidToken" in review["detail"]
    assert review["verdict"] == "无法执行"


def test_review_downgrades_zero_rows_to_fail():
    """DB 查询命中 0 行：接口 200 也不算通过，判定为不符。"""
    db_full = {"ok": True, "rowCount": 0, "rows": [], "columns": [], "error": ""}
    review = review_run(_case_with_dbcheck(), env=DEMO_ENV, status=200, verdict="通过",
                        detail="", db_full=db_full)
    assert review["verdict"] == "不符"
    assert "0 行" in review["detail"]


def test_review_keeps_pass_when_db_row_found():
    """DB 查询命中记录、协议层通过：维持通过结论。"""
    db_full = {"ok": True, "rowCount": 1, "rows": [["1"]], "columns": ["id"], "error": ""}
    review = review_run(_case_with_dbcheck(), env=DEMO_ENV, status=200, verdict="通过",
                        detail="", db_full=db_full)
    assert review["verdict"] == "通过"
    assert review["needsAttention"] is False
    assert any(cp["layer"] == "落库校验" and cp["status"] == "通过" for cp in review["checkpoints"])


def test_review_skips_when_no_dbcheck():
    """用例未声明 DB 校验（说明性文字）：不触发落库降级，沿用协议层结论。"""
    review = review_run({"dbCheck": "失败场景：验证无 DB 副作用"}, env=DEMO_ENV, status=200,
                        verdict="通过", detail="", db_full=None)
    assert review["verdict"] == "通过"
    assert all(cp["layer"] != "落库校验" for cp in review["checkpoints"])


def test_review_request_failure():
    """请求失败：无法执行。"""
    review = review_run({}, env=DEMO_ENV, status=-1, verdict="无法执行",
                        detail="请求失败：连接超时", db_full=None)
    assert review["verdict"] == "无法执行"


def test_review_adds_middleware_checkpoints():
    """Redis/MQ 检查点：非必检时透出「未执行」，不影响协议层结论。"""
    case = {"middlewareChecks": [
        {"type": "redis", "target": "login:fail:13800000001", "command": "GET",
         "expectation": "1", "enabled": True, "required": False},
        {"type": "mq", "target": "order.created", "command": "断言存在",
         "expectation": "事件存在", "enabled": True, "required": False},
    ]}
    review = review_run(case, env=DEMO_ENV, status=200, verdict="通过", detail="", db_full=None)
    assert review["verdict"] == "通过"
    layers = {cp["layer"]: cp["status"] for cp in review["checkpoints"]}
    assert layers.get("Redis校验") == "未执行"
    assert layers.get("MQ校验") == "未执行"


def test_review_required_middleware_downgrades():
    """勾选「必检」但环境未接入：结论降级为无法执行，避免只凭 HTTP 200 判通过。"""
    case = {"middlewareChecks": [
        {"type": "redis", "target": "login:fail:13800000001", "command": "GET",
         "expectation": "1", "enabled": True, "required": True},
    ]}
    review = review_run(case, env=DEMO_ENV, status=200, verdict="通过", detail="", db_full=None)
    assert review["verdict"] == "无法执行"
    assert review["needsAttention"] is True
    assert any(cp["layer"] == "Redis校验" and cp["status"] == "未执行" for cp in review["checkpoints"])


def test_review_disabled_middleware_is_ignored():
    """停用的检查点不参与评审。"""
    case = {"middlewareChecks": [
        {"type": "redis", "target": "k", "command": "GET", "expectation": "1",
         "enabled": False, "required": True},
    ]}
    review = review_run(case, env=DEMO_ENV, status=200, verdict="通过", detail="", db_full=None)
    assert review["verdict"] == "通过"
    assert all(cp["layer"] != "Redis校验" for cp in review["checkpoints"])
