# Tasks

## 1. 隔离服务配置与前端数据契约

- [x] 1.1 新增 `backend/app/code_coverage.py` 的隔离服务配置模型、仓库内 Dockerfile/context/初始化 SQL 路径校验、启动命令数组校验与密钥加密保存；在 `backend/tests/test_code_coverage.py` 覆盖合法/越界/非法命令场景并运行通过
- [x] 1.2 实现 Docker 可用性探测与 `coverageTargets` 的启用/停用、最近构建状态字段；补充预检测试并运行 `pytest backend/tests/test_code_coverage.py -q`
- [x] 1.3 编写 `docs/代码覆盖率.md` 的隔离服务配置章节，说明 Dockerfile、启动命令、端口、健康检查、环境变量占位符与安全边界；核对文档示例能被 1.1 校验器接受

## 2. Docker 隔离运行时

- [x] 2.1 新增 `backend/app/coverage_runtime.py` 的 Docker 命令封装：参数数组、标签、超时、资源限制、端口映射解析与日志尾部采集；用 mock subprocess 的单测覆盖参数不被 shell 拼接
- [x] 2.2 实现从仓库 Dockerfile 构建镜像、构建失败处理、镜像标签与构建日志；用本地 Docker 和 `backend/tests/fixtures/coverage_service/` 的最小服务镜像验证构建成功与失败
- [x] 2.3 实现独立网络、服务容器启动、随机主机端口、健康检查轮询、容器提前退出、超时与取消；用最小服务 fixture 验证启动成功、健康超时和取消清理
- [x] 2.4 实现 `finally` 清理服务容器、依赖容器、网络与临时卷，以及按运行标签清理异常退出遗留资源；用 Docker 标签测试验证清理后 `docker ps -a` 无残留
- [x] 2.5 更新 `docs/代码覆盖率.md` 的运行时章节，记录 Docker 不可用、构建失败、启动失败、清理失败的展示口径，并核对 2.2-2.4 的实际命令

## 3. 隔离数据依赖

- [x] 3.1 实现 PostgreSQL、MySQL、Redis、RabbitMQ、Kafka 数据依赖配置与校验，支持数据库初始化 SQL、Kafka 初始化 Topic，拒绝不支持的类型；补充类型/空文件/越界 SQL 路径测试
- [x] 3.2 实现五类依赖容器的启动、随机凭证、网络别名、主机随机端口映射、PostgreSQL/MySQL/Redis/RabbitMQ 健康检查与 Kafka KRaft 就绪探测；用 Docker 集成测试验证依赖就绪和连接可用
- [x] 3.3 为 `backend/app/db_check.py` 增加 MySQL 驱动与方言分支（新增 `pymysql` 依赖、当前库 `information_schema`、`LIKE`、MySQL 只读事务与超时），保持 PostgreSQL 分支不变；用 MySQL fixture 验证列查询、模糊过滤、分页与只读校验
- [x] 3.4 实现 PostgreSQL/MySQL 初始化 SQL 执行、Kafka Topic 创建，并把临时连接注入服务环境变量与本次执行的 `Env.db_url/redis_url/mq_*`；用测试数据验证 API 用例数据库校验读写的是临时库
- [x] 3.5 实现初始化 SQL/Topic 失败、依赖启动失败、运行取消时的依赖清理；补充失败路径测试并确认不遗留容器
- [x] 3.6 在 `docs/代码覆盖率.md` 写明五类临时依赖的边界、MySQL 方言、Kafka Topic、认证种子要求、数据不落生产与清理行为，并用一次实际运行核对连接串来源

## 4. 探针自动注入

- [x] 4.1 实现 JaCoCo 0.8.12 agent/CLI 的固定来源下载、SHA256 校验与本地缓存；用 mock HTTP 与错误校验测试缓存复用和校验失败
- [x] 4.2 实现 Java 服务启动时注入 JaCoCo agent、停止后复制 `classFilesPath`、在服务镜像内运行 CLI 生成 XML；用最小 Java 服务 fixture 验证 agent 生效与 XML 可解析
- [x] 4.3 实现 Python 服务构建后的 coverage 预检、受控 `coverage run` 启动包装、停止后生成 JSON；用最小 Python 服务 fixture 验证预检失败与报告生成
- [x] 4.4 在运行记录中保存探针类型、版本、报告路径、错误与“多进程可能不完整”等警告；补充测试并运行 `pytest backend/tests/test_code_coverage.py -q`
- [x] 4.5 更新 `docs/代码覆盖率.md` 的探针章节，写明 Java 类文件目录要求、Python coverage 镜像依赖与多进程边界；按文档在 fixture 服务上各跑一次

## 5. 覆盖率运行与共享用例执行

- [x] 5.1 从 `backend/app/routers/testing.py` 的套件执行中抽取 `backend/app/api_execution.py::execute_api_cases`，保持请求执行、重试、`lastRun` 回写与逐条结果不变；运行 `pytest backend/tests/test_suite_runner.py -q` 并补充回归测试
- [x] 5.2 实现 `api_coverage_run` 执行器：读取目标、构建、启动依赖、初始化、启动服务、健康检查、执行全量/部分用例、采集、清理；用 fake runtime 覆盖成功、环境失败、探针失败、部分运行四种路径
- [x] 5.3 注册 `api_coverage_run` 任务、进度回调、取消检查与重跑入口；用任务测试验证构建/依赖/服务/用例/采集阶段进度都能在任务记录中看到
- [x] 5.4 实现“一次运行只选择一个已启用目标”的校验与运行参数（targetId、scope、caseIds、envId、超时、重试）；补充多目标未选择、空选、禁用目标测试
- [x] 5.5 在 `docs/代码覆盖率.md` 增加运行阶段、失败阶段、取消与清理说明，并按文档手动走一遍任务创建、进度和取消

## 6. 报告归一化、链路与基线

- [x] 6.1 实现 JaCoCo XML、coverage.py JSON、归一化 JSON 的解析与统一模型（整体、文件、方法、行区间），用 `backend/tests/fixtures/coverage/` 样例验证；多报告按行/方法相加，不平均百分比
- [x] 6.2 实现 Java/Python 覆盖方法到调用图节点的映射（Java 文件/短类名/方法名/行号；Python 文件/qualname/行区间），无法唯一匹配的方法不进入接口链路；补充匹配/歧义测试
- [x] 6.3 实现接口入口关联与链路统计：优先 `traceId`，其次方法+归一化路径；统计入口覆盖、链路覆盖/可达、未覆盖方法、截断、未绑定入口、缺调用图、未采集与真实 0 覆盖
- [x] 6.4 实现调用链树与源码接口：按 `runId + apiId` 返回分层链路，按 `runId + file + methodId` 返回源码行与覆盖行；校验仓库路径、文件大小、2000 行截断、方法未包含/文件缺失
- [x] 6.5 实现工程基线读写：仅全量、环境成功、用例执行完成、至少一个有效报告时更新；部分运行、环境失败、取消、报告缺失不更新；补充基线保留与“最近全量失败”测试
- [x] 6.6 在 `docs/代码覆盖率.md` 写明链路拓扑静态、命中真实、8 层/2000 节点截断、源码为当前仓库版本、未采集与 0 覆盖的区别，并用样例接口核对文档与接口返回

## 7. 后端 API 与执行报告

- [x] 7.1 新增 `backend/app/routers/coverage.py`，实现运行时状态、目标 CRUD/预检、概览、运行记录、日志、链路、源码与 `POST /coverage/run`；用 TestClient 覆盖读取/编辑权限、参数校验、目标归属与任务返回
- [x] 7.2 在覆盖率执行器产出 `reports` 文档：沿用既有 `executionType`（批次为“套件”，单条为“单用例”），增加 `coverageScope`、`coverageRunId`、`coverage` 摘要；环境启动失败不创建报告；普通报告不写覆盖率字段
- [x] 7.3 在 `backend/app/main.py` 注册路由，确认 `/api/v1/coverage/runtime`、`/api/v1/coverage/targets`、`/api/v1/coverage/runs/{id}/chain`、`/api/v1/coverage/runs/{id}/source` 在本地服务可访问；运行后端专项测试
- [x] 7.4 更新 `docs/技术方案.md` 的接口规范章节，补充隔离服务、数据依赖、任务类型与报告字段；核对文档路径与 7.1 实际路由一致

## 8. 前端页面与交互

- [x] 8.1 在 `src/api/types.ts` 增加隔离服务、数据依赖、运行阶段、调用链节点、源码覆盖行与报告摘要类型，新增 `src/api/coverage.ts` 并在 `src/api/index.ts` 导出；运行 `pnpm exec tsc --noEmit`
- [x] 8.2 新增 `src/pages/project/ApiCoverage.tsx` 与 `api/coverage/CoverageRuntimeCard.tsx`、`CoverageStats.tsx`，展示 Docker 状态、目标选择、基线、最近运行与全量运行入口；注册菜单“代码覆盖率”和 `api/coverage` 路由；运行 `pnpm exec tsc --noEmit`
- [x] 8.3 实现 `CoverageTargetsCard.tsx`、`CoverageTargetModal.tsx`、`DataDependenciesEditor.tsx`：仓库/Dockerfile/启动命令/端口/健康检查/环境变量/五类依赖/初始化 SQL 与 Topic 的配置、启停、预检与错误展示；用编辑者和只读角色走查并运行 `pnpm exec tsc --noEmit`
- [x] 8.4 实现 `CoverageRunsTable.tsx` 与 `EndpointCoverageTable.tsx`：阶段、构建/启动/依赖/探针/清理结果、日志入口、服务筛选、只看未覆盖、未覆盖方法展开；用成功/环境失败/未采集/部分运行数据检查并运行 `pnpm exec tsc --noEmit`
- [x] 8.5 实现 `CoverageChainDrawer.tsx` 与 `CoverageSourceDrawer.tsx`：分层调用链、覆盖/未覆盖/运行时补图、方法源码逐行覆盖、方法未包含/文件缺失/源码截断；运行 `pnpm exec tsc --noEmit`
- [x] 8.6 新增 `CoverageRunModal.tsx` 并在 `ApiCaseBatchBar.tsx` 增加“覆盖率运行”按钮：选择目标服务、确认部分运行、打开任务悬浮窗；0 条选中不显示入口；运行 `pnpm exec tsc --noEmit`
- [x] 8.7 在 `ExecutionDetailDrawer.tsx` 增加“代码覆盖率”摘要与覆盖范围/环境状态标记，不新增“覆盖率”执行类型、不改变 `ApiReports.tsx` 类型筛选；构造有/无 `coverage` 字段报告验证渲染差异
- [x] 8.8 更新 `docs/前端模块清单.md` 与 `docs/代码覆盖率.md` 的页面入口、组件拆分、运行阶段和调用链/源码交互说明，核对菜单路径、页面文件与文档一致

## 9. 集成与验收

- [x] 9.1 运行后端专项测试：`pytest backend/tests/test_code_coverage.py backend/tests/test_suite_runner.py backend/tests/test_test_runner.py -q`，记录通过/失败结果
- [x] 9.2 运行前端检查：`pnpm exec tsc --noEmit`、`pnpm test`、`pnpm build`，记录结果；页面单文件超过 300 行必须先拆分
- [x] 9.3 用最小 Java/Python 服务 fixture 和 PostgreSQL/MySQL/Redis/RabbitMQ/Kafka 依赖完成 Docker 联调：全量、部分、构建失败、健康超时、初始化失败、探针缺失、取消清理七类场景；记录实际命令、接口响应、容器清理结果与页面截图
- [x] 9.4 在真实 Java 或 Python 业务仓库上完成一次真实隔离运行，核对服务启动、数据初始化、认证用例、接口链路、源码覆盖、工程基线与清理；环境不具备时记录“未验证”及缺口，不得勾选或宣称已验收
- [x] 9.5 执行 `openspec validate code-coverage-metrics --strict`，将实际执行命令、结果、失败项和未验证边界写入 change 验收记录

## Workflow follow-up

- 人工评审通过后再进入 `apply`；评审前不得修改业务实现。
- 全部任务和真实验证完成后归档 change，并把 `code-coverage` 规格合入 `openspec/specs/`。

## 10. 覆盖率检查器增强（2026-12-14 追加）

- [x] 10.1 扩展 JaCoCo/coverage.py/归一化报告为逐行状态（全部覆盖/部分覆盖/未覆盖），补充解析测试并运行 `pytest backend/tests/test_code_coverage.py -q`
- [x] 10.2 调用链接口返回父子嵌套 `tree`；源码接口只返回方法范围行并带 `lineDetails`，前端不再展示整文件；补充链路/源码测试
- [x] 10.3 新增未覆盖方法建议接口与补充用例草稿接口，按运行+方法幂等、最多 3 条；补充 TestClient 测试
- [x] 10.4 新增 `CoverageInspectDrawer.tsx` 替换原调用链/源码两个抽屉：上方嵌套链路树、下方方法代码三色覆盖、建议与生成按钮；删除旧组件并运行 `pnpm exec tsc --noEmit`
- [x] 10.5 浏览器走查嵌套链路、方法代码三色、建议与生成草稿，截图记录；运行 `pnpm test`、`pnpm build` 并更新 `docs/代码覆盖率.md` 与 `verification.md`
