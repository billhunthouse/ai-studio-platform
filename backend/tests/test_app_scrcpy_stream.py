"""scrcpy H.264 实时画面（fMP4 + MSE）回归测试。

对应 2026-12-12 实测确认的关键结论：

1. **scrcpy 5.x 协议头是 93 字节**，且 `codec` 后面是 4 字节 flags(0x80000000)
   再才是 width/height。按 `codec(4)+width(4)` 读会得到 2147483648。
2. **jar 不能放 `/data/local/tmp/scrcpy-server.jar`**：
   `pkill -f scrcpy` 会连带删掉（命令行含该路径），
   下次启动报 ClassNotFoundException + SIGABRT(134)。必须放子目录。
3. **必须 tunnel_forward=true**：默认反连要 adb reverse，实测 Connection refused。
4. **ffmpeg 在 Windows 上写管道/文件都不 flush**：
   `-flush_packets 1` / `+flush_packets` / `avioflags direct` 全无效，
   只有 stdin EOF 才一次性输出。所以不能用 ffmpeg 做流式 MJPEG 转码。
5. **fMP4 必须是 AVCC 格式**（4 字节长度 + NAL），不是 Annex-B。
6. **ASTMETA 帧是 7 字节 magic**（不是 8），前端按 offset 7 读长度。
"""
from __future__ import annotations

import importlib.util
import struct
from pathlib import Path

import pytest

from app import app_fmp4, app_scrcpy


# ---------------- 协议头解析 ----------------
def test_header_constants():
    """93 = 1 + 64 + 4 + 4 + 4 + 12，改这里必须同步改 _read_header。"""
    assert app_scrcpy.HEADER_FIXED == 93


def test_nal_type_parsing():
    """NAL 类型取起始码后第一个字节 & 0x1F。"""
    assert app_scrcpy.nal_type(b"\x00\x00\x00\x01\x67rest") == 7   # SPS
    assert app_scrcpy.nal_type(b"\x00\x00\x00\x01\x68rest") == 8   # PPS
    assert app_scrcpy.nal_type(b"\x00\x00\x00\x01\x65rest") == 5   # IDR
    assert app_scrcpy.nal_type(b"\x00\x00\x00\x01\x41rest") == 1   # non-IDR


def test_split_nals_keeps_tail():
    """切 NAL 时必须保留不完整的尾部，否则下一块数据会丢起始码。"""
    stream = b"\x00\x00\x00\x01\x67aaa\x00\x00\x00\x01\x68bbb\x00\x00\x00\x01\x65cc"
    nals, tail = app_scrcpy.split_nals(stream)
    assert len(nals) == 2
    assert app_scrcpy.nal_type(nals[0]) == 7
    assert app_scrcpy.nal_type(nals[1]) == 8
    assert tail.startswith(b"\x00\x00\x00\x01\x65")


def test_split_nals_needs_two_start_codes():
    """只有一个起始码时无法判断边界，全部留在 tail。"""
    nals, tail = app_scrcpy.split_nals(b"\x00\x00\x00\x01\x67abc")
    assert nals == []
    assert tail == b"\x00\x00\x00\x01\x67abc"


def test_avcc_config_structure():
    """avcC 结构：version(1) profile compat level + 0xFF + 0xE1 + len + sps + 1 + len + pps。"""
    sps = b"\x00\x00\x00\x01\x67\x64\x00\x20\xac"
    pps = b"\x00\x00\x00\x01\x68\xee\x06\xf2"
    cfg = app_scrcpy.avcc_config(sps, pps)
    assert cfg[0] == 0x01
    assert cfg[1] == 0x64          # profile 来自 SPS
    assert cfg[4] == 0xFF
    assert cfg[5] == 0xE1
    sps_len = struct.unpack(">H", cfg[6:8])[0]
    assert sps_len == len(sps) - 4
    pps_count_at = 8 + sps_len
    assert cfg[pps_count_at] == 0x01
    pps_len = struct.unpack(">H", cfg[pps_count_at + 1:pps_count_at + 3])[0]
    assert pps_len == len(pps) - 4


def test_codec_string_matches_real_device():
    """实测一加 PJA110 是 avc1.640020，MSE 必须拿到同样的串。"""
    sps = b"\x00\x00\x00\x01\x67\x64\x00\x20\xac"
    assert app_scrcpy.avcc_codec_string(sps) == "avc1.640020"


def test_to_avcc_samples_uses_length_prefix():
    """MSE 要 AVCC（4 字节长度前缀），不是 Annex-B。"""
    nals = [
        b"\x00\x00\x00\x01\x67" + b"\xaa" * 4,   # SPS，应被抽走
        b"\x00\x00\x00\x01\x68" + b"\xbb" * 4,   # PPS，应被抽走
        b"\x00\x00\x00\x01\x65" + b"\xcc" * 6,   # IDR
    ]
    samples, sps, pps = app_scrcpy.to_avcc_samples(nals)
    assert len(samples) == 1
    assert sps and pps
    assert samples[0][:4] == struct.pack(">I", 7)   # 1 + 6 字节 body
    assert not samples[0].startswith(b"\x00\x00\x00\x01")


# ---------------- fMP4 封装 ----------------
def test_init_segment_has_required_boxes():
    """init segment 必须含 ftyp/moov/mvhd/trak/mdia/avc1/avcC/mvex。"""
    avcc = b"\x01\x64\x00\x20\xff\xe1" + b"\x00" * 20
    init = app_fmp4.init_segment(572, 1280, avcc)
    for box in (b"ftyp", b"moov", b"mvhd", b"trak", b"tkhd", b"mdia",
                b"mdhd", b"hdlr", b"minf", b"stbl", b"avc1", b"avcC", b"mvex", b"trex"):
        assert box in init, f"缺少 {box!r}"
    assert init.startswith(struct.pack(">I", len(init) - 24) + b"ftyp") or b"ftyp" in init[:32]


def test_init_segment_width_height_in_tkhd():
    """tkhd 里的宽高是 16.16 定点数。"""
    avcc = b"\x01\x64\x00\x20\xff\xe1" + b"\x00" * 20
    init = app_fmp4.init_segment(572, 1280, avcc)
    # tkhd 末尾两个 32 位是 width/height
    assert struct.pack(">I", 572 << 16) in init
    assert struct.pack(">I", 1280 << 16) in init


def test_media_segment_structure():
    """分片 = moof(mfhd+traf(tfhd+tfdt+trun)) + mdat。"""
    samples = [struct.pack(">I", 5) + b"abcde", struct.pack(">I", 3) + b"xyz"]
    seg = app_fmp4.media_segment(samples, 0, [33, 33], seq=1)
    assert b"moof" in seg and b"mdat" in seg
    assert b"mfhd" in seg and b"traf" in seg
    assert b"tfhd" in seg and b"tfdt" in seg and b"trun" in seg
    assert seg.index(b"moof") < seg.index(b"mdat")


def test_media_segment_data_offset_points_into_mdat():
    """trun.data_offset 必须等于 mdat box 起点 + 8（跳过 size+type 头）。

    用 _find_box 定位：按 box 结构逐级走，不靠 find 字符串
    （样本数据里可能碰巧出现 "trun" 这 4 个字节）。
    """
    samples = [struct.pack(">I", 5) + b"abcde"]
    seg = app_fmp4.media_segment(samples, 0, [33], seq=1)
    mdat_box = app_fmp4._find_box(seg, b"mdat")
    trun_box = app_fmp4._find_box(seg, b"trun")
    assert mdat_box > 0 and trun_box > 0
    # trun: size(4) type(4) version+flags(4) sample_count(4) data_offset(4)
    field = trun_box + 16
    offset = struct.unpack(">i", seg[field:field + 4])[0]
    assert offset == mdat_box + 8


def test_muxer_emits_init_then_segments():
    """Muxer 先给 init，再按 target_ms 攒够才出分片。

    必须显式传递增 ts：不传时用墙钟差，连续 push 的间隔接近 0，
    会被下限夹成 1ms/样本，攒不满 target_ms（这是真实行为，不是 bug）。
    """
    avcc = b"\x01\x64\x00\x20\xff\xe1" + b"\x00" * 20
    mux = app_fmp4.Fmp4Muxer(572, 1280, avcc, target_ms=100)
    assert b"ftyp" in mux.init
    out: list[bytes] = []
    base = 1000.0
    for i in range(10):
        out += mux.push(struct.pack(">I", 4) + b"abcd", ts=base + i * 0.033)
    assert out, "攒够 100ms 后应产出分片"
    assert b"moof" in out[0]


def test_muxer_flush_emits_remainder():
    """不足一个分片时 flush 必须把剩余样本发出去。"""
    avcc = b"\x01\x64\x00\x20\xff\xe1" + b"\x00" * 20
    mux = app_fmp4.Fmp4Muxer(572, 1280, avcc, target_ms=10_000)
    assert mux.push(struct.pack(">I", 4) + b"abcd") == []
    tail = mux.flush()
    assert len(tail) == 1 and b"moof" in tail[0]


def test_muxer_sequence_increments():
    """分片序号必须递增，MSE 靠它排序。"""
    avcc = b"\x01\x64\x00\x20\xff\xe1" + b"\x00" * 20
    mux = app_fmp4.Fmp4Muxer(572, 1280, avcc, target_ms=1)
    seqs = []
    for _ in range(3):
        for seg in mux.push(struct.pack(">I", 4) + b"abcd"):
            pos = seg.find(b"mfhd")
            seqs.append(struct.unpack(">I", seg[pos + 8:pos + 12])[0])
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == len(seqs)


# ---------------- 会话启动的关键约束 ----------------
def test_device_jar_is_in_subdirectory():
    """jar 必须在子目录：放 /data/local/tmp/scrcpy-server.jar 会被
    `pkill -f scrcpy` 连带删除，导致 ClassNotFoundException + SIGABRT。"""
    assert app_scrcpy.DEVICE_JAR == "/data/local/tmp/ast/s.jar"
    assert "scrcpy-server.jar" not in app_scrcpy.DEVICE_JAR


def test_start_uses_tunnel_forward():
    """必须 tunnel_forward=true，否则 server 反连失败 Connection refused。"""
    source = Path(app_scrcpy.__file__).read_text(encoding="utf-8")
    body = source.split("def start(", 1)[1].split("def _read_header", 1)[0]
    assert "tunnel_forward=true" in body
    assert "video=true" in body


def test_pkill_pattern_avoids_jar_path():
    """pkill 的模式必须是 genymobile，不能是 scrcpy —— 否则会删掉 jar 自己。

    只检查可执行代码（注释/文档里会提到这个坑，不算违规）。
    """
    source = Path(app_scrcpy.__file__).read_text(encoding="utf-8")
    # 去掉三引号文档与行注释后再断言
    code_lines = [
        line for line in source.splitlines()
        if not line.lstrip().startswith("#")
    ]
    code = "\n".join(code_lines)
    # 只保留代码区（模块 docstring 在第一对三引号内，直接截掉）
    if code.count('"""') >= 2:
        head, rest = code.split('"""', 1)
        _, code = rest.split('"""', 1)
    assert "pkill -f genymobile" in code
    assert "pkill -f scrcpy" not in code


def test_read_has_timeout():
    """read 必须带超时：画面静止时编码器不发数据，阻塞 recv 会卡死整条流水线。"""
    source = Path(app_scrcpy.__file__).read_text(encoding="utf-8")
    body = source.split("def read(", 1)[1].split("def stop", 1)[0]
    assert "settimeout" in body
    assert "socket.timeout" in body
