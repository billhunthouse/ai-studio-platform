"""Isolated local tables: never reset or connect to the shared PostgreSQL test/business DB."""
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.auth import create_access_token
from app.db import Base, get_db
from app.models import Project, ProjectMember, User
from app.runtime.models import Artifact, Event, Run, Step, Task
from app.agent_evaluation.models import EvaluationBase


@compiles(JSONB, "sqlite")
def jsonb_sqlite(_type, compiler, **kw):
    return "JSON"


@pytest.fixture(scope="session", autouse=True)
def prepare_database():
    # Override parent destructive session fixture for this focused suite.
    yield


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    from app.runtime import service
    from app.agent_evaluation import manifests, evaluation, fixtures
    engine = create_engine("sqlite:///" + str(tmp_path / "agent-eval.sqlite"), connect_args={"check_same_thread": False, "timeout": 10})
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (User, Project, ProjectMember, Task, Run, Step, Artifact, Event)])
    EvaluationBase.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    for module in (service, manifests, evaluation, fixtures):
        monkeypatch.setattr(module, "SessionLocal", factory)
    monkeypatch.setattr(service, "check_cancel", lambda _: None)
    with factory() as db:
        db.add_all([Project(id="p", name="项目"), Project(id="other", name="其他项目")])
        for role, name in (("管理员", "admin"), ("开发者", "editor"), ("评审者", "reviewer"), ("只读", "reader"), ("开发者", "editor2")):
            db.add(User(id=name, name=name, email=name + "@example.invalid", role=role, status="启用"))
            db.add(ProjectMember(id="member-" + name, project_id="p", user_id=name, role=role))
        db.commit()
    yield factory
    engine.dispose()


@pytest.fixture
def api(isolated):
    from app.routers.agent_eval import router
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    def local_db():
        with isolated() as db:
            yield db
    app.dependency_overrides[get_db] = local_db
    with TestClient(app) as client:
        yield client


@pytest.fixture
def headers(isolated):
    def make(user="admin", pid="p"):
        with isolated() as db:
            return {"Authorization": "Bearer " + create_access_token(db.get(User, user)), "X-Project-Id": pid}
    return make


@pytest.fixture
def target(api, headers):
    result = api.post("/api/v1/agent-eval/targets", headers=headers(), json={"name": "测试目标", "agentUrl": "http://127.0.0.1:8901",
        "commerceUrl": "http://127.0.0.1:8902/api", "environment": "test", "credential": {"authorization": "fixture-token", "customerId": "91", "orderId": "92"}})
    assert result.status_code == 200, result.text
    return result.json()["data"]


class FakeTargetClient:
    chats = []
    health_data = {"status": "up", "ready": True, "deployment": {"codeSha256": "a" * 64, "promptSha256": "b" * 64, "configSha256": "c" * 64},
        "knowledgeSnapshot": {"id": "knowledge-1", "manifestSha256": "d" * 64, "embedding": {"model": "fixture"}}}

    def __init__(self, target):
        self.target = target

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def health(self):
        from copy import deepcopy
        return deepcopy(self.health_data)

    async def chat(self, payload, authorization=None):
        self.chats.append((dict(payload), authorization))
        return {"run_id": "external-run", "trace_id": "external-trace", "conversation_id": payload.get("conversation_id", "external-conversation"),
            "conversation_key": "external-secret", "status": "ok", "agent_type": "knowledge", "answer": "测试回答", "data": {}, "tools": []}

    async def evidence(self, response, authorization=None):
        return {"trace": {"trace_id": response["trace_id"], "events": [{"event": "classify", "agent_type": "knowledge"}]},
                "run": {k: v for k, v in response.items() if k != "conversation_key"}, "errors": []}


@pytest.fixture
def external(monkeypatch):
    from copy import deepcopy
    from app.agent_evaluation import conversations, manifests, evaluation
    from app.routers import agent_eval
    FakeTargetClient.chats = []
    original = deepcopy(FakeTargetClient.health_data)
    for module in (conversations, manifests, evaluation, agent_eval):
        monkeypatch.setattr(module, "TargetClient", FakeTargetClient)
    monkeypatch.setattr(manifests, "frozen_snapshot", lambda: {"status": "unavailable", "model": None, "promptHash": "x", "rubric": "test"})
    yield FakeTargetClient
    FakeTargetClient.health_data = original
