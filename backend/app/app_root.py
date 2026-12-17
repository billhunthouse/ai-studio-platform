"""Root 模式：设备 root 探测、执行前预检、root shell 步骤、应用私有数据取证。

真机拿到 root（KernelSU / Magisk）之后，App 自动化比普通 adb shell 多出的能力：

1. 执行前预检一次搞定：关动画、常亮、解锁、禁 ColorOS OTA 弹窗、停 Maestro 占用、
   补 io.appium.settings 的定位权限（普通 adb 要人工点弹窗，见 HANDOFF §0.6）；
2. `shell` 步骤：直接以 root 执行任意设备命令（清理应用数据、改 settings、读 /proc、抓包前准备），
   两个引擎（Maestro / Appium）都走同一条通道；
3. 应用私有数据取证：root 能读 `/data/data/<pkg>/databases`、`shared_prefs`，
   用来核对登录态、缓存、本地词库是否落盘；
4. 抓包：`/system/bin/tcpdump` 存在时可直接抓明文流量。

普通（非 root）设备上这些能力都退化成普通 adb shell，`probe` 会如实返回不可用。
"""
from __future__ import annotations

import base64
import secrets
import subprocess
import time
from typing import Any

from . import app_devices
from .subprocess_env import broker_free_env

_CACHE: dict[str, dict[str, Any]] = {}
CACHE_TTL = 10.0

# ColorOS 上会挡在 App 前面的系统包：系统更新（OTA / COTA）
OTA_PACKAGES = ("com.oplus.ota", "com.oplus.cota")


def _adb(udid: str, args: list[str], timeout: float = 15.0) -> tuple[int, str]:
    adb = app_devices._adb_binary()
    if not adb:
        return 127, "adb 不存在"
    try:
        proc = subprocess.run([adb, "-s", udid, *args], capture_output=True,
                              timeout=timeout, env=broker_free_env())
    except Exception as exc:  # noqa: BLE001 —— 超时/设备掉线都如实返回
        return 124, f"{type(exc).__name__}: {exc}"
    out = (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")
    return proc.returncode, out.strip()


def shell(udid: str, command: str, timeout: float = 20.0) -> tuple[int, str]:
    """普通 adb shell 执行（uid=2000 shell）。"""
    return _adb(udid, ["shell", command], timeout)


def root_shell(udid: str, command: str, timeout: float = 20.0) -> tuple[int, str]:
    """以 root 执行一条命令（su -c）。

    命令先 base64 落到 /data/local/tmp 的脚本再执行，避免 `adb shell` 拼接时
    引号/管道/换行被吃掉；执行完删脚本。
    """
    script = f"/data/local/tmp/.ast_root_{secrets.token_hex(4)}.sh"
    payload = base64.b64encode(str(command or "").encode("utf-8")).decode("ascii")
    rc, out = _adb(udid, ["shell", f"echo {payload} | base64 -d > {script} && chmod 755 {script}"], timeout)
    if rc != 0:
        return rc, out
    try:
        rc, out = _adb(udid, ["shell", f"su -c sh {script}"], timeout)
    finally:
        _adb(udid, ["shell", f"rm -f {script}"], 5)
    return rc, out


def probe(udid: str, force: bool = False) -> dict[str, Any]:
    """探测设备 root 能力；结果缓存 10 秒（设备池每次刷新都会问一遍）。"""
    now = time.time()
    cached = _CACHE.get(udid)
    if cached and not force and now - float(cached.get("at") or 0) < CACHE_TTL:
        return cached
    info: dict[str, Any] = {
        "udid": udid, "available": False, "uid": "", "context": "",
        "tcpdump": False, "reason": "", "at": now,
    }
    if not udid:
        info["reason"] = "设备缺少 UDID"
        _CACHE[udid] = info
        return info
    rc, out = _adb(udid, ["shell", "su -c id"], timeout=8)
    if rc != 0 or "uid=0" not in out:
        info["reason"] = f"su -c id 失败（rc={rc}）：{out[:160] or '无输出'}"
        _CACHE[udid] = info
        return info
    info["available"] = True
    info["uid"] = "uid=0(root)"
    info["context"] = out.split("context=", 1)[1].strip() if "context=" in out else ""
    rc2, out2 = _adb(udid, ["shell", "su -c 'ls /system/bin/tcpdump /system/xbin/tcpdump 2>/dev/null'"], timeout=6)
    # 两个路径只存在一个时 ls 返回非 0，只要输出里有路径就算有
    info["tcpdump"] = bool(out2.strip())
    _CACHE[udid] = info
    return info


def root_state(udid: str, connected: bool | None = None) -> dict[str, Any]:
    """综合「adb 有没有看到这台设备」与「su 能不能用」给出 root 状态。

    状态机：
    - ``available``     adb 在线且 ``su -c id`` 返回 uid=0
    - ``no-root``       adb 在线但拿不到 root（附 su 失败原因）
    - ``disconnected``  adb 看不到设备（没插 / 没授权 / 掉线）
    - ``unknown``       设备没有 UDID，无从判断
    """
    if not udid:
        return {"state": "unknown", "available": False, "connected": False,
                "reason": "设备缺少 UDID，无法判断连接与 root"}
    if connected is None:
        # 延迟导入：app_executor 在模块顶层 import 了本模块，避免循环依赖
        from . import app_executor

        connected = udid in app_executor.adb_udids()
    if not connected:
        return {"state": "disconnected", "available": False, "connected": False,
                "reason": f"adb 未发现设备 {udid}：检查 USB 连接与调试授权"}
    info = probe(udid)
    if info.get("available"):
        return {**info, "state": "available", "available": True, "connected": True, "reason": ""}
    return {**info, "state": "no-root", "available": False, "connected": True,
            "reason": info.get("reason") or "su 不可用"}


def preflight(udid: str) -> list[dict[str, Any]]:
    """Root 模式执行前预检：把会打断自动化的系统因素一次性清掉。

    返回每条动作的结果，写入 run.evidence.root.preflight，失败项如实保留。
    """
    actions: list[tuple[str, str]] = [
        ("关窗口动画", "settings put global window_animation_scale 0"),
        ("关过渡动画", "settings put global transition_animation_scale 0"),
        ("关动画时长缩放", "settings put global animator_duration_scale 0"),
        ("屏幕常亮超时", "settings put system screen_off_timeout 2147483647"),
        ("插电常亮", "settings put global stay_on_while_plugged_in 7"),
        ("唤醒屏幕", "input keyevent KEYCODE_WAKEUP"),
        ("解除锁屏", "wm dismiss-keyguard"),
        ("停掉常驻 Maestro 占用 UiAutomation", "am force-stop dev.mobile.maestro"),
        ("补 io.appium.settings 定位权限",
         "pm grant io.appium.settings android.permission.ACCESS_FINE_LOCATION 2>/dev/null; "
         "pm grant io.appium.settings android.permission.ACCESS_COARSE_LOCATION 2>/dev/null; "
         "appops set io.appium.settings android:fine_location allow 2>/dev/null; "
         "appops set io.appium.settings android:coarse_location allow 2>/dev/null; true"),
    ]
    for pkg in OTA_PACKAGES:
        actions.append((f"禁用系统更新弹窗包 {pkg}", f"pm disable-user --user 0 {pkg}"))
    out: list[dict[str, Any]] = []
    for name, command in actions:
        rc, text = root_shell(udid, command)
        ok = rc == 0 and "Exception" not in text and "Error" not in text
        out.append({"action": name, "ok": ok, "rc": rc, "detail": text[:200]})
    return out


def app_data(udid: str, package: str) -> str:
    """读取应用私有数据目录清单（databases / shared_prefs），用于执行后取证。"""
    if not package:
        return "未指定包名，跳过应用数据取证"
    command = (f"ls -la /data/data/{package}/databases /data/data/{package}/shared_prefs "
               f"/data/data/{package}/files 2>&1")
    rc, out = root_shell(udid, command)
    return f"$ {command}\n[rc={rc}]\n{out}\n"


# 危险命令：命中即要求步骤显式写 args.dangerous=true 才执行（防误删数据/变砖）
DANGEROUS_PATTERNS = (
    "rm -rf", "rm -r", "mkfs", "dd if=", "reboot", "shutdown", "pm uninstall",
    "pm clear", "svc power", "svc wifi", "wipe", "format ", "chmod 777 /",
    "> /system", "> /data/system",
)


def dangerous_command(command: str) -> str:
    """命中危险命令返回命中的模式，否则返回空串。"""
    text = " ".join(str(command or "").split()).lower()
    for pattern in DANGEROUS_PATTERNS:
        if pattern in text:
            return pattern.strip()
    return ""


def logcat(udid: str, lines: int = 500) -> tuple[int, str]:
    """取设备最近 N 行 logcat（普通 adb shell 即可，不需要 root）。"""
    return _adb(udid, ["logcat", "-d", "-t", str(int(lines))], timeout=15)
