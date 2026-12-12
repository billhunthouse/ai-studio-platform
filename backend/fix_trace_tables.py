"""补齐生产库缺失的追溯表（trace_*）。

问题：callgraph 扫描报 relation "trace_apis" does not exist。
根因：生产库 ai_test_platform 从未建过 trace_models 里的表——
alembic 迁移里没包含它们（测试库靠 conftest 手动 create_all 兜住）。

做法：用 trace_models 的 SQLAlchemy 元数据在目标库建表，
枚举类型先按 create_type=False 的声明手动补齐（与 conftest 同一套 DDL）。
"""
from __future__ import annotations

import sys

from sqlalchemy import text

sys.path.insert(0, r"D:\aitestplatform\ai-studio-platform-main\backend")

from app.db import Base, engine  # noqa: E402
import app.trace_models  # noqa: F401,E402  - 注册 trace 表到 Base.metadata
import app.models  # noqa: F401,E402  - 注册基础表（trace 表有外键依赖）

ENUMS = [
    "CREATE TYPE entity_type_enum AS ENUM ('requirement','page','api','code_artifact','table')",
    "CREATE TYPE relation_type_enum AS ENUM ('SPLITS_INTO','TRIGGERS','EXPOSED_BY','READS_WRITES','CROSS_DB_READ','DERIVED_FROM')",
    "CREATE TYPE relation_source_enum AS ENUM ('SPEC','CODE_SCAN','DOC_PARSE','HUMAN','AI_INFER','OTEL_RUNTIME')",
    "CREATE TYPE relation_status_enum AS ENUM ('proposed','confirmed','stale','rejected')",
]


def main() -> int:
    trace_tables = [t for name, t in Base.metadata.tables.items() if name.startswith("trace")]
    print(f"trace 表共 {len(trace_tables)} 个:")
    for t in trace_tables:
        print(f"  {t.name}")

    with engine.begin() as conn:
        print("\n[1/3] 补枚举类型")
        for ddl in ENUMS:
            try:
                conn.execute(text(ddl))
                print(f"  OK   {ddl.split(' AS ')[0]}")
            except Exception as exc:  # noqa: BLE001
                msg = str(exc).splitlines()[0][:90]
                print(f"  SKIP {ddl.split(' AS ')[0]}  ({msg})")

        print("\n[2/3] 建 trace 表（只建不存在的）")
        existing = {
            r[0] for r in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            )
        }
        missing = [t for t in trace_tables if t.name not in existing]
        if not missing:
            print("  全部已存在，无需建表")
        else:
            for t in missing:
                t.create(conn, checkfirst=True)
                print(f"  CREATED {t.name}")

        print("\n[3/3] 验证")
        rows = conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' "
            "AND tablename LIKE 'trace%' ORDER BY 1"
        )).fetchall()
        print(f"  现在 trace 表 {len(rows)} 个:")
        for r in rows:
            print(f"    {r[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
