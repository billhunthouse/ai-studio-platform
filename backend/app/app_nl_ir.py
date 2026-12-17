"""App 自动化：中文用例步骤 → 框架无关白名单 App IR → Maestro 草稿。

阶段 A 只生成草稿，不接真机、不执行：
1. LLM 仅做「自然语言 → 结构化 IR」翻译，受白名单关键字约束；
2. 校验失败 / 模型不可用时回退确定性规则编译；
3. 默认编译为 Maestro YAML；Appium 仅作为兼容目标保留。
"""
from __future__ import annotations

import re
from typing import Any

ALLOWED = {
    "launch", "click", "input", "swipe", "wait",
    "image", "assert", "screenshot", "design_check",
}
ARG_KEYS = {
    "launch": {"package", "wait"},
    "click": {"value", "locatorStrategy"},
    "input": {"value", "text", "locatorStrategy"},
    "swipe": {"from", "to"},
    "wait": {"ms"},
    "image": {"template", "threshold"},
    "assert": {"expected", "layer"},
    "screenshot": {"filename"},
    "design_check": {"note"},
}

SYSTEM = """你是 App 自动化用例生成器。把中文测试步骤逐条翻译成结构化 IR（JSON），不要解释过程。
只输出 JSON 对象：
{"steps":[{"raw":"原始步骤","keyword":"关键词","args":{...},"confidence":"high|medium|low","note":"可选"}]}
allowed keywords: launch(启动App), click(点击), input(输入), swipe(滑动), wait(等待),
image(图像识别), assert(断言), screenshot(截图), design_check(无法映射的抽象步骤)。
args 约定：
- launch: {"package":"com.demo.app","wait":"1500"}
- click/input: {"value":"id=元素标识","locatorStrategy":"语义定位|图像识别|坐标"}
- input 另需 {"text":"输入内容；未知用 {{TEST_VALUE}}"}
- swipe: {"from":"540,1900","to":"540,600"}
- wait: {"ms":"1000"}
- image: {"template":"icon.png","threshold":"0.9"}
- assert: {"expected":"页面应出现的文本","layer":"UI"}
- screenshot: {"filename":"step.png"}
- design_check: {"note":"需要人工补全的原因"}
规则：不要编造业务数据；定位不确定时 confidence=low 并在 note 说明；抽象步骤用 design_check。"""

RULES: list[tuple[str, str, str]] = [
    (r"(启动|打开|launch)\s*(App|应用)?", "launch", "high"),
    # 「点」「轻触」「长按」也是常见手测写法；放在「点击」之后避免拆词
    (r"(点击|单击|press|touch|轻触|长按|点(?![击]))", "click", "high"),
    (r"(输入|填写|填入|fill)", "input", "high"),
    (r"(滑动|上滑|下滑|swipe)", "swipe", "medium"),
    (r"(等待|wait)", "wait", "high"),
    (r"(图像识别|识别图片|识别|image|ocr)", "image", "medium"),
    (r"(断言|验证|检查|确认|assert)", "assert", "high"),
    (r"(截图|screenshot)", "screenshot", "high"),
]

TRIM = " ：:，,。;；"


def _rest(raw: str, pattern: str) -> str:
    return re.sub(pattern, "", raw, count=1, flags=re.I).strip(TRIM)


def _strategy(raw: str) -> str:
    if "坐标" in raw or re.search(r"\d+\s*[,，]\s*\d+", raw):
        return "坐标"
    if any(k in raw for k in ("图像", "图片", "模板", "template", "ocr")):
        return "图像识别"
    return "语义定位"


def _value_for(rest: str, strategy: str) -> str:
    if strategy == "坐标":
        m = re.search(r"(-?\d+)\s*[,，]\s*(-?\d+)", rest)
        return f"{m.group(1)},{m.group(2)}" if m else (rest or "540,960")
    if strategy == "图像识别":
        m = re.search(r"([\w.-]+\.(?:png|jpg|jpeg))", rest, re.I)
        return f"template={m.group(1) if m else 'target.png'}"
    # 手测文案即界面可见文本，用 text= 语义定位；臆造 id= 会导致真机定位失败
    inner = re.findall(r"[「『\"'（(]([^」』\"'）)]+)[」』\"'）)]", rest)
    target = inner[-1] if inner else rest
    return "text=" + re.sub(r"\s+", " ", target or "目标元素").strip(" ：:，,。;；")


def compile_step(raw: str) -> dict[str, Any]:
    """单条中文步骤 → App IR（确定性规则）。"""
    text = str(raw or "").strip()
    for pattern, keyword, confidence in RULES:
        match = re.search(pattern, text, re.I)
        if not match:
            continue
        rest = _rest(text, pattern)
        if keyword == "launch":
            pkg = re.search(r"[a-z][a-zA-Z0-9_]*(\.[a-zA-Z0-9_]+){2,}", rest, re.I)
            args = {"package": pkg.group(0) if pkg else "com.demo.member", "wait": "1500"}
        elif keyword == "click":
            strategy = _strategy(text)
            args = {"value": _value_for(rest, strategy), "locatorStrategy": strategy}
        elif keyword == "input":
            strategy = _strategy(text)
            parts = rest.split()
            target = parts[0] if parts else "输入框"
            value_text = " ".join(parts[1:]) if len(parts) > 1 else "{{TEST_VALUE}}"
            args = {
                "value": _value_for(target, strategy),
                "text": value_text,
                "locatorStrategy": strategy,
            }
        elif keyword == "swipe":
            coords = re.findall(r"(-?\d+)\s*[,，]\s*(-?\d+)", rest)
            src = f"{coords[0][0]},{coords[0][1]}" if coords else "540,1900"
            dst = f"{coords[1][0]},{coords[1][1]}" if len(coords) > 1 else "540,600"
            args = {"from": src, "to": dst}
        elif keyword == "wait":
            digits = re.search(r"\d+", rest)
            args = {"ms": digits.group(0) if digits else "1000"}
        elif keyword == "image":
            m = re.search(r"([\w.-]+\.(?:png|jpg|jpeg))", rest, re.I)
            th = re.search(r"0\.\d+", rest)
            args = {"template": m.group(1) if m else "target.png", "threshold": th.group(0) if th else "0.9"}
        elif keyword == "assert":
            args = {"expected": rest or "页面显示预期结果", "layer": "UI"}
        else:
            name = rest if rest.endswith(".png") else "step.png"
            args = {"filename": name}
        is_temp = args.get("locatorStrategy") == "坐标"
        return {
            "keyword": keyword,
            "args": args,
            "raw": text,
            "confidence": "medium" if is_temp else confidence,
            "note": "坐标仅作临时手段，需尽快替换" if is_temp else "",
        }
    return {
        "keyword": "design_check",
        "args": {"note": "未能映射为 App 操作，请人工补全步骤或明确页面元素"},
        "raw": text,
        "confidence": "low",
        "note": "抽象步骤，需人工核对",
    }


def _sanitize(items: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        keyword = str(item.get("keyword") or "").strip()
        note = str(item.get("note") or "")
        if keyword not in ALLOWED:
            keyword = "design_check"
            note = (note + "（关键字不可用，转人工核对）").strip()
        args = {
            str(k): str(v)
            for k, v in (item.get("args") or {}).items()
            if str(k) in ARG_KEYS[keyword]
        }
        confidence = item.get("confidence")
        out.append({
            "keyword": keyword,
            "args": args,
            "raw": str(item.get("raw") or ""),
            "confidence": confidence if confidence in ("high", "medium", "low") else "medium",
            "note": note,
        })
    return out


def compile_case(title: str, steps: list[str], case_id: str = "", expected: str = "") -> dict[str, Any]:
    irs: list[dict[str, Any]] = []
    for index, raw in enumerate(steps, 1):
        step = compile_step(raw)
        step["index"] = index
        irs.append(step)
    if expected and not any(s["keyword"] == "assert" for s in irs):
        step = compile_step(f"断言 {expected}")
        step["index"] = len(irs) + 1
        irs.append(step)
    return {"caseId": case_id, "title": title, "steps": irs}


def to_appium_script(case: dict[str, Any]) -> str:
    """把 IR 渲染为可读 Appium Python 草稿；每步留存截图与页面层级。"""
    case_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(case.get("caseId") or "app_case"))
    title = str(case.get("title") or "App 自动化用例").replace("\n", " ")
    lines = [
        "from pathlib import Path",
        "import time",
        "from appium import webdriver",
        "from appium.webdriver.common.appiumby import AppiumBy",
        "",
        f"SHOT_DIR = Path('artifacts/app') / {case_id!r}",
        "SHOT_DIR.mkdir(parents=True, exist_ok=True)",
        "",
        "def test_app_flow(driver):",
        f"    # {title} · {case_id}",
    ]
    for step in case.get("steps") or []:
        index = int(step.get("index") or 0)
        keyword = step.get("keyword")
        args = step.get("args") or {}
        raw = str(step.get("raw") or "").replace("\n", " ")
        lines.append(f"    # {index}. {raw}")
        if keyword == "launch":
            lines.append(f"    # TODO(阶段 C): 启动 {args.get('package', '')}，等待 {args.get('wait', '1500')}ms")
        elif keyword == "click":
            value = str(args.get("value") or "text=目标元素")
            if args.get("locatorStrategy") == "坐标":
                lines.append(f"    # 临时坐标定位：{value}（需尽快替换为语义定位）")
            elif value.startswith("id="):
                lines.append(f"    driver.find_element(AppiumBy.ID, {value[3:]!r}).click()")
            elif value.startswith("text="):
                label = value[5:]
                expr = f"//*[@text='{label}' or @content-desc='{label}' or contains(@content-desc, '{label}')]"
                lines.append(f"    driver.find_element(AppiumBy.XPATH, {expr!r}).click()")
            else:
                lines.append(f"    # 图像识别兜底：{value}（阶段 C 接入 Airtest）")
        elif keyword == "input":
            value = str(args.get("value") or "id=输入框")
            text = str(args.get("text") or "{{TEST_VALUE}}")
            if value.startswith("id="):
                lines.append(f"    driver.find_element(AppiumBy.ID, {value[3:]!r}).send_keys({text!r})")
            else:
                lines.append(f"    # 图像识别兜底输入：{value} → {text}（阶段 C 接入 Airtest）")
        elif keyword == "swipe":
            lines.append(f"    # 滑动 {args.get('from', '')} → {args.get('to', '')}（阶段 C 接入手势）")
        elif keyword == "wait":
            try:
                seconds = float(str(args.get("ms") or "1000")) / 1000
            except ValueError:
                seconds = 1.0
            lines.append(f"    time.sleep({seconds:.2f})")
        elif keyword == "image":
            lines.append(
                f"    # 图像识别：{args.get('template', '')} 阈值 {args.get('threshold', '0.9')}（阶段 C 接入 Airtest）"
            )
        elif keyword == "assert":
            lines.append(f"    assert {str(args.get('expected') or '')!r} in driver.page_source")
        elif keyword == "screenshot":
            lines.append(f"    driver.save_screenshot(str(SHOT_DIR / {str(args.get('filename') or 'step.png')!r}))")
        else:
            lines.append(f"    # [人工核对] {args.get('note', '')}")
        lines.append(f"    driver.save_screenshot(str(SHOT_DIR / 'step_{index:02d}.png'))")
        lines.append(f"    (SHOT_DIR / 'step_{index:02d}_hierarchy.xml').write_text(driver.page_source, encoding='utf-8')")
    if len(lines) == 10:
        lines.append("    pass")
    return "\n".join(lines) + "\n"


def _default_script(case: dict[str, Any]) -> str:
    """默认脚本目标为 Appium（真机执行主通道），Maestro 仍可显式指定。"""
    from .app_step_compiler import compile_case

    try:
        return compile_case(case, case.get("steps") or [], framework="Appium", allow_manual=True)["script"]
    except Exception:  # noqa: BLE001 —— 草稿预览必须始终可用，编译失败退回注释版
        from .app_step_compiler import render_maestro

        return render_maestro(case, case.get("steps") or [], allow_manual=True)


def compile_nl(
    title: str,
    steps: list[str],
    expected: str = "",
    case_id: str = "",
) -> dict[str, Any]:
    """优先 LLM，失败回退规则编译。返回 Maestro 草稿预览结构。"""
    raw_steps = [str(s).strip() for s in (steps or []) if s and str(s).strip()]
    warnings: list[str] = []
    if not raw_steps:
        return {
            "engine": "none", "irSteps": [], "warnings": ["没有可编译的步骤"], "script": "",
        }

    try:
        from .llm import chat_json

        payload = chat_json(SYSTEM, "标题：" + title + "\n步骤：\n" + "\n".join(raw_steps))
        ir = _sanitize(payload.get("steps") or [])
        if len(ir) == len(raw_steps):
            for index, step in enumerate(ir, 1):
                step["index"] = index
            uncertain = [s for s in ir if s["confidence"] == "low" or s["keyword"] == "design_check"]
            if uncertain:
                warnings.append(f"{len(uncertain)} 条步骤定位不确定，确认前请人工核对")
            case = {"caseId": case_id, "title": title, "steps": ir}
            return {
                "engine": "llm",
                "irSteps": ir,
                "warnings": warnings,
                "script": _default_script(case),
            }
        warnings.append("模型输出条数与输入不一致，已回退规则编译")
    except Exception as exc:  # noqa: BLE001 —— LLM 不可用或输出不合法都回退
        warnings.append(f"LLM 不可用或输出不合法（{str(exc)[:80]}），已回退规则编译")

    case = compile_case(title, raw_steps, case_id=case_id, expected=expected)
    ir = case["steps"]
    for step in ir:
        if step["confidence"] == "low" or step["keyword"] == "design_check":
            warnings.append(f"步骤需人工核对：「{step['raw']}」{step['note']}")
    return {
        "engine": "rules",
        "irSteps": ir,
        "warnings": warnings,
        "script": _default_script(case),
    }
