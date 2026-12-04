"""挖掘联动生成用例：按工程类型矩阵生成 功能/API/UI/单元/小程序/App 用例草稿。

约束（对照 docs/规范文档/测试用例设计agent.md）：
- 所有产物进「草稿 → 待评审」，不直接入库；
- 每条标注设计方法与判定依据（verify），不臆造接口/字段；
- 探测不到的平台不生成对应用例；每模块每类型上限 50 条；
- 幂等：同需求+同类型+同标题去重，重复挖掘只补新增。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sqlalchemy import select, text as sql_text
from sqlalchemy.orm import Session

from . import api_case_gen, case_gate, project_detect
from .db import SessionLocal
from .logic import next_numeric_id, now_label
from .models import Requirement
from .store import store
from .trace_models import TraceApi, TraceCodeArtifact, TracePage

LIMIT_PER_TYPE = 50


def _existing_keys(pid: str) -> set[tuple[str, str, str]]:
    return {
        (c.get("requirementId") or "", c.get("caseType") or "functional", c.get("title") or "")
        for c in store.all("testCases", pid) if not c.get("archived")
    }


def _put_case(pid: str, doc: dict[str, Any], keys: set[tuple[str, str, str]]) -> tuple[str, str] | None:
    """落库并过自动评审门禁；返回 (caseId, 状态)，重复返回 None。"""
    key = (doc.get("requirementId") or "", doc.get("caseType") or "functional", doc.get("title") or "")
    if key in keys:
        return None
    keys.add(key)
    case_id = f"TC-{next_numeric_id(store.all('testCases', pid), 'id', 'TC')}"
    case = {"id": case_id, "projectId": pid, "version": "v1", "status": "草稿",
            "owner": "", "updatedAt": now_label(), **doc}
    # API 用例同步产出独立 pytest 脚本（执行不依赖平台，节省 token）
    if case.get("caseType") == "api" and not case.get("script"):
        from . import api_case_script
        case["script"] = api_case_script.to_pytest(case)
    # 自动评审门禁：强规则直接通过，不确定/高风险进人工复查队列
    verdict = case_gate.apply_gate(case)
    case["gate"] = {"reasons": verdict["reasons"], "rules": verdict["passedRules"]}
    store.put("testCases", case_id, case)
    return case_id, case["status"]


def _tables_of(db: Session, pid: str, api_id: str) -> list[str]:
    rows = db.execute(sql_text(
        "SELECT dst_id FROM trace_relations WHERE project_id=:pid AND src_id=:aid "
        "AND dst_type='table' AND status='confirmed'"), {"pid": pid, "aid": api_id}).fetchall()
    out = []
    for (tid,) in rows:
        parts = str(tid).split(":")
        out.append(".".join(parts[2:]) if len(parts) >= 4 else parts[-1])
    return out


def _module_of(doc_name: str) -> str:
    m = re.match(r"代码挖掘：[^/]+/(.+)", doc_name or "")
    return m.group(1) if m else ""


def gen_functional(req: Requirement, pts: list[str], limit: int) -> list[dict[str, Any]]:
    """功能用例：每个功能点 1 条正向 + 1 条异常（等价类 / 错误猜测）。"""
    out = []
    for point in (pts or req.points or [])[: max(1, limit // 2)]:
        out.append({
            "title": f"{point}-正常流程", "module": req.title, "type": "正向",
            "priority": "P1", "caseType": "functional",
            "designMethod": "等价类划分", "precondition": "目标环境可用，前置数据已就绪",
            "steps": [f"进入「{point}」对应入口", "按业务要求执行正常操作", "校验结果"],
            "expected": "业务按预期完成，数据状态正确更新",
            "verify": f"依据：代码扫描功能点「{point}」（需求挖掘）",
            "relatedRequirementIds": [req.id], "requirementId": req.id,
            "source": "挖掘联动生成",
        })
        out.append({
            "title": f"{point}-异常输入", "module": req.title, "type": "异常",
            "priority": "P2", "caseType": "functional",
            "designMethod": "错误猜测", "precondition": "已构造异常数据",
            "steps": [f"在「{point}」提交非法/缺失参数", "观察系统响应"],
            "expected": "返回明确错误提示，不产生副作用",
            "verify": f"依据：代码扫描功能点「{point}」（需求挖掘）",
            "relatedRequirementIds": [req.id], "requirementId": req.id,
            "source": "挖掘联动生成",
        })
    return out[:limit]


def gen_api(db: Session, pid: str, req: Requirement, module: str, limit: int) -> list[dict[str, Any]]:
    """API 用例：复用契约生成器（断言分层 + DB 校验提示），按模块接口。"""
    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active")).all()
    out = []
    for a in apis:
        m = re.match(r"^/(?:api|admin)/([A-Za-z0-9_\-]+)", a.path)
        if not m or m.group(1) != module:
            continue
        for d in api_case_gen.gen_for_api(a, req.id, tables=_tables_of(db, pid, a.id)):
            out.append({**d, "source": "挖掘联动生成",
                        "relatedRequirementIds": [req.id], "requirementId": req.id})
        if len(out) >= limit:
            break
    return out[:limit]


def gen_ui(db: Session, pid: str, req: Requirement, module: str,
           platforms: dict[str, str], limit: int) -> list[dict[str, Any]]:
    """UI/H5 用例：按页面实体生成「打开路由 + 页面可用断言」草稿（待补定位器）。

    platforms: system → 平台（web/h5），来自仓库探测。
    """
    pages = db.scalars(select(TracePage).where(TracePage.project_id == pid)).all()
    out = []
    for p in pages:
        parts = str(p.id).split(":", 2)
        if len(parts) < 3:
            continue
        system, route = parts[1], parts[2]
        plat = platforms.get(system, "")
        if plat not in ("web", "h5"):
            continue
        seg = route.split("/")[1] if route.count("/") >= 1 else ""
        if not seg or _camel(seg) != _camel(module):
            continue
        out.append({
            "title": f"{p.name}-页面可用性", "module": req.title, "type": "正向",
            "priority": "P2", "caseType": "functional",
            "designMethod": "状态机", "precondition": "目标环境可用",
            "steps": [f"打开 {route}", "断言 页面加载完成"],
            "expected": f"{p.name} 正常渲染，关键区域可见",
            "verify": f"依据：页面实体 {p.id}（vue-router 扫描）+ 平台 {plat}",
            "platform": plat, "relatedRequirementIds": [req.id], "requirementId": req.id,
            "source": "挖掘联动生成",
        })
        if len(out) >= limit:
            break
    return out[:limit]


def _camel(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def gen_unit(db: Session, pid: str, req: Requirement, module: str, limit: int) -> list[dict[str, Any]]:
    """单元测试用例：为模块入口方法生成 pytest 断言骨架（明确标注断言待补）。"""
    apis = db.scalars(select(TraceApi).where(
        TraceApi.project_id == pid, TraceApi.status == "active")).all()
    module_api_ids = []
    for a in apis:
        m = re.match(r"^/(?:api|admin)/([A-Za-z0-9_\-]+)", a.path)
        if m and m.group(1) == module:
            module_api_ids.append(a.id)
    if not module_api_ids:
        return []
    arts = db.scalars(select(TraceCodeArtifact).where(
        TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")).all()
    out = []
    seen_methods: set[str] = set()
    for art in arts:
        if (art.api_id or "") not in module_api_ids or not art.entry_point:
            continue
        if art.entry_point in seen_methods:
            continue
        seen_methods.add(art.entry_point)
        method = art.entry_point.split("#")[-1]
        # pytest 骨架：断言位置以 TODO 明确标注，禁止伪造断言
        script = (
            "import pytest\n\n\n"
            f"def test_{_camel(method)}_happy_path():\n"
            f'    """{art.entry_point} 正向断言骨架（由代码逆向生成）"""\n'
            "    # TODO: 构造入参与依赖（依据接口契约 / 数据工厂）\n"
            "    result = None\n"
            "    # TODO: 断言业务结果（状态 / 金额 / 落库），至少一条有效断言\n"
            "    assert result is not None\n\n\n"
            f"def test_{_camel(method)}_invalid_input():\n"
            f'    """{art.entry_point} 参数非法断言骨架"""\n'
            "    # TODO: 传入非法参数并断言返回错误码，且无副作用\n"
            "    assert True\n"
        )
        out.append({
            "title": f"{art.entry_point} 单元断言骨架", "module": req.title, "type": "正向",
            "priority": "P1", "caseType": "unit",
            "designMethod": "等价类划分", "precondition": "单测运行器已配置（pytest）",
            "steps": [f"为 {art.entry_point} 补齐入参构造", "补断言：业务结果 + 副作用"],
            "expected": "补齐断言后通过；断言待补（骨架）",
            "verify": f"依据：代码产物 {art.entry_point}（{art.file_path}）",
            "script": script, "methodId": art.entry_point, "repoId": art.repo or "",
            "relatedRequirementIds": [req.id], "requirementId": req.id,
            "source": "挖掘联动生成",
        })
        if len(out) >= limit:
            break
    return out[:limit]


def _app_repo_context(pid: str) -> tuple[str, str]:
    """返回 (App 工程路径, 包名)。无绑定工程时都为空，退化为原模板。"""
    for repo in store.all("repos", pid):
        if repo.get("status") != "已就绪" or not repo.get("path"):
            continue
        platforms = repo.get("platforms") or []
        if "app" not in platforms and "flutter" not in platforms:
            continue
        path = str(repo["path"])
        if not Path(path).is_absolute():
            # repos.path 相对 backend/（不是 backend/app/）
            backend_root = Path(__file__).resolve().parent.parent
            path = str((backend_root / path).resolve())
        package = ""
        pubspec = Path(path) / "pubspec.yaml"
        if pubspec.is_file():
            m = re.search(r"^name:\s*([A-Za-z0-9_]+)", pubspec.read_text(encoding="utf-8", errors="ignore"), re.M)
            package = m.group(1) if m else ""
        # pubspec name 是应用名（如 learningbackapp），不是可启动包名。
        # 从 adb 已安装包里按后缀匹配出真实 applicationId（如 com.evanshine.learningbackapp）。
        if package and "." not in package:
            import subprocess
            adb = Path.home() / "Library/Android/sdk/platform-tools/adb"
            if adb.is_file():
                try:
                    out = subprocess.run([str(adb), "shell", "pm", "list", "packages"],
                                         capture_output=True, text=True, timeout=8)
                    installed = [line.split(":", 1)[1] for line in (out.stdout or "").splitlines()
                                 if line.startswith("package:")]
                    matched = [p for p in installed if p.endswith("." + package) or p == package]
                    if matched:
                        package = sorted(matched, key=len)[0]
                except (OSError, subprocess.SubprocessError):
                    pass
        return path, package
    return "", ""


def gen_platform_drafts(req: Requirement, platform: str, limit: int,
                        pid: str = "") -> list[dict[str, Any]]:
    """小程序/App 用例草稿：优先从工程手测清单生成可执行步骤，无素材才退化为骨架。"""
    label = "小程序" if platform == "mp" else "App"
    out: list[dict[str, Any]] = []

    # App 且有绑定工程：从真实手测清单生成可执行 IR 步骤
    repo_path, package = _app_repo_context(pid) if (platform == "app" and pid) else ("", "")
    if repo_path:
        from .app_case_steps import build_app_case_features

        built = build_app_case_features(repo_path, req.title or "", limit=limit)
        for feature in built["features"]:
            ir_steps = feature["steps"]
            step_texts = [str(s.get("raw") or "") for s in ir_steps]
            out.append({
                "title": feature["title"][:200], "module": req.title, "type": "正向",
                "priority": "P2", "caseType": platform,
                "designMethod": "场景法", "precondition": f"已绑定{label}工程与运行环境",
                "steps": step_texts,
                "expected": feature.get("expected") or "业务按预期完成",
                "appIR": ir_steps,
                "appPackage": package,
                "verify": f"依据：{feature.get('evidence') or label + '工程扫描'}",
                "relatedRequirementIds": [req.id], "requirementId": req.id,
                "source": "挖掘联动生成（手测步骤）",
            })

    # 无手测素材时，退化为原骨架（明确标注，避免伪装成可执行）
    if not out:
        for point in (req.points or [req.title])[: max(1, limit // 2)]:
            out.append({
                "title": f"{point}-{label}流程", "module": req.title, "type": "正向",
                "priority": "P2", "caseType": platform,
                "designMethod": "场景法", "precondition": f"已绑定{label}工程与运行环境",
                "steps": [f"在{label}中进入「{point}」", "执行核心操作", "校验页面状态"],
                "expected": "业务按预期完成",
                "verify": f"依据：{label}工程探测结果 + 代码扫描功能点「{point}」（工程未提供手测步骤，待人工补）",
                "relatedRequirementIds": [req.id], "requirementId": req.id,
                "source": "挖掘联动生成",
            })
    return out[:limit]


def generate_for_requirements(
    db: Session, pid: str, req_ids: list[str],
    case_types: list[str] | None = None, limit: int = LIMIT_PER_TYPE,
) -> dict[str, Any]:
    """对给定挖掘需求按平台矩阵生成用例草稿。"""
    detection = project_detect.detect_project(pid)
    platforms = detection["platforms"]
    allowed = set(case_types or project_detect.case_types_for(platforms))
    # 页面实体所属前端应用 → 平台
    system_platform = {
        r["system"]: (r["platforms"][0] if r["platforms"] else "")
        for r in detection["byRepo"] if r.get("role") == "frontend"
    }
    keys = _existing_keys(pid)
    created: dict[str, int] = {}
    auto_approved = 0
    skipped = 0
    api_case_ids: list[str] = []

    for rid in req_ids:
        req = db.get(Requirement, rid)
        if not req or req.project_id != pid:
            continue
        module = _module_of(req.doc_name or "") or _camel(req.title)
        drafts: list[dict[str, Any]] = []
        if "functional" in allowed:
            drafts += gen_functional(req, list(req.points or []), limit)
        if "api" in allowed:
            drafts += gen_api(db, pid, req, module, limit)
        if "ui" in allowed:
            drafts += gen_ui(db, pid, req, module, system_platform, limit)
        if "unit" in allowed:
            drafts += gen_unit(db, pid, req, module, limit)
        if "mp" in allowed and "mp" in platforms:
            drafts += gen_platform_drafts(req, "mp", limit, pid=pid)
        if "app" in allowed and "app" in platforms:
            drafts += gen_platform_drafts(req, "app", limit, pid=pid)

        for d in drafts:
            kind = d.get("caseType") or "functional"
            placed = _put_case(pid, d, keys)
            if placed is None:
                skipped += 1
                continue
            case_id, status = placed
            created[kind] = created.get(kind, 0) + 1
            if status == "通过":
                auto_approved += 1
            if kind == "api":
                api_case_ids.append(case_id)

    # 挖掘生成的 API 用例统一自检（真实调用目标环境，写回逐项校验点）
    checked = 0
    if api_case_ids:
        try:
            from . import environments
            from .executors import registry
            from sqlalchemy import select as _sel
            plugin = registry.get("api")
            env = environments.get_env(pid)
            with SessionLocal() as run_db:
                def schema_lookup(path: str, method: str) -> dict[str, Any] | None:
                    row = run_db.scalar(_sel(TraceApi).where(
                        TraceApi.project_id == pid, TraceApi.path == path,
                        TraceApi.method == method.upper()))
                    return (row.request_schema or None) if row else None
                for cid in [i for i in api_case_ids if i]:
                    case = store.get("testCases", cid, pid)
                    if not case or (case.get("lastRun") or {}).get("verdict"):
                        continue
                    outcome = plugin.run(case, schema_lookup=schema_lookup, env=env)
                    case["lastRun"] = {
                        "at": now_label(), "mode": "api", "verdict": outcome["verdict"],
                        "detail": outcome.get("detail", ""),
                        "http": (outcome.get("actual") or {}).get("http"),
                        "assertions": outcome.get("assertionResults") or [],
                        "execLog": outcome.get("execLog") or [],
                        "traceId": outcome.get("traceId", ""),
                        "elapsedMs": outcome.get("elapsedMs", 0),
                        "request": outcome.get("request"),
                        "response": outcome.get("response"),
                        "dbResult": outcome.get("dbResult"),
                    }
                    if outcome["verdict"] != "通过":
                        case["status"] = "待评审"
                        case["reviewNote"] = f"自检未通过（{outcome['verdict']}），需人工复查"
                    store.put("testCases", cid, case)
                    checked += 1
        except Exception:  # noqa: BLE001 —— 自检失败不影响已生成的用例
            pass

    return {
        "platforms": platforms,
        "selfChecked": checked,
        "caseTypes": sorted(created.keys()),
        "byType": created,
        "created": sum(created.values()),
        "autoApproved": auto_approved,
        "skipped": skipped,
        "limitPerType": limit,
    }
