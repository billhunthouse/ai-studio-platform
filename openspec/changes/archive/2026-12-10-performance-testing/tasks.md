# Tasks

## 1. 类型与 API 层

- [x] 1.1 在 `src/api/types.ts` 定义性能测试类型：`PerfProject`、`PerfScenario`（线程模型 + steps + variables + dataset）、`PerfStep`（method/url/headers/params/body/thinkTime/extractors/assertions）、`PerfDataset`、`PerfExecution`、`PerfMetricsSnapshot`、`PerfSla`、`PerfAiAnalysis`；验证：`pnpm exec tsc --noEmit` 通过
- [x] 1.2 新增 `src/api/performance.ts`（场景 CRUD、执行、停止、实时指标、报告、从接口导入、数据集上传），统一走 `src/api/http`；验证：页面无直接 fetch

## 2. 后端：模型与场景

- [x] 2.1 新增 `backend/app/perf/models.py` 定义 `PerfProject`、`PerfScenario`、`PerfDataset`、`PerfExecution`、`PerfAiAnalysis` 的类型与集合名常量，并基于 `store`（JSONB 集合，遵循项目惯例，与 data_factory 一致）实现读写，不新增 ORM 表与迁移；验证：场景与执行可持久化并在重启后读回
- [x] 2.2 实现场景 CRUD 服务 `backend/app/perf/service.py`：创建/编辑/复制（名称加「副本」）/删除（运行中拒绝）；验证：单测覆盖复制、运行中删除拒绝
- [x] 2.3 新增 `backend/app/routers/performance.py` 并注册：`GET /perf/dashboard`、`projects` CRUD、`scenarios` CRUD + `duplicate`、`datasets` 上传、`executions` 列表/详情/停止、`executions/{id}/metrics`、`executions/{id}/ai-analysis`；验证：`/docs` 可见，权限用 `project_editor_scope`/`project_scope`

## 3. 后端：k6 执行引擎

- [x] 3.1 定义 `PerfEngine` 接口（启动/停止/取实时指标/取终态汇总）与 `K6Engine` 实现；实现 k6 可用性探测（读取 `k6 version`，记录版本号）；`backend/requirements.txt` 不新增引擎依赖，改为在部署文档与就绪检查中声明 k6 二进制要求；验证：k6 缺失时返回明确错误而非崩溃
- [x] 3.2 实现「场景配置 → k6 JS 脚本生成器」`backend/app/perf/k6_script.py`：并发/时长/ramp-up 映射 `options.scenarios`（`constant-vus` / `ramping-vus`）；步骤映射 `default` 内顺序 `http.*` 调用；提取器映射 VU 上下文查表；断言映射 `check()`；思考时间映射 `sleep()`；SLA 映射 `options.thresholds`；验证：对固定配置做**生成产物快照断言**，同一配置两次生成内容一致
- [x] 3.3 实现 `${var}` 与 `${列名}` 在生成期到 VU 上下文/`SharedArray` 的映射，禁止字符串拼接求值；验证：单测断言未定义变量在生成期报错并指出位置
- [x] 3.4 实现 CSV 数据集下发：执行前把绑定 CSV 复制到执行目录，脚本用 `SharedArray` + **内联轻量 CSV 解析函数**读取（不依赖外网 jslib），按 VU 迭代取行、耗尽后按配置循环或停止；验证：单测用一个 3 行 CSV 生成脚本并对解析函数做单元测试
- [x] 3.5 实现执行进程管理：每次执行独立工作目录与端口，启动参数为 `k6 run script.js --address 127.0.0.1:<port> --summary-export summary.json --out experimental-prometheus-rw`；到时或用户停止时发 SIGINT 优雅结束，超时强杀；结束后读取 `summary.json` 落库并清理临时目录；验证：正常跑完、手动停止、超时强杀三条路径均有测试
- [x] 3.6 实现实时指标采集：按秒增量读取 k6 的 `--out json` 指标流，聚合为响应时间/TPS/错误率/并发四类序列，供 `executions/{id}/metrics` 秒级返回；执行结束后转为只读；验证：单测覆盖增量读取不重复计数与分桶聚合，集成测试断言跑测期间指标持续增长
- [x] 3.7 就绪检查：k6 可用（含版本）、目标可达、非回环地址、并发与时长在上限内、ramp-up ≤ 持续时长、Prometheus remote-write 端点可达性（不可达仅降级不阻断）；不通过拒绝启动并返回可操作提示；验证：单测覆盖回环地址拦截与超限拦截
- [x] 3.8 SLA 双写：生成的脚本写入 `options.thresholds`；后端按同一阈值独立计算三档结论与「证据不足」（样本 < 50）；两者不一致时记录差异并以**后端结论为准**；验证：单测覆盖三档、证据不足、与 k6 threshold 不一致三种情况
- [x] 3.9 实现 AI 解读：输入为已算好的指标与结论，输出归因与建议，做冲突检测并标注「判定由代码计算」；未配置模型时返回明确的不可用提示；验证：单测覆盖无模型、冲突两种情况
- [x] 3.10 执行过程接入 `task_runner`，使压测任务出现在任务悬浮窗与「任务与报告」；验证：发起压测后悬浮窗可见该任务并能暂停

## 4. 前端：菜单与页面骨架

- [x] 4.1 在 `src/config/menu.ts` 的 `MENUS.project` 中，于 `app` 条目之后插入 `{ key: "perf", label: "性能测试", tabs: [...] }`（概览 / 压测场景 / 执行记录 + 隐藏的报告详情）；验证：面包屑与标题正确
- [x] 4.2 在 `src/layouts/AppShell.tsx` 的 `SIDEBAR_GROUPS.project`「自动化」组 keys 追加 `perf`，并补 `MENU_ICONS` 与 `PAGE_HINTS`；验证：侧栏「性能测试」出现在「App 自动化」下方
- [x] 4.3 在 `src/router.tsx` 注册 `perf`、`perf/scenarios/:id`、`perf/runs`、`perf/runs/:runId`（后两者按需隐藏）；验证：直接访问 URL 可解析并高亮菜单

## 5. 前端：场景编排

- [x] 5.1 新增 `src/pages/project/performance/ScenarioList.tsx`：统计条 + 场景表（名称/项目/状态/步骤数/最近执行/结论）+ 新建/编辑/复制/删除；空态引导；验证：复制与删除确认行为正确
- [x] 5.2 新增 `src/pages/project/performance/ScenarioEditor.tsx`（容器，≤300 行）：线程模型表单（并发、ramp-up、时长/循环二选一、上限校验）+ 步骤列表，拆出 `StepCard.tsx`；验证：保存后重新打开配置一致
- [x] 5.3 实现步骤卡片：方法/URL/Headers/Params/Body 五个区、思考时间、变量提取器、断言配置；步骤支持新增/复制/删除/拖拽排序；验证：排序持久化，未定义 `${var}` 有提示
- [x] 5.4 实现「从接口导入」：选择接口 → 预览（步骤与变量映射、重复项标注跳过）→ 导入到当前或新建场景；验证：重复导入不产生重复步骤
- [x] 5.5 实现数据集绑定：CSV 上传、分隔符与表头配置、列名映射为 `${列名}`；验证：上传后可在 URL/请求体中引用

## 6. 前端：执行、实时与报告

- [x] 6.1 实现「开始压测」确认弹窗：展示目标地址/并发/时长，要求勾选「已获得目标环境压测授权」；就绪检查不通过时展示具体原因且不可启动；验证：回环地址被拦截
- [x] 6.2 新增 `RealtimeMonitor.tsx`：四张 SVG 趋势图（响应时间 avg/P95、TPS、错误率、活跃并发）+ 按事务表格，聚合窗口 5s/10s/30s/1m 与暂停刷新；轮询 1~2s；验证：跑测时数值持续变化，暂停后停止更新
- [x] 6.3 新增 `ExecutionList.tsx`：执行表（状态、拓扑、样本数、错误率、P90/P95/P99、TPS）+ 停止/删除；运行中行自动刷新；验证：停止后状态转为「已停止」
- [x] 6.4 新增 `ExecutionReport.tsx`：全时段趋势图 + 按事务指标表 + 失败原因分类 + SLA 三档结论（含「证据不足」与 k6 threshold 差异标注）+ AI 解读区（含冲突提示与「在 Grafana 中查看」外链）；无 Prometheus 时明示「历史指标不可用」；验证：各状态渲染正确

## 7. 接口测试联动

- [x] 7.1 在 `src/pages/project/ApiManage.tsx` 增加多选与「导入到性能测试」入口（选择目标场景或新建）；验证：导入后跳转场景编辑页并提示数量
- [x] 7.2 在 `src/api/performance.ts` 中调用后端导入接口，沿用接口的方法/路径/Header/鉴权；验证：导入的步骤与原接口一致

## 8. 回归检查

- [x] 8.1 `pnpm exec tsc --noEmit`、`pnpm build` 通过；新增后端测试 `pytest backend/tests/test_perf_*.py` 全绿
- [x] 8.2 规范走查：仅复用 `src/components/ui` 既有组件、无 emoji、状态色为语义色、文案中文、单文件 ≤300 行
- [x] 8.3 端到端走查：新建场景 → 从接口导入 3 个步骤 → 配断言 → 发起压测（确认授权）→ 看实时图 → 停止 → 看报告与 SLA → 未配模型时 AI 区展示不可用提示
- [x] 8.4 部署验证：在无 Prometheus 的环境下完整跑一次，确认实时图正常、报告明示「历史指标不可用」；再在有 Prometheus 的环境跑一次，确认历史回看可用
