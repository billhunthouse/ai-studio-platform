"""性能测试的纯函数单元测试：脚本生成、SLA 判定、指标聚合、CSV 解析、就绪检查。"""
from __future__ import annotations

import json

import pytest
from fastapi import HTTPException

from app.perf import k6_script, models as m, service
from app.perf.metrics import RunMetrics
from app.perf.sla import evaluate


def _scenario(**overrides):
    base = {
        "name": "登录下单",
        "thread": {"vus": 20, "rampUpSeconds": 10, "durationSeconds": 300, "loops": 0},
        "variables": [{"name": "base", "value": "https://example.com"}],
        "sla": {"p95Ms": 500, "errorRatePercent": 1, "minTps": 10},
        "steps": [
            {
                "name": "登录", "method": "POST", "url": "${base}/login",
                "headers": [{"name": "Content-Type", "value": "application/json"}],
                "params": [], "bodyType": "json", "body": '{"u":"a"}', "thinkTime": 1,
                "extractors": [{"name": "token", "type": "jsonpath", "expr": "$.data.token"}],
                "assertions": [{"type": "status", "expected": "200"}],
            },
            {
                "name": "下单", "method": "POST", "url": "${base}/order",
                "headers": [], "params": [{"name": "t", "value": "${token}"}],
                "bodyType": "json", "body": "{}", "thinkTime": 0,
                "extractors": [], "assertions": [{"type": "rt", "expected": "800"}],
            },
        ],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------- 脚本生成
def test_script_is_stable_for_same_config():
    first = k6_script.build_script(_scenario())
    second = k6_script.build_script(_scenario())
    assert first == second


def test_script_maps_thread_model_and_thresholds():
    script = k6_script.build_script(_scenario())
    assert "executor: 'ramping-vus'" in script
    assert "target: 20" in script
    # 升压 stage 之后必须有保压 stage，否则「持续 300s」只跑 10s
    assert "duration: '10s', target: 20" in script
    assert "duration: '300s', target: 20" in script
    assert "p(95)<500" in script
    assert "rate<0.010000" in script
    assert "rate>10.0" in script


def test_script_uses_shared_iterations_when_loops_given():
    scenario = _scenario(thread={"vus": 5, "rampUpSeconds": 0, "durationSeconds": 0, "loops": 4})
    script = k6_script.build_script(scenario)
    assert "executor: 'shared-iterations'" in script
    assert "iterations: 20" in script


def test_script_maps_steps_extractors_and_assertions():
    script = k6_script.build_script(_scenario())
    assert 'http.request("POST", url, payload, params)' in script
    assert 'pickPath(safeJson(res), "$.data.token")' in script
    assert "ctx[\"token\"]" in script
    assert "状态码 200" in script
    assert "响应时间 ≤800ms" in script
    assert "sleep(1)" in script


def test_undefined_variable_fails_at_generation():
    scenario = _scenario()
    scenario["steps"][0]["url"] = "${nope}/login"
    with pytest.raises(HTTPException) as exc:
        k6_script.build_script(scenario)
    assert "未定义的变量" in str(exc.value.detail)
    assert "第 1 个步骤" in str(exc.value.detail)


def test_extractor_variable_usable_in_later_step():
    script = k6_script.build_script(_scenario())
    # 第二个步骤引用 ${token}，由第一个步骤提取 —— 不应报错
    assert 'resolve("${token}", ctx)' in script


def test_dataset_script_embeds_shared_array():
    dataset = {"columns": ["user_id", "name"], "delimiter": ",",
               "rows": [{"user_id": "1", "name": "甲"}, {"user_id": "2", "name": "乙"}]}
    scenario = _scenario()
    scenario["datasetId"] = "PFD-1"
    script = k6_script.build_script(scenario, dataset)
    assert "new SharedArray('dataset'" in script
    assert "DATASET[idx]" in script
    assert "parseCsv(text, \",\")" in script


def test_dataset_columns_are_known_variables():
    dataset = {"columns": ["user_id"], "delimiter": ",", "rows": [{"user_id": "1"}]}
    scenario = _scenario()
    scenario["steps"][0]["url"] = "${base}/u/${user_id}"
    k6_script.build_script(scenario, dataset)  # 不抛错即通过


def test_dataset_csv_roundtrip():
    dataset = service.parse_csv("id,name\n1,甲\n2,乙\n")
    columns, rows = dataset
    assert columns == ["id", "name"]
    assert rows[1] == {"id": "2", "name": "乙"}
    text = k6_script.dataset_csv({"columns": columns, "rows": rows})
    assert "id,name" in text


def test_empty_csv_rejected():
    with pytest.raises(HTTPException):
        service.parse_csv("   \n")


# ---------------------------------------------------------------- SLA
def _summary(p95=300.0, error_rate=0.002, count=500, rate=120.0):
    return {
        "metrics": {
            "http_req_duration": {"values": {"p(90)": 200.0, "p(95)": p95, "p(99)": 900.0}},
            "http_req_failed": {"values": {"rate": error_rate}},
            "http_reqs": {"values": {"count": count, "rate": rate}},
        }
    }


def test_sla_pass():
    result = evaluate(_summary(), {"p95Ms": 500, "errorRatePercent": 1, "minTps": 10})
    assert result["verdict"] == "达标"
    assert all(item["pass"] for item in result["items"])


def test_sla_fail_on_p95():
    result = evaluate(_summary(p95=900.0), {"p95Ms": 500, "errorRatePercent": 1, "minTps": 10})
    assert result["verdict"] == "不达标"


def test_sla_risk_when_close_to_threshold():
    result = evaluate(_summary(p95=470.0), {"p95Ms": 500, "errorRatePercent": 5, "minTps": 10})
    assert result["verdict"] == "有风险"
    assert "P95" in result["note"]


def test_sla_insufficient_samples():
    result = evaluate(_summary(count=12), {"p95Ms": 500, "errorRatePercent": 1, "minTps": 0})
    assert result["verdict"] == "证据不足"


def test_sla_includes_tps_only_when_threshold_set():
    without = evaluate(_summary(), {"p95Ms": 500, "errorRatePercent": 1, "minTps": 0})
    assert [item["key"] for item in without["items"]] == ["p95", "errorRate"]
    with_tps = evaluate(_summary(), {"p95Ms": 500, "errorRatePercent": 1, "minTps": 50})
    assert [item["key"] for item in with_tps["items"]] == ["p95", "errorRate", "tps"]


# ---------------------------------------------------------------- 指标聚合
def test_metrics_bucket_aggregation():
    run = RunMetrics()
    for value in (100.0, 200.0, 300.0):
        run.ingest({"metric": "http_req_duration", "data": {"value": value, "time": 1000.5, "tags": {"name": "登录"}}})
        run.ingest({"metric": "http_reqs", "data": {"value": 1, "time": 1000.6, "tags": {"name": "登录"}}})
    run.ingest({"metric": "http_req_failed", "data": {"value": 1, "time": 1000.7, "tags": {"name": "登录"}}})
    snapshot = run.snapshot()
    assert len(snapshot["points"]) == 1
    point = snapshot["points"][0]
    assert point["avgRt"] == 200.0
    assert point["tps"] == 3.0
    assert point["errorRate"] == pytest.approx(33.33, abs=0.01)
    assert snapshot["transactions"][0]["name"] == "登录"


def test_metrics_feed_from_file_incremental(tmp_path):
    path = tmp_path / "m.jsonl"
    line = json.dumps({"type": "Point", "metric": "http_reqs",
                       "data": {"value": 1, "time": 2000.0, "tags": {"name": "订单"}}}) + "\n"
    path.write_text(line, encoding="utf-8")
    run = RunMetrics()
    assert run.feed_from_file(str(path)) == 1
    assert run.feed_from_file(str(path)) == 0  # 增量读取不重复计数
    path.write_text(line + line, encoding="utf-8")
    assert run.feed_from_file(str(path)) == 1


# ---------------------------------------------------------------- 场景规范化
def test_normalize_scenario_rejects_bad_rampup():
    with pytest.raises(HTTPException):
        m.normalize_scenario("p1", {
            "name": "x",
            "thread": {"vus": 1, "rampUpSeconds": 30, "durationSeconds": 10},
        })


def test_normalize_scenario_rejects_unknown_method():
    with pytest.raises(HTTPException):
        m.normalize_scenario("p1", {
            "name": "x",
            "steps": [{"name": "s", "method": "TRACE", "url": "http://a"}],
        })


def test_normalize_scenario_clamps_vus():
    doc = m.normalize_scenario("p1", {"name": "x", "thread": {"vus": 999999}})
    assert doc["thread"]["vus"] == m.MAX_VUS


# ---------------------------------------------------------------- 就绪检查
def test_readiness_blocks_loopback_target(monkeypatch):
    from app.perf import engine, runner

    monkeypatch.setattr(engine.PerfEngine, "available", lambda self: (True, "k6 v0.54.0"))
    scenario = _scenario()
    scenario["steps"][0]["url"] = "http://127.0.0.1:8080/login"
    result = runner.readiness("p1", scenario)
    assert result["ok"] is False
    keys = [item["key"] for item in result["issues"]]
    assert "loopback" in keys


def test_readiness_blocks_missing_k6(monkeypatch):
    from app.perf import engine, runner

    monkeypatch.setattr(engine.PerfEngine, "available", lambda self: (False, "未找到 k6 可执行文件"))
    result = runner.readiness("p1", _scenario())
    assert result["ok"] is False
    assert any(item["key"] == "k6" for item in result["issues"])


def test_readiness_blocks_empty_scenario(monkeypatch):
    from app.perf import engine, runner

    monkeypatch.setattr(engine.PerfEngine, "available", lambda self: (True, "k6 v0.54.0"))
    result = runner.readiness("p1", _scenario(steps=[]))
    assert result["ok"] is False
    assert any(item["key"] == "steps" for item in result["issues"])


def test_readiness_passes_with_public_target(monkeypatch):
    from app.perf import engine, runner

    monkeypatch.setattr(engine.PerfEngine, "available", lambda self: (True, "k6 v0.54.0"))
    monkeypatch.setattr(runner, "_probe_target", lambda url, timeout=3.0: True)
    monkeypatch.setenv("PERF_PROMETHEUS_URL", "http://prom:9090")
    result = runner.readiness("p1", _scenario())
    assert result["ok"] is True
    assert result["warnings"] == []


def test_readiness_warns_without_prometheus(monkeypatch):
    from app.perf import engine, runner

    monkeypatch.setattr(engine.PerfEngine, "available", lambda self: (True, "k6 v0.54.0"))
    monkeypatch.setattr(runner, "_probe_target", lambda url, timeout=3.0: True)
    monkeypatch.delenv("PERF_PROMETHEUS_URL", raising=False)
    result = runner.readiness("p1", _scenario())
    assert result["ok"] is True
    assert any("Prometheus" in w for w in result["warnings"])


# ---------------------------------------------------------------- threshold 一致性
def test_sla_records_k6_threshold_disagreement():
    summary = _summary()
    summary["metrics"]["http_req_duration"]["thresholds"] = {"p(95)<500": {"ok": False}}
    result = evaluate(summary, {"p95Ms": 500, "errorRatePercent": 1, "minTps": 0})
    assert result["verdict"] == "达标"          # 后端按实测值判定
    assert result["k6ThresholdPassed"] is False  # 与脚本内阈值结论不一致，页面需展示差异


def test_sla_without_thresholds_returns_none():
    result = evaluate(_summary(), {"p95Ms": 500, "errorRatePercent": 1, "minTps": 0})
    assert result["k6ThresholdPassed"] is None


# ---------------------------------------------------------------- AI 解读（不触网）
def _execution():
    return {
        "id": "PFE-1", "projectId": "p1", "scenarioName": "登录下单", "status": "已完成",
        "samples": 500, "p90": 200.0, "p95": 300.0, "p99": 800.0, "tps": 120.0, "errorRate": 0.2,
        "sla": {"verdict": "达标", "note": "全部指标达标",
                "items": [{"key": "p95", "label": "P95", "actual": 300.0, "threshold": 500.0, "pass": True}]},
        "transactions": [{"name": "登录", "count": 500, "errorRate": 0.2, "p95": 300.0, "tps": 120.0}],
    }


def test_ai_unavailable_without_model(monkeypatch):
    import app.perf.ai as ai
    from app import llm

    def boom(system, user):
        raise llm.LLMUnavailable("未配置 LLM API Key")

    monkeypatch.setattr(llm, "chat_json", boom)
    result = ai.analyze("p1", _execution())
    assert result["available"] is False
    assert "未配置" in result["message"]


def test_ai_conflict_keeps_code_verdict(monkeypatch):
    import app.perf.ai as ai
    from app import llm

    monkeypatch.setattr(llm, "chat_json", lambda system, user: {
        "summary": "我认为其实没达标", "suggestions": ["加大连接池"], "disagreeWithVerdict": True,
    })
    monkeypatch.setattr(ai.store, "put", lambda *a, **k: None)
    result = ai.analyze("p1", _execution())
    assert result["available"] is True
    assert result["conflict"] is True
    assert result["verdict"] == "达标"          # 结论仍用代码判定
    assert "按代码判定为准" in result["note"]


def test_ai_rejects_running_execution():
    import app.perf.ai as ai

    running = _execution()
    running["status"] = "运行中"
    result = ai.analyze("p1", running)
    assert result["available"] is False


def test_readiness_blocks_unreachable_target(monkeypatch):
    from app.perf import engine, runner

    monkeypatch.setattr(engine.PerfEngine, "available", lambda self: (True, "k6 v0.54.0"))
    monkeypatch.setattr(runner, "_probe_target", lambda url, timeout=3.0: False)
    result = runner.readiness("p1", _scenario())
    assert result["ok"] is False
    assert any(item["key"] == "target" for item in result["issues"])


def test_sla_supports_k6_v1_flat_summary():
    """k6 1.x 的 summary-export 把指标值直接平铺，不含 values 层。"""
    summary = {
        "metrics": {
            "http_req_duration": {"med": 6.4, "max": 11.3, "p(90)": 8.8, "p(95)": 9.4, "avg": 6.9, "min": 5.2},
            "http_req_failed": {"rate": 0.0, "passes": 568, "fails": 0},
            "http_reqs": {"count": 568, "rate": 283.8},
        }
    }
    result = evaluate(summary, {"p95Ms": 500, "errorRatePercent": 1, "minTps": 100})
    assert result["samples"] == 568
    assert result["items"][0]["actual"] == 9.4
    assert result["verdict"] == "达标"


def test_metrics_parse_iso_timestamp_into_seconds():
    run = RunMetrics()
    run.ingest({"metric": "http_req_duration",
                "data": {"value": 10.0, "time": "2026-12-10T18:32:51.095848+08:00", "tags": {"name": "a"}}})
    run.ingest({"metric": "http_req_duration",
                "data": {"value": 20.0, "time": "2026-12-10T18:32:53.100000+08:00", "tags": {"name": "a"}}})
    snapshot = run.snapshot()
    assert len(snapshot["points"]) == 2, "ISO 时间必须解析成不同秒桶"
    assert snapshot["points"][0]["t"] != snapshot["points"][1]["t"]


def test_engine_args_enable_remote_write_only_when_configured():
    from app.perf import engine

    without = engine.build_args("s.js", 6565, "sum.json", "m.jsonl", prometheus=False)
    with_prom = engine.build_args("s.js", 6565, "sum.json", "m.jsonl", prometheus=True)
    assert "experimental-prometheus-rw" not in " ".join(without)
    assert "experimental-prometheus-rw" in " ".join(with_prom)
    assert "--summary-trend-stats" in without  # 否则报告没有 p99
