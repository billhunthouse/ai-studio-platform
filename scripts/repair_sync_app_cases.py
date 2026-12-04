#!/usr/bin/env python3
"""把已同步但仍全是 design_check 的 App 自动化用例，替换为源用例回填后的可执行 IR。

保留用例 ID / 状态 / 项目，只重建 irSteps、script 和步骤文案。
前置：先运行 backfill_app_ir.py 回填源用例的 appIR。

用法：cd backend && .venv/bin/python ../scripts/repair_sync_app_cases.py P-learningback [--dry-run]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app import app_step_compiler  # noqa: E402
from app.logic import now_label  # noqa: E402
from app.store import store  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pid")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="重建所有同步用例（用于修正包名等）")
    args = parser.parse_args()

    sources = {str(c.get("id")): c for c in store.all("testCases", args.pid)}
    updated = skipped = 0
    for case in store.all("appCases", args.pid):
        sid = str(case.get("sourceCaseId") or "")
        ir_old = case.get("irSteps") or []
        kinds = [str(s.get("keyword")) for s in ir_old]
        if not sid or not kinds:
            continue
        if not args.force and "design_check" not in kinds:
            continue
        src = sources.get(sid)
        src_ir = (src or {}).get("appIR") or []
        exec_kinds = [str(s.get("keyword")) for s in src_ir if str(s.get("keyword")) != "design_check"]
        if not exec_kinds:
            skipped += 1
            continue
        ir, _ = app_step_compiler.normalize_steps(src_ir)
        compiled = app_step_compiler.compile_case(
            {"id": case["id"], "title": case.get("title") or sid}, ir, allow_manual=True,
        )
        if args.dry_run:
            print(f"[DRY] {case['id']} {case.get('status')} -> {[s['keyword'] for s in ir]}")
            updated += 1
            continue
        case["irSteps"] = compiled["steps"]
        case["script"] = compiled["script"]
        case["framework"] = compiled.get("framework") or case.get("framework") or "Maestro"
        case["note"] = "已从手测清单重建为可执行 IR；步骤定位需在真机核对"
        case["updatedAt"] = now_label()
        store.put("appCases", case["id"], case)
        updated += 1
    print(f"{'[DRY] ' if args.dry_run else ''}已重建 {updated} 条，跳过 {skipped} 条")


if __name__ == "__main__":
    main()
