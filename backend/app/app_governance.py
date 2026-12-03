"""App 自动化阶段 D：失败归因、flaky 隔离、兼容矩阵、视觉基线与自愈建议。

原则：所有判定确定性、可复现；AI 自愈只给建议，必须人工确认后才能应用，
不允许自动改写用例掩盖真实缺陷。
"""
from __future__ import annotations

import hashlib
import re
import time
from collections import Counter
from typing import Any

from .store import store

CATEGORY_OWNER = {
    "产品缺陷": "产品负责人",
    "脚本问题": "测试开发",
    "环境问题": "测试环境",
    "设备问题": "设备管理员",
    "网络问题": "测试环境",
}

_DEVICE_HINTS = ("device", "offline", "未连接", "设备", "解锁", "安装失败", "adb")
_SCRIPT_HINTS = ("no such element", "locator", "元素", "template", "图像", "timeout", "坐标", "design_check")
_ENV_HINTS = ("connection", "http", "网络", "请求", "trace", "server")


def classify_failure(step: dict[str, Any], error: str = "", mode: str = "模拟") -> str:
    """对单步失败归因，按 设备 > 脚本 > 环境 > 产品 的优先级判定。"""
    text = f"{error} {step.get('note') or ''} {step.get('type') or ''}".lower()
    if any(h in text for h in _DEVICE_HINTS):
        return "设备问题"
    if step.get("type") == "design_check" or any(h in text for h in _SCRIPT_HINTS):
        return "脚本问题"
    if any(h in text for h in _ENV_HINTS):
        return "环境问题"
    if step.get("status") == "失败" and step.get("type") == "assert":
        return "产品缺陷"
    return "脚本问题" if mode == "模拟" else "环境问题"


def failure_stats(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    for run in runs:
        if run.get("result") != "失败":
            continue
        category = run.get("failureCategory") or "产品缺陷"
        counts[category] += 1
    return [
        {"category": key, "count": value, "owner": CATEGORY_OWNER.get(key, "待分配")}
        for key, value in counts.most_common()
    ]


def update_flaky(case_id: str, title: str, verdict: str, *, threshold: int = 3) -> dict[str, Any]:
    """连续 N 次结果翻转判定为 flaky 并隔离，不计入通过率。"""
    doc = store.get("appFlaky", case_id) or {
        "id": case_id, "caseId": case_id, "title": title,
        "lastResults": [], "flips": 0, "isolated": False,
    }
    previous = doc.get("lastResults") or []
    flips = int(doc.get("flips") or 0)
    if previous and previous[-1] != verdict:
        flips += 1
    results = [*previous, verdict][-threshold * 2:]
    doc.update({
        "title": title,
        "lastResults": results,
        "flips": flips,
        "isolated": flips >= threshold,
        "updatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    store.put("appFlaky", case_id, doc)
    return doc


def flaky_list() -> list[dict[str, Any]]:
    return store.all("appFlaky")


def compat_matrix(devices: list[dict[str, Any]], runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 OS × 分辨率 划等价类；ROM/语言/网络作为适配快照字段随执行记录留存。"""
    cells: dict[str, dict[str, Any]] = {}
    for device in devices:
        os_key = str(device.get("os") or "未知").split()[0]
        res_key = str(device.get("resolution") or "未知")
        key = f"{os_key} · {res_key}"
        cell = cells.setdefault(key, {"key": key, "label": key, "devices": 0, "runs": 0, "passed": 0, "failed": 0})
        cell["devices"] += 1
    for run in runs:
        compat = (run.get("evidence") or {}).get("compatibility") or {}
        key = f"{str(compat.get('os') or '未知').split()[0]} · {compat.get('resolution') or '未知'}"
        cell = cells.setdefault(key, {"key": key, "label": key, "devices": 0, "runs": 0, "passed": 0, "failed": 0})
        cell["runs"] += 1
        if run.get("result") == "成功":
            cell["passed"] += 1
        elif run.get("result") == "失败":
            cell["failed"] += 1
    result = []
    for cell in sorted(cells.values(), key=lambda c: c["key"]):
        cell["covered"] = cell["devices"] > 0 and cell["runs"] > 0
        result.append(cell)
    return result


def save_baseline(case_id: str, title: str, device: str, resolution: str, screenshot: bytes,
                  tolerance: int = 2, ignore_regions: str = "") -> dict[str, Any]:
    digest = hashlib.sha256(screenshot).hexdigest()[:16]
    baseline = {
        "id": f"BL-{case_id}-{device}-{digest[:6]}",
        "caseId": case_id, "title": title, "device": device, "resolution": resolution,
        "hash": digest, "bytes": len(screenshot), "tolerance": tolerance,
        "ignoreRegions": ignore_regions, "createdAt": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    store.put("appBaselines", baseline["id"], baseline)
    return baseline


def compare_baseline(case_id: str, screenshot: bytes) -> dict[str, Any]:
    """字节级基线比对；像素容差/忽略区域仅记录配置，需真实执行器上报结构化差异后生效。"""
    candidates = [b for b in store.all("appBaselines") if b.get("caseId") == case_id]
    if not candidates:
        return {"status": "无基线", "note": "请先保存基线截图"}
    digest = hashlib.sha256(screenshot).hexdigest()[:16]
    matched = next((b for b in candidates if b.get("hash") == digest), None)
    if matched:
        return {"status": "一致", "baselineId": matched["id"]}
    return {
        "status": "差异", "note": "字节级差异；像素容差与忽略区域待执行器上报结构化差异后生效",
        "baselineIds": [b["id"] for b in candidates],
    }


def heal_suggest(step: dict[str, Any], hierarchy: str = "") -> dict[str, Any]:
    """从页面层级 dump 提取替代定位候选，仅给建议，applied 恒为 false。"""
    candidates: list[dict[str, Any]] = []
    for pattern, strategy, weight in (
        (r'resource-id="([^"]+)"', "语义定位", 0.95),
        (r'content-desc="([^"]+)"', "语义定位", 0.9),
        (r'text="([^"]+)"', "语义定位", 0.85),
        (r'class="([^"]+)"', "语义定位", 0.6),
    ):
        for value in re.findall(pattern, hierarchy or "")[:3]:
            if value and value not in [c["value"] for c in candidates]:
                candidates.append({"strategy": strategy, "value": value, "confidence": weight})
    return {
        "stepIndex": int(step.get("index") or 0),
        "reason": "原定位失败，从页面层级提取候选；需人工确认后才能应用",
        "candidates": candidates[:6],
        "applied": False,
    }
