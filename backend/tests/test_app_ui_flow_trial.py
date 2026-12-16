"""UI Flow 编排 → 试运行 的回归测试。

2026-12-16 实测修复的两处：

1. `start_run` 的 flowNodes 回退把中文节点类型填进了 `keyword`，
   而 `normalize_steps` 只认 `type` 字段做中文→关键字映射，
   结果每个节点都降级成 design_check，试运行第 1 步就报「需人工补全」。
2. 旧的 `POST /app/runs`（UI Flow 页「试运行」曾走的入口）直接写一条
   「成功 / 58s」的假记录，不真正下发设备 —— 假成功。
   现在改为按设备名找到设备后走正式 start_run。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app import app_step_compiler


def _flow_node(node_type: str, params: dict, label: str = "") -> dict:
    """模拟画布保存下来的 flowNode 形状（id/type/label/config/params/...）。"""
    return {"id": "F-1", "type": node_type, "label": label or node_type,
            "params": params, "config": ", ".join(f"{k}={v}" for k, v in params.items())}


def test_flow_node_type_maps_to_keyword():
    """中文节点类型要能映射成白名单 keyword，靠的是 `type` 字段。"""
    steps, warnings = app_step_compiler.normalize_steps([
        {"keyword": "", "type": "启动 App", "args": {"package": "com.dejavocab.app", "wait": "2000"},
         "raw": "启动 DejaVocab"},
        {"keyword": "", "type": "点击", "args": {"value": "text=语料"}, "raw": "点击语料"},
        {"keyword": "", "type": "断言", "args": {"expected": "语料|Corpus"}, "raw": "断言语料"},
    ])
    assert [s["keyword"] for s in steps] == ["launch", "click", "assert"]
    assert not [w for w in warnings if "无法映射" in w]


def test_flow_node_renders_maestro():
    """flowNode 编译出的 Maestro 脚本要能直接跑。"""
    steps, _ = app_step_compiler.normalize_steps([
        {"keyword": "", "type": "启动 App", "args": {"package": "com.dejavocab.app"}, "raw": "启动"},
        {"keyword": "", "type": "点击",
         "args": {"value": "text=先不登录，只用本地功能", "optional": "true"}, "raw": "跳过登录"},
        {"keyword": "", "type": "点击", "args": {"value": "text=语料"}, "raw": "点击语料"},
        {"keyword": "", "type": "断言", "args": {"expected": "语料|Corpus"}, "raw": "断言语料"},
    ])
    yaml = app_step_compiler.render_maestro(
        {"title": "t", "packageName": "com.dejavocab.app"}, steps)
    assert "- launchApp" in yaml
    assert 'tapOn: { text: "先不登录，只用本地功能", optional: true }' in yaml
    assert 'tapOn: { text: "语料" }' in yaml
    assert 'assertVisible: { text: "语料|Corpus" }' in yaml


def test_old_flow_nodes_shape_would_have_failed():
    """旧写法（中文类型塞进 keyword、没有 type）确实会降级成 design_check。

    这条锁住 bug 的形状：修复后 start_run 会传 type，不再走这条路径。
    """
    steps, warnings = app_step_compiler.normalize_steps([
        {"keyword": "启动 App", "args": {"package": "com.dejavocab.app"}, "raw": "启动"},
    ])
    assert steps[0]["keyword"] == "design_check"
    assert any("无法映射" in w for w in warnings)


def test_old_app_runs_endpoint_no_longer_fakes_success():
    """旧 POST /app/runs 不能再伪造「成功 / 58s」。"""
    source = Path(__file__).resolve().parents[1] / "app" / "routers" / "testing.py"
    text = source.read_text(encoding="utf-8")
    body = text.split("def run_app_flow(", 1)[1].split("\n@router.", 1)[0]
    assert '"result": "成功"' not in body
    assert '"duration": "58s"' not in body
    # 必须走正式执行入口
    assert "app_runner.start_run" in body
