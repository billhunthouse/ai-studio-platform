"""执行期采集：adb 录屏（screenrecord）与 Root 抓包（tcpdump）。

为什么不用 Appium 的 start_recording_screen：Android 16 / ColorOS 上 uiautomator2 的
screenrecord 调用会抛 InvalidArgumentException 并被静默吞掉（2026-12-16 实测最新 run
evidence.video 为空）。改用 `adb shell screenrecord` 自己拉 mp4，结束统一落
`app_media.write_bytes(run_id, "video.mp4", ...)`。

tcpdump 只在 Root 模式下启用（需要 su）；抓到的 pcap 落 `network.pcap`，供后续用
tshark / Wireshark 分析。两个采集器都是「尽力而为」：失败只记原因，不影响执行结论。
"""
from __future__ import annotations

import subprocess
import time
from typing import Any

from . import app_devices, app_media
from .subprocess_env import broker_free_env

SCREENRECORD_LIMIT_SECONDS = 180


def _adb_bin() -> str:
    return app_devices._adb_binary() or ""


def start_screenrecord(udid: str, run_id: str) -> dict[str, Any] | None:
    """后台启动设备端 screenrecord；返回句柄（失败返回 None）。"""
    adb = _adb_bin()
    if not adb or not udid:
        return None
    remote = f"/sdcard/ast_rec_{run_id}.mp4"
    try:
        proc = subprocess.Popen(
            [adb, "-s", udid, "shell", "screenrecord", "--time-limit", str(SCREENRECORD_LIMIT_SECONDS),
             "--bit-rate", "4000000", remote],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=broker_free_env(),
        )
    except Exception:  # noqa: BLE001
        return None
    time.sleep(1.0)
    if proc.poll() is not None:
        return None  # 立即退出：设备不支持或被占用
    return {"udid": udid, "remote": remote, "proc": proc, "runId": run_id}


def stop_screenrecord(handle: dict[str, Any] | None) -> tuple[str, str]:
    """停止录屏并落盘；返回 (video_url, note)。note 为空表示成功。"""
    if not handle:
        return "", "未启动录屏"
    adb = _adb_bin()
    udid, remote, proc = handle["udid"], handle["remote"], handle["proc"]
    try:
        subprocess.run([adb, "-s", udid, "shell", "pkill", "-INT", "screenrecord"],
                       capture_output=True, timeout=10, env=broker_free_env())
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.wait(timeout=20)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    time.sleep(0.8)
    local = app_media.run_dir(handle["runId"]) / "_rec_tmp.mp4"
    try:
        subprocess.run([adb, "-s", udid, "pull", remote, str(local)],
                       capture_output=True, timeout=60, env=broker_free_env())
        data = local.read_bytes() if local.is_file() else b""
        if not data:
            return "", "设备未生成录屏文件（screenrecord 可能被系统中断）"
        url = app_media.write_bytes(handle["runId"], "video.mp4", data)
        return url, ""
    except Exception as exc:  # noqa: BLE001
        return "", f"录屏拉取失败：{type(exc).__name__}: {exc}"
    finally:
        try:
            local.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        try:
            subprocess.run([adb, "-s", udid, "shell", "rm", "-f", remote],
                           capture_output=True, timeout=10, env=broker_free_env())
        except Exception:  # noqa: BLE001
            pass


def start_tcpdump(udid: str, run_id: str) -> dict[str, Any] | None:
    """Root 模式下后台抓包（需要 su + /system/bin/tcpdump）。"""
    adb = _adb_bin()
    if not adb or not udid:
        return None
    remote = f"/data/local/tmp/ast_{run_id}.pcap"
    try:
        proc = subprocess.Popen(
            [adb, "-s", udid, "shell", f"su -c 'tcpdump -i any -s 0 -w {remote}'"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=broker_free_env(),
        )
    except Exception:  # noqa: BLE001
        return None
    time.sleep(1.2)
    if proc.poll() is not None:
        return None  # tcpdump 没起来
    return {"udid": udid, "remote": remote, "proc": proc, "runId": run_id}


def stop_tcpdump(handle: dict[str, Any] | None) -> tuple[str, str]:
    """停止抓包并拉回 pcap；返回 (pcap_url, note)。"""
    if not handle:
        return "", "未启动抓包"
    adb = _adb_bin()
    udid, remote, proc = handle["udid"], handle["remote"], handle["proc"]
    try:
        subprocess.run([adb, "-s", udid, "shell", "su -c 'pkill -INT tcpdump'"],
                       capture_output=True, timeout=10, env=broker_free_env())
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.wait(timeout=20)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    time.sleep(0.5)
    local = app_media.run_dir(handle["runId"]) / "_pcap_tmp.pcap"
    try:
        subprocess.run([adb, "-s", udid, "pull", remote, str(local)],
                       capture_output=True, timeout=60, env=broker_free_env())
        data = local.read_bytes() if local.is_file() else b""
        if not data:
            return "", "设备未生成 pcap 文件（tcpdump 可能权限不足或内核不支持）"
        url = app_media.write_bytes(handle["runId"], "network.pcap", data)
        return url, ""
    except Exception as exc:  # noqa: BLE001
        return "", f"抓包拉取失败：{type(exc).__name__}: {exc}"
    finally:
        try:
            local.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        try:
            subprocess.run([adb, "-s", udid, "shell", f"su -c 'rm -f {remote}'"],
                           capture_output=True, timeout=10, env=broker_free_env())
        except Exception:  # noqa: BLE001
            pass
