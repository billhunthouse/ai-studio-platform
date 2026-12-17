"""预期修正经验库：人工修正「预期结果」后沉淀，供后续用例生成参考。

设计约束：
1. 只记录人工修正（源=人工修正），不把执行结果反向写成预期；
2. 经验按接口精确匹配后才会自动套用到新生成用例，避免按模块泛化误套；
3. 生成用例（外部 AI 提示词 / Skill 产物）均可读取经验；读取失败不影响生成。
"""
from __future__ import annotations

import re
import secrets
from typing import Any

from .logic import now_label
from .store import store

COLLECTION = "caseLessons"
ACTIVE = "active"


def _norm_api(value: Any) -> str:
    """保留路径大小写，仅规范空白与方法大写（用于展示与落库）。"""
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if not text:
        return ""
    parts = text.split(" ", 1)
    if re.fullmatch(r"[A-Za-z]+", parts[0]):
        parts[0] = parts[0].upper()
    return " ".join(parts)


def _api_key(value: Any) -> str:
    """接口比较键：忽略方法/路径大小写与空白差异。"""
    return _norm_api(value).lower()


def _snippet(value: Any, limit: int = 120) -> str:
    text = str(value or "").strip().replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"


def _lesson_id() -> str:
    return f"CL-{secrets.token_hex(5)}"


def record_correction(
    pid: str,
    case: dict[str, Any],
    old_expected: str,
    new_expected: str,
    *,
    note: str = "",
    actor: str = "",
) -> dict[str, Any] | None:
    """记录一次预期修正。未变化或空预期不记录，返回 None。"""
    old_expected = str(old_expected or "").strip()
    new_expected = str(new_expected or "").strip()
    if not new_expected or old_expected == new_expected:
        return None
    api = _norm_api(case.get("relatedApi"))
    method, path = "", ""
    if api:
        parts = api.split(" ", 1)
        method = parts[0]
        path = parts[1] if len(parts) > 1 else ""
    # 同一用例反复保存同一修正时复用记录，避免经验库刷屏。
    for item in store.all(COLLECTION, pid):
        if (item.get("caseId") == case.get("id") and item.get("status") == ACTIVE
                and item.get("newExpected") == new_expected
                and item.get("oldExpected") == old_expected):
            item["note"] = str(note or item.get("note") or "").strip()
            item["updatedAt"] = now_label()
            store.put(COLLECTION, item["id"], item)
            return item
    lesson = {
        "id": _lesson_id(),
        "projectId": pid,
        "caseId": str(case.get("id") or ""),
        "caseTitle": str(case.get("title") or "")[:200],
        "requirementId": str(case.get("requirementId") or ""),
        "module": str(case.get("module") or ""),
        "relatedApi": api,
        "method": method,
        "path": path,
        "caseType": str(case.get("caseType") or ("api" if api else "functional")),
        "oldExpected": _snippet(old_expected, 2000),
        "newExpected": _snippet(new_expected, 2000),
        "note": str(note or "").strip()[:1000],
        "actor": actor,
        "source": "人工修正",
        "status": ACTIVE,
        "createdAt": now_label(),
        "updatedAt": now_label(),
    }
    store.put(COLLECTION, lesson["id"], lesson)
    return lesson


def _score(lesson: dict[str, Any], requirement_id: str, module: str, api: str) -> int:
    score = 0
    if api and _api_key(lesson.get("relatedApi")) == api:
        score += 8
    if requirement_id and lesson.get("requirementId") == requirement_id:
        score += 4
    if module and lesson.get("module") == module:
        score += 2
    return score


def query(
    pid: str,
    *,
    requirement_id: str = "",
    module: str = "",
    related_api: str = "",
    limit: int = 20,
    fallback: bool = False,
) -> list[dict[str, Any]]:
    """按接口 > 需求 > 模块相关度返回经验；fallback=True 时补足项目内其他经验。"""
    api = _api_key(related_api)
    rows = [x for x in store.all(COLLECTION, pid) if x.get("status") == ACTIVE]
    rows.sort(key=lambda x: x.get("createdAt", ""), reverse=True)
    scored = [(_score(x, requirement_id, module, api), x) for x in rows]
    has_filter = bool(requirement_id or module or api)
    matched = [x for score, x in scored if score > 0] if has_filter else [x for _, x in scored]
    if fallback:
        matched_ids = {x.get("id") for x in matched}
        matched += [x for _, x in scored if x.get("id") not in matched_ids]
    return matched[: max(1, min(int(limit or 20), 100))]


def prompt_block(pid: str, *, requirement_id: str = "", module: str = "", limit: int = 6) -> str:
    """生成预期时的参考文本；无经验返回空串。"""
    lessons = query(pid, requirement_id=requirement_id, module=module, limit=limit, fallback=True)
    if not lessons:
        return ""
    lines = []
    for lesson in lessons:
        target = lesson.get("relatedApi") or lesson.get("module") or lesson.get("requirementId") or "通用"
        line = (f"- [{target}] 原预期「{_snippet(lesson.get('oldExpected'), 80)}」"
                f" → 修正为「{_snippet(lesson.get('newExpected'), 120)}」")
        if lesson.get("note"):
            line += f"；原因：{_snippet(lesson['note'], 160)}"
        lines.append(line)
    return "\n".join(lines)


def apply_expected_lessons(pid: str, drafts: list[dict[str, Any]], *, limit: int = 100) -> list[dict[str, Any]]:
    """把同接口的最近修正经验套用到新生成用例；只按 METHOD /path 精确匹配。"""
    latest: dict[str, dict[str, Any]] = {}
    for lesson in query(pid, limit=limit):
        api = _api_key(lesson.get("relatedApi"))
        if api and api not in latest:
            latest[api] = lesson
    if not latest:
        return drafts
    for draft in drafts:
        api = _api_key(draft.get("relatedApi") or draft.get("api"))
        lesson = latest.get(api)
        if not lesson:
            continue
        expected = str(lesson.get("newExpected") or "").strip()
        if not expected or str(draft.get("expected") or "").strip() == expected:
            continue
        draft["expected"] = expected
        draft["expectedSource"] = "历史预期修正经验"
        draft["experienceRefs"] = list(dict.fromkeys(
            [*(draft.get("experienceRefs") or []), str(lesson.get("id"))]))
    return drafts
