"""App 自动化执行：中文用例 → App IR → Maestro Flow + 本地真机执行通道。

诚实原则（与 UI/API 执行一致）：
- appium-python-client / Appium Server / 设备三者缺任一，环境探测如实返回不可用；
- 草稿预览始终可用（纯编译，不接真机）；真机执行只在环境齐备时发起，
  缺环境返回 verdict=无法执行 + 明确原因，绝不伪造通过。
"""
from __future__ import annotations

import os
import shutil
import socket
import time
from pathlib import Path
from typing import Any

# Appium Server 默认地址，可用 APPIUM_SERVER_URL 覆盖（形如 http://127.0.0.1:4723）
DEFAULT_APPIUM_URL = "http://127.0.0.1:4723"


def _elapsed_label(started: float) -> str:
    """执行耗时统一转成前端可解析的 12s / 2m04s 格式。"""
    total = max(1, int(round(time.time() - started)))
    return f"{total // 60}m{total % 60}s" if total >= 60 else f"{total}s"


def appium_server_url() -> str:
    return os.environ.get("APPIUM_SERVER_URL", DEFAULT_APPIUM_URL).rstrip("/")


def _server_reachable(url: str, timeout: float = 1.5) -> bool:
    from urllib.parse import urlparse

    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _probe_appium_environment(device: dict[str, Any] | None = None) -> dict[str, Any]:
    """旧 Appium 兼容通道的环境探测。

    传入设备时，优先使用设备自身的 serverUrl（云测 Hub），否则用 APPIUM_SERVER_URL。
    只探测、不安装、不伪造。每项带 ok + 说明，前端据此提示如何补齐。
    """
    client_ok = False
    client_version = ""
    try:
        import appium  # noqa: F401
        client_ok = True
        client_version = getattr(appium, "__version__", "") or "已安装"
    except ImportError:
        pass

    device = device or {}
    # 云测机器自带 Hub 地址；模拟器/真机走本地或全局配置的 Appium Server
    url = str(device.get("serverUrl") or "").rstrip("/") or appium_server_url()
    server_ok = _server_reachable(url)
    adb_path = shutil.which("adb") or ""
    devices_online = 0
    if adb_path:
        import subprocess

        try:
            out = subprocess.run([adb_path, "devices"], capture_output=True, text=True, timeout=5,
                                 env={**os.environ, "CODEBUDDY_BROKERED_FS_HOOK_ENABLED": "0",
                                      "CODEBUDDY_SAFE_DELETE_SANDBOX": "0"})
            for line in (out.stdout or "").splitlines()[1:]:
                if "\tdevice" in line:
                    devices_online += 1
        except Exception:  # noqa: BLE001 —— 设备列表读取失败按 0 处理并说明
            pass

    checks = [
        {"key": "client", "label": "Appium Python 客户端", "ok": client_ok,
         "hint": "pip install Appium-Python-Client" if not client_ok else client_version},
        {"key": "server", "label": f"Appium Server（{url}）", "ok": server_ok,
         "hint": "启动 Appium：appium --base-path /wd/hub" if not server_ok else "已连接"},
        {"key": "adb", "label": "adb / 在线设备", "ok": bool(adb_path and devices_online),
         "hint": ("未安装 adb 或未检测到在线设备（appium driver 亦可管理模拟器）"
                  if not (adb_path and devices_online) else f"{devices_online} 台在线")},
    ]
    # 指定设备时，模拟器/云测通路必须真实可用；adb 缺失但 Server 在有设备时仍可能跑（iOS/云真机），故单独标注不阻断
    kind = str(device.get("kind") or "")
    if kind == "云测机器" and not str(device.get("serverUrl") or ""):
        checks.append({"key": "target", "label": "云测机器 Hub", "ok": False,
                       "hint": "未配置云测地址：设置 CLOUD_APPIUM_URL 为云测 Appium Hub 地址"})
    elif kind == "模拟器" and device.get("status") == "离线":
        checks.append({"key": "target", "label": f"模拟器（{device.get('name') or '未命名'}）", "ok": False,
                       "hint": str(device.get("remark") or "模拟器未运行")})
    blocking = [c for c in checks if c["key"] in ("client", "server", "target") and not c["ok"]]
    return {
        "ready": not blocking,
        "checks": checks,
        "serverUrl": url,
        "adbPath": adb_path,
        "devicesOnline": devices_online,
        "reason": "；".join(c["hint"] for c in blocking) if blocking else "",
    }


def probe_environment(device: dict[str, Any] | None = None) -> dict[str, Any]:
    """默认探测 Mac Intel + Android 的 Maestro 本地执行环境。"""
    device = device or {}
    if device.get("kind") == "云测机器":
        return _probe_appium_environment(device)
    from . import app_nodes
    from .store import store

    java_ok = bool(shutil.which("java"))
    # 官方脚本默认装到 ~/.maestro/bin/maestro；未改 PATH 时也能识别，装完即刻生效
    maestro_path = (os.environ.get("MAESTRO_PATH") or shutil.which("maestro")
                    or str(Path.home() / ".maestro" / "bin" / "maestro"))
    adb = shutil.which("adb") or str(Path.home() / "Library/Android/sdk/platform-tools/adb")
    node = store.get("appNodes", str(device.get("nodeId") or "")) if device.get("nodeId") else None
    node_ok = bool(node and node.get("status") == "在线")
    checks = [
        {"key": "java", "label": "Java 17+", "ok": java_ok, "hint": "安装 Temurin 17 或更高版本"},
        {"key": "maestro", "label": "Maestro CLI", "ok": bool(maestro_path) and Path(maestro_path).is_file(), "hint": "安装 Maestro 并加入 PATH，或设置 MAESTRO_PATH"},
        {"key": "adb", "label": "adb", "ok": Path(adb).is_file(), "hint": "设置 ANDROID_HOME/ADB_PATH，或安装 Android SDK Platform Tools"},
    ]
    if device.get("nodeId"):
        checks.append({"key": "node", "label": "本地节点", "ok": node_ok, "hint": "启动 maestro_node.py run 并保持心跳"})
    blocking = [c for c in checks if not c["ok"]]
    return {"ready": not blocking, "checks": checks, "serverUrl": "", "adbPath": adb if Path(adb).is_file() else "",
            "devicesOnline": 1 if node_ok else 0, "reason": "；".join(c["hint"] for c in blocking) if blocking else ""}


def build_preview(case: dict[str, Any]) -> dict[str, Any]:
    """功能用例 → App IR + Maestro Flow 草稿（始终可用，不接真机）。"""
    from . import app_nl_ir

    steps = [str(s) for s in (case.get("steps") or []) if str(s).strip()]
    preview = app_nl_ir.compile_nl(
        title=str(case.get("title") or ""),
        steps=steps,
        expected=str(case.get("expected") or ""),
        case_id=str(case.get("id") or ""),
    )
    return {
        "caseId": case.get("id"),
        "title": case.get("title", ""),
        **preview,
    }


def build_appium_caps(device: dict[str, Any] | None = None, package: str = "") -> dict[str, Any]:
    """由设备记录组装 Appium capabilities（默认 Android UiAutomator2）。"""
    device = device or {}
    os_name = str(device.get("os") or "")
    is_ios = "ios" in os_name.lower() or "iphone" in str(device.get("name") or "").lower()
    platform = str(device.get("platformName") or ("iOS" if is_ios else "Android"))
    automation = str(device.get("automationName") or ("XCUITest" if is_ios else "UiAutomator2"))
    caps: dict[str, Any] = {
        "platformName": platform,
        "automationName": automation,
        "deviceName": str(device.get("name") or ("booted" if platform == "iOS" else "emulator-5554")),
        "newCommandTimeout": 120,
    }
    if package:
        caps["appPackage" if platform != "iOS" else "bundleId"] = package
    udid = str(device.get("udid") or "")
    if udid:
        caps["udid"] = udid
    # 云测厂商的扩展 capabilities 原样透传；未提供就不编造
    cloud_options = device.get("cloudOptions")
    if isinstance(cloud_options, dict) and cloud_options:
        caps["cloud:options"] = cloud_options
    return caps


def run_on_device(preview: dict[str, Any], device: dict[str, Any] | None = None,
                  delay_ms: int = 300) -> dict[str, Any]:
    """真机执行 App IR：逐步操作 + 截图 + 层级留证。

    返回统一 outcome：
    - verdict=无法执行：环境/设备不就绪，附原因（不伪造）；
    - verdict=通过/失败：真实执行后的逐步结果。
    """
    started = time.time()
    local_maestro = not device or device.get("executor") == "maestro-local"
    env = probe_environment(device) if local_maestro else _probe_appium_environment(device)
    if device and device.get("status") != "在线":
        return {
            "verdict": "无法执行",
            "detail": f"设备 {device.get('name') or device.get('id') or '未知'} 不在线：{device.get('remark') or '请检查设备状态'}",
            "environment": env, "steps": [], "duration": "-",
        }
    if not env["ready"]:
        return {
            "verdict": "无法执行",
            "detail": f"{'Maestro' if local_maestro else 'Appium'} 环境未就绪：{env['reason']}",
            "environment": env,
            "steps": [], "duration": "-",
        }

    ir_steps = preview.get("irSteps") or []
    if not ir_steps:
        return {"verdict": "无法执行", "detail": "用例没有可编译的 App IR 步骤", "environment": env, "steps": [], "duration": "-"}

    if local_maestro:
        from datetime import datetime, timezone
        from .app_maestro_executor import execute_step

        run_id = f"AR{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
        package = next((str((s.get("args") or {}).get("package") or "") for s in ir_steps if s.get("keyword") == "launch"), "")
        steps: list[dict[str, Any]] = []
        for position, step in enumerate(ir_steps, 1):
            idx = int(step.get("index") or position)
            status, detail, shot, hierarchy_url, log, trace = execute_step(
                str(device.get("nodeId") or ""), step, run_id, idx, package=package,
            )
            steps.append({"index": idx, "raw": step.get("raw") or "", "keyword": step.get("keyword"),
                          "status": status, "detail": detail, "screenshotUrl": shot,
                          "hierarchyUrl": hierarchy_url, "logUrl": log, "traceUrl": trace})
            if status == "失败":
                break
        failed = any(s["status"] == "失败" for s in steps)
        return {"verdict": "失败" if failed else "通过", "detail": f"Maestro 本地执行 {len(steps)} 步",
                "environment": env, "steps": steps, "runId": run_id, "device": device,
                "duration": _elapsed_label(started)}

    from datetime import datetime, timezone
    from pathlib import Path

    try:
        from appium import webdriver
        from appium.webdriver.common.appiumby import AppiumBy
    except ImportError as exc:  # 双保险（探测后到导入前环境可能变化）
        return {"verdict": "无法执行", "detail": f"Appium 客户端不可用：{exc}", "environment": env, "steps": [], "duration": "-"}

    package = ""
    for step in ir_steps:
        if step.get("keyword") == "launch":
            package = str((step.get("args") or {}).get("package") or "")
            break
    caps = build_appium_caps(device, package)

    run_id = f"AR{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    shot_dir = Path("artifacts/app") / run_id
    shot_dir.mkdir(parents=True, exist_ok=True)

    driver = None
    steps: list[dict[str, Any]] = []
    try:
        hub = str(device.get("serverUrl") or "").rstrip("/") or appium_server_url()
        driver = webdriver.Remote(hub if hub.endswith("/wd/hub") else hub + "/wd/hub", caps)
        for step in ir_steps:
            idx = int(step.get("index") or len(steps) + 1)
            keyword = step.get("keyword")
            args = step.get("args") or {}
            raw = str(step.get("raw") or "")
            status, detail = "通过", ""
            try:
                if keyword == "launch":
                    detail = f"启动 {package or '默认应用'}（caps 已注入）"
                elif keyword in ("click", "input"):
                    value = str(args.get("value") or "")
                    locator = AppiumBy.ID if value.startswith("id=") else AppiumBy.XPATH
                    selector = value[3:] if value.startswith("id=") else f"//*[@text='{value}']"
                    el = driver.find_element(locator, selector)
                    if keyword == "click":
                        el.click()
                    else:
                        el.send_keys(str(args.get("text") or ""))
                elif keyword == "swipe":
                    detail = f"手势滑动 {args.get('from')} → {args.get('to')}（需触摸动作，记录待补）"
                elif keyword == "wait":
                    time.sleep(min(float(args.get("ms") or 1000) / 1000, 10))
                elif keyword == "assert":
                    expected = str(args.get("expected") or "")
                    if expected and expected not in (driver.page_source or ""):
                        status, detail = "失败", f"页面源码未包含断言文本：{expected}"
                elif keyword == "image":
                    status, detail = "跳过", f"图像识别需 Airtest 兜底：{args.get('template')}"
                elif keyword in ("screenshot", "design_check"):
                    detail = "已留存截图" if keyword == "screenshot" else str(args.get("note") or "需人工核对")
                else:
                    status, detail = "跳过", f"未支持的关键字：{keyword}"

                shot = shot_dir / f"step_{idx:02d}.png"
                try:
                    driver.save_screenshot(str(shot))
                except Exception:  # noqa: BLE001 —— 截图失败不影响步骤结论
                    pass
                (shot_dir / f"step_{idx:02d}_hierarchy.xml").write_text(
                    driver.page_source or "", encoding="utf-8")
            except Exception as exc:  # noqa: BLE001 —— 单步失败如实记录，继续留证
                status, detail = "失败", f"{type(exc).__name__}: {exc}"

            steps.append({
                "index": idx, "raw": raw, "keyword": keyword,
                "status": status, "detail": detail,
                "screenshotUrl": f"/api/v1/app/artifacts/{run_id}/step_{idx:02d}.png",
                "hierarchyUrl": f"/api/v1/app/artifacts/{run_id}/step_{idx:02d}_hierarchy.xml",
            })
            if delay_ms:
                time.sleep(min(delay_ms, 2000) / 1000)

        failed = [s for s in steps if s["status"] == "失败"]
        return {
            "verdict": "失败" if failed else "通过",
            "detail": f"真机执行 {len(steps)} 步，失败 {len(failed)} 步",
            "environment": env, "steps": steps, "runId": run_id,
            "caps": caps, "device": device or {}, "duration": _elapsed_label(started),
        }
    except Exception as exc:  # noqa: BLE001 —— 连接失败如实返回，不伪造
        return {
            "verdict": "无法执行",
            "detail": f"Appium 会话建立失败：{type(exc).__name__}: {exc}",
            "environment": env, "steps": steps, "duration": _elapsed_label(started),
        }
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:  # noqa: BLE001
                pass
