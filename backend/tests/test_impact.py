"""地基四 P0：变更影响分析（快照/git 双模式、映射、风险、降级边界）验收测试。"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


# ---------------------------------------------------------------- 纯函数
def test_file_matching_and_api_key() -> None:
    from app import impact

    assert impact._file_matches("src/main/java/A.java", "src/main/java/A.java")
    assert impact._file_matches("A.java", "module/src/main/java/A.java") is False
    assert impact._file_matches("module/A.java", "repo/module/A.java")
    # 后缀匹配把 repo 前缀差异视为同一文件；文件不同名则不应命中
    assert impact._file_matches("module/A.java", "other/module/A.java") is True
    assert impact._file_matches("module/B.java", "other/module/A.java") is False
    assert impact.api_key("get", "/api/users/{id}?x=1") == "GET /api/users/*"
    assert impact.related_key("POST /api/orders") == "POST /api/orders"
    assert impact.related_key("随便写的") is None


def test_manifest_diff() -> None:
    from app import impact

    before = {"a.java": "1", "b.java": "2", "gone.java": "3"}
    after = {"a.java": "1", "b.java": "9", "new.java": "4"}
    diff = impact.diff_manifests(before, after)
    assert diff == {"added": ["new.java"], "modified": ["b.java"], "deleted": ["gone.java"]}


def test_grade_risk() -> None:
    from app import impact

    assert impact.grade_risk(0, 0, 0)["level"] == "none"
    assert impact.grade_risk(2, 0, 2)["level"] == "low"
    assert impact.grade_risk(3, 0, 3)["level"] == "medium"
    assert impact.grade_risk(12, 1, 11)["level"] == "high"
    # 覆盖率不足会把风险抬到 medium
    assert impact.grade_risk(4, 3, 1)["level"] == "medium"
    assert any("没有用例覆盖" in r for r in impact.grade_risk(4, 3, 1)["reasons"])
    assert impact.grade_risk(2, 2, 0)["reasons"][-1].startswith("没有可重跑")


def test_capture_manifest_respects_extensions_and_excludes(tmp_path: Path) -> None:
    from app import impact

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "A.java").write_text("class A {}", encoding="utf-8")
    (tmp_path / "src" / "readme.md").write_text("跳过", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "B.js").write_text("skip", encoding="utf-8")
    manifest = impact.capture_manifest(tmp_path)
    assert set(manifest["files"]) == {"src/A.java"}
    assert manifest["count"] == 1


def test_git_changes_requires_repo(tmp_path: Path) -> None:
    from app import impact
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        impact.git_changes(tmp_path, "HEAD~1", "HEAD")
    assert "不是 git 仓库" in str(exc.value.detail)


def test_git_changes_on_real_repo(tmp_path: Path) -> None:
    from app import impact

    repo = tmp_path / "repo"
    repo.mkdir()
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@x", "PATH": "/usr/bin:/bin:/usr/local/bin"}

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)

    git("init")
    (repo / "A.java").write_text("class A {}", encoding="utf-8")
    (repo / "ignore.md").write_text("x", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "init")
    (repo / "A.java").write_text("class A { int x; }", encoding="utf-8")
    (repo / "B.java").write_text("class B {}", encoding="utf-8")
    (repo / "ignore.md").write_text("y", encoding="utf-8")

    changes = impact.git_changes(repo, "HEAD", "")
    paths = {c["path"]: c["status"] for c in changes}
    assert paths == {"A.java": "M", "B.java": "A"}  # md 不在关注扩展名内


# ---------------------------------------------------------------- API 集成
def _seed_links(pid: str = "ecommerce") -> tuple[str, str]:
    """插入 1 个接口 + 1 个代码产物 + 1 条关联用例，返回 (api_id, case_id)。"""
    from app.db import SessionLocal
    from app.store import store
    from app.trace_models import TraceApi, TraceCodeArtifact

    api_id = "api:POST:/api/impact/demo"
    case_id = "TC-IMPACT-1"
    with SessionLocal() as db:
        db.merge(TraceApi(id=api_id, project_id=pid, method="POST", path="/api/impact/demo",
                          summary="影响分析演示接口", service="impact", status="active",
                          source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:impact-demo", project_id=pid, repo="demo",
                                   service="impact", api_id=api_id,
                                   file_path="src/main/java/ImpactDemoController.java",
                                   entry_point="ImpactDemoController#create", commit_sha="abc",
                                   status="active"))
        db.commit()
    store.put("testCases", case_id, {
        "id": case_id, "projectId": pid, "title": "影响分析演示用例",
        "relatedApi": "POST /api/impact/demo", "caseType": "api", "expected": "HTTP 200",
    })
    return api_id, case_id


def test_snapshot_analysis_end_to_end(app_client, admin_headers, tmp_path: Path) -> None:
    api_id, case_id = _seed_links()
    repo = tmp_path / "repo"
    (repo / "src" / "main" / "java").mkdir(parents=True)
    controller = repo / "src" / "main" / "java" / "ImpactDemoController.java"
    controller.write_text("class ImpactDemoController {}", encoding="utf-8")
    (repo / "notes.md").write_text("x", encoding="utf-8")

    snap = app_client.post("/api/v1/trace/impact/snapshots", headers=admin_headers,
                           json={"repo": str(repo), "label": "基线"}).json()["data"]
    assert snap["fileCount"] == 1
    assert "manifest" not in snap

    # 无变更 → 风险 none
    empty = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers,
                            json={"mode": "snapshot", "repo": str(repo), "snapshotId": snap["id"]}).json()["data"]
    assert empty["changedTotal"] == 0
    assert empty["risk"]["level"] == "none"

    # 修改控制器 + 新增未登记文件
    controller.write_text("class ImpactDemoController { void x() {} }", encoding="utf-8")
    (repo / "src" / "main" / "java" / "Unregistered.java").write_text("class U {}", encoding="utf-8")

    result = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers,
                             json={"mode": "snapshot", "repo": str(repo), "snapshotId": snap["id"]}).json()["data"]
    assert result["changedTotal"] == 2
    assert [a["apiId"] for a in result["affectedApis"]] == [api_id]
    assert result["affectedApis"][0]["entryPoint"] == "ImpactDemoController#create"
    assert [c["caseId"] for c in result["recommendedCases"]] == [case_id]
    assert "ImpactDemoController.java" in result["recommendedCases"][0]["reason"]
    # 未登记文件必须显式列出，不能静默丢弃
    assert "src/main/java/Unregistered.java" in result["unmatchedFiles"]
    # 边界声明随结果返回
    assert len(result["boundaries"]) == 4
    assert any("不动点" in b for b in result["boundaries"])
    assert result["runId"].startswith("IMP-")

    # 历史分析记录
    runs = app_client.get("/api/v1/trace/impact/runs", headers=admin_headers).json()["data"]
    assert runs[0]["id"] == result["runId"]
    assert runs[0]["summary"]["recommendedCases"] == 1


def test_uncovered_api_is_listed_separately(app_client, admin_headers, tmp_path: Path) -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi, TraceCodeArtifact

    api_id = "api:GET:/api/impact/uncovered"
    with SessionLocal() as db:
        db.merge(TraceApi(id=api_id, project_id="ecommerce", method="GET",
                          path="/api/impact/uncovered", summary="无覆盖接口",
                          service="impact", status="active", source="CODE_SCAN"))
        db.merge(TraceCodeArtifact(id="code:impact-uncovered", project_id="ecommerce", repo="demo",
                                   service="impact", api_id=api_id,
                                   file_path="src/main/java/UncoveredController.java",
                                   entry_point="UncoveredController#list", status="active"))
        db.commit()

    repo = tmp_path / "repo2"
    (repo / "src" / "main" / "java").mkdir(parents=True)
    target = repo / "src" / "main" / "java" / "UncoveredController.java"
    target.write_text("class UncoveredController {}", encoding="utf-8")
    snap = app_client.post("/api/v1/trace/impact/snapshots", headers=admin_headers,
                           json={"repo": str(repo)}).json()["data"]
    target.write_text("class UncoveredController { int x; }", encoding="utf-8")

    result = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers,
                             json={"mode": "snapshot", "repo": str(repo), "snapshotId": snap["id"]}).json()["data"]
    assert [a["apiId"] for a in result["uncoveredApis"]] == [api_id]
    assert result["affectedApis"] == []
    assert result["recommendedCases"] == []
    assert result["risk"]["level"] == "none" or "没有用例覆盖" in "；".join(result["risk"]["reasons"])


def test_bad_inputs(app_client, admin_headers, tmp_path: Path) -> None:
    rel = app_client.post("/api/v1/trace/impact/snapshots", headers=admin_headers, json={"repo": "relative/path"})
    assert rel.status_code == 400
    missing = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers,
                              json={"mode": "snapshot", "repo": str(tmp_path), "snapshotId": "SNAP-404"})
    assert missing.status_code == 404
    no_snap = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers,
                              json={"mode": "snapshot", "repo": str(tmp_path)})
    assert no_snap.status_code == 400
    not_git = app_client.post("/api/v1/trace/impact/analyze", headers=admin_headers,
                              json={"mode": "git", "repo": str(tmp_path)})
    assert not_git.status_code == 400
    assert "快照对比" in not_git.json()["message"]

def test_method_level_hit_matches_prefixed_changed_path(tmp_path: Path) -> None:
    from app import impact
    from app.store import store

    # 单元验证路径归一：图文件路径无 backend/ 前缀时，变更文件仍不算未匹配
    assert impact._file_matches("backend/shang-commerce/src/main/java/A.java",
                                "shang-commerce/src/main/java/A.java") is True
