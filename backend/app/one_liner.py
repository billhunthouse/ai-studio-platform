"""一句话 → 多条自动化用例草稿：端无关规划层 + 可插拔目标适配器。

编排范式（各端通用）：场景拆分 → 白名单 IR 收口 → 目标编译 → 安全扫描 → 草稿 →
人工确认 → 发布为正式资产。每端只提供自己的 IR 词表、编译器与资产发布映射，
执行链路完全复用既有实现（App: Maestro 本地节点；WebUI: Playwright 共享浏览器池）。

预留 target=api：接口用例的正确性来自 OpenAPI 契约与断言分层，不适合自然语言直译
关键字 IR，因此显式拒绝并说明原因，不静默生成第二套资产。

LLM 走 llm.chat_json，用户级配置由 main.py 的 llm_user_middleware 注入 current_user_id；
本模块不做后台线程调用，因此 ContextVar 可直接生效。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

from . import app_nl_ir, app_step_compiler, artifact_scan, nl_ir, ui_step_compiler
from .llm import chat_json
from .logic import now_label
from .store import store

MAX_CASES = 8
MAX_CONTEXT_CHARS = 4000
MAX_CONTEXT_LINES = 40
DRAFTS = "oneLinerDrafts"

TARGET_LABELS = {
    "app": "App 自动化（Maestro）",
    "webui": "WebUI 自动化（Playwright）",
    "api": "API 测试（接口预留）",
}
# 已实现目标；api 只登记 label，遇到时明确拒绝
IMPLEMENTED = ("app", "webui")
RESERVED = "api"

APP_KEYWORDS = """launch(启动App, args: package/wait), click(点击, args: value/locatorStrategy),
input(输入, args: value/text/locatorStrategy), swipe(滑动, args: from/to), wait(等待, args: ms),
image(图像识别, args: template/threshold), assert(断言, args: expected/layer),
screenshot(截图, args: filename), design_check(无法映射的抽象步骤, args: note)"""

WEB_KEYWORDS = """nav(打开页面, args: target/locator), fill(输入, args: target/locator/value),
click(点击, args: target/locator), select(下拉选择, args: target/locator/value),
check(勾选, args: target/locator), scroll(滚动, args: target/locator),
screenshot(截图, args: target/locator), assert(断言, args: expectation),
wait(等待, args: durationMs), design_check(无法定位的抽象步骤, args: category/advice)"""

LOCATOR_RULES = {
    "app": "定位值优先用 text=界面可见文本；只有上下文里明确出现 resource-id 时才能用 id=xxx。"
           "不得臆造控件标识或业务数据；未知输入值用 {{TEST_VALUE}}。",
    "webui": "定位器优先用 Playwright 语义写法（text=xxx / input[name='x'] / button:has-text('x')）；"
             "导航目标写成 /path 或完整 URL。不得臆造不存在的字段或业务数据；未知值用 {{TEST_VALUE}}。",
}


def _system(target: str, keywords: str, limit: int, context: str, package: str, base_url: str) -> str:
    parts = [
        "你是资深测试工程师。把用户的一句话需求拆成多条**可独立执行**的自动化测试用例。",
        f"最多 {limit} 条，覆盖正向、边界、异常与权限场景；标题互不重复，不要编造需求里没有的功能。",
        "只输出 JSON 对象，不要解释过程：",
        '{"cases":[{"title":"","designMethod":"场景法|等价类划分|边界值分析|错误猜测",'
        '"priority":"P0|P1|P2","steps":[{"raw":"中文步骤","keyword":"关键词","args":{},'
        '"confidence":"high|medium|low","note":""}]}]}',
        f"本端允许的 keyword 与 args 约定：\n{keywords}",
        LOCATOR_RULES[target],
        "规则：每条用例至少含一个 assert；定位不确定时 confidence=low 并在 note 说明；"
        "无法映射为具体操作的抽象步骤用 design_check，不要硬凑成可执行步骤。",
    ]
    if target == "app" and package:
        parts.append(f"被测 App 包名固定为 {package}，首步用 launch 且 args.package 填该值。")
    if target == "webui" and base_url:
        parts.append(f"被测站点根地址为 {base_url}，nav 的 target 用 /path 相对路径。")
    if context:
        parts.append("以下是当前页面可用的定位候选（仅可从中选取，不得臆造）：\n" + context)
    else:
        parts.append("未提供页面定位上下文，请只用需求文字里明确出现的界面文本。")
    return "\n".join(parts)


def _clean_context(text: str) -> tuple[str, int]:
    """上下文按行截断：最多 40 行 / 4000 字符，避免把整页 DOM/控件树外发。"""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    lines = lines[:MAX_CONTEXT_LINES]
    out = "\n".join(lines)[:MAX_CONTEXT_CHARS]
    return out, len(lines)


@dataclass(frozen=True)
class TargetAdapter:
    key: str
    label: str
    framework: str
    keywords: str
    sanitize: Callable[[list[Any]], list[dict[str, Any]]]
    compile: Callable[[dict[str, Any], list[dict[str, Any]], dict[str, Any]], dict[str, Any]]
    publish: Callable[[dict[str, Any], str], dict[str, Any]]


def _app_compile(case: dict, steps: list[dict], ctx: dict) -> dict:
    compiled = app_step_compiler.compile_case(
        {"title": case["title"], "packageName": ctx.get("packageName", "")},
        steps, framework="Maestro", allow_manual=True,
    )
    unsupported = [s for s in compiled["steps"] if s["keyword"] in ("design_check", "image")]
    warnings = list(compiled["warnings"])
    if unsupported:
        warnings.append(f"{len(unsupported)} 步需人工补全（Maestro 不支持该能力，脚本中已显式标注为人工核对，不会静默执行）")
    return {"script": compiled["script"], "framework": compiled["framework"],
            "scan": compiled["scan"], "irSteps": compiled["steps"], "warnings": warnings}


def _web_compile(case: dict, steps: list[dict], ctx: dict) -> dict:
    # to_playwright_script 用 StepIR(**s) 还原步骤，多传 index/executable 会抛 TypeError
    script_steps = [
        {k: v for k, v in s.items() if k in ("keyword", "args", "raw", "confidence", "note")}
        for s in steps
    ]
    ir_case = {
        "caseId": case.get("draftId") or "NL-DRAFT",
        "caseTitle": case["title"],
        "module": "",
        "baseUrl": str(ctx.get("baseUrl") or "").rstrip("/"),
        "steps": script_steps,
    }
    script = ui_step_compiler.to_playwright_script(ir_case)
    scan = artifact_scan.assert_safe(case["title"] + ".py", script)
    warnings: list[str] = []
    if scan["verdict"] == "warned":
        warnings.append("脚本安全扫描有中危提示，发布为正式资产前请复核")
    uncertain = [s for s in steps if s["keyword"] == "design_check" or s.get("confidence") == "low"]
    if uncertain:
        warnings.append(f"{len(uncertain)} 步定位不确定，脚本中已生成注释占位，执行前请人工补全定位器")
    return {"script": script, "framework": "Playwright · 关键字驱动", "scan": scan,
            "irSteps": steps, "warnings": warnings, "irCase": ir_case}


def _app_publish(draft: dict, pid: str) -> dict:
    asset_id = "AC-" + re.sub(r"\D", "", draft["id"])[-13:] or f"AC-{int(time.time() * 1000)}"
    case = {
        "id": asset_id, "projectId": pid, "title": draft["title"],
        "sourceCaseId": "", "irSteps": draft["irSteps"], "script": draft["script"],
        "framework": draft["framework"], "scan": draft["scan"], "status": "已确认",
        "note": f"一句话生成并已人工确认（草稿 {draft['id']}）",
        "createdAt": now_label(), "updatedAt": now_label(),
    }
    store.put("appCases", asset_id, case)
    return {"collection": "appCases", "assetId": asset_id, "status": "已确认"}


def _web_publish(draft: dict, pid: str) -> dict:
    asset_id = "US-" + re.sub(r"\D", "", draft["id"])[-13:] or f"US-{int(time.time() * 1000)}"
    case_id = "C-OL-" + re.sub(r"\D", "", draft["id"])[-13:]
    ir_case = dict(draft.get("irCase") or {})
    ir_case["caseId"] = case_id
    ir_case["caseTitle"] = draft["title"]
    script = {
        "id": asset_id, "projectId": pid, "caseId": case_id, "caseTitle": draft["title"],
        "name": draft["title"][:80], "framework": draft["framework"],
        "content": draft["script"], "ir": ir_case, "scan": draft["scan"],
        "status": "启用", "source": "一句话生成", "updatedAt": now_label(),
    }
    store.put("uiScripts", asset_id, script)
    return {"collection": "uiScripts", "assetId": asset_id, "status": "启用"}


ADAPTERS: dict[str, TargetAdapter] = {
    "app": TargetAdapter("app", TARGET_LABELS["app"], "Maestro", APP_KEYWORDS,
                         app_nl_ir._sanitize, _app_compile, _app_publish),
    "webui": TargetAdapter("webui", TARGET_LABELS["webui"], "Playwright", WEB_KEYWORDS,
                           nl_ir._sanitize, _web_compile, _web_publish),
}


def _fallback_cases(sentence: str, target: str, ctx: dict, reason: str) -> tuple[list[dict], str, list[str]]:
    """LLM 不可用时的确定性兜底：只产出 1 条待补全草稿，不伪装成可执行资产。"""
    lines = [s.strip() for s in re.split(r"[；;，,。\n]", str(sentence or "")) if s.strip()]
    steps: list[dict] = []
    for raw in lines[:8]:
        step = (app_nl_ir.compile_step(raw) if target == "app"
                else ui_step_compiler.compile_step(raw).__dict__)
        step = {k: v for k, v in step.items() if k != "delay_ms"}
        steps.append(step)
    if not steps:
        steps = [{"keyword": "design_check", "args": {"note": "无法从一句话解析出步骤"},
                  "raw": sentence, "confidence": "low", "note": "需人工补全"}]
    cases = [{"title": "一句话生成待补全用例", "designMethod": "场景法", "priority": "P1",
              "steps": steps}]
    warnings = [f"LLM 不可用或输出不合法（{reason[:120]}），已回退规则编译：仅生成 1 条待人工补全草稿，不承诺可执行"]
    return cases, "rules", warnings


def compile_item(adapter: TargetAdapter, item: dict, ctx: dict) -> dict[str, Any]:
    """单条用例：白名单收口 → 目标编译 → 安全扫描。plan 与 save 共用，保证产物一致。"""
    title = str(item.get("title") or "").strip()[:80] or "一句话用例"
    case_warnings: list[str] = []
    steps = adapter.sanitize(item.get("steps") or item.get("irSteps") or [])
    for order, step in enumerate(steps, 1):
        step["index"] = order
    if not steps:
        case_warnings.append("该用例没有可编译步骤，请人工补充")
        steps = [{"index": 1, "keyword": "design_check", "args": {"note": "步骤缺失"},
                  "raw": "", "confidence": "low", "note": "请人工补全"}]
    compiled = adapter.compile({"title": title}, steps, ctx)
    confidence = "low" if any(
        s.get("keyword") == "design_check" or s.get("confidence") == "low" for s in steps
    ) else "high"
    return {
        "title": title,
        "designMethod": str(item.get("designMethod") or "场景法"),
        "priority": item.get("priority") if item.get("priority") in ("P0", "P1", "P2") else "P1",
        "confidence": confidence,
        "irSteps": compiled["irSteps"],
        "script": compiled["script"],
        "framework": compiled["framework"],
        "scan": compiled["scan"],
        "warnings": case_warnings + compiled["warnings"],
        "irCase": compiled.get("irCase"),
        "needsReview": confidence == "low" or compiled["scan"]["verdict"] != "passed",
    }


def plan(
    sentence: str,
    target: str = "app",
    limit: int = MAX_CASES,
    context_text: str = "",
    use_context: bool = False,
    package_name: str = "",
    base_url: str = "",
) -> dict[str, Any]:
    """纯预览：不落库、不执行。返回 {target, engine, contextUsed, warnings, cases[]}。"""
    key = str(target or "app").strip()
    if key == RESERVED:
        raise ValueError("API 端暂未接入一句话生成：接口用例需由 OpenAPI 契约与断言分层驱动，"
                         "自然语言直译 IR 会臆造字段。请使用「接口管理 → 从契约生成用例」。")
    adapter = ADAPTERS.get(key)
    if not adapter:
        raise ValueError(f"不支持的生成目标：{key}（可用：{', '.join(IMPLEMENTED)}）")

    text = str(sentence or "").strip()
    if not text:
        raise ValueError("请输入一句话测试需求")
    cap = max(1, min(int(limit or MAX_CASES), MAX_CASES))
    context, context_lines = _clean_context(context_text) if use_context else ("", 0)
    ctx = {"packageName": str(package_name or "").strip(), "baseUrl": str(base_url or "").strip()}
    warnings: list[str] = []

    # 1) LLM 一次输出多条用例 + 各端 IR
    try:
        payload = chat_json(
            _system(key, adapter.keywords, cap, context, ctx["packageName"], ctx["baseUrl"]),
            "一句话需求：" + text,
        )
        raw_cases = payload.get("cases") if isinstance(payload, dict) else None
        if not isinstance(raw_cases, list) or not raw_cases:
            raise ValueError("模型没有返回任何用例")
        engine = "llm"
    except Exception as exc:  # noqa: BLE001 —— LLMUnavailable / 输出不合法都回退
        raw_cases, engine, warnings = _fallback_cases(text, key, ctx, str(exc))

    # 2) 先按标题去重（不静默丢条），再按上限截断，最后逐条白名单收口 + 编译 + 安全扫描
    seen: set[str] = set()
    candidates: list[dict] = []
    for index, item in enumerate(raw_cases, 1):
        if not isinstance(item, dict):
            warnings.append(f"第 {index} 条输出结构不正确，已跳过")
            continue
        title = str(item.get("title") or "").strip()[:80] or f"一句话用例 {index}"
        if title in seen:
            warnings.append(f"重复标题「{title}」已去重")
            continue
        seen.add(title)
        candidates.append({**item, "title": title})
    if len(candidates) > cap:
        warnings.append(f"模型返回 {len(candidates)} 条用例，按单轮上限只保留前 {cap} 条")
    cases: list[dict] = []
    for item in candidates[:cap]:
        title = item["title"]
        try:
            case = compile_item(adapter, item, ctx)
            # 规则回退产物只作待补全草稿，必须强制人工核对，不能伪装成可执行资产
            if engine == "rules":
                case["needsReview"] = True
            cases.append(case)
        except ValueError as exc:
            warnings.append(f"「{title}」编译失败，已跳过：{exc}")
            continue
    if not cases:
        raise ValueError("没有生成任何可保存的用例草稿，请精简描述或检查 LLM 配置")
    return {
        "target": key,
        "targetLabel": adapter.label,
        "engine": engine,
        "contextUsed": bool(context),
        "contextLines": context_lines,
        "warnings": warnings,
        "cases": cases,
        "limit": cap,
    }


def save_drafts(
    pid: str, target: str, sentence: str, cases: list[dict],
    context_used: bool = False, package_name: str = "", base_url: str = "",
) -> dict[str, Any]:
    """把勾选的用例写入统一草稿箱；服务端按 IR 重新编译，不信任前端回传的脚本。

    全部落为草稿，不自动执行；发布（人工确认）时才写入各端正式资产库。
    """
    key = str(target or "app").strip()
    adapter = ADAPTERS.get(key)
    if not adapter:
        raise ValueError(f"不支持的生成目标：{key}")
    ctx = {"packageName": str(package_name or "").strip(), "baseUrl": str(base_url or "").strip()}
    created: list[dict] = []
    skipped: list[dict] = []
    for index, item in enumerate(cases[:MAX_CASES], 1):
        if not isinstance(item, dict) or not str(item.get("title") or "").strip():
            skipped.append({"index": index, "reason": "用例结构不正确"})
            continue
        try:
            compiled = compile_item(adapter, item, ctx)
        except ValueError as exc:
            skipped.append({"index": index, "reason": str(exc)})
            continue
        draft_id = f"OL-{int(time.time() * 1000)}-{index}"
        draft = {
            "id": draft_id, "projectId": pid,
            "target": key, "targetLabel": adapter.label,
            **compiled,
            # 预览里已标记需核对的（如规则回退产物），保存后不得丢失标记
            "needsReview": bool(compiled["needsReview"] or item.get("needsReview")),
            "sourceSentence": str(sentence or "")[:500],
            "contextUsed": bool(context_used),
            "status": "草稿", "assetId": "",
            "createdAt": now_label(), "updatedAt": now_label(),
        }
        store.put(DRAFTS, draft_id, draft)
        created.append(draft)
    return {"created": created, "skipped": skipped, "count": len(created)}


def list_drafts(pid: str) -> list[dict[str, Any]]:
    return list(reversed(store.all(DRAFTS, pid)))


def delete_draft(pid: str, draft_id: str) -> None:
    draft = store.get(DRAFTS, draft_id, pid)
    if not draft:
        raise ValueError("草稿不存在")
    if draft.get("status") == "已发布":
        raise ValueError("已发布草稿不可删除，请到对应资产库处理")
    store.delete(DRAFTS, draft_id)


def publish_draft(pid: str, draft_id: str) -> dict[str, Any]:
    """人工确认：按 target 发布到对应正式资产库，之后走各端既有执行链路。"""
    draft = store.get(DRAFTS, draft_id, pid)
    if not draft:
        raise ValueError("草稿不存在")
    if draft.get("status") == "已发布":
        raise ValueError("该草稿已发布，请勿重复确认")
    adapter = ADAPTERS.get(str(draft.get("target") or ""))
    if not adapter:
        raise ValueError("草稿的目标端不支持发布")
    result = adapter.publish(draft, pid)
    draft["status"] = "已发布"
    draft["assetId"] = result["assetId"]
    draft["publishedCollection"] = result["collection"]
    draft["updatedAt"] = now_label()
    store.put(DRAFTS, draft_id, draft)
    return {"draft": draft, **result}


def targets() -> list[dict[str, Any]]:
    return [
        {"key": key, "label": TARGET_LABELS[key], "framework": ADAPTERS[key].framework, "enabled": True}
        for key in IMPLEMENTED
    ] + [{"key": RESERVED, "label": TARGET_LABELS[RESERVED], "framework": "契约驱动",
          "enabled": False, "reason": "接口用例需由 OpenAPI 契约与断言分层驱动，暂不接入一句话生成"}]
