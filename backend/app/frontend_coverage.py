"""前端代码覆盖率（C4）：Playwright + Chrome DevTools Protocol（CDP）采集 JS 覆盖率。

口径与边界（与后端覆盖率区分）：
- 采集粒度：**按已加载的脚本文件**（Vite dev server 下 /src/** 即源文件）；
  生产构建需要 sourcemap 才能映射回源码，本模块对打包产物只报「构建文件覆盖率」；
- 统计规则：函数级命中（ranges 中 count>0 的字节占比），与 Istanbul 的语句覆盖口径接近但不完全等价；
- 已知偏差：懒加载路由只有在访问后才会被计入分母；SPA 首次加载未执行的分支计为未覆盖；
  结论用于趋势与页面间对比，不作为强门禁（与规范 §C4 的取舍一致）。
"""
from __future__ import annotations

import threading
import uuid
from typing import Any

from .logic import now_label
from .store import store

RUNS = "feCoverageRuns"
_MAX_FILES = 400


def _norm_url(url: str) -> str:
    """去掉查询串/哈希，保留路径用于聚合。"""
    return url.split("?")[0].split("#")[0]


def _script_stats(entry: dict[str, Any]) -> tuple[int, int]:
    """返回 (总字节, 已执行字节)。ranges 是函数块级区间，count>0 视为执行。"""
    total = 0
    used = 0
    intervals: list[tuple[int, int]] = []
    for fn in entry.get("functions") or []:
        for r in fn.get("ranges") or []:
            start, end = int(r.get("startOffset", 0)), int(r.get("endOffset", 0))
            if end <= start:
                continue
            total += end - start
            if int(r.get("count", 0)) > 0:
                intervals.append((start, end))
    # 合并已执行区间，避免嵌套函数重复计数
    if intervals:
        intervals.sort()
        merged = [list(intervals[0])]
        for s, e in intervals[1:]:
            if s <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        used = sum(e - s for s, e in merged)
    return total, used


def collect(base_url: str, routes: list[str], wait_ms: int = 2500) -> dict[str, Any]:
    """对每个路由打开页面并采集 JS 覆盖率，返回 run 文档（不落库）。"""
    from playwright.sync_api import sync_playwright

    base = base_url.rstrip("/")
    pages_out: list[dict[str, Any]] = []
    agg: dict[str, list[int]] = {}  # file -> [used, total]
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception:  # noqa: BLE001 —— 未安装 Playwright 浏览器时回退系统 Chrome
            browser = pw.chromium.launch(headless=True, channel="chrome")
        try:
            for route in routes:
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                page = context.new_page()
                session = context.new_cdp_session(page)
                session.send("Profiler.enable")
                session.send("Profiler.startPreciseCoverage",
                             {"callCount": True, "detailed": True})
                url = route if route.startswith("http") else f"{base}{route}"
                error = ""
                try:
                    page.goto(url, wait_until="networkidle", timeout=20000)
                    page.wait_for_timeout(wait_ms)
                except Exception as exc:  # noqa: BLE001 —— 单页失败不阻断整批
                    error = str(exc)[:200]
                coverage = {"result": []}
                try:
                    coverage = session.send("Profiler.takePreciseCoverage")
                    session.send("Profiler.stopPreciseCoverage")
                except Exception:  # noqa: BLE001
                    pass
                files = []
                for entry in coverage.get("result") or []:
                    raw_url = str(entry.get("url") or "")
                    if not raw_url.startswith(base):
                        continue  # 只看同源（被测前端）的脚本
                    path = _norm_url(raw_url)[len(base):] or "/"
                    if not path.endswith((".js", ".ts", ".vue", ".mjs", ".jsx", ".tsx")):
                        continue
                    # 只统计业务源码：排除依赖预构建产物（node_modules/.vite、@vite/client 等）
                    if "/node_modules/" in path or path.startswith("/@") or "/@vite/" in path:
                        continue
                    total, used = _script_stats(entry)
                    if total <= 0:
                        continue
                    files.append({"file": path, "used": used, "total": total,
                                  "pct": round(used / total * 100, 1)})
                    slot = agg.setdefault(path, [0, 0])
                    slot[0] += used
                    slot[1] += total
                files.sort(key=lambda x: -x["pct"])
                total_bytes = sum(f["total"] for f in files)
                used_bytes = sum(f["used"] for f in files)
                pages_out.append({
                    "route": route, "url": url, "error": error,
                    "files": files[:_MAX_FILES],
                    "fileCount": len(files),
                    "pct": round(used_bytes / total_bytes * 100, 1) if total_bytes else 0.0,
                })
                context.close()
        finally:
            browser.close()

    files_out = [
        {"file": f, "used": u, "total": t, "pct": round(u / t * 100, 1) if t else 0.0}
        for f, (u, t) in agg.items()
    ]
    files_out.sort(key=lambda x: x["pct"])
    total_bytes = sum(f["total"] for f in files_out)
    used_bytes = sum(f["used"] for f in files_out)
    return {
        "id": f"FEC-{uuid.uuid4().hex[:8]}",
        "at": now_label(),
        "baseUrl": base,
        "pages": pages_out,
        "files": files_out[:_MAX_FILES],
        "summary": {
            "pages": len(pages_out),
            "files": len(files_out),
            "coveredFiles": sum(1 for f in files_out if f["pct"] > 0),
            "avgPct": round(used_bytes / total_bytes * 100, 1) if total_bytes else 0.0,
        },
    }


def save_run(pid: str, run: dict[str, Any]) -> dict[str, Any]:
    doc = {**run, "projectId": pid}
    store.put(RUNS, doc["id"], doc)
    return doc


def list_runs(pid: str, limit: int = 20) -> list[dict[str, Any]]:
    items = sorted(store.all(RUNS, pid), key=lambda x: x.get("at", ""), reverse=True)
    return [{**r, "pages": r.get("pages", []), "files": r.get("files", [])[:60]} for r in items[:limit]]


def run_async(pid: str, base_url: str, routes: list[str], wait_ms: int = 2500) -> str:
    """后台线程采集（Playwright sync API 需与创建线程绑定，故独立线程运行）。"""
    run_id = f"FEC-{uuid.uuid4().hex[:8]}"

    def worker() -> None:
        try:
            run = collect(base_url, routes, wait_ms)
            run["id"] = run_id
            save_run(pid, run)
        except Exception as exc:  # noqa: BLE001 —— 失败也要落一条记录，前端可见原因
            save_run(pid, {"id": run_id, "at": now_label(), "baseUrl": base_url,
                           "pages": [], "files": [],
                           "summary": {"pages": 0, "files": 0, "coveredFiles": 0, "avgPct": 0.0},
                           "error": str(exc)[:300]})

    threading.Thread(target=worker, daemon=True).start()
    return run_id
