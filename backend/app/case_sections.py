"""用例来源章节：把用例归属到 PRD 的验收标准 / 非功能需求 / 异常与边界。

前端「需求详情 → 右侧分组入口」跳转到用例列表时带 section 参数，
后端按 requirementId + sourceSection 精准过滤。无法可靠判断的用例保持未分组，
可在用例编辑里人工补标，绝不猜测后伪装成已归属。
"""
from __future__ import annotations

from typing import Any, Literal

SourceSection = Literal["acceptance", "nfr", "exception"]

SECTION_CN: dict[str, str] = {
    "acceptance": "验收标准",
    "nfr": "非功能需求",
    "exception": "异常与边界",
}


def infer_section(case: dict[str, Any]) -> str | None:
    """按已落库字段推断来源章节；判断依据不足时返回 None（人工补标）。"""
    title = str(case.get("title") or "")
    ctype = str(case.get("type") or "")
    method = str(case.get("designMethod") or "")
    text = f"{title} {ctype} {method}"

    existing = str(case.get("sourceSection") or "")
    if existing in SECTION_CN:
        return existing
    if "非功能" in text:
        return "nfr"
    if ctype in ("安全", "并发幂等", "数据一致性") or "性能" in text or "响应时长" in text:
        return "nfr"
    if ctype in ("异常", "边界") or any(k in text for k in ("错误推测", "异常场景", "边界值", "负面")):
        return "exception"
    if ctype in ("正向", "状态流转") or "验收" in text or "场景法" in text:
        return "acceptance"
    return None
