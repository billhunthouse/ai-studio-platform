"""地基三：数据工厂（模板/数据集/环境实例造数与回收/AI 草稿/数据分级）验收测试。"""
from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


# ---------------------------------------------------------------- 假被测服务
class _FakeApi(BaseHTTPRequestHandler):
    created: list[str] = []
    deleted: list[str] = []

    def log_message(self, *args):  # 静默
        pass

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        if self.path.startswith("/admin/auth/login"):
            return self._json(200, {"code": 0, "data": {"accessToken": "tk-admin"}})
        if self.path == "/api/users":
            payload = json.loads(raw or b"{}")
            uid = f"U{len(_FakeApi.created) + 1:03d}"
            _FakeApi.created.append(uid)
            return self._json(200, {"code": 0, "data": {"id": uid, "name": payload.get("name", "")}})
        if self.path.startswith("/api/broken"):
            return self._json(500, {"code": 50001, "msg": "boom"})
        return self._json(404, {"code": 40400})

    def do_DELETE(self):  # noqa: N802
        uid = self.path.rsplit("/", 1)[-1]
        _FakeApi.deleted.append(uid)
        return self._json(200, {"code": 0})


@pytest.fixture(scope="module")
def fake_api():
    _FakeApi.created = []
    _FakeApi.deleted = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeApi)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


# ---------------------------------------------------------------- 数据集（零外部副作用）
def test_dataset_template_run_and_export(app_client, admin_headers) -> None:
    resp = app_client.post("/api/v1/data-templates", headers=admin_headers, json={
        "name": "下单用户档案",
        "kind": "dataset",
        "count": 5,
        "fields": [
            {"name": "姓名", "type": "name"},
            {"name": "手机号", "type": "phone"},
            {"name": "邮箱", "type": "template", "value": "u${seq}@example.com"},
        ],
    })
    assert resp.status_code == 200, resp.text
    template = resp.json()["data"]

    task = app_client.post(f"/api/v1/data-templates/{template['id']}/run", headers=admin_headers, json={}).json()["data"]
    deadline = time.time() + 15
    while time.time() < deadline:
        current = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if current["status"] != "进行中":
            break
        time.sleep(0.2)
    assert current["status"] == "已完成", current
    assert "数据集" in current["result"]

    datasets = app_client.get("/api/v1/data-sets?kind=dataset", headers=admin_headers).json()["data"]
    mine = [d for d in datasets if d.get("templateId") == template["id"]]
    assert mine, "应生成数据集"
    dataset = mine[0]
    assert dataset["rowCount"] == 5
    assert dataset["rows"][0]["邮箱"] == "u1@example.com"
    assert dataset["rows"][2]["手机号"] == "13900000003"
    assert dataset["rows"][4]["姓名"].endswith("005")

    csv_resp = app_client.get(f"/api/v1/data-sets/{dataset['id']}/export.csv", headers=admin_headers)
    assert csv_resp.status_code == 200
    lines = csv_resp.text.strip().splitlines()
    assert lines[0] == "姓名,手机号,邮箱"
    assert len(lines) == 6


def test_grade_guard_rejects_masked(app_client, admin_headers) -> None:
    resp = app_client.post("/api/v1/data-templates", headers=admin_headers, json={
        "name": "脱敏生产数据", "kind": "dataset", "grade": "masked",
        "fields": [{"name": "id", "type": "seq"}],
    })
    assert resp.status_code == 400
    assert "合规" in resp.json()["message"]


def test_template_validation(app_client, admin_headers) -> None:
    bad_path = app_client.post("/api/v1/data-templates", headers=admin_headers, json={
        "name": "非法步骤", "kind": "env-instance",
        "steps": [{"name": "s1", "method": "POST", "path": "no-slash"}],
    })
    assert bad_path.status_code == 400

    no_fields = app_client.post("/api/v1/data-templates", headers=admin_headers, json={
        "name": "空字段", "kind": "dataset", "fields": [],
    })
    assert no_fields.status_code == 400


# ---------------------------------------------------------------- 环境实例（真实造数 + 回收）
def test_plant_and_reclaim(app_client, admin_headers, fake_api) -> None:
    from app import data_factory
    from app.case_runner import Env

    env = Env(base_url=fake_api, admin_user="admin", admin_pass="x", c_phone="1", c_sms="1")
    template = {
        "id": "DFTM-TEST",
        "name": "用户+订单",
        "kind": "env-instance",
        "ttlHours": 2,
        "steps": [
            {
                "name": "建用户", "method": "POST", "path": "/api/users",
                "body": {"name": "测试${seq}"},
                "extract": [{"name": "userId", "path": "$.data.id"}],
                "save": [{"path": "$.data.id", "deletePath": "/api/users/${userId}"}],
            },
        ],
    }
    progress: list[tuple[int, str]] = []
    doc = data_factory.plant("ecommerce", template, env, 3, lambda p, m=None: progress.append((p, m or "")))
    assert doc["rowCount"] == 3
    assert doc["kind"] == "env-instance"
    assert doc["ttlAt"]
    assert [m["resourceId"] for m in doc["manifest"]] == ["U001", "U002", "U003"]
    assert doc["manifest"][0]["deletePath"] == "/api/users/U001"
    assert progress and progress[-1][0] >= 89

    result = data_factory.reclaim("ecommerce", doc, env)
    assert result["reclaimedCount"] == 3
    assert result["residual"] == []
    assert _FakeApi.deleted == ["U001", "U002", "U003"]

    # 二次回收：已标记，无需重复
    again = data_factory.reclaim_executor({"projectId": "ecommerce", "payload": {"datasetId": doc["id"]}}, lambda *a: None)
    assert "已回收过" in again


def test_plant_failure_reports_step(app_client, fake_api) -> None:
    from app import data_factory
    from app.case_runner import Env

    env = Env(base_url=fake_api, admin_user="admin", admin_pass="x", c_phone="1", c_sms="1")
    template = {
        "id": "DFTM-FAIL", "name": "坏接口", "kind": "env-instance",
        "steps": [{"name": "坏步骤", "method": "POST", "path": "/api/broken", "body": {}}],
    }
    with pytest.raises(RuntimeError) as exc:
        data_factory.plant("ecommerce", template, env, 1, lambda *a: None)
    assert "坏步骤" in str(exc.value)
    assert "HTTP 500" in str(exc.value)


def test_reclaim_residual_when_no_delete_path(app_client, fake_api) -> None:
    from app import data_factory
    from app.case_runner import Env

    env = Env(base_url=fake_api, admin_user="admin", admin_pass="x", c_phone="1", c_sms="1")
    doc = data_factory.create_instance_set(
        "ecommerce", name="无删除路径", manifest=[{"step": "s", "resourceId": "X1", "deletePath": ""}],
        variables={}, ttl_hours=1,
    )
    result = data_factory.reclaim("ecommerce", doc, env)
    assert result["reclaimedCount"] == 0
    assert result["residual"][0]["reason"].startswith("模板未声明删除路径")


# ---------------------------------------------------------------- AI 造数草稿（两段式 + 白名单）
def test_ai_draft_sanitized(app_client, admin_headers, monkeypatch) -> None:
    def fake_chat(_system, _user):
        return {
            "name": "电商下单用户",
            "kind": "dataset",
            "count": "many",  # 非数字 → 回落 20
            "fields": [
                {"name": "姓名", "type": "name"},
                {"name": "邮箱", "type": "template", "value": "${姓名}@example.com"},
                {"name": "非法字段", "type": "sql"},  # 类型不在白名单
            ],
        }

    monkeypatch.setattr("app.llm.chat_json", fake_chat)
    resp = app_client.post("/api/v1/data-templates/ai-draft", headers=admin_headers,
                           json={"prompt": "生成 20 个用户档案，姓名与邮箱属于同一人"})
    assert resp.status_code == 200, resp.text
    draft = resp.json()["data"]
    assert draft["name"] == "电商下单用户"
    assert [f["name"] for f in draft["fields"]] == ["姓名", "邮箱"]
    assert draft["count"] == 20
    assert any("不在白名单" in c for c in draft["conflicts"])
    # 草稿不落库：模板列表里没有它
    names = [t["name"] for t in app_client.get("/api/v1/data-templates", headers=admin_headers).json()["data"]]
    assert "电商下单用户" not in names


def test_ai_draft_unavailable(app_client, admin_headers, monkeypatch) -> None:
    from app.llm import LLMUnavailable

    def boom(*_a):
        raise LLMUnavailable("未配置 LLM_API_KEY")

    monkeypatch.setattr("app.llm.chat_json", boom)
    resp = app_client.post("/api/v1/data-templates/ai-draft", headers=admin_headers, json={"prompt": "造点数据"})
    assert resp.status_code == 503
    assert "可手工填写" in resp.json()["message"]


# ---------------------------------------------------------------- 环境台账
def test_environment_ledger(app_client, admin_headers) -> None:
    resp = app_client.post("/api/v1/environments", headers=admin_headers, json={
        "name": "预发环境", "baseUrl": "http://10.1.1.1:8080/", "purpose": "回归",
        "owner": "张三", "baselineVersion": "v3", "adminUser": "root", "adminPass": "secret",
    })
    assert resp.status_code == 200, resp.text
    env = resp.json()["data"]
    assert env["baseUrl"] == "http://10.1.1.1:8080"
    assert "credentials" not in env

    listed = app_client.get("/api/v1/environments", headers=admin_headers).json()["data"]
    mine = next(e for e in listed if e["id"] == env["id"])
    assert mine["hasCredentials"] is True
    assert mine["purpose"] == "回归"

    bad = app_client.post("/api/v1/environments", headers=admin_headers,
                          json={"name": "坏地址", "baseUrl": "ftp://x"})
    assert bad.status_code == 400

    from app import environments
    resolved = environments.get_env_by_id("ecommerce", env["id"])
    assert resolved.admin_pass == "secret"

    app_client.delete(f"/api/v1/environments/{env['id']}", headers=admin_headers)
    listed = app_client.get("/api/v1/environments", headers=admin_headers).json()["data"]
    assert all(e["id"] != env["id"] for e in listed)

# ---------------------------------------------------------------- JSON Schema 造数
SCHEMA = {
    "type": "object",
    "properties": {
        "userId": {"type": "integer", "minimum": 1001, "maximum": 1100},
        "name": {"type": "string", "minLength": 6},
        "email": {"type": "string", "format": "email"},
        "level": {"type": "string", "enum": ["普通", "黄金", "铂金"]},
        "vip": {"type": "boolean"},
        "tags": {"type": "array", "items": {"type": "string"}, "minItems": 2},
        "profile": {"type": "object", "properties": {"city": {"type": "string"}}},
    },
}


def test_schema_generation_types_and_consistency() -> None:
    from app import data_factory

    rows, columns = data_factory.build_rows_from_schema(SCHEMA, 5)
    assert columns == ["userId", "name", "email", "level", "vip", "tags", "profile"]
    assert len(rows) == 5
    first = rows[0]
    assert first["userId"] == 1001 and rows[4]["userId"] == 1005
    assert first["email"] == "user001@example.com"
    assert len(first["name"]) >= 6
    assert first["level"] == "普通" and rows[3]["level"] == "普通"  # 3 个枚举循环
    assert first["vip"] is False and rows[1]["vip"] is True
    assert isinstance(first["tags"], list) and len(first["tags"]) == 2
    assert first["profile"]["city"].startswith("city")
    # 确定性：同输入同输出
    again, _ = data_factory.build_rows_from_schema(SCHEMA, 5)
    assert again == rows


def test_schema_validation_errors(app_client, admin_headers) -> None:
    base = {"name": "坏 Schema", "kind": "dataset"}
    assert app_client.post("/api/v1/data-templates", headers=admin_headers,
                           json={**base, "jsonSchema": {"type": "array"}}).status_code == 400
    assert app_client.post("/api/v1/data-templates", headers=admin_headers,
                           json={**base, "jsonSchema": {"type": "object", "properties": {}}}).status_code == 400
    assert app_client.post("/api/v1/data-templates", headers=admin_headers,
                           json={**base, "jsonSchema": {"type": "object",
                                                        "properties": {"x": {"type": "timestamp"}}}}).status_code == 400
    deep: dict = {"type": "string"}
    for _ in range(6):
        deep = {"type": "object", "properties": {"n": deep}}
    assert app_client.post("/api/v1/data-templates", headers=admin_headers,
                           json={**base, "jsonSchema": {"type": "object", "properties": {"a": deep}}}).status_code == 400


def test_schema_template_run_produces_dataset(app_client, admin_headers) -> None:
    resp = app_client.post("/api/v1/data-templates", headers=admin_headers, json={
        "name": "JSSchema 用户档案", "kind": "dataset", "count": 3, "jsonSchema": SCHEMA,
    })
    assert resp.status_code == 200, resp.text
    template = resp.json()["data"]
    assert template["jsonSchema"]["type"] == "object"

    task = app_client.post(f"/api/v1/data-templates/{template['id']}/run", headers=admin_headers, json={}).json()["data"]
    import time
    deadline = time.time() + 15
    while time.time() < deadline:
        cur = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if cur["status"] != "进行中":
            break
        time.sleep(0.2)
    assert cur["status"] == "已完成", cur

    datasets = app_client.get("/api/v1/data-sets?kind=dataset", headers=admin_headers).json()["data"]
    mine = next(d for d in datasets if d.get("templateId") == template["id"])
    assert mine["rowCount"] == 3
    assert mine["columns"] == ["userId", "name", "email", "level", "vip", "tags", "profile"]
    assert mine["rows"][2]["email"] == "user003@example.com"

    csv_resp = app_client.get(f"/api/v1/data-sets/{mine['id']}/export.csv", headers=admin_headers)
    assert csv_resp.status_code == 200
    assert csv_resp.text.splitlines()[0].startswith("userId,name,email")
