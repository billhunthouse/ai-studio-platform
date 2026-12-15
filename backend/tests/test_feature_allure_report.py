"""row33 Allure 报告：结果目录生成、状态映射、步骤、HTML 渲染、zip、CLI 缺失降级。"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from app import allure_report


# ---------------- 状态 / 严重程度映射 ----------------

@pytest.mark.parametrize("raw,expected", [
    ("通过", "passed"), ("passed", "passed"), ("PASS", "passed"), ("成功", "passed"),
    ("失败", "failed"), ("failed", "failed"), ("fail", "failed"),
    ("跳过", "skipped"), ("skipped", "skipped"),
    ("阻塞", "broken"), ("error", "broken"), ("错误", "broken"),
    ("", "unknown"), ("不存在", "unknown"),
])
def test_status_normalization(raw, expected):
    assert allure_report._norm_status(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("1", "blocker"), ("2", "critical"), ("3", "normal"), ("4", "minor"),
    ("blocker", "blocker"), ("critical", "critical"),
    ("", "normal"), ("未知", "normal"),
])
def test_severity_normalization(raw, expected):
    assert allure_report._norm_severity(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    (0.42, 420),      # 浮点小于 100 按秒
    (3, 3000),        # 整数小于 100 按秒
    (420, 420),       # 大于等于 100 按毫秒
    (1500, 1500),
    ("1.5", 1500),
    ("2s", 2000),
    ("420ms", 420),
    ("", 0),
    (None, 0),
])
def test_duration_normalization(raw, expected):
    assert allure_report._ms(raw) == expected


# ---------------- 结果目录 ----------------

def _cases():
    return [
        {"id": "TC-1", "name": "通过用例", "status": "通过", "duration": 0.4,
         "severity": "critical", "owner": "文炫", "feature": "鉴权"},
        {"id": "TC-2", "name": "失败用例", "status": "失败", "duration": 0.9,
         "message": "assert 1 == 2", "trace": "test_x.py:10",
         "steps": [{"name": "步骤A", "status": "通过", "duration": 0.1},
                   {"name": "步骤B", "status": "失败", "duration": 0.05, "message": "断言失败"}]},
        {"id": "TC-3", "name": "跳过用例", "status": "跳过", "duration": 0},
    ]


def test_build_results_writes_one_file_per_case(tmp_path):
    results = tmp_path / "allure-results"
    built = allure_report.build_results(
        results, suite_name="回归套件", cases=_cases(),
        environment={"项目": "ecommerce"}, started_ms=1765500000000)
    assert built["written"] == 3
    assert len(list(results.glob("*-result.json"))) == 3


def test_result_json_has_all_required_fields(tmp_path):
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    for path in results.glob("*-result.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in ("uuid", "name", "status", "statusDetails", "stage", "start", "stop",
                    "labels", "steps", "attachments"):
            assert key in data, f"{path.name} 缺字段 {key}"
        assert data["stage"] == "finished"
        assert data["stop"] >= data["start"]


def test_status_distribution_is_correct(tmp_path):
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    statuses = {}
    for path in results.glob("*-result.json"):
        s = json.loads(path.read_text(encoding="utf-8"))["status"]
        statuses[s] = statuses.get(s, 0) + 1
    assert statuses == {"passed": 1, "failed": 1, "skipped": 1}


def test_failure_details_preserved(tmp_path):
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in results.glob("*-result.json")]
    # glob 顺序不保证，按 name 定位而不是取第一条
    failed = next(r for r in rows if r["name"] == "失败用例")
    assert failed["status"] == "failed"
    assert failed["statusDetails"]["message"] == "assert 1 == 2"
    assert failed["statusDetails"]["trace"] == "test_x.py:10"
    assert len(failed["steps"]) == 2
    assert failed["steps"][1]["status"] == "failed"
    assert failed["steps"][1]["statusDetails"]["message"] == "断言失败"


def test_labels_include_severity_owner_feature(tmp_path):
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in results.glob("*-result.json")]
    passed = next(r for r in rows if r["status"] == "passed")
    labels = {l["name"]: l["value"] for l in passed["labels"]}
    assert labels["severity"] == "critical"
    assert labels["owner"] == "文炫"
    assert labels["feature"] == "鉴权"
    assert labels["suite"] == "S"
    assert labels["framework"] == "ai-studio-platform"


def test_environment_and_categories_written(tmp_path):
    results = tmp_path / "r"
    allure_report.build_results(
        results, suite_name="S", cases=_cases(),
        environment={"项目": "ecommerce", "环境": "staging"})
    env = (results / "environment.properties").read_text(encoding="utf-8")
    assert "项目=ecommerce" in env
    assert "环境=staging" in env
    cats = json.loads((results / "categories.json").read_text(encoding="utf-8"))
    assert len(cats) >= 3
    assert any(c["name"] == "断言失败" for c in cats)


def test_container_file_written(tmp_path):
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    containers = list(results.glob("*-container.json"))
    assert len(containers) == 1
    data = json.loads(containers[0].read_text(encoding="utf-8"))
    assert data["name"] == "S"


def test_attachments_are_written_as_files(tmp_path):
    """附件必须落独立文件，result.json 里只留 source 引用。"""
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=[{
        "id": "TC-A", "name": "带截图", "status": "失败", "duration": 0.1,
        "attachments": [{"name": "失败截图", "content": b"\x89PNG\r\n\x1a\n fake", "mime": "image/png"}],
    }])
    row = json.loads(next(results.glob("*-result.json")).read_text(encoding="utf-8"))
    assert len(row["attachments"]) == 1
    att = row["attachments"][0]
    assert att["name"] == "失败截图"
    assert att["type"] == "image/png"
    assert (results / att["source"]).is_file(), "附件文件未落盘"


def test_rebuild_clears_stale_results(tmp_path):
    """重复生成不能叠加旧结果。"""
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    first = len(list(results.glob("*-result.json")))
    allure_report.build_results(results, suite_name="S", cases=_cases()[:1])
    assert len(list(results.glob("*-result.json"))) == 1 < first


def test_empty_cases_does_not_crash(tmp_path):
    results = tmp_path / "r"
    built = allure_report.build_results(results, suite_name="空套件", cases=[])
    assert built["written"] == 0


# ---------------- HTML 渲染 ----------------

def test_generate_html_reports_missing_cli_honestly(tmp_path, monkeypatch):
    """CLI 缺失时必须如实报 cliMissing，不能假装成功。"""
    monkeypatch.setattr(allure_report, "find_cli", lambda: "")
    results = tmp_path / "r"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    gen = allure_report.generate_html(results, tmp_path / "out")
    assert gen["ok"] is False
    assert gen["cliMissing"] is True
    assert "allure" in gen["message"].lower()


def test_project_report_html_and_zip(app_client, admin_headers):
    from app import api_report

    if not allure_report.find_cli():
        pytest.skip("未安装 Allure CLI")
    doc = api_report.create_report(admin_headers["X-Project-Id"], name="Allure API", trigger="case",
                                   operator="pytest", environment={}, filter_spec={},
                                   results=[{"caseId": "TC-A", "title": "API", "verdict": "通过", "durationMs": 12}])
    path = f"/api/v1/api-reports/{doc['id']}/allure"
    result = app_client.post(path, headers=admin_headers).json()["data"]
    assert result["ok"] and result["written"] == 1
    page = app_client.get(path + "/file/index.html", headers=admin_headers)
    assert page.status_code == 200 and "<html" in page.text.lower()
    assert app_client.get(path + "/download", headers=admin_headers).content.startswith(b"PK")
    other = {**admin_headers, "X-Project-Id": "payment"}
    assert app_client.get(path + "/file/index.html", headers=other).status_code == 404
    assert app_client.get(path + "/download", headers=other).status_code == 404


def test_generate_html_real_cli(tmp_path):
    """装了 allure CLI 时真出静态站点。"""
    if not allure_report.find_cli():
        pytest.skip("本机未安装 allure 命令行")
    results = tmp_path / "r"
    report = tmp_path / "out"
    allure_report.build_results(results, suite_name="S", cases=_cases())
    gen = allure_report.generate_html(results, report)
    assert gen["ok"] is True
    assert gen["cliMissing"] is False
    assert (report / "index.html").is_file()
    assert gen["sizeBytes"] > 100_000


def test_zip_dir_packs_report(tmp_path):
    report = tmp_path / "out"
    (report / "data").mkdir(parents=True)
    (report / "index.html").write_text("<html></html>", encoding="utf-8")
    (report / "data" / "suites.json").write_text("{}", encoding="utf-8")
    z = allure_report.zip_dir(report, tmp_path / "pack.zip")
    assert z.is_file()
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
    assert any("index.html" in n for n in names)
    assert any("suites.json" in n for n in names)


# ---------------- 从平台报告转换 ----------------

def test_api_report_preserves_verdict_title_and_milliseconds(tmp_path, monkeypatch):
    monkeypatch.setattr(allure_report, "find_cli", lambda: "")
    report = {"id": "R-API", "results": [{"caseId": "C-1", "title": "下单", "verdict": "不符",
                                          "durationMs": 12, "detail": "assert fail"}]}
    out = allure_report.build_from_report(report, tmp_path)
    row = json.loads(next(Path(out["resultsDir"]).glob("*-result.json")).read_text())
    assert row["name"] == "下单" and row["status"] == "failed"
    assert row["stop"] - row["start"] == 12
    assert row["statusDetails"]["message"] == "assert fail"


def test_build_from_report_maps_platform_shape(tmp_path):
    report = {
        "id": "R-001", "name": "接口回归 #1", "projectId": "ecommerce",
        "suiteId": "S-1", "taskId": "T-1", "passed": 1, "total": 2, "duration": 3,
        "createdAt": "2026-12-12 09:00",
        "details": [
            {"caseId": "C-1", "name": "登录", "status": "通过", "duration": 0.4},
            {"caseId": "C-2", "name": "下单", "status": "失败", "duration": 0.9,
             "error": "assert fail"},
        ],
    }
    out = allure_report.build_from_report(report, tmp_path)
    assert out["written"] == 2
    results = Path(out["resultsDir"])
    assert results.is_dir()
    env = (results / "environment.properties").read_text(encoding="utf-8")
    assert "项目=ecommerce" in env
    assert "通过=1" in env
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in results.glob("*-result.json")]
    assert any(r["status"] == "failed" for r in rows)


def test_build_from_report_handles_empty_details(tmp_path):
    out = allure_report.build_from_report({"id": "R-EMPTY", "name": "空"}, tmp_path)
    assert out["written"] == 0


def test_build_from_report_aggregate_shape(tmp_path):
    """种子报告的聚合形态：total / passed / failures[{case,error}] 无 details。"""
    report = {
        "id": "R-AGG", "name": "支付回调 #56", "projectId": "ecommerce",
        "total": 24, "passed": 21, "result": "失败", "duration": "58s",
        "failures": [
            {"case": "回调重复通知幂等", "error": "期望 200，实际 500"},
            {"case": "退款回调金额校验", "error": "金额不一致"},
            {"case": "超时重试", "error": "未触发重试"},
        ],
    }
    out = allure_report.build_from_report(report, tmp_path)
    # 21 通过 + 3 失败 = 24，与平台口径一致
    assert out["written"] == 24
    rows = [json.loads(p.read_text(encoding="utf-8"))
            for p in Path(out["resultsDir"]).glob("*-result.json")]
    statuses = {}
    for r in rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    assert statuses["passed"] == 21
    assert statuses["failed"] == 3
    # glob 顺序不保证，按 name 集合断言而不是取第一条
    failed_names = {r["name"] for r in rows if r["status"] == "failed"}
    assert failed_names == {"回调重复通知幂等", "退款回调金额校验", "超时重试"}
    target = next(r for r in rows if r["name"] == "回调重复通知幂等")
    assert "500" in target["statusDetails"]["message"]


def test_build_from_report_aggregate_all_pass(tmp_path):
    """全通过的报告：total == passed，失败列表为空。"""
    out = allure_report.build_from_report(
        {"id": "R-OK", "name": "夜间全量", "total": 320, "passed": 320, "failures": []},
        tmp_path)
    assert out["written"] == 320
    rows = [json.loads(p.read_text(encoding="utf-8"))
            for p in Path(out["resultsDir"]).glob("*-result.json")]
    assert all(r["status"] == "passed" for r in rows)


def test_build_from_report_counts_skipped(tmp_path):
    """total > passed + failures 的差额记为跳过。"""
    out = allure_report.build_from_report(
        {"id": "R-SK", "name": "含跳过", "total": 10, "passed": 6,
         "failures": [{"case": "f1", "error": "e1"}]},
        tmp_path)
    rows = [json.loads(p.read_text(encoding="utf-8"))
            for p in Path(out["resultsDir"]).glob("*-result.json")]
    statuses = {}
    for r in rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    assert statuses == {"passed": 6, "failed": 1, "skipped": 3}


def test_details_shape_takes_priority(tmp_path):
    """有 details 时用明细，不再按聚合补齐。"""
    out = allure_report.build_from_report({
        "id": "R-D", "name": "带明细", "total": 99, "passed": 99,
        "details": [{"caseId": "C1", "name": "唯一用例", "status": "失败"}],
    }, tmp_path)
    assert out["written"] == 1
