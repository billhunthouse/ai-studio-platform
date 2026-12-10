"""场景配置 → k6 JavaScript 脚本生成。

生成物是标准 k6 脚本：排障时可直接 `k6 run script.js` 本地复现。生成器只覆盖
场景配置能表达的能力（执行器、步骤、提取、断言、思考时间、SLA 阈值、CSV 数据集）。

变量处理分两段：
- 生成期：扫描所有字符串中的 ``${name}``，未知变量直接报错并指出步骤位置（不让错误拖到运行期）；
- 运行期：脚本内的 ``resolve()`` 只做查表替换，不做字符串拼接求值。
"""
from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException

VAR_RE = re.compile(r"\$\{([A-Za-z0-9_一-龥]+)\}")


def _js(value: Any) -> str:
    """把 Python 值写成 JS 字面量（字符串用 JSON 转义，避免引号/换行注入）。"""
    import json

    return json.dumps(value, ensure_ascii=False)


def _scan_vars(text: str, known: set[str], where: str) -> None:
    for name in VAR_RE.findall(text or ""):
        if name not in known:
            raise HTTPException(400, f"{where} 引用了未定义的变量 ${{{name}}}，请先在场景变量、提取器或数据集中定义")


def _collect_known(scenario: dict[str, Any], dataset: dict[str, Any] | None) -> tuple[set[str], list[dict[str, Any]]]:
    """按步骤顺序推进可用变量集合，同时校验每个步骤引用的变量都已定义。"""
    known = {v.get("name") for v in scenario.get("variables") or [] if v.get("name")}
    if dataset:
        known.update(dataset.get("columns") or [])
    for index, step in enumerate(scenario.get("steps") or []):
        where = f"第 {index + 1} 个步骤「{step.get('name')}」"
        for pair in (step.get("headers") or []) + (step.get("params") or []):
            _scan_vars(pair.get("value", ""), known, where)
        _scan_vars(step.get("url", ""), known, where)
        _scan_vars(step.get("body", ""), known, where)
        for asrt in step.get("assertions") or []:
            _scan_vars(str(asrt.get("expected", "")), known, where)
            _scan_vars(str(asrt.get("target", "")), known, where)
        for ex in step.get("extractors") or []:
            known.add(ex["name"])  # 本步骤提取的变量供后续步骤使用
    return known, list(scenario.get("steps") or [])


def _method_call(step: dict[str, Any]) -> str:
    method = step.get("method", "GET")
    if method == "GET":
        return "http.get(url, params)"
    if method == "HEAD":
        return "http.head(url, params)"
    return f'http.request("{method}", url, payload, params)'


def _step_body(step: dict[str, Any], index: int) -> str:
    name = step.get("name") or f"步骤 {index + 1}"
    lines: list[str] = [f"    group({_js(name)}, function () {{"]
    lines.append(f"      var url = resolve({_js(step.get('url', ''))}, ctx);")

    # 查询参数
    params = step.get("params") or []
    if params:
        lines.append("      var query = [];")
        for pair in params:
            lines.append(
                f"      query.push(encodeURIComponent({_js(pair['name'])}) + '=' + encodeURIComponent(resolve({_js(pair['value'])}, ctx)));"
            )
        lines.append("      url = url + (url.indexOf('?') === -1 ? '?' : '&') + query.join('&');")

    # 请求头
    lines.append("      var headers = {};")
    for pair in step.get("headers") or []:
        lines.append(f"      headers[{_js(pair['name'])}] = resolve({_js(pair['value'])}, ctx);")

    body_type = step.get("bodyType") or "none"
    lines.append("      var payload = null;")
    if body_type == "json":
        lines.append('      if (!headers["Content-Type"]) headers["Content-Type"] = "application/json";')
        lines.append(f"      payload = resolve({_js(step.get('body', ''))}, ctx);")
    elif body_type == "form":
        lines.append('      if (!headers["Content-Type"]) headers["Content-Type"] = "application/x-www-form-urlencoded";')
        lines.append(f"      payload = resolve({_js(step.get('body', ''))}, ctx);")
    elif body_type == "text":
        lines.append(f"      payload = resolve({_js(step.get('body', ''))}, ctx);")

    lines.append(f"      var params = {{ headers: headers, tags: {{ name: {_js(name)} }} }};")
    lines.append(f"      var res = {_method_call(step)};")

    # 断言
    for asrt in step.get("assertions") or []:
        kind = asrt.get("type")
        expected = asrt.get("expected", "")
        label = {
            "status": f"状态码 {expected}",
            "rt": f"响应时间 ≤{expected}ms",
            "contains": f"包含「{expected[:20]}」",
            "notContains": f"不包含「{expected[:20]}」",
            "jsonEquals": f"{asrt.get('target', '')} = {expected[:20]}",
        }.get(kind, kind or "断言")
        if kind == "status":
            expr = f"(r) => r.status === Number({_js(expected)})"
        elif kind == "rt":
            expr = f"(r) => r.timings.duration <= Number({_js(expected)})"
        elif kind == "contains":
            expr = f"(r) => String(r.body).indexOf({_js(expected)}) !== -1"
        elif kind == "notContains":
            expr = f"(r) => String(r.body).indexOf({_js(expected)}) === -1"
        elif kind == "jsonEquals":
            expr = (
                f"(r) => String(pickPath(safeJson(r), {_js(asrt.get('target', ''))})) "
                f"=== resolve({_js(expected)}, ctx)"
            )
        else:
            continue
        lines.append(f"      check(res, {{ {_js(f'{name} · {label}')}: {expr} }});")

    # 变量提取
    for ex in step.get("extractors") or []:
        var = _js(ex["name"])
        expr = _js(ex.get("expr", ""))
        idx = int(ex.get("index") or 0)
        if ex.get("type") == "jsonpath":
            lines.append(f"      var _v = pickPath(safeJson(res), {expr});")
        elif ex.get("type") == "regex":
            lines.append(f"      var _v = pickRegex(String(res.body), {expr}, {idx});")
        else:
            lines.append(f"      var _v = pickHeader(res, {expr});")
        default = ex.get("defaultValue")
        if default:
            lines.append(f"      if (_v === undefined || _v === null || _v === '') _v = {_js(default)};")
        lines.append(f"      ctx[{var}] = _v === undefined || _v === null ? '' : String(_v);")

    lines.append("    });")
    think = int(step.get("thinkTime") or 0)
    if think > 0:
        lines.append(f"    sleep({think});")
    return "\n".join(lines)


def _options_block(scenario: dict[str, Any]) -> str:
    thread = scenario.get("thread") or {}
    vus = int(thread.get("vus") or 10)
    ramp = int(thread.get("rampUpSeconds") or 0)
    duration = int(thread.get("durationSeconds") or 0)
    loops = int(thread.get("loops") or 0)
    sla = scenario.get("sla") or {}

    if duration > 0:
        if ramp > 0:
            # 必须补一个「保压阶段」：ramping-vus 跑完最后一个 stage 就会降为 0 并结束，
            # 只写升压阶段会让「持续 N 秒」实际只跑 ramp-up 那么久。
            scenario_def = (
                "    main: {\n"
                "      executor: 'ramping-vus',\n"
                "      startVUs: 0,\n"
                f"      stages: [{{ duration: '{ramp}s', target: {vus} }}, {{ duration: '{duration}s', target: {vus} }}],\n"
                "      gracefulRampDown: '0s',\n"
                "    },"
            )
        else:
            scenario_def = (
                "    main: {\n"
                "      executor: 'constant-vus',\n"
                f"      vus: {vus},\n"
                f"      duration: '{duration}s',\n"
                "    },"
            )
    else:
        target_iters = vus * (loops or 1)
        scenario_def = (
            "    main: {\n"
            "      executor: 'shared-iterations',\n"
            f"      vus: {vus},\n"
            f"      iterations: {target_iters},\n"
            "    },"
        )

    thresholds = [
        f"    http_req_duration: ['p(95)<{int(sla.get('p95Ms') or 500)}'],",
        f"    http_req_failed: ['rate<{float(sla.get('errorRatePercent') or 1.0) / 100.0:.6f}'],",
    ]
    min_tps = float(sla.get("minTps") or 0)
    if min_tps > 0:
        thresholds.append(f"    http_reqs: ['rate>{min_tps}'],")

    return (
        "export const options = {\n"
        "  scenarios: {\n"
        f"{scenario_def}\n"
        "  },\n"
        "  thresholds: {\n"
        + "\n".join(thresholds)
        + "\n  },\n"
        "};"
    )


HELPERS = r"""
function safeJson(res) {
  try { return res.json(); } catch (e) { return null; }
}

function pathParts(path) {
  var s = String(path === undefined || path === null ? '' : path).trim();
  if (s === '' || s === '$') return [];
  s = s.replace(/^\$\.?/, '');
  var out = [];
  var segs = s.split('.');
  for (var i = 0; i < segs.length; i++) {
    var seg = segs[i];
    var m = seg.match(/^([^\[\]]*)((\[\d+\])*)$/);
    if (!m) { if (seg) out.push(seg); continue; }
    if (m[1]) out.push(m[1]);
    var idxs = m[2].match(/\[\d+\]/g) || [];
    for (var j = 0; j < idxs.length; j++) out.push(Number(idxs[j].slice(1, -1)));
  }
  return out;
}

function pickPath(value, path) {
  var parts = pathParts(path);
  var cur = value;
  for (var i = 0; i < parts.length; i++) {
    if (cur === null || cur === undefined) return undefined;
    cur = cur[parts[i]];
  }
  return cur;
}

function pickRegex(text, pattern, index) {
  var re;
  try { re = new RegExp(pattern, 'g'); } catch (e) { return undefined; }
  var m, i = 0;
  while ((m = re.exec(text)) !== null) {
    if (i === index) return m.length > 1 ? m[1] : m[0];
    i++;
    if (m.index === re.lastIndex) re.lastIndex++;
  }
  return undefined;
}

function pickHeader(res, name) {
  var want = String(name === undefined || name === null ? '' : name).toLowerCase();
  var hs = res && res.headers ? res.headers : {};
  for (var key in hs) {
    if (String(key).toLowerCase() === want) return hs[key];
  }
  return undefined;
}

function resolve(input, ctx) {
  return String(input === undefined || input === null ? '' : input).replace(/\$\{([^}]+)\}/g, function (all, raw) {
    var key = String(raw).trim();
    return ctx[key] === undefined || ctx[key] === null ? '' : String(ctx[key]);
  });
}

function parseCsv(text, delimiter) {
  var rows = [], row = [], field = '', inQuotes = false;
  for (var i = 0; i < text.length; i++) {
    var ch = text.charAt(i);
    if (inQuotes) {
      if (ch === '"') {
        if (text.charAt(i + 1) === '"') { field += '"'; i++; } else { inQuotes = false; }
      } else { field += ch; }
    } else if (ch === '"') { inQuotes = true; }
    else if (ch === delimiter) { row.push(field); field = ''; }
    else if (ch === '\n') { row.push(field); rows.push(row); row = []; field = ''; }
    else if (ch !== '\r') { field += ch; }
  }
  if (field.length || row.length) { row.push(field); rows.push(row); }
  return rows;
}
"""


def build_script(scenario: dict[str, Any], dataset: dict[str, Any] | None = None) -> str:
    """生成 k6 脚本；变量未定义等配置错误在此阶段抛出 400。"""
    _, steps = _collect_known(scenario, dataset)

    variables = scenario.get("variables") or []
    var_lines = []
    for pair in variables:
        var_lines.append(f"  {_js(pair['name'])}: {_js(pair['value'])},\n")
    variables_block = (
        "const VARS = {\n" + "".join(var_lines) + "};" if var_lines else "const VARS = {};"
    )

    dataset_lines: list[str] = []
    if dataset:
        columns = dataset.get("columns") or []
        delimiter = dataset.get("delimiter") or ","
        dataset_lines.append(
            f"const DATASET = new SharedArray('dataset', function () {{\n"
            f"  var text = open('dataset.csv');\n"
            f"  var rows = parseCsv(text, {_js(delimiter)});\n"
            f"  if (rows.length < 2) return [];\n"
            f"  var header = rows[0];\n"
            f"  var out = [];\n"
            f"  for (var i = 1; i < rows.length; i++) {{\n"
            f"    var item = {{}};\n"
            f"    for (var c = 0; c < header.length; c++) {{\n"
            f"      item[header[c]] = rows[i][c] === undefined ? '' : rows[i][c];\n"
            f"    }}\n"
            f"    out.push(item);\n"
            f"  }}\n"
            f"  return out;\n"
            f"}});"
        )
    else:
        dataset_lines.append("const DATASET = [];")
    dataset_comment = f"// 数据集：{', '.join(dataset.get('columns') or [])}" if dataset else "// 未绑定数据集"

    iteration_block = (
        "  if (DATASET.length > 0) {\n"
        "    var idx = (exec.vu.idInTest + exec.scenario.iterationInTest) % DATASET.length;\n"
        "    var row = DATASET[idx];\n"
        "    for (var key in row) { ctx[key] = row[key]; }\n"
        "  }\n"
    )

    step_blocks = "\n".join(_step_body(step, i) for i, step in enumerate(steps))

    imports = "import http from 'k6/http';\nimport { check, group, sleep } from 'k6';\nimport { SharedArray } from 'k6/data';\nimport exec from 'k6/execution';\n"

    return (
        "// 由平台根据压测场景配置生成；请勿手工修改后回传，配置以上游场景为准。\n"
        f"{imports}\n"
        f"{variables_block}\n"
        f"{dataset_comment}\n"
        f"{chr(10).join(dataset_lines)}\n"
        f"{_options_block(scenario)}\n"
        f"{HELPERS}\n"
        "export default function () {\n"
        "  var ctx = {};\n"
        "  for (var key in VARS) { ctx[key] = VARS[key]; }\n"
        f"{iteration_block}"
        f"{step_blocks}\n"
        "}\n"
    )


def dataset_csv(dataset: dict[str, Any]) -> str:
    """把数据集行还原成 CSV 文本（优先保留原始上传内容）。"""
    if dataset.get("rawContent"):
        return str(dataset["rawContent"])
    import csv
    import io

    columns = dataset.get("columns") or []
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in dataset.get("rows") or []:
        writer.writerow({col: row.get(col, "") for col in columns})
    return buffer.getvalue()
