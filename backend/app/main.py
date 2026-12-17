from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .audit import audit_middleware
from .config import settings
from .llm_config import current_user_id
from .request_metrics import RequestMetricsMiddleware
from .response import ok
from . import agent_registry, external_market, orchestrator, pipeline, scheduler, task_runner
from .routers import admin, agent_eval, agent_tools, ai, api_versions, app_generate, app_nodes, app_runner, approvals, auth, usage as usage_router, callgraph, case_links, codeviews, core, coverage, data_factory, data_tools, defects, flow_specs, impact, integrations, market_registry, mcp, mcp_connect, mcp_market, one_liner, influx as influx_router, perf_nodes, performance, pipeline as pipeline_router, prd, projects, quality, repos, request_metrics as request_metrics_router, security, security_center, skill_hub, skills, tasks, test_plans, test_runs, testing, topology, trace, requirement_recovery, webui_auth
from .seed import seed_all
from .routers import runtime as quality_runtime, automation
from .runtime import service as runtime_service
from . import knowledge_jobs
from .skills import registry as skill_registry

logger = logging.getLogger("ai-test-platform")


@asynccontextmanager
async def lifespan(_: FastAPI):
    seed_all()
    skill_registry.reload()
    logger.info("平台 Skill 注册表已加载：%d 个（核心=%s）", len(skill_registry.skills),
                skill_registry.health()["ready"])
    runtime_service.initialize()
    try:
        added = external_market.seed_market_builtin()
        market_registry.ensure_defaults()
        if added:
            logger.info("市场内置资源已初始化：新增 %d 个 Skill / MCP", added)
    except Exception as exc:  # noqa: BLE001
        logger.warning("市场内置资源初始化失败（不影响服务启动）：%s", exc)
    try:
        registry_added = agent_registry.ensure_builtin_registry()
        if registry_added:
            logger.info("Agent/Skill 注册表已初始化：新增 %d 个内置资源", registry_added)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Agent/Skill 注册表初始化失败（不影响服务启动）：%s", exc)
    interrupted = task_runner.mark_interrupted()
    if interrupted:
        logger.warning("服务重启，%d 个进行中任务已标记为中断", interrupted)
    # App 执行侧清扫：重启后残留的「排队中/执行中」运行记录标失败、设备占用释放、节点命令超时
    try:
        from . import app_executor
        app_runs_interrupted = app_executor.reconcile_on_startup()
        if app_runs_interrupted:
            logger.warning("服务重启，%d 条 App 执行记录已标记为中断并释放设备", app_runs_interrupted)
        app_executor.start_watchdog()
    except Exception as exc:  # noqa: BLE001
        logger.warning("App 执行清扫失败（不影响服务启动）：%s", exc)
    from .perf import runner as perf_runner

    perf_interrupted = perf_runner.mark_interrupted()
    if perf_interrupted:
        logger.warning("服务重启，%d 个进行中压测已标记为中断", perf_interrupted)
    try:
        from . import coverage_runtime
        orphaned = coverage_runtime.cleanup_orphans()
        if any(orphaned.get(key) for key in ("containers", "networks", "volumes")):
            logger.warning("清理遗留覆盖率隔离资源：%s", orphaned)
        elif orphaned.get("errors"):
            logger.warning("清理遗留覆盖率隔离资源时出现问题：%s", orphaned["errors"][:3])
    except Exception as exc:  # noqa: BLE001 —— 清理失败不应阻断服务启动
        logger.warning("覆盖率隔离资源清理失败（不影响启动）：%s", exc)
    scheduler.start()  # 套件 cron 定时调度（地基一 W4）
    yield


app = FastAPI(title="AI 测试开发平台 API", version="1.0.0", lifespan=lifespan)

# 请求性能采集放最外层：它要覆盖包括鉴权失败在内的所有 /api 请求耗时。
# 用 add_middleware 而不是 @app.middleware("http")，保证在 audit 之前进入。
app.add_middleware(RequestMetricsMiddleware)
app.middleware("http")(audit_middleware)


@app.middleware("http")
async def api_key_readonly_middleware(request: Request, call_next):
    """API Key 全局只读约束：携带 X-Api-Key 的非 GET 请求一律 403（先于各路由的 JWT 校验）。"""
    if request.headers.get("x-api-key") and request.method != "GET":
        from fastapi.responses import JSONResponse

        return JSONResponse({"code": 403, "message": "API Key 仅支持只读访问", "data": None}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def llm_user_middleware(request: Request, call_next):
    """从 Authorization 头解析当前用户，注入 LLM 配置上下文。

    这样 LLM 调用（需求拆分/用例生成/质量评估等）无需在调用点逐个传 user，
    直接在 llm.py 里按当前用户解析其独立配置。
    """
    import jwt as _jwt

    user_id: str | None = None
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        try:
            payload = _jwt.decode(
                auth_header[7:], settings.app_secret, algorithms=["HS256"]
            )
            if payload.get("type") == "access":
                user_id = payload.get("sub")
        except Exception:  # noqa: BLE001 - 解析失败按匿名处理
            user_id = None
    token = current_user_id.set(user_id)
    # 用量记账需要知道请求属于哪个项目（批次 7）
    from .llm_config import current_project_id

    project_token = current_project_id.set(request.headers.get("x-project-id") or None)
    try:
        return await call_next(request)
    finally:
        current_user_id.reset(token)
        current_project_id.reset(project_token)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


for router in (
    auth.router,
    core.router,
    defects.router,
    impact.router,
    callgraph.router,
    case_links.router,
    security.router,
    test_runs.router,
    codeviews.router,
    repos.router,
    agent_tools.router,
    data_factory.router,
    data_tools.router,
    projects.router,
    testing.router,
    coverage.router,
    api_versions.router,
    app_generate.router,
    app_nodes.router,
    app_runner.router,
    one_liner.router,
    prd.router,
    ai.router,
    agent_eval.router,
    admin.router,
    mcp.router,
    mcp_connect.router,
    skills.router,
    tasks.router,
    test_plans.router,
    trace.router,
    topology.router,
    security_center.router,
    skill_hub.router,
    mcp_market.router,
    flow_specs.router,
    market_registry.router,
    agent_registry.router,
    orchestrator.router,
    pipeline_router.router,
    quality.router,
    quality.quality_gate_router,
    quality_runtime.router,
    automation.router,
    requirement_recovery.router,
    integrations.router,
    approvals.router,
    webui_auth.router,
    performance.router,
    influx_router.router,
    perf_nodes.router,
    usage_router.router,
    request_metrics_router.router,
):
    app.include_router(router, prefix="/api/v1")


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    return ok({"status": "ok"})


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.status_code, "message": str(exc.detail), "data": None},
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    location = ".".join(str(part) for part in first.get("loc", []))
    message = f"{location}: {first.get('msg', '参数不合法')}" if location else "参数不合法"
    return JSONResponse(status_code=422, content={"code": 422, "message": message, "data": None})


@app.exception_handler(Exception)
async def unhandled_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"code": 500, "message": "服务器内部错误", "data": None})
