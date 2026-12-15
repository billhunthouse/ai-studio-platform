"""App 执行设备目录：真机 + 模拟器 + 云测机器。

设备目录里同时保留三类设备：
- 真机：seed 中的 D-1~D-4，由设备池自行管理状态；
- 模拟器：Android emulator / iOS Simulator，仅当本机 adb / simctl 检测到实例时标在线；
  adb 不在 PATH 时回退 ADB_PATH / ANDROID_HOME / macOS 默认 SDK 路径；
- 云测机器：由 CLOUD_APPIUM_URL 指向云测 Appium Hub，未配置时如实标离线。

不伪造在线状态：没有 adb / 没有启动模拟器 / 没有配置云测地址时，设备仍会出现在
执行设备下拉框里（方便用户知道有这条通路），但状态为离线并给出补齐提示。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .store import store
from .subprocess_env import broker_free_env

# 执行设备类型（写入设备记录 kind 字段）
KIND_PHYSICAL = "真机"
KIND_EMULATOR = "模拟器"
KIND_CLOUD = "云测机器"

EMU_ANDROID_ID = "D-EMU-ANDROID"
EMU_IOS_ID = "D-EMU-IOS"
CLOUD_ANDROID_ID = "D-CLOUD-ANDROID"

CLOUD_URL_ENV = "CLOUD_APPIUM_URL"


def cloud_appium_url() -> str:
    return os.environ.get(CLOUD_URL_ENV, "").strip().rstrip("/")


def _adb_binary() -> str:
    """定位 adb：PATH → ADB_PATH → ANDROID_HOME/ANDROID_SDK_ROOT → macOS 默认 SDK 路径。

    Android Studio 安装的 adb 常常不在 PATH，只查 PATH 会把已在线的模拟器误判为离线。
    """
    found = shutil.which("adb")
    if found:
        return found
    explicit = os.environ.get("ADB_PATH", "").strip()
    if explicit and Path(explicit).is_file():
        return explicit
    roots = (
        os.environ.get("ANDROID_HOME", ""),
        os.environ.get("ANDROID_SDK_ROOT", ""),
        str(Path.home() / "Library" / "Android" / "sdk"),
    )
    for root in roots:
        if not root:
            continue
        candidate = Path(root) / "platform-tools" / "adb"
        if candidate.is_file():
            return str(candidate)
    return ""


def _adb_emu_ids() -> set[str]:
    adb = _adb_binary()
    if not adb:
        return set()
    try:
        out = subprocess.run(
            [adb, "devices"], capture_output=True, text=True, timeout=5,
            env=broker_free_env(),
        )
    except Exception:  # noqa: BLE001 —— 探测失败按「未检测到」处理
        return set()
    return {
        line.split("\t", 1)[0]
        for line in (out.stdout or "").splitlines()
        if "\tdevice" in line and line.strip().split("\t", 1)[0].startswith("emulator-")
    }


def _ios_simulator_online() -> bool:
    simctl = shutil.which("xcrun")
    if not simctl:
        return False
    try:
        out = subprocess.run(
            [simctl, "simctl", "list", "devices", "booted"],
            capture_output=True, text=True, timeout=5,
            env=broker_free_env(),
        )
    except Exception:  # noqa: BLE001
        return False
    text = out.stdout or ""
    return "Booted" in text and bool(re.search(r"iPhone|iPad", text, re.I))


def _defaults() -> list[dict[str, Any]]:
    android_online = bool(_adb_emu_ids())
    ios_online = _ios_simulator_online()
    cloud_url = cloud_appium_url()
    return [
        {
            "id": EMU_ANDROID_ID, "name": "Android 模拟器（emulator-5554）",
            "os": "Android 14", "resolution": "1080×2400", "kind": KIND_EMULATOR,
            "group": "模拟器", "platformName": "Android", "automationName": "UiAutomator2",
            "udid": "emulator-5554", "serverUrl": "",
            "status": "在线" if android_online else "离线", "occupancy": "空闲" if android_online else "-",
            "remark": ("已检测到 adb 模拟器，可直接执行" if android_online
                       else "未检测到 adb 模拟器：启动 Android Studio AVD 后执行 adb devices 确认"),
        },
        {
            "id": EMU_IOS_ID, "name": "iOS 模拟器（iPhone Simulator）",
            "os": "iOS 17", "resolution": "1179×2556", "kind": KIND_EMULATOR,
            "group": "模拟器", "platformName": "iOS", "automationName": "XCUITest",
            "udid": "booted", "serverUrl": "",
            "status": "在线" if ios_online else "离线", "occupancy": "空闲" if ios_online else "-",
            "remark": ("已检测到启动中的 iOS Simulator" if ios_online
                       else "未检测到 iOS Simulator：在 Xcode 中启动模拟器后重试"),
        },
        {
            "id": CLOUD_ANDROID_ID, "name": "云测机器（Android 云真机）",
            "os": "Android 13", "resolution": "1080×2340", "kind": KIND_CLOUD,
            "group": "云测机器", "platformName": "Android", "automationName": "UiAutomator2",
            "udid": "", "serverUrl": cloud_url,
            "cloudProvider": "自定义云测平台" if cloud_url else "",
            "status": "在线" if cloud_url else "离线", "occupancy": "空闲" if cloud_url else "-",
            "remark": (f"云测 Hub：{cloud_url}" if cloud_url
                       else f"未配置云测地址：设置 {CLOUD_URL_ENV} 为云测 Appium Hub 地址后可用"),
        },
    ]


def ensure_device_catalog() -> list[dict[str, Any]]:
    """补齐三类执行设备，并刷新模拟器/云测的真实在线状态。

    同时给每台设备打 ``source`` 标记，让前端能区分「演示数据」与「真实接入」：
    - ``node``：用户配对的本机节点设备（真正能跑）
    - ``emulator`` / ``cloud``：本机检测到或云测配置的通道
    - ``demo``：平台自带的演示设备（D-1~D-4），没有 nodeId，点了跑不了

    旧实现没有任何字段区分，用户看到 Pixel 7「在线」以为能跑，
    点了之后一直排队或失败。
    """
    devices = store.all("devices")
    by_id = {str(d.get("id")): d for d in devices}
    for default in _defaults():
        existing = by_id.get(str(default["id"]))
        if not existing:
            store.put("devices", str(default["id"]), dict(default))
            devices.append(dict(default))
            continue
        # 只刷新由本模块管理的动态字段，保留用户在设备池里对真机的改动
        patch = {
            "kind": default["kind"], "group": default["group"],
            "platformName": default["platformName"], "automationName": default["automationName"],
            "udid": default["udid"], "serverUrl": default["serverUrl"],
            "status": default["status"], "occupancy": default["occupancy"],
            "remark": default["remark"],
        }
        changed = any(existing.get(k) != v for k, v in patch.items())
        if changed:
            existing.update(patch)
            store.put("devices", str(default["id"]), existing)
    for item in devices:
        item.setdefault("kind", KIND_PHYSICAL)
        source = _device_source(item)
        demo = source == SOURCE_DEMO
        if item.get("source") != source or item.get("isDemo") != demo:
            item["source"] = source
            item["isDemo"] = demo
            store.put("devices", str(item.get("id")), item)
    return devices


SOURCE_NODE = "node"
SOURCE_EMULATOR = "emulator"
SOURCE_CLOUD = "cloud"
SOURCE_DEMO = "demo"


def _device_source(device: dict[str, Any]) -> str:
    """判定设备来源。有 nodeId 就是真实节点设备，优先级最高。"""
    if device.get("nodeId"):
        return SOURCE_NODE
    kind = str(device.get("kind") or "")
    if kind == KIND_EMULATOR:
        return SOURCE_EMULATOR
    if kind == KIND_CLOUD:
        return SOURCE_CLOUD
    return SOURCE_DEMO
