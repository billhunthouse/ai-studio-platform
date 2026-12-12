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
    "image", "assert", "screenshot", "design_check",
}

NODE_TO_KEYWORD = {
    "启动 App": "launch", "点击": "click", "输入": "input", "滑动": "swipe",
    "等待": "wait", "图像识别": "image", "断言": "assert", "截图": "screenshot",
    "人工核对": "design_check",
}

DEFAULT_ARGS: dict[str, dict[str, str]] = {
    "launch": {"package": "com.demo.member", "wait": "1500"},
    "click": {"value": "id=目标元素", "locatorStrategy": "语义定位"},
    "input": {"value": "id=输入框", "text": "{{TEST_VALUE}}", "locatorStrategy": "语义定位"},
    "swipe": {"from": "540,1900", "to": "540,600"},
    "wait": {"ms": "1000"},
    "image": {"template": "target.png", "threshold": "0.9"},
    "assert": {"expected": "页面显示预期结果", "layer": "UI"},
    "screenshot": {"filename": "step.png"},
    "design_check": {"note": "请人工补全步骤"},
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
    """兼容 App IR 与画布 FlowNode 两种输入，统一成白名单 IR。"""
    steps: list[dict[str, Any]] = []
    warnings: list[str] = []
    for i, raw in enumerate(raw_steps or [], 1):
        if not isinstance(raw, dict):
            continue
        keyword = str(raw.get("keyword") or "").strip()
        if keyword not in ALLOWED:
            node_type = str(raw.get("type") or "").strip()
            keyword = NODE_TO_KEYWORD.get(node_type, "")
        if keyword not in ALLOWED:
            warnings.append(f"第 {i} 步「{raw.get('label') or raw.get('raw') or ''}」无法映射，已转为人工核对")
            keyword = "design_check"
        source = raw.get("args") or raw.get("params") or _parse_config(str(raw.get("config") or ""))
        args = {str(k): str(v) for k, v in (source or {}).items()}
        merged = {**DEFAULT_ARGS[keyword], **args}
        confidence = raw.get("confidence")
        if confidence not in ("high", "medium", "low"):
            confidence = "medium"
        note = str(raw.get("note") or "")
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
        })
    return steps, warnings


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


def render_script(case: dict[str, Any], steps: list[dict[str, Any]]) -> str:
    """渲染可读且语法合法的 Appium Python 脚本草稿。"""
    case_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(case.get("id") or case.get("caseId") or "app_case"))
    title = str(case.get("title") or "App 自动化用例").replace("\n", " ").replace("'''", "'")
    lines = [
        "from pathlib import Path",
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
        lines.append(f"    # {index}. {raw}")
        if keyword == "launch":
            lines.append(f"    driver.activate_app({str(args.get('package') or '')!r})")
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
            else:
                by, value = _locator(str(args.get("value") or ""))
                lines.append(f"    driver.find_element({by}, {value!r}).click()")
        elif keyword == "input":
            strategy = str(args.get("locatorStrategy") or "语义定位")
            text = str(args.get("text") or "{{TEST_VALUE}}")
            if strategy == "图像识别" or strategy == "坐标":
                lines.append(f"    # 图像/坐标兜底输入，需人工确认目标输入框：{args.get('value')} → {text}")
            else:
                by, value = _locator(str(args.get("value") or ""))
                lines.append(f"    driver.find_element({by}, {value!r}).send_keys({text!r})")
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
            lines.append(f"    assert {expected!r} in driver.page_source, {('断言失败（' + layer + '）')!r}")
        elif keyword == "screenshot":
            filename = re.sub(r"[^A-Za-z0-9_.-]", "_", str(args.get("filename") or "step.png"))
            lines.append(f"    driver.save_screenshot(str(ARTIFACT_DIR / {filename!r}))")
        else:
            lines.append(f"    # [人工核对] {str(args.get('note') or '请补全步骤')}")
        lines.append(f"    driver.save_screenshot(str(ARTIFACT_DIR / 'step_{index:02d}.png'))")
        lines.append(f"    (ARTIFACT_DIR / 'step_{index:02d}_hierarchy.xml').write_text(driver.page_source, encoding='utf-8')")
    return "\n".join(lines) + "\n"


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
        elif keyword == "screenshot":
            filename = re.sub(r"[^A-Za-z0-9_.-]", "_", str(args.get("filename") or "step.png"))
            lines.append(f"- takeScreenshot: {json.dumps(filename, ensure_ascii=False)}")
        elif keyword == "image" and allow_manual:
            lines.append(f"# [人工核对] Maestro 不支持图像模板：{args.get('template') or ''}")
        elif keyword == "design_check" and allow_manual:
            lines.append(f"# [人工核对] {str(args.get('note') or '请补全步骤')}")
        else:
            raise ValueError(f"第 {index} 步「{raw}」无法编译为 Maestro：{keyword} 需人工补全或更换执行目标")
    return "\n".join(lines) + "\n"


def compile_case(
    case: dict[str, Any],
    raw_steps: list[Any] | None = None,
    framework: str = "Maestro",
    allow_manual: bool = False,
) -> dict[str, Any]:
    """按目标框架编译脚本；高危时通过 ValueError 阻断落库。"""
    steps, warnings = normalize_steps(raw_steps if raw_steps is not None else (case.get("irSteps") or case.get("steps") or []))
    target = str(framework or "Maestro").strip()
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
