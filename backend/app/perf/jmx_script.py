"""场景配置 → JMeter JMX 脚本生成（row34 补 JMeter 路线）。

平台原有引擎是 k6（``k6_script.py``）。本模块补上 JMeter 的 ``.jmx`` 生成，
让「创建和编排 JMeter 性能测试脚本」这条验收要求有真实产物。

生成的 JMX 是 JMeter 5.6.3 标准格式，已用真实 ``jmeter -n -t`` 跑通：
    jmeter -n -t plan.jmx -l result.jtl -e -o report/

**JMeter jmx 的结构硬约束**（写错会导致
``ListedHashTree cannot be cast to TestElement``）：
- 根是 ``<jmeterTestPlan><hashTree>``；
- ``hashTree`` 里**每个 TestElement 后面必须紧跟一个 ``<hashTree>``**，
  用来装它的子元素；没有子元素也要写 ``<hashTree/>``；
- 所以本模块用 ``_El``（元素）+ 递归序列化，而不是线性拼字符串。

覆盖能力：线程组（VU/ramp-up/时长/循环）、User Defined Variables、HTTP 请求
（headers/params/raw body）、响应断言（状态码/响应时间/包含/不包含/JSONPath）、
提取器（JSONPath/正则/Header）、CSV 数据集、思考时间、SLA 汇总报告。
"""
from __future__ import annotations

import hashlib
import re
from typing import Any
from xml.sax.saxutils import escape

VAR_RE = re.compile(r"\$\{([A-Za-z0-9_一-龥]+)\}")
METHODS_WITH_BODY = {"POST", "PUT", "PATCH", "DELETE"}

# 属性元素：必须内联在所属 TestElement 标签内部，不能包 hashTree。
# 这是 jmx 最易踩的坑 —— 把它们当测试树节点会让 JMeter 报
# 「ListedHashTree cannot be cast to TestElement」或直接解析失败。
_PROPERTY_TAGS = {
    "stringProp", "boolProp", "intProp", "longProp", "doubleProp",
    "elementProp", "collectionProp", "objProp", "name", "value",
}

# 测试树节点：它们的子元素必须由 hashTree 包裹。
_TREE_TAGS = {
    "TestPlan", "ThreadGroup", "HTTPSamplerProxy", "CSVDataSet",
    "HeaderManager", "ResponseAssertion", "DurationAssertion", "JSONPathAssertion",
    "JSONPostProcessor", "RegexExtractor", "HeaderExtractor", "TestAction",
    "ResultCollector", "ConstantThroughputTimer",
}


def _attr(value: Any) -> str:
    return escape(str(value if value is not None else ""), {'"': "&quot;"})


def _text(value: Any) -> str:
    return escape(str(value if value is not None else ""))


class _El:
    """一个 jmx 元素 + 它的子元素列表。序列化时自动补 hashTree 包装。"""

    def __init__(self, tag: str, attrs: dict[str, Any] | None = None,
                 text: str | None = None) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.text = text
        self.children: list[_El] = []

    def add(self, child: "_El | None") -> "_El":
        if child is not None:
            self.children.append(child)
        return self

    def render(self, depth: int = 0) -> list[str]:
        """渲染元素本体。

        规则：**属性元素总是内联**（不管父级是什么），测试树节点的子节点留给 _wrap。
        这是 jmx 的核心约束 —— 属性写在元素标签内部，树节点才配 hashTree。
        """
        pad = "  " * depth
        rendered = "".join(f' {k}="{_attr(v)}"' for k, v in self.attrs.items())
        lines: list[str] = []
        if self.text is not None and not self.children:
            lines.append(f"{pad}<{self.tag}{rendered}>{_text(self.text)}</{self.tag}>")
            return lines
        if not self.children:
            lines.append(f"{pad}<{self.tag}{rendered}/>")
            return lines
        lines.append(f"{pad}<{self.tag}{rendered}>")
        for child in self.children:
            if child.tag in _PROPERTY_TAGS:
                # 属性元素：内联
                lines.extend(child.render(depth + 1))
            # 测试树节点的子节点：由 _wrap 在元素闭合后补 hashTree
        lines.append(f"{pad}</{self.tag}>")
        return lines


def _wrap(element: _El) -> list[str]:
    """输出「元素本体 + 紧跟的 hashTree(非属性子元素)」。

    属性元素已在 render 里内联，这里只处理测试树节点子元素。
    """
    lines = element.render(0)
    if element.tag not in _TREE_TAGS:
        return lines
    tree_children = [c for c in element.children if c.tag not in _PROPERTY_TAGS]
    if not tree_children:
        lines.append("  <hashTree/>")
        return lines
    lines.append("  <hashTree>")
    for child in tree_children:
        for line in _wrap(child):
            lines.append("  " + line)
    lines.append("  </hashTree>")
    return lines


def _stable_name(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _prop(tag: str, name: str, value: Any) -> _El:
    return _El(tag, {"name": name}, str(value))


def _element_prop(name: str, element_type: str, **extra: Any) -> _El:
    attrs = {"name": name, "elementType": element_type}
    attrs.update(extra)
    return _El("elementProp", attrs)


# ---------------- 变量校验 ----------------

def _known_vars(scenario: dict[str, Any], dataset: dict[str, Any] | None) -> set[str]:
    known = {v.get("name") for v in scenario.get("variables") or [] if v.get("name")}
    if dataset:
        known.update(dataset.get("columns") or [])
    for step in scenario.get("steps") or []:
        for ex in step.get("extractors") or []:
            if ex.get("name"):
                known.add(ex["name"])
    return {k for k in known if k}


def _validate_vars(scenario: dict[str, Any], dataset: dict[str, Any] | None) -> None:
    from fastapi import HTTPException

    known = _known_vars(scenario, dataset)
    for index, step in enumerate(scenario.get("steps") or []):
        where = f"第 {index + 1} 个步骤「{step.get('name')}」"
        blobs = [step.get("url") or "", step.get("body") or ""]
        for pair in (step.get("headers") or []) + (step.get("params") or []):
            blobs.extend([str(pair.get("name") or ""), str(pair.get("value") or "")])
        for blob in blobs:
            for name in VAR_RE.findall(blob):
                if name not in known:
                    raise HTTPException(
                        400,
                        f"{where} 引用了未定义的变量 ${{{name}}}，"
                        f"请先在场景变量、提取器或数据集中定义",
                    )


# ---------------- 各构件 ----------------

def _user_variables(scenario: dict[str, Any]) -> _El | None:
    variables = [v for v in scenario.get("variables") or [] if v.get("name")]
    if not variables:
        return None
    args = _element_prop("Arguments.arguments", "Arguments", guiclass="ArgumentsPanel",
                         testclass="Arguments", testname="场景变量", enabled="true")
    for var in variables:
        vname = str(var.get("name"))
        prop = _element_prop(vname, "Argument")
        prop.add(_prop("stringProp", "Argument.value", var.get("value") or ""))
        prop.add(_prop("stringProp", "Argument.metadata", ""))
        args.add(prop)
    return args


def _csv_dataset(dataset: dict[str, Any]) -> _El:
    el = _El("CSVDataSet", {"guiclass": "TestBeanGUI", "testclass": "CSVDataSet",
                            "testname": f"数据集 · {dataset.get('name') or 'dataset'}",
                            "enabled": "true"})
    el.add(_prop("stringProp", "TestPlan.comments", ""))
    el.add(_prop("stringProp", "delimiter", dataset.get("delimiter") or ","))
    el.add(_prop("stringProp", "fileEncoding", "UTF-8"))
    el.add(_prop("stringProp", "filename", "data.csv"))
    el.add(_prop("boolProp", "quotedData", "false"))
    el.add(_prop("boolProp", "recycle", "false"))
    el.add(_prop("stringProp", "shareMode", "shareMode.all"))
    el.add(_prop("boolProp", "stopThread", "true"))
    el.add(_prop("stringProp", "variableNames", ",".join(dataset.get("columns") or [])))
    el.add(_prop("boolProp", "ignoreFirstLine",
                 "true" if dataset.get("hasHeader", True) else "false"))
    return el


def _thread_group(scenario: dict[str, Any]) -> _El:
    thread = scenario.get("thread") or {}
    vus = max(1, int(thread.get("vus") or 1))
    ramp = max(0, int(thread.get("rampUpSeconds") or 0))
    duration = max(0, int(thread.get("durationSeconds") or 0))
    loops = max(0, int(thread.get("loops") or 0))
    name = f"线程组 · {scenario.get('name') or '未命名场景'}"

    el = _El("ThreadGroup", {"guiclass": "ThreadGroupGui", "testclass": "ThreadGroup",
                             "testname": name, "enabled": "true"})
    # 顺序与官方样例一致：main_controller 在最前
    ctrl = _element_prop("ThreadGroup.main_controller", "LoopController",
                         guiclass="LoopControlPanel", testclass="LoopController",
                         testname="循环控制器", enabled="true")
    ctrl.add(_prop("boolProp", "LoopController.continue_forever",
                   "false" if loops > 0 else "true"))
    ctrl.add(_prop("intProp", "LoopController.loops", loops if loops > 0 else -1))
    el.add(ctrl)
    el.add(_prop("stringProp", "ThreadGroup.num_threads", vus))
    el.add(_prop("stringProp", "ThreadGroup.ramp_time", ramp))
    # 有 duration 走调度器；否则按循环次数
    el.add(_prop("boolProp", "ThreadGroup.scheduler", "true" if duration > 0 else "false"))
    el.add(_prop("stringProp", "ThreadGroup.on_sample_error", "continue"))
    el.add(_prop("stringProp", "ThreadGroup.duration", duration if duration > 0 else ""))
    el.add(_prop("stringProp", "ThreadGroup.delay", ""))
    return el


def _headers(step: dict[str, Any]) -> _El | None:
    headers = [h for h in step.get("headers") or [] if h.get("name")]
    if not headers:
        return None
    el = _El("HeaderManager", {"guiclass": "HeaderPanel", "testclass": "HeaderManager",
                               "testname": "请求头", "enabled": "true"})
    coll = _El("collectionProp", {"name": "HeaderManager.headers"})
    for pair in headers:
        prop = _element_prop("", "Header")
        prop.add(_prop("stringProp", "Header.name", pair.get("name")))
        prop.add(_prop("stringProp", "Header.value", pair.get("value") or ""))
        coll.add(prop)
    el.add(coll)
    return el


def _extractor(ex: dict[str, Any]) -> _El | None:
    ex_type = str(ex.get("type") or "jsonpath")
    name = str(ex.get("name") or "")
    expr = str(ex.get("expr") or "")
    default = str(ex.get("defaultValue") or "")
    index = int(ex.get("index") or 0)
    label = f"提取 {name}"
    if not name or not expr:
        return None

    if ex_type == "jsonpath":
        el = _El("JSONPostProcessor", {"guiclass": "JSONPostProcessorGui",
                                       "testclass": "JSONPostProcessor",
                                       "testname": label, "enabled": "true"})
        el.add(_prop("stringProp", "JSONPostProcessor.referenceNames", name))
        el.add(_prop("stringProp", "JSONPostProcessor.jsonPathExprs", expr))
        el.add(_prop("stringProp", "JSONPostProcessor.match_numbers", index))
        el.add(_prop("stringProp", "JSONPostProcessor.defaultValues", default))
        el.add(_prop("boolProp", "JSONPostProcessor.compute_concat", "false"))
        return el
    if ex_type == "regex":
        el = _El("RegexExtractor", {"guiclass": "RegexExtractorGui",
                                    "testclass": "RegexExtractor",
                                    "testname": label, "enabled": "true"})
        el.add(_prop("stringProp", "RegexExtractor.refname", name))
        el.add(_prop("stringProp", "RegexExtractor.regex", expr))
        el.add(_prop("stringProp", "RegexExtractor.template", "$1$"))
        el.add(_prop("stringProp", "RegexExtractor.match_number", index + 1))
        el.add(_prop("stringProp", "RegexExtractor.default", default))
        el.add(_prop("boolProp", "RegexExtractor.useHeaders", "false"))
        return el
    el = _El("HeaderExtractor", {"guiclass": "BoundaryExtractorGui",
                                 "testclass": "HeaderExtractor",
                                 "testname": label, "enabled": "true"})
    el.add(_prop("stringProp", "HeaderExtractor.headerName", expr))
    el.add(_prop("stringProp", "HeaderExtractor.refname", name))
    el.add(_prop("stringProp", "HeaderExtractor.default", default))
    return el


def _assertion(asrt: dict[str, Any]) -> _El | None:
    asrt_type = str(asrt.get("type") or "status")
    target = str(asrt.get("target") or "")
    expected = str(asrt.get("expected") or "")

    if asrt_type == "status":
        codes = [c.strip() for c in re.split(r"[,，\s]+", expected or "200") if c.strip()]
        el = _El("ResponseAssertion", {"guiclass": "AssertionGui",
                                       "testclass": "ResponseAssertion",
                                       "testname": f"断言 状态码 ∈ {','.join(codes)}",
                                       "enabled": "true"})
        coll = _El("collectionProp", {"name": "Asserion.test_strings"})
        for code in codes:
            coll.add(_prop("stringProp", _stable_name(code), code))
        el.add(coll)
        el.add(_prop("stringProp", "Assertion.custom_message", ""))
        el.add(_prop("stringProp", "Assertion.test_field", "Assertion.response_code"))
        el.add(_prop("boolProp", "Assertion.assume_success", "false"))
        el.add(_prop("intProp", "Assertion.test_type", 8))  # 8 = 匹配（OR）
        return el
    if asrt_type == "rt":
        limit = expected or "500"
        el = _El("DurationAssertion", {"guiclass": "DurationAssertionGui",
                                       "testclass": "DurationAssertion",
                                       "testname": f"断言 响应时间 ≤ {limit}ms",
                                       "enabled": "true"})
        el.add(_prop("stringProp", "DurationAssertion.duration", limit))
        return el
    if asrt_type == "jsonEquals":
        el = _El("JSONPathAssertion", {"guiclass": "JSONPathAssertionGui",
                                       "testclass": "JSONPathAssertion",
                                       "testname": f"断言 JSONPath {target or '$'}",
                                       "enabled": "true"})
        el.add(_prop("stringProp", "JSON_PATH", target or "$"))
        el.add(_prop("stringProp", "EXPECTED_VALUE", expected))
        el.add(_prop("boolProp", "JSONVALIDATION", "true"))
        el.add(_prop("boolProp", "EXPECT_NULL", "false"))
        el.add(_prop("boolProp", "INVERT", "false"))
        el.add(_prop("boolProp", "ISREGEX", "false"))
        return el
    if asrt_type not in ("contains", "notContains"):
        return None
    invert = asrt_type == "notContains"
    el = _El("ResponseAssertion", {"guiclass": "AssertionGui",
                                   "testclass": "ResponseAssertion",
                                   "testname": f"断言 {'不包含' if invert else '包含'} {expected[:30]}",
                                   "enabled": "true"})
    coll = _El("collectionProp", {"name": "Asserion.test_strings"})
    coll.add(_prop("stringProp", _stable_name(expected), expected))
    el.add(coll)
    el.add(_prop("stringProp", "Assertion.custom_message", ""))
    el.add(_prop("stringProp", "Assertion.test_field", "Assertion.response_data"))
    el.add(_prop("boolProp", "Assertion.assume_success", "false"))
    el.add(_prop("intProp", "Assertion.test_type", 6 if invert else 2))
    return el


def _resolve_url(url: str, scenario: dict[str, Any]) -> str:
    """把 URL 里的 ${var} 用场景变量值替换，便于生成期拆分 domain/path。

    只做单轮替换（变量值里若还含变量则保留原样，由 JMeter 运行期处理）。
    """
    variables = {str(v.get("name")): str(v.get("value") or "")
                 for v in scenario.get("variables") or [] if v.get("name")}

    def sub(match: re.Match[str]) -> str:
        name = match.group(1)
        return variables.get(name, match.group(0))

    return VAR_RE.sub(sub, url)


def _http_sampler(step: dict[str, Any], index: int, scenario: dict[str, Any]) -> _El:
    method = str(step.get("method") or "GET").upper()
    url = str(step.get("url") or "")
    body_type = str(step.get("bodyType") or "none")
    body = str(step.get("body") or "")
    name = f"{index + 1}. {step.get('name')}"

    el = _El("HTTPSamplerProxy", {"guiclass": "HttpTestSampleGui",
                                  "testclass": "HTTPSamplerProxy",
                                  "testname": name, "enabled": "true"})

    args = _element_prop("HTTPsampler.Arguments", "Arguments", guiclass="HTTPArgumentsPanel",
                         testclass="Arguments", testname="请求参数", enabled="true")
    coll = _El("collectionProp", {"name": "Arguments.arguments"})
    if method in METHODS_WITH_BODY and body_type in ("json", "text", "form") and body:
        # raw body：JMeter 用「空名参数」表达
        prop = _element_prop("", "HTTPArgument")
        prop.add(_prop("boolProp", "HTTPArgument.always_encode", "false"))
        prop.add(_prop("stringProp", "Argument.value", body))
        prop.add(_prop("stringProp", "Argument.metadata", "="))
        coll.add(prop)
    else:
        for pair in step.get("params") or []:
            pname = str(pair.get("name") or "")
            if not pname:
                continue
            prop = _element_prop(pname, "HTTPArgument")
            prop.add(_prop("boolProp", "HTTPArgument.always_encode", "true"))
            prop.add(_prop("stringProp", "Argument.value", pair.get("value") or ""))
            prop.add(_prop("stringProp", "Argument.metadata", "="))
            prop.add(_prop("boolProp", "HTTPArgument.use_equals", "true"))
            prop.add(_prop("stringProp", "Argument.name", pname))
            coll.add(prop)
    args.add(coll)
    el.add(args)

    # URL 拆分：含 scheme 时拆 domain/path/protocol。
    # 注意 URL 里可能带 ${var}（如 ${baseUrl}/healthz）——此时不能直接 split，
    # 否则 JMeter 拿到 path="${baseUrl}/healthz" 且 domain 为空，无法解析目标。
    # 处理方式：把变量先替换成场景里的实际值（生成期求值），再做拆分；
    # 替换不了（变量值本身也是变量）时退回「整串放 path」并标记为完整 URL。
    resolved = _resolve_url(url, scenario)
    if "://" in resolved:
        scheme, rest = resolved.split("://", 1)
        host_port, _, path = rest.partition("/")
        # domain 与 port 必须分开：JMeter 把带端口的 domain 当 IPv6 解析，
        # 会报 Unrecognized IPv6 address format。
        if host_port.startswith("["):
            # IPv6 字面量：形如 [::1]:8000
            close = host_port.find("]")
            host = host_port[: close + 1] if close >= 0 else host_port
            port = host_port[close + 2:] if close >= 0 and ":" in host_port[close:] else ""
        elif ":" in host_port:
            host, port = host_port.rsplit(":", 1)
        else:
            host, port = host_port, ""
        el.add(_prop("stringProp", "HTTPSampler.domain", host))
        el.add(_prop("stringProp", "HTTPSampler.port", port))
        el.add(_prop("stringProp", "HTTPSampler.protocol", scheme))
        el.add(_prop("stringProp", "HTTPSampler.contentEncoding", "UTF-8"))
        el.add(_prop("stringProp", "HTTPSampler.path", "/" + path))
    else:
        # 没有 scheme：当成相对路径（JMeter 会用「服务器名称或IP」为空时的默认行为）
        el.add(_prop("stringProp", "HTTPSampler.domain", ""))
        el.add(_prop("stringProp", "HTTPSampler.port", ""))
        el.add(_prop("stringProp", "HTTPSampler.protocol", ""))
        el.add(_prop("stringProp", "HTTPSampler.contentEncoding", "UTF-8"))
        el.add(_prop("stringProp", "HTTPSampler.path", url))
    el.add(_prop("stringProp", "HTTPSampler.method", method))
    el.add(_prop("boolProp", "HTTPSampler.follow_redirects", "true"))
    el.add(_prop("boolProp", "HTTPSampler.auto_redirects", "false"))
    el.add(_prop("boolProp", "HTTPSampler.use_keepalive", "true"))
    el.add(_prop("boolProp", "HTTPSampler.DO_MULTIPART_POST",
                 "true" if body_type == "form" else "false"))
    el.add(_prop("stringProp", "HTTPSampler.embedded_url_re", ""))

    # 子元素：headers → extractors → assertions → thinkTime
    for child in (_headers(step),):
        el.add(child)
    for ex in step.get("extractors") or []:
        el.add(_extractor(ex))
    for asrt in step.get("assertions") or []:
        el.add(_assertion(asrt))
    think = int(step.get("thinkTime") or 0)
    if think > 0:
        pause = _El("TestAction", {"guiclass": "TestBeanGUI", "testclass": "TestAction",
                                   "testname": f"{name} · 思考 {think}s", "enabled": "true"})
        pause.add(_prop("stringProp", "ActionProcessor.actionType", "PAUSE"))
        pause.add(_prop("stringProp", "ActionProcessor.pauseTime", think * 1000))
        pause.add(_prop("stringProp", "ActionProcessor.duration", "1"))
        el.add(pause)
    return el


def _throughput_timer(scenario: dict[str, Any]) -> _El | None:
    """限速：按「每 VU 每秒 1 次请求」控制，避免 5 个线程把目标打爆。

    JMeter 默认线程会全速循环，压测小服务时会产生几十万请求把日志撑爆。
    这里加 ConstantThroughputTimer，targetThroughput 单位是「每分钟样本数」，
    按 vus * 60 算，即每 VU 每秒 1 次 —— 与 k6 的 constant-arrival-rate 语义接近。
    """
    thread = scenario.get("thread") or {}
    vus = max(1, int(thread.get("vus") or 1))
    timer = _El("ConstantThroughputTimer", {"guiclass": "ConstantThroughputTimerGui",
                                            "testclass": "ConstantThroughputTimer",
                                            "testname": f"限速 {vus * 60}/min（每 VU 每秒 1 次）",
                                            "enabled": "true"})
    # calcMode 是 1-based（见 ConstantThroughputTimerResources.properties）：
    #   1=this thread only  2=all active threads  3=all active threads in current group …
    # 用 1 时 throughput 是「单线程每分钟样本数」，多线程自然叠加成总速率。
    timer.add(_prop("intProp", "calcMode", 1))
    timer.add(_prop("stringProp", "throughput", "60"))
    return timer


def _sla_listener(scenario: dict[str, Any]) -> _El | None:
    sla = scenario.get("sla") or {}
    p95 = int(sla.get("p95Ms") or 0)
    if p95 <= 0:
        return None
    el = _El("ResultCollector", {"guiclass": "SummaryReport", "testclass": "ResultCollector",
                                 "testname": f"汇总报告 · SLA P95 ≤ {p95}ms",
                                 "enabled": "true"})
    el.add(_prop("boolProp", "ResultCollector.error_logging", "false"))
    obj = _El("objProp")
    obj.add(_El("name", None, "saveConfig"))
    obj.add(_El("value", {"class": "SampleSaveConfiguration"}))
    el.add(obj)
    el.add(_prop("stringProp", "filename", ""))
    return el


def build_jmx(scenario: dict[str, Any], dataset: dict[str, Any] | None = None) -> str:
    """把场景配置生成 JMeter JMX 文本（可直接 jmeter -n -t 执行）。"""
    _validate_vars(scenario, dataset)

    plan = _El("TestPlan", {"guiclass": "TestPlanGui", "testclass": "TestPlan",
                            "testname": scenario.get("name") or "压测计划", "enabled": "true"})
    plan.add(_prop("stringProp", "TestPlan.comments", scenario.get("description") or ""))
    plan.add(_prop("boolProp", "TestPlan.functional_mode", "false"))
    plan.add(_prop("boolProp", "TestPlan.serialize_threadgroups", "false"))
    vars_el = _user_variables(scenario)
    if vars_el is not None:
        plan.add(vars_el)
    else:
        empty = _element_prop("TestPlan.user_defined_variables", "Arguments",
                              guiclass="ArgumentsPanel", testclass="Arguments",
                              testname="User Defined Variables", enabled="true")
        empty.add(_El("collectionProp", {"name": "Arguments.arguments"}))
        plan.add(empty)
    plan.add(_prop("stringProp", "TestPlan.user_define_classpath", ""))

    thread = _thread_group(scenario)
    if dataset:
        thread.add(_csv_dataset(dataset))
    for index, step in enumerate(scenario.get("steps") or []):
        thread.add(_http_sampler(step, index, scenario))
    timer = _throughput_timer(scenario)
    if timer is not None:
        thread.add(timer)
    listener = _sla_listener(scenario)
    if listener is not None:
        thread.add(listener)
    # 线程组作为 TestPlan 的子元素（TestPlan 的 hashTree 里）
    plan.add(thread)

    body: list[str] = ['<?xml version="1.0" encoding="UTF-8"?>',
                       '<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">',
                       "  <hashTree>"]
    # TestPlan 本体 + 其 hashTree（里面装线程组）
    for line in _wrap(plan):
        body.append("    " + line)
    body.append("  </hashTree>")
    body.append("</jmeterTestPlan>")
    return "\n".join(body)


def find_jmeter() -> str:
    """定位 jmeter 可执行文件。优先环境变量，其次 PATH，最后常见安装目录。"""
    import os
    import shutil
    from pathlib import Path

    env_path = os.getenv("JMETER_BIN") or os.getenv("JMETER_HOME")
    if env_path:
        candidate = Path(env_path)
        if candidate.is_file():
            return str(candidate)
        for name in ("jmeter.bat", "jmeter"):
            if (candidate / "bin" / name).is_file():
                return str(candidate / "bin" / name)
    found = shutil.which("jmeter")
    if found:
        return found
    for candidate in (
        r"D:\environment\jmeter\bin\jmeter.bat",
        r"D:\environment\apache-jmeter\bin\jmeter.bat",
        r"C:\apache-jmeter\bin\jmeter.bat",
        "/opt/jmeter/bin/jmeter",
        "/usr/local/bin/jmeter",
    ):
        if Path(candidate).is_file():
            return candidate
    return ""
