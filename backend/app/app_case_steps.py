"""从 App 工程手测清单生成可执行的 App 用例步骤。

背景：早期 gen_platform_drafts 用固定模板「进入X / 执行核心操作 / 校验页面状态」，
这些抽象步骤无法编译为 Appium/Maestro 操作，只能落到 design_check 让人工补。
本模块改从真实手测清单（docs/manual-test.md 的「步骤 | 预期」表）提取操作序列，
翻译成白名单 App IR（launch / click / input / wait / assert），从源头消除占位步骤。

原则：
- 只用扫描得到的证据（手测原文、app 包名），不臆造资源 id；
- 定位统一用 text=（Maestro/Appium 均支持按可见文案定位），无文案的用通用动作词；
- 无法翻译的步骤保留 design_check 并写明原因，不伪装成已就绪。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# 「点「导入词书」」「点击 保存」「单击登录」→ click + 文案
_CLICK_RE = re.compile(r"^(?:点击|单击|点|轻触|长按|press|tap)\s*(.*)$", re.I)
_INPUT_RE = re.compile(r"^(?:输入|填写|填入|fill|type)\s*(.*)$", re.I)
_WAIT_RE = re.compile(r"^(?:等待|wait)\s*(?:约\s*)?(\d+)?\s*(毫秒|ms|秒|s)?\s*(?:左右)?$", re.I)
_ASSERT_RE = re.compile(r"^(?:断言|验证|检查|确认|assert|显示|出现)\s*(.*)$", re.I)
_LAUNCH_RE = re.compile(r"^(?:启动|打开|launch)\s*(?:App|应用)?\s*(.*)$", re.I)
_BRACKET_RE = re.compile(r"[「『\"'（(]([^」』\"'）)]+)[」』\"'）)]")
_NAV_SPLIT_RE = re.compile(r"\s*(?:→|->|›|>|，)\s*")

# 导航容器文案：本身不是按钮，展开为点击即可，避免定位到不存在的元素
_CONTAINER_WORDS = {"资料库", "设置", "我的", "首页", "今日", "计划", "导入中心"}


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip(" ：:，,。;；|")


def _text_of(segment: str) -> str:
    """从一段操作描述里提取可点击的文案。引号内优先，否则去动作词后的整段。"""
    seg = _clean(segment)
    inner = _BRACKET_RE.findall(seg)
    if inner:
        return _clean(inner[-1])
    return seg


def _locator_value(text: str) -> str:
    return f"text={text}" if text else "text=目标元素"


def translate_step(raw: str, index: int) -> dict[str, Any]:
    """单条手测步骤（中文）→ App IR；翻译不了返回 design_check。"""
    text = _clean(raw)
    base = {"raw": text, "index": index}

    m = _LAUNCH_RE.match(text)
    if m:
        rest = _clean(m.group(1))
        # 标准 Android 包名 com.xxx.yyy；Flutter pubspec name 是单段（learningbackapp），也接受
        pkg = re.search(r"[a-z][a-zA-Z0-9_]*(\.[a-zA-Z0-9_]+)+", rest, re.I)
        package = pkg.group(0) if pkg else (rest.split()[0] if rest and re.fullmatch(r"[a-zA-Z][\w]*", rest.split()[0]) else "")
        return {**base, "keyword": "launch",
                "args": {"package": package, "wait": "1500"},
                "confidence": "high" if package else "low",
                "note": "" if package else "未指明 App 包名"}

    if text.startswith(("等待", "wait")):
        m = _WAIT_RE.match(text)
        digits = (m.group(1) if m and m.group(1) else "2") if not m or not m.group(1) else m.group(1)
        unit = (m.group(2) or "") if m else ""
        ms = str(int(digits) * 1000) if "秒" in unit or ("秒" in text and "毫秒" not in text) else digits
        if not m:
            ms = "2000"  # 「等待导入」无明确时长：给默认等待并标注，不伪装精确值
        return {**base, "keyword": "wait", "args": {"ms": ms}, "confidence": "high",
                "note": "" if m else "原文未给时长，默认 2 秒"}

    m = _INPUT_RE.match(text)
    if m:
        rest = _clean(m.group(1))
        parts = rest.split()
        target = _text_of(parts[0]) if parts else ""
        value = " ".join(parts[1:]) if len(parts) > 1 else "{{TEST_VALUE}}"
        return {**base, "keyword": "input",
                "args": {"value": _locator_value(target), "text": value, "locatorStrategy": "语义定位"},
                "confidence": "medium", "note": "输入内容需在运行时按实际测试数据替换"}

    m = _CLICK_RE.match(text)
    if m:
        target = _text_of(m.group(1))
        return {**base, "keyword": "click",
                "args": {"value": _locator_value(target), "locatorStrategy": "语义定位"},
                "confidence": "high" if target else "medium",
                "note": "" if target else "原始步骤未指明点击目标"}

    m = _ASSERT_RE.match(text)
    if m:
        expected = _text_of(m.group(1))
        return {**base, "keyword": "assert",
                "args": {"expected": expected or "页面显示预期结果", "layer": "UI"},
                "confidence": "medium", "note": ""}

    return {**base, "keyword": "design_check",
            "args": {"note": "手测原文无法翻译为 App 操作"},
            "confidence": "low", "note": f"未能翻译：{text}"}


def translate_nav_segment(segment: str, index: int) -> dict[str, Any]:
    """导航链中的一段（多为纯 UI 文案，如「资料库」「右下角 +」）→ 点击。"""
    text = _clean(segment)
    if not text:
        return translate_step(text, index)
    # 段内本身带动作词就走通用翻译
    if _CLICK_RE.match(text) or _INPUT_RE.match(text) or _WAIT_RE.match(text) or _ASSERT_RE.match(text):
        return translate_step(text, index)
    target = _text_of(text)
    fragile = len(target) <= 2
    return {
        "raw": text, "index": index, "keyword": "click",
        "args": {"value": _locator_value(target), "locatorStrategy": "语义定位"},
        "confidence": "low" if fragile else "medium",
        "note": "导航链文案段过短，真机定位可能不准，建议改坐标或图像" if fragile else "导航链文案段，按可见文本点击",
    }


def manual_steps_to_ir(steps: list[str], expected: str = "", package: str = "") -> list[dict[str, Any]]:
    """手测「步骤」列（可能含 A → B → C 导航链）→ 平铺的可执行 IR。"""
    ir: list[dict[str, Any]] = []
    for raw in steps or []:
        text = _clean(raw)
        if not text:
            continue
        # 导航链「资料库 → 右下角 + → 导入词书」逐段生成点击
        if _NAV_SPLIT_RE.search(text):
            for seg in _NAV_SPLIT_RE.split(text):
                seg = _clean(seg)
                if seg:
                    ir.append(translate_nav_segment(seg, len(ir) + 1))
        else:
            ir.append(translate_step(text, len(ir) + 1))
    if expected and not any(s["keyword"] == "assert" for s in ir):
        ir.append(translate_step(f"显示 {expected}", len(ir) + 1))
    if package:
        launch_steps = [s for s in ir if s["keyword"] == "launch"]
        if launch_steps:
            # 手测原文里的名字（如 pubspec name）不是可启动包名，用设备实包的 applicationId 覆盖
            for s in launch_steps:
                s["args"]["package"] = package
            # 原文若有多个 launch，只保留第一个，避免重复启动
            for s in launch_steps[1:]:
                s["keyword"] = "wait"
                s["args"] = {"ms": "500"}
        else:
            launch = translate_step(f"启动 App {package}", len(ir) + 1)
            ir.insert(0, launch)
    for index, step in enumerate(ir, 1):
        step["index"] = index
    return ir


def _expected_by_step(repo_path: str) -> dict[str, str]:
    """从 manual-test.md 的「步骤 | 预期」表补出每一步的预期（scanner 只取了步骤列）。"""
    path = Path(repo_path) / "docs" / "manual-test.md"
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [_clean(c) for c in line.strip("|").split("|")]
        if len(cells) < 2 or cells[0] in ("步骤", "场景") or set(cells[0]) <= {"-", ":"}:
            continue
        if cells[0] and cells[1]:
            out.setdefault(cells[0], cells[1])
    return out


def find_module_features(repo_path: str, module_title: str) -> list[dict[str, str]]:
    """从工程扫描结果里找与需求标题匹配的手测功能点 [{step, expected}]。"""
    from .app_scanner import scan

    try:
        result = scan(repo_path)
    except Exception:  # noqa: BLE001 —— 扫描失败退化为无素材，由调用方用原有模板
        return []
    if not module_title:
        return []
    wanted = module_title.strip()
    expected_map = _expected_by_step(repo_path)

    best: list[dict[str, str]] = []
    best_score = -1
    for system in result.get("systems") or []:
        for module in system.get("modules") or []:
            title = str(module.get("title") or "")
            score = 0
            if wanted == title:
                score = 3
            elif wanted in title or title in wanted:
                score = 2
            elif module.get("key") and module["key"].lower() in wanted.lower():
                score = 1
            else:
                continue
            features = []
            for feature in module.get("features") or []:
                step = _clean(feature.get("title") or "")
                if not step:
                    continue
                features.append({"step": step, "expected": expected_map.get(step, "")})
            if not features:
                continue
            # 同分时优先手测项更多、且步骤更像真实操作的模块（含「→」导航链）
            richness = len(features) + sum(1 for f in features if "→" in f["step"]) * 2
            rank = score * 100 + richness
            if rank > best_score:
                best, best_score = features, rank
    return best


def build_app_case_features(repo_path: str, module_title: str, limit: int = 6) -> dict[str, Any]:
    """生成一组 App 用例 {features:[{title, steps(IR), expected, evidence}]}。"""
    features = find_module_features(repo_path, module_title)
    if not features:
        return {"features": [], "evidence": ""}
    out = []
    for feature in features[: max(1, limit)]:
        ir = manual_steps_to_ir([feature["step"]], feature.get("expected") or "")
        executable = [s for s in ir if s["keyword"] != "design_check"]
        # 至少要有一步真实操作，避免用全 design_check 冒充可执行
        if not executable:
            continue
        out.append({
            "title": feature["step"],
            "steps": ir,
            "expected": feature.get("expected") or "",
            "evidence": "docs/manual-test.md 手测步骤",
        })
    return {"features": out, "evidence": "docs/manual-test.md"}
