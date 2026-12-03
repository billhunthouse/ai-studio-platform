"""系统拓扑表迁移（幂等，可重复执行）。

trace_systems / trace_system_links 与实体级追溯图分层共存；
不新建枚举（kind/link_type 为 String + 应用层校验），source/status 复用
relation_source_enum / relation_status_enum（由 migrate_traceability.py 创建）。
v2：relation_source_enum 追加 OTEL_RUNTIME（运行时链路观测来源）。

用法: .venv/bin/python migrate_topology.py
执行前请确认 DATABASE_URL 指向目标库。
"""
from __future__ import annotations

import os
import re

import psycopg
from dotenv import load_dotenv

load_dotenv()

DDL = """
ALTER TYPE relation_source_enum ADD VALUE IF NOT EXISTS 'OTEL_RUNTIME';
ALTER TABLE trace_code_artifacts ADD COLUMN IF NOT EXISTS dynamic_hint VARCHAR(300) DEFAULT '';

CREATE TABLE IF NOT EXISTS trace_systems (
  id VARCHAR(160) PRIMARY KEY,
  project_id VARCHAR(40) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  kind VARCHAR(30) NOT NULL,
  name VARCHAR(120) NOT NULL,
  platform VARCHAR(20) DEFAULT '',
  owner VARCHAR(80) DEFAULT '',
  repo VARCHAR(150) DEFAULT '',
  module VARCHAR(120) DEFAULT '',
  description TEXT DEFAULT '',
  status VARCHAR(20) DEFAULT 'active',
  source relation_source_enum DEFAULT 'HUMAN',
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT uq_trace_system UNIQUE (project_id, kind, name)
);
CREATE INDEX IF NOT EXISTS idx_trace_systems_kind ON trace_systems(project_id, kind);

CREATE TABLE IF NOT EXISTS trace_system_links (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id VARCHAR(40) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  src_id VARCHAR(160) NOT NULL REFERENCES trace_systems(id) ON DELETE CASCADE,
  dst_id VARCHAR(160) NOT NULL REFERENCES trace_systems(id) ON DELETE CASCADE,
  link_type VARCHAR(30) NOT NULL,
  contract VARCHAR(300) DEFAULT '',
  topic VARCHAR(200) DEFAULT '',
  evidence VARCHAR(500) DEFAULT '',
  source relation_source_enum DEFAULT 'HUMAN',
  confidence INTEGER DEFAULT 100,
  status relation_status_enum DEFAULT 'proposed',
  confirmed_by VARCHAR(40) REFERENCES users(id) ON DELETE SET NULL,
  confirmed_at TIMESTAMPTZ,
  note TEXT DEFAULT '',
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT uq_trace_system_link UNIQUE (project_id, src_id, dst_id, link_type, contract)
);
CREATE INDEX IF NOT EXISTS idx_syslink_src ON trace_system_links(project_id, src_id, status);
CREATE INDEX IF NOT EXISTS idx_syslink_dst ON trace_system_links(project_id, dst_id, status);
"""


def dsn() -> str:
    raw = os.environ.get("DATABASE_URL", "postgresql://ai:ai_local_password@127.0.0.1:55432/ai_test_platform")
    # DATABASE_URL 是 SQLAlchemy 形式（postgresql+psycopg://…），psycopg 直连需去掉 +driver 后缀
    return re.sub(r"^postgresql\+[a-z0-9]+://", "postgresql://", raw)


def main() -> None:
    with psycopg.connect(dsn(), autocommit=True) as conn:
        with conn.cursor() as cur:
            for stmt in [s.strip() for s in DDL.split(";") if s.strip()]:
                cur.execute(stmt)
            tables = cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                "AND tablename LIKE 'trace_system%' ORDER BY 1"
            ).fetchall()
            print("拓扑表:", ", ".join(r[0] for r in tables))
    print("系统拓扑迁移完成（幂等）")


if __name__ == "__main__":
    main()
