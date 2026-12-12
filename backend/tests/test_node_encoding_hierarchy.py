"""节点助手编码与层级抓取的回归测试。

对应 2026-12-12 用户实测反馈的 2 个问题：

问题 1（阻断级）：层级抓取失败被当成成功
  旧实现把 `cat: /sdcard/ast-window.xml: No such file or directory`
  这 55 字节错误文本当层级保存，步骤状态仍是「通过」。
  实测根因：`uiautomator dump` 在 1240x2772 大页面会被 LMK 杀掉（输出 Killed）。
  修复：三级回退（uiautomator → maestro hierarchy → 抛异常）+ 只接受真层级文档。

问题 6（低）：GBK 解码没有测试保护
  Maestro CLI 在 Windows 输出 GBK，中文 App（DejaVocab 界面全是「语料」「创建」「播客」）
  一旦解码错就全变 "?"，断言静默失效。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _node_module():
    node_py = Path(__file__).resolve().parents[1] / "tools" / "maestro_node.py"
    spec = importlib.util.spec_from_file_location("maestro_node_encoding_test", node_py)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


# ---------------- 问题 6：编码 ----------------
def test_decode_gbk_chinese():
    """GBK 字节必须解出正确中文，不能变成问号。

    Maestro CLI 在 Windows 上输出 GBK；如果按 utf-8 replace 解码，
    「播客」会变成「??」，断言就永远匹配不上。
    """
    module = _node_module()
    text = "播客 语料 创建 Deja"
    raw = text.encode("gbk")
    assert module._decode(raw) == text


def test_decode_utf8_chinese():
    """UTF-8 字节同样要正确解出（Linux/macOS 环境）。"""
    module = _node_module()
    text = "历史 订阅管理 搜索"
    raw = text.encode("utf-8")
    assert module._decode(raw) == text


def test_decode_prefers_utf8_when_ambiguous():
    """纯 ASCII 两种编码一致，结果必须正确。"""
    module = _node_module()
    assert module._decode(b"Podcast 6 Minute English") == "Podcast 6 Minute English"


def test_decode_empty_and_broken():
    """空字节返回空串；两种编码都不合法时宽松兜底不抛异常。"""
    module = _node_module()
    assert module._decode(b"") == ""
    broken = b"\xff\xfe\x00\x01\x80"
    assert isinstance(module._decode(broken), str)


def test_decode_keeps_mixed_notification_text():
    """OPPO 机型层级里会混入 GBK 通知文案，不能因此丢整段中文。"""
    module = _node_module()
    # 模拟真实情况：大部分 UTF-8，个别字节非法
    raw = "播客".encode("utf-8") + b"\x80" + "语料".encode("utf-8")
    out = module._decode(raw)
    assert "播客" in out and "语料" in out


# ---------------- 问题 1：层级抓取 ----------------
def test_release_uiautomation_stops_maestro_packages(monkeypatch):
    """抓层级前必须 force-stop maestro，否则 UiAutomation 被独占。

    这是问题 1 的真正根因（2026-12-12 实测）：
    `--no-reinstall-driver` 让 dev.mobile.maestro 常驻并持有 UiAutomation，
    此时 `uiautomator dump` 抛
    `IllegalStateException: UiAutomationService ... already registered!`，
    uiautomator 进程被杀（rc=137），cat 得到 No such file。
    实测 force-stop 后 dump 立刻成功（20847 字节）。
    """
    module = _node_module()
    calls: list[list[str]] = []
    monkeypatch.setattr(module, "run_cmd", lambda args, timeout=30: calls.append(args) or None)
    module._release_uiautomation("adb", "UDID")
    joined = [" ".join(c) for c in calls]
    assert any("dev.mobile.maestro" in j and "force-stop" in j for j in joined)
    assert any("dev.mobile.maestro.test" in j and "force-stop" in j for j in joined)


def test_hierarchy_releases_before_dump(monkeypatch):
    """hierarchy 必须先释放 UiAutomation 再 dump，顺序不能反。"""
    module = _node_module()
    order: list[str] = []
    monkeypatch.setattr(module, "_release_uiautomation",
                        lambda adb, udid: order.append("release"))

    class OkDump:
        returncode = 0
        stdout = "UI hierchary dumped"
        stderr = ""

    class OkCat:
        returncode = 0
        stdout = b"<hierarchy><node text=\"x\" /></hierarchy>"
        stderr = b""

    def fake_run_cmd(args, timeout=30):
        if "dump" in args:
            order.append("dump")
        return OkDump()

    monkeypatch.setattr(module, "run_cmd", fake_run_cmd)
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: OkCat())
    monkeypatch.setattr(module, "maestro_path", lambda: "")
    module.hierarchy("adb", "UDID")
    assert order[0] == "release", f"必须先释放再 dump，实际顺序 {order}"


def test_hierarchy_tries_compressed_first(monkeypatch):
    """压缩模式优先：未压缩在节点多的页面会被撑爆。"""
    module = _node_module()
    seen: list[list[str]] = []
    monkeypatch.setattr(module, "_release_uiautomation", lambda adb, udid: None)

    class Dump:
        returncode = 1
        stdout = ""
        stderr = "Killed"

    class Cat:
        returncode = 0
        stdout = b""
        stderr = b""

    monkeypatch.setattr(module, "run_cmd",
                        lambda args, timeout=30: seen.append(args) or Dump())
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: Cat())
    monkeypatch.setattr(module, "maestro_path", lambda: "")
    with pytest.raises(RuntimeError):
        module.hierarchy("adb", "UDID")
    first_dump = next(a for a in seen if "dump" in a)
    assert "--compressed" in first_dump


def test_maestro_json_to_xml_basic():
    """maestro hierarchy 的 JSON 要转成 uiautomator 风格 XML。"""
    module = _node_module()
    raw = (
        '{"attributes":{},"children":[{"attributes":'
        '{"text":"播客","bounds":"[167,2633][239,2683]","clickable":"false"},'
        '"children":[]}]}'
    )
    xml = module._maestro_json_to_xml(raw)
    assert "<hierarchy" in xml
    assert 'text="播客"' in xml
    assert "[167,2633][239,2683]" in xml


def test_maestro_json_to_xml_keeps_accessibility_text():
    """底部 tab 的真实文案在 accessibilityText 里，必须转成 content-desc。"""
    module = _node_module()
    raw = (
        '{"attributes":{},"children":[{"attributes":'
        '{"text":"","accessibilityText":"语料","clickable":"true"},'
        '"children":[]}]}'
    )
    xml = module._maestro_json_to_xml(raw)
    assert 'content-desc="语料"' in xml


def test_maestro_json_to_xml_rejects_non_json():
    """不是 JSON（比如 maestro 报错文本）要返回空串，不能伪造层级。"""
    module = _node_module()
    assert module._maestro_json_to_xml("cat: no such file") == ""
    assert module._maestro_json_to_xml("") == ""
    assert module._maestro_json_to_xml("not json at all") == ""


def test_hierarchy_raises_when_all_channels_fail(monkeypatch):
    """三条通道全失败时必须抛异常，不能返回错误文本冒充层级。

    这是修复的核心：旧实现返回
    `cat: /sdcard/ast-window.xml: No such file or directory`，
    上层当层级入库，步骤还标「通过」。
    """
    module = _node_module()
    monkeypatch.setattr(module, "adb_path", lambda: "adb")
    monkeypatch.setattr(module, "maestro_path", lambda: "")

    class FakeProc:
        returncode = 1
        stdout = b"cat: /sdcard/ast-window.xml: No such file or directory"
        stderr = b"Killed"

    monkeypatch.setattr(module, "run_cmd", lambda *a, **k: FakeProc())
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: FakeProc())
    with pytest.raises(RuntimeError, match="页面层级抓取失败"):
        module.hierarchy("adb", "UDID")


def test_hierarchy_returns_xml_when_uiautomator_works(monkeypatch):
    """uiautomator 通道成功时直接返回，不去碰 maestro。"""
    module = _node_module()
    monkeypatch.setattr(module, "adb_path", lambda: "adb")
    called = {"maestro": False}

    class DumpProc:
        returncode = 0
        stdout = "UI hierchary dumped to: /sdcard/ast-window.xml"
        stderr = ""

    class CatProc:
        returncode = 0
        stdout = "<?xml version='1.0'?><hierarchy><node text=\"播客\" /></hierarchy>".encode("utf-8")
        stderr = b""

    monkeypatch.setattr(module, "run_cmd", lambda *a, **k: DumpProc())
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: CatProc())
    monkeypatch.setattr(module, "maestro_path", lambda: called.__setitem__("maestro", True) or "")
    xml = module.hierarchy("adb", "UDID")
    assert "<hierarchy" in xml
    assert "播客" in xml
    assert called["maestro"] is False


def test_hierarchy_falls_back_to_maestro(monkeypatch):
    """uiautomator 全失败时回退 maestro 通道。

    注意回退的是 `_hierarchy_via_maestro_test`（用 maestro test --device 取快照），
    不是 `maestro hierarchy` 子命令——后者不支持 --device，
    USB 与网络 adb 并存时会直接报 Multiple devices connected。
    """
    module = _node_module()
    monkeypatch.setattr(module, "_release_uiautomation", lambda adb, udid: None)
    monkeypatch.setattr(module, "maestro_path", lambda: "/fake/maestro")

    class Killed:
        returncode = 1
        stdout = ""
        stderr = "Killed"

    class EmptyCat:
        returncode = 0
        stdout = b""
        stderr = b""

    monkeypatch.setattr(module, "run_cmd", lambda args, timeout=30: Killed())
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: EmptyCat())
    monkeypatch.setattr(module, "_hierarchy_via_maestro_test",
                        lambda maestro, udid: "<hierarchy><node text=\"Deja\" /></hierarchy>")
    xml = module.hierarchy("adb", "UDID")
    assert "<hierarchy" in xml
    assert 'text="Deja"' in xml
