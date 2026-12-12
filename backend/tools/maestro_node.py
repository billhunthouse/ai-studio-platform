#!/usr/bin/env python3
"""AI 测试平台 Maestro 本地节点助手（Mac Intel + Android 7+）。

仅使用 Python 标准库。平台通过一次性接入码配对，助手主动外连并轮询命令。
用法：
  python3 maestro_node.py doctor
  python3 maestro_node.py pair --server http://localhost:8000 --code ABC123 --name "我的 Pixel"
  python3 maestro_node.py run
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CONFIG = Path.home() / ".config" / "ai-test-platform" / "maestro-node.json"


def load_config() -> dict[str, Any]:
    if not CONFIG.is_file():
        raise SystemExit(f"尚未配对，请先运行 pair；配置文件：{CONFIG}")
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def request(config: dict[str, Any], method: str, path: str, body: Any = None, token: str = "") -> Any:
    url = str(config["server"]).rstrip("/") + "/api/v1" + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    auth = token or config.get("token", "")
    if auth:
        headers["Authorization"] = f"Bearer {auth}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"平台请求失败 {exc.code}：{detail}") from exc
    if payload.get("code") != 0:
        raise SystemExit(f"平台返回错误：{payload.get('message')}")
    return payload.get("data")


def _decode(raw: bytes) -> str:
    """Maestro / adb 输出解码。

    Windows 上 Maestro CLI（JVM，file.encoding 跟随系统）输出的是 **GBK**，
    不是 UTF-8。实测 ``maestro hierarchy`` 的 JSON 在 position 7184 处出现
    0xc0 字节，按 utf-8 解码直接 UnicodeDecodeError；强行 replace 会把
    中文变成「?」，层级里的「播客/语料/创建」全丢，断言与证据都失真。

    顺序：UTF-8（严格）→ GBK（严格）→ UTF-8 宽松兜底。
    先试 UTF-8 是因为 Linux/macOS 与多数 CI 环境输出就是 UTF-8。
    """
    if not raw:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("gbk")
    except UnicodeDecodeError:
        return raw.decode("utf-8", "replace")


def run_cmd(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """统一按字节捕获再解码（见 _decode 的编码说明）。"""
    proc = subprocess.run(args, capture_output=True, timeout=timeout)
    return subprocess.CompletedProcess(
        args, proc.returncode, _decode(proc.stdout), _decode(proc.stderr),
    )


def adb_path() -> str:
    candidates = [os.environ.get("ADB_PATH", ""), shutil.which("adb") or "",
                  str(Path.home() / "Library/Android/sdk/platform-tools/adb")]
    return next((item for item in candidates if item and Path(item).is_file()), "")


def maestro_path() -> str:
    """定位 Maestro 可执行文件。

    坑：Windows 上 Maestro 是 maestro.bat（不是无扩展名的 maestro），
    shutil.which("maestro") 在未加 PATH 时返回空；只查 ~/.maestro/bin/maestro
    会让 doctor 一直 ready=false，节点执行 run_step 直接抛「未找到 Maestro CLI」。
    """
    home = Path.home()
    candidates = [
        os.environ.get("MAESTRO_PATH", ""),
        shutil.which("maestro") or "",
        shutil.which("maestro.bat") or "",
        str(home / ".maestro" / "bin" / "maestro"),
        str(home / ".maestro" / "bin" / "maestro.bat"),
        r"D:\environment\maestro\bin\maestro.bat",
        r"D:\environment\maestro\bin\maestro",
        "/usr/local/bin/maestro",
        "/opt/homebrew/bin/maestro",
    ]
    return next((item for item in candidates if item and Path(item).is_file()), "")


def device_resolution(adb: str, udid: str) -> str:
    try:
        out = run_cmd([adb, "-s", udid, "shell", "wm", "size"]).stdout
        found = re.search(r"(\d+)x(\d+)", out)
        return f"{found.group(1)}×{found.group(2)}" if found else ""
    except Exception:
        return ""


def screenshot(adb: str, udid: str) -> dict[str, Any]:
    proc = subprocess.run([adb, "-s", udid, "exec-out", "screencap", "-p"],
                          capture_output=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace") or "adb 截图失败")
    return {"name": "screenshot.png", "contentBase64": base64.b64encode(proc.stdout).decode("ascii")}


def hierarchy(adb: str, udid: str) -> str:
    remote = "/sdcard/ast-window.xml"
    run_cmd([adb, "-s", udid, "shell", "uiautomator", "dump", remote])
    proc = subprocess.run([adb, "-s", udid, "exec-out", "cat", remote], capture_output=True, timeout=30)
    run_cmd([adb, "-s", udid, "shell", "rm", "-f", remote])
    # adb 把 XML 按字节透传，设备端是 UTF-8；这里必须显式解码，
    # 直接 .decode("utf-8","replace") 遇 OPPO 机型混入的 GBK 通知文案会丢字。
    return _decode(proc.stdout)


def coords(value: str) -> tuple[int, int]:
    found = re.findall(r"-?\d+", str(value or ""))[:2]
    if len(found) != 2:
        raise ValueError(f"坐标格式不正确：{value}")
    return int(found[0]), int(found[1])


def execute(config: dict[str, Any], command: dict[str, Any]) -> dict[str, Any]:
    kind = command["type"]
    payload = command.get("payload") or {}
    udid = str(payload.get("udid") or config.get("udid") or "")
    adb = adb_path()
    if not adb:
        raise RuntimeError("未找到 adb，请设置 ANDROID_HOME 或 ADB_PATH")
    artifacts: dict[str, Any] = {}
    started = time.time()
    if kind == "screenshot":
        artifacts["screenshot"] = screenshot(adb, udid)
    elif kind == "hierarchy":
        artifacts["hierarchy"] = {"text": hierarchy(adb, udid)}
    elif kind == "click":
        x, y = coords(str(payload.get("value") or ""))
        run_cmd([adb, "-s", udid, "shell", "input", "tap", str(x), str(y)])
    elif kind == "input":
        x, y = coords(str(payload.get("value") or ""))
        text = str(payload.get("text") or "").replace(" ", "%s")
        run_cmd([adb, "-s", udid, "shell", "input", "tap", str(x), str(y)])
        run_cmd([adb, "-s", udid, "shell", "input", "text", shlex.quote(text)])
    elif kind == "swipe":
        x1, y1 = coords(str(payload.get("from") or ""))
        x2, y2 = coords(str(payload.get("to") or ""))
        try:
            dur = max(50, min(int(payload.get("duration") or 300), 5000))
        except (TypeError, ValueError):
            dur = 300
        run_cmd([adb, "-s", udid, "shell", "input", "swipe",
                 str(x1), str(y1), str(x2), str(y2), str(dur)])
    elif kind == "key":
        # 面板的「返回/主页/回车」按钮：只接受白名单键名，避免任意 keyevent 注入
        allowed = {
            "back": "KEYCODE_BACK", "home": "KEYCODE_HOME", "enter": "KEYCODE_ENTER",
            "menu": "KEYCODE_MENU", "app_switch": "KEYCODE_APP_SWITCH",
            "wakeup": "KEYCODE_WAKEUP", "power": "KEYCODE_POWER",
            "delete": "KEYCODE_DEL", "tab": "KEYCODE_TAB",
            "volume_up": "KEYCODE_VOLUME_UP", "volume_down": "KEYCODE_VOLUME_DOWN",
        }
        name = str(payload.get("code") or "").strip().lower()
        if name not in allowed:
            raise ValueError(f"不支持的按键：{payload.get('code')}；可用：{', '.join(sorted(allowed))}")
        run_cmd([adb, "-s", udid, "shell", "input", "keyevent", allowed[name]])
    elif kind == "assert":
        xml = hierarchy(adb, udid)
        expected = str(payload.get("expected") or "")
        ok = (expected[3:] in xml) if expected.startswith("id=") else (expected in xml)
        artifacts["hierarchy"] = {"text": xml}
        return {"status": "通过" if ok else "失败", "error": "" if ok else f"页面未出现预期内容：{expected}",
                "durationMs": int((time.time() - started) * 1000), "artifacts": artifacts}
    elif kind == "run_step":
        maestro = maestro_path()
        if not maestro:
            raise RuntimeError("未找到 Maestro CLI，请安装后设置 MAESTRO_PATH 或加入 PATH")
        with tempfile.TemporaryDirectory(prefix="ast-maestro-") as tmp:
            flow = Path(tmp) / "flow.yaml"
            flow.write_text(str(payload.get("yaml") or ""), encoding="utf-8")
            # --no-reinstall-driver 是硬要求：不带的话 Maestro 每次执行都重装
            # driver + server 两个 APK，OPPO/ColorOS 会弹「继续安装」安全确认框，
            # 而该页「继续安装」是自绘按钮、uiautomator 抓不到 bounds，
            # 只能人肉点，导致每次平台执行都卡到 180s 命令超时。
            args = [maestro, "--no-ansi", "test", "--no-reinstall-driver",
                    str(flow), "--platform=android", "--format", "junit",
                    "--output", str(Path(tmp) / "junit.xml")]
            if udid:
                args.extend(["--device", udid])
            proc = run_cmd(args, timeout=220)
            output = (proc.stdout or "") + (proc.stderr or "")
            artifacts["log"] = {"text": output}
            artifacts["screenshot"] = screenshot(adb, udid)
            artifacts["hierarchy"] = {"text": hierarchy(adb, udid)}
            return {"status": "通过" if proc.returncode == 0 else "失败",
                    "error": "" if proc.returncode == 0 else output[-2000:], "output": output,
                    "durationMs": int((time.time() - started) * 1000), "artifacts": artifacts}
    else:
        raise ValueError(f"未知命令：{kind}")
    return {"status": "通过", "error": "", "durationMs": int((time.time() - started) * 1000), "artifacts": artifacts}


def doctor() -> dict[str, Any]:
    adb = adb_path()
    # 原生通道只要 java + maestro + adb 齐备即可，不限定 macOS Intel。
    # 保留 macIntel 字段供历史脚本参考，但不计入 ready（Windows/Linux 同样可用）。
    checks = {
        "java": bool(shutil.which("java")),
        "maestro": bool(maestro_path()),
        "adb": bool(adb),
    }
    devices: list[str] = []
    if adb:
        out = run_cmd([adb, "devices"]).stdout
        devices = [line.split("\t")[0] for line in out.splitlines()[1:] if "\tdevice" in line]
    return {
        "architecture": platform.machine(),
        "os": platform.platform(),
        "macIntel": sys.platform == "darwin" and platform.machine() == "x86_64",
        "checks": checks,
        "devices": devices,
        "ready": all(checks.values()) and bool(devices),
    }


def pair(args: argparse.Namespace) -> None:
    result = request({"server": args.server}, "POST", "/app/nodes/pair", {
        "code": args.code, "name": args.name, "udid": args.udid,
        "os": "Android", "platform": "Android", "resolution": device_resolution(adb_path(), args.udid) if adb_path() else "",
        "kind": "模拟器" if args.udid.startswith("emulator-") else "真机",
        "capabilities": ["Maestro", "adb", "screenshot", "hierarchy", "tap", "input", "assert"],
    })
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({"server": args.server.rstrip("/"), **result}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(CONFIG, 0o600)
    print(f"配对成功：{result['device']['name']}（{result['deviceId'] if 'deviceId' in result else result['device']['id']}）")
    print(f"配置已保存：{CONFIG}")


def run_node(config: dict[str, Any]) -> None:
    """节点主循环：自适应轮询。

    固定 sleep 2s 会让每条命令平均多等 1s（最坏 2s），设备面板实时画面
    直接退化成 0.4fps。改为：
    - 刚处理过命令 -> 立刻继续领（面板连发时能跑满抓帧速度）；
    - 连续空闲 -> 逐步退到 1.5s（省 CPU 与请求）；
    - 心跳每 10 轮发一次（HEARTBEAT_TTL 是 45s，足够）。
    """
    node_id = config["nodeId"]
    print(f"本地节点运行中：{node_id}；Ctrl+C 停止")
    idle_rounds = 0
    beat = 0
    while True:
        try:
            if beat <= 0:
                request(config, "POST", f"/app/nodes/{node_id}/heartbeat", {
                    "os": "Android",
                    "resolution": device_resolution(adb_path(), config.get("udid", "")) if adb_path() else "",
                    "capabilities": ["Maestro", "adb", "screenshot", "hierarchy", "tap", "input", "assert"],
                    "remark": "本地助手心跳正常",
                })
                beat = 10
            beat -= 1
            command = request(config, "GET", f"/app/nodes/{node_id}/commands?wait=2")
            if command:
                idle_rounds = 0
                try:
                    result = execute(config, command)
                except Exception as exc:  # noqa: BLE001 - 上报失败而不是让节点退出
                    result = {"status": "失败", "error": f"{type(exc).__name__}: {exc}", "artifacts": {}}
                request(config, "POST", f"/app/nodes/{node_id}/commands/{command['id']}/result", result)
                continue  # 连续命令不等待，面板连发时才能跑满帧率
            idle_rounds += 1
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001 - 网络抖动时继续心跳
            print(f"连接平台失败：{exc}", file=sys.stderr)
            idle_rounds += 1
        # 空闲退避：0.15s -> 0.4s -> 0.8s -> 1.5s
        if idle_rounds <= 1:
            time.sleep(0.15)
        elif idle_rounds <= 3:
            time.sleep(0.4)
        elif idle_rounds <= 8:
            time.sleep(0.8)
        else:
            time.sleep(1.5)


def main() -> None:
    parser = argparse.ArgumentParser(description="AI 测试平台 Maestro 本地节点")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("doctor")
    p = sub.add_parser("pair")
    p.add_argument("--server", required=True)
    p.add_argument("--code", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--udid", default="")
    sub.add_parser("run")
    args = parser.parse_args()
    if args.action == "doctor":
        print(json.dumps(doctor(), ensure_ascii=False, indent=2))
    elif args.action == "pair":
        pair(args)
    else:
        run_node(load_config())


if __name__ == "__main__":
    main()
