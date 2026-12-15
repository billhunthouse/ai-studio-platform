"""业务闭环技能：可追溯用例、脚本生命周期与缺陷分析。

这些函数只做确定性计算；缺陷落库由 quality router 按项目权限执行。
"""
from __future__ import annotations

from typing import Any

from .engine import artifact, combined_cases, finding, result


def requirement_score(text: str) -> dict[str, Any]:
    from ..requirement_review import (
        REVIEW_DIMENSIONS, _grade, _overall_score, _skill_with_rules, _verdict,
    )
    from ..skill_executor import run_skill_rules

    dimensions = []
    for dimension in REVIEW_DIMENSIONS:
        skill = _skill_with_rules(dimension)
        engine_rules = [rule for rule in skill.get("rules", [])
                        if rule.get("implementation", {}).get("type") == "engine"]
        deferred = [rule["name"] for rule in skill.get("rules", []) if rule not in engine_rules]
        row = run_skill_rules({**skill, "rules": engine_rules}, text)
        if deferred:
            row["score"] = 0
        row.update(status="partial" if deferred else "complete", deferredRules=deferred)
        dimensions.append(row)
    score = _overall_score(dimensions)
    deferred = any(row["deferredRules"] for row in dimensions)
    return {
        "score": score, "grade": _grade(score),
        "verdict": "待语义复核" if deferred else _verdict(score),
        "label": "本地规则初评分，不是业务验收通过率",
        "dimensions": dimensions,
        "formula": "Σ(维度分 × 维度权重) ÷ 已评估权重；无可用维度时为 0",
        "deduction": {"blocker": 25, "major": 15, "minor": 8, "suggestion": 3},
        "calibration": {
            "weightsTotal": sum(row["weight"] for row in dimensions),
            "evaluatedWeights": sum(row["weight"] for row in dimensions if row.get("score") is not None),
            "checks": [
                {"name": "权重与边界", "passed": sum(row["weight"] for row in dimensions) == 100
                 and all(0 <= row["score"] <= 100 for row in dimensions)},
                {"name": "证据可追溯", "passed": all("issues" in row for row in dimensions)},
                {"name": "语义规则覆盖", "passed": all(row["status"] == "complete" for row in dimensions)},
            ],
            "method": "用业务专家标注的完整/缺失/矛盾样例校准检出率、误报率与排序一致性；按业务域分层评审，不能用单个高分样例证明合理。",
            "note": "未执行的语义规则不计为已通过；业务阈值须经项目历史缺陷与专家样本标定。",
        },
    }


def impact_case_generation(data: dict[str, Any]):
    """按影响来源生成待评审用例。

    根因修复：
    1. 旧实现只把 changes/flows/apis 逐条映射成 1 条用例，未接入平台已有的多方法组合生成；
    2. 现在优先把 impacts 映射为 criteria/constraints，并复用 case-suite-generation 的
       范围分析、等价类、边界值、判定表、正反向用例生成；
    3. 每条用例保留 source、method、kind、expected、execution，供覆盖矩阵和页面核对。
    """
    changes = data.get("changes", [])
    flows = data.get("flows", [])
    apis = data.get("apis", [])
    kind_by_source = {
        **{item["id"]: "功能" for item in changes},
        **{item["id"]: "流程" for item in flows},
        **{item["id"]: "API" for item in apis},
    }
    sources = list(kind_by_source)
    duplicates = sorted({key for key in sources if sources.count(key) > 1})
    findings = [finding("来源唯一性", key, "为每项影响、流程和接口分配唯一来源 ID。") for key in duplicates]
    for item in [*changes, *flows, *apis]:
        if not item.get("precondition"):
            findings.append(finding("前置条件", item["id"], "补充账号、数据和订单状态等可复现条件。"))
    rows: list[dict[str, Any]] = []
    methods: set[str] = set()
    analysis = data.get("analysis")
    if analysis:
        suite = dict(analysis)
        if "scope" not in suite:
            suite["scope"] = {"changed": sources, "covered": data.get("covered", [])}
        output = combined_cases(suite)
        findings.extend(output["findings"])
        for case in output["artifacts"][0]["content"]:
            source = str(case.get("source") or "")
            kind = kind_by_source.get(source, "分析")
            method = str(case.get("method") or (
                "negative-test-generation" if case.get("type") == "负向" else "test-case-generation"))
            methods.add(method)
            rows.append({
                **case, "kind": kind, "method": method,
                "review": "pending", "execution": "not_run",
            })
    else:
        for key, items, kind in (("changes", changes, "功能"), ("flows", flows, "流程"), ("apis", apis, "API")):
            for item in items:
                if key == "changes":
                    steps = [item["action"]]
                elif key == "flows":
                    steps = item["steps"]
                else:
                    steps = [f"{item['method']} {item['path']}"]
                rows.append({
                    "id": f"TC-{len(rows) + 1:03}", "type": "正向", "kind": kind, "source": item["id"],
                    "method": "impact-mapping", "precondition": item.get("precondition", ""),
                    "steps": steps, "expected": item["expected"], "review": "pending",
                    "execution": "not_run",
                    **({"method": item["method"], "path": item["path"],
                        "expectedStatus": item["expectedStatus"]} if key == "apis" else {}),
                })
        methods.add("impact-mapping")
        findings.append(finding("分析方法", "未提供 analysis 输入", "补充等价类、边界值、判定表或正反向规则，生成完整用例集。"))
    missing = sorted(set(data.get("covered", [])) - {row["source"] for row in rows})
    findings.extend(finding("覆盖映射", key, "已有覆盖必须引用本次生成的来源 ID。") for key in missing)
    uncovered = sorted({row["source"] for row in rows} - set(data.get("covered", [])))
    if not rows:
        findings.append(finding("影响范围", "没有功能、流程或 API 输入", "先执行代码影响分析并补充验收规则。"))
    counts = {kind: sum(1 for row in rows if row["kind"] == kind) for kind in ("功能", "流程", "API", "分析")}
    status = "review" if findings or uncovered else "pass"
    summary = (f"按影响范围生成 {len(rows)} 条待评审用例（功能 {counts['功能']} · 流程 {counts['流程']} · "
               f"API {counts['API']} · 分析 {counts['分析']}），使用 {len(methods)} 种分析方法，"
               f"{len(uncovered)} 个来源尚无覆盖。")
    return result(summary, status, findings, [
        artifact("影响范围用例.json", rows),
        artifact("覆盖矩阵.json", {"uncovered": uncovered, "covered": data.get("covered", []),
                                    "methods": sorted(methods), "counts": counts,
                                    "note": "生成和评审不等于真实执行。"}),
    ])


def automation_lifecycle(data: dict[str, Any]):
    from .engine import CATALOG, api_script, playwright_script, text_review

    artifacts, findings = [], []
    if "api" in data:
        artifacts.extend(api_script(data["api"])["artifacts"])
    if "ui" in data:
        artifacts.extend(playwright_script(data["ui"])["artifacts"])
    if data.get("sourceCode"):
        review = text_review({"text": data["sourceCode"]}, CATALOG["automation-code-review"])
        findings.extend(review["findings"])
        artifacts.append(artifact("维护评审.json", {"findings": review["findings"],
            "recommendation": "先复核断言和等待条件，再执行；失败修订必须生成新版本。"}))
    if not artifacts:
        return result("未提供生成或维护输入。", "review",
                      [finding("脚本输入", "API、UI 和现有脚本均为空", "至少提供一项输入。")])
    artifacts.append(artifact("生命周期.json", {
        "current": "draft", "next": "needs_review",
        "transitions": ["draft → needs_review", "needs_review → executable（隔离运行）",
                        "executable → verified（保留真实证据）", "verified → needs_review（代码或契约变化）"],
        "verified": False, "note": "本 Skill 不连接业务系统，也不把脚本生成或语法检查冒充执行通过。",
    }))
    return result("已生成/复核自动化草稿；需在隔离环境执行后才能转为已验证。", "review", findings, artifacts)


def defect_intelligence(data: dict[str, Any]):
    from .engine import classify, root_cause

    classification = classify({"log": data["log"]})
    cause = root_cause({"baseline": data["baseline"], "observed": data["observed"],
                        "first_change": data["first_change"]})
    findings = [*classification["findings"], *cause["findings"]]
    return result("失败分类与同期差异已整理；根因需最小变更复现实验确认。", "review", findings, [
        artifact("缺陷分析.json", {"classification": classification["artifacts"][0]["content"],
                                    "rootCause": "unconfirmed", "baseline": data["baseline"],
                                    "observed": data["observed"], "nextEvidence": cause["findings"][0]["action"]}),
    ])


def defect_draft(data: dict[str, Any]):
    return result("缺陷草稿请求已校验；不会自动转正或推送外部系统。", "review",
                  [finding("人工确认", "草稿必须由项目成员复核严重级别与归属", "在缺陷管理中确认或取消。")],
                  [artifact("缺陷草稿.json", {**data, "status": "待确认", "externalSync": "not_requested"})])
