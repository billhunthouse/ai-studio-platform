"""PRD Markdown 导出（app/prd_export.py + GET /prd/{id}/export.md）验收测试。"""
from __future__ import annotations

import json

import pytest


def _full_doc() -> dict:
    return {
        "schemaVersion": "2.0",
        "generatedBy": "product-doc-agent + requirement-normalizer",
        "generatedAt": "2026-12-01 10:00",
        "sections": {
            "docInfo": {"docId": "PRD-REQ-1", "version": "v2", "author": "agent",
                        "status": "已还原", "domain": "认证登录",
                        "changeLog": [{"version": "v2", "at": "2026-12-01", "author": "agent", "summary": "规范化"}]},
            "overview": {"title": "手机号验证码登录", "background": "背景", "goal": "目标",
                         "problem": "问题", "businessValue": "价值"},
            "scope": {"inScope": ["登录"], "outOfScope": ["注册"], "assumptions": ["有短信通道"]},
            "roles": [{"role": "顾客", "entry": "App", "operations": ["登录"], "dataScope": "本人"}],
            "glossary": [{"term": "OTP", "definition": "一次性验证码", "aliases": ["验证码"], "forbidden": []}],
            "userStories": [{"role": "顾客", "want": "验证码登录", "benefit": "免记密码",
                             "as_json": "作为顾客，我希望验证码登录，以便免记密码"}],
            "features": [{"id": "FR-01", "name": "验证码登录", "behavior": "发送并校验",
                          "precondition": "手机号已注册", "trigger": "点击登录",
                          "postcondition": "签发令牌", "kind": "functional",
                          "rules": ["验证码 5 分钟有效"], "relatedApis": ["POST /api/auth/login"],
                          "relatedData": ["customer"], "exceptions": ["验证码错误"]}],
            "flows": ["输入手机号 → 发送验证码 → 校验 → 登录"],
            "stateMachine": [{"from": "未登录", "event": "校验通过", "to": "已登录",
                              "actor": "顾客", "effect": "签发令牌", "illegal": False}],
            "businessRules": [{"text": "验证码每日上限 10 次", "evidence": "rules.md §2"}],
            "acceptance": [{"id": "AC-01", "frId": "FR-01", "type": "positive",
                            "given": "已注册手机号", "when": "提交正确验证码",
                            "then": ["登录成功", "返回令牌"], "anchors": ["POST /api/auth/login"]}],
            "nfr": [{"category": "性能", "metric": "登录 P95", "target": "≤300ms", "measure": "压测"}],
            "dataDictionary": {"tables": [{"table": "customer", "primaryKey": "id",
                                           "fields": [{"name": "id", "type": "bigint", "required": True,
                                                       "range": "雪花 ID", "default": "",
                                                       "unique": True, "masked": False, "note": "主键"}]}],
                               "invariants": ["手机号唯一"]},
            "exceptions": [{"id": "NEG-01", "category": "参数非法", "scenario": "验证码格式错误",
                            "feedback": "提示重新输入", "rollback": "无", "retryable": True,
                            "covered": True}],
            "dependencies": [{"name": "短信通道", "type": "外部服务",
                              "assumption": "可用", "fallback": "语音验证码"}],
            "openIssues": [{"severity": "中", "issue": "国际号码支持", "owner": "李娜",
                            "deadline": "v3"}],
            "apis": [{"method": "POST", "path": "/api/auth/login", "summary": "验证码登录",
                      "auth": "public", "service": "identity", "specRef": "",
                      "params": [],
                      "bodyFields": [{"name": "phone", "type": "string", "required": True,
                                      "note": "手机号"}]}],
            "dataModel": [{"id": "t1", "name": "customer", "database": "mall", "schema": "identity",
                           "columns": [{"name": "id", "type": "bigint", "nullable": False,
                                        "comment": "主键"}]}],
            "coverage": {"coveredLayers": ["api"], "missingLayers": ["page"],
                         "coverageCount": 1, "total": 4, "note": ""},
            "traceability": {"rows": [{"layer": "接口", "count": 1, "status": "已关联"}],
                             "layerCoverage": 25, "caseCount": 3, "caseVerified": 1},
            "quality": {"score": 83, "grade": "B", "passed": 10, "total": 12,
                        "gatesPassed": 10, "gatesTotal": 11,
                        "attributes": [{"name": "无歧义", "pass": True, "note": ""}],
                        "gates": [{"rule": "有验收标准", "pass": True, "detail": "1 条"}]},
            "codeEvidence": [{"entryPoint": "AuthController#login", "filePath": "src/Auth.java",
                              "commit": "abc123", "service": "identity"}],
        },
    }


def test_render_full_doc() -> None:
    from app import prd_export

    md = prd_export.render_markdown(_full_doc(), "REQ-TEST")
    # 21 个章节齐全且按序
    assert md.count("\n## ") == 21
    assert "## 1. 文档信息" in md and "## 21. 代码证据" in md
    # 关键内容
    assert "手机号验证码登录" in md
    assert "作为顾客，我希望验证码登录，以便免记密码" in md
    assert "| 类别 | 指标 | 目标 | 测量方法 |" in md
    assert "验证码每日上限 10 次〔rules.md §2〕" in md
    assert "`POST /api/auth/login`" in md
    assert "AuthController#login" in md
    # 表格转义
    assert "≤300ms" in md


def test_render_missing_sections_placeholder() -> None:
    from app import prd_export

    md = prd_export.render_markdown({"sections": {"overview": {"title": "极简"}}}, "REQ-X")
    assert md.count("\n## ") == 21
    assert md.count("（本章未生成）") == 20


def test_export_endpoint(app_client, admin_headers) -> None:
    from sqlalchemy import text

    from app.db import SessionLocal

    with SessionLocal() as db:
        db.execute(text(
            "INSERT INTO requirement_prd (requirement_id, project_id, doc) "
            "VALUES ('REQ-020', 'ecommerce', CAST(:doc AS jsonb)) "
            "ON CONFLICT (requirement_id) DO UPDATE SET doc = CAST(:doc AS jsonb)"),
            {"doc": json.dumps(_full_doc(), ensure_ascii=False)})
        db.commit()

    resp = app_client.get("/api/v1/prd/REQ-020/export.md", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    assert "attachment" in resp.headers["content-disposition"]
    body = resp.content.decode("utf-8")
    assert body.startswith("# 需求文档：手机号验证码登录")
    assert "## 11. 非功能需求" in body

    missing = app_client.get("/api/v1/prd/REQ-404/export.md", headers=admin_headers)
    assert missing.status_code == 404


def test_acceptance_checkin_persisted(app_client, admin_headers) -> None:
    """验收标准勾选：写回 doc.sections.acceptance[].checked，未知 id 忽略，重读仍生效。"""
    from sqlalchemy import text

    from app.db import SessionLocal

    with SessionLocal() as db:
        db.execute(text(
            "INSERT INTO requirement_prd (requirement_id, project_id, doc) "
            "VALUES ('REQ-020', 'ecommerce', CAST(:doc AS jsonb)) "
            "ON CONFLICT (requirement_id) DO UPDATE SET doc = CAST(:doc AS jsonb)"),
            {"doc": json.dumps(_full_doc(), ensure_ascii=False)})
        db.commit()

    resp = app_client.patch("/api/v1/prd/REQ-020/acceptance", headers=admin_headers,
                            json={"checks": {"AC-01": True, "AC-99": True}})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["updated"] == 1  # AC-99 未知，忽略
    assert data["checkedTotal"] == 1 and data["total"] == 1

    # 重读：勾选状态已持久化
    prd = app_client.get("/api/v1/prd/REQ-020", headers=admin_headers).json()["data"]
    assert prd["doc"]["sections"]["acceptance"][0]["checked"] is True

    # 取消勾选
    resp = app_client.patch("/api/v1/prd/REQ-020/acceptance", headers=admin_headers,
                            json={"checks": {"AC-01": False}})
    assert resp.json()["data"]["checkedTotal"] == 0

    missing = app_client.patch("/api/v1/prd/REQ-404/acceptance", headers=admin_headers,
                               json={"checks": {"AC-01": True}})
    assert missing.status_code == 404
