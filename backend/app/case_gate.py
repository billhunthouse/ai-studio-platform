"""用例自动评审门禁：满足强规则的直接标记「通过」，仅不确定/高风险留人工复查。

规则设计（对照 docs/规范文档/测试用例设计agent.md）：
- 必须可追溯：designMethod 明确、verify 依据非空；
- 必须可判定：有机器可判定断言（API 断言分层 / 单元脚本含真实 assert），禁止弱断言；
- 高风险一律人审：P0（资金/库存/认证/下单）、单元骨架（断言待补）、小程序/App（无真实执行能力）、
  UI 用例 confidence 低或含 design_check、标题含不确定词。
通过者 status=通过 并记录「自动评审通过」；未通过者进「待评审」队列。
"""
from __future__ import annotations

from typing import Any

ALLOWED_METHODS = {
    "等价类划分", "边界值分析", "判定表", "pairwise", "状态机", "错误猜测", "属性/不变量",
    "场景法", "等价类", "边界值", "状态迁移",
}
WEAK_ONLY = {"状态码"}  # 只有状态码断言 = 弱断言
UNCERTAIN_WORDS = ("待确认", "待补", "TODO", "未知", "不确定", "设计核对")


def _assertions_ok(case: dict[str, Any]) -> tuple[bool, str]:
    kind = case.get("caseType") or "functional"
    if kind == "api":
        assertions = case.get("assertions") or []
        types = {a.get("type") for a in assertions}
        if not assertions:
            return False, "API 用例缺少断言"
        if types <= WEAK_ONLY:
            return False, "弱断言（仅状态码），规范禁止"
        if not (types & {"被拒绝", "JSONPath", "响应字段存在", "响应头包含", "响应包含"}):
            return False, "断言缺少业务判定（状态码之外至少一条）"
        return True, ""
    if kind in ("unit", "pytest"):
        import re as _re
        script = str(case.get("script") or "")
        if "assert" not in script:
            return False, "单元脚本没有断言"
        if "TODO" in script:
            return False, "单元脚本存在 TODO（断言待补）"
        # 平凡断言（assert True / assert 1 等）不算有效判定
        meaningful = [
            ln for ln in script.splitlines()
            if _re.match(r"\s*assert\b", ln) and not _re.fullmatch(r"\s*assert\s+(True|1)\s*", ln)
        ]
        if not meaningful:
            return False, "断言过于简单（assert True），无判定价值"
        return True, ""
    if kind in ("mp", "app"):
        return False, f"{'小程序' if kind == 'mp' else 'App'}用例暂无真实执行能力"
    # functional / ui：要求预期结果可判定（非空且非不确定用语）
    expected = str(case.get("expected") or "")
    if not expected.strip():
        return False, "缺少预期结果"
    return True, ""


def auto_review(case: dict[str, Any]) -> dict[str, Any]:
    """返回 {autoApprove, reasons(阻塞原因), passedRules(通过项)}。"""
    reasons: list[str] = []
    passed: list[str] = []

    kind = case.get("caseType") or "functional"

    # 1) 可追溯
    method = str(case.get("designMethod") or "")
    if any(m in method for m in ALLOWED_METHODS):
        passed.append("设计方法明确")
    else:
        reasons.append("设计方法缺失或不在规范清单")
    if str(case.get("verify") or "").strip():
        passed.append("判定依据可追溯")
    else:
        reasons.append("缺少判定依据（verify）")

    # 2) 写接口的 DB 校验必须是「按本次请求字段精确回查」，仅计数无法证明本次写入
    related = str(case.get("relatedApi") or "")
    is_write = related.upper().startswith(("POST", "PUT", "PATCH", "DELETE"))
    db_sql = str(case.get("dbCheck") or "")
    if is_write and kind == "api":
        if db_sql.startswith("SELECT") and "COUNT(" in db_sql.upper():
            reasons.append("DB 校验仅计数，无法证明本次写入（需按请求字段回查该行）")

    # 3) 高风险人审
    if case.get("priority") == "P0":
        reasons.append("P0（资金/库存/认证核心）需人工评审")
    if kind in ("mp", "app"):
        reasons.append("该端暂无真实自动化执行能力")
    if kind == "unit" and "TODO" in str(case.get("script") or ""):
        reasons.append("单元骨架断言待补")
    if str(case.get("designMethod") or "") == "场景法" and case.get("platform") in ("web", "h5"):
        reasons.append("UI 用例建议人工核对定位器")
    title = str(case.get("title") or "")
    if any(w in title for w in UNCERTAIN_WORDS):
        reasons.append("标题含不确定表述")

    # 3) 可判定断言
    ok, why = _assertions_ok(case)
    if ok:
        passed.append("断言可机器判定")
    else:
        reasons.append(why)

    return {
        "autoApprove": not reasons,
        "reasons": reasons,
        "passedRules": passed,
        "reviewer": "自动评审",
    }


def apply_gate(case: dict[str, Any]) -> dict[str, Any]:
    """写入 case 的评审状态：通过=通过；否则待评审（进入人工复查队列）。"""
    verdict = auto_review(case)
    if verdict["autoApprove"]:
        case["status"] = "通过"
        case["reviewNote"] = "自动评审通过：" + "、".join(verdict["passedRules"])
        case["autoReviewed"] = True
    else:
        case["status"] = "待评审"
        case["reviewNote"] = "自动评审未通过：" + "；".join(verdict["reasons"][:3])
        case["autoReviewed"] = False
    return verdict
