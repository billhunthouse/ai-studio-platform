"""~/.claude 安装工具（install_util）单元测试。"""
from __future__ import annotations

import os
import tempfile


def test_install_skill_writes_directory(monkeypatch) -> None:
    import shutil
    from app import install_util

    tmp = tempfile.mkdtemp(prefix="claude-test-")
    try:
        monkeypatch.setenv("CLAUDE_HOME", tmp)
        r = install_util.install_skill("my-skill", "# Hello\n---\nname: my-skill\n")
        assert r["file"].endswith("skills/my-skill/SKILL.md")
        assert r["created"] is True
        with open(r["file"], encoding="utf-8") as f:
            assert f.read().startswith("# Hello")
        # 覆盖写：再次安装 created=False
        r2 = install_util.install_skill("my-skill", "x")
        assert r2["created"] is False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_install_mcp_writes_notes(monkeypatch) -> None:
    import shutil
    from app import install_util

    tmp = tempfile.mkdtemp(prefix="claude-test-")
    try:
        monkeypatch.setenv("CLAUDE_HOME", tmp)
        r = install_util.install_mcp("mcp-foo.json", '{"mcpServers":{}}', ["接入说明"])
        assert r["file"].endswith("mcp/mcp-foo.json")
        assert r["notesFile"].endswith("mcp-foo.notes.txt")
        with open(r["notesFile"], encoding="utf-8") as f:
            assert "接入说明" in f.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_install_script_contains_content(monkeypatch) -> None:
    from app import install_util

    script = install_util.install_script("skill", "demo", "# Demo\nline two")
    assert "skills/demo/SKILL.md" in script
    assert "# Demo" in script
    assert "WORKBUDDY_EOF" in script
    # mcp 脚本路径
    script2 = install_util.install_script("mcp", "demo", "{}")
    assert "mcp/demo.json" in script2


def test_merge_mcp_settings_preserves_existing(monkeypatch) -> None:
    import json
    import shutil
    from app import install_util

    tmp = tempfile.mkdtemp(prefix="claude-test-")
    try:
        monkeypatch.setenv("CLAUDE_HOME", tmp)
        r1 = install_util.merge_mcp_settings("foo", {"url": "http://x"})
        assert r1["created"] is True
        assert r1["overwritten"] is False
        # 再合并第二个服务，第一个应保留
        r2 = install_util.merge_mcp_settings("bar", {"command": "npx"})
        assert r2["created"] is False
        assert r2["overwritten"] is False
        with open(r2["file"], encoding="utf-8") as f:
            settings = json.load(f)
        assert set(settings["mcpServers"].keys()) == {"foo", "bar"}
        assert settings["mcpServers"]["foo"]["url"] == "http://x"
        # 同名 key 再次合并 → overwritten=True，且不影响其它键
        r3 = install_util.merge_mcp_settings("foo", {"url": "http://new"})
        assert r3["overwritten"] is True
        with open(r3["file"], encoding="utf-8") as f:
            settings = json.load(f)
        assert set(settings["mcpServers"].keys()) == {"foo", "bar"}
        assert settings["mcpServers"]["foo"]["url"] == "http://new"
        assert settings["mcpServers"]["bar"]["command"] == "npx"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_overwrite_replaces_whole_value_no_stale_fields(monkeypatch) -> None:
    """同名覆盖是「整体替换该 key 的值」，旧字段不残留，其它 key 不受影响。"""
    import json
    import shutil
    from app import install_util

    tmp = tempfile.mkdtemp(prefix="claude-test-")
    try:
        monkeypatch.setenv("CLAUDE_HOME", tmp)
        # 旧 foo：HTTP 结构，含 url + headers 两个字段
        install_util.merge_mcp_settings(
            "foo", {"url": "http://old", "headers": {"Authorization": "Bearer OLD"}})
        install_util.merge_mcp_settings("bar", {"command": "npx", "args": ["-y", "pkg"]})
        # 新 foo：改为 stdio 结构，字段完全不同
        r = install_util.merge_mcp_settings("foo", {"command": "npx", "args": ["-y", "new-pkg"]})
        assert r["overwritten"] is True

        with open(r["file"], encoding="utf-8") as f:
            settings = json.load(f)
        servers = settings["mcpServers"]

        # 关键：新 foo 不含旧字段 url/headers，也不会残留旧字段
        assert "url" not in servers["foo"], "旧字段 url 不应残留"
        assert "headers" not in servers["foo"], "旧字段 headers 不应残留"
        assert servers["foo"] == {"command": "npx", "args": ["-y", "new-pkg"]}
        # 其它 key 原封不动
        assert servers["bar"] == {"command": "npx", "args": ["-y", "pkg"]}
        # 键集合不变（没有多出/丢失键）
        assert set(servers.keys()) == {"foo", "bar"}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_safe_name_sanitizes() -> None:
    from app import install_util

    assert install_util._safe_name("My Skill / foo!", "fb") == "My-Skill-foo"
    assert install_util._safe_name("   ", "fb") == "fb"
