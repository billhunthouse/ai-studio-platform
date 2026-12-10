"""压测结果 AI 解读。

分工是硬约束：SLA 判定由 ``sla.py`` 用代码算，模型只读已算好的指标与结论，输出
「瓶颈归因 + 优化建议」。模型若对结论提出异议，只记录冲突并以代码判定为准。
"""
from __future__ import annotations

from typing import Any

from .. import llm
from ..logic import now_label
from . import models as m
from ..store import store

SYSTEM = (
    "你是性能测试分析专家。输入是一次压测的指标与已由程序计算好的 SLA 判定结论。"
    "你要做的是解释「为什么」，不要重新判定是否达标。"
    "只输出 JSON：{\"summary\": \"一句话结论\", \"suggestions\": [\"建议1\", \"建议2\"], "
    "\"disagreeWithVerdict\": false}。suggestions 控制在 5 条以内，每条一句话，具体可执行。"
    "如果你认为代码判定与事实明显冲突，把 disagreeWithVerdict 置为 true 并在 summary 中说明理由。"
)


def _build_user_prompt(execution: dict[str, Any]) -> str:
    sla = execution.get("sla") or {}
    items = "\n".join(
        f"- {item.get('label')}: 实测 {item.get('actual')}，阈值 {item.get('threshold')}，"
        f"{'达标' if item.get('pass') else '未达标'}"
        for item in sla.get("items") or []
    )
    transactions = execution.get("transactions") or []
    hot = "\n".join(
        f"- {t.get('name')}: 请求 {t.get('count')} 次，错误率 {t.get('errorRate')}%，P95 {t.get('p95')}ms"
        for t in transactions[:5]
    )
    return (
        f"压测场景：{execution.get('scenarioName')}\n"
        f"样本数：{execution.get('samples')}\n"
        f"整体指标：P90 {execution.get('p90')}ms / P95 {execution.get('p95')}ms / "
        f"P99 {execution.get('p99')}ms，TPS {execution.get('tps')}，错误率 {execution.get('errorRate')}%\n"
        f"程序判定：{sla.get('verdict')}（{sla.get('note')}）\n"
        f"SLA 明细：\n{items or '（无）'}\n"
        f"耗时最高的业务步骤：\n{hot or '（无）'}\n"
        f"失败原因：{execution.get('error') or '无'}"
    )


def analyze(pid: str, execution: dict[str, Any]) -> dict[str, Any]:
    if execution.get("status") == "运行中":
        return {"available": False, "message": "执行仍在进行中，结束后再解读"}
    if not execution.get("sla"):
        return {"available": False, "message": "该执行没有完成 SLA 判定，暂不能解读"}
    try:
        result = llm.chat_json(SYSTEM, _build_user_prompt(execution))
    except llm.LLMUnavailable as exc:
        return {"available": False, "message": str(exc)}
    except llm.LLMError as exc:
        return {"available": False, "message": f"模型调用失败：{exc}"}

    verdict = (execution.get("sla") or {}).get("verdict")
    conflict = bool(result.get("disagreeWithVerdict"))
    analysis = {
        "available": True,
        "summary": str(result.get("summary") or "")[:2000],
        "suggestions": [str(s)[:500] for s in (result.get("suggestions") or [])][:5],
        "conflict": conflict,
        "verdict": verdict,
        "model": getattr(llm, "_effective_config", lambda: ("", "", ""))()[2],
        "createdAt": now_label(),
        "note": "判定结论由代码计算，模型仅提供归因参考" + ("；模型对结论有异议，已按代码判定为准" if conflict else ""),
    }
    store.put(m.ANALYSES, f"{execution['id']}-{now_label()}", {**analysis, "executionId": execution["id"],
                                                            "projectId": pid})
    execution["aiAnalysis"] = analysis
    store.put(m.EXECUTIONS, execution["id"], execution)
    return analysis
