"""扫描器注册表（E2）验收：detect 规则、角色过滤、Go 接入位、插件容错。"""
from __future__ import annotations

from pathlib import Path

from scanners import registry


def test_builtin_plugins_loaded() -> None:
    keys = {p["key"] for p in registry.list_plugins()}
    assert {"java", "vue", "go"} <= keys


def test_detect_java_by_pom(tmp_path: Path) -> None:
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    hits = {p.key for p in registry.detect_for(tmp_path, "backend")}
    assert "java" in hits and "vue" not in hits
    # 角色不匹配时 java 不命中（frontend 角色不会误触发 java 扫描）
    assert not [p for p in registry.detect_for(tmp_path, "frontend") if p.key == "java"]


def test_detect_vue_by_package_json(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        '{"dependencies": {"vue": "^3.0.0"}}', encoding="utf-8")
    hits = {p.key for p in registry.detect_for(tmp_path, "frontend")}
    assert "vue" in hits


def test_detect_vue_rejects_non_vue(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        '{"dependencies": {"react": "^19.0.0"}}', encoding="utf-8")
    assert "vue" not in {p.key for p in registry.detect_for(tmp_path, "frontend")}


def test_go_placeholder_honest(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module example.com/demo", encoding="utf-8")
    # 不限角色：backend 角色也能识别 Go 工程
    hits = registry.detect_for(tmp_path, "backend")
    go = next(p for p in hits if p.key == "go")
    msg = go.scan(tmp_path, "p1", "dsn", {})
    assert "未接入" in msg and "go_plugin.py" in msg  # 诚实标注，不伪造扫描结果


def test_unknown_project_type_detects_nothing(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("plain", encoding="utf-8")
    assert registry.detect_for(tmp_path, "backend") == []
