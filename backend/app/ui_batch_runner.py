"""UI 自动化批量执行内核：CLI 与 HTTP 接口共用同一套逻辑。

为什么要抽出来：
- CLI（run_ui_batch.py）与接口（POST /ui/run-batch）如果各写一份编译/排序/执行逻辑，
  两边行为必然漂移（真实执行最怕这个）。这里保持单一实现。
- 接口侧同步执行 100+ 条会 HTTP 超时，因此接口经 task_runner 后台线程派发，前端轮询进度。
- 地基一 W3：任务状态从进程内 JOBS 迁移到 tasks 集合持久化——服务重启后任务不消失，
  进行中的批次由启动清扫如实标记为「服务重启中断」，而不是假装仍在运行。
"""
from __future__ import annotations

import re
import time
from collections import defaultdict
from typing import Any, Callable

from . import task_runner
from .store import store
from .ui_step_compiler import compile_batch, to_playwright_script
from .ui_executor import BrowserPool, run_compiled


def _pay_id(url: str) -> str:
    """从收银台 URL 提取订单主键：/pay/2124058521924726786 → 2124058521924726786"""
    m = re.search(r"/pay/(\d{10,})", url or "")
    return m.group(1) if m else ""


def _order_no_for(pay_id: str) -> str:
    """用订单主键回查真实订单号（证据链：UI 操作 → /pay/{id} → commerce.order.order_no）。"""
    if not pay_id:
        return ""
    try:
        import os
        import psycopg
        dsn = os.getenv("REAL_DB_DSN", "postgresql://shang:shang@127.0.0.1:55434/shang")
        with psycopg.connect(dsn, connect_timeout=3) as conn, conn.cursor() as cur:
            cur.execute('select order_no from commerce."order" where id = %s', (int(pay_id),))
            row = cur.fetchone()
            return row[0] if row else ""
    except Exception:  # noqa: BLE001
        return ""


def _functional_cases(project_id: str, include_archived: bool = False) -> list[dict]:
    """功能用例（默认排除已合并归档的副本）。

    去重合并后 363 条里 294 条是副本，它们带 `archived/duplicateOf` 标记。
    统计、编译、执行都必须只看在册的 69 条，否则"同一条用例跑 23 次"的虚高会回来。
    """
    return [c for c in store.all("testCases", project_id)
            if (c.get("caseType") or ("api" if c.get("relatedApi") else "functional")) == "functional"
            and (include_archived or not c.get("archived"))]


def round_robin(compiled: list[dict]) -> list[dict]:
    """按 Page Object 分桶轮转，让有限样本覆盖多种真实路径，而不是同一流程刷 N 次。"""
    buckets: dict[str, list[dict]] = defaultdict(list)
    for c in compiled:
        buckets[c["summary"]["pageObject"] or "（无 PO）"].append(c)
    order = sorted(buckets, key=lambda k: (k == "（无 PO）", k))
    out: list[dict] = []
    idx = 0
    while len(out) < len(compiled):
        for name in order:
            if idx < len(buckets[name]):
                out.append(buckets[name][idx])
        idx += 1
        if all(idx >= len(buckets[n]) for n in order):
            break
    return out


def _compile_blockers(ir_case: dict) -> list[str]:
    """把编译摘要转换成可展示、可追踪的自动化缺口。"""
    summary = ir_case["summary"]
    binding = summary.get("binding") or {}
    blockers: list[str] = []
    risk = binding.get("risk")
    if risk == "blocked_no_po":
        blockers.append("已绑定页面缺少 Page Object")
    elif risk == "blocked_ambiguous":
        blockers.append("页面绑定存在歧义，需人工确认")
    elif risk == "stale_po":
        blockers.append("已绑定的 Page Object 已失效")
    if summary.get("designChecks"):
        blockers.append(f"{summary['designChecks']} 个步骤仍需人工设计或非 UI 校验")
    if summary.get("unknown"):
        blockers.append(f"{summary['unknown']} 个步骤无法识别")
    if not summary.get("pageObject") and not summary.get("executable"):
        blockers.append("缺少可执行步骤或可复用 Page Object")
    return list(dict.fromkeys(blockers))


def _sync_case_automation(project_id: str, case: dict, ir_case: dict, updated_at: str) -> None:
    """同步自动化三轴；编译只证明脚本已生成，不伪造真实运行结果。"""
    summary = ir_case["summary"]
    blockers = _compile_blockers(ir_case)
    previous_verification = case.get("automationVerification")
    if summary["ready"]:
        implementation = "executable"
        verification = "stale" if previous_verification in ("passed", "failed") else "never_run"
    elif summary.get("uiRunnable"):
        implementation = "implemented_unverified"
        verification = "blocked"
    else:
        implementation = "skeleton"
        verification = "blocked"

    case.update({
        "automationFeasibility": "feasible" if summary.get("uiRunnable") else "needs_assessment",
        "automationImplementation": implementation,
        "automationVerification": verification,
        "automationScriptId": f"US-{ir_case['caseId']}",
        "automationBlockers": blockers,
        "automationCompileSummary": {
            "total": summary["total"],
            "executable": summary["executable"],
            "designChecks": summary.get("designChecks", 0),
            "unknown": summary["unknown"],
            "ready": summary["ready"],
            "uiRunnable": summary.get("uiRunnable", False),
            "pageObject": summary.get("pageObject", ""),
            "binding": summary.get("binding") or {},
            "compiledAt": updated_at,
        },
        "updatedAt": updated_at,
    })
    case["projectId"] = project_id
    store.put("testCases", case["id"], case)


def compile_and_store(
    project_id: str,
    cases: list[dict] | None = None,
    *,
    overwrite: bool = True,
) -> dict:
    """纯编译并同步脚本资产与测试用例状态；不会启动浏览器或访问业务系统。"""
    cases = cases if cases is not None else _functional_cases(project_id)
    result = compile_batch(cases)
    case_by_id = {c.get("id"): c for c in cases}
    existing = {s.get("caseId") for s in store.all("uiScripts", project_id) if s.get("caseId")}
    created = 0
    skipped = 0
    for ir_case in result["compiled"]:
        updated_at = time.strftime("%Y/%m/%d %H:%M:%S")
        if ir_case["caseId"] in existing and not overwrite:
            skipped += 1
        else:
            summary = ir_case["summary"]
            store.put("uiScripts", f"US-{ir_case['caseId']}", {
                "id": f"US-{ir_case['caseId']}", "projectId": project_id,
                "caseId": ir_case["caseId"], "caseTitle": ir_case["caseTitle"],
                "name": ir_case["caseTitle"][:80], "framework": "Playwright · 关键字驱动",
                "content": to_playwright_script(ir_case), "ir": ir_case,
                "compileSummary": summary,
                "status": "启用" if summary["ready"]
                          else ("部分可执行" if summary.get("uiRunnable") else "待补全"),
                "updatedAt": updated_at,
            })
            created += 1
        case = case_by_id.get(ir_case["caseId"])
        if case:
            _sync_case_automation(project_id, case, ir_case, updated_at)
    return {
        "stats": result["stats"], "compiled": result["compiled"],
        "created": created, "skipped": skipped,
        "details": [
            {"caseId": c["caseId"], "title": c["caseTitle"], **c["summary"],
             "blockers": _compile_blockers(c)}
            for c in result["compiled"]
        ],
    }


def execute_batch(
    project_id: str,
    limit: int = 20,
    max_write: int = 3,
    delay_ms: int = 300,
    case_ids: list[str] | None = None,
    progress: Callable[[dict], None] | None = None,
    duration_fn: Callable[[dict], list[dict]] | None = None,
    batch_id: str = "",
    only_confirmed: bool = False,
) -> dict:
    """编译 + 轮转选择 + 真实执行 + 落库 + 汇总。

    一次批量执行在「执行记录」里只显示为一 条批次记录（uiBatches），
    每个用例的步骤截图/视频落在批次目录下（媒体目录名 {batchId}__{caseId}）。

    only_confirmed=True 时只跑"页面已人工确认绑定"的用例：
    这是把质量指标落到执行上的开关——不确定测哪个页面的用例不跑，
    避免用无关流程刷出好看的通过率。
    """
    from . import ui_media

    batch_id = batch_id or f"UB-{int(time.time() * 1000)}"
    started_ms = int(time.time() * 1000)
    compiled_result = compile_and_store(project_id)
    compiled = compiled_result["compiled"]
    ready = [c for c in compiled if c["summary"]["ready"]]
    not_ready: list[dict] = []
    unconfirmed: list[dict] = []
    if only_confirmed:
        def _confirmed(c: dict) -> bool:
            return ((c["summary"].get("binding") or {}).get("risk") == "confirmed")
        unconfirmed = [{
            "caseId": c["caseId"], "caseTitle": c["caseTitle"],
            "pageObject": c["summary"].get("pageObject", ""),
            "reason": "绑定未人工确认（仅规则推断），本次限定只跑已确认绑定的用例",
        } for c in ready if not _confirmed(c)]
        ready = [c for c in ready if _confirmed(c)]
    if case_ids:
        wanted = set(case_ids)
        by_id = {c["caseId"]: c for c in compiled}
        ready = [c for c in ready if c["caseId"] in wanted]
        # 明确告知"勾选了但还没转成自动化脚本"的用例，而不是静默丢掉
        not_ready = [{
            "caseId": cid,
            "caseTitle": (by_id.get(cid) or {}).get("caseTitle", cid),
            "pageObject": "",
            "reason": "尚未转化为自动化脚本（缺少 Page Object / 可执行步骤）",
        } for cid in case_ids if not (by_id.get(cid) or {}).get("summary", {}).get("ready")]
    pool = (round_robin(ready) if not case_ids else ready)[:limit]

    results: list[dict] = []
    skipped: list[dict] = list(not_ready) + list(unconfirmed)
    write_used = 0
    started = time.time()
    # 后台任务独占浏览器池：Playwright sync API 与线程绑定，跨线程复用同一 browser 会崩
    browser_pool = BrowserPool(isolated=True)
    store.put("uiBatches", batch_id, {
        "id": batch_id, "projectId": project_id, "kind": "batch",
        "title": f"批量执行 · {len(pool)} 条", "status": "running",
        "startedAtMs": started_ms,
        "startedAt": time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(started_ms / 1000)),
        "total": len(pool), "executed": 0, "passed": 0, "failed": 0, "partial": 0,
        "caseIds": [c["caseId"] for c in pool], "results": [],
    })

    for i, ir_case in enumerate(pool, 1):
        is_write = bool(ir_case["summary"].get("writeFlow"))
        if is_write and write_used >= max_write:
            skipped.append({"caseId": ir_case["caseId"], "caseTitle": ir_case["caseTitle"],
                            "pageObject": ir_case["summary"]["pageObject"],
                            "reason": "写操作配额保护（避免耗尽演示库存/污染订单表）"})
            continue
        if is_write:
            write_used += 1

        report = run_compiled(ir_case, delay_ms=delay_ms, pool=browser_pool, project_id=project_id,
                              run_id=f"{batch_id}__{ir_case['caseId']}")
        # 只有写操作用例才产生新订单；用 /pay/{id} 回查订单号，避免把订单列表里看到的历史单号当成"新单"
        pay_id = _pay_id(report.get("finalUrl", "")) if is_write else ""
        order_nos = [n for n in [_order_no_for(pay_id)] if n]
        item = {
            "caseId": ir_case["caseId"], "caseTitle": ir_case["caseTitle"],
            "module": ir_case["module"], "pageObject": ir_case["summary"]["pageObject"],
            "writeFlow": is_write, "verdict": report["verdict"],
            "steps": report["steps"],
            "assertions": report.get("assertions", 0),
            "assertionsPassed": report.get("assertionsPassed", 0),
            "finalUrl": report.get("finalUrl", ""),
            "pageText": (report.get("pageText") or "")[:120],
            "orderNos": order_nos,
            "screenshot": report["screenshot"],
            "media": report.get("media") or {},
            "durationMs": report["durationMs"],
            "seconds": round(report["durationMs"] / 1000, 1),
        }
        results.append(item)
        # 进度里带上已完成的判定，批次文档定期落库（防止进程被杀导致整批丢失）；
        # 每 10 条写一次，避免 120 条时把逐条结果反复写库拖慢执行
        if i % 10 == 0 or i == 1 or i == len(pool):
            store.put("uiBatches", batch_id, {
                "id": batch_id, "projectId": project_id, "kind": "batch",
                "title": f"批量执行 · {len(pool)} 条", "status": "running",
                "startedAtMs": started_ms,
                "startedAt": time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(started_ms / 1000)),
                "total": len(pool), "executed": len(results),
                "passed": sum(1 for r in results if r["verdict"] == "通过"),
                "failed": sum(1 for r in results if r["verdict"] == "失败"),
                "partial": sum(1 for r in results if r["verdict"] == "部分可执行"),
                "caseIds": [c["caseId"] for c in pool], "results": results,
            })
        if progress:
            progress({"index": i, "total": len(pool), "caseId": item["caseId"],
                      "verdict": item["verdict"], "pageObject": item["pageObject"]})

    passed = [r for r in results if r["verdict"] == "通过"]
    failed = [r for r in results if r["verdict"] == "失败"]
    partial = [r for r in results if r["verdict"] == "部分可执行"]
    by_po: dict[str, dict] = defaultdict(lambda: {"total": 0, "passed": 0, "failed": 0, "partial": 0})
    for r in results:
        b = by_po[r["pageObject"] or "（无）"]
        b["total"] += 1
        if r["verdict"] == "通过":
            b["passed"] += 1
        elif r["verdict"] == "失败":
            b["failed"] += 1
        else:
            b["partial"] += 1

    pool_info = browser_pool.status()
    browser_pool.close()

    media_bytes = sum(int((r.get("media") or {}).get("bytes") or 0) for r in results)
    summary = {
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "batchId": batch_id,
        "kind": "batch",
        "target": "http://127.0.0.1:5174 (尚品汇 C 端真实前端)",
        "compiled": compiled_result["stats"],
        "executed": len(results), "passed": len(passed), "failed": len(failed),
        "partial": len(partial), "skippedCount": len(skipped),
        "passRate": round(len(passed) / len(results) * 100, 1) if results else 0,
        "totalSeconds": round(time.time() - started, 1),
        "pool": pool_info,
        "writeExecuted": sum(1 for r in results if r["writeFlow"]),
        "byPageObject": dict(sorted(by_po.items(), key=lambda kv: -kv[1]["total"])),
        "failures": [{"caseId": r["caseId"], "caseTitle": r["caseTitle"],
                      "pageObject": r["pageObject"],
                      "failedStep": next((s["raw"] for s in r["steps"] if s["status"] == "failed"), ""),
                      "detail": next((s["detail"] for s in r["steps"] if s["status"] == "failed"), ""),
                      "finalUrl": r["finalUrl"], "screenshot": r["screenshot"]} for r in failed],
        "skippedCases": skipped,
        "results": results,
        "mediaBytes": media_bytes,
    }

    # 批次记录落库：执行记录页只看到"一条批次"，点进去才是逐条明细
    store.put("uiBatches", batch_id, {
        "id": batch_id, "projectId": project_id, "kind": "batch", "status": "finished",
        "title": f"批量执行 · {len(results)} 条",
        "startedAtMs": started_ms, "finishedAtMs": int(time.time() * 1000),
        "startedAt": time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(started_ms / 1000)),
        "browser": "Chromium(批量)", "total": len(pool), "executed": len(results),
        "passed": len(passed), "failed": len(failed), "partial": len(partial),
        "skippedCount": len(skipped), "passRate": summary["passRate"],
        "totalSeconds": summary["totalSeconds"], "writeExecuted": summary["writeExecuted"],
        "mediaBytes": media_bytes,
        "compiled": summary["compiled"], "byPageObject": summary["byPageObject"],
        "failures": summary["failures"], "skippedCases": skipped,
        "caseIds": [c["caseId"] for c in pool], "results": results,
    })

    # 容量守卫：媒体超过 5GiB 时删最旧的执行目录，并把记录标记为"媒体已清理"
    try:
        summary["mediaPrune"] = ui_media.prune_and_mark()
    except Exception as e:  # noqa: BLE001
        summary["mediaPrune"] = {"error": str(e)[:120]}
    summary["mediaUsage"] = ui_media.stats()
    return summary


# ---------------------------------------------------------------- 后台任务（tasks 集合持久化）
def ui_batch_executor(task: dict, report) -> str:
    """task_runner 执行器：批量真实执行，进度与结构化状态实时落任务记录。"""
    pid = task["projectId"]
    p = task.get("payload") or {}

    def on_progress(ev: dict) -> None:
        total = max(1, ev["total"])
        report(
            10 + int(89 * ev["index"] / total),
            None,
            runtime={
                "index": ev["index"], "total": ev["total"],
                "current": f"{ev['caseId']} {ev['verdict']}",
            },
        )

    summary = execute_batch(
        pid,
        limit=int(p.get("limit") or 20),
        max_write=int(p.get("maxWrite") or 3),
        delay_ms=int(p.get("delayMs") or 300),
        case_ids=p.get("caseIds") or None,
        progress=on_progress,
        batch_id=task["id"],  # 批次记录与媒体目录沿用任务 ID，证据链统一
        only_confirmed=bool(p.get("onlyConfirmed")),
    )
    task["output"] = summary  # finish 落库时一并持久化，轮询接口读取

    # 执行失败自动提缺陷草稿（地基二两阶段提交：人工确认才转正，草稿不进统计；同因去重）
    from . import defect_service
    for f in summary.get("failures") or []:
        try:
            defect_service.create_draft(
                pid,
                title=f"{f.get('caseTitle') or f.get('caseId')} UI 执行失败",
                source="执行失败",
                trigger=task.get("trigger", "系统"),
                case_id=f.get("caseId", ""),
                run_id=task["id"],
                detail=f.get("detail") or f.get("failedStep") or "",
                evidence={"verdict": "失败", "screenshot": f.get("screenshot", ""),
                          "finalUrl": f.get("finalUrl", ""), "pageObject": f.get("pageObject", "")},
            )
        except Exception:  # noqa: BLE001 —— 单条草稿失败不影响批次结果
            continue

    return f"通过 {summary['passed']} / 失败 {summary['failed']} / 共 {summary['executed']} 条"


def start_job(project_id: str, limit: int, max_write: int, delay_ms: int,
              case_ids: list[str] | None = None, only_confirmed: bool = False,
              trigger: str = "系统") -> str:
    """派发批量执行任务（任务记录持久化，服务重启不丢失）。返回任务 ID。"""
    task = task_runner.dispatch(
        project_id,
        f"WebUI 批量执行 · {limit} 条",
        "WebUI",
        trigger,
        kind="ui_batch_run",
        payload={
            "limit": limit, "maxWrite": max_write, "delayMs": delay_ms,
            "caseIds": case_ids, "onlyConfirmed": only_confirmed,
        },
    )
    return task["id"]


def job_status(job_id: str, project_id: str) -> dict | None:
    """从任务记录还原轮询视图（保持原 JOBS 时代的响应结构，前端零改动）。"""
    from . import tasks as task_service

    task = task_service.get(project_id, job_id)
    if not task:
        return None
    runtime = task.get("runtime") or {}
    base = {
        "jobId": job_id,
        "projectId": project_id,
        "startedAt": task.get("startedAt", ""),
        "index": int(runtime.get("index") or 0),
        "total": int(runtime.get("total") or (task.get("payload") or {}).get("limit") or 0),
        "current": str(runtime.get("current") or ""),
        "result": None,
        "error": "",
    }
    if task.get("status") == task_service.STATUS_RUNNING:
        return {**base, "status": "running"}
    if task.get("status") == task_service.STATUS_DONE:
        return {**base, "status": "finished", "result": task.get("output"), "current": ""}
    return {**base, "status": "failed", "error": str(task.get("result") or "执行失败")}


task_runner.register("ui_batch_run", ui_batch_executor)
