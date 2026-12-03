"""App 自动化阶段 C：执行器抽象与后台执行。

默认使用「模拟适配器」走通任务、SSE、证据落盘全链路；配置 APPIUM_SERVER_URL 后
切换为真实 Appium 适配器（images 插件用于图像兜底步骤）。两种模式都逐步留存证据。
"""
from __future__ import annotations

import base64
import json
import os
import time
from typing import Any

from . import app_events, app_governance, app_media, task_runner
from .config import settings
from .logic import now_label
from .store import store

KIND = "app_run"


def hub_url(payload: dict[str, Any] | None = None) -> str:
    """云测设备优先用自带 Hub，否则用全局 Appium Server（环境变量或 .env）。"""
    payload = payload or {}
    return (str(payload.get("deviceServerUrl") or "").rstrip("/")
            or os.getenv("APPIUM_SERVER_URL") or settings.appium_server_url or "")


def adapter_mode(server_url: str = "") -> str:
    """云测 Hub / 全局 Appium Server 任一配置即用真实 Appium 适配器。"""
    return "Appium" if (server_url or hub_url()) else "模拟"


def mode_for_device(device: dict[str, Any]) -> str:
    """本地节点走 Maestro；其余设备保留 Appium/模拟兼容路径。"""
    return "Maestro" if device.get("executor") == "maestro-local" else adapter_mode(str(device.get("serverUrl") or ""))


def _connect(payload: dict[str, Any]):
    from appium import webdriver

    # Appium 2/4 端点为根路径；需要 /wd/hub 的旧版云测 Hub 请在配置中写全 URL
    url = hub_url(payload) or "http://127.0.0.1:4723"
    platform = str(payload.get("platformName") or "Android")
    if platform == "Android":
        from appium.options.android import UiAutomator2Options

        options = UiAutomator2Options()
        options.automation_name = payload.get("deviceAutomation") or "UiAutomator2"
    else:
        from appium.options.ios import XCUITestOptions

        options = XCUITestOptions()
        options.automation_name = payload.get("deviceAutomation") or "XCUITest"
    options.platform_name = platform
    options.device_name = payload.get("deviceName") or "device"
    options.app_package = payload.get("packageName") or ""
    options.app_activity = payload.get("appActivity") or ""
    options.new_command_timeout = 180
    # 模拟器冷启动时 instrumentation 首次拉起较慢，默认 30s 容易超时
    options.set_capability("appium:uiautomator2ServerLaunchTimeout", 120000)
    udid = str(payload.get("deviceUdid") or "")
    if udid:
        options.udid = udid
    return webdriver.Remote(url, options=options)


def _tap_image(driver, template: str) -> None:
    """图像兜底：用 Appium 官方 images 插件定位并点击，跨平台、无 Windows 依赖。"""
    import base64
    from pathlib import Path

    from appium.webdriver.common.appiumby import AppiumBy

    path = Path(template)
    if not path.is_file():
        raise FileNotFoundError(f"图像模板不存在：{template}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    element = driver.find_element(AppiumBy.IMAGE, encoded)
    element.click()


def _real_step(driver, step: dict[str, Any]) -> tuple[str, str]:
    keyword = step.get("keyword")
    args = step.get("args") or {}
    try:
        if keyword == "launch":
            driver.activate_app(str(args.get("package") or ""))
            time.sleep(min(float(args.get("wait") or 1500) / 1000, 30))
        elif keyword == "click":
            strategy = str(args.get("locatorStrategy") or "语义定位")
            value = str(args.get("value") or "")
            if strategy == "坐标":
                nums = [int(n) for n in __import__("re").findall(r"-?\d+", value)][:2]
                driver.tap([tuple(nums)]) if len(nums) == 2 else driver.tap([(540, 960)])
            elif strategy == "图像识别":
                _tap_image(driver, value.removeprefix("template="))
            else:
                from appium.webdriver.common.appiumby import AppiumBy

                by, actual = ("AppiumBy.ID", value[3:]) if value.startswith("id=") else (
                    ("AppiumBy.ACCESSIBILITY_ID", value[len("accessibility="):]) if value.startswith("accessibility=")
                    else ("AppiumBy.XPATH", value.removeprefix("xpath=")))
                driver.find_element(getattr(AppiumBy, by.split(".")[1]), actual).click()
        elif keyword == "input":
            value = str(args.get("value") or "")
            from appium.webdriver.common.appiumby import AppiumBy

            by, actual = ("AppiumBy.ID", value[3:]) if value.startswith("id=") else (
                "AppiumBy.XPATH", value.removeprefix("xpath="))
            driver.find_element(getattr(AppiumBy, by.split(".")[1]), actual).send_keys(str(args.get("text") or ""))
        elif keyword == "swipe":
            from re import findall

            src = [int(n) for n in findall(r"-?\d+", str(args.get("from") or ""))]
            dst = [int(n) for n in findall(r"-?\d+", str(args.get("to") or ""))]
            if len(src) >= 2 and len(dst) >= 2:
                driver.swipe(src[0], src[1], dst[0], dst[1], 600)
        elif keyword == "wait":
            time.sleep(min(float(args.get("ms") or 1000) / 1000, 60))
        elif keyword == "image":
            _tap_image(driver, str(args.get("template") or "target.png"))
        elif keyword == "assert":
            expected = str(args.get("expected") or "")
            if expected not in driver.page_source:
                raise AssertionError(f"页面未出现预期文本：{expected}")
        elif keyword == "screenshot":
            driver.save_screenshot(str(app_media.run_dir(str(args.get("runId") or "run")) / "manual.png"))
        elif keyword == "design_check":
            return "失败", "人工核对步骤未补全"
    except Exception as exc:  # noqa: BLE001 —— 执行失败要归因，不让线程崩掉
        return "失败", f"{type(exc).__name__}: {exc}"
    return "通过", ""


def _capture_step_evidence(driver, run_id: str, index: int, status: str, error: str,
                           step: dict[str, Any], elapsed: float) -> tuple[str, str, str, str]:
    """真实执行时采集驱动上报的证据；采集失败如实标注，绝不生成占位内容。"""
    dir_path = app_media.run_dir(run_id)
    stem = f"step_{index:02d}"
    shot_name = f"{stem}.png"
    hierarchy_name = f"{stem}_hierarchy.xml"
    log_name = f"{stem}_device.log"
    trace_name = f"{stem}_trace.json"

    screenshot = ""
    shot_error = ""
    try:
        driver.save_screenshot(str(dir_path / shot_name))
        screenshot = app_media.media_url(run_id, shot_name)
    except Exception as exc:  # noqa: BLE001
        shot_error = f"{type(exc).__name__}: {exc}"

    try:
        hierarchy = driver.page_source or ""
    except Exception as exc:  # noqa: BLE001
        hierarchy = f"<!-- 页面层级采集失败：{type(exc).__name__}: {exc} -->"
    hierarchy_url = app_media.write_text(run_id, hierarchy_name, hierarchy)

    try:
        entries = (driver.get_log("logcat") or [])[-200:]
        log_text = "\n".join(
            f"[{item.get('timestamp', '')}] {item.get('level', '')} {item.get('message', '')}"
            for item in entries
        ) or "（logcat 无新增日志）"
    except Exception as exc:  # noqa: BLE001
        log_text = f"设备日志未采集：{type(exc).__name__}: {exc}"
    log_url = app_media.write_text(run_id, log_name, log_text)

    trace: dict[str, Any] = {
        "step": index, "keyword": step.get("keyword"), "args": step.get("args") or {},
        "status": status, "error": error, "adapter": "Appium",
        "elapsedSeconds": elapsed, "screenshotError": shot_error,
    }
    try:
        trace["performanceLog"] = (driver.get_log("performance") or [])[-50:]
    except Exception as exc:  # noqa: BLE001
        trace["networkTrace"] = f"未采集：当前执行器未接入网络抓包（{type(exc).__name__}）"
    trace_url = app_media.write_text(run_id, trace_name, json.dumps(trace, ensure_ascii=False, indent=2))
    return screenshot, hierarchy_url, log_url, trace_url


def execute(task: dict[str, Any], report) -> str:
    """任务执行器入口：signature 与 task_runner.register 对齐。"""
    payload = task.get("payload") or {}
    run_id = str(payload.get("runId") or "")
    run = store.get("appRuns", run_id)
    if not run:
        raise RuntimeError(f"执行记录不存在：{run_id}")
    device_id = str(payload.get("deviceId") or "")
    device = store.get("devices", device_id) or {}
    mode = mode_for_device(device)
    failed_step: dict[str, Any] | None = None
    error = ""
    started = time.time()
    steps_in = payload.get("irSteps") or []
    if device and device.get("status") != "在线":
        raise RuntimeError(f"设备 {device.get('name') or device_id} 不在线，无法执行")

    if device:
        device["occupancy"] = "执行中"
        device["currentRun"] = run.get("flow") or "App 执行"
        device["remaining"] = "执行中"
        store.put("devices", device_id, device)

    run["status"] = "执行中"
    run["progress"] = 10
    run["result"] = "执行中"
    run["adapter"] = mode
    store.put("appRuns", run_id, run)
    app_events.publish(run_id, {"type": "start", "message": f"开始执行（{mode}适配器，{len(steps_in)} 步）"})

    compatibility = {
        "os": str(device.get("os") or "未知"),
        "resolution": str(device.get("resolution") or "未知"),
        "rom": str(payload.get("rom") or "默认 ROM"),
        "language": str(payload.get("language") or "zh-CN"),
        "network": str(payload.get("network") or "Wi-Fi"),
        "appVersion": str(payload.get("appVersion") or "未指定"),
        "packageName": str(payload.get("packageName") or ""),
        "strategy": "语义定位优先，图像/OCR 兜底，坐标为临时手段",
    }
    driver = None
    recording = False
    package_name = str(payload.get("packageName") or "")
    if not package_name:
        for raw_step in steps_in:
            if raw_step.get("keyword") == "launch":
                package_name = str((raw_step.get("args") or {}).get("package") or "")
                break
    results: list[dict[str, Any]] = []
    screenshots: list[str] = []
    hierarchies: list[str] = []
    traces: list[str] = []
    logs: list[str] = []
    try:
        if mode == "Appium":
            driver = _connect(payload)
            caps = getattr(driver, "caps", {}) or {}
            try:
                window = driver.get_window_size() or {}
                compatibility["resolution"] = f"{window.get('width', '?')}×{window.get('height', '?')}"
            except Exception:  # noqa: BLE001 - 分辨率取不到时保留设备池数据
                pass
            compatibility.update({
                "os": f"{caps.get('platformName', '')} {caps.get('platformVersion', '')}".strip() or compatibility["os"],
                "deviceName": str(caps.get("deviceName") or ""),
                "automationName": str(caps.get("automationName") or ""),
                "udid": str(caps.get("udid") or ""),
            })
            try:
                driver.start_recording_screen()
                recording = True
            except Exception:  # noqa: BLE001 - 录屏能力可选
                recording = False

        total = max(len(steps_in), 1)
        for index, raw in enumerate(steps_in, 1):
            if task_runner.is_cancelled(task["id"]):
                raise task_runner.TaskCancelled("用户请求暂停")
            step = {
                "index": index,
                "keyword": raw.get("keyword") or "design_check",
                "args": raw.get("args") or {},
                "raw": raw.get("raw") or f"步骤 {index}",
                "type": raw.get("label") or str(raw.get("keyword") or ""),
            }
            real = mode == "Appium" and driver is not None
            maestro = mode == "Maestro"
            step_started = time.time()
            if real:
                status, error_step = _real_step(driver, step)
            elif maestro:
                from .app_maestro_executor import execute_step

                step["udid"] = device.get("udid") or payload.get("deviceUdid") or ""
                status, error_step, screenshot, hierarchy, log, trace = execute_step(
                    str(device.get("nodeId") or ""), step, run_id, index,
                    package_name=package_name,
                )
            else:
                status = "失败" if step["keyword"] == "design_check" else "通过"
                error_step = "人工核对步骤未补全（模拟执行）" if status == "失败" else ""
            elapsed = round(time.time() - step_started, 2)
            step_name = str(step["raw"])[:60] or f"步骤 {index}"
            duration = f"{elapsed:.1f}s"
            if real:
                screenshot, hierarchy, log, trace = _capture_step_evidence(
                    driver, run_id, index, status, error_step, step, elapsed)
            elif maestro:
                pass
            else:
                screenshot = app_media.write_bytes(run_id, f"step_{index:02d}.png",
                                                   app_media.placeholder_png(index, status == "通过"))
                hierarchy = app_media.write_text(run_id, f"step_{index:02d}_hierarchy.xml",
                                                 f'<?xml version="1.0"?><hierarchy><node text="{step_name}" '
                                                 f'resource-id="step_{index:02d}" class="android.widget.TextView" /></hierarchy>')
                log = app_media.write_text(run_id, f"step_{index:02d}_device.log",
                                           f"[{now_label()}] step {index} {step['keyword']} -> {status}\n" + (error_step or ""))
                trace = app_media.write_text(run_id, f"step_{index:02d}_trace.json", json.dumps({
                    "step": index, "keyword": step["keyword"], "args": step["args"],
                    "status": status, "error": error_step, "adapter": mode,
                }, ensure_ascii=False, indent=2))
            screenshots.append(screenshot)
            hierarchies.append(hierarchy)
            logs.append(log)
            traces.append(trace)
            category = app_governance.classify_failure(step, error_step, mode) if status == "失败" else ""
            result_step = {
                "index": index, "name": step_name, "type": step["keyword"], "status": status,
                "duration": duration, "locator": str(step["args"].get("value") or ""),
                "assertion": str(step["args"].get("expected") or ""),
                "note": error_step, "screenshotUrl": screenshot, "hierarchyUrl": hierarchy,
                "logUrl": log, "traceUrl": trace, "failureCategory": category,
            }
            results.append(result_step)
            run["steps"] = results
            run["progress"] = min(95, int(index / total * 90) + 5)
            store.put("appRuns", run_id, run)
            app_events.publish(run_id, {"type": "step", "step": result_step, "progress": run["progress"],
                                        "message": f"步骤 {index}/{total} {status}：{step_name}"})
            report(run["progress"], f"步骤 {index}/{total} {status}")
            if status == "失败":
                failed_step = result_step
                error = error_step
                break
    except task_runner.TaskCancelled:
        raise
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
        failed_step = {
            "index": len(results) + 1, "name": "执行异常", "type": "error", "status": "失败",
            "duration": "0s", "note": error,
            "failureCategory": app_governance.classify_failure({}, error, mode),
        }
        results.append(failed_step)
        app_events.publish(run_id, {"type": "error", "message": error})
    finally:
        video_url = ""
        if driver:
            if recording:
                try:
                    raw_video = driver.stop_recording_screen()
                    video_url = app_media.write_bytes(run_id, "video.mp4", base64.b64decode(raw_video))
                except Exception:  # noqa: BLE001
                    pass
            try:
                driver.quit()
            except Exception:  # noqa: BLE001
                pass
        if device:
            device["occupancy"] = "空闲"
            device["currentRun"] = ""
            device["remaining"] = ""
            store.put("devices", device_id, device)

    success = failed_step is None
    result = "成功" if success else "失败"
    category = failed_step.get("failureCategory") if failed_step else ""
    flaky = app_governance.update_flaky(str(payload.get("caseId") or run.get("flow") or run_id),
                                        str(run.get("flow") or "未命名流程"), result)
    run.update({
        "result": result,
        "status": "已完成" if success else "失败",
        "progress": 100 if success else run.get("progress", 90),
        "duration": f"{max(1, int(time.time() - started))}s",
        "time": now_label(),
        "steps": results,
        "failureCategory": category,
        "flaky": bool(flaky.get("isolated")),
        "passRate": f"{int(sum(1 for s in results if s['status'] == '通过') / max(len(results), 1) * 100)}%",
        "evidence": {
            "screenshots": screenshots, "video": "video.mp4" if video_url else "",
            "videoUrl": video_url, "hierarchy": hierarchies,
            "deviceLog": logs[0] if logs else "", "trace": traces[0] if traces else "",
            "adapter": mode, "compatibility": compatibility,
            "note": ("Maestro 本地节点真实执行；截图与层级由 adb 采集"
                     if mode == "Maestro" else
                     ("真实设备证据；接口 trace 仅覆盖 WebView performance 日志，原生流量需配置代理抓包"
                      if mode == "Appium" else "模拟适配器：截图与层级为占位证据，视频需真实设备执行")),
        },
    })
    store.put("appRuns", run_id, run)
    app_events.publish(run_id, {"type": "done", "message": f"执行{result}，共 {len(results)} 步", "run": run})
    return f"App 执行{result}：{run.get('flow')}（{mode}，{len(results)} 步）"
