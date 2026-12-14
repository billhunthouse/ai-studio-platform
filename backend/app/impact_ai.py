"""变更影响 AI 解读：确定性分析为主，AI 只负责归纳与测试建议，不改变影响清单。"""
from __future__ import annotations

import json
from typing import Any

from .logic import now_label

_SYSTEM = (
    "你是测试负责人，根据给定的结构化变更分析结果输出影响解读。"
    "只能引用输入中存在的接口、用例、文件、需求、字段；不得编造。"
    "只输出 JSON：{\"summary\":\"一段中文总结\","
    "\"points\":[{\"text\":\"结论\",\"evidence\":[\"证据\"]}],"
    "\"testFocus\":[\"测试关注点\"],"
    "\"riskExplanation\":[\"风险原因\"]}。"
)


def _compact(payload: dict[str, Any]) -> dict[str, Any]:
    """控制发送给模型的上下文体积，保留影响分析核心证据。"""
    limit = lambda items, n: list(items or [])[:n]  # noqa: E731
    if payload.get("kind") == "code":
        return {
            "kind": "code",
            "label": payload.get("label", ""),
            "changed": limit(payload.get("changed"), 60),
            "changedMethods": limit(payload.get("changedMethods"), 30),
            "affectedApis": [
                {k: item.get(k) for k in ("method", "path", "summary", "entryPoint", "caseCount")}
                | {"methods": [m.get("method") for m in (item.get("methods") or [])][:6]}
                for item in limit(payload.get("affectedApis"), 25)
            ],
            "uncoveredApis": [
                {k: item.get(k) for k in ("method", "path", "summary", "entryPoint")}
                for item in limit(payload.get("uncoveredApis"), 15)
            ],
            "recommendedCases": limit(payload.get("recommendedCases"), 25),
            "risk": payload.get("risk"),
            "crossSystemCallers": limit(payload.get("crossSystemCallers"), 12),
            "frontendImpacts": limit(payload.get("frontendImpacts"), 12),
            "affectedFeatures": payload.get("radar", {}).get("affectedFeatures") if isinstance(payload.get("radar"), dict) else None,
        }
    return {
        "kind": "api_version",
        "api": payload.get("api"),
        "fromVersion": (payload.get("fromVersion") or {}).get("version"),
        "toVersion": (payload.get("toVersion") or {}).get("version"),
        "diff": limit(payload.get("diff"), 50),
        "impact": payload.get("impact"),
        "risk": (payload.get("impact") or {}).get("risk"),
    }


def fallback_summary(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """模型不可用时的规则摘要，保证页面仍能解释影响。"""
    if kind == "code":
        affected = payload.get("affectedApis") or []
        uncovered = payload.get("uncoveredApis") or []
        cases = payload.get("recommendedCases") or []
        risk = (payload.get("risk") or {}).get("level", "none")
        summary = (
            f"本次变更 {payload.get('changedTotal', len(payload.get('changed') or []))} 个文件，"
            f"影响 {len(affected) + len(uncovered)} 个接口，推荐回归 {len(cases)} 条用例，风险等级 {risk}。"
        )
        points = []
        if affected:
            points.append({"text": "受影响接口：" + "、".join(
                f"{a.get('method')} {a.get('path')}" for a in affected[:5]), "evidence": ["affectedApis"]})
        if uncovered:
            points.append({"text": f"{len(uncovered)} 个受影响接口没有用例覆盖，建议先补充用例", "evidence": ["uncoveredApis"]})
        test_focus = [f"优先回归 {c.get('caseId')} {c.get('title', '')}".strip() for c in cases[:5]]
        return {"summary": summary, "points": points, "testFocus": test_focus,
                "riskExplanation": list((payload.get("risk") or {}).get("reasons") or [])}
    diff = payload.get("diff") or []
    impact = payload.get("impact") or {}
    risk = impact.get("risk") or {}
    counts = impact.get("diffCounts") or {}
    summary = (
        f"接口 {payload.get('api', {}).get('method', '')} {payload.get('api', {}).get('path', '')} "
        f"从 v{payload.get('fromVersion', {}).get('version', '?')} 变更为 "
        f"v{payload.get('toVersion', {}).get('version', '?')}，共 {len(diff)} 项差异"
        f"（破坏性 {counts.get('breaking', 0)} 项）。"
    )
    points = [
        {"text": f"{item.get('field')}：{item.get('reason') or item.get('change')}",
         "evidence": [f"版本差异 {item.get('field')}"]}
        for item in diff[:8]
    ]
    cases = impact.get("recommendedCases") or []
    test_focus = [f"{c.get('caseId')} {c.get('title', '')}" for c in cases[:5]]
    return {"summary": summary, "points": points, "testFocus": test_focus,
            "riskExplanation": list(risk.get("reasons") or [])}


def summarize_impact(kind: str, payload: dict[str, Any], *, with_ai: bool = True) -> dict[str, Any]:
    fallback = fallback_summary(kind, payload)
    if not with_ai:
        return {"status": "fallback", "engine": "rule", "generatedAt": now_label(),
                "reason": "未请求 AI 解读", **fallback}
    try:
        from .llm import LLMError, LLMUnavailable, chat_json
        data = chat_json(_SYSTEM, json.dumps(_compact(payload), ensure_ascii=False, default=str)[:12000])
        summary = str(data.get("summary") or fallback["summary"])
        points = data.get("points") if isinstance(data.get("points"), list) else fallback["points"]
        test_focus = data.get("testFocus") if isinstance(data.get("testFocus"), list) else fallback["testFocus"]
        risk_explanation = (data.get("riskExplanation")
                            if isinstance(data.get("riskExplanation"), list) else fallback["riskExplanation"])
        return {"status": "ok", "engine": "ai", "generatedAt": now_label(),
                "summary": summary, "points": points[:12],
                "testFocus": [str(x) for x in test_focus[:8]],
                "riskExplanation": [str(x) for x in risk_explanation[:8]]}
    except Exception as exc:  # noqa: BLE001 —— LLM 异常降级为规则摘要
        from .llm import LLMError, LLMUnavailable
        reason = str(exc) if isinstance(exc, (LLMUnavailable, LLMError)) else f"{type(exc).__name__}: {exc}"
        return {"status": "fallback", "engine": "rule", "generatedAt": now_label(),
                "reason": reason, **fallback}
