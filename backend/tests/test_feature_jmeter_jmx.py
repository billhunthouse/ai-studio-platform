"""row34 JMeter JMX 生成：结构合法性、元素映射、变量校验、真实可执行。"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from app.perf import jmx_script

SCENARIO = {
    "id": "PFS-1",
    "name": "下单链路压测",
    "description": "登录 → 加购 → 下单",
    "thread": {"vus": 50, "rampUpSeconds": 10, "durationSeconds": 300, "loops": 0},
    "variables": [{"name": "baseUrl", "value": "http://127.0.0.1:8000"}],
    "steps": [
        {
            "name": "登录", "method": "POST", "url": "${baseUrl}/api/v1/auth/login",
            "headers": [{"name": "Content-Type", "value": "application/json"}],
            "params": [], "bodyType": "json",
            "body": '{"email":"a@b.com","password":"x"}', "thinkTime": 1,
            "extractors": [{"name": "token", "type": "jsonpath",
                            "expr": "$.data.accessToken", "index": 0,
                            "defaultValue": "", "required": True}],
            "assertions": [{"type": "status", "target": "", "expected": "200"},
                           {"type": "rt", "target": "", "expected": "800"}],
        },
        {
            "name": "查询订单", "method": "GET", "url": "${baseUrl}/api/v1/orders",
            "headers": [{"name": "Authorization", "value": "Bearer ${token}"}],
            "params": [{"name": "page", "value": "1"}],
            "bodyType": "none", "body": "", "thinkTime": 0, "extractors": [],
            "assertions": [{"type": "jsonEquals", "target": "$.code", "expected": "0"}],
        },
    ],
    "sla": {"p95Ms": 500, "errorRatePercent": 1.0, "minTps": 0},
}

DATASET = {"name": "用户集", "columns": ["user", "pwd"], "delimiter": ",", "hasHeader": True}


def _root(jmx: str) -> ET.Element:
    return ET.fromstring(jmx)


def _count(root: ET.Element, tag: str) -> int:
    return sum(1 for _ in root.iter(tag))


def _text_of(root: ET.Element, prop_name: str) -> str:
    for el in root.iter():
        if el.get("name") == prop_name:
            return el.text or ""
    return ""


# ---------------- XML 合法性 ----------------

def test_generates_valid_xml():
    jmx = jmx_script.build_jmx(SCENARIO, DATASET)
    root = _root(jmx)  # 不抛异常即合法
    assert root.tag == "jmeterTestPlan"
    assert root.get("version") == "1.2"
    assert root.get("jmeter") == "5.6.3"


def test_every_tree_element_followed_by_hashtree():
    """jmx 硬约束：测试树节点后面必须紧跟 hashTree（属性元素除外）。"""
    jmx = jmx_script.build_jmx(SCENARIO, DATASET)
    lines = jmx.splitlines()
    tree_tags = jmx_script._TREE_TAGS
    for index, line in enumerate(lines):
        stripped = line.strip()
        for tag in tree_tags:
            if stripped.startswith(f"<{tag} ") and not stripped.endswith("/>"):
                # 找闭合行之后的第一行非空
                close = f"</{tag}>"
                for nxt in range(index + 1, len(lines)):
                    if lines[nxt].strip() == close:
                        for after in range(nxt + 1, len(lines)):
                            candidate = lines[after].strip()
                            if candidate:
                                assert candidate.startswith("<hashTree"), (
                                    f"{tag} 后缺 hashTree，实际是 {candidate[:40]}")
                                break
                        break
                break


def test_no_property_element_wrapped_in_hashtree():
    """属性元素不能被 hashTree 包（这是 JMeter 解析失败的主因）。"""
    jmx = jmx_script.build_jmx(SCENARIO, DATASET)
    lines = [ln.strip() for ln in jmx.splitlines()]
    for index, line in enumerate(lines):
        if not line.startswith("<hashTree"):
            continue
        # hashTree 后第一个元素不能是属性元素
        for nxt in range(index + 1, len(lines)):
            candidate = lines[nxt]
            if not candidate:
                continue
            if candidate.startswith("</hashTree"):
                break
            for prop in ("<stringProp", "<boolProp", "<intProp", "<doubleProp",
                         "<longProp", "<elementProp", "<collectionProp", "<objProp"):
                assert not candidate.startswith(prop), (
                    f"属性元素被 hashTree 包裹：{candidate[:60]}")
            break


# ---------------- 线程组映射 ----------------

def test_thread_group_maps_vus_ramp_duration():
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _text_of(root, "ThreadGroup.num_threads") == "50"
    assert _text_of(root, "ThreadGroup.ramp_time") == "10"
    assert _text_of(root, "ThreadGroup.duration") == "300"
    assert _text_of(root, "ThreadGroup.scheduler") == "true"


def test_loops_mode_uses_loop_count_not_scheduler():
    scenario = dict(SCENARIO)
    scenario["thread"] = {"vus": 5, "rampUpSeconds": 1, "durationSeconds": 0, "loops": 20}
    root = _root(jmx_script.build_jmx(scenario))
    assert _text_of(root, "LoopController.loops") == "20"
    assert _text_of(root, "ThreadGroup.scheduler") == "false"


def test_throughput_timer_limits_rate():
    """必须有限速，否则小服务会被打爆。"""
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _count(root, "ConstantThroughputTimer") == 1
    assert _text_of(root, "calcMode") == "1"  # 1 = this thread only（1-based）
    assert _text_of(root, "throughput") == "60"


# ---------------- 请求映射 ----------------

def test_sampler_count_matches_steps():
    root = _root(jmx_script.build_jmx(SCENARIO, DATASET))
    assert _count(root, "HTTPSamplerProxy") == len(SCENARIO["steps"])


def test_domain_and_port_split():
    """domain 不能带端口，否则 JMeter 报 IPv6 解析失败。"""
    root = _root(jmx_script.build_jmx(SCENARIO))
    domains = [el.text for el in root.iter() if el.get("name") == "HTTPSampler.domain"]
    ports = [el.text for el in root.iter() if el.get("name") == "HTTPSampler.port"]
    assert all(":" not in (d or "") for d in domains), f"domain 带了端口：{domains}"
    assert "8000" in ports


def test_url_variable_is_resolved_for_splitting():
    """${baseUrl}/healthz 要能在生成期拆出 host，而不是整串塞 path。"""
    root = _root(jmx_script.build_jmx(SCENARIO))
    paths = [el.text for el in root.iter() if el.get("name") == "HTTPSampler.path"]
    assert all("${baseUrl}" not in (p or "") for p in paths), f"path 里残留变量：{paths}"
    assert any((p or "").startswith("/api/v1/auth/login") for p in paths)


def test_method_and_body_preserved():
    root = _root(jmx_script.build_jmx(SCENARIO))
    methods = [el.text for el in root.iter() if el.get("name") == "HTTPSampler.method"]
    assert "POST" in methods and "GET" in methods
    values = [el.text for el in root.iter() if el.get("name") == "Argument.value"]
    assert any('"email"' in (v or "") for v in values), "JSON body 未写入"


def test_params_written_for_get():
    root = _root(jmx_script.build_jmx(SCENARIO))
    names = [el.get("name") for el in root.iter("elementProp")]
    assert "page" in names


# ---------------- 提取器 / 断言 ----------------

def test_jsonpath_extractor():
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _count(root, "JSONPostProcessor") == 1
    assert _text_of(root, "JSONPostProcessor.jsonPathExprs") == "$.data.accessToken"


def test_regex_extractor():
    """把第 1 步（产出 token/登录）的提取器换成 regex，第 2 步仍引用 token。"""
    steps = [dict(SCENARIO["steps"][0], extractors=[
        {"name": "token", "type": "regex", "expr": '"token":"([^"]+)"',
         "index": 0, "defaultValue": "", "required": True}])]
    steps.append(SCENARIO["steps"][1])
    scenario = dict(SCENARIO, steps=steps)
    root = _root(jmx_script.build_jmx(scenario))
    assert _count(root, "RegexExtractor") == 1
    assert _text_of(root, "RegexExtractor.refname") == "token"


def test_status_assertion():
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _count(root, "ResponseAssertion") >= 1
    assert _text_of(root, "Assertion.test_field") == "Assertion.response_code"


def test_duration_assertion_from_sla_rt():
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _count(root, "DurationAssertion") == 1
    assert _text_of(root, "DurationAssertion.duration") == "800"


def test_jsonpath_assertion():
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _count(root, "JSONPathAssertion") == 1
    assert _text_of(root, "JSON_PATH") == "$.code"


def test_contains_assertion_uses_response_data():
    """把第 2 步（查询订单）的断言改成 contains，第 1 步保持不变以产出 token。"""
    steps = [SCENARIO["steps"][0]]
    steps.append(dict(SCENARIO["steps"][1], assertions=[
        {"type": "contains", "target": "", "expected": "ok"}]))
    scenario = dict(SCENARIO, steps=steps)
    root = _root(jmx_script.build_jmx(scenario))
    # 第 1 步的 status 断言 + 第 2 步的 contains 断言 = 2 个 ResponseAssertion
    assert _count(root, "ResponseAssertion") == 2
    fields = [el.text for el in root.iter() if el.get("name") == "Assertion.test_field"]
    assert "Assertion.response_data" in fields


# ---------------- 数据集 / 变量 / 思考时间 ----------------

def test_csv_dataset():
    root = _root(jmx_script.build_jmx(SCENARIO, DATASET))
    assert _count(root, "CSVDataSet") == 1
    assert _text_of(root, "variableNames") == "user,pwd"
    assert _text_of(root, "ignoreFirstLine") == "true"


def test_user_defined_variables():
    root = _root(jmx_script.build_jmx(SCENARIO))
    names = [el.get("name") for el in root.iter("elementProp")]
    assert "baseUrl" in names


def test_think_time_becomes_test_action():
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _count(root, "TestAction") == 1
    assert _text_of(root, "ActionProcessor.pauseTime") == "1000"


def test_sla_listener_present():
    root = _root(jmx_script.build_jmx(SCENARIO))
    assert _count(root, "ResultCollector") == 1


def test_no_sla_means_no_listener():
    scenario = dict(SCENARIO)
    scenario["sla"] = {"p95Ms": 0}
    root = _root(jmx_script.build_jmx(scenario))
    assert _count(root, "ResultCollector") == 0


# ---------------- 变量校验 ----------------

def test_undefined_variable_rejected_at_generation():
    scenario = dict(SCENARIO)
    scenario["steps"] = [dict(SCENARIO["steps"][0], url="${baseUrl}/x?t=${nope}")]
    with pytest.raises(Exception) as exc:
        jmx_script.build_jmx(scenario, DATASET)
    assert "nope" in str(exc.value)


def test_extractor_output_counts_as_known_variable():
    """提取器产出的变量可以后续引用（token 在第二个步骤里用了）。"""
    jmx_script.build_jmx(SCENARIO)  # 不抛异常即通过


def test_dataset_columns_count_as_known():
    scenario = dict(SCENARIO)
    scenario["steps"] = [dict(SCENARIO["steps"][0], url="${baseUrl}/x?u=${user}")]
    jmx_script.build_jmx(scenario, DATASET)  # user 来自数据集列


# ---------------- CLI 定位 ----------------

def test_find_jmeter_returns_path_or_empty():
    cli = jmx_script.find_jmeter()
    assert isinstance(cli, str)
    if cli:
        from pathlib import Path
        assert Path(cli).is_file()


def test_jmeter_env_override(monkeypatch, tmp_path):
    fake = tmp_path / "jmeter.bat"
    fake.write_text("@echo off", encoding="utf-8")
    monkeypatch.setenv("JMETER_BIN", str(fake))
    assert jmx_script.find_jmeter() == str(fake)
