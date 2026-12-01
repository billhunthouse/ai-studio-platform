"""接口用例对照（手册 3.3）：覆盖、缺口、全是跳过、悬空引用、按仓库过滤。"""
from __future__ import annotations


def _seed(tmp_path=None):
    import app.models  # noqa: F401
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact

    with SessionLocal() as db:
        for api_id, method, path in (
            ("api:POST:/api/orders/{id}", "POST", "/api/orders/{id}"),
            ("api:GET:/api/coupons", "GET", "/api/coupons"),
            ("api:GET:/api/x", "GET", "/api/x"),
        ):
            db.merge(TraceApi(id=api_id, project_id="ecommerce", method=method, path=path,
                              summary=path, service="s", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:order", project_id="ecommerce", repo="订单服务",
                                   service="s", api_id="api:POST:/api/orders/{id}",
                                   file_path="src/main/java/C.java", entry_point="C#create",
                                   status="active"))
        db.commit()

    def case(case_id: str, title: str, related: str, verdict: str = "") -> None:
        store.put("testCases", case_id, {
            "id": case_id, "projectId": "ecommerce", "title": title, "relatedApi": related,
            "caseType": "api", "lastRun": {"verdict": verdict} if verdict else {},
        })

    case("TC-1", "支付订单", "POST /api/orders/123")        # 归一化后命中 /api/orders/*
    case("TC-2", "查券", "GET /api/coupons?page=1")         # 去 query 后命中
    case("TC-3", "悬空用例", "GET /api/ghost")              # 代码里没有
    case("TC-4", "全跳过的接口", "GET /api/x", "跳过")       # 该接口用例全是跳过
    case("TC-5", "功能用例", "")                             # 无 relatedApi，不计入


def test_compare_basic(app_client, admin_headers) -> None:
    _seed()
    data = app_client.get("/api/v1/trace/codes/cases-compare", headers=admin_headers).json()["data"]
    stats = data["stats"]
    assert stats["interfaces"] == 3
    assert stats["withCases"] == 3          # orders / coupons / x
    assert stats["withoutCases"] == 0
    assert stats["apiCases"] == 4           # TC-1..TC-4（TC-5 不计）
    assert stats["matchedCases"] == 3
    assert stats["unmatchedCases"] == 1
    assert data["unmatchedCases"][0]["caseId"] == "TC-3"
    assert stats["allSkipped"] == 1
    assert data["allSkippedInterfaces"][0]["path"] == "/api/x"


def test_compare_repo_filter(app_client, admin_headers, tmp_path) -> None:
    from app import callgraph
    from app.store import store

    repo = tmp_path / "r"
    (repo / "src/main/java").mkdir(parents=True)
    (repo / "src/main/java/C.java").write_text(
        "public class C {\n    public Object create(Long id) { return null; }\n}\n", encoding="utf-8")
    graph = callgraph.scan_repo(repo)
    callgraph.save_graph("ecommerce", str(repo), graph, repo_id="R-MATCH", repo_name="订单服务")
    store.put("repos", "R-MATCH", {
        "id": "R-MATCH", "projectId": "ecommerce", "name": "订单服务", "system": "订单域",
        "role": "backend", "url": str(repo), "branch": "main", "path": str(repo),
        "status": "已就绪", "commit": "abc", "error": "", "sizeMb": 0,
        "createdBy": "t", "createdAt": "", "lastSyncAt": "",
    })
    _seed()
    data = app_client.get("/api/v1/trace/codes/cases-compare?repoId=R-MATCH",
                          headers=admin_headers).json()["data"]
    assert data["repoName"] == "订单服务"
    assert data["stats"]["interfaces"] == 1          # 只保留该仓库调用图里的入口
    assert data["stats"]["withCases"] == 1
    # 悬空判定基于全项目：TC-1/TC-2 匹配到其他仓库的接口，不算悬空；只有 TC-3 真悬空
    assert {u["caseId"] for u in data["unmatchedCases"]} == {"TC-3"}
