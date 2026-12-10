# Tasks

## 1. 类型与 API 层

- [ ] 1.1 在 `src/api/types.ts` 定义回归集相关类型：`RegressionSet`（id、name、createdAt、sourceRunId、riskLevel、caseCount、apiCount、cases、uncoveredApis、lastRun）、`RegressionSetRun`（id、setId、status、total、passed、failed、skipped、missing、rate、startedAt、finishedAt、trigger、results）、`RegressionSetCase`（caseId、title、relatedApi、reason）；验证：`pnpm exec tsc --noEmit` 通过
- [ ] 1.2 新增 `src/api/regression-sets.ts`：`list / create / rename / remove / detail / run / runs / runDetail`，全部走 `src/api/http` 封装，路径前缀 `/trace/regression-sets`；验证：页面内不出现直接 fetch，`tsc --noEmit` 通过
- [ ] 1.3 为 `testcasesApi` 增加按接口生成/调试所需的参数（或在 `generate` 入参中追加 `apiId`），并在 `CaseGenerate` 侧读取 `apiId`/`apiLabel`/`fromImpactRun` 三个 URL 参数；验证：手动构造带参 URL，页面预选生效

## 2. 后端：回归集存储与运行

- [ ] 2.1 `backend/app/models.py` 新增 `RegressionSet` 与 `RegressionSetRun` 模型（JSON 列存 cases/apis/results），并追加 Alembic 迁移；验证：迁移可 upgrade/downgrade，`backend` 启动无报错
- [ ] 2.2 新增 `backend/app/regression_set.py` 服务层：创建（重名校验）、重命名、删除、查询、解析失效用例（`missing` 单独计数）；验证：单测覆盖重名、空名、全失效三种情况
- [ ] 2.3 新增 `backend/app/routers/regression_sets.py` 并在路由聚合处注册：`GET /trace/regression-sets`、`POST`（创建）、`PATCH /{id}`（重命名）、`DELETE /{id}`、`GET /{id}`、`POST /{id}/run`、`GET /{id}/runs`、`GET /{id}/runs/{runId}`；验证：`/docs` 可见，权限使用 `project_editor_scope` 与 `project_scope`
- [ ] 2.4 实现重跑：经 `task_runner.dispatch(kind="regression_set_run")` 派发，循环复用 `regression_plan` 的单条用例执行函数，`report()` 推进度；同一集合已有 running 时返回 409；结束后落一条 `RegressionSetRun`；验证：跑一个含 3 条用例的集合，任务悬浮窗进度推进，运行记录落库
- [ ] 2.5 全失效集合的重跑直接返回提示且不产生运行记录；验证：单测断言 `runs` 数量不变
- [ ] 2.6 后端测试：`backend/tests/test_regression_sets.py` 覆盖创建/重名/删除/重跑/失效跳过/并发 409；验证：`pytest backend/tests/test_regression_sets.py` 全绿

## 3. 前端：回归集页面

- [ ] 3.1 新增 `src/pages/project/RegressionSets.tsx`（≤300 行）：统计条 + 列表（名称、来源分析时间、用例数、未覆盖接口数、最近状态与通过率）+ 重命名/删除/重跑操作；空态引导先做一次变更影响分析；验证：无数据时展示空态，有数据时字段完整
- [ ] 3.2 新增运行详情视图（可拆 `src/pages/project/regression-sets/SetRunDetail.tsx`）：逐条判定、失败原因展开、与上一次运行的通过率变化与新增失败项；首次运行提示「暂无上一次运行可对比」；验证：构造两次运行，变化与新增失败项正确
- [ ] 3.3 在 `src/router.tsx` 注册 `trace/regression-sets` 路由，并在项目层「追溯」分组菜单增加入口；验证：侧边导航可见，面包屑与标题符合页面骨架

## 4. 前端：影响分析页动作区

- [ ] 4.1 在 `ImpactResultCard` 的「应重跑用例」区增加「重跑这 N 条」按钮：触发后台重跑后轮询进度，完成时就地展示通过/失败/跳过与逐条判定；用例为空时不展示按钮、保留既有提示；验证：按钮仅在有用例时出现，完成后结果区出现汇总
- [ ] 4.2 「未覆盖的受影响接口」区每个接口增加「补覆盖」按钮：跳转 `/testcases/generate?apiId=…&apiLabel=…&source=受影响接口&fromImpactRun=<runId>`；验证：跳转后输入来源选中「受影响接口」，页面明示被测接口方法与路径
- [ ] 4.3 分析结果区增加「保存为回归集」入口（名称弹窗 + 空名/重名校验 + 成功后可跳转回归集页）；验证：空名与重名分别提示，成功后列表可见
- [ ] 4.4 `TraceImpact` 支持 `?runId=` 自动回载分析结果（`full` 为真时渲染，否则沿用摘要-only 提示），使补覆盖返回后现场不丢；验证：从补覆盖返回，结果区仍在
- [ ] 4.5 结果区保留「结论为回归范围线索，不直接作为门禁阻断」声明，并新增回归执行结果的边界说明；验证：文案检查

## 5. 回归检查

- [ ] 5.1 `pnpm exec tsc --noEmit` 与 `pnpm build` 均通过；`pytest backend/tests/test_regression_sets.py` 通过
- [ ] 5.2 视觉与规范走查：仅复用 `src/components/ui` 既有组件、无 emoji 图标、状态色为语义色、文案中文、单文件 ≤300 行
- [ ] 5.3 端到端走查：分析 → 重跑 → 看结果 → 未覆盖接口补覆盖 → 返回现场 → 保存回归集 → 回归集页重跑 → 对照上次运行
