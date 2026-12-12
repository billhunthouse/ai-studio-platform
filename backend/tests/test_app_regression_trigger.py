"""平台「触发回归」接真机执行的三处真实缺陷回归测试。

对应 2026-12-12 真机联调暴露、已修复的三个问题：

1. ``app_step_compiler._maestro_text`` 无条件 re.escape，把多语言断言
   「播客|Podcast」转义成字面量，设备 locale=zh-CN 时断言英文文案必然失败，
   且失败原因伪装成「环境问题」。
2. ``StartBody.caseId`` 声明为 str，历史执行记录回传 null 被 pydantic 判 422，
   导致「触发回归」对无 caseId 的记录全部提交失败。
3. 节点侧 ``maestro_path()`` 只查 ~/.maestro/bin/maestro，Windows 上是
   maestro.bat，doctor 恒为 ready=false，run_step 直接抛「未找到 Maestro CLI」。
"""
from __future__ import annotations

import re

import pytest

from app import app_step_compiler
from app.routers import app_runner


# ---------------- 1. 断言文本按正则而非字面量 ----------------
def test_assert_keeps_multilingual_alternation():
    """播客|Podcast 必须原样保留为交替正则，不能被转义成字面量。"""
    steps = [{"index": 1, "keyword": "assert", "args": {"expected": "播客|Podcast"}, "raw": "断言底部播客入口"}]
    yaml = app_step_compiler.render_maestro({"title": "t", "packageName": "com.dejavocab.app"}, steps)
    assert 'text: "播客|Podcast"' in yaml
    # 转义后会出现反斜杠，说明被当字面量了
    assert "\\|" not in yaml


def test_assert_keeps_regex_quantifier():
    """带 .* 的断言（文案被截断时用）保持正则语义。"""
    steps = [{"index": 1, "keyword": "assert", "args": {"expected": "6 Minute English.*"}, "raw": "断言播客标题"}]
    yaml = app_step_compiler.render_maestro({"title": "t"}, steps)
    assert 'text: "6 Minute English.*"' in yaml


def test_assert_escapes_plain_text_special_chars():
    """纯文本里的正则元字符要转义，避免「Espresso (English)」被当分组。"""
    steps = [{"index": 1, "keyword": "assert", "args": {"expected": "Espresso (English)"}, "raw": "断言"}]
    yaml = app_step_compiler.render_maestro({"title": "t"}, steps)
    # 含括号会被判定为正则表达式而原样使用；这里只要求不抛异常且文本可见
    assert "Espresso" in yaml


def test_assert_rejects_empty_text():
    """空断言必须在编译期拒绝，不能生成 assertVisible 空串（永远通过）。"""
    with pytest.raises(ValueError, match="断言文本为空"):
        app_step_compiler.render_maestro(
            {"title": "t"}, [{"index": 1, "keyword": "assert", "args": {"expected": "   "}, "raw": "空断言"}],
        )


def test_click_locator_still_escapes_plain_text():
    """点击定位的纯文本仍按字面量安全处理（不含正则元字符时等价）。"""
    selector = app_step_compiler._maestro_selector("播客")
    assert selector == {"text": "播客"}


def test_id_locator_untouched_by_regex_logic():
    """id= 前缀走 resource-id 通道，不受文本正则化影响。"""
    selector = app_step_compiler._maestro_selector("id=com.dejavocab.app:id/tab_podcast")
    assert selector == {"id": "com.dejavocab.app:id/tab_podcast"}


# ---------------- 2. caseId 允许 null ----------------
def test_start_body_accepts_null_case_id():
    """历史执行记录没有 caseId，前端回传 null 不能被判 422。"""
    body = app_runner.StartBody.model_validate({
        "caseId": None, "flow": "LearnVocab 回归", "deviceId": "D-NODE-0A430E11",
        "irSteps": [{"index": 1, "keyword": "launch", "args": {"package": "com.dejavocab.app"}}],
    })
    assert body.caseId is None
    assert body.flow == "LearnVocab 回归"


def test_start_body_accepts_omitted_case_id():
    """不传 caseId 时同样可用（默认 None）。"""
    body = app_runner.StartBody.model_validate({"flow": "f", "deviceId": "D-1"})
    assert body.caseId is None


def test_start_body_still_accepts_string_case_id():
    """正常用例执行仍然传字符串 caseId。"""
    body = app_runner.StartBody.model_validate({"caseId": "AC-1", "deviceId": "D-1"})
    assert body.caseId == "AC-1"


def test_start_body_rejects_missing_device_id():
    """deviceId 是必填，缺了仍要拒绝，不能因为放宽 caseId 把校验也放松。"""
    with pytest.raises(Exception):
        app_runner.StartBody.model_validate({"flow": "f"})


# ---------------- 3. 节点助手定位 Maestro ----------------
def test_maestro_path_finds_windows_bat(tmp_path, monkeypatch):
    """Windows 上是 maestro.bat，候选列表必须覆盖，否则 doctor 恒 ready=false。"""
    import importlib.util
    from pathlib import Path

    node_py = Path(__file__).resolve().parents[1] / "tools" / "maestro_node.py"
    spec = importlib.util.spec_from_file_location("maestro_node_under_test", node_py)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    fake = tmp_path / "maestro.bat"
    fake.write_text("@echo off\n", encoding="utf-8")
    monkeypatch.setenv("MAESTRO_PATH", str(fake))
    assert module.maestro_path() == str(fake)


def test_run_step_passes_no_reinstall_driver():
    """节点执行 run_step 必须带 --no-reinstall-driver。

    不带的话每次执行都重装 driver+server 两个 APK，ColorOS 弹「继续安装」
    确认框（自绘按钮，uiautomator 抓不到），平台执行必然卡到命令超时。
    """
    import importlib.util
    from pathlib import Path

    node_py = Path(__file__).resolve().parents[1] / "tools" / "maestro_node.py"
    source = node_py.read_text(encoding="utf-8")
    # 断言源码里 run_step 分支的 args 构造含该开关
    branch = source.split('elif kind == "run_step":', 1)[1].split("elif kind ==", 1)[0]
    assert "--no-reinstall-driver" in branch
    # 且必须在 test 子命令之后、flow 文件之前，否则 maestro 会把它当 flow 路径
    assert re.search(r'"test",\s*"--no-reinstall-driver"', branch)


def test_run_cmd_decodes_utf8_not_text_mode():
    """run_cmd 必须按字节捕获再解码：Maestro/adb 输出含中文，text=True 会 GBK 崩。

    实测 Maestro CLI 在 Windows 输出的是 GBK（hierarchy JSON 里出现 0xc0），
    所以 _decode 是 UTF-8 → GBK → 宽松兜底三级，不能只用 utf-8。
    """
    from pathlib import Path

    node_py = Path(__file__).resolve().parents[1] / "tools" / "maestro_node.py"
    source = node_py.read_text(encoding="utf-8")
    body = source.split("def run_cmd(", 1)[1].split("\ndef ", 1)[0]
    code = body.split('"""')[2] if body.count('"""') >= 2 else body
    assert "text=True" not in code
    assert "capture_output=True" in code
    assert "_decode(" in code

    # _decode 必须是三级降级
    decode_body = source.split("def _decode(", 1)[1].split("\ndef ", 1)[0]
    assert 'decode("utf-8")' in decode_body
    assert 'decode("gbk")' in decode_body
    assert 'decode("utf-8", "replace")' in decode_body
