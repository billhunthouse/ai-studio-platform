"""自然语言 → 关键字 IR（B4）。

设计原则（复用既有执行链路，不另起引擎）：
1. LLM 只做「自然语言 → 结构化 IR」的翻译，输出受白名单关键字约束；
2. 校验失败/模型不可用时回退规则编译器（ui_step_compiler.compile_step）——确定性兜底；
3. 生成结果仍走既有 IR → Playwright 脚本 → 浏览器执行的链路，不引新执行器。
"""
from __future__ import annotations

from typing import Any

ALLOWED = {"nav", "fill", "click", "select", "check", "scroll", "screenshot", "assert", "wait", "design_check"}
ARG_KEYS = {
    "nav": {"target", "locator"},
    "fill": {"target", "locator", "value"},
    "click": {"target", "locator"},
    "select": {"target", "locator", "value"},
    "check": {"target", "locator"},
    "scroll": {"target", "locator"},
    "screenshot": {"target", "locator"},
    "assert": {"expectation"},
    "wait": {"durationMs"},
    "design_check": {"category", "advice"},
}

SYSTEM = """你是 Web UI 自动化脚本生成器。把中文测试步骤逐条翻译成结构化 IR（JSON），不要解释过程。
只输出 JSON 对象：
{"steps":[{"raw":"原始步骤","keyword":"关键词","args":{...},"confidence":"high|medium|low","note":"可选"}]}
allowed keywords: nav(打开页面), fill(输入), click(点击), select(下拉选择), check(勾选/校验勾选),
scroll(滚动), screenshot(截图), assert(断言页面可见/包含), wait(等待), design_check(无法定位的抽象步骤)。
args 约定：
- nav: {"target":"页面描述","locator":"可访问路径或按钮定位，如 /login 或 text=首页"}
- fill: {"target":"字段描述","locator":"input[name='phone'] 之类","value":"要填的值；未知用 {{TEST_VALUE}}"}
- click/check/scroll/screenshot: {"target":"元素描述","locator":"button:has-text('登录') 之类"}
- select: {"target":"下拉","locator":"select[name='x']","value":"选项文本"}
- assert: {"expectation":"页面上应出现的文本或结果"}
- wait: {"durationMs":1000}
规则：不要编造业务数据；定位不到时用 confidence=low 并在 note 说明；抽象步骤用 design_check。"""


def _sanitize(steps: list[Any]) -> list[dict[str, Any]]:
    out = []
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        kw = str(s.get("keyword") or "").strip()
        if kw not in ALLOWED:
            kw, s = "design_check", {**s, "keyword": "design_check",
                                     "note": (s.get("note") or "") + "（关键字不可用，转人工核对）"}
        args = {k: v for k, v in (s.get("args") or {}).items() if k in ARG_KEYS[kw]}
        conf = s.get("confidence") if s.get("confidence") in ("high", "medium", "low") else "medium"
        out.append({
            "keyword": kw, "args": args, "raw": str(s.get("raw") or ""),
            "confidence": conf, "note": str(s.get("note") or ""),
        })
    return out


def compile_nl(title: str, steps: list[str], base_url: str = "") -> dict[str, Any]:
    """优先 LLM，失败回退规则编译。返回 {engine, irSteps, warnings}。"""
    warnings: list[str] = []
    raw_steps = [s for s in steps if s and s.strip()]
    if not raw_steps:
        return {"engine": "none", "irSteps": [], "warnings": ["没有可编译的步骤"]}

    # 1) LLM 通道（受约束 JSON）
    try:
        from .llm import chat_json
        payload = chat_json(SYSTEM, "标题：" + title + "\n步骤：\n" + "\n".join(raw_steps))
        ir = _sanitize(payload.get("steps") or [])
        if len(ir) == len(raw_steps):
            low = [s for s in ir if s["confidence"] == "low" or s["keyword"] == "design_check"]
            if low:
                warnings.append(f"{len(low)} 条步骤定位不确定，执行前建议人工核对定位器")
            return {"engine": "llm", "irSteps": ir, "warnings": warnings}
        warnings.append("模型输出条数与输入不一致，已回退规则编译")
    except Exception as exc:  # noqa: BLE001 —— LLMUnavailable / 输出不合法都回退
        warnings.append(f"LLM 不可用或输出不合法（{str(exc)[:80]}），已回退规则编译")

    # 2) 规则通道（确定性兜底）
    from .ui_step_compiler import compile_step
    ir = []
    for raw in raw_steps:
        st = compile_step(raw)
        ir.append({"keyword": st.keyword, "args": st.args, "raw": st.raw,
                   "confidence": st.confidence, "note": st.note})
        if st.keyword in ("unknown", "design_check") or st.confidence == "low":
            warnings.append(f"步骤需人工补充：「{raw}」{st.note}")
    return {"engine": "rules", "irSteps": ir, "warnings": warnings}
