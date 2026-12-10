"""问代码工具（手册第 6 章）：搜索、解释、接口、未测、源码检索、安全结果；只读。"""
from __future__ import annotations

from pathlib import Path


def _seed(tmp_path: Path) -> Path:
    import app.models  # noqa: F401
    from app import callgraph
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact

    repo = tmp_path / "code"
    (repo / "src/main/java").mkdir(parents=True)
    (repo / "src/main/java/OrderController.java").write_text(
        "public class OrderController {\n"
        "    public Object create(Long id) {\n"
        "        String sql = \"select * from orders where id=\" + id;\n"
        "        return service.createOrder(id);\n"
        "    }\n"
        "}\n", encoding="utf-8")
    (repo / "src/main/java/OrderService.java").write_text(
        "public class OrderService {\n"
        "    public Object createOrder(Long id) { return null; }\n"
        "}\n", encoding="utf-8")
    graph = callgraph.scan_repo(repo)
    callgraph.save_graph("ecommerce", str(repo), graph, repo_id="R-QA", repo_name="问代码服务")
    store.put("repos", "R-QA", {
        "id": "R-QA", "projectId": "ecommerce", "name": "问代码服务", "system": "订单域",
        "role": "backend", "url": str(repo), "branch": "main", "path": str(repo),
        "status": "已就绪", "commit": "abc", "error": "", "sizeMb": 0,
        "createdBy": "t", "createdAt": "", "lastSyncAt": "",
    })
    with SessionLocal() as db:
        db.merge(TraceApi(id="api:POST:/api/orders", project_id="ecommerce", method="POST",
                          path="/api/orders", summary="创建订单", service="order",
                          status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:order", project_id="ecommerce", repo="问代码服务",
                                   service="order", api_id="api:POST:/api/orders",
                                   file_path="src/main/java/OrderController.java",
                                   entry_point="OrderController#create", status="active"))
        db.commit()
    return repo


def _call(client, headers, name: str, args: dict):
    return client.post(f"/api/v1/agent/tools/{name}", headers=headers, json={"args": args})


def test_tool_catalog_includes_code_tools(app_client, admin_headers) -> None:
    tools = {t["name"] for t in app_client.get("/api/v1/agent/tools", headers=admin_headers).json()["data"]}
    assert {"search_symbol", "explain_method", "find_api", "list_untested_functions",
            "search_source", "security_findings"} <= tools


def test_search_and_explain(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    found = _call(app_client, admin_headers, "search_symbol",
                  {"keyword": "createOrder", "repoId": "R-QA"}).json()["data"]["result"]
    assert any(i["method"] == "OrderService#createOrder" for i in found["items"])
    assert found["repo"] == "问代码服务"

    detail = _call(app_client, admin_headers, "explain_method",
                   {"methodId": "OrderController#create", "repoId": "R-QA"}).json()["data"]["result"]
    assert detail["file"].endswith("OrderController.java")
    assert "createOrder" in detail["callees"][0]
    assert "4  " in detail["source"] or "createOrder" in detail["source"]  # 带行号源码
    assert detail["testStatus"] in ("none", "indirect", "direct")

    api = _call(app_client, admin_headers, "find_api", {"keyword": "orders"}).json()["data"]["result"]
    item = next(i for i in api["items"] if i["path"] == "/api/orders")
    assert item["entryPoint"] == "OrderController#create"

    untested = _call(app_client, admin_headers, "list_untested_functions",
                     {"repoId": "R-QA", "limit": 10}).json()["data"]["result"]
    assert untested["untestedTotal"] >= 1

    src = _call(app_client, admin_headers, "search_source",
                {"text": "select * from orders", "repoId": "R-QA"}).json()["data"]["result"]
    assert src["items"] and src["items"][0]["file"].endswith("OrderController.java")
    assert "line" in src["items"][0]


def test_security_tool_uses_latest_scan(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    import time
    task = app_client.post("/api/v1/trace/security/scan", headers=admin_headers,
                           json={"repoId": "R-QA"}).json()["data"]
    deadline = time.time() + 40
    while time.time() < deadline:
        cur = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if cur["status"] != "进行中":
            break
        time.sleep(0.2)
    assert cur["status"] == "已完成", cur

    result = _call(app_client, admin_headers, "security_findings",
                   {"repoId": "R-QA", "limit": 5}).json()["data"]["result"]
    assert result["items"]
    assert any(i["ruleId"] == "java-sql-concat" for i in result["items"])
    assert result["stats"]["total"] >= 1


def test_code_tools_are_read_only(app_client, admin_headers, tmp_path: Path) -> None:
    _seed(tmp_path)
    tools = {t["name"]: t for t in app_client.get("/api/v1/agent/tools", headers=admin_headers).json()["data"]}
    for name in ("search_symbol", "explain_method", "find_api", "list_untested_functions",
                 "search_source", "security_findings"):
        assert tools[name]["scope"] == "read"


def test_unknown_repo_lists_available(app_client, admin_headers, tmp_path: Path) -> None:
    """R1：猜错 repoId 时返回可用仓库清单与重试引导，而非裸 404。"""
    _seed(tmp_path)
    resp = _call(app_client, admin_headers, "search_symbol", {"keyword": "createOrder", "repoId": "backend"})
    assert resp.status_code in (200, 400)
    detail = resp.json()
    text = str(detail.get("detail") or detail)
    assert "仓库不存在" in text
    assert "R-QA" in text and "问代码服务" in text  # 可用仓库清单
    assert "重试" in text


def test_unknown_repo_no_repos_guides_onboarding(app_client, admin_headers) -> None:
    """R1：项目无任何仓库时，引导到「仓库接入」并如实说明。"""
    from app.store import store
    from app.routers.testing import project_scope  # noqa: F401  # 确保应用已装配
    # 隔离：清空默认项目仓库，避免受同文件其他测试的种子污染
    for r in list(store.all("repos")):
        store.delete("repos", r["id"])
    resp = _call(app_client, admin_headers, "search_symbol", {"keyword": "x", "repoId": "ghost"})
    text = str(resp.json().get("detail") or resp.json())
    assert "仓库不存在" in text
    assert "可用仓库：无" in text
