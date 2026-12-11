"""AI 失败归因（地基一 W4 可选增强）：规则聚类之上的模型解释层。

铁律（对应质量地基总原则）：
1. 规则先行——聚类结论（failure_cluster）在报告生成时已落库，AI 只做解释，不改判定；
2. 全部通过或没有失败时跳过模型调用（不为「没问题」付 token）；
3. 模型输出走白名单清洗：越界字段剔除、报告中不存在的类别剔除、未覆盖类别提示，
   全部记入 conflicts 并随报告落库；
4. 模型不可用时返回 unavailable，页面仍展示规则聚类（见 ApiReports 抽屉）。
"""
from __future__ import annotations

import json
import re
from typing import Any

from .llm import chat_json
from .logic import now_label

ROOT_KEYS = {"summary", "categories"}
CATEGORY_KEYS = {"category", "explanation", "suggestions"}
MAX_FAILURES_IN_PROMPT = 20

SYSTEM_PROMPT = """你是资深测试分析工程师。输入是一次接口执行的失败聚类与失败明细（JSON）。
请输出 JSON（且只输出 JSON），结构严格为：
{
  "summary": "一句话总体归因（≤40字）",
  "categories": [
    {"category": "类别名（必须来自输入 clusters 的键）", "explanation": "最核心原因（≤60字，只写一条）", "suggestions": ["可执行动作（≤30字）"]}
  ]
}
要求：
- 只解释输入中真实存在的类别与失败，不得编造类别、用例或数字；
- 极简：summary 一句话，explanation 一条核心原因，suggestions 最多 3 条；
- 不要复述完整期望/实际值，不要罗列所有校验点，不要输出长段落；
- 建议必须是可直接执行的动作。"""


def _concise(text: Any, limit: int) -> str:
    """取第一句并截断，避免模型输出长段落。"""
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    for separator in ("。", "；", ";"):
        if separator in value:
            value = value.split(separator, 1)[0].strip()
    return value[:limit] + ("…" if len(value) > limit else "")


def _sanitize(raw: dict[str, Any], clusters: dict[str, int]) -> tuple[dict[str, Any], list[str]]:
    """白名单清洗：剔除越界字段与不存在的类别，返回 (清洗结果, 冲突清单)。"""
    conflicts: list[str] = []
    for extra in sorted(set(raw) - ROOT_KEYS):
        conflicts.append(f"越界字段已剔除: {extra}")

    summary = _concise(raw.get("summary"), 100)
    categories: list[dict[str, Any]] = []
    for item in raw.get("categories") or []:
        if not isinstance(item, dict):
            conflicts.append("类别条目结构非法，已剔除")
            continue
        for extra in sorted(set(item) - CATEGORY_KEYS):
            conflicts.append(f"类别 {item.get('category', '?')} 的越界字段已剔除: {extra}")
        name = str(item.get("category") or "")
        if name not in clusters:
            conflicts.append(f"模型输出了报告中不存在的类别「{name}」，已剔除")
            continue
        categories.append({
            "category": name,
            "explanation": _concise(item.get("explanation"), 140),
            "suggestions": [_concise(s, 60) for s in (item.get("suggestions") or []) if s][:3],
        })

    missing = [c for c in clusters if c not in {i["category"] for i in categories}]
    if missing:
        conflicts.append(f"模型未覆盖类别: {'、'.join(missing)}（以上方规则聚类为准）")
    return {"summary": summary, "categories": categories}, conflicts


def analyze_report(report: dict[str, Any]) -> dict[str, Any]:
    """生成报告失败归因。不调用模型的情况：无失败（skipped）；模型异常由调用方捕获。"""
    failures = report.get("failures") or []
    clusters = report.get("clusters") or {}
    if not failures:
        return {"status": "skipped", "reason": "本次执行全部通过，无需归因", "generatedAt": now_label()}

    prompt = json.dumps({
        "report": report.get("name", ""),
        "clusters": clusters,
        "failures": failures[:MAX_FAILURES_IN_PROMPT],
    }, ensure_ascii=False)
    raw = chat_json(SYSTEM_PROMPT, prompt)
    cleaned, conflicts = _sanitize(raw, clusters)
    from .agent_registry import record_agent_run
    record_agent_run(
        agent_id="agent-executiondiagnosis",
        skill_id="bug-root-cause-analysis",
        tool_ids=["log_parse"],
        model_info={},
        input_summary=f"失败归因 {report.get('name', '')}",
        result_summary=f"归因 {len(cleaned['categories'])} 类失败" + (f"，冲突 {len(conflicts)}" if conflicts else ""),
        status="ok",
        human_review_status="pending",
    )
    return {
        "status": "ok",
        "generatedAt": now_label(),
        "summary": cleaned["summary"],
        "categories": cleaned["categories"],
        "conflicts": conflicts,
    }
