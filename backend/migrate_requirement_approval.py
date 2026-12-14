"""迁移：人工需求评审当前状态与不可覆盖事件时间线。

幂等，可重复执行。AI 自动质量评估继续使用 requirement_reviews 集合，
本迁移只创建人工提交、评论、通过、驳回与重新提交所需的关系表。
"""

from __future__ import annotations

import os
import re

import psycopg
from dotenv import load_dotenv

load_dotenv()

DDL = """
CREATE TABLE IF NOT EXISTS requirement_approvals (
  id VARCHAR(40) PRIMARY KEY,
  project_id VARCHAR(40) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  requirement_id VARCHAR(40) NOT NULL UNIQUE REFERENCES requirements(id) ON DELETE CASCADE,
  status VARCHAR(20) NOT NULL DEFAULT '未提交',
  round INTEGER NOT NULL DEFAULT 0,
  submitted_by VARCHAR(40) REFERENCES users(id) ON DELETE SET NULL,
  submitted_by_name VARCHAR(80) NOT NULL DEFAULT '',
  submitted_at TIMESTAMPTZ,
  decided_by VARCHAR(40) REFERENCES users(id) ON DELETE SET NULL,
  decided_by_name VARCHAR(80) NOT NULL DEFAULT '',
  decided_at TIMESTAMPTZ,
  decision_comment TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_requirement_approvals_project_id
  ON requirement_approvals(project_id);
CREATE INDEX IF NOT EXISTS ix_requirement_approvals_requirement_id
  ON requirement_approvals(requirement_id);
CREATE INDEX IF NOT EXISTS ix_requirement_approvals_status
  ON requirement_approvals(status);

CREATE TABLE IF NOT EXISTS requirement_approval_events (
  id VARCHAR(40) PRIMARY KEY,
  approval_id VARCHAR(40) NOT NULL REFERENCES requirement_approvals(id) ON DELETE CASCADE,
  project_id VARCHAR(40) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  requirement_id VARCHAR(40) NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
  round INTEGER NOT NULL DEFAULT 0,
  action VARCHAR(20) NOT NULL,
  from_status VARCHAR(20) NOT NULL DEFAULT '',
  to_status VARCHAR(20) NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '',
  actor_id VARCHAR(40) REFERENCES users(id) ON DELETE SET NULL,
  actor_name VARCHAR(80) NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_requirement_approval_events_approval_id
  ON requirement_approval_events(approval_id);
CREATE INDEX IF NOT EXISTS ix_requirement_approval_events_project_id
  ON requirement_approval_events(project_id);
CREATE INDEX IF NOT EXISTS ix_requirement_approval_events_requirement_id
  ON requirement_approval_events(requirement_id);
CREATE INDEX IF NOT EXISTS ix_requirement_approval_events_created_at
  ON requirement_approval_events(created_at);
"""


def dsn() -> str:
    raw = os.environ.get(
        "DATABASE_URL",
        "postgresql://ai:ai_local_password@127.0.0.1:55432/ai_test_platform",
    )
    return re.sub(r"^postgresql\+[a-z0-9]+://", "postgresql://", raw)


def main() -> None:
    with psycopg.connect(dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute(DDL)
        conn.commit()
    print("人工需求评审表迁移完成（幂等）")


if __name__ == "__main__":
    main()
