"""Startup checks inspect existing schema and never initialize it implicitly."""
from sqlalchemy import create_engine, event, text

from app.requirement_schema import REQUIRED_TABLES, missing_tables


def test_missing_tables_are_reported_without_ddl():
    engine = create_engine('sqlite://')
    with engine.connect() as connection:
        connection.execute(text('CREATE TABLE requirements (id TEXT PRIMARY KEY)'))
        statements = []
        event.listen(connection, 'before_cursor_execute', lambda conn, cursor, statement, params, context, many: statements.append(statement))
        assert missing_tables(connection) == list(REQUIRED_TABLES[1:])
        assert statements
        assert all(not statement.lstrip().upper().startswith(('CREATE ', 'ALTER ', 'DROP ', 'INSERT ', 'UPDATE ', 'DELETE ')) for statement in statements)
    engine.dispose()


def test_initialized_test_database_is_ready(app_client):
    from app.db import engine
    with engine.connect() as connection:
        assert missing_tables(connection) == []
