"""Read-only readiness check for the existing requirement storage tables."""
from sqlalchemy import inspect

from .db import engine

REQUIRED_TABLES = ('requirements', 'requirement_approvals', 'requirement_approval_events', 'requirement_prd')


def missing_tables(connection):
    inspector = inspect(connection)
    return [name for name in REQUIRED_TABLES if not inspector.has_table(name)]


def main():
    with engine.connect() as connection:
        missing = missing_tables(connection)
    if missing:
        raise SystemExit('需求模块数据库未就绪，缺少表：' + ', '.join(missing)
                         + '。请由环境管理员按既有初始化流程处理；本检查不会修改数据库。')
    print('需求与人工评审数据库只读就绪检查通过')


if __name__ == '__main__':
    main()
