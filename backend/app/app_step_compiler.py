"""App 自动化阶段 B：框架无关 App IR → 可插拔脚本目标 → 安全扫描。

约定：
1. 用例资产只保存 App IR；Maestro 为默认目标，Appium 作为兼容目标保留；
2. 只渲染白名单关键字，任何输入都经 JSON 转义，不拼接可执行代码；
3. 目标不支持的能力显式报错，不静默降级成看似可执行的错误脚本；
4. 落库前统一走 artifact_scan，高危阻断、中危警告。
"""
from __future__ import annotations

import ast
import json
import re
from typing import Any

from . import artifact_scan

ALLOWED = {
    "launch", "click", "input", "swipe", "wait",
    "image", "assert", "assert_not_visible", "screenshot", "design_check", "shell",
}

NODE_TO_KEYWORD = {
    "启动 App": "launch", "点击": "click", "输入": "input", "滑动": "swipe",
    "等待": "wait", "图像识别": "image", "断言": "assert", "断言不存在": "assert_not_visible",
    "截图": "screenshot", "人工核对": "design_check", "Shell 命令": "shell",
}

DEFAULT_ARGS: dict[str, dict[str, str]] = {
    "launch": {"package": "com.demo.member", "wait": "1500"},
    "click": {"value": "id=目标元素", "locatorStrategy": "语义定位"},
    "input": {"value": "id=输入框", "text": "{{TEST_VALUE}}", "locatorStrategy": "语义定位"},
    "swipe": {"from": "540,1900", "to": "540,600"},
    "wait": {"ms": "1000"},
    "image": {"template": "target.png", "threshold": "0.9"},
    "assert": {"expected": "页面显示预期结果", "layer": "UI"},
    "assert_not_visible": {"expected": "不应出现的文本", "layer": "UI"},
    "screenshot": {"filename": "step.png"},
    "design_check": {"note": "请人工补全步骤"},
    "shell": {"command": "id"},
}


def _parse_config(config: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in re.split(r"[,，]", str(config or "")):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        out[key.strip()] = value.strip()
    return out


def normalize_steps(raw_steps: list[Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """兼容 App IR 与画布 FlowNode 两种输入，统一成白名单 IR。

    未识别 keyword 的处理（2026-12-12 修复静默降级）：
    旧实现直接转 design_check 且 note 为空，用户看到的是
    「design_check 需人工补全」这种无法定位的报错，看不出真实原因是
    字段名写错（用了 action 而不是 keyword）还是 keyword 不在白名单。
    现在把「原始值 + 可能的原因 + 可用列表」都写进 warning 与 note。
    """
    steps: list[dict[str, Any]] = []
    warnings: list[str] = []
    for i, raw in enumerate(raw_steps or [], 1):
        if not isinstance(raw, dict):
            warnings.append(f"第 {i} 步不是对象，已跳过：{type(raw).__name__}")
            continue
        keyword = str(raw.get("keyword") or "").strip()
        unknown_hint = ""
        if keyword not in ALLOWED:
            node_type = str(raw.get("type") or "").strip()
            keyword = NODE_TO_KEYWORD.get(node_type, "")
        if keyword not in ALLOWED:
            unknown_hint = _explain_unknown_step(raw, i)
            warnings.append(unknown_hint)
            keyword = "design_check"
        source = raw.get("args") or raw.get("params") or _parse_config(str(raw.get("config") or ""))
        args = {str(k): str(v) for k, v in (source or {}).items()}
        merged = {**DEFAULT_ARGS[keyword], **args}
        confidence = raw.get("confidence")
        if confidence not in ("high", "medium", "low"):
            confidence = "medium"
        note = str(raw.get("note") or "")
        if unknown_hint:
            note = (note + " " + unknown_hint).strip()
        if merged.get("locatorStrategy") == "坐标":
            note = (note + " 坐标仅作临时手段，需尽快替换").strip()
            confidence = "medium" if confidence == "high" else confidence
            warnings.append(f"第 {i} 步使用坐标定位（临时手段），换分辨率后需重新采集")
        steps.append({
            "index": i,
            "keyword": keyword,
            "args": merged,
            "raw": str(raw.get("raw") or raw.get("label") or f"步骤 {i}"),
            "confidence": confidence,
            "note": note,
            # 步骤级重试次数（画布节点的 retry 字段；0 表示不重试）
            "retry": max(0, min(int(float(raw.get("retry") or 0)), 3)),
            # 保留用户原本写的 keyword 与误用字段，报错时能指出「你写的是 X」
            "originalKeyword": str(raw.get("keyword") or "").strip(),
            "wrongField": next((k for k in ("action", "command", "step", "op") if raw.get(k)), ""),
        })
    return steps, warnings


def _explain_unknown_step(raw: dict[str, Any], index: int) -> str:
    """给「无法识别」的步骤生成能定位问题的说明。

    把三种最常见原因直接点出来，用户不用去读编译器源码：
    - 字段名写错（action / type 而 keyword 缺失）
    - keyword 值不在白名单（常见是把 Maestro 命令名当 keyword，如 launchApp）
    - 白名单本身
    """
    label = str(raw.get("label") or raw.get("raw") or f"步骤 {index}")
    raw_keyword = str(raw.get("keyword") or "").strip()
    parts = [f"第 {index} 步「{label}」无法映射为可执行关键字"]
    if not raw_keyword:
        guessed = [k for k in ("action", "command", "step", "op") if raw.get(k)]
        if guessed:
            parts.append(f"字段名应为 keyword，你用的是 {guessed[0]}")
        else:
            parts.append("缺少 keyword 字段")
    else:
        parts.append(f"keyword={raw_keyword!r} 不在白名单")
        lowered = raw_keyword.lower()
        alias = next((a for a in _KEYWORD_ALIASES if a.lower() == lowered), "")
        if alias:
            parts.append(f"应写作 {_KEYWORD_ALIASES[alias]!r}")
    parts.append(f"可用关键字：{', '.join(sorted(ALLOWED))}")
    parts.append(f"各关键字的 args 示例见 GET /api/v1/app/cases/ir-schema")
    return "；".join(parts)


# 常见误写 → 正确 keyword。用户按 Maestro 命令名或 Appium 术语写时会踩到。
_KEYWORD_ALIASES = {
    "launchApp": "launch", "launchapp": "launch", "start": "launch", "启动": "launch",
    "tap": "click", "clickOn": "click", "点击": "click",
    "inputText": "input", "type": "input", "输入": "input",
    "scroll": "swipe", "swipeUp": "swipe", "滑动": "swipe",
    "sleep": "wait", "delay": "wait", "等待": "wait",
    "assertVisible": "assert", "verify": "assert", "check": "assert", "断言": "assert",
    "takeScreenshot": "screenshot", "screenshot": "screenshot", "截图": "screenshot",
    "imageMatch": "image", "图像识别": "image",
}


def ir_schema() -> dict[str, Any]:
    """返回 App IR 的完整契约，供前端表单与外部脚本生成步骤时对照。

    对外暴露（GET /api/v1/app/cases/ir-schema），避免用户靠猜字段名。
    """
    field_docs = {
        "launch": {"package": "App 包名，如 com.dejavocab.app", "wait": "启动后等待毫秒数"},
        "click": {"value": "定位值：text=播客 或 id=xxx 或 540,960（坐标）",
                  "locatorStrategy": "语义定位 / 坐标"},
        "input": {"value": "先点击的目标，同 click", "text": "要输入的文本",
                  "locatorStrategy": "语义定位 / 坐标"},
        "swipe": {"from": "起点 x,y", "to": "终点 x,y"},
        "wait": {"ms": "等待毫秒数"},
        "image": {"template": "模板图文件名", "threshold": "相似度阈值 0-1"},
        "assert": {"expected": "页面应出现的文本，支持正则（如 播客|Podcast）", "layer": "UI"},
        "screenshot": {"filename": "截图文件名"},
        "design_check": {"note": "需人工补全的说明"},
        "shell": {"command": "设备上执行的命令（需 Root 模式；走 adb shell / su -c）"},
    }
    examples = {
        "launch": {"keyword": "launch", "args": {"package": "com.dejavocab.app"}, "raw": "启动 App"},
        "click": {"keyword": "click", "args": {"value": "text=语料", "locatorStrategy": "语义定位"}, "raw": "点击语料 tab"},
        "assert": {"keyword": "assert", "args": {"expected": "语料|Corpus", "layer": "UI"}, "raw": "断言语料页"},
        "screenshot": {"keyword": "screenshot", "args": {"filename": "corpus"}, "raw": "截图留痕"},
        "shell": {"keyword": "shell", "args": {"command": "pm clear com.dejavocab.app"}, "raw": "清空 App 数据"},
    }
    return {
        "keywordField": "keyword",
        "noteField": "raw",
        "allowedKeywords": sorted(ALLOWED),
        "nodeTypeToKeyword": NODE_TO_KEYWORD,
        "aliases": _KEYWORD_ALIASES,
        "args": field_docs,
        "examples": examples,
        "tips": [
            "字段名是 keyword，不是 action/type/command",
            "click/input 的定位值放 args.value，形如 text=语料 或 id=xxx",
            "assert 的 args.expected 按正则匹配，中文 App 用 中文|English 兼容两种语言",
            "未识别的 keyword 会被转成 design_check（人工核对），不会静默通过",
        ],
    }


def _locator(value: str) -> tuple[str, str]:
    """语义定位值 → (AppiumBy 常量, 实际值)。优先 resource-id / accessibility id。"""
    text = str(value or "")
    if text.startswith("id="):
        return "AppiumBy.ID", text[3:]
    if text.startswith("accessibility="):
        return "AppiumBy.ACCESSIBILITY_ID", text[len("accessibility="):]
    if text.startswith("xpath="):
        return "AppiumBy.XPATH", text[len("xpath="):]
    if text.startswith("text="):
        return "AppiumBy.XPATH", f"//*[@text={text[len('text='):]!r}]"
    return "AppiumBy.ID", text


def _coords(value: str) -> tuple[int, int]:
    found = re.findall(r"-?\d+", str(value or ""))
    if len(found) >= 2:
        return int(found[0]), int(found[1])
    return 540, 960


def _appium_find_expr(value: str) -> str:
    """IR 定位值 → Appium Python 查找表达式（与运行时 app_executor._find_element 语义对齐）。

    text=/裸文案 用 XPath 同时匹配 text 与 content-desc（Compose / Flutter 都渲染到这两处），
    并带 contains 兜底，和运行时一样能命中带换行的复合文案。
    """
    text = str(value or "")
    if text.startswith("id="):
        return f"driver.find_element(AppiumBy.ID, {text[3:]!r})"
    if text.startswith("accessibility="):
        return f"driver.find_element(AppiumBy.ACCESSIBILITY_ID, {text[len('accessibility='):]!r})"
    if text.startswith("xpath="):
        return f"driver.find_element(AppiumBy.XPATH, {text[len('xpath='):]!r})"
    label = text[len("text="):] if text.startswith("text=") else text
    quoted = label.replace("'", "\\'")
    # 只写精确匹配：contains 兜底交给运行时（运行时先精确、再包含），
    # 否则说明文案「…小红书和播客 · TED」会抢在底部导航「播客」前面被点到。
    expr = f"//*[@text='{quoted}' or @content-desc='{quoted}']"
    return f"driver.find_element(AppiumBy.XPATH, {expr!r})"


def render_script(case: dict[str, Any], steps: list[dict[str, Any]]) -> str:
    """渲染可读且语法合法的 Appium Python 脚本草稿。

    语义与运行时 app_executor 对齐：launch 先强停再拉起、optional 步骤失败即跳过、
    断言按正则匹配、文本定位同时匹配 text/content-desc。
    """
    case_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(case.get("id") or case.get("caseId") or "app_case"))
    title = str(case.get("title") or "App 自动化用例").replace("\n", " ").replace("'''", "'")
    lines = [
        "from pathlib import Path",
        "import re",
        "import time",
        "from appium import webdriver",
        "from appium.webdriver.common.appiumby import AppiumBy",
        "",
        "import base64",
        "",
        "def _tap_image(driver, template):",
        "    path = Path(template)",
        "    if not path.is_file():",
        "        raise FileNotFoundError(f'图像模板不存在：{template}')",
        "    encoded = base64.b64encode(path.read_bytes()).decode('ascii')",
        "    driver.find_element(AppiumBy.IMAGE, encoded).click()",
        "",
        f"ARTIFACT_DIR = Path('artifacts/app') / {case_id!r}",
        "ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)",
        "",
        "def test_app_flow(driver):",
        f"    '''{title} · {case_id}'''",
    ]
    if not steps:
        lines.append("    # 暂无步骤，请先人工补全")
        lines.append("    pass")
    for step in steps:
        index = int(step.get("index") or 0)
        keyword = step.get("keyword")
        args = step.get("args") or {}
        raw = str(step.get("raw") or "").replace("\n", " ")
        optional = _is_optional(args)
        lines.append(f"    # {index}. {raw}")
        if keyword == "launch":
            package = str(args.get("package") or "")
            lines.append("    try:")
            lines.append(f"        driver.terminate_app({package!r})")
            lines.append("    except Exception:")
            lines.append("        pass  # 应用本来就没在跑")
            lines.append(f"    driver.activate_app({package!r})")
            lines.append(f"    time.sleep({min(float(args.get('wait') or 1500) / 1000, 30):.2f})")
        elif keyword == "click":
            strategy = str(args.get("locatorStrategy") or "语义定位")
            if strategy == "坐标":
                x, y = _coords(args.get("value"))
                lines.append(f"    # 临时坐标定位，需尽快替换为语义定位：{args.get('value')}")
                lines.append(f"    driver.tap([({x}, {y})])")
            elif strategy == "图像识别":
                lines.append(f"    # Appium images 插件图像兜底：{args.get('value')}")
                lines.append(f"    _tap_image(driver, {str(args.get('value')).removeprefix('template=')!r})")
            elif optional:
                lines.append("    try:")
                lines.append(f"        {_appium_find_expr(str(args.get('value') or ''))}.click()")
                lines.append("    except Exception:")
                lines.append("        pass  # 可选步骤：目标未出现则跳过")
            else:
                lines.append(f"    {_appium_find_expr(str(args.get('value') or ''))}.click()")
        elif keyword == "input":
            strategy = str(args.get("locatorStrategy") or "语义定位")
            text = str(args.get("text") or "{{TEST_VALUE}}")
            if strategy == "图像识别" or strategy == "坐标":
                lines.append(f"    # 图像/坐标兜底输入，需人工确认目标输入框：{args.get('value')} → {text}")
            else:
                lines.append(f"    {_appium_find_expr(str(args.get('value') or ''))}.send_keys({text!r})")
        elif keyword == "swipe":
            x1, y1 = _coords(args.get("from"))
            x2, y2 = _coords(args.get("to"))
            lines.append(f"    driver.swipe({x1}, {y1}, {x2}, {y2}, 600)")
        elif keyword == "wait":
            try:
                seconds = min(float(args.get("ms") or 1000) / 1000, 60)
            except ValueError:
                seconds = 1.0
            lines.append(f"    time.sleep({seconds:.2f})")
        elif keyword == "image":
            template = str(args.get("template") or "target.png")
            lines.append(f"    # Appium images 插件图像兜底，阈值 {args.get('threshold', '0.9')}")
            lines.append(f"    _tap_image(driver, {template!r})")
        elif keyword == "assert":
            expected = str(args.get("expected") or "预期结果")
            layer = str(args.get("layer") or "UI")
            # 断言按正则匹配（语料|Corpus、\d+m），非法正则退回子串 —— 与运行时一致
            lines.append(f"    _pattern = {expected!r}")
            lines.append("    try:")
            lines.append("        _hit = bool(re.search(_pattern, driver.page_source))")
            lines.append("    except re.error:")
            lines.append("        _hit = _pattern in driver.page_source")
            lines.append(f"    assert _hit, {('断言失败（' + layer + '）：页面未出现 ' + expected)!r}")
        elif keyword == "assert_not_visible":
            expected = str(args.get("expected") or "不应出现的文本")
            lines.append(f"    _pattern = {expected!r}")
            lines.append("    try:")
            lines.append("        _hit = bool(re.search(_pattern, driver.page_source))")
            lines.append("    except re.error:")
            lines.append("        _hit = _pattern in driver.page_source")
            lines.append(f"    assert not _hit, {('断言失败：页面不应出现 ' + expected)!r}")
        elif keyword == "screenshot":
            filename = re.sub(r"[^A-Za-z0-9_.-]", "_", str(args.get("filename") or "step.png"))
            lines.append(f"    driver.save_screenshot(str(ARTIFACT_DIR / {filename!r}))")
        elif keyword == "shell":
            command = str(args.get("command") or "").replace("\n", " ")
            lines.append(f"    # [root shell] 平台侧执行：{command}")
        else:
            lines.append(f"    # [人工核对] {str(args.get('note') or '请补全步骤')}")
        lines.append(f"    driver.save_screenshot(str(ARTIFACT_DIR / 'step_{index:02d}.png'))")
        lines.append(f"    (ARTIFACT_DIR / 'step_{index:02d}_hierarchy.xml').write_text(driver.page_source, encoding='utf-8')")
    return "\n".join(lines) + "\n"


def _is_optional(args: dict[str, Any]) -> bool:
    """IR 的 optional 标记（字符串 "true"/"1"/"yes" 或布尔都认）。

    Maestro 的 optional: true 表示「元素不在就跳过」，适合登录页、
    权限弹窗、引导页这类时有时无的前置步骤。
    """
    value = args.get("optional")
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "1", "yes", "y"}


def _maestro_text(value: str) -> str:
    """文本 → Maestro 的 text 正则。

    Maestro 的 ``text`` 字段按**正则**匹配，不是字面量。旧实现无条件 re.escape，
    把「播客|Podcast」这种多语言断言转义成字面量 `播客\\|Podcast`，
    导致设备切到中文（zh-CN）后断言英文文案必然失败，且失败原因伪装成「环境问题」。

    这里只转义真正会破坏正则语义的字符，保留 | . * + ? ^ $ { } [ ] ( ) 的用法，
    让断言可以写成「播客|Podcast」覆盖多语言，或「6 Minute English.*」覆盖截断文案。
    仍拒绝纯空值与换行，避免生成空断言。
    """
    text = str(value or "").strip()
    if not text:
        raise ValueError("断言文本为空")
    # 已带正则语法（交替/量词/字符组/锚点）时原样使用；否则按字面量安全转义
    if re.search(r"[|*+?^$\[\]()\\]", text):
        return text
    return re.escape(text)


def _maestro_selector(value: str) -> dict[str, str]:
    """App IR 定位值 → Maestro selector；无法无损转换时显式拒绝。"""
    text = str(value or "").strip()
    if text.startswith("id="):
        return {"id": text[3:]}
    if text.startswith("accessibility="):
        # Android accessibility 文本在 Maestro 中按 text 匹配。
        return {"text": _maestro_text(text[len("accessibility="):])}
    if text.startswith("text="):
        return {"text": _maestro_text(text[len("text="):])}
    if text.startswith("template="):
        raise ValueError("Maestro 编译目标不支持图像模板定位，请改用语义定位或坐标")
    if text.startswith("xpath="):
        raise ValueError("Maestro 编译目标不支持 XPath，请改用 resource-id、文本或坐标")
    return {"text": _maestro_text(text)}


def _maestro_locator_yaml(selector: dict[str, str]) -> str:
    return "{ " + ", ".join(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in selector.items()) + " }"


def render_maestro(case: dict[str, Any], steps: list[dict[str, Any]], allow_manual: bool = False) -> str:
    """把同一份 App IR 编译为 Maestro Flow YAML；预览可保留人工核对注释。"""
    package = str(case.get("packageName") or "")
    for step in steps:
        if step.get("keyword") == "launch":
            package = str((step.get("args") or {}).get("package") or package)
            break
    lines = [f"appId: {json.dumps(package or 'com.demo.member', ensure_ascii=False)}", "---"]
    for step in steps:
        index = int(step.get("index") or 0)
        keyword = step.get("keyword")
        args = step.get("args") or {}
        raw = str(step.get("raw") or "").replace("\n", " ")
        lines.append(f"# {index}. {raw}")
        if keyword == "launch":
            lines.append("- launchApp")
        elif keyword == "click":
            strategy = str(args.get("locatorStrategy") or "语义定位")
            if strategy == "坐标":
                x, y = _coords(args.get("value"))
                lines.append(f"- tapOn: {{ point: {json.dumps(f'{x},{y}')} }}")
            else:
                try:
                    selector = _maestro_selector(str(args.get("value") or ""))
                    # optional: true —— 元素不在就跳过这一步，不判失败。
                    # 用于「登录页/权限弹窗可能不出现」这类前置引导：
                    # 实测 DejaVocab 每次 launchApp 都回登录页，用例需要
                    # 「有登录页就点『先不登录』，没有就继续」。
                    if _is_optional(args):
                        selector = {**selector, "optional": True}
                    lines.append(f"- tapOn: {_maestro_locator_yaml(selector)}")
                except ValueError as exc:
                    if not allow_manual:
                        raise
                    lines.append(f"# [人工核对] {exc}")
        elif keyword == "input":
            strategy = str(args.get("locatorStrategy") or "语义定位")
            text = str(args.get("text") or "")
            if strategy == "坐标":
                x, y = _coords(args.get("value"))
                lines.append(f"- tapOn: {{ point: {json.dumps(f'{x},{y}')} }}")
            else:
                try:
                    selector = _maestro_selector(str(args.get("value") or ""))
                    lines.append(f"- tapOn: {_maestro_locator_yaml(selector)}")
                except ValueError as exc:
                    if not allow_manual:
                        raise
                    lines.append(f"# [人工核对] {exc}")
            lines.append(f"- inputText: {json.dumps(text, ensure_ascii=False)}")
        elif keyword == "swipe":
            x1, y1 = _coords(args.get("from"))
            x2, y2 = _coords(args.get("to"))
            lines.append(f"- swipe: {{ start: {json.dumps(f'{x1},{y1}')}, end: {json.dumps(f'{x2},{y2}')}, duration: 600 }}")
        elif keyword == "wait":
            try:
                timeout = max(1, min(int(float(args.get("ms") or 1000)), 60000))
            except ValueError:
                timeout = 1000
            lines.append(f"- waitForAnimationToEnd: {{ timeout: {timeout} }}")
        elif keyword == "assert":
            expected = str(args.get("expected") or "")
            if expected.startswith("id="):
                selector = {"id": expected[3:]}
            else:
                selector = {"text": _maestro_text(expected)}
            lines.append(f"- assertVisible: {_maestro_locator_yaml(selector)}")
        elif keyword == "assert_not_visible":
            expected = str(args.get("expected") or "")
            selector = {"text": _maestro_text(expected)}
            lines.append(f"- assertNotVisible: {_maestro_locator_yaml(selector)}")
        elif keyword == "screenshot":
            filename = re.sub(r"[^A-Za-z0-9_.-]", "_", str(args.get("filename") or "step.png"))
            lines.append(f"- takeScreenshot: {json.dumps(filename, ensure_ascii=False)}")
        elif keyword == "image" and allow_manual:
            lines.append(f"# [人工核对] Maestro 不支持图像模板：{args.get('template') or ''}")
        elif keyword == "shell":
            # 平台侧执行：无论 Maestro 还是 Appium，shell 步骤都由后端走 adb（Root 模式下 su -c）执行，
            # 不写进 Maestro flow（Maestro 没有 shell 能力），这里只留注释说明。
            lines.append(f"# [root shell] {str(args.get('command') or '').replace(chr(10), ' ')}")
        elif keyword == "design_check" and allow_manual:
            note = str(args.get("note") or "请补全步骤")
            lines.append(f"# [人工核对] {note}")
        else:
            # 报错要能定位：把原始 keyword、args 与可用列表都带上。
            # 旧文案只说「design_check 需人工补全」，用户看不出是字段名写错
            # 还是关键字不支持，只能去读编译器源码。
            original = str(step.get("originalKeyword") or "").strip()
            wrong_field = str(step.get("wrongField") or "").strip()
            if not original and wrong_field:
                original = f"（字段名应为 keyword，你用的是 {wrong_field}）"
            hint = f"原始 keyword={original!r}，" if original else ""
            raise ValueError(
                f"第 {index} 步「{raw}」无法编译为 Maestro：{hint}"
                f"降级后 keyword={keyword!r} 需人工补全；"
                f"可用：{', '.join(sorted(ALLOWED))}；"
                f"字段名是 keyword（不是 action），args 示例见 GET /api/v1/app/cases/ir-schema"
            )
    return "\n".join(lines) + "\n"


def apply_vars(steps: list[dict[str, Any]], values: dict[str, Any] | None) -> list[dict[str, Any]]:
    """把 IR 步骤 args 里的 {{变量}} 替换成数据集值（数据驱动/参数化）。

    {{TEST_VALUE}} 是「未填真实输入」的占位符，不参与替换（运行时会被拦截判失败）。
    """
    if not values:
        return steps
    out: list[dict[str, Any]] = []
    for step in steps or []:
        args = dict(step.get("args") or {})
        for key, value in list(args.items()):
            if not isinstance(value, str) or "{{" not in value:
                continue
            text = value
            for name, val in values.items():
                if str(name) == "TEST_VALUE":
                    continue
                text = text.replace("{{" + str(name) + "}}", str(val))
            args[key] = text
        cloned = dict(step)
        cloned["args"] = args
        out.append(cloned)
    return out


def compile_case(
    case: dict[str, Any],
    raw_steps: list[Any] | None = None,
    framework: str = "Appium",
    allow_manual: bool = False,
) -> dict[str, Any]:
    """按目标框架编译脚本；高危时通过 ValueError 阻断落库。

    默认目标已从 Maestro 切到 Appium（2026-12-16）：真机执行走 Appium 是主通道，
    Maestro 仍作为可选目标保留（framework="Maestro"）。
    """
    steps, warnings = normalize_steps(raw_steps if raw_steps is not None else (case.get("irSteps") or case.get("steps") or []))
    target = str(framework or "Appium").strip()
    if target == "Maestro":
        script = render_maestro(case, steps, allow_manual=allow_manual)
        filename = str(case.get("title") or "app_flow.yaml")
        scan_name = filename if filename.endswith(".yaml") else filename + ".yaml"
    elif target == "Appium":
        script = render_script(case, steps)
        scan_name = str(case.get("title") or "app_case.py")
        try:
            ast.parse(script)
        except SyntaxError as exc:  # 理论上不应发生，兜底防止坏脚本入库
            raise ValueError(f"生成脚本语法错误：{exc}") from exc
    else:
        raise ValueError(f"不支持的 App 执行目标：{target}")
    report = artifact_scan.assert_safe(scan_name, script)
    if report["verdict"] == "warned":
        warnings.append("脚本安全扫描有中危提示，保存为正式资产前请复核")
    return {
        "title": str(case.get("title") or "App 自动化用例"),
        "framework": target,
        "script": script,
        "scan": report,
        "warnings": warnings,
        "steps": steps,
    }
