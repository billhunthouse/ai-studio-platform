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
    result = registry.run_scan(go, tmp_path, "p1", "dsn", {})
    # 诚实标注：不伪造扫描结果，能力边界以 warning 浮出水面
    assert result.ok and "未接入" in result.summary
    assert result.warnings and "能力边界" in result.warnings[0].message
    assert result.entities == []


def test_run_scan_wraps_legacy_string_plugin(tmp_path: Path) -> None:
    """旧协议（返回 str）的插件由 run_scan 自动包装为结构化结果。"""
    legacy = registry.ScannerPlugin(key="legacy", label="", languages=(),
                                    scan=lambda *_a: "摘要一行")
    result = registry.run_scan(legacy, tmp_path, "p1", "dsn", {})
    assert result.ok and result.plugin == "legacy" and result.summary == "摘要一行"


def test_run_scan_isolates_plugin_crash(tmp_path: Path) -> None:
    """插件异常归一为 ok=False 的结果，不向调用方抛出（一崩不再全崩）。"""
    def _boom(*_a: object) -> str:
        raise RuntimeError("解析器崩溃")

    bad = registry.ScannerPlugin(key="bad", label="", languages=(), scan=_boom)
    result = registry.run_scan(bad, tmp_path, "p1", "dsn", {})
    assert not result.ok and "解析器崩溃" in result.summary
    assert result.warnings and "RuntimeError" in result.warnings[0].message


def test_scan_result_to_dict_shape() -> None:
    """结构化结果序列化：报告落库字段稳定（前端/回看消费）。"""
    from scanners.results import ScanEntity, ScanResult
    r = ScanResult(plugin="java", summary="接口 3", commit="abc123",
                   entities=[ScanEntity(kind="api", name="GET /x", file="A.java")],
                   stats={"apis": 3})
    d = r.to_dict()
    assert d["entityCount"] == 1 and d["commit"] == "abc123"
    assert d["entities"][0] == {"kind": "api", "name": "GET /x", "file": "A.java",
                                "line": 0, "signature": "", "extra": {}}


def test_unknown_project_type_detects_nothing(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("plain", encoding="utf-8")
    assert registry.detect_for(tmp_path, "backend") == []
