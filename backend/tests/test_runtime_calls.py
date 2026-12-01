"""运行时调用补图（手册 4.2）：Python AST 图、pytest 探针记录、合并后动态调用可见。"""
from __future__ import annotations

import time
from pathlib import Path

CALC = '''def add(a, b):
    return a + b


def apply(op, a, b):
    table = {"add": add}
    return table[op](a, b)
'''
TEST = '''from calc import apply


def test_apply():
    assert apply("add", 1, 2) == 3
'''


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "pyrepo"
    root.mkdir()
    (root / "calc.py").write_text(CALC, encoding="utf-8")
    (root / "test_calc.py").write_text(TEST, encoding="utf-8")
    return root


def _doc(root: Path, repo_id: str = "R-RT") -> None:
    import app.models  # noqa: F401
    from app.store import store

    store.put("repos", repo_id, {
        "id": repo_id, "projectId": "ecommerce", "name": "动态调用示例", "system": "示例 Python 服务",
        "role": "backend", "url": str(root), "branch": "main", "path": str(root),
        "status": "已就绪", "commit": "local", "error": "", "sizeMb": 0,
        "createdBy": "t", "createdAt": "", "lastSyncAt": "",
    })


def test_python_graph_static_miss(tmp_path: Path) -> None:
    from app import py_graph

    graph = py_graph.scan_repo(_repo(tmp_path))
    methods = graph["methods"]
    assert graph["language"] == "python"
    assert "calc.py::apply" in methods and "calc.py::add" in methods
    # 查表调用静态看不到
    assert methods["calc.py::apply"]["resolved"] == []
    # 测试按名引用 apply → 直接测试；add 没被测试走到
    assert methods["calc.py::apply"]["directTest"] is True
    assert methods["calc.py::add"]["covered"] is False


def test_merge_runtime_edges(app_client, admin_headers, tmp_path: Path) -> None:
    from app import callgraph, py_graph

    root = _repo(tmp_path)
    _doc(root)
    graph = py_graph.scan_repo(root)
    callgraph.save_graph("ecommerce", str(root), graph, repo_id="R-RT", repo_name="动态调用示例")

    merged = callgraph.merge_runtime("ecommerce", "R-RT", [
        {"callerFile": "calc.py", "callerFunc": "apply", "callerLine": 7,
         "calleeFile": "calc.py", "calleeFunc": "add", "calleeLine": 1, "count": 1},
        # 测试文件参与的边应被忽略
        {"callerFile": "test_calc.py", "callerFunc": "test_apply", "callerLine": 5,
         "calleeFile": "calc.py", "calleeFunc": "apply", "calleeLine": 6, "count": 1},
        # 运行时才发现的新函数（静态图没有）
        {"callerFile": "calc.py", "callerFunc": "apply", "callerLine": 8,
         "calleeFile": "calc.py", "calleeFunc": "dispatch", "calleeLine": 20, "count": 2},
    ])
    assert merged["addedEdges"] == 2
    assert merged["runtimeOnlyNodes"] == 1

    doc = callgraph.get_graph("ecommerce", "R-RT")
    methods = doc["methods"]
    assert "calc.py::add" in methods["calc.py::apply"]["runtimeResolved"]
    assert "calc.py::dispatch" in methods["calc.py::apply"]["runtimeResolved"]
    # 运行时边不写进静态 resolved：展示上必须可区分
    assert methods["calc.py::apply"]["resolved"] == []
    assert methods["calc.py::dispatch"]["runtimeOnly"] is True
    assert doc["stats"]["runtimeEdges"] == 2
    # 运行时执行过的函数计入「被测试走到」
    assert methods["calc.py::add"]["covered"] is True
    assert methods["calc.py::apply"]["covered"] is True

    sym = app_client.get("/api/v1/trace/callgraph/symbol?repoId=R-RT&methodId=calc.py%3A%3Aadd",
                         headers=admin_headers).json()["data"]
    assert sym["runtimeCallers"] == ["calc.py::apply"]


def test_api_run_records_runtime_calls(app_client, admin_headers, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _doc(root)
    # 扫描（Python 解析器）+ 开启真实运行
    scan = app_client.post("/api/v1/trace/callgraph/scan", headers=admin_headers,
                           json={"repoId": "R-RT"}).json()["data"]
    deadline = time.time() + 40
    while time.time() < deadline:
        cur = app_client.get(f"/api/v1/tasks/{scan['id']}", headers=admin_headers).json()["data"]
        if cur["status"] != "进行中":
            break
        time.sleep(0.2)
    assert cur["status"] == "已完成", cur
    assert "python" in (cur.get("result") or "")

    app_client.put("/api/v1/trace/tests/config", headers=admin_headers,
                   json={"enabled": True, "runner": "pytest", "timeoutSeconds": 120})
    task = app_client.post("/api/v1/trace/tests/run", headers=admin_headers,
                           json={"repoId": "R-RT"}).json()["data"]
    while time.time() < deadline:
        cur = app_client.get(f"/api/v1/tasks/{task['id']}", headers=admin_headers).json()["data"]
        if cur["status"] != "进行中":
            break
        time.sleep(0.3)
    assert cur["status"] == "已完成", cur
    assert "补图新增边" in (cur.get("result") or "")

    run = app_client.get("/api/v1/trace/tests/latest?repoId=R-RT", headers=admin_headers).json()["data"]
    assert run["status"] == "passed"
    runtime = run["runtime"]
    assert runtime["observed"] >= 1
    assert runtime["addedEdges"] >= 1  # apply → add 由运行时补上

    sym = app_client.get("/api/v1/trace/callgraph/symbol?repoId=R-RT&methodId=calc.py%3A%3Aapply",
                         headers=admin_headers).json()["data"]
    assert sym["callees"] == []                      # 静态看不到
    assert "calc.py::add" in sym["runtimeCallees"]   # 运行时补上

    graph = app_client.get("/api/v1/trace/callgraph/coverage?repoId=R-RT",
                           headers=admin_headers).json()["data"]
    assert graph["methods"] >= 2  # Python 仓库现在也有调用图与覆盖估算
