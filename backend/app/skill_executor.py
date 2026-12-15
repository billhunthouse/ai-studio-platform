"""Skill 执行器：真正执行内置 Skill 的 rules，而非裸调 LLM。

对齐《FDE 实战训练营》§二·07「Agent 工程」的落地目标：
- 每个 Skill 携带一组 rules，每条 rule 标注 implementation.type：
  * engine —— 确定性规则，用本地代码（正则/关键词/结构检测）执行，产出带证据的问题；
  * ai     —— 语义判断规则，才交给 LLM 判断。
- 本模块把「engine 规则」真正跑起来，让之前"名存实亡"的 Skill 规则真正参与评估；
  引擎规则零 token、可复现、证据可追溯，只有 ai 规则消耗 LLM。

设计原则：
- 只做只读计算，不落库、不写需求；
- 引擎规则失败/不命中不抛异常，产出空问题列表即可；
- ai 规则复用 llm.chat_json，返回结构化问题，与 engine 规则统一为 issue 结构。
"""
from __future__ import annotations

import re
from typing import Any

from .llm import LLMError, LLMUnavailable, chat_json

# issue 的严重度取值范围（与 requirement_review.SEVERITY_LEVELS 对齐）
SEVERITIES = ("blocker", "major", "minor", "suggestion")


# ---------------------------------------------------------------------------
# 引擎规则实现：按 ruleId 分派到本地检测函数
# ---------------------------------------------------------------------------

def _eng_business_goal(text: str) -> list[dict[str, Any]]:
    """RC-01 业务目标：需求是否含「目标/目的/为什么/价值/提升/解决」等业务意图表述。"""
    hints = ("目标", "目的", "价值", "意义", "为了", "解决", "提升", "降低", "支撑", "诉求", "背景")
    if any(h in text for h in hints):
        return []
    return [{
        "ruleId": "RC-01",
        "severity": "blocker",
        "title": "缺少业务目标",
        "detail": "需求正文未出现业务目标/价值/背景相关的表述（如「目标」「价值」「解决」等），无法判断该功能的业务动机。",
        "suggestion": "补充该功能的业务目标与价值：为谁解决什么问题、达成什么业务结果。",
        "engine": True,
    }]


def _eng_roles(text: str) -> list[dict[str, Any]]:
    """RC-02 角色权限：是否区分了角色/权限/登录态/管理员等主体。

    注意：泛指「用户」不作为命中证据（「用户点击按钮」只是行为主体），
    只有出现权限边界词（管理员/权限/登录/角色/会员/游客/仅…可见）才算区分了角色。
    """
    hints = ("管理员", "登录", "权限", "角色", "会员", "游客", "访客", "账号", "仅", "授权", "越权")
    if any(h in text for h in hints):
        return []
    return [{
        "ruleId": "RC-02",
        "severity": "major",
        "title": "未区分角色与权限",
        "detail": "需求正文未提及权限边界（如管理员、登录、权限、角色、会员、仅…可见等），无法确认功能面向谁、有无权限控制。",
        "suggestion": "明确功能的适用角色与权限边界（谁能用、是否需要登录、有无管理员操作）。",
        "engine": True,
    }]


def _eng_acceptance(text: str) -> list[dict[str, Any]]:
    """RC-04 验收标准：是否含可验证的验收表述（数字/百分比/「应」「须」「验收」等）。"""
    has_metric = re.search(r"\d+(\.\d+)?\s*(%|秒|ms|个|条|次|元|天|小时|字|级)", text) is not None
    has_word = any(w in text for w in ("验收", "应", "须", "必须", "不得", "当且仅当", "通过标准"))
    if has_metric or has_word:
        return []
    return [{
        "ruleId": "RC-04",
        "severity": "major",
        "title": "缺少验收标准",
        "detail": "需求正文未出现可量化指标（数字/百分比/时间单位）或验收用语（应/须/验收等），无法据此判断完成标准。",
        "suggestion": "补充可量化的验收标准，如「加载时间≤2s」「成功率≥99%」等可验证指标。",
        "engine": True,
    }]


def _eng_vague_quantifier(text: str) -> list[dict[str, Any]]:
    """RA-01 模糊量词：识别「尽快/适量/较大/一些/若干/大概/差不多」等模糊表述。"""
    vague = ("尽快", "适量", "较大", "一些", "若干", "大概", "差不多", "适当", "尽量", "及时", "相关", "等", "若干")
    hits: list[dict[str, Any]] = []
    for v in vague:
        if v in text:
            hits.append({
                "ruleId": "RA-01",
                "severity": "major",
                "title": f"模糊量词「{v}」",
                "detail": f"需求中出现模糊量词「{v}」，无法确定精确范围或时点。",
                "suggestion": f"将「{v}」替换为明确的数量、时间或范围，如「24 小时内」「≥100 条」。",
                "engine": True,
            })
    return hits


def _eng_rule_conflict(text: str) -> list[dict[str, Any]]:
    """BR-02 规则冲突：识别「但/然而/不过/同时/又」等可能引出冲突条件的转折。"""
    # 仅做弱信号提示（确定性无法精确判定冲突，交由 ai 规则 BR-02 兜底），这里不产出。
    return []


# ruleId → 引擎函数映射
ENGINE_RULES: dict[str, Any] = {
    "RC-01": _eng_business_goal,
    "RC-02": _eng_roles,
    "RC-04": _eng_acceptance,
    "RA-01": _eng_vague_quantifier,
    "BR-02": _eng_rule_conflict,
}


# ---------------------------------------------------------------------------
# 执行器
# ---------------------------------------------------------------------------

def run_skill_rules(
    skill: dict[str, Any],
    text: str,
    title: str = "",
) -> dict[str, Any]:
    """执行一个 Skill 的全部 rules，返回该 Skill 维度的评估结果。

    返回结构与 requirement_review 的维度结果对齐：
    {key, skillId, name, weight, score, summary, issues, status, engineIssues, aiIssues}

    - engine 规则本地执行（零 token、带证据）；
    - ai 规则交给 LLM 做语义判断，产出剩余问题；
    - 两条路径的 issue 合并；若 ai 调用失败则降级为仅 engine 结果（status=failed 但保留 engine 结论）。
    """
    rules = skill.get("rules") or []
    engine_issues: list[dict[str, Any]] = []
    ai_rules: list[dict[str, Any]] = []

    # 1) engine 规则：本地执行
    for rule in rules:
        impl = (rule.get("implementation") or {}).get("type")
        rule_id = rule.get("ruleId") or ""
        if impl == "engine" and rule_id in ENGINE_RULES:
            try:
                engine_issues.extend(ENGINE_RULES[rule_id](text))
            except Exception:  # noqa: BLE001 —— 单条引擎规则失败不影响整体
                continue
        elif impl == "ai":
            ai_rules.append(rule)

    # 2) ai 规则：LLM 语义判断
    ai_issues: list[dict[str, Any]] = []
    ai_status = "ok"
    if ai_rules:
        try:
            ai_issues = _run_ai_rules(skill, ai_rules, title, text)
        except (LLMUnavailable, LLMError) as exc:
            ai_status = "failed"

    all_issues = engine_issues + ai_issues

    # 3) 维度评分：AI 规则未执行时该维度未完成评估，记 0 分，避免把“未发现问题”冒充满分。
    if ai_rules and ai_status != "ok":
        score = 0
    else:
        score = _score_from_issues(all_issues)

    return {
        "key": skill.get("key") or skill.get("id"),
        "skillId": skill.get("id") or skill.get("skillId"),
        "name": skill.get("name"),
        "weight": skill.get("weight") or 0,
        "score": score,
        "summary": _summary(all_issues, ai_status),
        "issues": all_issues,
        "status": ai_status,
        "engineIssues": len(engine_issues),
        "aiIssues": len(ai_issues),
    }


def _run_ai_rules(
    skill: dict[str, Any],
    ai_rules: list[dict[str, Any]],
    title: str,
    text: str,
) -> list[dict[str, Any]]:
    """把 skill 的 ai 规则交给 LLM 判断，产出结构化问题列表。"""
    rule_names = "、".join(r.get("name") or r.get("ruleId") or "" for r in ai_rules)
    system = (
        "你是资深需求评审专家。请针对「{skill}」维度，重点核查以下规则：{rules}。"
        "只输出 JSON，结构固定为："
        '{{"issues":[{{"severity":"blocker|major|minor|suggestion",'
        '"title":"<问题标题>","detail":"<问题描述与证据原文>","suggestion":"<整改建议>"}}]}}。'
        "severity 只能取 blocker/major/minor/suggestion 之一；"
        '若无问题输出 {{"issues":[]}}；问题必须引用需求原文作为证据。'
    ).format(skill=skill.get("name"), rules=rule_names)
    user = f"需求标题：{title}\n\n需求内容：\n{text[:6000]}\n\n请严格核查上述规则，逐条给出结论。"
    raw = chat_json(system, user)
    issues: list[dict[str, Any]] = []
    for item in raw.get("issues") or []:
        if not isinstance(item, dict):
            continue
        severity = item.get("severity") if item.get("severity") in SEVERITIES else "minor"
        ttl = str(item.get("title") or "").strip()
        if not ttl:
            continue
        issues.append({
            "ruleId": None,
            "severity": severity,
            "title": ttl,
            "detail": str(item.get("detail") or "").strip(),
            "suggestion": str(item.get("suggestion") or "").strip(),
            "engine": False,
        })
    return issues


def _score_from_issues(issues: list[dict[str, Any]]) -> int:
    """按问题严重度扣分：blocker -25 / major -15 / minor -8 / suggestion -3，下限 0。"""
    base = 100
    for i in issues:
        sev = i.get("severity")
        if sev == "blocker":
            base -= 25
        elif sev == "major":
            base -= 15
        elif sev == "minor":
            base -= 8
        elif sev == "suggestion":
            base -= 3
    return max(0, min(100, base))


def _summary(issues: list[dict[str, Any]], ai_status: str) -> str:
    if not issues:
        return "未发现明显问题" if ai_status == "ok" else "AI 规则未执行，引擎规则未发现明显问题"
    blocker = sum(1 for i in issues if i.get("severity") == "blocker")
    major = sum(1 for i in issues if i.get("severity") == "major")
    tail = "" if ai_status == "ok" else "（部分 AI 规则未执行）"
    return f"发现 {len(issues)} 个问题（阻断 {blocker}、中危 {major}）{tail}"
