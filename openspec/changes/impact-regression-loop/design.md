# Design

## Context

现状（详见 proposal.md 的 Why）：

- 变更影响分析结果由 [`ImpactResultCard`](src/pages/project/impact/ImpactResultCard.tsx) 只读渲染；`result` 是 `TraceImpact` 的组件 state，跳走即丢失。
- 回归计划执行器（`backend/app/regression_plan.py`）已有成熟的「批次 → jobId → 轮询进度」实现，按 `batchId` 取用例；其 `JOBS` 是内存字典。
- 后台任务有统一通道：`task_runner.dispatch(...)` 创建 Task 记录并进入全局任务悬浮窗，支持 `report(progress, message)`、暂停与重试。
- 分析历史可回看：`impactApi.runs(id)` 对存了全量结果的记录可还原结果区（`ImpactRun.full`）。

## Goals / Non-Goals

**Goals**

- 让「分析结论 → 执行动作」一步可达，且执行过程可见（任务悬浮窗）、结果可回看。
- 回归集作为可反复执行的资产长期留存，运行历史可与上一次对照。

**Non-Goals（设计层）**

- 不改造 `regression_plan` 现有按需求批次编排的逻辑，只在它旁边新增一个「按显式用例列表执行」的入口。
- 不引入消息队列/定时调度；重跑仍是用户触发的后台线程。

## Decisions

### D1 回归集持久化，而不是像回归计划那样现算

**选择**：新增 `RegressionSet` 与 `RegressionSetRun` 两张表（SQLAlchemy 模型进 `backend/app/models.py`），用例列表、未覆盖接口、分析上下文与每次运行的逐条结果以 JSON 列存储。

**理由**：回归计划现算是刻意的——它要反映「用例真实执行情况」，避免计划表与事实两张皮。回归集相反，它是用户显式创建的资产，语义是「我认定这次变更的回归范围就是这些用例」，必须与用例后续变动解耦，否则下次变更会让集合内容漂移。

**备选**：复用回归计划的 `batchId` 现算 → 否决，无法表达用户固化范围。

### D2 执行走 task_runner，不自建线程

**选择**：新增 `POST /trace/regression-sets/{id}/run`，内部用 `task_runner.dispatch(kind="regression_set_run")` 派发，执行循环复用 `regression_plan` 的单条用例执行函数。

**理由**：只有 dispatch 出来的 Task 才会出现在任务悬浮窗与「任务与报告」，并自动获得暂停/重试能力；直接开 `threading.Thread`（如 `start_batch` 当前做法）会让进度游离在任务体系之外，违背项目「异步任务必须推送悬浮窗」的约束。

**备选**：直接复用 `start_batch` → 否决，它按 batchId 取用例且不进任务体系。

### D3 补覆盖跳转用「返回时按 runId 还原」而非缓存组件状态

**选择**：跳转 AI 生成用例页时携带 `apiId`、`apiLabel` 与 `fromImpactRun=<runId>`；返回链接指回 `/trace/impact?runId=<runId>`，`TraceImpact` 挂载时若有 `runId` 且该记录 `full` 为真，则自动载入并渲染结果区。

**理由**：不引入新的前端缓存机制；分析历史本身已经落库，复用它最省。`full` 为假的摘要-only 记录给出现有提示，行为一致。

**备选**：sessionStorage 暂存 `result` → 否决，刷新即失效且与「分析历史可回看」重复。

### D4 回归集运行记录以单表存 JSON 结果

**选择**：`RegressionSetRun` 每行一条运行，字段含 `status/total/passed/failed/skipped/missing/rate/startedAt/finishedAt/trigger/results(JSON)`。

**理由**：逐条结果只用于回看，不需要跨运行做 SQL 聚合；JSON 列避免为「结果明细」再建一张表。通过率变化在前端用相邻两条记录比较即可。

### D5 已失效用例按条跳过并单独计数

**选择**：执行前按 `caseId` 批量解析，解析不到的记为 `missing`，不阻断其余用例；若全部缺失则不创建运行记录并直接返回提示。

**理由**：回归集长期存在，用例被删/改是常态；整批失败会让资产迅速不可用。

## Risks / Trade-offs

- **[回归集内容与用例演进脱节]** → 记录保存时的用例快照（标题、接口），运行时展示「保存时标题 / 当前标题」差异，缺失项标注 `missing` 而非静默跳过。
- **[任务悬浮窗与页面轮询双通道，进度可能不一致]** → 以 task_runner 的 Task 为唯一进度来源，页面结果区在任务结束时通过一次 `GET /regression-sets/{id}/runs/{runId}` 拉取落库结果，不做二次推算。
- **[重复点击重跑产生并发运行]** → 同一回归集存在 running 状态运行时返回 409 并提示「该回归集正在执行中」。
- **[D3 依赖分析历史存全量结果]** → 摘要-only 记录无法还原时，沿用既有提示「请重新分析生成雷达报告」，不新增降级存储。

## Migration Plan

- 新增表由既有 Alembic 迁移链追加，仅建表，无数据回填；回滚即删表，不影响既有功能。
- 前端新增路由与菜单项为增量；未使用回归集的用户无感知。
- `CaseGenerate` 新增参数为可选，缺省行为不变，向后兼容既有入口。

## Open Questions

无（执行器复用、跳过策略、回看方式均已在上面定稿；接口字段命名在 tasks 阶段随类型定义确定）。
