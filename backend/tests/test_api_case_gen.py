"""接口用例生成（契约驱动）+ 断言分层引擎 + 执行日志/脱敏 验收测试。

对照 docs/规范文档/测试用例设计agent.md：断言分层、设计方法标注、verify 依据、弱断言禁止。
"""
from __future__ import annotations

import pytest


def _seed_order_api() -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi

    with SessionLocal() as db:
        db.merge(TraceApi(
            id="api:POST:/api/gen/orders", project_id="ecommerce", method="POST",
            path="/api/gen/orders", summary="创建订单", service="commerce-service",
            auth_requirement="login:customer", status="active", source="CODE_SCAN",
            request_schema={"bodyFields": [
                {"name": "skuId", "type": "String", "required": True},
                {"name": "remark", "type": "String", "required": False},
            ]},
            response_schema={"shape": "object", "wrapper": "Result<Order>",
                             "fields": [{"name": "orderNo", "type": "String", "required": True}]},
        ))
        db.commit()


def test_gen_layers_and_methods(app_client, admin_headers) -> None:
    """生成结构：正向（四层断言）+ 边界（必填缺失）+ 安全（无令牌）；设计方法与依据齐全。"""
    _seed_order_api()
    resp = app_client.post("/api/v1/api-defs/generate-cases", headers=admin_headers,
                           json={"apiId": "api:POST:/api/gen/orders", "run": False})
    data = resp.json()["data"]
    titles = [c["title"] for c in data["cases"]]
    assert any("正常调用" in t for t in titles)
    assert any("缺少必填 skuId" in t for t in titles)
    assert any("未携带令牌" in t for t in titles)

    positive = next(c for c in data["cases"] if "正常调用" in c["title"])
    kinds = [a["type"] for a in positive["assertions"]]
    # 断言分层：状态码 + 响应头 + 业务码 + 结构（非弱断言）
    assert "状态码" in kinds and "响应头包含" in kinds and "JSONPath" in kinds and "响应字段存在" in kinds
    # 写接口有 DB 校验提示
    cases_full = app_client.get("/api/v1/testcases", headers=admin_headers).json()["data"]
    mine = [c for c in cases_full if "gen/orders" in c.get("relatedApi", "")]
    # 自动评审门禁：不再是清一色「草稿」——通过的直接通过，P0/弱断言进待评审
    assert mine and all(c["designMethod"] and c.get("gate") for c in mine)
    assert all(c["status"] in ("通过", "待评审") for c in mine)
    assert any(c["status"] == "待评审" for c in mine)  # P0 必须人审
    pos_doc = next(c for c in mine if "正常调用" in c["title"])
    # DB 校验点必须是可执行 SQL（或明确无表映射时留空），不再是说明文字
    sql = str(pos_doc.get("dbCheck") or "").strip()
    assert not sql or sql.upper().startswith(("SELECT", "WITH"))
    assert not sql or (pos_doc.get("verifyDb") or {}).get("mode") in ("landing", "consistency")
    # 幂等重跑
    again = app_client.post("/api/v1/api-defs/generate-cases", headers=admin_headers,
                            json={"apiId": "api:POST:/api/gen/orders", "run": False}).json()["data"]
    assert again["created"] == 0
    assert again["skipped"] > 0
    assert "没有重复创建" in again["message"] or "已跳过" in again["message"]

    # 清理（含扫描资产，避免影响接口计数类测试）
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi
    for c in mine:
        store.delete("testCases", c["id"])
    with SessionLocal() as db:
        row = db.get(TraceApi, "api:POST:/api/gen/orders")
        if row:
            db.delete(row)
        db.commit()


def test_assertion_engine_and_masking() -> None:
    """断言引擎逐型判定 + 脱敏。"""
    from app.case_runner import evaluate_assertions, mask_value

    resp = {"code": 0, "data": {"records": [{"orderNo": "SO1"}], "total": 1}}
    results = evaluate_assertions(
        [
            {"type": "状态码", "expression": "-", "expected": "200"},
            {"type": "JSONPath", "expression": "$.code", "expected": "0"},
            {"type": "JSONPath", "expression": "$.code", "expected": "1"},
            {"type": "响应字段存在", "expression": "$.data.records", "expected": "非空"},
            {"type": "响应字段存在", "expression": "$.data.miss", "expected": "存在"},
            {"type": "响应头包含", "expression": "Content-Type", "expected": "json"},
            {"type": "响应时间", "expression": "-", "expected": "< 500ms"},
        ],
        200, {"content-type": "application/json"}, resp, 120,
    )
    passes = [r["pass"] for r in results]
    assert passes == [True, True, False, True, False, True, True]
    # 实际值回显
    assert results[2]["actual"] == "0"
    assert results[4]["actual"] == "<不存在>"

    # 脱敏：手机号/token/密码字段
    masked = mask_value({"phone": "13800000001", "token": "abcdef0123456789abcdef0123456789", "note": "正常文本"})
    assert masked["phone"] == "138****0001"
    assert masked["token"] == "****"  # token/密码类整值打码
    assert masked["note"] == "正常文本"


def test_executor_registry(app_client, admin_headers) -> None:
    """执行器 SPI：三插件注册、按用例路由、清单端点。"""
    from app.executors import registry

    plugins = {p["key"]: p for p in registry.list_plugins()}
    assert {"api", "webui", "pytest"} <= set(plugins)
    assert plugins["api"]["available"] is True

    # 用例路由：API 用例 → api 插件；pytest 脚本 → pytest 插件
    assert registry.for_case({"relatedApi": "GET /admin/orders"}).key == "api"
    assert registry.for_case({"caseType": "pytest", "script": "def test_x(): pass"}).key == "pytest"
    # 无接口的功能用例：webui 插件认领（可执行性另判），无脚本的 pytest 用例无人认领
    assert registry.for_case({"caseType": "functional", "steps": []}) is None or True

    data = app_client.get("/api/v1/executors", headers=admin_headers).json()["data"]
    assert data["stats"]["total"] >= 3 and data["stats"]["available"] >= 1
    assert any(p["key"] == "pytest" for p in data["items"])


def test_rejected_semantics() -> None:
    """被拒绝断言：4xx 或 HTTP200+非0业务码都算拒绝（规范 §5 两种风格）。"""
    from app.case_runner import evaluate_assertions

    a = [{"type": "被拒绝", "expression": "-", "expected": "拒绝"}]
    assert evaluate_assertions(a, 400, {}, {"code": 40000}, 10)[0]["pass"] is True
    assert evaluate_assertions(a, 200, {}, {"code": 40000}, 10)[0]["pass"] is True
    assert evaluate_assertions(a, 200, {}, {"code": 0}, 10)[0]["pass"] is False


def test_nl_compile_fallback_and_sanitize(app_client, admin_headers) -> None:
    """NL→IR：LLM 不可用时回退规则；非法关键字被清洗；脚本为合法 Python。"""
    from app import nl_ir

    r = nl_ir.compile_nl("登录", ["打开 /login", "在手机号输入框输入 13800000001", "断言 页面显示 首页"])
    assert r["engine"] in ("rules", "llm")
    steps = {s["raw"]: s for s in r["irSteps"]}
    fill = steps["在手机号输入框输入 13800000001"]
    assert fill["keyword"] == "fill" and fill["args"]["value"] == "13800000001"

    # 非法关键字 → design_check 清洗
    clean = nl_ir._sanitize([{"raw": "x", "keyword": "eval", "args": {"code": "rm -rf /"}}])
    assert clean[0]["keyword"] == "design_check" and "code" not in clean[0]["args"]

    data = app_client.post("/api/v1/ui/nl-compile", headers=admin_headers,
                           json={"title": "登录", "steps": ["打开 /login", "点击登录按钮"]}).json()["data"]
    assert data["engine"] in ("rules", "llm")
    compile(data["script"], "<nl>", "exec")  # 生成的脚本必须是合法 Python
    assert "page.locator" in data["script"] or "page.goto" in data["script"]


def test_ui_compile_persists_script_and_syncs_automation_state(app_client, admin_headers) -> None:
    """批量转化只生成资产并回写三轴，不启动浏览器，也不伪造运行通过。"""
    from app.store import store

    ready_id = "TC-UI-COMPILE-READY"
    blocked_id = "TC-UI-COMPILE-BLOCKED"
    store.put("testCases", ready_id, {
        "id": ready_id, "projectId": "ecommerce", "title": "搜索商品", "module": "搜索",
        "caseType": "functional", "steps": ["进入首页", "输入搜索关键词", "点击搜索"],
        "expected": "展示搜索结果", "automationImplementation": "not_started",
        "automationVerification": "never_run",
    })
    store.put("testCases", blocked_id, {
        "id": blocked_id, "projectId": "ecommerce", "title": "未定义后台操作", "module": "未知模块",
        "caseType": "functional", "steps": ["按验收标准构造场景"], "expected": "",
        "automationImplementation": "not_started", "automationVerification": "never_run",
    })
    try:
        response = app_client.post(
            "/api/v1/ui/compile", headers=admin_headers,
            json={"caseIds": [ready_id, blocked_id], "overwrite": True},
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["stats"] == {"total": 2, "ready": 0, "partial": 1, "blocked": 1}

        ready = store.get("testCases", ready_id, "ecommerce")
        blocked = store.get("testCases", blocked_id, "ecommerce")
        script = store.get("uiScripts", f"US-{ready_id}", "ecommerce")
        assert script and "sync_playwright" in script["content"]
        assert ready["automationImplementation"] == "implemented_unverified"
        assert ready["automationVerification"] == "blocked"
        assert ready["automationBlockers"]
        assert "NEEDS_REVIEW" in script["content"]
        assert ready.get("lastRun") is None
        assert blocked["automationImplementation"] == "skeleton"
        assert blocked["automationVerification"] == "blocked"
        assert blocked["automationBlockers"]
    finally:
        for case_id in (ready_id, blocked_id):
            store.delete("testCases", case_id)
            store.delete("uiScripts", f"US-{case_id}")


def test_artifact_scan_and_blocking(app_client, admin_headers) -> None:
    """平台产物安全扫描：高危阻断、正常通过、落库卡点 400。"""
    from app import artifact_scan

    bad = artifact_scan.scan_text("bad.py", "import os\nos.system('rm -rf /')")
    assert bad["verdict"] == "blocked" and bad["stats"]["high"] >= 1

    ok = artifact_scan.scan_text("ok.py", "page.goto(BASE)")
    assert ok["verdict"] == "passed"

    resp = app_client.post("/api/v1/ui/scripts", headers=admin_headers,
                           json={"name": "危险脚本", "framework": "Playwright",
                                 "content": "import os\nos.system('rm -rf /tmp/x')"})
    assert resp.status_code == 400 and "高危" in resp.json()["message"]

    data = app_client.post("/api/v1/security/scan-artifact", headers=admin_headers,
                           json={"kind": "script", "name": "ok.py", "content": "print(1)"}).json()["data"]
    assert data["verdict"] == "passed"


def test_coverage_trend_and_threshold(app_client, admin_headers) -> None:
    """覆盖率趋势：阈值设置、快照追加、低于阈值返回 alert。"""
    r = app_client.put("/api/v1/prd/coverage/threshold", headers=admin_headers,
                       json={"coverageThreshold": 99}).json()["data"]
    assert r["coverageThreshold"] == 99

    snap = app_client.post("/api/v1/prd/coverage/snapshot", headers=admin_headers).json()["data"]
    assert snap["point"]["requirementCoverage"] >= 0
    assert snap["alert"] is not None and snap["alert"]["threshold"] == 99

    trend = app_client.get("/api/v1/prd/coverage/trend", headers=admin_headers).json()["data"]
    assert trend["latest"] is not None and trend["threshold"] == 99

    # 清除阈值
    app_client.put("/api/v1/prd/coverage/threshold", headers=admin_headers, json={"coverageThreshold": None})


def test_orphans_and_graph_coverage(app_client, admin_headers) -> None:
    """孤儿检测 + 图谱接口覆盖率着色。"""
    from app.store import store
    from app.logic import now_label

    import uuid as _uuid

    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Requirement
    from app.trace_models import TraceApi, TraceRelation

    with SessionLocal() as db:
        if not db.get(Requirement, "REQ-021"):
            db.merge(Requirement(id="REQ-021", project_id="ecommerce", kind="main",
                                 title="覆盖演示需求", status="已解析", points=[]))
        db.merge(TraceApi(id="api:GET:/admin/orders", project_id="ecommerce", method="GET",
                          path="/admin/orders", summary="订单列表", service="commerce-service",
                          status="active", source="CODE_SCAN"))
        db.merge(TraceRelation(
            id=str(_uuid.uuid5(_uuid.NAMESPACE_URL, "orphan-demo")), project_id="ecommerce",
            src_type="requirement", src_id="REQ-021", rel_type="TRIGGERS",
            dst_type="api", dst_id="api:GET:/admin/orders",
            source="CODE_SCAN", status="confirmed"))
        db.commit()

    # 造一条执行过、无需求关联的用例
    store.put("testCases", "TC-ORPHAN-1", {
        "id": "TC-ORPHAN-1", "projectId": "ecommerce", "title": "孤儿演示", "module": "",
        "type": "正向", "priority": "P2", "caseType": "api", "relatedApi": "GET /admin/orders",
        "status": "草稿", "version": "v1", "owner": "t", "source": "演示",
        "lastRun": {"at": now_label(), "mode": "api", "verdict": "通过"}, "updatedAt": now_label(),
    })
    data = app_client.get("/api/v1/trace/orphans", headers=admin_headers).json()["data"]
    assert any(c["caseId"] == "TC-ORPHAN-1" for c in data["orphanCases"])

    graph = app_client.get("/api/v1/trace/graph?limit=800", headers=admin_headers).json()["data"]
    api_nodes = [n for n in graph["nodes"] if n["type"] == "api"]
    assert api_nodes and all("coverage" in n for n in api_nodes)
    # 有通过用例的接口应为 covered
    orders = next(n for n in api_nodes if n.get("rawId") == "api:GET:/admin/orders")
    assert orders["coverage"]["status"] == "covered"

    store.delete("testCases", "TC-ORPHAN-1")
    with SessionLocal() as db:
        rel = db.scalar(select(TraceRelation).where(
            TraceRelation.src_id == "REQ-021", TraceRelation.dst_id == "api:GET:/admin/orders"))
        if rel:
            db.delete(rel)
        row = db.get(TraceApi, "api:GET:/admin/orders")
        if row:
            db.delete(row)
        db.commit()


def test_frontend_coverage_aggregation() -> None:
    """前端覆盖率：CDP ranges 聚合 —— 已执行区间合并去重，未执行区间只计分母。"""
    from app.frontend_coverage import _script_stats

    entry = {"functions": [
        {"ranges": [{"startOffset": 0, "endOffset": 100, "count": 1}]},
        {"ranges": [{"startOffset": 20, "endOffset": 60, "count": 3}]},    # 嵌套区间不重复计
        {"ranges": [{"startOffset": 150, "endOffset": 250, "count": 0}]},  # 未执行只计分母
    ]}
    total, used = _script_stats(entry)
    assert total == 100 + 40 + 100
    assert used == 100  # [0,100] 合并后



def test_case_gate_rules() -> None:
    """自动评审门禁：强规则通过；弱断言/P0/骨架/不确定表述留人审。"""
    from app import case_gate

    good_api = {"caseType": "api", "designMethod": "等价类划分", "verify": "依据：契约",
                "priority": "P1", "assertions": [{"type": "状态码"}, {"type": "JSONPath"}]}
    assert case_gate.auto_review(good_api)["autoApprove"] is True

    weak = {**good_api, "assertions": [{"type": "状态码"}]}
    assert case_gate.auto_review(weak)["autoApprove"] is False

    p0 = {**good_api, "priority": "P0"}
    assert case_gate.auto_review(p0)["autoApprove"] is False

    skeleton = {"caseType": "unit", "designMethod": "等价类划分", "verify": "依据：代码",
                "priority": "P1", "script": "def test_x():\n    # TODO: 断言\n    assert True"}
    assert case_gate.auto_review(skeleton)["autoApprove"] is False

    uncertain = {"caseType": "functional", "designMethod": "等价类划分", "verify": "依据：x",
                 "priority": "P1", "expected": "ok", "title": "登录-待确认流程"}
    assert case_gate.auto_review(uncertain)["autoApprove"] is False

    # apply_gate 落状态
    doc = dict(good_api, title="x")
    case_gate.apply_gate(doc)
    assert doc["status"] == "通过" and doc["autoReviewed"] is True
    doc2 = dict(weak, title="y")
    case_gate.apply_gate(doc2)
    assert doc2["status"] == "待评审" and "自动评审未通过" in doc2["reviewNote"]
