"""App 自动化阶段 C：执行器抽象与后台执行。

仅支持真实 Appium 或 Maestro 本地节点。环境未配置时拒绝执行，不生成占位证据。
"""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import threading
import time
from typing import Any

from . import app_events, app_governance, app_media, app_record, app_root, task_runner
from .config import settings
from .logic import now_label
from .store import store
from .subprocess_env import broker_free_env

KIND = "app_run"
# 执行中超过这么久没有进展（没有新步骤）就判定为卡死，看门狗自动标失败并释放设备
RUN_STALE_SECONDS = 1800
_WATCHDOG_STARTED = False


def reconcile_on_startup() -> int:
    """启动清扫：上次进程中断留下的 排队中/执行中 记录标失败、设备释放、节点命令超时。

    旧实现只清 tasks（task_runner.mark_interrupted），appRuns.status 与 devices.occupancy
    没人清理 → 设备永远「执行中」，start_run 永远 409。这里补齐 app 侧的清理。
    """
    count = 0
    for run in store.all("appRuns"):
        if run.get("status") in ("排队中", "执行中"):
            run["status"] = "失败"
            run["result"] = "失败"
            run["note"] = "服务重启，执行中断（启动时自动标记）"
            run["time"] = now_label()
            run["updatedAtEpoch"] = time.time()
            store.put("appRuns", run["id"], run)
            count += 1
    for device in store.all("devices"):
        if device.get("occupancy") == "执行中":
            device["occupancy"] = "空闲"
            device["currentRun"] = ""
            device["remaining"] = ""
            store.put("devices", device["id"], device)
    for cmd in store.all("appNodeCommands"):
        if cmd.get("status") == "执行中":
            cmd["status"] = "超时"
            cmd["error"] = "服务重启，执行中断"
            store.put("appNodeCommands", cmd["id"], cmd)
    return count


def watch_stale_runs(now: float | None = None) -> int:
    """看门狗：把超过 RUN_STALE_SECONDS 没有进展的「执行中」记录标失败并释放设备。"""
    now = now if now is not None else time.time()
    count = 0
    for run in store.all("appRuns"):
        if run.get("status") != "执行中":
            continue
        stamp = float(run.get("updatedAtEpoch") or run.get("startedAtEpoch") or 0)
        if not stamp or now - stamp <= RUN_STALE_SECONDS:
            continue
        run["status"] = "失败"
        run["result"] = "失败"
        run["note"] = f"执行超过 {RUN_STALE_SECONDS} 秒无进展，看门狗判定卡死"
        run["time"] = now_label()
        run["updatedAtEpoch"] = now
        store.put("appRuns", run["id"], run)
        device_id = str(run.get("deviceId") or "")
        device = store.get("devices", device_id) if device_id else None
        if device and device.get("occupancy") == "执行中":
            device["occupancy"] = "空闲"
            device["currentRun"] = ""
            device["remaining"] = ""
            store.put("devices", device_id, device)
        count += 1
    return count


def start_watchdog(interval: float = 60.0) -> None:
    """后台看门狗线程（进程内单例）。"""
    global _WATCHDOG_STARTED
    if _WATCHDOG_STARTED:
        return
    _WATCHDOG_STARTED = True

    def _loop() -> None:
        while True:
            try:
                watch_stale_runs()
            except Exception:  # noqa: BLE001 —— 看门狗自己不能把进程带崩
                pass
            time.sleep(interval)

    threading.Thread(target=_loop, name="app-run-watchdog", daemon=True).start()


def hub_url(payload: dict[str, Any] | None = None) -> str:
    """云测设备优先用自带 Hub，否则用全局 Appium Server（环境变量或 .env）。"""
    payload = payload or {}
    return (str(payload.get("deviceServerUrl") or "").rstrip("/")
            or os.getenv("APPIUM_SERVER_URL") or settings.appium_server_url or "")


def adapter_mode(server_url: str = "") -> str:
    """云测 Hub / 全局 Appium Server 任一配置即用真实 Appium 适配器。"""
    return "Appium" if (server_url or hub_url()) else "未配置"


def mode_for_device(device: dict[str, Any]) -> str:
    """本地节点走 Maestro；其余设备使用真实 Appium。"""
    return "Maestro" if device.get("executor") == "maestro-local" else adapter_mode(str(device.get("serverUrl") or ""))


def normalize_mode(value: Any) -> str:
    """把接口/设备上写的引擎名归一成 Appium / Maestro；空或 auto 返回空串（走自动判定）。"""
    text = str(value or "").strip().lower()
    if text in {"appium", "appium-local", "uiautomator2"}:
        return "Appium"
    if text in {"maestro", "maestro-local"}:
        return "Maestro"
    return ""


def resolve_mode(device: dict[str, Any], requested: Any = "") -> str:
    """执行引擎判定顺序：本次请求显式指定 > 设备偏好（engine 字段） > 自动判定。

    自动判定沿用旧规则（mode_for_device）：本地节点走 Maestro，其余看 Appium Server 是否配置。
    """
    want = normalize_mode(requested) or normalize_mode(device.get("engine"))
    return want or mode_for_device(device)


_ADB_CACHE: dict[str, Any] = {"at": 0.0, "udids": set()}


def adb_udids(timeout: float = 4.0) -> set[str]:
    """本机 adb 当前在线的设备序列号；Appium 直连 USB 真机时用它判断设备是否真的在。

    设备池每次刷新都会对每台设备问一次可用性，这里缓存 3 秒，避免一次列表刷出十几次 adb。
    """
    from . import app_devices

    now = time.time()
    if now - float(_ADB_CACHE.get("at") or 0) < 3.0:
        return set(_ADB_CACHE.get("udids") or set())
    adb = app_devices._adb_binary()
    if not adb:
        return set()
    try:
        out = subprocess.run([adb, "devices"], capture_output=True, text=True,
                             timeout=timeout, env=broker_free_env())
    except Exception:  # noqa: BLE001 —— 探测失败按「没看到设备」处理
        return set()
    udids = {line.split("\t", 1)[0].strip()
             for line in (out.stdout or "").splitlines() if "\tdevice" in line}
    _ADB_CACHE.update({"at": now, "udids": udids})
    return set(udids)


def device_ready(device: dict[str, Any], mode: str) -> tuple[bool, str]:
    """某台设备用指定引擎能不能跑，返回 (可用, 原因)。原因直接回给前端，别让用户猜。"""
    if mode == "Maestro":
        node_id = str(device.get("nodeId") or "")
        if not node_id:
            return False, "该设备没有配对 Maestro 本地节点，先在设备池「接入助手」配对"
        node = store.get("appNodes", node_id) or {}
        if node.get("status") != "在线":
            return False, (f"Maestro 节点 {node_id} 不在线：先启动 "
                           "tools/maestro_node.py run（JAVA_HOME 指向 JDK 21）")
        return True, ""
    if mode == "Appium":
        endpoint = hub_url({"deviceServerUrl": device.get("serverUrl") or ""})
        if not endpoint:
            return False, ("未配置 Appium Server：在 backend/.env 写入 "
                           "APPIUM_SERVER_URL=http://127.0.0.1:4723 并重启后端")
        if not server_ready(endpoint):
            return False, f"Appium Server 未启动或不可达（{endpoint}）：先执行 appium --port 4723"
        udid = str(device.get("udid") or "")
        if not udid:
            return False, "该设备缺少 UDID，Appium 无法指定目标设备"
        if udid not in adb_udids():
            return False, f"adb 未发现设备 {udid}：检查 USB 连接与调试授权后重试"
        return True, ""
    return False, "未配置真实 App 执行器，请配置 Appium 或配对 Maestro 节点"


def engine_status(device: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """两种引擎的可用性；前端设备池与执行下拉据此显示可选/置灰原因。"""
    out: dict[str, dict[str, Any]] = {}
    for mode in ("Maestro", "Appium"):
        ok, reason = device_ready(device, mode)
        out[mode] = {"available": ok, "reason": reason}
    return out


def server_ready(url: str, timeout: float = 2.0) -> bool:
    """执行前探测 Appium Server 是否可达，避免把原始连接异常抛给用户。"""
    from urllib.parse import urlparse

    parsed = urlparse(url or "http://127.0.0.1:4723")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _appium_by():
    """AppiumBy 只是一组定位策略字符串。

    未安装 appium-python-client 时回退到等价常量，使纯逻辑（滚动定位、模糊校正）
    可以在不依赖设备环境的单元测试中验证；真实驱动仍由 ``_connect`` 处的 appium 导入把关
    （2026-12-05 评审整改 Q-29：环境缺失不应误报为业务逻辑失败）。
    """
    try:
        from appium.webdriver.common.appiumby import AppiumBy
        return AppiumBy
    except ImportError:
        from types import SimpleNamespace
        return SimpleNamespace(ID="id", ACCESSIBILITY_ID="accessibility id", XPATH="xpath",
                               IMAGE="-image", ANDROID_UIAUTOMATOR="-android uiautomator",
                               IOS_PREDICATE="-ios predicate string", IOS_CLASS_CHAIN="-ios class chain")


def _connect(payload: dict[str, Any]):
    from appium import webdriver

    # Appium 2/4 端点为根路径；需要 /wd/hub 的旧版云测 Hub 请在配置中写全 URL
    url = hub_url(payload) or "http://127.0.0.1:4723"
    platform = str(payload.get("platformName") or "Android")
    # 设备的 automationName 是给 Maestro 节点看的（值可能是 "Maestro"）。
    # Appium 侧只认 UiAutomator2 / XCUITest，照抄会报「No driver for automationName 'Maestro'」。
    automation = str(payload.get("deviceAutomation") or "")
    if automation in {"", "Maestro"}:
        automation = "UiAutomator2" if platform == "Android" else "XCUITest"
    if platform == "Android":
        from appium.options.android import UiAutomator2Options

        options = UiAutomator2Options()
        options.automation_name = automation
    else:
        from appium.options.ios import XCUITestOptions

        options = XCUITestOptions()
        options.automation_name = automation
    options.platform_name = platform
    options.device_name = payload.get("deviceName") or "device"
    # 空字符串 capability 会被 UiAutomator2 当作「启动这个空包名」，只在有值时下发
    if payload.get("packageName"):
        options.app_package = str(payload.get("packageName"))
    if payload.get("appActivity"):
        options.app_activity = str(payload.get("appActivity"))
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

    AppiumBy = _appium_by()

    path = Path(template)
    if not path.is_file():
        raise FileNotFoundError(f"图像模板不存在：{template}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    element = driver.find_element(AppiumBy.IMAGE, encoded)
    element.click()


def _clean_label(value: str) -> str:
    """Flutter content-desc 常见 `导入内容&#10;导入内容`，解实体并去掉重复后缀。"""
    import html
    import re

    text = html.unescape(str(value or ""))
    parts = [p.strip() for p in re.split(r"[\n\r]+", text) if p.strip()]
    if not parts:
        return ""
    # 连续重复（如「导入内容 / 导入内容」）只取第一个
    label = parts[0]
    if len(parts) > 1 and all(p == label for p in parts[1:]):
        return label
    return " ".join(parts)


def _visible_labels(driver) -> list[str]:
    """读取当前页面可点击元素的文案（Flutter 用 content-desc，原生用 text）。"""
    import re
    try:
        page = driver.page_source or ""
    except Exception:  # noqa: BLE001
        return []
    labels = []
    for m in re.finditer(r'(?:text|content-desc)="([^"]+)"', page):
        label = _clean_label(m.group(1))
        if label and label not in labels:
            labels.append(label)
    return labels


def _fuzzy_label(target: str, labels: list[str]) -> str:
    """手测文案与界面文案不一致时的保守兜底：只做明确的包含/同义映射。"""
    if not target or not labels:
        return ""
    # 手测常见说法 → 界面常见说法（只映射含义确定的，不猜业务）
    synonyms = {
        "导入中心": ["导入内容", "导入词书", "导入"],
        "资料库": ["资料", "词书", "资料库"],
        "右下角 +": ["+", "添加"],
        "确认": ["确定", "确认"],
    }
    candidates = synonyms.get(target, []) + [target]
    for cand in candidates:
        for label in labels:
            if cand == label:
                return label
        for label in labels:
            if cand and cand in label and len(cand) >= 2:
                return label
    return ""


def _scroll_to_find(driver, xpath: str, max_swipes: int = 4):
    """目标在屏幕外时滚动查找：Flutter 只把可见语义节点暴露给 UiAutomator。

    手测清单里的「A → B → C」常省略滚动，C 可能在同一页面下方；直接点击会
    NoSuchElementException。先向下滚动，再向上回滚，最多 2*max_swipes 次。
    """
    AppiumBy = _appium_by()

    try:
        size = driver.get_window_size()
        width = int(size.get("width") or 1080)
        height = int(size.get("height") or 1920)
    except Exception:  # noqa: BLE001 —— 拿不到窗口尺寸就放弃滚动兜底
        return None
    x = width // 2
    down = (int(height * 0.78), int(height * 0.28))
    up = (down[1], down[0])
    for start_y, end_y in (down, up):
        for _ in range(max_swipes):
            try:
                driver.swipe(x, start_y, x, end_y, 400)
                time.sleep(0.3)
                found = driver.find_elements(AppiumBy.XPATH, xpath)
                if found:
                    return found[0]
            except Exception:  # noqa: BLE001 —— 驱动不支持滚动时换方向/直接退出
                break
    return None


def _scan_regex_element(driver, pattern):
    """XPath 1.0 没有正则：取出所有带文案的节点，在 Python 侧用正则筛。

    对应 Maestro 的 ``text=语料|Corpus`` / ``语料|Corpus`` 写法（大小写/多语言二选一）。
    """
    AppiumBy = _appium_by()
    for element in driver.find_elements(AppiumBy.XPATH, "//*[@text or @content-desc]"):
        values = []
        try:
            values.append(element.text or "")
        except Exception:  # noqa: BLE001 —— 元素已失效就跳过
            pass
        try:
            values.append(element.get_attribute("content-desc") or "")
        except Exception:  # noqa: BLE001
            pass
        if any(v and pattern.fullmatch(v) for v in values):
            return element
    return None


def _find_by_text(driver, label: str, auto_correct: bool = True):
    """按可见文案定位：精确/包含 XPath 优先，含 ``|`` 走正则，失败再滚动 + 保守校正。"""
    AppiumBy = _appium_by()
    if "|" in label:
        pattern = re.compile(label)
        hit = _scan_regex_element(driver, pattern)
        if hit is not None:
            return hit
        if auto_correct:
            for _ in range(4):
                try:
                    size = driver.get_window_size()
                    width = int(size.get("width") or 1080)
                    height = int(size.get("height") or 1920)
                    driver.swipe(width // 2, int(height * 0.78), width // 2, int(height * 0.28), 400)
                    time.sleep(0.3)
                except Exception:  # noqa: BLE001 —— 驱动不支持滚动时停止尝试
                    break
                hit = _scan_regex_element(driver, pattern)
                if hit is not None:
                    return hit
        raise LookupError(f"页面未找到匹配 /{label}/ 的元素")

    quoted = label.replace("'", "\\'")
    # 精确匹配必须单独先试：把 contains 和精确写进同一个 XPath 时，find_element 返回的是
    # 文档顺序里第一个命中的节点。弹窗说明文案（「…小红书和播客 · TED」）常常排在底部
    # 导航「播客」前面，contains 会先点到说明文案，导航根本没发生（2026-12-16 草稿用例踩到）。
    exact = f"//*[@text='{quoted}' or @content-desc='{quoted}']"
    loose = f"//*[contains(@text, '{quoted}') or contains(@content-desc, '{quoted}')]"
    for expr in (exact, loose):
        try:
            return driver.find_element(AppiumBy.XPATH, expr)
        except Exception:  # noqa: BLE001 —— 本表达式没命中，试下一个
            continue
    if not auto_correct:
        raise LookupError(f"页面未找到文案：{label}")
    # 滚动查找用 loose 一次就够（contains 已覆盖精确匹配），避免精确/包含各滚一轮
    scrolled = _scroll_to_find(driver, loose)
    if scrolled is not None:
        return scrolled
    actual = _fuzzy_label(label, _visible_labels(driver))
    if actual:
        corrected = actual.replace("'", "\\'")
        try:
            return driver.find_element(
                AppiumBy.XPATH, f"//*[@text='{corrected}' or @content-desc='{corrected}']")
        except Exception:  # noqa: BLE001 —— 退回包含匹配
            pass
    raise LookupError(f"页面未找到文案：{label}")


def _find_element(driver, value: str, auto_correct: bool = True):
    """统一定位解析：支持 id=/accessibility=/xpath=/text=（按可见文案，兼容 Flutter）。

    没有前缀的裸值按文案处理（Maestro 里 ``语料|Corpus`` 就是文案正则），
    纯 ASCII 标识符（含 _ 或 . 且无 |）才退回 resource-id 查找。
    """
    AppiumBy = _appium_by()

    text = str(value or "")
    if text.startswith("id="):
        return driver.find_element(AppiumBy.ID, text[3:])
    if text.startswith("accessibility="):
        return driver.find_element(AppiumBy.ACCESSIBILITY_ID, text[len("accessibility="):])
    if text.startswith("xpath="):
        return driver.find_element(AppiumBy.XPATH, text[len("xpath="):])
    if text.startswith("text="):
        return _find_by_text(driver, text[len("text="):], auto_correct)
    if "|" in text or not re.fullmatch(r"[A-Za-z0-9_.\-]+", text):
        return _find_by_text(driver, text, auto_correct)
    return driver.find_element(AppiumBy.ID, text)


def _find_with_wait(driver, value: str, timeout: float = 5.0, auto_correct: bool = True):
    """元素等待：在 timeout 内轮询，找不到再走滚动/模糊校正（失败才抛错）。

    Appium 默认没有隐式等待，find_element 立即失败；页面动画慢一点用例就红。
    可选步骤（optional）只等很短时间，避免每个不存在的引导页都耗 5 秒。
    """
    deadline = time.time() + max(0.0, float(timeout or 0))
    last_exc: Exception | None = None
    while True:
        try:
            return _find_element(driver, value, auto_correct=False)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if time.time() >= deadline:
                break
            time.sleep(0.3)
    try:
        return _find_element(driver, value, auto_correct=auto_correct)
    except Exception:  # noqa: BLE001
        raise last_exc if last_exc is not None else LookupError(f"页面未找到元素：{value}")


def _is_placeholder(text: str) -> bool:
    """{{TEST_VALUE}} 是「未填写真实输入」的占位符，不能原样打到设备上。"""
    return "{{TEST_VALUE}}" in str(text or "")


def _regex_hit(pattern: str, text: str) -> bool:
    """断言期望值按正则匹配（与 Maestro 的 assertVisible 语义对齐）。

    非法正则退回字面子串匹配，避免用户写了半个括号就整条断言失败。
    """
    try:
        return bool(re.search(pattern, text))
    except re.error:
        return pattern in text


def _is_optional(args: dict[str, Any]) -> bool:
    value = args.get("optional")
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "1", "yes"}


def _real_step(driver, step: dict[str, Any]) -> tuple[str, str]:
    keyword = step.get("keyword")
    args = step.get("args") or {}
    try:
        if keyword == "launch":
            package = str(args.get("package") or "")
            if package:
                # 与 Maestro 的 launchApp 对齐：先强停再拉起，每次都从首屏开始。
                # 直接 activate_app 会接着上次的页面（例如停在分类页），断言首屏必挂。
                try:
                    driver.terminate_app(package)
                except Exception:  # noqa: BLE001 —— 应用本来就没在跑，强停失败无妨
                    pass
            driver.activate_app(package)
            time.sleep(min(float(args.get("wait") or 1500) / 1000, 30))
        elif keyword == "click":
            strategy = str(args.get("locatorStrategy") or "语义定位")
            value = str(args.get("value") or "")
            wait = float(args.get("timeout") or (1.0 if _is_optional(args) else 5.0))
            if strategy == "坐标":
                nums = [int(n) for n in __import__("re").findall(r"-?\d+", value)][:2]
                driver.tap([tuple(nums)]) if len(nums) == 2 else driver.tap([(540, 960)])
            elif strategy == "图像识别":
                _tap_image(driver, value.removeprefix("template="))
            else:
                _find_with_wait(driver, value, wait).click()
        elif keyword == "input":
            value = str(args.get("value") or "")
            text_value = str(args.get("text") or "")
            if _is_placeholder(text_value):
                return "失败", "输入值为占位符 {{TEST_VALUE}}，未填写真实测试数据；已阻止向设备输入"
            wait = float(args.get("timeout") or (1.0 if _is_optional(args) else 5.0))
            _find_with_wait(driver, value, wait).send_keys(text_value)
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
            layer = str(args.get("layer") or "UI")
            if layer not in {"UI", ""}:
                return "失败", f"断言层「{layer}」需要设备侧执行，由平台调度处理；当前步骤未按 UI 层执行"
            page = driver.page_source or ""
            if not expected or not (expected in page or _regex_hit(expected, page)):
                raise AssertionError(f"页面未出现预期文本：{expected}")
        elif keyword == "assert_not_visible":
            expected = str(args.get("expected") or "")
            page = driver.page_source or ""
            if expected and (expected in page or _regex_hit(expected, page)):
                raise AssertionError(f"页面不应出现但出现了：{expected}")
        elif keyword == "screenshot":
            driver.save_screenshot(str(app_media.run_dir(str(args.get("runId") or "run")) / "manual.png"))
        elif keyword == "design_check":
            return "失败", "抽象步骤未映射为 App 操作，未向设备发送指令；截图为设备当前画面，非本步骤执行结果"
    except Exception as exc:  # noqa: BLE001 —— 执行失败要归因，不让线程崩掉
        if _is_optional(args):
            # 与 Maestro 的 optional: true 对齐：引导页/弹窗类步骤目标不出现时跳过，不算失败
            return "通过", "可选步骤：目标未出现，已跳过"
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


def _audit_shell(payload: dict[str, Any], run_id: str, command: str, rc: int, out: str, root_mode: bool) -> None:
    """shell 步骤审计：谁、在哪个项目/设备、执行了什么命令、结果如何。"""
    try:
        audit = {
            "id": f"SA-{int(time.time() * 1000)}-{os.urandom(3).hex()}",
            "runId": run_id, "projectId": str(payload.get("projectId") or ""),
            "deviceId": str(payload.get("deviceId") or ""),
            "operatorId": str(payload.get("operatorId") or ""),
            "operatorName": str(payload.get("operatorName") or ""),
            "command": command, "rc": rc, "root": bool(root_mode),
            "output": str(out or "")[:500], "at": now_label(),
        }
        store.put("appShellAudit", audit["id"], audit)
    except Exception:  # noqa: BLE001 —— 审计写入失败不影响执行
        pass


def _log_assert(udid: str, args: dict[str, Any]) -> tuple[str, str]:
    """日志层断言：读设备 logcat 最近 800 行做正则匹配。"""
    expected = str(args.get("expected") or "")
    rc, out = app_root.logcat(udid, 800)
    if rc != 0:
        return "失败", f"logcat 读取失败：{out[:200]}"
    if expected and _regex_hit(expected, out):
        return "通过", ""
    return "失败", f"logcat 中未出现预期文本：{expected}"


def _http_assert(args: dict[str, Any]) -> tuple[str, str]:
    """接口层断言：对 args.url 发 HTTP 请求，校验状态码与响应体正则。"""
    import httpx

    url = str(args.get("url") or "")
    expected = str(args.get("expected") or "")
    method = str(args.get("method") or "GET").upper()
    headers: dict[str, str] = {}
    raw_headers = str(args.get("headers") or "").strip()
    if raw_headers:
        try:
            parsed = json.loads(raw_headers)
            if isinstance(parsed, dict):
                headers = {str(k): str(v) for k, v in parsed.items()}
        except Exception:  # noqa: BLE001 —— 头写错按无头处理
            headers = {}
    body = str(args.get("body") or "")
    kwargs: dict[str, Any] = {"headers": headers, "timeout": float(args.get("timeout") or 10)}
    if body:
        if body.lstrip().startswith(("{", "[")):
            kwargs["content"] = body.encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        else:
            kwargs["content"] = body.encode("utf-8")
    try:
        resp = httpx.request(method, url, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return "失败", f"接口断言请求失败：{type(exc).__name__}: {exc}"
    want_status = str(args.get("status") or "").strip()
    if want_status and str(resp.status_code) != want_status:
        return "失败", f"接口状态码 {resp.status_code} 与期望 {want_status} 不符"
    if not want_status and resp.status_code >= 400:
        return "失败", f"接口返回 {resp.status_code}：{resp.text[:200]}"
    if expected and not _regex_hit(expected, resp.text):
        return "失败", f"接口响应中未出现预期文本：{expected}"
    return "通过", ""


def _non_ui_assert(udid: str, args: dict[str, Any], root_mode: bool = False) -> tuple[str, str]:
    """非 UI 断言统一入口：埋点/日志 → logcat；接口/DB → HTTP 或设备命令（sqlite3 等）。"""
    layer = str(args.get("layer") or "")
    expected = str(args.get("expected") or "")
    if layer in {"日志", "埋点/日志", "log", "logcat"}:
        return _log_assert(udid, args)
    if layer in {"接口/DB", "接口", "DB", "api", "db"}:
        if str(args.get("url") or "").strip():
            return _http_assert(args)
        command = str(args.get("command") or "").strip()
        if command:
            rc, out = (app_root.root_shell(udid, command) if root_mode else app_root.shell(udid, command))
            if rc != 0 and not out.strip():
                return "失败", f"DB/设备命令执行失败（rc={rc}）"
            if expected and _regex_hit(expected, out):
                return "通过", ""
            return "失败", f"命令输出中未出现预期文本：{expected}"
        return "失败", "接口/DB 断言需要 args.url（接口）或 args.command（DB/设备命令）"
    return "失败", f"断言层「{layer}」暂未实现（支持 UI / 埋点/日志 / 接口/DB），未按 UI 层伪造通过"


def execute(task: dict[str, Any], report) -> str:
    """任务执行器入口：signature 与 task_runner.register 对齐。"""
    payload = task.get("payload") or {}
    run_id = str(payload.get("runId") or "")
    run = store.get("appRuns", run_id)
    if not run:
        raise RuntimeError(f"执行记录不存在：{run_id}")
    device_id = str(payload.get("deviceId") or "")
    device = store.get("devices", device_id) or {}
    mode = resolve_mode(device, payload.get("mode"))
    if mode not in {"Appium", "Maestro"}:
        raise RuntimeError("未配置真实 App 执行器，请配置 Appium 或配对 Maestro 节点")
    failed_step: dict[str, Any] | None = None
    error = ""
    started = time.time()
    steps_in = payload.get("irSteps") or []
    # 变量函数：步骤里的输入值 / 断言期望值 / 等待条件在真正下发设备前求值
    if steps_in:
        from .data_tools import variable_resolver

        try:
            steps_in = variable_resolver.resolve_deep(steps_in, {}, task.get("projectId"))
        except variable_resolver.VariableError as exc:
            raise RuntimeError(f"步骤变量解析失败：{exc}") from exc
    if device and device.get("status") != "在线":
        # Appium 直连 USB 真机时不依赖节点心跳：节点离线也能跑，前提是 adb 看得到这台设备
        ok, reason = device_ready(device, mode)
        if not ok:
            raise RuntimeError(f"设备 {device.get('name') or device_id} 不在线：{reason}")

    if device:
        device["occupancy"] = "执行中"
        device["currentRun"] = run.get("flow") or "App 执行"
        device["remaining"] = "执行中"
        store.put("devices", device_id, device)

    run["status"] = "执行中"
    run["progress"] = 10
    run["result"] = "执行中"
    run["adapter"] = mode
    run["startedAtEpoch"] = started
    run["updatedAtEpoch"] = started
    store.put("appRuns", run_id, run)
    app_events.publish(run_id, {"type": "start", "message": f"开始执行（{mode}适配器，{len(steps_in)} 步）"})

    # Root 模式：请求了就探测一次，可用则跑预检（关动画/常亮/解锁/禁 OTA 弹窗/补 Appium 权限），
    # 不可用就如实记一条日志并按普通模式继续，绝不假装 root 生效。
    root_requested = bool(payload.get("root"))
    root_mode = False
    root_probe: dict[str, Any] = {}
    root_report: list[dict[str, Any]] = []
    udid = str(device.get("udid") or payload.get("deviceUdid") or "")
    if root_requested:
        connected = bool(udid) and udid in adb_udids()
        if connected:
            app_root.probe(udid, force=True)
        root_probe = app_root.root_state(udid, connected)
        root_mode = bool(root_probe.get("available"))
        if root_mode:
            root_report = app_root.preflight(udid)
            passed = sum(1 for item in root_report if item.get("ok"))
            app_events.publish(run_id, {"type": "log",
                                        "message": f"Root 模式已启用：预检 {passed}/{len(root_report)} 项成功"
                                                   f"（{root_probe.get('context') or 'root'}）"})
        else:
            app_events.publish(run_id, {"type": "log",
                                        "message": f"已请求 Root 模式但设备不可用（{root_probe.get('state')}）："
                                                   f"{root_probe.get('reason')}；按普通模式继续"})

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
    package_name = str(payload.get("packageName") or "")
    if not package_name:
        for raw_step in steps_in:
            if raw_step.get("keyword") == "launch":
                package_name = str((raw_step.get("args") or {}).get("package") or "")
                break
    rec_handle: dict[str, Any] | None = None
    pcap_handle: dict[str, Any] | None = None
    reset_note = ""
    # 执行前重置应用数据（可选）：清掉登录态/本地库/弹窗计数，保证用例之间状态隔离
    if payload.get("resetAppData") and package_name and udid:
        rc, out = app_root.shell(udid, f"pm clear {package_name}")
        reset_note = "已清空应用数据" if rc == 0 and "Success" in out else f"清空应用数据失败：{out[:120]}"
        app_events.publish(run_id, {"type": "log", "message": reset_note})
    # 录屏：adb screenrecord（Appium 自带录屏在 Android 16 上抛异常被吞）
    if udid:
        rec_handle = app_record.start_screenrecord(udid, run_id)
    # Root 抓包：仅 Root 模式且设备有 tcpdump 时启用
    if root_mode and udid and root_probe.get("tcpdump"):
        pcap_handle = app_record.start_tcpdump(udid, run_id)
    results: list[dict[str, Any]] = []
    screenshots: list[str] = []
    hierarchies: list[str] = []
    traces: list[str] = []
    logs: list[str] = []
    try:
        if mode == "Appium":
            endpoint = hub_url(payload) or "http://127.0.0.1:4723"
            if not server_ready(endpoint):
                raise RuntimeError(
                    f"Appium Server 未启动或不可达（{endpoint}）：请先执行 appium --port 4723，"
                    "或改用 Maestro 本地节点 / 云测机器执行；不会伪造通过"
                )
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
            first_started = step_started
            retry_count = max(0, min(int(float(raw.get("retry") or 0)), 3))
            attempts = 0
            baseline_info: dict[str, Any] = {}
            while True:
                attempts += 1
                real = mode == "Appium" and driver is not None
                maestro = mode == "Maestro"
                step_started = time.time()
                if step["keyword"] == "shell":
                    # shell 步骤由平台直接走 adb（Root 模式用 su -c），两个引擎都适用
                    command = str(step["args"].get("command") or "")
                    danger = app_root.dangerous_command(command)
                    if danger and str(step["args"].get("dangerous") or "").lower() not in {"true", "1", "yes"}:
                        status, error_step = "失败", f"危险命令（命中「{danger}」）需在 args 显式写 dangerous=true 确认后才执行"
                        screenshot = hierarchy = log = trace = ""
                    else:
                        rc, out = (app_root.root_shell(udid, command) if root_mode
                                   else app_root.shell(udid, command))
                        status = "通过" if rc == 0 else "失败"
                        error_step = "" if rc == 0 else f"shell 退出码 {rc}：{out[:300]}"
                        screenshot = hierarchy = trace = ""
                        log = app_media.write_text(run_id, f"step_{index:02d}_shell.log", f"$ {command}\n{out}\n")
                        _audit_shell(payload, run_id, command, rc, out, root_mode)
                    real = maestro = False
                elif step["keyword"] == "input" and _is_placeholder((step["args"] or {}).get("text")):
                    status, error_step = "失败", "输入值为占位符 {{TEST_VALUE}}，未填写真实测试数据；已阻止向设备输入"
                    screenshot = hierarchy = log = trace = ""
                    real = maestro = False
                elif step["keyword"] == "assert" and str(step["args"].get("layer") or "UI") not in {"UI", ""}:
                    # 非 UI 层断言由平台调度：日志读 logcat，接口走 HTTP，DB 走设备命令
                    status, error_step = _non_ui_assert(udid, step["args"], root_mode)
                    screenshot = hierarchy = log = trace = ""
                    real = maestro = False
                elif real:
                    status, error_step = _real_step(driver, step)
                elif maestro:
                    from .app_maestro_executor import execute_step

                    step["udid"] = device.get("udid") or payload.get("deviceUdid") or ""
                    status, error_step, screenshot, hierarchy, log, trace = execute_step(
                        str(device.get("nodeId") or ""), step, run_id, index,
                        package=package_name,
                    )
                else:
                    raise RuntimeError("真实 App 执行器未就绪")
                if real:
                    screenshot, hierarchy, log, trace = _capture_step_evidence(
                        driver, run_id, index, status, error_step, step, round(time.time() - step_started, 2))
                if status == "通过" or attempts > retry_count:
                    break
                app_events.publish(run_id, {
                    "type": "log",
                    "message": f"步骤 {index} 第 {attempts} 次失败，重试（共 {retry_count} 次）：{str(error_step)[:120]}",
                })
                time.sleep(0.8)
            elapsed = round(time.time() - first_started, 2)
            step_name = str(step["raw"])[:60] or f"步骤 {index}"
            duration = f"{elapsed:.1f}s"
            # 视觉基线比对：仅当该用例该步骤保存过基线且本步通过、有截图
            if real and status == "通过" and screenshot and payload.get("caseId"):
                try:
                    shot_path = app_media.file_path(run_id, f"step_{index:02d}.png")
                    bl = app_governance.find_baseline(str(payload.get("caseId")), index)
                    if bl and shot_path and shot_path.is_file():
                        cmp = app_governance.compare_baseline_pixels(bl, shot_path.read_bytes())
                        diff_url = ""
                        if cmp.get("diffBytes"):
                            diff_url = app_media.write_bytes(run_id, f"step_{index:02d}_diff.png", cmp["diffBytes"])
                        baseline_info = {
                            "baselineId": bl.get("id"), "matched": cmp.get("matched"),
                            "diffPercent": cmp.get("diffPercent"), "allowedPercent": cmp.get("allowedPercent"),
                            "note": cmp.get("note") or "", "diffUrl": diff_url, "skipped": bool(cmp.get("skipped")),
                        }
                        if cmp.get("matched") is False:
                            status = "失败"
                            error_step = cmp.get("note") or "视觉基线不一致"
                except Exception as exc:  # noqa: BLE001 —— 比对异常不影响执行结论
                    baseline_info = {"error": f"基线比对异常：{type(exc).__name__}: {exc}"}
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
                "attempts": attempts, "baseline": baseline_info,
            }
            results.append(result_step)
            run["steps"] = results
            run["progress"] = min(95, int(index / total * 90) + 5)
            run["updatedAtEpoch"] = time.time()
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
        video_note = ""
        pcap_url = ""
        pcap_note = ""
        try:
            video_url, video_note = app_record.stop_screenrecord(rec_handle)
        except Exception as exc:  # noqa: BLE001
            video_note = f"录屏收尾异常：{type(exc).__name__}: {exc}"
        try:
            pcap_url, pcap_note = app_record.stop_tcpdump(pcap_handle)
        except Exception as exc:  # noqa: BLE001
            pcap_note = f"抓包收尾异常：{type(exc).__name__}: {exc}"
        if driver:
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
    # Root 模式下顺手把应用私有数据目录清单留一份取证（databases / shared_prefs / files）
    root_app_data = ""
    if root_mode and package_name and udid:
        try:
            root_app_data = app_media.write_text(
                run_id, "root_app_data.txt", app_root.app_data(udid, package_name))
        except Exception:  # noqa: BLE001 —— 取证失败不影响执行结论
            root_app_data = ""
    root_evidence = {
        "requested": root_requested,
        "effective": root_mode,
        "uid": root_probe.get("uid") or "",
        "context": root_probe.get("context") or "",
        "tcpdump": bool(root_probe.get("tcpdump")),
        "reason": root_probe.get("reason") or "",
        "preflight": root_report,
        "appData": root_app_data,
    }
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
        "rootMode": root_mode,
        "updatedAtEpoch": time.time(),
        "evidence": {
            "screenshots": screenshots, "video": "video.mp4" if video_url else "",
            "videoUrl": video_url, "videoNote": video_note if not video_url else "",
            "hierarchy": hierarchies,
            "deviceLog": logs[0] if logs else "", "trace": traces[0] if traces else "",
            "adapter": mode, "compatibility": compatibility,
            "root": root_evidence,
            "network": {"pcapUrl": pcap_url, "note": pcap_note if not pcap_url else "",
                        "tcpdump": bool(root_probe.get("tcpdump"))},
            "resetAppData": reset_note,
            "note": ("Maestro 本地节点真实执行；截图与层级由 adb 采集"
                     if mode == "Maestro" else
                     "真实设备证据；接口 trace 仅覆盖 WebView performance 日志，原生流量见 network.pcap（Root 模式）"),
        },
    })
    store.put("appRuns", run_id, run)
    app_events.publish(run_id, {"type": "done", "message": f"执行{result}，共 {len(results)} 步", "run": run})
    return f"App 执行{result}：{run.get('flow')}（{mode}，{len(results)} 步）"
