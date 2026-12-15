"""真机操作录制转 App IR（POST /app/cases/from-adb-trace）测试。

设计约束：
- 只做确定性转换，不调 LLM
- 定位优先 resource-id / text，其次坐标
- 缺信息的步骤转 design_check 并说明缺什么
- 默认不落库；落库默认仍是草稿，confirm=true 且无待补全才标已确认
- 没显式 launch 时自动补一条（否则 Maestro 停在桌面）
"""
from __future__ import annotations

import pytest

from app.routers.app_runner import AdbTraceStep, _trace_step_to_ir


def ir(action: str, **kw) -> dict:
    return _trace_step_to_ir(AdbTraceStep(action=action, **kw), 1)


def test_tap_with_text_uses_semantic_locator():
    """有文本就用 text= 语义定位，不退坐标（换分辨率不失效）。"""
    step = ir("tap", text="语料", x=480, y=2650)
    assert step["keyword"] == "click"
    assert step["args"]["value"] == "text=语料"
    assert step["args"]["locatorStrategy"] == "语义定位"
    assert step["confidence"] == "high"


def test_tap_prefers_resource_id_over_text():
    """resource-id 比文本更稳，优先用它。"""
    step = ir("click", resourceId="com.dejavocab.app:id/tab_corpus", text="语料")
    assert step["args"]["value"] == "id=com.dejavocab.app:id/tab_corpus"
    assert step["confidence"] == "high"


def test_tap_falls_back_to_coordinates():
    """只有坐标时用坐标，但置信度降为 medium 并标注临时手段。"""
    step = ir("tap", x=540, y=2280)
    assert step["args"]["value"] == "540,2280"
    assert step["args"]["locatorStrategy"] == "坐标"
    assert step["confidence"] == "medium"


def test_tap_without_any_locator_becomes_design_check():
    """什么定位信息都没有时不能瞎猜，转人工并说明缺什么。"""
    step = ir("tap")
    assert step["keyword"] == "design_check"
    assert "定位" in step["args"]["note"]


def test_content_desc_used_when_text_empty():
    """底部 tab 的真实文案常在 content-desc 里。"""
    step = ir("tap", contentDesc="语料")
    assert step["args"]["value"] == "text=语料"


def test_input_builds_value_and_text():
    step = ir("inputText", text="用户名", inputText="zhangwei")
    assert step["keyword"] == "input"
    assert step["args"]["value"] == "text=用户名"
    assert step["args"]["text"] == "zhangwei"


def test_input_without_text_uses_placeholder():
    """没给输入内容时用占位符，提醒用户替换。"""
    step = ir("input", text="密码")
    assert step["args"]["text"] == "{{TEST_VALUE}}"


def test_swipe_needs_all_coordinates():
    step = ir("swipe", x=540, y=1800, toX=540, toY=600)
    assert step["keyword"] == "swipe"
    assert step["args"]["from"] == "540,1800"
    assert step["args"]["to"] == "540,600"

    missing = ir("swipe", x=540, y=1800)
    assert missing["keyword"] == "design_check"
    assert "坐标" in missing["args"]["note"]


def test_assert_uses_expected_then_text():
    assert ir("assert", expected="语料|Corpus")["args"]["expected"] == "语料|Corpus"
    assert ir("assert", text="Deja")["args"]["expected"] == "Deja"
    assert ir("assert")["keyword"] == "design_check"


def test_screenshot_gets_default_filename():
    step = ir("screenshot")
    assert step["keyword"] == "screenshot"
    assert step["args"]["filename"]


def test_launch_carries_package():
    step = ir("launchApp", package="com.dejavocab.app")
    assert step["keyword"] == "launch"
    assert step["args"]["package"] == "com.dejavocab.app"


def test_unknown_action_becomes_design_check():
    step = ir("longpress")
    assert step["keyword"] == "design_check"
    assert "longpress" in step["args"]["note"]


def test_all_actions_normalized():
    """录制脚本的常见写法都要能映射。"""
    cases = {
        "click": "click", "clickOn": "click", "press": "click",
        "inputText": "input", "type": "input", "setText": "input",
        "scroll": "swipe", "drag": "swipe",
        "start": "launch", "launchApp": "launch",
        "verify": "assert", "check": "assert", "assertVisible": "assert",
        "shot": "screenshot", "takeScreenshot": "screenshot",
        "sleep": "wait", "delay": "wait",
    }
    for action, expected in cases.items():
        step = ir(action, text="x", x=1, y=2, toX=3, toY=4, package="p")
        assert step["keyword"] == expected, f"{action} -> {step['keyword']}"
