"""生成「Excel 单元格级」对照表：17 项逐项标注 A~G 列真实内容与单元格地址。

关键事实：Excel 表头与数据存在错位——
  表头 C1='平台入口/页面'，但 C 列实际存的是「功能说明」；
  表头 D1='核实说明'，但 D 列实际存的是「平台入口/页面」。
本表按数据真实语义标注，并显式标出错位，避免看表的人被表头误导。
"""
from __future__ import annotations

import json
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

XLSX_IN = Path(r"C:\Users\Administrator\Downloads\平台功能开发明细.xlsx")
OUT_DIR = Path(r"D:\testhub\aistudio_compare")
OUT_XLSX = OUT_DIR / "文炫17项_Excel单元格对照表.xlsx"
OUT_MD = OUT_DIR / "文炫17项_Excel单元格对照表.md"


def load_rows() -> tuple[list[str], dict[int, list]]:
    wb = openpyxl.load_workbook(XLSX_IN)
    ws = wb["功能明细"]
    grid: dict[int, list] = {r: [ws.cell(r, c).value for c in range(1, 8)]
                             for r in range(1, ws.max_row + 1)}
    for m in ws.merged_cells.ranges:
        v = ws.cell(m.min_row, m.min_col).value
        for r in range(m.min_row, m.max_row + 1):
            for c in range(m.min_col, m.max_col + 1):
                grid[r][c - 1] = v
    header = [grid[1][c] for c in range(7)]
    return header, grid


# 每项：Excel 行号 + 本轮落地情况
# (excel_row, 状态, 实现位置, 测试证据, 截图)
MAPPING: list[dict] = [
    {"row": 5, "status": "本次真实化",
     "impl": "backend/app/routers/admin.py:58-160（BUILTIN_PROVIDERS / _probe_provider / test_provider / _normalize_untested）\n"
             "src/pages/admin/Providers.tsx（模型供应商页）\n"
             "src/pages/admin/ConnectionTest.tsx（连接测试页）",
     "tests": "backend/tests/test_feature_model_providers.py 13 项\nsrc/pages/admin/ConnectionTest.test.tsx 7 项",
     "shot": "02_全局模型配置_模型供应商.png\n03_全局模型配置_连接测试.png"},
    {"row": 6, "status": "本次新增",
     "impl": "backend/app/weknora.py（整文件）\nbackend/app/routers/ai.py:184-216（4 个端点）\n"
             "backend/app/config.py:38-41（WEKNORA_* 配置）\nsrc/pages/global/WeKnora.tsx\nsrc/api/knowledge.ts:45-58",
     "tests": "backend/tests/test_feature_weknora.py 15 项\nsrc/api/weknora.test.ts 7 项\nsrc/pages/global/WeKnora.test.tsx 14 项",
     "shot": "04_WeKnora知识源.png",
     "note": "D6 不是平台入口，而是需求补充说明「仍然基于PO模式生成测试用例，或者让AI」；真正的落地依据是 G6「将weknora结合到现在的项目中」与 E6「基于 Browser-use」。本轮按 G6 口径接入 WeKnora 知识源。"},
    {"row": 27, "status": "平台已有",
     "impl": "backend/app/app_devices.py（ensure_device_catalog / _defaults）\n"
             "backend/app/routers/testing.py:3524（GET /app/devices）",
     "tests": "backend/tests/test_app_devices_sync.py（既有）",
     "shot": "06_Android设备管理.png"},
    {"row": 28, "status": "平台已有",
     "impl": "backend/app/app_devices.py:_adb_binary()（adb 发现 + Android SDK 回退）\n"
             "backend/app/routers/testing.py（设备 toggle / release）",
     "tests": "backend/tests/test_app_devices_sync.py::test_adb_binary_falls_back_to_android_sdk（既有）",
     "shot": "06_Android设备管理.png"},
    {"row": 29, "status": "平台已有",
     "impl": "backend/app/routers/app_runner.py（/runs/start、/runs/{run_id}/events、/media/{run_id}/{name}）\n"
             "backend/app/app_executor.py、app_media.py",
     "tests": "backend/tests/test_app_executor.py、test_app_duplicate_run.py（既有）",
     "shot": "07_APP自动化用例.png"},
    {"row": 30, "status": "平台已有（形态差异）",
     "impl": "backend/app/regression_plan.py（build_plan / batch_case_preview / start_batch）\n"
             "backend/app/routers/prd.py\nsrc/pages/project/RequirementRegressionPlan.tsx",
     "tests": "后端既有回归计划测试；本轮代码核对",
     "shot": "08_测试用例列表.png"},
    {"row": 31, "status": "平台已有",
     "impl": "backend/app/case_runner.py\nbackend/app/routers/test_runs.py（/run、/runs、/runs/{run_id}）\n"
             "src/pages/project/CaseList.tsx",
     "tests": "backend/tests/test_test_runner.py、test_case_runner_review.py（既有）",
     "shot": "08_测试用例列表.png"},
    {"row": 32, "status": "本次真实化",
     "impl": "backend/app/routers/core.py:75-129（dashboard 现算）\nsrc/pages/global/Dashboard.tsx（STAT_TIPS 口径）",
     "tests": "backend/tests/test_feature_dashboard_real.py 13 项\nsrc/pages/global/Dashboard.test.tsx 10 项",
     "shot": "01_工作台_数据看板.png"},
    {"row": 33, "status": "平台已有（形态差异）",
     "impl": "backend/app/routers/testing.py:/api-reports、/api-reports/{id}/ai-analysis\n"
             "src/pages/project/ApiReports.tsx",
     "tests": "backend/tests/test_failure_cluster.py、test_api.py（既有）",
     "shot": "10_接口执行报告.png"},
    {"row": 34, "status": "平台已有（形态差异）",
     "impl": "backend/app/perf/k6_script.py（脚本生成）\nbackend/app/perf/models.py（SCENARIOS/DEFAULT_THREAD/DEFAULT_SLA）\n"
             "backend/app/routers/performance.py:/scenarios CRUD + /duplicate + /import-apis",
     "tests": "backend/tests/test_perf_engine.py、test_perf_api.py（既有）",
     "shot": "09_性能测试概览.png"},
    {"row": 35, "status": "平台已有",
     "impl": "backend/app/routers/app_nodes.py（/nodes、/nodes/pair-codes、/nodes/pair、heartbeat、commands）\n"
             "backend/app/app_nodes.py",
     "tests": "backend/tests/test_execution_nodes.py（既有）",
     "shot": "09_性能测试概览.png"},
    {"row": 36, "status": "平台已有（形态差异）",
     "impl": "backend/app/perf/runner.py:live_metrics（运行中内存聚合 / 结束降采样）\n"
             "backend/app/routers/performance.py:/executions/{id}/metrics\n"
             "src/pages/project/performance/ExecutionReport.tsx",
     "tests": "backend/tests/test_perf_runner.py（既有，4 项在 Windows 下与原版同样失败）",
     "shot": "09_性能测试概览.png"},
    {"row": 37, "status": "平台已有",
     "impl": "backend/app/routers/testing.py（接口执行 elapsedMs/status 记录）\n"
             "backend/app/perf/metrics.py（p95 / 错误率 / TPS 聚合）",
     "tests": "backend/tests/test_perf_engine.py、test_api.py（既有）",
     "shot": "09_性能测试概览.png"},
    {"row": 38, "status": "平台已有",
     "impl": "backend/app/webhooks.py（CHANNEL_TYPES 4 类 / EVENTS 6 类 / send / dispatch / retry）\n"
             "backend/app/routers/admin.py:220-295（channels CRUD + test + toggle + deliveries）",
     "tests": "backend/tests/test_unified_notifications.py 5 项（本轮复跑全绿）",
     "shot": "11_通知配置.png"},
    {"row": 39, "status": "平台已有（形态差异）",
     "impl": "backend/app/webhooks.py:_message（按事件/渠道拼装）、_deliver",
     "tests": "backend/tests/test_unified_notifications.py（断言 msg_type 与正文）",
     "shot": "11_通知配置.png"},
    {"row": 40, "status": "平台已有",
     "impl": "backend/app/routers/testing.py:2024（/api-defs/logs/tail）\nbackend/app/audit.py（审计中间件）\n"
             "backend/app/routers/admin.py:297-305（/admin/audits）\nsrc/pages/admin/AuditLog.tsx",
     "tests": "backend/tests/test_security.py（审计相关，既有）",
     "shot": "12_审计日志.png"},
    {"row": 41, "status": "本次新增",
     "impl": "backend/app/fileshare.py（整文件）\nbackend/app/routers/core.py:132-177（4 个端点）\n"
             "src/pages/global/FileShare.tsx\nsrc/api/fileshare.ts",
     "tests": "backend/tests/test_feature_fileshare.py 19 项\nsrc/api/fileshare.test.ts 8 项\nsrc/pages/global/FileShare.test.tsx 12 项",
     "shot": "05_内网文件传输.png"},
]

STATUS_FILL = {
    "本次真实化": PatternFill("solid", fgColor="C6EFCE"),
    "本次新增": PatternFill("solid", fgColor="C6EFCE"),
    "平台已有": PatternFill("solid", fgColor="E2E8F0"),
    "平台已有（形态差异）": PatternFill("solid", fgColor="FEF3C7"),
}


def cell_text(grid, row: int, col: int) -> str:
    v = grid[row][col - 1]
    if v is None:
        return ""
    return str(v).replace("\n", " ").strip()


def build_excel(header: list[str], grid: dict[int, list]) -> Path:
    wb = openpyxl.Workbook()

    # ---------- Sheet1：单元格级对照 ----------
    ws = wb.active
    ws.title = "单元格对照"
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor="1F3864")
    head_font = Font(color="FFFFFF", bold=True, size=11)

    cols = [
        ("Excel 行", 9),
        ("A 列 功能模块", 16),
        ("B 列 功能明细", 18),
        ("C 列 功能说明", 40),
        ("D 列 平台入口/页面", 18),
        ("E 列 验收标准", 22),
        ("F 列 开发人", 9),
        ("G 列 日期", 22),
        ("状态", 20),
        ("本轮实现位置（含单元格地址）", 56),
        ("测试证据", 46),
        ("对应截图", 30),
        ("单元格备注", 44),
    ]
    for i, (name, width) in enumerate(cols, start=1):
        c = ws.cell(1, i, name)
        c.fill = head_fill
        c.font = head_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
        ws.column_dimensions[get_column_letter(i)].width = width

    for r, item in enumerate(MAPPING, start=2):
        row = item["row"]
        # 实现位置前加上单元格坐标说明
        impl = f"[F{row}=文炫] {item['impl']}"
        values = [
            f"row{row}",
            cell_text(grid, row, 1),
            cell_text(grid, row, 2),
            cell_text(grid, row, 3),
            cell_text(grid, row, 4),
            cell_text(grid, row, 5),
            cell_text(grid, row, 6),
            cell_text(grid, row, 7),
            item["status"],
            impl,
            item["tests"],
            item["shot"],
            item.get("note", ""),
        ]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(r, c, v)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
        fill = STATUS_FILL.get(item["status"])
        if fill:
            ws.cell(r, 9).fill = fill
            ws.cell(r, 9).font = Font(bold=True)
        ws.row_dimensions[r].height = 92
    ws.freeze_panes = "B2"

    # ---------- Sheet2：表头错位说明 ----------
    ws2 = wb.create_sheet("表头错位说明")
    ws2.column_dimensions["A"].width = 14
    ws2.column_dimensions["B"].width = 26
    ws2.column_dimensions["C"].width = 60
    for i, name in enumerate(["列", "表头原文", "数据实际语义 / 处理方式"], start=1):
        c = ws2.cell(1, i, name)
        c.fill = head_fill
        c.font = head_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    mis = [
        ("A", "功能模块", "与数据一致：AI 智能能力 / APP 自动化测试 / 测试执行与报告 / 性能测试与监控 / 通知与运维工具"),
        ("B", "功能明细", "与数据一致：功能名称（如「多模型配置」「内网文件传输」）"),
        ("C", "平台入口/页面", "错位：C 列实际是【功能说明/需求描述】。例 C5=「支持 DeepSeek、通义千问、硅基流动及其他模型配置」。本表按真实语义标为「C 列 功能说明」。"),
        ("D", "核实说明", "错位：D 列多数行实际是【平台入口/页面】（D5=配置中心、D41=内网文件传输），但个别行是需求补充说明——D6=「仍然基于PO模式生成测试用例，或者让AI」。本表按真实语义标为「D 列 平台入口/页面」，遇到非入口值在下方逐项标注。"),
        ("E", "验收标准", "与数据一致：验收口径。例 E5=「支持连接测试」、E36=「与 InfluxDB 集成」。"),
        ("F", "开发人", "与数据一致，但存在合并单元格（F10:F14 / F21:F26 / F27:F29 / F30:F33 / F34:F37 / F38:F41 等）。必须展开合并后才能判归属，否则漏行。"),
        ("G", "日期", "与数据一致，同样有合并（G30:G33 / G46:G48 等）。row34~row41 的 G 列为空。"),
    ]
    for r, (col, head, real) in enumerate(mis, start=2):
        for c, v in enumerate([col, head, real], start=1):
            cell = ws2.cell(r, c, v)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
        if col in {"C", "D"}:
            ws2.cell(r, 3).fill = PatternFill("solid", fgColor="FDE2E2")
        ws2.row_dimensions[r].height = 54
    ws2.freeze_panes = "A2"

    # ---------- Sheet3：合并单元格清单 ----------
    ws3 = wb.create_sheet("合并单元格")
    for i, (name, w) in enumerate([("区域", 16), ("覆盖行", 14), ("值（展开后）", 46), ("说明", 34)], start=1):
        c = ws3.cell(1, i, name)
        c.fill = head_fill
        c.font = head_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
        ws3.column_dimensions[get_column_letter(i)].width = w

    wb_src = openpyxl.load_workbook(XLSX_IN)
    ws_src = wb_src["功能明细"]
    ranges = sorted(ws_src.merged_cells.ranges, key=lambda m: (m.min_col, m.min_row))
    for r, m in enumerate(ranges, start=2):
        val = ws_src.cell(m.min_row, m.min_col).value
        letter = get_column_letter(m.min_col)
        covers = f"{letter}{m.min_row}:{letter}{m.max_row}"
        note = ""
        if letter == "F" and str(val).strip() == "文炫":
            note = "本次范围（文炫）"
        elif letter == "F":
            note = f"其他开发人：{val}"
        elif letter == "G":
            note = "日期合并"
        for c, v in enumerate([str(m), covers, "" if val is None else str(val).replace("\n", " "), note], start=1):
            cell = ws3.cell(r, c, v)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
        if note == "本次范围（文炫）":
            ws3.cell(r, 4).fill = PatternFill("solid", fgColor="C6EFCE")
    ws3.freeze_panes = "A2"

    wb.save(OUT_XLSX)
    return OUT_XLSX


def build_md(header: list[str], grid: dict[int, list]) -> str:
    lines = [
        "# 文炫 17 项 · Excel 单元格对照表",
        "",
        f"源文件：`{XLSX_IN}` → sheet `功能明细`",
        "",
        "## ⚠ 先看这个：表头与数据错位",
        "",
        "| 列 | 表头原文 | 数据实际语义 |",
        "|---|---|---|",
        "| C | 平台入口/页面 | **错位**——实际是「功能说明」。例 `C5` = 支持 DeepSeek、通义千问、硅基流动及其他模型配置 |",
        "| D | 核实说明 | **错位**——实际是「平台入口/页面」。例 `D5` = 配置中心、`D41` = 内网文件传输 |",
        "| F | 开发人 | 有合并单元格，必须展开后判归属（见下表） |",
        "",
        "下表按数据真实语义标注，单元格地址可直接在 Excel 里定位。",
        "",
        "## 17 项逐条对照",
        "",
    ]
    for item in MAPPING:
        row = item["row"]
        lines += [
            f"### row{row} · {cell_text(grid, row, 2)}",
            "",
            "| 列 | 单元格 | 内容 |",
            "|---|---|---|",
            f"| A 功能模块 | `A{row}` | {cell_text(grid, row, 1)} |",
            f"| B 功能明细 | `B{row}` | {cell_text(grid, row, 2)} |",
            f"| C 功能说明 | `C{row}` | {cell_text(grid, row, 3) or '（空）'} |",
            f"| D 平台入口/页面 | `D{row}` | {cell_text(grid, row, 4) or '（空）'} |",
            f"| E 验收标准 | `E{row}` | {cell_text(grid, row, 5) or '（空）'} |",
            f"| F 开发人 | `F{row}` | **{cell_text(grid, row, 6)}** |",
            f"| G 日期 | `G{row}` | {cell_text(grid, row, 7) or '（空）'} |",
            "",
            f"**状态**：{item['status']}",
            "",
            f"**本轮实现位置**：",
            "```",
            item["impl"],
            "```",
            f"**测试证据**：{' / '.join(item['tests'].splitlines())}",
            "",
            f"**对应截图**：`{item['shot'].replace(chr(10), '`、`')}`",
            "",
        ]
        if item.get("note"):
            lines += [f"> 备注：{item['note']}", ""]

    lines += [
        "## 合并单元格清单（F 列归属依据）",
        "",
        "| 区域 | 值 | 说明 |",
        "|---|---|---|",
    ]
    wb_src = openpyxl.load_workbook(XLSX_IN)
    ws_src = wb_src["功能明细"]
    for m in sorted(ws_src.merged_cells.ranges, key=lambda x: (x.min_col, x.min_row)):
        val = ws_src.cell(m.min_row, m.min_col).value
        letter = get_column_letter(m.min_col)
        sval = "" if val is None else str(val).replace("\n", " ")
        note = ""
        if letter == "F" and str(val).strip() == "文炫":
            note = "**本次范围**"
        elif letter == "F":
            note = f"其他开发人"
        lines.append(f"| `{m}` | {sval} | {note} |")

    return "\n".join(lines)


if __name__ == "__main__":
    header, grid = load_rows()
    x = build_excel(header, grid)
    OUT_MD.write_text(build_md(header, grid), encoding="utf-8")
    print(json.dumps({
        "excel": str(x), "excel_kb": round(x.stat().st_size / 1024),
        "md": str(OUT_MD), "md_kb": round(OUT_MD.stat().st_size / 1024),
        "rows": len(MAPPING),
    }, ensure_ascii=False, indent=2))
