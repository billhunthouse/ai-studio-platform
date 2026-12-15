"""Allure 报告产物生成（row33）。

现状：平台原有「接口执行报告」只是把结果 JSON 存进 ``reports`` 集合，前端导出 JSON，
没有真正的 Allure 产物。本模块补齐三件事：

1. ``build_results`` —— 把平台自有执行结果（用例/步骤/断言/截图/耗时）转成
   Allure 的 ``*-result.json`` + ``*-container.json`` + ``environment.properties``
   标准结果目录（``allure-results``）；
2. ``generate_html`` —— 调 ``allure generate`` 把结果目录渲染成静态站点
   （``allure-report``）；CLI 不存在时如实标记 ``cliMissing``，不假装成功；
3. ``zip_dir`` —— 打包成可直接下载的 zip。

为什么自己写 result.json 而不是只依赖 allure-pytest：
平台的执行结果大多不是 pytest 跑出来的（接口用例、UI 用例、App 用例），
pytest 插件覆盖不到。直接产 Allure 标准 JSON 才能覆盖全部执行形态，
同时保留 allure-pytest 那条链（test_runner 里加 ``--alluredir``）。

Allure 结果文件格式要点（见 allure2 规范）：
- 每个用例一个 ``{uuid}-result.json``，必须字段 name/status/statusDetails/stage/
  start/stop/uuid；
- 步骤放 ``steps`` 数组，可嵌套；附件放 ``attachments`` 并单独落文件；
- 分类/环境通过 ``categories.json`` / ``environment.properties`` 提供；
- 失败原因写 ``statusDetails.message`` + ``statusDetails.trace``。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path
from typing import Any

# Allure 状态映射：平台自有状态 → Allure 枚举
STATUS_MAP = {
    "通过": "passed", "passed": "passed", "pass": "passed", "成功": "passed",
    "不符": "failed", "无法执行": "broken", "不支持": "skipped", "已执行": "skipped",
    "失败": "failed", "failed": "failed", "fail": "failed",
    "跳过": "skipped", "skipped": "skipped", "skip": "skipped",
    "阻塞": "broken", "broken": "broken", "error": "broken", "错误": "broken",
}
# 平台严重程度 → Allure severity
SEVERITY_MAP = {
    "1": "blocker", "2": "critical", "3": "normal", "4": "minor",
    "blocker": "blocker", "critical": "critical", "normal": "normal",
    "minor": "minor", "trivial": "trivial",
}


def _norm_status(raw: Any) -> str:
    return STATUS_MAP.get(str(raw or "").strip().lower(), "unknown")


def _norm_severity(raw: Any) -> str:
    return SEVERITY_MAP.get(str(raw or "").strip().lower(), "normal")


def _ms(value: Any) -> int:
    """把秒/毫秒/字符串耗时统一成毫秒整数。

    判定规则（平台数据里两种单位都出现过）：
    - 浮点数且 < 100 → 秒（``0.42`` 秒 → 420ms）
    - 整数 < 100 → 秒（``3`` 秒 → 3000ms）
    - 其余按毫秒（``420`` / ``1500`` 原样）
    - 字符串去掉尾部 ``s`` / ``ms`` 后按上述规则
    """
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        number = float(value)
        if number < 100:
            return int(round(number * 1000))
        return int(round(number))
    text = str(value or "").strip().lower()
    if not text:
        return 0
    is_seconds = text.endswith("s") and not text.endswith("ms")
    if text.endswith("ms"):
        text = text[:-2]
    elif is_seconds:
        text = text[:-1]
    try:
        number = float(text)
    except ValueError:
        return 0
    if is_seconds or number < 100:
        return int(round(number * 1000))
    return int(round(number))


def _step(name: str, status: str, start: int, duration_ms: int,
          message: str = "", trace: str = "", attachments: list[dict] | None = None) -> dict:
    return {
        "name": name,
        "status": status,
        "statusDetails": {"message": message, "trace": trace} if (message or trace) else {},
        "stage": "finished",
        "start": start,
        "stop": start + max(duration_ms, 0),
        "attachments": attachments or [],
        "parameters": [],
        "steps": [],
    }


def _write_attachment(results_dir: Path, name: str, content: bytes,
                      mime: str = "image/png") -> dict[str, Any]:
    """附件单独落文件，result.json 里只留引用。"""
    source = f"{uuid.uuid4()}-attachment"
    target = results_dir / source
    target.write_bytes(content)
    return {"name": name, "source": source, "type": mime}


def build_results(
    results_dir: Path,
    *,
    suite_name: str,
    cases: list[dict[str, Any]],
    environment: dict[str, Any] | None = None,
    started_ms: int = 0,
) -> dict[str, Any]:
    """把平台执行结果写成 Allure 标准结果目录。

    ``cases`` 每项支持：
      name / status / duration(秒或毫秒) / message / trace / steps[] /
      severity / tags[] / owner / attachments[{name, content(bytes), mime}]
    """
    results_dir.mkdir(parents=True, exist_ok=True)
    # 清理旧产物，避免多次生成叠加
    for old in results_dir.glob("*-result.json"):
        old.unlink(missing_ok=True)

    written = 0
    for case in cases:
        case_uuid = str(uuid.uuid4())
        duration = int(case["durationMs"]) if case.get("durationMs") is not None else _ms(case.get("duration"))
        start = int(case.get("start") or started_ms or 0)
        status = _norm_status(case.get("status"))

        attachments: list[dict[str, Any]] = []
        for att in case.get("attachments") or []:
            content = att.get("content")
            if isinstance(content, str):
                content = content.encode("utf-8", "replace")
            if isinstance(content, (bytes, bytearray)):
                attachments.append(_write_attachment(
                    results_dir, str(att.get("name") or "attachment"),
                    bytes(content), str(att.get("mime") or "image/png")))

        steps = []
        for index, raw in enumerate(case.get("steps") or [], start=1):
            step_status = _norm_status(raw.get("status"))
            step_duration = _ms(raw.get("duration"))
            step_start = int(raw.get("start") or start)
            step_atts: list[dict[str, Any]] = []
            for att in raw.get("attachments") or []:
                content = att.get("content")
                if isinstance(content, str):
                    content = content.encode("utf-8", "replace")
                if isinstance(content, (bytes, bytearray)):
                    step_atts.append(_write_attachment(
                        results_dir, str(att.get("name") or f"step{index}"),
                        bytes(content), str(att.get("mime") or "image/png")))
            steps.append(_step(
                str(raw.get("name") or f"步骤 {index}"), step_status, step_start,
                step_duration, str(raw.get("message") or ""), str(raw.get("trace") or ""),
                step_atts))

        labels = [
            {"name": "suite", "value": suite_name},
            {"name": "severity", "value": _norm_severity(case.get("severity"))},
            {"name": "framework", "value": "ai-studio-platform"},
        ]
        if case.get("owner"):
            labels.append({"name": "owner", "value": str(case["owner"])})
        if case.get("feature"):
            labels.append({"name": "feature", "value": str(case["feature"])})

        result = {
            "uuid": case_uuid,
            "historyId": str(case.get("id") or case_uuid),
            "testCaseId": str(case.get("id") or case_uuid),
            "name": str(case.get("name") or "未命名用例"),
            "fullName": f"{suite_name}.{case.get('name') or '未命名用例'}",
            "status": status,
            "statusDetails": {
                "message": str(case.get("message") or ""),
                "trace": str(case.get("trace") or ""),
            },
            "stage": "finished",
            "start": start,
            "stop": start + max(duration, 0),
            "labels": labels,
            "parameters": [],
            "links": [],
            "steps": steps,
            "attachments": attachments,
        }
        (results_dir / f"{case_uuid}-result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        written += 1

    # container：把结果归到 suite 下，Allure 用它画套件树
    container = {
        "uuid": str(uuid.uuid4()),
        "name": suite_name,
        "children": [],
        "befores": [],
        "afters": [],
        "start": int(started_ms or 0),
        "stop": int(started_ms or 0),
    }
    (results_dir / f"{container['uuid']}-container.json").write_text(
        json.dumps(container, ensure_ascii=False, indent=2), encoding="utf-8")

    # 环境信息：Allure 报告首页展示
    if environment:
        lines = [f"{key}={value}" for key, value in environment.items()]
        (results_dir / "environment.properties").write_text(
            "\n".join(lines) + "\n", encoding="utf-8")

    # 失败分类：Allure 的 Categories 页
    categories = [
        {"name": "断言失败", "matchedStatuses": ["failed"], "messageRegex": ".*assert.*"},
        {"name": "环境问题", "matchedStatuses": ["broken"], "messageRegex": ".*(超时|连接|timeout|refused).*"},
        {"name": "产品缺陷", "matchedStatuses": ["failed", "broken"]},
    ]
    (results_dir / "categories.json").write_text(
        json.dumps(categories, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"written": written, "resultsDir": str(results_dir)}


def find_cli() -> str:
    """定位 allure 命令行。优先环境变量，其次 PATH，最后常见安装目录。"""
    env_path = os.getenv("ALLURE_CLI") or os.getenv("ALLURE_BIN")
    if env_path and Path(env_path).is_file():
        return env_path
    found = shutil.which("allure")
    if found:
        return found
    for candidate in (
        r"D:\environment\allure\bin\allure.bat",
        r"D:\environment\allure\bin\allure",
        r"C:\Program Files\allure\bin\allure.bat",
        "/opt/allure/bin/allure",
        "/usr/local/bin/allure",
    ):
        if Path(candidate).is_file():
            return candidate
    return ""


def generate_html(results_dir: Path, report_dir: Path, timeout: int = 180) -> dict[str, Any]:
    """调 ``allure generate`` 出静态站点。CLI 缺失时如实返回 cliMissing，不伪造。"""
    cli = find_cli()
    if not cli:
        return {
            "ok": False,
            "cliMissing": True,
            "message": "未找到 allure 命令行。装法：下载 allure-commandline 解压后把 bin 加进 PATH，"
                       "或设置环境变量 ALLURE_CLI 指向 allure 可执行文件。结果目录已生成，"
                       "可用 `allure serve <resultsDir>` 本地查看。",
            "resultsDir": str(results_dir),
        }
    if report_dir.exists():
        shutil.rmtree(report_dir, ignore_errors=True)
    try:
        proc = subprocess.run(
            [cli, "generate", str(results_dir), "-o", str(report_dir), "--clean", "--single-file"],
            capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "cliMissing": False, "message": f"allure generate 超时（>{timeout}s）"}
    except OSError as exc:
        return {"ok": False, "cliMissing": False, "message": f"allure generate 启动失败：{exc}"}
    if proc.returncode != 0:
        return {
            "ok": False, "cliMissing": False,
            "message": f"allure generate 退出码 {proc.returncode}",
            "stderr": (proc.stderr or "")[-800:],
        }
    index = report_dir / "index.html"
    return {
        "ok": index.is_file(),
        "cliMissing": False,
        "reportDir": str(report_dir),
        "indexExists": index.is_file(),
        "sizeBytes": sum(f.stat().st_size for f in report_dir.rglob("*") if f.is_file()),
    }


def zip_dir(report_dir: Path, zip_path: Path) -> Path:
    """把报告目录打成 zip，供直接下载。"""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in report_dir.rglob("*"):
            if item.is_file():
                zf.write(item, item.relative_to(report_dir.parent))
    return zip_path


def _cases_from_report(report: dict[str, Any]) -> list[dict[str, Any]]:
    """把平台执行报告转成用例列表。

    平台报告有两种形态，都要支持：
    1. ``details``：完整逐用例明细（suite 执行产出）；
    2. ``total`` / ``passed`` / ``failures``：种子与历史报告的聚合形态
       （``failures`` 每项是 ``{case, error}``）。

    形态 2 没有逐条通过用例的明细，按 ``passed`` 数量补占位通过用例，
    保证 Allure 报告的总数、通过数、失败数与平台口径一致。
    """
    details = report.get("results") or report.get("details") or []
    if details:
        cases = []
        for index, detail in enumerate(details):
            cases.append({
                "id": detail.get("caseId") or f"{report.get('id')}-{index}",
                "name": detail.get("title") or detail.get("name") or detail.get("caseName") or f"用例 {index + 1}",
                "status": detail.get("verdict") or detail.get("status") or detail.get("result"),
                "durationMs": detail.get("durationMs", detail.get("elapsedMs")),
                "duration": detail.get("duration"),
                "message": detail.get("detail") or detail.get("error") or detail.get("message"),
                "trace": detail.get("trace") or detail.get("stack"),
                "severity": detail.get("severity") or detail.get("pri"),
                "steps": detail.get("steps") or [],
                "attachments": detail.get("attachments") or [],
            })
        return cases

    # 形态 2：聚合报告
    total = int(report.get("total") or 0)
    passed = int(report.get("passed") or 0)
    failures = report.get("failures") or []
    skipped = max(0, total - passed - len(failures))
    duration = report.get("duration") or ""
    cases: list[dict[str, Any]] = []

    for item in failures:
        cases.append({
            "id": f"{report.get('id')}-F{len(cases) + 1}",
            "name": str(item.get("case") or item.get("name") or "失败用例"),
            "status": "失败",
            "duration": 0,
            "message": str(item.get("error") or item.get("message") or ""),
            "trace": str(item.get("trace") or ""),
            "feature": str(report.get("name") or ""),
        })
    for index in range(passed):
        cases.append({
            "id": f"{report.get('id')}-P{index + 1}",
            "name": f"通过用例 {index + 1}/{passed}",
            "status": "通过",
            "duration": 0,
            "feature": str(report.get("name") or ""),
        })
    for index in range(skipped):
        cases.append({
            "id": f"{report.get('id')}-S{index + 1}",
            "name": f"未执行用例 {index + 1}/{skipped}",
            "status": "跳过",
            "duration": 0,
            "feature": str(report.get("name") or ""),
        })
    return cases


def build_from_report(report: dict[str, Any], root: Path) -> dict[str, Any]:
    """把平台 ``reports`` 集合里的一条执行报告转成 Allure 产物。

    ``root`` 是产物根目录（如 ``UPLOAD_DIR/allure/<reportId>``）。
    """
    report_id = str(report.get("id") or "unknown")
    base = root / report_id
    results_dir = base / "allure-results"
    report_dir = base / "allure-report"
    base.mkdir(parents=True, exist_ok=True)

    cases = _cases_from_report(report)

    built = build_results(
        results_dir,
        suite_name=str(report.get("name") or report_id),
        cases=cases,
        environment={
            "平台": "ai-studio-platform",
            "项目": str(report.get("projectId") or ""),
            "套件": str(report.get("suiteId") or ""),
            "任务": str(report.get("taskId") or ""),
            "通过": str(report.get("passed") or 0),
            "总数": str(report.get("total") or 0),
            "耗时": str(report.get("duration") or ""),
            "结果": str(report.get("result") or ""),
            "生成时间": str(report.get("createdAt") or report.get("time") or ""),
        },
    )
    generated = generate_html(results_dir, report_dir)
    payload = {**built, **generated, "reportId": report_id}

    if generated.get("ok"):
        zip_path = zip_dir(report_dir, base / f"{report_id}-allure.zip")
        payload["zipPath"] = str(zip_path)
        payload["zipBytes"] = zip_path.stat().st_size
    return payload
