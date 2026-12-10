"""LLM 用量记账与聚合（批次 7）。

- record：每次成功调用记一条（模型/输入输出 token/用户/项目/时间）。任何异常都吞掉，
  记账失败绝不影响业务调用。
- summary：按时间范围聚合总量、按日、按模型、按项目，并计算 AI 用例采纳率。

口径：
- token 总数 = 输入 + 输出；
- AI 用例采纳率 = AI 生成来源的用例中状态为「通过」的数量 ÷ AI 生成来源用例总数；
- 不做计费与额度限制，只做透明化。
"""
from __future__ import annotations

import secrets
import time
from datetime import datetime, timedelta
from typing import Any

from .llm_config import current_user_id
from .store import store

USAGE = "llmUsage"

# AI 生成类来源（与用例库 source 字段一致）
AI_SOURCES = ("挖掘联动生成", "内部逻辑", "契约生成", "义务定向生成", "外部 AI API", "工程师 AGENT", "用例生成")


def record(model: str, usage: dict[str, Any], project_id: str = "") -> None:
    try:
        prompt = int((usage or {}).get("prompt") or 0)
        completion = int((usage or {}).get("completion") or 0)
        if prompt <= 0 and completion <= 0:
            return
        now = datetime.now()
        record_id = f"U-{secrets.token_hex(8)}"
        store.put(USAGE, record_id, {
            "id": record_id,
            "model": model or "unknown",
            "prompt": prompt,
            "completion": completion,
            "userId": current_user_id.get() or "",
            "projectId": project_id or "",
            "at": now.isoformat(timespec="seconds"),
            "date": now.strftime("%Y-%m-%d"),
            "epoch": now.timestamp(),
        })
    except Exception:  # noqa: BLE001 —— 记账失败不影响业务
        pass


def _records(pid: str | None, days: int) -> list[dict[str, Any]]:
    cutoff = (datetime.now() - timedelta(days=days)).timestamp()
    rows = [r for r in store.all(USAGE) if (r.get("epoch") or 0) >= cutoff]
    if pid:
        rows = [r for r in rows if r.get("projectId") == pid]
    return rows


def summary(days: int = 30, pid: str | None = None) -> dict[str, Any]:
    rows = _records(pid, days)
    by_day: dict[str, int] = {}
    by_model: dict[str, dict[str, int]] = {}
    by_project: dict[str, int] = {}
    total_prompt = total_completion = 0
    for r in rows:
        tokens = int(r.get("prompt") or 0) + int(r.get("completion") or 0)
        total_prompt += int(r.get("prompt") or 0)
        total_completion += int(r.get("completion") or 0)
        by_day[r.get("date", "")] = by_day.get(r.get("date", ""), 0) + tokens
        model = r.get("model") or "unknown"
        entry = by_model.setdefault(model, {"prompt": 0, "completion": 0, "calls": 0})
        entry["prompt"] += int(r.get("prompt") or 0)
        entry["completion"] += int(r.get("completion") or 0)
        entry["calls"] += 1
        by_project[r.get("projectId") or "（未归属项目）"] = by_project.get(r.get("projectId") or "（未归属项目）", 0) + tokens

    # 按日补齐（缺失日期补 0，便于前端直接画柱）
    trend = []
    today = datetime.now()
    for offset in range(days - 1, -1, -1):
        date = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
        trend.append({"date": date, "tokens": by_day.get(date, 0)})

    # AI 用例采纳率（按项目过滤时只看该项目）
    cases = store.all("testCases", pid) if pid else store.all("testCases")
    ai_cases = [c for c in cases if (c.get("source") or "") in AI_SOURCES]
    adopted = [c for c in ai_cases if (c.get("status") or "") == "通过"]

    return {
        "rangeDays": days,
        "totalPrompt": total_prompt,
        "totalCompletion": total_completion,
        "totalTokens": total_prompt + total_completion,
        "calls": len(rows),
        "trend": trend,
        "byModel": sorted(
            [{"model": k, **v, "tokens": v["prompt"] + v["completion"]} for k, v in by_model.items()],
            key=lambda x: -x["tokens"],
        ),
        "byProject": sorted(
            [{"projectId": k, "tokens": v} for k, v in by_project.items()],
            key=lambda x: -x["tokens"],
        ),
        "adoption": {
            "total": len(ai_cases),
            "adopted": len(adopted),
            "rate": round(len(adopted) / len(ai_cases), 4) if ai_cases else None,
        },
    }
