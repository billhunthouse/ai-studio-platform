from __future__ import annotations

import os
import tempfile
from pathlib import Path

# 默认用共享测试库；并行会话（多窗口/多 agent 同时跑 pytest）可用 TEST_DATABASE_URL
# 指向独立库，避免两边 session fixture 互相 drop 表导致伪失败。
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://ai:ai_local_password@127.0.0.1:55432/ai_test_platform_test",
)
os.environ["APP_ENV"] = "test"
os.environ["APP_SECRET"] = "test-secret-for-pytest-only-0123456789"
os.environ["SEED_ADMIN_PASSWORD"] = "Admin@12345"
os.environ["FRONTEND_URL"] = "http://localhost:8443"
os.environ["LLM_API_KEY"] = "test-key"
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:8010/v1"
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="ast-test-uploads-")

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session", autouse=True)
def prepare_database():
    import app.models  # noqa: F401 - registers tables on Base.metadata
    import app.trace_models  # noqa: F401 - 追溯表（变更影响/追溯测试需要）
    import app.requirement_recovery_models  # noqa: F401 - 候选需求证据层
    import app.runtime.models  # Register all FK dependents even in a single-file test invocation.
    import app.knowledge_jobs
    from app.db import Base, engine
    assert engine.url.database == "ai_test_platform_test", "Refuse to reset a non-test database"
    from sqlalchemy import text
    # requirement_prd 不在 ORM 元数据中，先删（外键依赖 requirements，否则 drop_all 失败）
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS requirement_prd CASCADE"))
    Base.metadata.drop_all(engine)
    # 追溯模型的 ENUM 以 create_type=False 声明（生产由 001-schema.sql 创建），测试库在此补齐
    with engine.begin() as conn:
        conn.execute(text("DROP TYPE IF EXISTS entity_type_enum, relation_type_enum, "
                          "relation_source_enum, relation_status_enum CASCADE"))
        for ddl in (
            "CREATE TYPE entity_type_enum AS ENUM ('requirement','page','api','code_artifact','table')",
            "CREATE TYPE relation_type_enum AS ENUM ('SPLITS_INTO','TRIGGERS','EXPOSED_BY',"
            "'READS_WRITES','CROSS_DB_READ','DERIVED_FROM')",
            "CREATE TYPE relation_source_enum AS ENUM ('SPEC','CODE_SCAN','DOC_PARSE','HUMAN','AI_INFER','OTEL_RUNTIME')",
            "CREATE TYPE relation_status_enum AS ENUM ('proposed','confirmed','stale','rejected')",
        ):
            conn.execute(text(ddl))
    Base.metadata.create_all(engine)
    # requirement_prd 不在 ORM 模型中（生产由 migrate_prd.py 创建），测试库在此补齐
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS requirement_prd (
              requirement_id VARCHAR(40) PRIMARY KEY REFERENCES requirements(id) ON DELETE CASCADE,
              project_id VARCHAR(40) NOT NULL,
              doc JSONB NOT NULL,
              domain VARCHAR(60),
              coverage INTEGER DEFAULT 0,
              generated_at TIMESTAMPTZ DEFAULT now(),
              updated_at TIMESTAMPTZ DEFAULT now()
            )
        """))
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_prd_project ON requirement_prd(project_id)"))
    yield


@pytest.fixture(scope="session")
def app_client():
    from app.main import app
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="session")
def admin_headers(app_client):
    response = app_client.post("/api/v1/auth/login", json={"email": "zhangwei@corp.com", "password": "Admin@12345"})
    assert response.status_code == 200, response.text
    token = response.json()["data"]["accessToken"]
    return {"Authorization": f"Bearer {token}", "X-Project-Id": "ecommerce"}


def login_headers(client: TestClient, email: str, password: str, project: str = "ecommerce") -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['data']['accessToken']}", "X-Project-Id": project}


@pytest.fixture
def fake_llm(monkeypatch):
    def fake_chat(system: str, _user: str):
        if "需求分析师" in system:
            return {"children": [
                {"title": "会员等级展示", "description": "展示等级", "priority": "P0", "points": ["等级"]},
                {"title": "积分明细", "description": "查看积分", "priority": "P1", "points": ["分页"]},
            ]}
        if "测试工程师" in system:
            return {"cases": [
                {"title": "会员等级正确展示", "module": "会员", "type": "正向", "priority": "P0", "precondition": "已登录", "steps": ["进入会员中心"], "expected": "展示等级"},
                {"title": "积分为 0 空状态", "module": "会员", "type": "边界", "priority": "P1", "precondition": "积分为 0", "steps": ["进入会员中心"], "expected": "空状态"},
            ]}
        return {}

    monkeypatch.setattr("app.llm.chat_json", fake_chat)

    def fake_text(system: str, user: str, _model=None):
        return f"测试模型回答：{user[:60]}", {"prompt": 100, "completion": 40}

    monkeypatch.setattr("app.routers.ai.chat_text", fake_text)
    def fake_artifact(system, payload, schema):
        return {"flow": payload["title"], "pages": [
            {"name": payload["title"] + "概览", "sections": [{"name": "需求", "items": [payload.get("description", "")]}]},
            {"name": payload["title"] + "明细", "sections": []},
        ]}, {"model": "unit-fixture", "promptVersion": "test"}
    monkeypatch.setattr("app.artifact_generation.call", fake_artifact)
    return fake_chat


FIXTURE_MCP = str(Path(__file__).parent / "fixtures" / "echo_mcp.py")
