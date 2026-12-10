"""k6 实时指标聚合。

数据来源是 k6 的 ``--out json=<file>`` 流式输出（每行一个采样点），按秒聚合成
图表需要的四类序列。相比轮询引擎 REST 接口，这种方式的产物格式跨版本稳定，
且终态汇总另有 ``--summary-export`` 兜底，不依赖任何外部存储。

内存占用：每个秒桶只保留该桶内的响应时间样本（用于算均值与 p95），执行结束后整桶释放。
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from typing import Any

# 单次执行在内存中最多保留的秒桶数（2 小时 @1s）；超出后按最老淘汰，避免压测跑久占满内存
MAX_BUCKETS = 7200


def _to_timestamp(value: Any) -> float:
    """k6 的 ``--out json`` 用 ISO 8601 字符串表示时间；旧版本可能是数字秒。"""
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value).timestamp()
        except ValueError:
            return time.time()
    try:
        return float(value)
    except (TypeError, ValueError):
        return time.time()


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return float(ordered[index])


class RunMetrics:
    """一次执行的指标聚合器（线程安全）。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[int, dict[str, Any]] = {}
        self._offset = 0
        self._transactions: dict[str, dict[str, float]] = {}
        self._vus = 0
        self.finished = False

    # ---------------------------------------------------------------- 采样写入
    def feed_from_file(self, path: str) -> int:
        """增量读取 k6 JSON 输出文件，返回本次处理的行数。"""
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                handle.seek(self._offset)
                chunk = handle.read()
                self._offset = handle.tell()
        except OSError:
            return 0
        if not chunk:
            return 0
        count = 0
        for line in chunk.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                point = json.loads(line)
            except json.JSONDecodeError:
                continue  # 半行：下一轮会从偏移处继续，丢弃即可
            if point.get("type") != "Point":
                continue
            self.ingest(point)
            count += 1
        return count

    def ingest(self, point: dict[str, Any]) -> None:
        metric = point.get("metric") or ""
        data = point.get("data") or {}
        value = data.get("value")
        if value is None:
            return
        tags = data.get("tags") or {}
        second = int(_to_timestamp(data.get("time")))
        with self._lock:
            bucket = self._buckets.setdefault(second, {"durations": [], "errors": 0, "count": 0, "vus": 0})
            if metric == "http_req_duration":
                try:
                    bucket["durations"].append(float(value))
                except (TypeError, ValueError):
                    return
                self._touch_transaction(tags, "duration", float(value))
            elif metric == "http_req_failed":
                if float(value) >= 1:
                    bucket["errors"] += 1
                self._touch_transaction(tags, "error", float(value))
            elif metric == "http_reqs":
                bucket["count"] += 1
                self._touch_transaction(tags, "count", 1.0)
            elif metric == "vus":
                bucket["vus"] = int(float(value))
                self._vus = int(float(value))
            if len(self._buckets) > MAX_BUCKETS:
                for key in sorted(self._buckets)[: len(self._buckets) - MAX_BUCKETS]:
                    self._buckets.pop(key, None)

    def _touch_transaction(self, tags: dict[str, Any], field: str, value: float) -> None:
        name = tags.get("name") or tags.get("group") or "未命名"
        entry = self._transactions.setdefault(name, {"count": 0.0, "errors": 0.0, "durations": []})
        if field == "duration":
            entry["durations"].append(value)
        elif field == "error":
            if value >= 1:
                entry["errors"] += 1
        else:
            entry["count"] += value

    # ---------------------------------------------------------------- 读取
    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            seconds = sorted(self._buckets)
            points: list[dict[str, Any]] = []
            for second in seconds:
                bucket = self._buckets[second]
                durations = bucket["durations"]
                count = bucket["count"] or len(durations)
                tps = float(count)
                error_rate = (bucket["errors"] / count * 100.0) if count else 0.0
                points.append({
                    "t": time.strftime("%H:%M:%S", time.localtime(second)),
                    "avgRt": round(sum(durations) / len(durations), 1) if durations else 0.0,
                    "p95Rt": round(_percentile(durations, 0.95), 1),
                    "tps": round(tps, 2),
                    "errorRate": round(error_rate, 2),
                    "vus": bucket["vus"] or self._vus,
                })
            transactions = []
            for name, entry in self._transactions.items():
                durations = entry["durations"]
                count = entry["count"] or len(durations)
                transactions.append({
                    "name": name,
                    "count": int(count),
                    "errorRate": round((entry["errors"] / count * 100.0) if count else 0.0, 2),
                    "p95": round(_percentile(durations, 0.95), 1),
                    "tps": round(float(count) / max(1, len(seconds)), 2),
                })
        transactions.sort(key=lambda item: item["count"], reverse=True)
        return {
            "running": not self.finished,
            "source": "live" if not self.finished else "history",
            "points": points,
            "transactions": transactions,
        }

    def mark_finished(self) -> None:
        with self._lock:
            self.finished = True

    def release(self) -> None:
        """执行结束落库后释放样本，避免长期占用内存。"""
        with self._lock:
            self._buckets.clear()
            self._transactions.clear()
