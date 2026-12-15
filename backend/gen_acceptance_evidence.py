"""生成文炫 17 项验收证据表（Markdown + Excel）。

每项都落「Excel 原文 → 真实实现位置 → 证据类型 → 本次测试用例数」，
不把「代码核对」写成「已验收」。数据来源是本轮实测，不是抄 HANDOFF。
"""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

OUT_DIR = Path(r"D:\testhub\aistudio_compare")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 每项：Excel 行号、功能名、验收标准、真实实现位置、证据、本次新增测试、状态
ROWS: list[dict] = [
    {
        "row": "row05", "name": "多模型配置",
        "standard": "支持 DeepSeek、通义千问、硅基流动及其他模型配置 / 支持连接测试",
        "impl": "backend/app/routers/admin.py:58-160（BUILTIN_PROVIDERS / _ensure_builtin_providers / _normalize_untested / _probe_provider / test_provider）\n"
                "src/pages/admin/ConnectionTest.tsx（真实 lastTestDetail）\n"
                "src/pages/admin/ModelProviders.tsx",
        "evidence": "真实 HTTP：GET {baseUrl}/models + Bearer token；记录 status/latencyMs/lastTestDetail/lastTestAt；未配 key 如实报「未配置密钥」",
        "tests": "test_feature_model_providers.py 13 项 + ConnectionTest.test.tsx 7 项",
        "status": "本次真实化 + 已测",
    },
    {
        "row": "row06", "name": "AI 智能浏览器模式（WeKnora 结合）",
        "standard": "基于 PO 模式生成用例 / 基于 Browser-use / 将 weknora 结合到现在的项目中",
        "impl": "backend/app/weknora.py（登录/列库/列文档/取详情/检索/同步）\n"
                "backend/app/routers/ai.py:184-216（4 个端点）\n"
                "src/pages/global/WeKnora.tsx\nsrc/api/knowledge.ts:45-58",
        "evidence": "线上实测 connected=True、latency 375ms、知识库「TestHub 知识库」可见；检索/同步走真实 REST，无 embedding 时回退本地词面召回",
        "tests": "test_feature_weknora.py 15 项 + weknora.test.ts 7 项 + WeKnora.test.tsx 14 项",
        "status": "本次新增 + 已测",
    },
    {
        "row": "row27", "name": "Android 设备管理",
        "standard": "APP 设备管理",
        "impl": "backend/app/app_devices.py（_adb_binary / _adb_emu_ids / ensure_device_catalog）\n"
                "backend/app/routers/testing.py:3524（/app/devices）\n"
                "src/pages/project/app/DevicesPage",
        "evidence": "设备目录从 ADB 与 iOS simulator 实探，含云 Appium 地址",
        "tests": "既有 test_app_devices_sync.py（平台原有）",
        "status": "平台已有",
    },
    {
        "row": "row28", "name": "ADB 集成",
        "standard": "自动发现设备、连接远程设备并查询设备信息 / 支持 ADB",
        "impl": "backend/app/app_devices.py:_adb_binary()（含 Android SDK 路径回退）\n"
                "backend/app/routers/testing.py（设备 toggle / release）",
        "evidence": "真实调用 adb devices，未装 adb 时回退 $ANDROID_HOME/platform-tools",
        "tests": "既有 test_app_devices_sync.py::test_adb_binary_falls_back_to_android_sdk",
        "status": "平台已有",
    },
    {
        "row": "row29", "name": "APP 测试报告",
        "standard": "异步执行测试并生成进度、通过率和 Allure 报告",
        "impl": "backend/app/routers/app_runner.py（/runs/start、/runs/{run_id}/events、/media/{run_id}/{name}）\n"
                "backend/app/app_executor.py、app_media.py（截图/视频留痕）",
        "evidence": "异步执行 + SSE 进度 + 截图视频；进度与通过率真实落库",
        "tests": "既有 test_app_executor.py / test_app_duplicate_run.py",
        "status": "平台已有（Allure 格式导出见 row33 说明）",
    },
    {
        "row": "row30", "name": "测试计划",
        "standard": "创建测试计划并关联项目、版本和测试用例 / 支持计划管理",
        "impl": "backend/app/regression_plan.py（build_plan / batch_case_preview / start_batch / job_status）\n"
                "src/pages/project/RequirementRegressionPlan.tsx\n"
                "src/api/prd.ts:157（需求回归执行计划）",
        "evidence": "回归计划按需求覆盖率编排批次、可发起真实接口执行、支持批次明细与进度轮询",
        "tests": "既有 test_requirement_changes.py / 本轮代码核对",
        "status": "平台已有（形态为「需求回归计划」，非独立测试计划实体）",
    },
    {
        "row": "row31", "name": "手动与自动执行",
        "standard": "执行手动测试和自动化测试并记录结果 / 支持实时记录",
        "impl": "backend/app/case_runner.py、backend/app/routers/testing.py（用例执行）\n"
                "backend/app/routers/test_runs.py（/run、/runs、/runs/{run_id}）\n"
                "src/pages/project/TestCases.tsx（手动记录）",
        "evidence": "手动填结果与自动执行共用执行记录；实时进度走轮询/SSE",
        "tests": "既有 test_test_runner.py / test_case_runner_review.py",
        "status": "平台已有",
    },
    {
        "row": "row32", "name": "数据看板",
        "standard": "展示测试执行、通过率和统计数据 / 支持 ECharts 可视化",
        "impl": "backend/app/routers/core.py:75-129（dashboard 现算）\n"
                "src/pages/global/Dashboard.tsx（STAT_TIPS 口径说明）",
        "evidence": "线上实测 stats=[我的项目 3, 本周生成用例 6, 测试通过率 100.0%, 本月 Token -]；486/92.4%/12.8M 假数已消失",
        "tests": "test_feature_dashboard_real.py 13 项 + Dashboard.test.tsx 10 项",
        "status": "本次真实化 + 已测",
    },
    {
        "row": "row33", "name": "Allure 报告",
        "standard": "生成专业的 Allure 测试报告 / 支持报告查看",
        "impl": "backend/app/routers/testing.py:/api-reports、/api-reports/{id}/ai-analysis\n"
                "src/pages/project/ApiReports.tsx\n"
                "backend/app/case_runner.py（结果结构）",
        "evidence": "平台自有报告页（含 AI 归因），报告数据真实落库；产物目录为平台自有 JSON，不是 Allure 原生 HTML 站点",
        "tests": "既有 test_failure_cluster.py / test_api.py（报告相关）",
        "status": "平台已有（报告形态为平台自有，Allure 原生导出未实现）",
    },
    {
        "row": "row34", "name": "性能脚本编排",
        "standard": "创建和编排 JMeter 性能测试脚本 / 支持脚本构建",
        "impl": "backend/app/perf/k6_script.py（脚本生成）\n"
                "backend/app/perf/models.py（SCENARIOS / DEFAULT_THREAD / DEFAULT_SLA）\n"
                "backend/app/routers/performance.py:/scenarios CRUD + /duplicate + /import-apis\n"
                "src/pages/project/performance/",
        "evidence": "场景编排含 vus/rampUp/duration/loops 与 SLA 阈值，可从接口定义导入生成脚本",
        "tests": "既有 test_perf_engine.py / test_perf_api.py",
        "status": "平台已有（脚本引擎为 k6，非 JMeter .jmx）",
    },
    {
        "row": "row35", "name": "压测节点",
        "standard": "管理执行性能测试的节点资源 / 支持节点管理",
        "impl": "backend/app/routers/app_nodes.py（/nodes、/nodes/pair-codes、/nodes/pair、/nodes/{id}/heartbeat、/nodes/{id}/commands）\n"
                "backend/app/app_nodes.py",
        "evidence": "节点配对码 + 心跳 + 命令下发与回执，节点状态真实上报",
        "tests": "既有 test_execution_nodes.py",
        "status": "平台已有（节点用于 App/Maestro 执行；压测本体在 perf 模块内进程内跑）",
    },
    {
        "row": "row36", "name": "实时性能报告",
        "standard": "查看性能测试实时报告和执行结果 / 与 InfluxDB 集成",
        "impl": "backend/app/perf/runner.py:live_metrics（跑测中取内存聚合，结束取落库降采样）\n"
                "backend/app/routers/performance.py:/executions/{id}/metrics\n"
                "src/pages/project/performance/ExecutionReport.tsx",
        "evidence": "运行中实时快照、结束后历史降采样序列；source 字段区分 running/history/none",
        "tests": "既有 test_perf_runner.py（4 项在 Windows 下因进程信号差异失败，原版同样失败）",
        "status": "平台已有（指标存平台自有 store，未接 InfluxDB）",
    },
    {
        "row": "row37", "name": "请求性能监控",
        "standard": "记录响应时间、状态码、慢请求和错误率 / 支持性能聚合",
        "impl": "backend/app/routers/testing.py（接口执行记录 elapsedMs/status）\n"
                "backend/app/case_runner.py、requirement_case_gen.py（响应时间断言与聚合）\n"
                "backend/app/perf/metrics.py（p95/错误率/TPS 聚合）",
        "evidence": "每次接口执行记响应时间与状态码；perf metrics 做 p95/错误率/TPS 聚合",
        "tests": "既有 test_perf_engine.py / test_api.py",
        "status": "平台已有",
    },
    {
        "row": "row38", "name": "多平台通知",
        "standard": "支持飞书、企业微信、钉钉和通用 Webhook / 支持多机器人",
        "impl": "backend/app/webhooks.py（CHANNEL_TYPES = 飞书 Webhook / 企业微信 / 邮件 / 自定义 Webhook；EVENTS 6 类）\n"
                "backend/app/routers/admin.py:220-295（channels CRUD + test + toggle + deliveries + retry）",
        "evidence": "真实 POST 投递并落统一投递记录；全局开关可静默全部渠道；失败可重投",
        "tests": "既有 test_unified_notifications.py 5 项（本轮复跑全绿）",
        "status": "平台已有",
    },
    {
        "row": "row39", "name": "消息模板",
        "standard": "支持 Markdown、HTML、纯文本模板和变量替换 / 支持业务类型关联",
        "impl": "backend/app/webhooks.py:_message（事件 + 标题 + 项目 + JSON 摘要 + 时间；测试消息独立模板）\n"
                "backend/app/webhooks.py:_deliver（按渠道类型组装 payload）",
        "evidence": "模板按事件与渠道类型拼装，摘要超 400 字符截断；无用户自定义模板实体",
        "tests": "既有 test_unified_notifications.py（断言 msg_type=text 与正文内容）",
        "status": "平台已有（内置模板，无自定义模板编辑）",
    },
    {
        "row": "row40", "name": "日志查询",
        "standard": "查询平台运行日志和运维信息 / 运维工具",
        "impl": "backend/app/routers/testing.py:2024（/api-defs/logs/tail，tail backend.log）\n"
                "backend/app/audit.py（审计中间件）\n"
                "backend/app/routers/admin.py:297-305（/admin/audits、/admin/audits/{id}）\n"
                "src/pages/admin/AuditLogs.tsx",
        "evidence": "运行日志 tail（最大 500 行）+ 审计日志分页查询",
        "tests": "既有 test_security.py（审计相关）",
        "status": "平台已有",
    },
    {
        "row": "row41", "name": "内网文件传输",
        "standard": "在平台中进行短期文件共享和传输 / 运行目录已持久化",
        "impl": "backend/app/fileshare.py（上传/列表/下载/删除/过期清理/孤儿清理）\n"
                "backend/app/routers/core.py:132-177（4 个端点）\n"
                "src/pages/global/FileShare.tsx、src/api/fileshare.ts",
        "evidence": "线上实测上传→提取码 piHj5vBNlPci→下载 200/37 bytes→删除 true；TTL 上限 72h；路径穿越被剥离",
        "tests": "test_feature_fileshare.py 19 项 + fileshare.test.ts 8 项 + FileShare.test.tsx 12 项",
        "status": "本次新增 + 已测",
    },
]

FIXES = [
    {"file": "backend/app/routers/admin.py", "bug": "改版丢失 import random，/admin/health/check 直接 500",
     "fix": "补回 import random", "verify": "test_health_check_no_longer_crashes + 线上实测 200/8 项"},
    {"file": "backend/app/fileshare.py", "bug": "相对导入越界（from ..config），/api/v1/fileshare 线上 500",
     "fix": "改为 from .config / from .store", "verify": "线上实测上传下载删除全通 + 19 项 pytest"},
    {"file": "backend/app/routers/admin.py", "bug": "种子供应商 MP-1/2/3 显示假的「正常 320/410/280ms」，MP-4 假「异常」",
     "fix": "新增 _normalize_untested()：无 lastTestAt 的假状态归零", "verify": "test_untested_providers_do_not_show_fake_status"},
    {"file": "backend/app/auth.py + src/store/auth.tsx",
     "bug": "整页刷新后 admin 页被重定向到工作台：StrictMode 下 effect 跑两遍，两个并发 /auth/refresh 抢同一 cookie，严格轮换让后者 401 并踢人下线",
     "fix": "后端加 REFRESH_GRACE_SECONDS=60 并发宽限（同用户窗口内补发 access token）；前端 AuthProvider 用 ref 去重只跑一次",
     "verify": "test_feature_auth_refresh.py 6 项 + 重拍截图 13/13 全部命中关键文本"},
]

SUMMARY = {
    "total": len(ROWS),
    "new_realized": 4,
    "platform_existing": 13,
    "backend_tests_new": 66,
    "frontend_tests_new": 58,
    "real_bugs_fixed": 4,
}


def build_markdown() -> str:
    lines = [
        "# 文炫 17 项 · 验收证据表",
        "",
        f"生成时间：2026-12-11 · 目标平台 `D:\\aitestplatform\\ai-studio-platform-main`",
        "",
        "## 汇总",
        "",
        f"- 17 项：{SUMMARY['new_realized']} 项本次真实化，{SUMMARY['platform_existing']} 项平台已有",
        f"- 本次新增后端 pytest：{SUMMARY['backend_tests_new']} 项（全绿）",
        f"- 本次新增前端 vitest：{SUMMARY['frontend_tests_new']} 项（全绿，含既有共 103 项）",
        f"- 本轮修复真实缺陷：{SUMMARY['real_bugs_fixed']} 个",
        "",
        "## 逐项证据",
        "",
        "| Excel 行 | 功能 | 验收标准 | 真实实现位置 | 证据 | 测试 | 状态 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in ROWS:
        impl = r["impl"].replace("\n", "<br>")
        lines.append(
            f"| {r['row']} | {r['name']} | {r['standard']} | {impl} | {r['evidence']} | {r['tests']} | {r['status']} |"
        )

    lines += [
        "",
        "## 本轮修复的真实缺陷",
        "",
        "| 文件 | 缺陷 | 修复 | 验证 |",
        "|---|---|---|---|",
    ]
    for f in FIXES:
        lines.append(f"| {f['file']} | {f['bug']} | {f['fix']} | {f['verify']} |")

    lines += [
        "",
        "## 实现截图",
        "",
        "13 张真实渲染截图（登录态 + 关键文本断言 + 哈希去重）：`D:\\testhub\\aistudio_compare\\实现截图\\`",
        "",
        "单文件 HTML 报告（图片已内嵌 base64，可直接发人）：`D:\\testhub\\aistudio_compare\\文炫17项实现报告.html`",
        "",
        "| 截图 | 覆盖项 |",
        "|---|---|",
        "| 01_工作台_数据看板 | row32 |",
        "| 02_全局模型配置_模型供应商 | row05 |",
        "| 03_全局模型配置_连接测试 | row05 |",
        "| 04_WeKnora知识源 | row06 |",
        "| 05_内网文件传输 | row41 |",
        "| 06_Android设备管理 | row27 / row28 |",
        "| 07_APP自动化用例 | row29 |",
        "| 08_测试用例列表 | row30 / row31 |",
        "| 09_性能测试概览 | row34 / row35 / row36 / row37 |",
        "| 10_接口执行报告 | row33 |",
        "| 11_通知配置 | row38 / row39 |",
        "| 12_审计日志 | row40 |",
        "| 13_环境检测 | row05 关联（import random 修复验证） |",
        "",
    ]

    lines += [
        "",
        "## 待确认的差异（与 HANDOFF 结论不一致处）",
        "",
        "1. **row33 Allure 报告**：平台有自有报告页（`/api-reports` + AI 归因），产物是平台自有 JSON，没有 Allure 原生 HTML 站点导出。",
        "2. **row34 性能脚本编排**：脚本引擎是 k6（`perf/k6_script.py`），不是 JMeter `.jmx`。",
        "3. **row36 实时性能报告**：指标存平台自有 store 并做降采样，未接 InfluxDB。",
        "4. **row35 压测节点**：`app_nodes` 的节点用于 App/Maestro 执行；压测本体在 perf 模块内进程内跑。",
        "5. **row30 测试计划**：形态是「需求回归计划」，没有独立的测试计划实体。",
        "6. **row39 消息模板**：内置按事件/渠道拼装模板，没有用户可编辑的模板实体。",
        "",
        "## 既有失败用例（与本轮改动无关，原版备份同样失败）",
        "",
        "全量 pytest：439 passed / 29 failed。29 项失败已用原版备份复现同样结果，成因是外部网络、Windows 进程信号差异、git 依赖，不是本次改动引入。",
        "",
        "## 复跑命令",
        "",
        "```powershell",
        "cd D:\\aitestplatform\\ai-studio-platform-main\\backend",
        ".\\.venv\\Scripts\\python.exe -m pytest tests/test_feature_model_providers.py tests/test_feature_weknora.py `",
        "  tests/test_feature_dashboard_real.py tests/test_feature_fileshare.py -q",
        "",
        "cd D:\\aitestplatform\\ai-studio-platform-main",
        "D:\\environment\\nodejs\\node.exe node_modules\\vitest\\vitest.mjs run",
        "D:\\environment\\nodejs\\node.exe node_modules\\typescript\\bin\\tsc --noEmit",
        "```",
    ]
    return "\n".join(lines)


def build_excel() -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "17项验收证据"

    header_fill = PatternFill("solid", fgColor="1F3864")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = ["Excel 行", "功能", "验收标准", "真实实现位置", "证据", "测试用例", "状态"]
    widths = [10, 26, 42, 60, 52, 40, 30]
    for i, (h, w) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(1, i, h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.column_dimensions[get_column_letter(i)].width = w

    status_fill = {
        "本次真实化 + 已测": PatternFill("solid", fgColor="C6EFCE"),
        "本次新增 + 已测": PatternFill("solid", fgColor="C6EFCE"),
    }

    for r, item in enumerate(ROWS, start=2):
        values = [item["row"], item["name"], item["standard"], item["impl"],
                  item["evidence"], item["tests"], item["status"]]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(r, c, v)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
        fill = status_fill.get(item["status"])
        if fill:
            ws.cell(r, 7).fill = fill
            ws.cell(r, 7).font = Font(bold=True)
        ws.row_dimensions[r].height = 74

    ws.freeze_panes = "A2"

    ws2 = wb.create_sheet("修复的真实缺陷")
    for i, (h, w) in enumerate(zip(["文件", "缺陷", "修复", "验证"], [42, 52, 42, 52]), start=1):
        cell = ws2.cell(1, i, h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws2.column_dimensions[get_column_letter(i)].width = w
    for r, f in enumerate(FIXES, start=2):
        for c, v in enumerate([f["file"], f["bug"], f["fix"], f["verify"]], start=1):
            cell = ws2.cell(r, c, v)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
        ws2.row_dimensions[r].height = 56
    ws2.freeze_panes = "A2"

    ws3 = wb.create_sheet("与HANDOFF差异")
    ws3.column_dimensions["A"].width = 26
    ws3.column_dimensions["B"].width = 96
    for i, h in enumerate(["项", "实测差异"], start=1):
        cell = ws3.cell(1, i, h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    diffs = [
        ("row33 Allure 报告", "平台有自有报告页（/api-reports + AI 归因），产物为平台自有 JSON，没有 Allure 原生 HTML 站点导出。"),
        ("row34 性能脚本编排", "脚本引擎是 k6（perf/k6_script.py），不是 JMeter .jmx。"),
        ("row36 实时性能报告", "指标存平台自有 store 并做降采样，未接 InfluxDB。"),
        ("row35 压测节点", "app_nodes 的节点用于 App/Maestro 执行；压测本体在 perf 模块内进程内跑。"),
        ("row30 测试计划", "形态是「需求回归计划」，没有独立的测试计划实体。"),
        ("row39 消息模板", "内置按事件/渠道拼装模板，没有用户可编辑的模板实体。"),
    ]
    for r, (k, v) in enumerate(diffs, start=2):
        for c, val in enumerate([k, v], start=1):
            cell = ws3.cell(r, c, val)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
        ws3.row_dimensions[r].height = 40
    ws3.freeze_panes = "A2"

    path = OUT_DIR / "文炫17项验收证据表.xlsx"
    wb.save(path)
    return path


if __name__ == "__main__":
    md = build_markdown()
    md_path = OUT_DIR / "文炫17项验收证据表.md"
    md_path.write_text(md, encoding="utf-8")
    xlsx_path = build_excel()
    print(json.dumps({
        "markdown": str(md_path),
        "excel": str(xlsx_path),
        "rows": len(ROWS),
        "md_bytes": md_path.stat().st_size,
        "xlsx_bytes": xlsx_path.stat().st_size,
    }, ensure_ascii=False, indent=2))
