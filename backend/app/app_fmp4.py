"""最小 fMP4 封装：把 H.264 AVCC 样本打成 MSE 可播的分片。

只实现播放实时流必需的部分：
- init segment：ftyp + moov（含 avcC）
- media segment：moof + mdat（每个分片 1 个或多个样本）

参考 ISO/IEC 14496-12。字段顺序与取值都按规范写死，
不追求通用性，只保证 Chrome/Firefox 的 MSE 能解。

时间基：timescale=1000（毫秒），sample duration 按实测帧间隔。
"""
from __future__ import annotations

import struct
import time
from typing import Any

TIMESCALE = 1000  # 毫秒


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload) + 8) + kind + payload


def _full_box(kind: bytes, version: int, flags: int, payload: bytes) -> bytes:
    return _box(kind, bytes([version]) + flags.to_bytes(3, "big") + payload)


def init_segment(width: int, height: int, avcc: bytes, timescale: int = TIMESCALE) -> bytes:
    """生成 init segment：ftyp + moov。"""
    ftyp = _box(b"ftyp", b"isom" + struct.pack(">I", 0x200) + b"isomiso2avc1mp41")

    # mvhd
    mvhd = _full_box(b"mvhd", 0, 0, b"".join([
        struct.pack(">II", 0, 0),          # creation / modification
        struct.pack(">I", timescale),
        struct.pack(">I", 0),              # duration（分片流写 0）
        struct.pack(">I", 0x00010000),     # rate 1.0
        struct.pack(">H", 0x0100),         # volume 1.0
        b"\x00\x00",                       # reserved
        struct.pack(">II", 0, 0),          # reserved
        # unity matrix
        struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000),
        b"\x00" * 24,                      # pre_defined
        struct.pack(">I", 2),              # next_track_ID
    ]))

    # trak -> tkhd + mdia
    tkhd = _full_box(b"tkhd", 0, 0x000003, b"".join([
        struct.pack(">II", 0, 0),
        struct.pack(">I", 1),              # track_ID
        struct.pack(">I", 0),              # reserved
        struct.pack(">I", 0),              # duration
        struct.pack(">II", 0, 0),          # reserved
        struct.pack(">hhhH", 0, 0, 0, 0),  # layer/alt/volume/reserved
        struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000),
        struct.pack(">II", width << 16, height << 16),
    ]))

    # mdhd
    mdhd = _full_box(b"mdhd", 0, 0, b"".join([
        struct.pack(">II", 0, 0),
        struct.pack(">I", timescale),
        struct.pack(">I", 0),
        struct.pack(">HH", 0x55C4, 0),     # language 'und'
    ]))

    # hdlr
    hdlr = _full_box(b"hdlr", 0, 0, b"".join([
        struct.pack(">I", 0), b"vide",
        b"\x00" * 12,
        b"VideoHandler\x00",
    ]))

    # vmhd
    vmhd = _full_box(b"vmhd", 0, 1, struct.pack(">HHHH", 0, 0, 0, 0))

    # dinf -> dref -> url
    dref = _full_box(b"dref", 0, 0, struct.pack(">I", 1) + _full_box(b"url ", 0, 1, b""))
    dinf = _box(b"dinf", dref)

    # stsd -> avc1 -> avcC
    avc1 = _box(b"avc1", b"".join([
        b"\x00" * 6,                       # reserved
        struct.pack(">H", 1),              # data_reference_index
        b"\x00" * 16,                      # pre_defined / reserved
        struct.pack(">HH", width, height),
        struct.pack(">II", 0x00480000, 0x00480000),  # 72dpi
        struct.pack(">I", 0),              # reserved
        struct.pack(">H", 1),              # frame_count
        b"\x00" * 32,                      # compressor name
        struct.pack(">Hh", 0x0018, -1),    # depth / pre_defined
        _box(b"avcC", avcc),
    ]))
    stsd = _full_box(b"stsd", 0, 0, struct.pack(">I", 1) + avc1)

    # stts/stsc/stsz/stco 留空：分片流用 moof 里的 trun 描述
    stts = _full_box(b"stts", 0, 0, struct.pack(">I", 0))
    stsc = _full_box(b"stsc", 0, 0, struct.pack(">I", 0))
    stsz = _full_box(b"stsz", 0, 0, struct.pack(">II", 0, 0))
    stco = _full_box(b"stco", 0, 0, struct.pack(">I", 0))

    stbl = _box(b"stbl", stsd + stts + stsc + stsz + stco)
    minf = _box(b"minf", vmhd + dinf + stbl)
    mdia = _box(b"mdia", mdhd + hdlr + minf)
    trak = _box(b"trak", tkhd + mdia)

    # mvex：告诉播放器这是分片流
    trex = _full_box(b"trex", 0, 0, struct.pack(">IIIII", 1, 1, 0, 0, 0))
    mvex = _box(b"mvex", trex)

    moov = _box(b"moov", mvhd + trak + mvex)
    return ftyp + moov


def media_segment(samples: list[bytes], base_time: int, durations: list[int],
                  seq: int = 1, track_id: int = 1) -> bytes:
    """生成一个媒体分片：moof + mdat。

    samples 是已 AVCC 长度前缀化的样本（4 字节长度 + NAL）。
    base_time / durations 单位是 timescale。
    """
    if not samples:
        return b""
    duration = sum(durations) if durations else len(samples) * 33

    # mfhd
    mfhd = _full_box(b"mfhd", 0, 0, struct.pack(">I", seq))

    # tfhd：default-base-is-moof，不带 base_data_offset
    tfhd = _full_box(b"tfhd", 0, 0x020000, struct.pack(">I", track_id))

    # tfdt：baseMediaDecodeTime
    tfdt = _full_box(b"tfdt", 1, 0, struct.pack(">Q", base_time))

    # trun：每样本大小 + 时长
    trun_payload = bytearray()
    trun_payload += struct.pack(">I", len(samples))          # sample_count
    trun_payload += struct.pack(">i", 0)                     # data_offset（稍后回填）
    for size, dur in zip([len(s) for s in samples], durations or [33] * len(samples)):
        trun_payload += struct.pack(">II", dur, size)
    # flags: data-offset-present | sample-duration-present | sample-size-present
    trun = _full_box(b"trun", 0, 0x000301, bytes(trun_payload))

    moof = _box(b"moof", mfhd + _box(b"traf", tfhd + tfdt + trun))
    mdat_payload = b"".join(samples)
    mdat = _box(b"mdat", mdat_payload)

    # 回填 data_offset：从 moof 起点到 mdat 内容开始
    data_offset = len(moof) + 8
    moof = _patch_data_offset(moof, data_offset)
    return moof + mdat


def _find_box(data: bytes, kind: bytes, start: int = 0, end: int | None = None) -> int:
    """按 box 结构递归查找，返回 box 起始偏移（size 字段位置）。

    不能直接 `data.find(kind)`：kind 的 4 个字节可能出现在样本数据里，
    也可能被前一个 box 的长度字段包含。

    必须递归：trun 在 moof -> traf -> trun 三层里，
    只扫顶层会返回 -1，导致 data_offset 一直是 0（分片无法播放）。
    """
    pos = start
    total = len(data) if end is None else min(end, len(data))
    while pos + 8 <= total:
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        btype = data[pos + 4:pos + 8]
        if btype == kind:
            return pos
        if size < 8:
            return -1
        # 容器 box：moof / traf / mvex / moov / trak / mdia / minf / stbl 等
        if btype in _CONTAINER_BOXES:
            inner = _find_box(data, kind, pos + 8, pos + size)
            if inner >= 0:
                return inner
        pos += size
    return -1


# 需要递归进去的容器 box
_CONTAINER_BOXES = {
    b"moov", b"trak", b"mdia", b"minf", b"stbl", b"moof", b"traf",
    b"mvex", b"dinf", b"edts", b"stsd",
}


def _patch_data_offset(moof: bytes, offset: int) -> bytes:
    """在 moof 里找到 trun 的 data_offset 字段并写入真实值。

    trun 布局：size(4) type(4) version+flags(4) sample_count(4) data_offset(4)
    所以 data_offset 在 trun box 起点 + 16 字节处。
    """
    pos = _find_box(moof, b"trun")
    if pos < 0:
        return moof
    field = pos + 16   # size(4) + type(4) + version+flags(4) + sample_count(4)
    if field + 4 > len(moof):
        return moof
    return moof[:field] + struct.pack(">i", offset) + moof[field + 4:]


def segment_duration_ms(durations: list[int]) -> int:
    return sum(durations) if durations else 0


class Fmp4Muxer:
    """把连续 NAL 流封装成 fMP4 分片。"""

    def __init__(self, width: int, height: int, avcc: bytes, timescale: int = TIMESCALE,
                 target_ms: int = 100) -> None:
        self.init = init_segment(width, height, avcc, timescale)
        self.timescale = timescale
        self.target_ms = target_ms
        self.seq = 1
        self.base_time = 0
        self._samples: list[bytes] = []
        self._durations: list[int] = []
        self._last_ts = 0.0

    def push(self, sample: bytes, ts: float | None = None) -> list[bytes]:
        """加一个样本，返回可立即发送的分片列表（通常 0 或 1 个）。

        时长计算：优先用调用方给的 ts 差值；没给 ts 时用「距上次 push 的墙钟差」，
        但连续调用（如批量补帧）墙钟差接近 0，会永远攒不满 target_ms。
        所以下限取 1ms，且单次上限 1000ms（防止长时间静止后一个样本占满整段）。
        """
        now = ts if ts is not None else time.time()
        if self._last_ts:
            dur = int((now - self._last_ts) * 1000)
        else:
            dur = 33
        self._last_ts = now
        dur = max(1, min(dur, 1000))
        self._samples.append(sample)
        self._durations.append(dur)
        total = sum(self._durations)
        if total < self.target_ms:
            return []
        seg = media_segment(self._samples, self.base_time, self._durations, self.seq)
        self.base_time += total
        self.seq += 1
        self._samples = []
        self._durations = []
        return [seg]

    def flush(self) -> list[bytes]:
        if not self._samples:
            return []
        seg = media_segment(self._samples, self.base_time, self._durations, self.seq)
        self.base_time += sum(self._durations)
        self.seq += 1
        self._samples = []
        self._durations = []
        return [seg]
