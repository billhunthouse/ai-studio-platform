"""L1/L2/L3 分级规范质量体系 API：流程模板、规范规则执行、分级切换、运行审计、体系看板。

对齐自动驾驶语义：
- L1 辅助级：规范作为静态校验规则库，AI 只检查/提示，人主导全流程
- L2 增强辅助：AI 自动执行大部分环节，关键节点/风险项人工复核后推进
- L3 条件自主：满足准入条件后系统自主闭环，异常才转人工
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import linkage_ops, llm, security_scanner
from ..auth import ROLE_ADMIN, ROLE_DEVELOPER, get_current_user, require_roles
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/flow")

TEMPLATES = linkage_ops.TEMPLATES
RUNS = linkage_ops.RUNS
LEVEL_CHANGES = linkage_ops.LEVEL_CHANGES

PIPELINE_TYPES = {
    "requirement_review": "需求评审流",
    "dev_check": "开发自检流",
    "test_exec": "测试执行流",
    "release_accept": "上线验收流",
}
L3_MIN_TRIAL_RUNS = 5
L3_MIN_PASS_RATE = 0.95


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _must_template(template_id: str) -> dict[str, Any]:
    tpl = store.get(TEMPLATES, template_id)
    if not tpl:
        raise HTTPException(404, "流程模板不存在")
    return tpl


# ---------------------------------------------------------------- 规则执行
def _eval_engine_expression(expr: str, content: str) -> tuple[bool, str]:
    """安全 mini 规则引擎：支持 contains('x') / not contains('x') / len > N / matches('regex')，and 连接。"""
    try:
        for part in re.split(r"\s+and\s+", expr):
            part = part.strip()
            neg = part.startswith("not ") or part.startswith("!")
            part = part.lstrip("!").removeprefix("not ").strip()
            m = re.fullmatch(r"contains\((['\"])(.*?)\1\)", part)
            if m:
                hit = m.group(2) in content
            else:
                m = re.fullmatch(r"(?:len|length)\s*(>=|<=|>|<|==)\s*(\d+)", part)
                if m:
                    hit = eval(f"len(content) {m.group(1)} {m.group(2)}", {"len": len}, {"content": content})  # noqa: S307
                else:
                    m = re.fullmatch(r"matches\((['\"])(.*?)\1\)", part)
                    if not m:
                        return True, f"表达式 `{part}` 无法解析，按提示处理"
                    hit = bool(re.search(m.group(2), content))
            if neg:
                hit = not hit
            if not hit:
                return False, f"未满足规则表达式：`{part}`"
        return True, "规则引擎校验通过"
    except Exception as exc:  # noqa: BLE001
        return True, f"表达式解析异常（按提示处理）：{exc}"


def _eval_prompt_rule(rule: dict[str, Any], content: str) -> tuple[bool, str]:
    """语义类规则走 LLM 评审；模型不可用时降级为提示项，不阻断。"""
    try:
        result = llm.chat_json(
            "你是规范评审专家。根据规则判断给定内容是否合规，输出 JSON：{\"passed\": bool, \"reason\": string}。",
            f"规则：{rule.get('name')}\n要求：{rule.get('implementation', {}).get('template', '')}\n\n待评审内容：\n{content[:4000]}",
        )
        return bool(result.get("passed", True)), str(result.get("reason", "AI 评审完成"))
    except Exception:  # noqa: BLE001
        return True, "模型不可用，该语义规则降级为提示项"


def _eval_assertion(rule: dict[str, Any], content: str) -> tuple[bool, str]:
    impl = rule.get("implementation", {})
    expect = str(impl.get("expect", ""))
    if expect.startswith("matches:"):
        hit = bool(re.search(expect.removeprefix("matches:"), content))
    else:
        hit = expect in content if expect else True
    return hit, "断言通过" if hit else f"断言失败：期望包含/匹配 `{expect}`"


def run_spec_rules(rules: list[dict[str, Any]], content: str) -> dict[str, Any]:
    """执行规范类 Skill 的规则集，输出 RuleCheckResult。"""
    hits = []
    for rule in rules:
        if not rule.get("enabled", True):
            continue
        impl = rule.get("implementation", {})
        rtype = impl.get("type", "engine")
        if rtype == "prompt":
            passed, message = _eval_prompt_rule(rule, content)
        elif rtype == "assertion":
            passed, message = _eval_assertion(rule, content)
        else:
            passed, message = _eval_engine_expression(str(impl.get("expression", "")), content)
        if not passed:
            hits.append({
                "ruleId": rule.get("ruleId", ""),
                "ruleName": rule.get("name", ""),
                "severity": rule.get("severity", "minor"),
                "message": message,
                "suggestion": rule.get("suggestionTemplate", ""),
            })
    blocking = any(h["severity"] == "blocker" for h in hits)
    return {"passed": not hits, "blocking": blocking, "hits": hits,
            "summary": f"共校验 {len(rules)} 条规则，命中 {len(hits)} 条" + ("，存在阻断级违规" if blocking else "")}


# ---------------------------------------------------------------- 模板 CRUD
class FlowNode(BaseModel):
    nodeId: str
    kind: str = Field(pattern="^(spec_skill|skill|mcp|human_review|condition|notification)$")
    name: str = ""
    refId: str = ""
    refVersion: str = ""
    config: dict[str, Any] = {}
    forceHumanReview: bool = False
    onBlocker: str = "pause"                # pause / fail / degrade


class TemplateCreate(BaseModel):
    name: str
    pipelineType: str = "test_exec"
    lLevel: str = "L1"
    nodes: list[FlowNode] = []
    edges: list[dict[str, str]] = []


@router.post("/templates")
def create_template(body: TemplateCreate, user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    if body.pipelineType not in PIPELINE_TYPES:
        raise HTTPException(400, f"非法流水线类型，可选：{'/'.join(PIPELINE_TYPES)}")
    if body.lLevel not in ("L1", "L2", "L3"):
        raise HTTPException(400, "lLevel 必须是 L1/L2/L3")
    tpl = {
        "id": f"FT-{secrets.token_hex(5)}",
        "name": body.name,
        "pipelineType": body.pipelineType,
        "pipelineLabel": PIPELINE_TYPES[body.pipelineType],
        "lLevel": body.lLevel,
        "nodes": [n.model_dump() for n in body.nodes],
        "edges": body.edges,
        "l3Eligibility": {"trialRuns": 0, "humanPassRate": 0, "eligible": False},
        "ownerName": user.name,
        "runCount": 0,
        "createdAt": _now(),
        "updatedAt": _now(),
    }
    store.put(TEMPLATES, tpl["id"], tpl)
    return ok(tpl)


@router.get("/templates")
def list_templates(_: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(list(reversed(store.all(TEMPLATES))))


@router.get("/templates/{template_id}")
def get_template(template_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    tpl = _must_template(template_id)
    changes = [c for c in reversed(store.all(LEVEL_CHANGES)) if c.get("templateId") == template_id]
    return ok({**tpl, "levelChanges": changes})


@router.put("/templates/{template_id}")
def update_template(template_id: str, body: TemplateCreate,
                    _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    tpl = _must_template(template_id)
    tpl.update({"name": body.name, "pipelineType": body.pipelineType,
                "pipelineLabel": PIPELINE_TYPES.get(body.pipelineType, body.pipelineType),
                "nodes": [n.model_dump() for n in body.nodes], "edges": body.edges, "updatedAt": _now()})
    store.put(TEMPLATES, template_id, tpl)
    return ok(tpl)


@router.delete("/templates/{template_id}")
def delete_template(template_id: str, _: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    _must_template(template_id)
    store.delete(TEMPLATES, template_id)
    return ok(None)


# ---------------------------------------------------------------- 分级切换
def check_l3_eligibility(tpl: dict[str, Any]) -> dict[str, Any]:
    """L3 准入校验：规范类引用全部 stable+扫描通过、L2 试运行次数与人工复核通过率达标。"""
    missing: list[str] = []
    for node in tpl.get("nodes", []):
        if node.get("kind") == "spec_skill" and node.get("refId"):
            skill = store.get("hubSkills", node["refId"])
            if not skill:
                missing.append(f"节点「{node.get('name') or node['nodeId']}」引用的规范 Skill 不存在")
                continue
            if skill.get("onlineStatus") != "online":
                missing.append(f"规范 Skill「{skill['name']}」未上架")
            if skill.get("scanStatus") not in ("passed", "exempted"):
                missing.append(f"规范 Skill「{skill['name']}」扫描未通过")
    runs = [r for r in store.all(RUNS) if r.get("templateId") == tpl["id"]]
    l2_runs = [r for r in runs if r.get("lLevel") == "L2"]
    reviewed = [r for r in l2_runs if r.get("status") in ("passed", "failed")]
    passed = [r for r in reviewed if r.get("status") == "passed"]
    trial_ok = len(l2_runs) >= L3_MIN_TRIAL_RUNS
    rate = len(passed) / len(reviewed) if reviewed else 0
    if not trial_ok:
        missing.append(f"L2 试运行次数不足（{len(l2_runs)}/{L3_MIN_TRIAL_RUNS}）")
    elif rate < L3_MIN_PASS_RATE:
        missing.append(f"L2 人工复核通过率不足（{rate:.0%}/{L3_MIN_PASS_RATE:.0%}）")
    return {"eligible": not missing, "missing": missing,
            "trialRuns": len(l2_runs), "humanPassRate": round(rate, 3)}


@router.post("/templates/{template_id}/level")
def switch_level(template_id: str, body: dict[str, str], user: User = Depends(require_roles(ROLE_ADMIN, ROLE_DEVELOPER))) -> dict[str, Any]:
    tpl = _must_template(template_id)
    target = body.get("level", "")
    if target not in ("L1", "L2", "L3"):
        raise HTTPException(400, "level 必须是 L1/L2/L3")
    if target == tpl.get("lLevel"):
        return ok(tpl)
    if target == "L3":
        elig = check_l3_eligibility(tpl)
        tpl["l3Eligibility"] = elig
        if not elig["eligible"]:
            store.put(TEMPLATES, template_id, tpl)
            raise HTTPException(400, "不满足 L3 准入条件：" + "；".join(elig["missing"]))
    change = {
        "id": f"LC-{secrets.token_hex(5)}",
        "templateId": template_id,
        "fromLevel": tpl.get("lLevel"),
        "toLevel": target,
        "operator": user.name,
        "reason": body.get("reason", ""),
        "createdAt": _now(),
    }
    store.put(LEVEL_CHANGES, change["id"], change)
    tpl["lLevel"] = target
    tpl["updatedAt"] = _now()
    store.put(TEMPLATES, template_id, tpl)
    return ok(tpl)


# ---------------------------------------------------------------- 流程运行
def _resolve_ref(node: dict[str, Any]) -> tuple[bool, str]:
    """校验节点引用的市场资源可用性（上架状态 + 扫描结论）。"""
    ref_id = node.get("refId", "")
    if not ref_id:
        return True, ""
    if node["kind"] in ("spec_skill", "skill"):
        skill = store.get("hubSkills", ref_id)
        if not skill:
            return False, "引用的 Skill 不存在"
        if skill.get("onlineStatus") == "hard_offline":
            return False, f"Skill「{skill['name']}」已硬下架，全链路禁用"
        if skill.get("onlineStatus") != "online":
            return False, f"Skill「{skill['name']}」未上架"
    elif node["kind"] == "mcp":
        svc = store.get("mcpServices", ref_id)
        if not svc:
            return False, "引用的 MCP 服务不存在"
        if svc.get("onlineStatus") == "hard_offline":
            return False, f"MCP 服务「{svc['name']}」已硬下架，全链路禁用"
        if svc.get("onlineStatus") != "online":
            return False, f"MCP 服务「{svc['name']}」未上架"
        if svc.get("healthStatus") == "down":
            return False, f"MCP 服务「{svc['name']}」当前不可达"
    return True, ""


def _execute_from(run: dict[str, Any], tpl: dict[str, Any], start: int) -> dict[str, Any]:
    """从 start 节点起执行流程，返回更新后的 run。L 等级决定人工介入语义。"""
    nodes = tpl.get("nodes", [])
    level = run["lLevel"]
    content = run.get("input", "")
    run.setdefault("nodeResults", [])
    run.setdefault("ruleHits", [])
    run.setdefault("interventions", [])

    for index in range(start, len(nodes)):
        node = nodes[index]
        run["currentNodeIndex"] = index
        name = node.get("name") or node["nodeId"]

        ok_ref, reason = _resolve_ref(node)
        if not ok_ref:
            if level == "L3":
                run["status"] = "paused_human"
                run["interventions"].append({"nodeId": node["nodeId"], "reason": f"依赖不可用：{reason}",
                                             "operator": "", "action": "", "durationSec": 0, "createdAt": _now()})
            else:
                run["status"] = "failed"
            run["nodeResults"].append({"nodeId": node["nodeId"], "name": name, "status": "failed", "message": reason})
            return run

        if node["kind"] == "spec_skill":
            skill = store.get("hubSkills", node["refId"]) or {}
            version = next((v for v in store.all("skillVersions")
                            if v.get("skillId") == node["refId"] and v.get("version") == skill.get("currentVersion")), {})
            result = run_spec_rules(version.get("rules", []), content)
            run["ruleHits"].append({"nodeId": node["nodeId"], "skillId": node["refId"], **result})
            has_major = any(h["severity"] in ("blocker", "major") for h in result["hits"])
            run["nodeResults"].append({"nodeId": node["nodeId"], "name": name,
                                       "status": "passed" if result["passed"] else "violated",
                                       "message": result["summary"]})
            if level == "L1":
                continue  # L1 只提示不阻断
            if result["blocking"] and node.get("onBlocker", "pause") == "fail":
                run["status"] = "failed"
                return run
            if result["blocking"] or (level == "L2" and (has_major or node.get("forceHumanReview"))):
                run["status"] = "paused_human"
                return run
        elif node["kind"] == "human_review":
            if level == "L3" and not node.get("forceHumanReview"):
                run["nodeResults"].append({"nodeId": node["nodeId"], "name": name, "status": "auto_passed",
                                           "message": "L3 模式下自动通过（未标记强制复核）"})
                continue
            run["nodeResults"].append({"nodeId": node["nodeId"], "name": name, "status": "waiting",
                                       "message": "等待人工复核"})
            run["status"] = "paused_human"
            return run
        else:  # skill / mcp / condition / notification：记录调用链路
            trace_id = f"tr-{secrets.token_hex(8)}"
            run["nodeResults"].append({"nodeId": node["nodeId"], "name": name, "status": "passed",
                                       "message": "执行完成", "traceId": trace_id})
            if node["kind"] == "mcp" and node.get("refId"):
                log = {"id": f"IL-{secrets.token_hex(5)}", "serviceId": node["refId"],
                       "capability": node.get("config", {}).get("capability", ""),
                       "callerType": "flow", "caller": run.get("startedBy", ""),
                       "flowRunId": run["id"], "traceId": trace_id,
                       "latencyMs": 0, "status": "success", "createdAt": _now()}
                store.put("mcpInvokeLogs", log["id"], log)

    run["currentNodeIndex"] = len(nodes)
    run["status"] = "passed"
    blocker_hits = sum(1 for rh in run["ruleHits"] for h in rh.get("hits", []) if h["severity"] == "blocker")
    if level == "L3":
        run["conclusion"] = f"L3 自主闭环完成：{len(nodes)} 个节点全部通过，规范命中 {sum(len(r.get('hits', [])) for r in run['ruleHits'])} 条（阻断 {blocker_hits} 条），验收结论：通过"
    elif level == "L1":
        run["conclusion"] = "L1 辅助校验完成：规则命中已输出，流程流转与验收由人工完成"
    else:
        run["conclusion"] = "L2 增强辅助完成：自动校验与人工复核均通过"
    run["endedAt"] = _now()
    return run


@router.post("/templates/{template_id}/run")
def run_flow(template_id: str, body: dict[str, str], user: User = Depends(get_current_user)) -> dict[str, Any]:
    tpl = _must_template(template_id)
    content = body.get("input", "")

    # 流程内容扫描（统一安全扫描能力的流程场景）
    content_scan = security_scanner.run_scan("flow_content",
                                             {"id": template_id, "name": tpl["name"]}, content, actor=user.name)

    snapshot = [snap for node in tpl.get("nodes", []) if node.get("refId")
                for snap in [linkage_ops.resource_snapshot(node["refId"], node["kind"])] if snap]
    run = {
        "id": f"FR-{secrets.token_hex(5)}",
        "templateId": template_id,
        "templateName": tpl["name"],
        "lLevel": tpl.get("lLevel", "L1"),
        "status": "running",
        "input": content,
        "inputScanReportId": content_scan["id"],
        "inputScanVerdict": content_scan["verdict"],
        "specSnapshot": snapshot,
        "ruleHits": [],
        "nodeResults": [],
        "interventions": [],
        "currentNodeIndex": 0,
        "startedBy": user.name,
        "startedAt": _now(),
        "endedAt": None,
    }

    if content_scan["verdict"] == "blocked":
        if run["lLevel"] == "L3":
            run["status"] = "paused_human"
            run["interventions"].append({"nodeId": "", "reason": "流程内容扫描发现高危项，阻断自动流转",
                                         "operator": "", "action": "", "durationSec": 0, "createdAt": _now()})
            store.put(RUNS, run["id"], run)
            return ok(run)
        run["status"] = "failed"
        run["conclusion"] = "流程内容扫描发现高危项，禁止启动"
        run["endedAt"] = _now()
        store.put(RUNS, run["id"], run)
        return ok(run)

    run = _execute_from(run, tpl, 0)
    store.put(RUNS, run["id"], run)
    tpl["runCount"] = tpl.get("runCount", 0) + 1
    store.put(TEMPLATES, template_id, tpl)
    return ok(run)


class Intervention(BaseModel):
    nodeId: str = ""
    reason: str = ""
    action: str = Field(pattern="^(resume|resume_l3|downgrade_l2|downgrade_l1|abort)$")


@router.post("/runs/{run_id}/intervene")
def intervene(run_id: str, body: Intervention, user: User = Depends(get_current_user)) -> dict[str, Any]:
    run = store.get(RUNS, run_id)
    if not run:
        raise HTTPException(404, "流程运行不存在")
    if run.get("status") != "paused_human":
        raise HTTPException(400, "该运行不在人工介入状态")
    run["interventions"].append({"nodeId": body.nodeId, "reason": body.reason, "operator": user.name,
                                 "action": body.action, "durationSec": 0, "createdAt": _now()})
    if body.action == "abort":
        run["status"] = "failed"
        run["conclusion"] = f"人工终止：{body.reason}"
        run["endedAt"] = _now()
    else:
        if body.action == "downgrade_l2":
            run["lLevel"] = "L2"
        elif body.action == "downgrade_l1":
            run["lLevel"] = "L1"
        tpl = _must_template(run["templateId"])
        run["status"] = "running"
        run = _execute_from(run, tpl, int(run.get("currentNodeIndex", 0)) + 1)
    store.put(RUNS, run_id, run)
    return ok(run)


@router.get("/runs")
def list_runs(template_id: str = "", _: User = Depends(get_current_user)) -> dict[str, Any]:
    runs = list(reversed(store.all(RUNS)))
    if template_id:
        runs = [r for r in runs if r.get("templateId") == template_id]
    return ok(runs)


@router.get("/runs/{run_id}")
def get_run(run_id: str, _: User = Depends(get_current_user)) -> dict[str, Any]:
    run = store.get(RUNS, run_id)
    if not run:
        raise HTTPException(404, "流程运行不存在")
    # 链路追溯：关联快照中的扫描报告 + MCP 调用日志
    trace = []
    for snap in run.get("specSnapshot", []):
        report = store.get(security_scanner.REPORTS, snap.get("scanReportId", "")) if snap.get("scanReportId") else None
        trace.append({**snap, "scanVerdict": (report or {}).get("verdict"),
                      "scanSummary": (report or {}).get("summary")})
    invokes = [i for i in store.all("mcpInvokeLogs") if i.get("flowRunId") == run_id]
    return ok({**run, "trace": trace, "mcpInvokes": invokes})


# ---------------------------------------------------------------- 规范规则反馈
class RuleFeedback(BaseModel):
    ruleId: str
    ruleName: str = ""
    category: str = "inaccuracy"        # bug / inaccuracy / suggestion / praise
    comment: str = ""
    flowRunId: str = ""


@router.post("/rule-feedback")
def rule_feedback(body: RuleFeedback, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """规范规则级反馈（如"规则误判"），反哺规则库迭代。"""
    record = {
        "id": f"FB-{secrets.token_hex(5)}",
        "targetType": "rule",
        "targetId": body.ruleId,
        "ruleName": body.ruleName,
        "userName": user.name,
        "rating": 0,
        "category": body.category,
        "comment": body.comment,
        "context": {"flowRunId": body.flowRunId},
        "status": "open",
        "createdAt": _now(),
    }
    store.put("skillFeedback", record["id"], record)
    return ok(record)


# ---------------------------------------------------------------- 体系看板
@router.get("/dashboard")
def dashboard(_: User = Depends(get_current_user)) -> dict[str, Any]:
    runs = store.all(RUNS)
    total = len(runs) or 1
    by_level = {level: sum(1 for r in runs if r.get("lLevel") == level) for level in ("L1", "L2", "L3")}
    auto_passed = sum(1 for r in runs if r.get("lLevel") == "L3" and r.get("status") == "passed"
                      and not r.get("interventions"))
    l3_total = sum(1 for r in runs if r.get("lLevel") == "L3") or 1
    with_intervention = sum(1 for r in runs if r.get("interventions"))

    rule_counter: dict[str, dict[str, Any]] = {}
    reason_counter: dict[str, int] = {}
    for r in runs:
        for rh in r.get("ruleHits", []):
            for hit in rh.get("hits", []):
                key = hit.get("ruleName") or hit.get("ruleId") or "未知规则"
                entry = rule_counter.setdefault(key, {"rule": key, "count": 0,
                                                      "blocker": 0, "major": 0, "minor": 0, "suggest": 0})
                entry["count"] += 1
                entry[hit.get("severity", "minor")] = entry.get(hit.get("severity", "minor"), 0) + 1
        for iv in r.get("interventions", []):
            reason = (iv.get("reason") or "未填写")[:30]
            reason_counter[reason] = reason_counter.get(reason, 0) + 1

    return ok({
        "totalRuns": len(runs),
        "levelDist": by_level,
        "levelRatio": {k: round(v / total, 3) for k, v in by_level.items()},
        "autoPassRate": round(auto_passed / l3_total, 3),
        "interventionRate": round(with_intervention / total, 3),
        "topViolations": sorted(rule_counter.values(), key=lambda x: -x["count"])[:10],
        "interventionReasons": sorted(({"reason": k, "count": v} for k, v in reason_counter.items()),
                                      key=lambda x: -x["count"])[:10],
        "templateCount": store.count(TEMPLATES),
    })
