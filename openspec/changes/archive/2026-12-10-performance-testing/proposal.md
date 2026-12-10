# Proposal

## Why

平台目前覆盖了功能、API、WebUI、App 四类测试，唯独缺性能。这造成两个断点：一是需求覆盖矩阵里「非功能需求」无处落地，只能靠线下 JMeter 手工压；二是接口测试虽然有真实请求能力，但只能一条一条调，无法回答「这个接口在 200 并发下会怎样」。TestHub 已有成熟的性能测试模块（含分布式施压），可直接参照其功能模型，但执行栈需要重新选型以贴合本平台的 Python 后端与既有 Prometheus/Grafana 规划。

## What Changes

- 项目层新增**一级菜单「性能测试」**，位于「App 自动化」之后、「助手」之前，独立于 App 自动化，包含：压测概览 / 压测场景 / 执行记录 三个页签（报告详情为隐藏页签）。
- **压测场景管理**：场景 CRUD、复制、按压测项目分组；场景由可视化配置描述（线程模型 + 有序步骤），不要求用户手写代码。
- **可视化脚本编排**：线程数、ramp-up、持续时长/循环数；HTTP 步骤（方法、URL、Header、Query/Form、Body）；变量提取（JSONPath / 正则 / 响应头）；断言（状态码、响应时间、响应体包含/不包含、JSON 取值）；思考时间。
- **从 API 测试导入**：把接口管理中已有的接口一键转成压测步骤，沿用其方法、路径、Header 与鉴权。
- **参数化数据集**：CSV 上传，按行驱动 ${变量}，供多轮压测使用。
- **执行与实时监控**：单机执行（k6 单进程即可吃满本机核心）；跑测期间秒级实时图表（响应时间、TPS、错误率、活跃并发），结束后指标持久化可回看。
- **执行记录与报告**：逐条执行的状态、样本数、错误率、P95/P99、按事务聚合；SLA 判定（响应时间上限、错误率上限、最低 TPS）。
- **AI 解读**：由代码判定 SLA 结论，模型只负责归因与建议，冲突时以代码判定为准并可追溯。
- **基础设施**：压测引擎采用 k6（单二进制，Go 实现），指标通道采用 Prometheus（k6 以 remote-write 写入，平台内自绘图表查询 PromQL），Grafana 仅作外链看板不内嵌。**不引入 Kubernetes**。

## Capabilities

### New Capabilities

- `performance-testing`: 性能测试——压测项目与场景管理、可视化脚本编排、从接口导入、数据集参数化、执行调度、实时监控、执行报告与 SLA 判定、AI 解读

### Modified Capabilities

- `api-testing`: 接口管理新增「导入到性能测试」出口，把接口定义转换为压测步骤

## Impact

- 前端：`src/config/menu.ts`（新增 `perf` 一级菜单，插入 `app` 之后）、`src/layouts/AppShell.tsx` 的 `SIDEBAR_GROUPS.project.自动化` keys 追加 `perf`（**两处都改，否则侧栏不可见**）、`src/router.tsx` 注册路由、新增 `src/pages/project/performance/` 页面组、新增 `src/api/performance.ts`、类型进 `src/api/types.ts`
- 后端：新增 `backend/app/perf/`（场景模型、配置→k6 JS 脚本生成、执行器、指标聚合、SLA 判定）与 `backend/app/routers/performance.py`；新增运行依赖 `k6` 二进制
- 基础设施：Prometheus 为新增部署件（单机容器即可，需开启 remote-write receiver）；Grafana 可选；不引入 Kubernetes
- 不涉及：现有接口测试执行链路、App 自动化、任务悬浮窗机制（复用）
- **二期（不在本次）**：跨机分布式施压（k6 execution segment 切分 + 平台侧拉模式 Agent，仍不依赖 K8s）、JMX 导入导出、脚本版本回滚、报告基线对比

## Non-Goals（本次不做）

- 不做跨机分布式施压，仅单机执行（k6 单进程即可吃满本机核心）；跨机施压作为独立 change 二期推进
- **不引入 Kubernetes**，包括 k6-operator
- 不做 JMX 兼容（不导入、不导出），避免为一套 XML 格式背负历史包袱
- 不做定时压测与 CI 触发（二期随调度能力一起做）
- 不在平台内嵌 Grafana iframe，仅提供外链
