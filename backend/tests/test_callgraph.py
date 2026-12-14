"""地基四 P1：调用图解析、接口调用链、方法级变更影响。"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x",
    "GIT_TERMINAL_PROMPT": "0",
    "PATH": "/usr/bin:/bin:/usr/local/bin",
}

JAVA = {
    "src/main/java/com/demo/OrderController.java": """package com.demo;
@RestController
public class OrderController {
    private final OrderService orderService;
    public OrderController(OrderService orderService) { this.orderService = orderService; }
    @PostMapping("/api/orders")
    public Object create(Long userId) {
        return orderService.createOrder(userId);
    }
    @GetMapping("/api/orders/{id}")
    public Object detail(Long id) {
        return orderService.getOrder(id);
    }
}
""",
    "src/main/java/com/demo/OrderService.java": """package com.demo;
public class OrderService {
    private OrderRepository orderRepository;
    public Object createOrder(Long userId) {
        lock(userId);
        return orderRepository.insert(userId);
    }
    public Object getOrder(Long id) {
        return orderRepository.selectById(id);
    }
    private void lock(Long userId) {
        // redis.lock(userId)
    }
}
""",
    "src/main/java/com/demo/OrderRepository.java": """package com.demo;
public class OrderRepository {
    public Object insert(Long userId) { return null; }
    public Object selectById(Long id) { return null; }
}
""",
    "src/test/java/com/demo/OrderServiceTest.java": """package com.demo;
public class OrderServiceTest {
    public void testOrder() {
        service.createOrder(1L);
        service.getOrder(1L);
    }
}
""",
}


@pytest.fixture()
def java_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "java"
    for rel, content in JAVA.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return repo


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=GIT_ENV)


# ---------------------------------------------------------------- 解析
def test_scan_and_chain(java_repo: Path) -> None:
    from app import callgraph

    graph = callgraph.scan_repo(java_repo)
    stats = graph["stats"]
    assert stats["classes"] == 3
    assert stats["methods"] == 7
    assert stats["testMatchedMethods"] == 5  # 测试引用 2 个 + 沿调用最多三层（insert/lock/selectById）
    assert "不执行代码" in stats["coverageNote"]

    chain = callgraph.chain(graph["methods"], "OrderController#create")
    ids = [node["id"] for node in chain["nodes"]]
    assert "OrderService#createOrder" in ids
    assert "OrderRepository#insert" in ids
    assert chain["coverage"] == {"covered": 3, "total": 4, "ratio": 0.75}
    assert chain["truncated"] is False

    missing = callgraph.chain(graph["methods"], "NoSuch#method")
    assert missing["nodes"] == []


def test_ancestors_reverse(java_repo: Path) -> None:
    from app import callgraph

    methods = callgraph.scan_repo(java_repo)["methods"]
    result = callgraph.ancestors(methods, ["OrderRepository#insert"])
    assert "OrderService#createOrder" in result
    assert "OrderController#create" in result
    assert result["OrderController#create"]["minDepth"] == 2
    assert result["OrderController#create"]["path"][0] == "OrderController#create"


def test_changed_methods_by_line_hunks(tmp_path: Path, java_repo: Path) -> None:
    from app import callgraph

    _git("init", "-b", "main", cwd=java_repo)
    _git("add", ".", cwd=java_repo)
    _git("commit", "-m", "init", cwd=java_repo)
    service = java_repo / "src/main/java/com/demo/OrderService.java"
    text = service.read_text(encoding="utf-8").replace(
        "return orderRepository.insert(userId);",
        "validate(userId);\n        return orderRepository.insert(userId);",
    )
    service.write_text(text, encoding="utf-8")
    _git("commit", "-am", "change", cwd=java_repo)

    diff = callgraph.changed_methods(java_repo, "HEAD~1", "HEAD")
    ids = [m["id"] for m in diff["methods"]]
    assert "OrderService#createOrder" in ids
    assert "OrderService#getOrder" not in ids


def test_changed_methods_for_python_repo(tmp_path: Path) -> None:
    from app import callgraph

    repo = tmp_path / "py"
    repo.mkdir()
    target = repo / "service.py"
    target.write_text("def alpha():\n    return 1\n\ndef beta():\n    return 2\n", encoding="utf-8")
    _git("init", "-b", "main", cwd=repo)
    _git("add", ".", cwd=repo)
    _git("commit", "-m", "init", cwd=repo)
    target.write_text("def alpha():\n    return 3\n\ndef beta():\n    return 2\n", encoding="utf-8")
    _git("commit", "-am", "change alpha", cwd=repo)

    diff = callgraph.changed_methods(repo, "HEAD~1", "HEAD")
    ids = [m["id"] for m in diff["methods"]]
    assert "service.py::alpha" in ids
    assert "service.py::beta" not in ids


# ---------------------------------------------------------------- API
def _seed_api(pid: str, api_id: str, path: str, entry: str) -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceCodeArtifact

    with SessionLocal() as db:
        db.merge(TraceApi(id=api_id, project_id=pid, method="POST", path=path,
                          summary="调用链演示", service="demo", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id=f"code:{api_id}", project_id=pid, repo="demo",
                                   service="demo", api_id=api_id,
                                   file_path="src/main/java/com/demo/OrderController.java",
                                   entry_point=entry, status="active"))
        db.commit()


def _wait(client, headers, task_id: str, timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        cur = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
        if cur["status"] != "进行中":
            return cur
        time.sleep(0.2)
    raise AssertionError("timeout")


def test_scan_api_and_chain_views(app_client, admin_headers, java_repo: Path) -> None:
    _seed_api("ecommerce", "api:POST:/api/orders", "/api/orders", "OrderController#create")

    task = app_client.post("/api/v1/trace/callgraph/scan", headers=admin_headers,
                           json={"repo": str(java_repo)}).json()["data"]
    assert _wait(app_client, admin_headers, task["id"])["status"] == "已完成"

    summary = app_client.get("/api/v1/trace/callgraph/summary", headers=admin_headers).json()["data"]
    assert summary["ready"] is True
    assert summary["stats"]["methods"] >= 7  # 汇总包含同项目内其他测试写入的调用图

    apis = app_client.get("/api/v1/trace/callgraph/apis", headers=admin_headers).json()["data"]
    row = next(r for r in apis["items"] if r["apiId"] == "api:POST:/api/orders")
    assert row["chainSize"] == 4 and row["covered"] == 3
    assert row["missing"] is False
    assert "静态估算" in apis["stats"]["note"]

    chain = app_client.get("/api/v1/trace/callgraph/api?apiId=api:POST:/api/orders",
                           headers=admin_headers).json()["data"]
    assert [n["level"] for n in chain["nodes"]][:2] == [0, 1]
    assert any(n["covered"] for n in chain["nodes"])

    missing = app_client.get("/api/v1/trace/callgraph/api?apiId=api:POST:/nope", headers=admin_headers)
    assert missing.status_code == 404


def test_method_level_impact(app_client, admin_headers, java_repo: Path) -> None:
    """改 Service 方法 → 经调用链反查到 Controller 接口（文件级匹配不到 Controller 时也能命中）。"""
    _seed_api("ecommerce", "api:POST:/api/orders", "/api/orders", "OrderController#create")
    task = app_client.post("/api/v1/trace/callgraph/scan", headers=admin_headers,
                           json={"repo": str(java_repo)}).json()["data"]
    _wait(app_client, admin_headers, task["id"])

    _git("init", "-b", "main", cwd=java_repo)
    _git("add", ".", cwd=java_repo)
    _git("commit", "-m", "init", cwd=java_repo)
    service = java_repo / "src/main/java/com/demo/OrderService.java"
    service.write_text(service.read_text(encoding="utf-8").replace(
        "lock(userId);", "lock(userId);\n        audit(userId);"), encoding="utf-8")
    _git("commit", "-am", "change service", cwd=java_repo)

    result = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers, json={
        "mode": "git", "repo": str(java_repo), "baseRef": "HEAD~1", "headRef": "HEAD",
    }).json()["data"]
    assert result["methodLevel"] is True
    assert any(m["id"] == "OrderService#createOrder" for m in result["changedMethods"])
    # 无用例覆盖时接口落在 uncoveredApis（语义：不混入回归推荐），两者都要看
    affected = {a["apiId"]: a for a in result["affectedApis"] + result["uncoveredApis"]}
    assert "api:POST:/api/orders" in affected
    method_info = affected["api:POST:/api/orders"]["methods"]
    assert method_info and method_info[0]["depth"] == 1
    assert "方法级" in result["methodLevelNote"]

    snapshot_note = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers, json={
        "mode": "snapshot", "repo": str(java_repo), "snapshotId": "SNAP-NOT-EXIST",
    })
    assert snapshot_note.status_code == 404
