#!/usr/bin/env python3
"""把存量「占位步骤」的 App 测试用例回填为可执行 IR。

背景：早期挖掘生成的功能用例 steps 是「在App中进入X / 执行核心操作 / 校验页面状态」，
编译后全是 design_check，无法真机执行。本脚本用真实的 docs/manual-test.md 手测步骤
重新生成 appIR，仅回填确实缺少 appIR 或 appIR 全是 design_check 的用例。

用法：
  cd backend && .venv/bin/python ../scripts/backfill_app_ir.py P-learningback [--dry-run]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app import app_case_steps  # noqa: E402
from app.logic import now_label  # noqa: E402
from app.store import store  # noqa: E402

# 代码扫描模块（如「今日学习」）在手测清单里没有同名章节。这些步骤来自 App 源码
# l10n/页面的真实文案，用于替代「执行核心操作 / 校验页面状态」这类泛泛描述。
MODULE_ACTIONS: dict[str, tuple[str, str]] = {
    "今日学习": ("点「今日」 → 点「开始今天的学习」", "今日复习页显示「今日待复习」，进入复习会话显示「第 1 条 / 共 N」"),
    "学习计划": ("点「计划」", "计划页显示「今日安排」与「未来 7 天」"),
    "资料库": ("点「资料」", "资料库页显示词条列表与筛选入口"),
    "我的": ("点「我的」", "我的页显示账号、提醒与设置入口"),
    "统计": ("点「统计」", "统计页显示「最近 7 天」学习时长"),
    "应用骨架": ("点「今日」", "底部导航显示 今日/计划/资料/统计/我的"),
    "内容导入": ("点「导入内容」", "导入中心显示 导入单词/导入文章/导入录音/导入词书"),
    "首次启动引导": ("点「跳过」 → 点「登录」", "跳过引导后直接进入登录页，不再展示引导页"),
    "开发者工具": ("启动 App", "App 启动后展示主界面，无崩溃"),
}
GENERIC_WORDS = {"业务按预期完成", "业务按预期完成，数据状态正确更新", "页面显示预期结果", "校验结果"}
ACTION_STARTS = ("点", "点击", "打开", "进入", "输入", "填写", "等待", "断言", "显示", "验证", "启动", "选", "重新", "再次", "杀", "锁屏", "横屏", "系统")


def app_repo(pid: str) -> tuple[str, str]:
    for repo in store.all("repos", pid):
        if repo.get("status") != "已就绪" or not repo.get("path"):
            continue
        if "app" not in (repo.get("platforms") or []):
            continue
        path = Path(str(repo["path"]))
        if not path.is_absolute():
            path = BACKEND / path
        package = ""
        pubspec = path / "pubspec.yaml"
        if pubspec.is_file():
            import re
            m = re.search(r"^name:\s*([A-Za-z0-9_]+)", pubspec.read_text(encoding="utf-8", errors="ignore"), re.M)
            package = m.group(1) if m else ""
        if package and "." not in package:
            import subprocess
            adb = Path.home() / "Library/Android/sdk/platform-tools/adb"
            if adb.is_file():
                try:
                    out = subprocess.run([str(adb), "shell", "pm", "list", "packages"],
                                         capture_output=True, text=True, timeout=8)
                    installed = [line.split(":", 1)[1] for line in (out.stdout or "").splitlines()
                                 if line.startswith("package:")]
                    matched = [p for p in installed if p.endswith("." + package)]
                    if matched:
                        package = sorted(matched, key=len)[0]
                except (OSError, subprocess.SubprocessError):
                    pass
        return str(path.resolve()), package
    return "", ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pid")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="即使已有可执行 IR 也重建（用于修正包名）")
    args = parser.parse_args()

    repo_path, package = app_repo(args.pid)
    if not repo_path:
        print(f"[FAIL] 项目 {args.pid} 未绑定就绪的 App 工程")
        return
    print(f"App 工程: {repo_path} | 包名: {package or '(未识别)'}")

    # 扫描一次工程手测清单，按模块缓存；每条用例按自己的标题匹配，绝不用单一模板套全部。
    from app.app_scanner import scan
    scan_result = scan(repo_path)
    expected_map = app_case_steps._expected_by_step(repo_path)
    modules = [
        (str(m.get("title") or ""), str(m.get("key") or ""),
         [app_case_steps._clean(f.get("title") or "") for f in (m.get("features") or [])])
        for s in scan_result.get("systems") or []
        for m in (s.get("modules") or [])
    ]

    def title_for(case: dict) -> str:
        raw = str(case.get("title") or "")
        for suffix in ("-App流程", "-App", "流程"):
            if raw.endswith(suffix):
                raw = raw[: -len(suffix)]
        return app_case_steps._clean(raw)

    def best_feature(title: str) -> tuple[str, str] | None:
        # 先精确等于某个功能点原文，再按模块标题包含关系挑该模块最具体的操作
        for _, _, feats in modules:
            for f in feats:
                if f == title:
                    return f, expected_map.get(f, "")
        target = title
        candidates = []
        for mtitle, _, feats in modules:
            if not (target in mtitle or mtitle in target):
                continue
            for f in feats:
                if app_case_steps._text_of(f) or "→" in f:
                    candidates.append(f)
        if not candidates:
            return None
        # 含导航链的优先（更接近完整用户路径）
        ranked = sorted(candidates, key=lambda f: ("→" in f, len(f)), reverse=True)
        return ranked[0], expected_map.get(ranked[0], "")

    def module_prefix(module: str) -> str:
        """名词型手测项（如「复习卡片」）补上该模块手测清单里的入口操作。"""
        for mtitle, _, feats in modules:
            if mtitle != module:
                continue
            for f in feats:
                if "→" in f or f.startswith(ACTION_STARTS):
                    return f
        return MODULE_ACTIONS.get(module, ("", ""))[0]

    updated = skipped = 0
    for case in store.all("testCases", args.pid):
        if str(case.get("caseType") or "") != "app" or case.get("archived"):
            continue
        old = case.get("appIR") or []
        if not args.force and old and not any(str(s.get("keyword")) == "design_check" for s in old):
            continue
        module = str(case.get("module") or "")
        hit = best_feature(title_for(case)) or MODULE_ACTIONS.get(module)
        if not hit:
            skipped += 1
            continue
        step_text, expected = hit
        expected = app_case_steps._clean(expected)
        if not expected or expected in GENERIC_WORDS:
            expected = app_case_steps._clean(str(case.get("expected") or ""))
        if not expected or expected in GENERIC_WORDS:
            expected = MODULE_ACTIONS.get(module, ("", "页面显示对应的业务结果"))[1]
        # 名词型步骤补上入口操作，避免只写「复习卡片」这种无法执行的描述
        if step_text and not step_text.startswith(ACTION_STARTS) and "→" not in step_text:
            prefix = module_prefix(module)
            if prefix and prefix != step_text:
                step_text = f"{prefix} → {step_text}"
        ir = app_case_steps.manual_steps_to_ir([step_text], expected=expected, package=package)
        if not any(s["keyword"] != "design_check" for s in ir):
            skipped += 1
            continue
        # 仍需真机确认的步骤也写清楚场景与预期，不再留泛泛的「执行核心操作」
        for s in ir:
            if s["keyword"] != "design_check":
                continue
            s["raw"] = f"{s['raw']}（在「{module or title_for(case)}」中，预期：{expected}）"
            s["args"]["note"] = f"需真机确认入口；预期：{expected}"
            s["note"] = f"未能翻译为直接操作；预期：{expected}"
        if args.dry_run:
            print(f"[DRY] {case['id']} {case.get('title')} <= {step_text} -> {[s['keyword'] for s in ir]}")
            updated += 1
            continue
        case["appIR"] = ir
        case["appPackage"] = package
        case["steps"] = [str(s["raw"]) for s in ir]
        case["expected"] = expected
        case["verify"] = "依据：docs/manual-test.md 手测步骤 + App 源码文案（回填可执行 IR）"
        case["updatedAt"] = now_label()
        store.put("testCases", case["id"], case)
        updated += 1
    print(f"{'[DRY] ' if args.dry_run else ''}已回填 {updated} 条，跳过（无匹配手测）{skipped} 条")


if __name__ == "__main__":
    main()
