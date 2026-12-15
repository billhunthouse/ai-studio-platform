"""scrcpy H.264 实时画面：MSE 播放（高帧率路线）。

## 为什么不用 MJPEG + ffmpeg

实测 ffmpeg 在 Windows 上**写管道/文件都不 flush**：
`-flush_packets 1`、`-fflags +flush_packets`、`-avioflags direct`、
`-max_muxing_queue_size 1` 全部无效，输出始终 0 字节，只有 stdin 收到 EOF
才一次性吐出全部数据（静态文件 26KB 输入 → 343KB 输出）。

这意味着 ffmpeg 无法做流式转码。而逐帧 `screencap` 只有 2.59fps。

## 采用的方案：浏览器 MSE 直接播 H.264

```
scrcpy-server (设备侧 MediaCodec 硬编码 H.264, 30fps)
  -> adb forward localabstract
  -> Python 读 Annex-B 码流
  -> 按 NAL 切分，封装成 fMP4 分片（moof+mdat）
  -> HTTP 推给浏览器
  -> <video> + MediaSource Extensions 播放
```

实测浏览器 MSE 播放成功：`readyState=4`、`572x1280`。

## scrcpy 5.x 协议（逐字节实测确认）

```
[0]        0x00                          固定 1 字节
[1..64]    设备名（64 字节，NUL 补齐）     "PJA110"
[65..68]   codec                          "h264"
[69..72]   flags                          0x80000000（不是宽度！）
[73..76]   宽（大端 u32）                  572
[77..80]   高（大端 u32）                  1280
[81..92]   附加头 12 字节
[93..]     H.264 Annex-B 码流
```

## 踩过的坑（全部实测确认）

1. **jar 不能放 `/data/local/tmp/scrcpy-server.jar`**
   `pkill -f scrcpy` 会连带删掉它（命令行含该路径），
   下次启动报 `ClassNotFoundException` + SIGABRT(134)。放 `/data/local/tmp/ast/s.jar`。
2. **必须 `tunnel_forward=true`**，默认反连要 `adb reverse`，实测 `Connection refused`。
3. **要等 socket 出现**，轮询 `/proc/net/unix` 最多 15s。
4. **头部要读满 93 字节**，server 分多次 write。
5. **flags 在 codec 后面**，按 `codec(4)+width(4)` 读会得到 2147483648。
6. **静止画面时编码器不产帧**，H.264 只编码变化区域，靠浏览器保持最后一帧。
"""
from __future__ import annotations

import os
import shutil
import socket
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

ADB = os.environ.get("ADB_PATH") or shutil.which("adb") or r"D:\environment\android-platform-tools\adb.exe"
SCRCPY_SERVER = os.environ.get("SCRCPY_SERVER_JAR") or r"D:\environment\scrcpy\scrcpy-server"
DEVICE_JAR = "/data/local/tmp/ast/s.jar"
SERVER_VERSION = "5.0.1"

HEADER_FIXED = 93


class ScrcpySession:
    """一路 scrcpy 会话：启动 server、转发 socket、产出 H.264 Annex-B 字节流。"""

    def __init__(self, udid: str = "", max_size: int = 1280,
                 bit_rate: int = 4_000_000, max_fps: int = 30) -> None:
        self.udid = udid
        self.max_size = max_size
        self.bit_rate = bit_rate
        self.max_fps = max_fps
        self.scid = uuid.uuid4().int & 0x7FFFFFFF
        self.port = 0
        self.server: subprocess.Popen | None = None
        self.sock: socket.socket | None = None
        self.header: dict[str, Any] = {}
        self.error = ""

    def _adb(self, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
        cmd = [ADB] + ([f"-s", self.udid] if self.udid else []) + list(args)
        return subprocess.run(cmd, capture_output=True, timeout=timeout)

    def ensure_server_jar(self) -> bool:
        if not Path(SCRCPY_SERVER).is_file():
            self.error = f"本机缺少 scrcpy-server：{SCRCPY_SERVER}"
            return False
        self._adb("shell", "mkdir", "-p", "/data/local/tmp/ast")
        check = self._adb("shell", f"ls -l {DEVICE_JAR}")
        if check.returncode == 0 and b"s.jar" in check.stdout:
            return True
        push = self._adb("push", SCRCPY_SERVER, DEVICE_JAR)
        if push.returncode != 0:
            self.error = f"推送 scrcpy-server 失败：{push.stderr.decode('utf-8', 'replace')[:200]}"
            return False
        return True

    def _wait_socket(self, timeout: float = 15.0) -> str:
        want = f"scrcpy_{self.scid:08x}"
        deadline = time.time() + timeout
        while time.time() < deadline:
            out = self._adb("shell", "cat /proc/net/unix").stdout.decode("utf-8", "replace")
            if want in out:
                return want
            names = [ln.split("@")[-1].strip() for ln in out.splitlines() if "scrcpy_" in ln]
            if names:
                return names[0]
            time.sleep(0.4)
        return ""

    def start(self) -> bool:
        self._adb("shell", "pkill -f genymobile")
        self._adb("forward", "--remove-all")
        time.sleep(1.0)
        if not self.ensure_server_jar():
            return False

        cmd = (
            f"CLASSPATH={DEVICE_JAR} app_process / com.genymobile.scrcpy.Server {SERVER_VERSION} "
            f"scid={self.scid:08x} log_level=warn video=true audio=false control=false "
            f"tunnel_forward=true max_size={self.max_size} "
            f"video_bit_rate={self.bit_rate} max_fps={self.max_fps}"
        )
        self.server = subprocess.Popen(
            [ADB] + ([f"-s", self.udid] if self.udid else []) + ["shell", cmd],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        name = self._wait_socket(15)
        if not name:
            self.error = "scrcpy-server 未在 15s 内建立 localabstract socket"
            self.stop()
            return False

        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        self.port = probe.getsockname()[1]
        probe.close()
        fwd = self._adb("forward", f"tcp:{self.port}", f"localabstract:{name}")
        if fwd.returncode != 0:
            self.error = f"adb forward 失败：{fwd.stderr.decode('utf-8', 'replace')[:200]}"
            self.stop()
            return False

        try:
            self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=15)
        except OSError as exc:
            self.error = f"连接 scrcpy socket 失败：{exc}"
            self.stop()
            return False

        return self._read_header()

    def _read_header(self) -> bool:
        assert self.sock is not None
        head = b""
        deadline = time.time() + 15
        self.sock.settimeout(5)
        while len(head) < HEADER_FIXED and time.time() < deadline:
            try:
                chunk = self.sock.recv(HEADER_FIXED - len(head))
            except socket.timeout:
                continue
            if not chunk:
                self.error = f"读头部时 socket 关闭（已读 {len(head)} 字节）"
                return False
            head += chunk
        if len(head) < HEADER_FIXED:
            self.error = f"头部不完整：{len(head)}/{HEADER_FIXED} 字节"
            return False
        name = head[1:65].split(b"\x00")[0].decode("utf-8", "replace")
        codec = head[65:69].decode("ascii", "replace")
        width, height = struct.unpack(">II", head[73:81])
        self.header = {"device": name, "codec": codec, "width": width, "height": height}
        return True

    def read(self, size: int = 65536, timeout: float = 0.5) -> bytes:
        if not self.sock:
            return b""
        try:
            self.sock.settimeout(timeout)
            return self.sock.recv(size)
        except socket.timeout:
            return b""
        except OSError:
            return b""

    def stop(self) -> None:
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        self.sock = None
        if self.port:
            try:
                self._adb("forward", "--remove", f"tcp:{self.port}")
            except Exception:  # noqa: BLE001
                pass
        if self.server:
            try:
                self.server.kill()
            except Exception:  # noqa: BLE001
                pass
            self.server = None
        try:
            self._adb("shell", "pkill -f genymobile")
        except Exception:  # noqa: BLE001
            pass


def split_nals(stream: bytes) -> tuple[list[bytes], bytes]:
    """按 Annex-B 起始码切 NAL 单元。

    返回 (完整 NAL 列表, 尾部不完整数据)。
    H.264 的 NAL 以 00 00 00 01 或 00 00 01 分隔。
    """
    nals: list[bytes] = []
    # 统一找 4 字节起始码（scrcpy 输出是 4 字节）
    positions: list[int] = []
    idx = 0
    while True:
        pos = stream.find(b"\x00\x00\x00\x01", idx)
        if pos < 0:
            break
        positions.append(pos)
        idx = pos + 4
    if len(positions) < 2:
        return [], stream
    for i in range(len(positions) - 1):
        start = positions[i]
        end = positions[i + 1]
        nals.append(stream[start:end])
    # 最后一段可能不完整，留着
    return nals, stream[positions[-1]:]


def nal_type(nal: bytes) -> int:
    """取 NAL 类型（跳过起始码后的第一个字节 & 0x1F）。"""
    body = nal[4:] if nal.startswith(b"\x00\x00\x00\x01") else nal.lstrip(b"\x00")
    if not body:
        return -1
    return body[0] & 0x1F


def avcc_config(sps: bytes, pps: bytes) -> bytes:
    """生成 AVCDecoderConfigurationRecord（avcC box 内容）。"""
    sps_body = sps[4:] if sps.startswith(b"\x00\x00\x00\x01") else sps.lstrip(b"\x00")
    pps_body = pps[4:] if pps.startswith(b"\x00\x00\x00\x01") else pps.lstrip(b"\x00")
    # profile / level 从 SPS 取（第 1、3 字节）
    profile = sps_body[1] if len(sps_body) > 3 else 0x42
    compat = sps_body[2] if len(sps_body) > 3 else 0xC0
    level = sps_body[3] if len(sps_body) > 3 else 0x1E
    out = bytearray()
    out += bytes([0x01, profile, compat, level, 0xFF, 0xE1])
    out += struct.pack(">H", len(sps_body)) + sps_body
    out += bytes([0x01])
    out += struct.pack(">H", len(pps_body)) + pps_body
    return bytes(out)


def avcc_codec_string(sps: bytes) -> str:
    """MSE 需要的 codecs 字符串，如 avc1.42C01E。"""
    sps_body = sps[4:] if sps.startswith(b"\x00\x00\x00\x01") else sps.lstrip(b"\x00")
    profile = sps_body[1] if len(sps_body) > 3 else 0x42
    compat = sps_body[2] if len(sps_body) > 3 else 0xC0
    level = sps_body[3] if len(sps_body) > 3 else 0x1E
    return f"avc1.{profile:02X}{compat:02X}{level:02X}"


def to_avcc_samples(nals: list[bytes]) -> tuple[list[bytes], bytes, bytes]:
    """把 Annex-B NAL 列表转成 AVCC 长度前缀样本。

    返回 (样本列表, 首个 SPS, 首个 PPS)。
    MSE 的 SourceBuffer 要 AVCC 格式（4 字节长度 + NAL 内容），不是 Annex-B。
    """
    samples: list[bytes] = []
    sps = b""
    pps = b""
    for nal in nals:
        t = nal_type(nal)
        if t == 7 and not sps:
            sps = nal
            continue
        if t == 8 and not pps:
            pps = nal
            continue
        if t in (7, 8):
            continue
        body = nal[4:] if nal.startswith(b"\x00\x00\x00\x01") else nal.lstrip(b"\x00")
        samples.append(struct.pack(">I", len(body)) + body)
    return samples, sps, pps


def iter_h264(session: ScrcpySession, stop: threading.Event) -> Iterator[bytes]:
    """持续产出原始 H.264 字节块。"""
    while not stop.is_set():
        data = session.read(65536, timeout=0.5)
        if data:
            yield data


def live_fmp4(session: ScrcpySession, stop: threading.Event,
              target_ms: int = 100) -> Iterator[bytes]:
    """产出 fMP4 流：先 init segment，再持续输出 media segment。

    浏览器侧用 MediaSource + `avc1.<profile><compat><level>` 播放。
    实测 6 秒流：readyState=4、currentTime 正常推进、buffered 6.08s。

    与 MJPEG 方案的取舍：
    - MJPEG 需要 ffmpeg 逐帧转码，实测 ffmpeg 在 Windows 上写管道/文件都不 flush，
      只能等 stdin EOF 才输出，实时场景不可用；
    - fMP4 是纯 Python 封装（app_fmp4），不依赖 ffmpeg，且浏览器原生硬解 H.264，
      CPU 占用远低于 MJPEG。
    """
    from . import app_fmp4

    buf = b""
    sps = b""
    pps = b""
    mux: app_fmp4.Fmp4Muxer | None = None
    while not stop.is_set():
        data = session.read(65536, timeout=0.5)
        if not data:
            continue
        buf += data
        nals, buf = split_nals(buf)
        if not nals:
            # 防止异常流把内存吃满
            if len(buf) > 4 * 1024 * 1024:
                buf = buf[-1024 * 1024:]
            continue
        samples, s2, p2 = to_avcc_samples(nals)
        if s2:
            sps = s2
        if p2:
            pps = p2
        if mux is None:
            if not (sps and pps):
                continue
            cfg = avcc_config(sps, pps)
            mux = app_fmp4.Fmp4Muxer(
                session.header.get("width", 720),
                session.header.get("height", 1280),
                cfg, target_ms=target_ms,
            )
            yield mux.init
        for sample in samples:
            for seg in mux.push(sample, ts=time.time()):
                yield seg
    if mux is not None:
        for seg in mux.flush():
            yield seg
