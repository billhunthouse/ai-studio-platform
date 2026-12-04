"""阶段 A：功能用例 → App IR → Appium 草稿 的验收测试。"""
from __future__ import annotations

import ast

from app import app_nl_ir


def test_compile_step_locator_priority() -> None:
    click = app_nl_ir.compile_step("点击 登录按钮")
    assert click["keyword"] == "click"
    assert click["args"]["locatorStrategy"] == "语义定位"
    # 手测文案即界面可见文本，用 text= 语义定位；臆造 id= 会在真机定位失败
    assert click["args"]["value"].startswith("text=")

    coord = app_nl_ir.compile_step("点击 坐标 540,960")
    assert coord["args"]["locatorStrategy"] == "坐标"
    assert coord["confidence"] == "medium"

    image = app_nl_ir.compile_step("点击 图标 template=mine.png")
    assert image["keyword"] == "click"
    assert image["args"]["locatorStrategy"] == "图像识别"

    unknown = app_nl_ir.compile_step("梳理会员权益映射")
    assert unknown["keyword"] == "design_check"
    assert unknown["confidence"] == "low"


def test_compile_case_appends_expected_assert() -> None:
    case = app_nl_ir.compile_case(
        "登录冒烟",
        ["打开 App com.demo.member", "输入 手机号 13800000000"],
        case_id="TC-1",
        expected="首页可见",
    )
    assert [s["keyword"] for s in case["steps"]] == ["launch", "input", "assert"]
    assert case["steps"][0]["args"]["package"] == "com.demo.member"
    assert case["steps"][-1]["args"]["expected"] == "首页可见"


def test_appium_draft_is_parseable_and_keeps_evidence() -> None:
    case = app_nl_ir.compile_case(
        "会员中心巡检",
        ["启动 App com.demo.member", "点击 我的", "截图"],
        case_id="AR-DRAFT-1",
    )
    script = app_nl_ir.to_appium_script(case)
    ast.parse(script)
    # 语义定位生成的草稿必须是可执行的真实驱动代码（text= → XPATH）
    assert "AppiumBy.XPATH" in script
    assert script.count("driver.save_screenshot") >= 3
    assert "step_02_hierarchy.xml" in script
