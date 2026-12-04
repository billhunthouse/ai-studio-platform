#!/usr/bin/env python3
"""存量用例回填 sourceSection（验收标准 / 非功能需求 / 异常与边界）。

只回填尚未分组的用例；已人工补标或由生成器标注的保持不变。
无法可靠判断的保持未分组，可在用例编辑里手工补标，不猜测后伪装成已归属。

用法：
  cd backend && .venv/bin/python ../scripts/backfill_source_section.py [--dry-run] [--project P-learningback]
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app.case_sections import infer_section  # noqa: E402
from app.store import store  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="回填用例来源章节")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--project", help="只处理指定项目")
    args = ap.parse_args()

    items = store.all("testCases", args.project)
    stats: Counter[str] = Counter()
    changed = 0
    for case in items:
        if case.get("sourceSection"):
            continue
        section = infer_section(case)
        if not section:
            stats["未分组"] += 1
            continue
        stats[section] += 1
        changed += 1
        if not args.dry_run:
            store.put("testCases", case["id"], {**case, "sourceSection": section})

    print(f"用例总数 {len(items)}；已回填 {changed}；未分组 {stats['未分组']}")
    for key in ("acceptance", "nfr", "exception"):
        print(f"  {key}: {stats[key]}")
    if args.dry_run:
        print("（dry-run，未写库）")


if __name__ == "__main__":
    main()
