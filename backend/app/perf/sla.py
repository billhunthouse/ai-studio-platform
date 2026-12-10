"""SLA 判定：结论由代码计算，模型只做归因。

k6 脚本里也写了 ``options.thresholds``，但平台结论以后端计算为准——脚本可能被手改，
判定必须可复现、可审计。两者不一致时记录 ``k6ThresholdPassed`` 供页面展示差异。
"""
from __future__ import annotations

from typing import Any

from .models import MIN_SAMPLES_FOR_VERDICT

RISK_MARGIN = 0.1  # 达标但距阈值不足 10% 余量 → 有风险


def _metric_values(summary: dict[str, Any], name: str) -> dict[str, Any]:
    """兼容两种 summary-export 结构：

    - k6 0.x：``{"http_reqs": {"type": "counter", "values": {"count": 1}}}``
    - k6 1.x：``{"http_reqs": {"count": 1, "rate": 2.0}}``（值直接平铺）
    """
    metrics = summary.get("metrics") or summary
    entry = metrics.get(name) or {}
    if not isinstance(entry, dict):
        return {}
    nested = entry.get("values")
    if isinstance(nested, dict):
        return nested
    return entry


def k6_threshold_passed(summary: dict[str, Any]) -> bool | None:
    """汇总里是否所有 k6 原生 threshold 都通过；没有阈值时返回 None。"""
    metrics = summary.get("metrics") or summary
    seen = False
    passed = True
    for entry in metrics.values():
        if not isinstance(entry, dict):
            continue
        thresholds = entry.get("thresholds")
        if not isinstance(thresholds, dict):
            continue
        for config in thresholds.values():
            if isinstance(config, dict) and "ok" in config:
                seen = True
                passed = passed and bool(config["ok"])
    return passed if seen else None


def evaluate(summary: dict[str, Any], sla: dict[str, Any]) -> dict[str, Any]:
    duration_values = _metric_values(summary, "http_req_duration")
    failed_values = _metric_values(summary, "http_req_failed")
    reqs_values = _metric_values(summary, "http_reqs")

    p95 = float(duration_values.get("p(95)") or 0.0)
    error_rate = float(failed_values.get("rate") or 0.0) * 100.0
    samples = int(reqs_values.get("count") or 0)
    tps = float(reqs_values.get("rate") or 0.0)
    # 执行时长很短时 rate 不稳定；用样本数/实际时长兜底由调用方传入，这里保持简单
    p95_threshold = float(sla.get("p95Ms") or 0)
    err_threshold = float(sla.get("errorRatePercent") or 0)
    tps_threshold = float(sla.get("minTps") or 0)

    items = [
        {"key": "p95", "label": "P95 响应时间(ms)", "actual": round(p95, 1),
         "threshold": p95_threshold, "pass": p95 <= p95_threshold},
        {"key": "errorRate", "label": "错误率(%)", "actual": round(error_rate, 2),
         "threshold": err_threshold, "pass": error_rate <= err_threshold},
    ]
    if tps_threshold > 0:
        items.append({"key": "tps", "label": "TPS", "actual": round(tps, 2),
                      "threshold": tps_threshold, "pass": tps >= tps_threshold})

    if samples < MIN_SAMPLES_FOR_VERDICT:
        verdict = "证据不足"
        note = f"样本数 {samples} 低于判定门槛 {MIN_SAMPLES_FOR_VERDICT}"
    elif not all(item["pass"] for item in items):
        verdict = "不达标"
        note = "存在未达阈值的指标"
    else:
        marginal = []
        for item in items:
            if item["key"] == "tps":
                if item["threshold"] > 0 and item["actual"] < item["threshold"] * (1 + RISK_MARGIN):
                    marginal.append(item["label"])
            elif item["threshold"] > 0 and item["actual"] > item["threshold"] * (1 - RISK_MARGIN):
                marginal.append(item["label"])
        verdict = "有风险" if marginal else "达标"
        note = f"以下指标余量不足 {int(RISK_MARGIN * 100)}%：{'、'.join(marginal)}" if marginal else "全部指标达标"

    return {
        "verdict": verdict,
        "items": items,
        "note": note,
        "samples": samples,
        "k6ThresholdPassed": k6_threshold_passed(summary),
    }
