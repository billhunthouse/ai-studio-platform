"""App 用例从手测清单生成可执行步骤的回归测试。"""
from __future__ import annotations

from pathlib import Path

import pytest

from app import app_case_steps, app_executor, app_nl_ir

# 环境依赖夹具：真实仓库不存在时明确 skip，而不是误报为功能失败（2026-12-05 评审整改 Q-29）
REAL_REPO = "data/repos/P-learningback/learningback"


def test_nav_chain_to_click_steps():
    ir = app_case_steps.manual_steps_to_ir(["资料库 → 右下角 + → 导入词书"], expected="显示词书列表")
    assert [s["keyword"] for s in ir] == ["click", "click", "click", "assert"]
    assert ir[0]["args"]["value"] == "text=资料库"
    assert ir[2]["args"]["value"] == "text=导入词书"
    assert ir[-1]["args"]["expected"] == "显示词书列表"
    assert all(s["index"] == i + 1 for i, s in enumerate(ir))


def test_click_with_quote_and_wait():
    ir = app_case_steps.manual_steps_to_ir(["点「导入词书」", "等待 2 秒"])
    assert ir[0]["keyword"] == "click"
    assert ir[0]["args"]["value"] == "text=导入词书"
    assert ir[1]["keyword"] == "wait"
    assert ir[1]["args"]["ms"] == "2000"


def test_injects_package_launch():
    ir = app_case_steps.manual_steps_to_ir(["点「导入词书」"], package="learningbackapp")
    assert ir[0]["keyword"] == "launch"
    assert ir[0]["args"]["package"] == "learningbackapp"


def test_untranslatable_keeps_design_check():
    ir = app_case_steps.manual_steps_to_ir(["某种无法理解的操作"])
    assert ir[0]["keyword"] == "design_check"
    assert "未能翻译" in ir[0]["note"]


def test_build_features_from_real_repo():
    if not Path(REAL_REPO).is_dir():
        pytest.skip(f"环境依赖测试：缺少真实仓库夹具 {REAL_REPO}（需克隆 learningback 到 backend/data/repos）")
    built = app_case_steps.build_app_case_features(REAL_REPO, "词书", limit=6)
    assert built["features"], "真实工程应能提取手测步骤"
    for feature in built["features"]:
        exec_steps = [s for s in feature["steps"] if s["keyword"] != "design_check"]
        assert exec_steps, f"{feature['title']} 应至少有一可执行步骤"
        for step in exec_steps:
            assert step["keyword"] in app_nl_ir.ALLOWED


def test_rule_compiler_supports_short_click_and_text_locator():
    step = app_nl_ir.compile_step("点「导入词书」")
    assert step["keyword"] == "click"
    assert step["args"]["value"] == "text=导入词书"
    assert step["confidence"] == "high"


def test_fuzzy_label_maps_manual_wording_to_ui_text():
    labels = ["今日", "我的", "统计", "计划", "资料", "导入内容", "开始今天的学习"]
    assert app_executor._fuzzy_label("导入中心", labels) == "导入内容"
    assert app_executor._fuzzy_label("资料库", labels) == "资料"
    assert app_executor._fuzzy_label("不存在的东西", labels) == ""


def test_text_locator_scrolls_to_offscreen_element():
    """手测链省略滚动时，屏幕外按钮应在滚动后命中（如词书页底部的「选择 JSON 文件」）。"""
    class Driver:
        def __init__(self):
            self.swipes = 0
            self.page_source = "<hierarchy/>"

        def get_window_size(self):
            return {"width": 1080, "height": 1920}

        def swipe(self, *_args):
            self.swipes += 1

        def find_element(self, *_args):
            raise RuntimeError("no such element")

        def find_elements(self, *_args):
            return ["hit"] if self.swipes >= 2 else []

    driver = Driver()
    assert app_executor._find_element(driver, "text=选择 JSON 文件") == "hit"
    assert driver.swipes == 2


def test_text_locator_gives_up_after_bounded_scroll():
    class Driver:
        def __init__(self):
            self.swipes = 0
            self.page_source = "<hierarchy/>"

        def get_window_size(self):
            return {"width": 1080, "height": 1920}

        def swipe(self, *_args):
            self.swipes += 1

        def find_element(self, *_args):
            raise RuntimeError("no such element")

        def find_elements(self, *_args):
            return []

    driver = Driver()
    try:
        app_executor._find_element(driver, "text=不存在的按钮")
    except RuntimeError:
        pass
    else:
        raise AssertionError("滚动耗尽后应抛出定位失败")
    assert driver.swipes == 8
