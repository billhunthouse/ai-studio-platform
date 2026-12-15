"""Maestro 本地节点执行适配：单步 Flow + adb 证据，平台统一落盘。"""
from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from . import app_media, app_nodes, app_step_compiler


def step_flow(step: dict[str, Any], package: str = "") -> str:
    normalized, warnings = app_step_compiler.normalize_steps([step])
    if not normalized:
        raise ValueError("Maestro 步骤为空")
    return app_step_compiler.render_maestro(
        {"title": "Maestro 单步执行", "packageName": package}, normalized,
    )


def _artifact(result: dict[str, Any], name: str) -> dict[str, Any]:
    artifacts = result.get("artifacts") or {}
    value = artifacts.get(name) or {}
    return value if isinstance(value, dict) else {}


def execute_step(node_id: str, step: dict[str, Any], run_id: str, index: int,
                 package: str = "", timeout: int = 300) -> tuple[str, str, str, str, str, str]:
    """返回 status, error, screenshot, hierarchy, log, trace。

    timeout 默认 300s：节点侧 maestro 单步最长 240s，平台若沿用 app_nodes
    的 180s 默认值，会在节点还没回结果时先判「本地节点执行超时」，
    把真机慢启动误报成执行器故障。

    证据缺失的处理（2026-12-12 修复静默降级）：
    层级抓取失败时不再把错误文本当层级保存。旧实现会把
    `cat: /sdcard/ast-window.xml: No such file or directory` 这 55 字节
    写进 step_0N_hierarchy.xml，而步骤状态仍是「通过」，
    导致前端控件树空白、AI 自愈没有输入，且没人知道证据是坏的。
    现在：层级为空或明显是错误文本时，在 error 里追加「层级证据缺失」，
    由上层决定降级展示（状态保持真实执行结果，不伪造通过也不误判失败）。
    """
    try:
        flow = step_flow(step, package)
    except ValueError as exc:
        return "失败", str(exc), "", "", "", ""

    command = app_nodes.execute(node_id, "run_step", {
        "yaml": flow, "runId": run_id, "stepIndex": index,
        "keyword": step.get("keyword"), "udid": step.get("udid") or "",
    }, timeout=timeout)
    result = command.get("result") or {}
    error = str(command.get("error") or result.get("error") or "")
    status = str(result.get("status") or ("失败" if command.get("status") != "已完成" else "通过"))
    if command.get("status") != "已完成" and not error:
        error = f"本地节点命令状态：{command.get('status')}"
    if status not in {"通过", "失败"}:
        status = "失败"

    stem = f"step_{index:02d}"
    screenshot = ""
    shot = _artifact(result, "screenshot")
    if shot.get("contentBase64"):
        try:
            screenshot = app_media.write_bytes(
                run_id, f"{stem}.png", base64.b64decode(shot["contentBase64"], validate=True),
            )
        except (ValueError, binascii.Error):
            error = (error + "；截图证据解码失败").strip("；")

    # 层级证据：只接受真正的层级文档，错误文本不入库
    hierarchy_text = str(_artifact(result, "hierarchy").get("text") or "")
    hierarchy = ""
    if _looks_like_hierarchy(hierarchy_text):
        hierarchy = app_media.write_text(run_id, f"{stem}_hierarchy.xml", hierarchy_text)
    elif hierarchy_text:
        # 保留原始错误到 trace，方便排查，但不冒充层级
        error = (error + f"；层级证据缺失（{hierarchy_text.strip()[:80]}）").strip("；")

    log_text = str(_artifact(result, "log").get("text") or result.get("output") or error or "Maestro 无额外日志")
    log = app_media.write_text(run_id, f"{stem}_device.log", log_text)
    trace = app_media.write_text(run_id, f"{stem}_trace.json", json.dumps({
        "step": index, "keyword": step.get("keyword"), "args": step.get("args") or {},
        "status": status, "error": error, "adapter": "Maestro", "nodeId": node_id,
        "commandId": command.get("id"), "durationMs": result.get("durationMs"),
        "hierarchyRaw": hierarchy_text[:500] if not hierarchy else "",
        "evidenceMissing": {"hierarchy": not hierarchy},
    }, ensure_ascii=False, indent=2))
    return status, error, screenshot, hierarchy, log, trace


def _looks_like_hierarchy(text: str) -> bool:
    """判断文本是不是真正的层级文档。

    uiautomator 的 XML 与 maestro 转换后的 XML 都以 `<hierarchy` 开头；
    空串、`cat: ... No such file`、`Killed`、`error: ...` 都不是。
    """
    head = (text or "").lstrip()[:200]
    return "<hierarchy" in head
