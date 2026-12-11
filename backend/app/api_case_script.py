"""接口用例 → 独立 pytest 脚本（D1：用例产出脚本文件，执行时不再依赖 LLM 生成）。

每个 API 用例生成时同时携带 `script`（可独立 `pytest` 运行的 Python 文件内容）。
脚本内嵌断言明细；执行环境与凭据从环境变量注入（BASE_URL/ADMIN_USER/ADMIN_PASS/C_PHONE/C_SMS）。
断言口径与平台执行器一致（code=0 成功；4xx 或 200+非0业务码 为鉴权拒绝）。
"""
from __future__ import annotations

import json
import re
from typing import Any

_HEADER = '''import json
import os
import re
import urllib.request
import urllib.error

BASE_URL = os.environ.get("BASE_URL", "").rstrip("/")


def _json_path_values(data, expr):
    """带通配的 JSONPath 取值（与平台执行器口径一致）。"""
    path = expr[1:] if str(expr).startswith("$") else str(expr)
    path = path.lstrip(".")
    current = [data]
    for token in re.findall(r"\\[[^\\]]*\\]|[^.\\[\\]]+", path):
        nxt = []
        if token == "[*]":
            for item in current:
                if isinstance(item, list):
                    nxt.extend(item)
                elif isinstance(item, dict):
                    nxt.extend(item.values())
            current = nxt
            continue
        indexed = re.fullmatch(r"\\[(\\d+)\\]", token)
        if indexed:
            index = int(indexed.group(1))
            for item in current:
                if isinstance(item, (list, tuple)) and index < len(item):
                    nxt.append(item[index])
            current = nxt
            continue
        if token.startswith("["):
            return []
        for item in current:
            if isinstance(item, dict) and token in item:
                nxt.append(item[token])
            elif token.isdigit() and isinstance(item, (list, tuple)) and int(token) < len(item):
                nxt.append(item[int(token)])
        current = nxt
    return current


def _token():
    """按接口归属端登录取 token（管理端 /admin/**，C 端 /api/**）。"""
    if PATH.startswith("/api/"):
        body = {"phone": os.environ.get("C_PHONE", ""), "code": os.environ.get("C_SMS", ""), "clientType": "web"}
        url = BASE_URL + "/api/auth/login"
    else:
        body = {"username": os.environ.get("ADMIN_USER", ""), "password": os.environ.get("ADMIN_PASS", "")}
        url = BASE_URL + "/admin/auth/login"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.loads(r.read().decode())
    return str((data.get("data") or {}).get("accessToken", ""))


def _call(token=""):
    headers = {"X-Request-Id": "aitp-pytest", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(BODY).encode() if BODY is not None else None
    req = urllib.request.Request(BASE_URL + PATH, data=data, method=METHOD, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read().decode()
            return r.status, dict(r.headers), json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        return e.code, dict(e.headers or {}), json.loads(raw) if raw else {}

'''


def _fn_name(case_id: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", case_id.lower()) or "case"


def to_pytest(case: dict[str, Any]) -> str:
    """单条用例 → 可独立运行的 pytest 脚本。"""
    related = str(case.get("relatedApi") or "")
    m = re.match(r"(GET|POST|PUT|DELETE|PATCH)\s+(\S+)", related)
    if not m:
        return ""
    method, path = m.group(1), m.group(2)
    # 用例显式 query（义务定向的分页边界用例）拼进 PATH
    if case.get("requestQuery"):
        path = path + "?" + str(case["requestQuery"]).lstrip("?")
    assertions = case.get("assertions") or []
    needs_auth = "鉴权缺失" not in str(case.get("designMethod") or "")

    lines: list[str] = [_HEADER]
    lines.append(f'"""{case.get("title", "")}（{related} · 需求 {case.get("requirementId", "")}）"""')
    lines.append(f"PATH = {path!r}")
    lines.append(f"METHOD = {method!r}")
    lines.append(f"BODY = {json.dumps(case.get('requestBody'), ensure_ascii=False)}")
    lines.append("")
    lines.append("")
    lines.append(f"def test_{_fn_name(case.get('id', 'case'))}():")
    lines.append(f"    status, headers, data = _call(_token() if {needs_auth!r} else '')")

    if not assertions:
        lines.append("    assert status < 500  # 无断言时至少保证服务不 500")
    for a in assertions:
        kind = a.get("type", "")
        expr = a.get("expression", "")
        expected = str(a.get("expected", ""))
        if kind == "状态码":
            lines.append(f"    assert status == {expected}, f'状态码 期望 {expected} 实际 {{status}}'")
        elif kind == "响应头包含":
            lines.append(f"    assert {expected.lower()!r} in headers.get({expr!r}, '').lower(), '响应头缺 {expr}'")
        elif kind == "JSONPath":
            lines.append(f"    assert str(data.get('code')) == {expected!r}, '业务码不符'")
        elif kind == "响应包含":
            lines.append(f"    _values = _json_path_values(data, {expr!r})")
            lines.append(
                f"    assert any({expected!r} in (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) "
                f"for v in _values), f'响应未包含 {expected}'")
        elif kind == "响应字段存在":
            lines.append(f"    assert data.get('data') is not None, '响应字段缺失 {expr}'")
        elif kind == "被拒绝":
            lines.append("    assert (400 <= status < 500) or (status == 200 and str(data.get('code')) not in ('0', 'None')), '应被拒绝'")
    return "\n".join(lines) + "\n"
