"""压测引擎抽象与 k6 实现。

只暴露执行所需的四个能力：可用性探测、构建运行参数、启停、读取终态汇总。
指标采集在 ``metrics.py``，编排与生命周期在 ``runner.py``。
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any


K6_BIN_ENV = "PERF_K6_BIN"


def k6_bin() -> str:
    return os.getenv(K6_BIN_ENV) or "k6"


def k6_version() -> str | None:
    """返回 k6 版本字符串；不可用时返回 None（调用方据此给出可操作提示）。"""
    binary = k6_bin()
    if not binary:
        return None
    if os.path.sep in binary and not os.path.exists(binary):
        return None
    if os.path.sep not in binary and shutil.which(binary) is None:
        return None
    try:
        out = subprocess.run([binary, "version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return (out.stdout or out.stderr or "").strip().splitlines()[0] if (out.stdout or out.stderr) else "unknown"


def build_args(script_path: str, port: int, summary_path: str, metrics_path: str, prometheus: bool) -> list[str]:
    args = [
        k6_bin(),
        "run",
        script_path,
        "--address", f"127.0.0.1:{port}",
        "--summary-export", summary_path,
        "--out", f"json={metrics_path}",
        # 默认 summary 不含 p99；显式声明需要的分位数，报告才有 P90/P95/P99
        "--summary-trend-stats", "avg,min,med,max,p(90),p(95),p(99)",
        "--quiet",
    ]
    if prometheus:
        args.extend(["--out", "experimental-prometheus-rw"])
    return args


class PerfEngine:
    """引擎接口：当前只有 k6 实现，保留接口便于二期接入其他引擎。"""

    name = "k6"

    def available(self) -> tuple[bool, str]:
        version = k6_version()
        return (True, version) if version else (False, f"未找到 k6 可执行文件（可用 {K6_BIN_ENV} 指定路径）")

    def args(self, **kwargs: Any) -> list[str]:
        return build_args(**kwargs)
