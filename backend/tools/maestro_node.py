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


def run_cmd(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """统一按字节捕获再解码。

    坑：Windows 下 Maestro / adb 输出含中文（设备名、断言失败原因），
    用 text=True 会按 GBK 解码直接抛 UnicodeDecodeError，把「步骤失败」
    变成「执行异常」。必须拿 bytes 再 utf-8 宽松解码。
    """
    proc = subprocess.run(args, capture_output=True, timeout=timeout)
    return subprocess.CompletedProcess(
        args, proc.returncode,
        proc.stdout.decode("utf-8", "replace"),
        proc.stderr.decode("utf-8", "replace"),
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
    return proc.stdout.decode("utf-8", errors="replace")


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
    node_id = config["nodeId"]
    print(f"本地节点运行中：{node_id}；Ctrl+C 停止")
    while True:
        try:
            request(config, "POST", f"/app/nodes/{node_id}/heartbeat", {
                "os": "Android", "resolution": device_resolution(adb_path(), config.get("udid", "")) if adb_path() else "",
                "capabilities": ["Maestro", "adb", "screenshot", "hierarchy", "tap", "input", "assert"],
                "remark": "本地助手心跳正常",
            })
            command = request(config, "GET", f"/app/nodes/{node_id}/commands")
            if command:
                try:
                    result = execute(config, command)
                except Exception as exc:  # noqa: BLE001 - 上报失败而不是让节点退出
                    result = {"status": "失败", "error": f"{type(exc).__name__}: {exc}", "artifacts": {}}
                request(config, "POST", f"/app/nodes/{node_id}/commands/{command['id']}/result", result)
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001 - 网络抖动时继续心跳
            print(f"连接平台失败：{exc}", file=sys.stderr)
        time.sleep(2)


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
