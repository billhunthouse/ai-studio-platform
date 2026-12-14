# Design

## Context

平台已经具备仓库克隆、调用图、API 用例执行和 Docker 单次执行容器（`backend/app/runtime/sandbox.py`）的基础，但没有“启动一个长期运行的服务”的运行时。现有覆盖率只有静态估算和单元测试覆盖率，均不能代表某批 API 用例在隔离服务中的真实执行。

本 change 引入受控的隔离覆盖率运行：平台从已登记仓库构建服务镜像，启动服务与数据依赖，注入探针，执行 API 用例，回收报告并清理全部容器。它区别于 `runtime/sandbox.py` 的一次性测试容器：覆盖率运行需要服务端口、健康检查、依赖网络、持久到运行结束的文件系统，以及运行中取消/失败后的完整清理。

## Goals / Non-Goals

**Goals:**

- 由平台构建并启动隔离服务，用户无需在外部预先启动被测服务；
- 每次运行创建独立 Docker 网络、随机主机端口、临时数据库/Redis/MQ 和临时报告卷；
- 自动注入 Java JaCoCo / Python coverage.py 探针，服务启动命令保持为用户配置的应用命令；
- 全量与部分 API 用例运行都能产出真实覆盖率，全量结果形成工程基线；
- 接口入口、调用链树、方法源码逐行覆盖与执行记录摘要可追溯；
- 失败阶段、日志和清理状态如实展示，不产生模拟覆盖率。

**Non-Goals:**

- P0 一次运行只启动一个服务；多服务链路覆盖、跨服务调用聚合留到后续；
- 不实现 JavaScript/Go/.NET，不实现 PostgreSQL/MySQL/Redis/RabbitMQ/Kafka 之外的数据依赖，不实现分支覆盖、增量覆盖率、历史趋势；
- 不自动部署到生产、不连接生产数据库、不读取宿主 Docker socket、不把平台凭证注入服务；
- 不实现按单个请求/步骤归因的实时探针；覆盖归属单位是“一次覆盖率运行”。

## Decisions

### 1. 独立模块与运行边界

新增：

```text
backend/app/coverage_runtime.py    Docker 构建/启动/健康检查/依赖/清理/探针注入
backend/app/code_coverage.py       归一化解析、方法映射、链路统计、基线
backend/app/routers/coverage.py    配置与运行 API
backend/app/api_execution.py       从套件执行抽取的共享 API 用例执行函数
```

`coverage_runtime.py` 只通过 Docker CLI（参数数组、不走 shell）操作容器；Web 请求只创建任务，不在请求线程内构建/启动。这样与现有 `runtime/sandbox.py` 的“Web 层不直接执行 Docker”原则一致。

### 2. 隔离服务配置

新增文档集合 `coverageTargets`：

```text
{
  id, projectId, name, service, repoId, language(java|python),
  dockerfile, context,
  startCommand: [string, ...],
  containerPort, healthPath,
  buildTimeoutSeconds, readyTimeoutSeconds,
  sourceRoot, classFilesPath,
  env: [{ key, value, secret }],
  dataDependencies: [DataDependency],
  enabled, createdBy, updatedAt,
  lastRun { at, phase, status, error, cleanup }
}
```

- `dockerfile` 与 `context` 必须是仓库内相对路径，解析后仍位于仓库根内；
- `startCommand` 是 argv 数组，不允许隐式 shell；平台只对 Python 探针做受控包装；
- `containerPort` 是服务在容器内监听的端口；平台映射到 `127.0.0.1:<随机端口>`；
- `healthPath` 是相对路径，平台轮询 `http://127.0.0.1:<端口><healthPath>`；
- `sourceRoot` 是 Python 覆盖范围（容器内路径），`classFilesPath` 是 Java 类文件目录（容器内路径）；
- `env` 中 `secret=true` 的值加密保存、接口返回掩码、日志脱敏；
- 未显式启用时不能运行；项目编辑者才能保存/启用。

P0 一次运行选择一个 target。存在多个 enabled target 时，发起运行必须选择目标，避免一个 API 环境同时指向多个服务。

### 3. Docker 生命周期

每次运行分配 `runId`（如 `CV-...`）和标签：

```text
ast-platform.coverage.run=<runId>
ast-platform.coverage.role=service|dependency
```

步骤：

1. **构建**：`docker build -f <dockerfile> -t astcov/<repoId>:<runId> <context>`；保留构建日志尾部；超时默认 600 秒。
2. **网络**：`docker network create astcov-<runId>` 创建独立 bridge 网络，服务与依赖容器加入同一网络；不挂载宿主 Docker socket。Docker 的 `--internal` 会阻止宿主端口映射，平台需要从宿主执行 API 用例，因此使用独立但非 internal 的网络，并在页面说明隔离边界。
3. **依赖**：按 `dataDependencies` 启动临时容器，使用网络别名（如 `cov-db`），等待健康检查。
4. **初始化**：执行仓库内初始化 SQL；失败则终止。
5. **服务**：启动服务容器，挂载报告卷 `/coverage`，注入探针环境，映射随机主机端口；默认资源上限为 memory 2 GiB、2 CPU、pids 512，`--cap-drop ALL`、`--security-opt no-new-privileges`。
6. **健康检查**：每 2 秒轮询 `healthPath`，超过 `readyTimeoutSeconds` 标记“环境启动失败”；容器提前退出时保存退出码和日志尾部。
7. **执行**：把 `Env.base_url` 覆盖为 `http://127.0.0.1:<映射端口>`，执行 API 用例。
8. **采集**：停止服务后从报告卷/类文件目录采集，转换为归一化报告。
9. **清理**：`finally` 中按标签删除服务容器、依赖容器、网络、临时卷；保留报告和日志到运行目录。清理失败记录在运行记录中，后台任务返回失败但不吞掉原始错误。

取消：健康检查和执行循环之间检查 `task_runner.is_cancelled`；取消后仍执行清理。平台启动时按标签清理上次异常退出遗留的资源，并在覆盖率页提示。

### 4. 隔离数据依赖

P0 支持五类依赖，使用固定镜像版本：

| kind | 镜像 | 端口 | 健康检查 | 初始化 |
| --- | --- | --- | --- | --- |
| `postgres` | `postgres:16` | 5432 | `pg_isready` | 仓库内 SQL 经 `psql` 执行 |
| `mysql` | `mysql:8.0` | 3306 | `mysqladmin ping` | 仓库内 SQL 经 `mysql` 执行 |
| `redis` | `redis:7` | 6379 | `redis-cli ping` | 无 |
| `rabbitmq` | `rabbitmq:3-management` | 5672 | `rabbitmq-diagnostics -q ping` | 无 |
| `kafka` | `apache/kafka:3.8.0`（KRaft） | 9092 | `kafka-topics.sh --list` | 按 `topics` 创建 |

`DataDependency`：

```text
{ id, kind, database?, initSqlFiles: [仓库内相对路径], topics: [string], env?: [{key,value}] }
```

- 每次运行生成随机数据库名/用户名/密码、Redis 密码、RabbitMQ/Kafka 所需凭证；凭证明文只存在于运行内存，落库和日志中掩码；
- 依赖容器使用匿名卷或临时卷，运行结束删除；不挂载项目已有数据卷；
- PostgreSQL/MySQL 初始化 SQL 在依赖就绪后分别通过 `psql`/`mysql` 执行，文件必须位于仓库内；失败即终止运行并清理；
- Kafka 使用 KRaft 单节点模式，平台在启动后按 `topics` 创建 Topic；创建失败同样终止；
- 平台提供依赖连接变量，服务环境变量可引用：

```text
${deps.<id>.url}       # 服务网络内完整 URL
${deps.<id>.host}      # 服务网络内主机别名
${deps.<id>.port}
${deps.<id>.database}
${deps.<id>.user}
${deps.<id>.password}
${deps.<id>.bootstrapServers}   # Kafka
```

- 同时把宿主机映射连接写入本次执行的 `Env`：`db_url` 指向随机映射端口的 PostgreSQL/MySQL（MySQL 使用 `mysql+pymysql://`），`redis_url`、`mq_type/mq_url` 指向对应依赖；这样 API 用例的 DB/Redis/MQ 校验读写的是临时实例，而不是项目已有测试环境；
- MySQL 的 DB 校验必须走 MySQL 方言：`db_check` 增加 MySQL 驱动分支，连接使用 `pymysql`，列查询使用当前数据库的 `information_schema.columns`，模糊匹配使用 `LIKE` 而不是 `ILIKE`，只读事务与超时使用 MySQL 语法；PostgreSQL 分支保持现有行为；
- 初始化 SQL 需要包含认证用户/基础业务数据；P0 不自动生成业务种子数据。若未提供，接口用例可能因登录/数据缺失失败，页面应给出初始化提示。

### 5. 探针自动注入

#### Java

- 平台使用固定版本 JaCoCo（P0: `0.8.12`）agent 与 CLI；首次使用从 Maven Central 下载，校验 SHA256 后缓存到 `upload_dir/coverage/agents/`；下载失败则该 target 预检失败；
- 启动时把 agent jar 以只读方式挂载到 `/opt/coverage/jacocoagent.jar`，在原有 `JAVA_TOOL_OPTIONS` 后追加：

```text
-javaagent:/opt/coverage/jacocoagent.jar=destfile=/coverage/jacoco.exec,append=false,dumponexit=true
```

- 服务停止后先把 `classFilesPath` 通过 `docker cp` 复制到临时目录，再用服务镜像自带的 JRE 执行 JaCoCo CLI 生成 XML：

```text
java -jar /opt/coverage/jacococli.jar report /coverage/jacoco.exec \
  --classfiles <临时类文件目录> --sourcefiles <源码目录> --xml /coverage/jacoco.xml
```

- `classFilesPath` 缺失、类文件复制失败或 XML 生成失败时，运行标记“采集失败”，保留 `.exec` 与日志，不写入基线；
- JaCoCo agent 对动态代理/反射方法同样能采集，但静态调用图仍可能缺边，链路统计按既有口径标注。

#### Python

- 构建后预检服务镜像能导入 `coverage`；失败提示“镜像缺少 coverage.py，请在镜像中安装后重试”，不执行 API 用例；
- 平台用受控包装启动：

```text
/bin/sh -c 'exec coverage run --source=<sourceRoot> --data-file=/coverage/.coverage "$@"' -- <startCommand...>
```

`startCommand` 仍作为参数数组传入，不做字符串拼接；`sourceRoot` 默认为容器内应用目录；
- 运行结束后在同一镜像内执行 `python -m coverage json -o /coverage/coverage.json --data-file=/coverage/.coverage`；
- 多进程/多 worker 服务需要镜像内配置 coverage 的并发采集（例如 `coverage run --concurrency=multiprocessing` 或 `COVERAGE_PROCESS_START`），P0 文档明确该边界；未配置时只统计主进程，页面标记“可能不是全量进程覆盖”；
- Python 探针不可用时不得回退到静态估算或 0%。

#### 探针状态

运行记录保存 `probe: { type, version, reportPath, error, warnings }`；报告缺失、预检失败、转换失败分别显示，不与“代码没有被覆盖”混淆。

### 6. 运行编排与共享用例执行

从 `testing._suite_executor` 抽取 `api_execution.py::execute_api_cases`，保持现有请求执行、重试、环境刷新、`lastRun` 回写与逐条明细逻辑。套件执行器改为调用它后继续处理场景；覆盖率执行器使用同一函数，保证用例判定一致。

`api_coverage_run` 任务 payload：

```text
{ targetId, scope: full|partial, caseIds: [], envId?, timeoutSeconds?, retries? }
```

阶段：

```text
读取目标 → 构建镜像 → 启动依赖 → 初始化 SQL → 启动服务 → 健康检查
→ 执行 API 用例 → 停止服务 → 采集/转换报告 → 映射链路 → 写运行/报告/基线 → 清理
```

- 构建、依赖、初始化、服务启动、探针预检失败：不执行 API 用例，不创建带通过率的执行报告；
- 用例执行完成但报告采集失败：保留用例执行报告，覆盖率状态“未采集/采集失败”，不更新基线；
- 部分运行、全量运行都使用独立环境；不存在累计报告口径，P0 不需要 `scopeMode`；
- 任务进度通过 `task_runner.report()` 推送，前端任务悬浮窗可见。

### 7. 数据模型与基线

```text
coverageTargets    见第 2 节
coverageReports    { runId, targetId, service, format, probeVersion, generatedAt, commit,
                     overall, files: [NormalizedFile], methods: [NormalizedMethod] }
NormalizedFile     { path, sourceFile, lines {covered,total,coveredLines,lineStatuses}, methods[] }
lineStatuses       { "行号": "covered" | "partial" | "uncovered" }  # JaCoCo 三色口径
coverageRuns       { id, projectId, taskId, targetId, targetSnapshot, scope, status, phase,
                     caseIds, caseCount, passed, failed, skipped, envId,
                     build { image, durationMs, logTail },
                     runtime { network, serviceContainer, hostPort, dependencies[], startedAt, stoppedAt },
                     probe { type, version, reportPath, error, warnings },
                     overall, endpoints, reportId, baselineEligible,
                     cleanup { status, error }, error }
coverageBaselines  { projectId, runId, targetId, image, commit, capturedAt, overall }
```

运行状态：`排队中`、`构建中`、`依赖启动中`、`服务启动中`、`用例执行中`、`采集报告中`、`已完成`、`部分采集`、`未采集`、`环境启动失败`、`配置错误`、`已取消`。

基线规则：

- 仅当 `scope=full`、隔离服务成功启动、API 用例执行完成、至少一个探针生成有效报告时更新；
- 部分运行、环境失败、配置错误、取消、报告缺失/无效、初始化失败都不更新；
- 最新全量失败时保留上一份有效基线，页面同时展示“最近一次全量失败原因”和“当前基线”；
- 基线记录服务镜像、代码 commit 与探针版本；源码查看提示“源码为当前仓库版本”，覆盖行来自运行快照。

### 8. 接口入口、链路与源码

入口关联：

1. 读取 `apiDefs`，优先用 `traceId` 找 `TraceApi`，否则按 `方法 + normalize_path` 匹配；
2. 从 `TraceCodeArtifact(status=active, entry_point非空)` 取对应入口；
3. 同一接口多个入口时取与目标服务匹配的第一条，P0 只统计主入口。

方法映射：

- Java：JaCoCo `class name` 取短类名、`sourcefilename` 取文件名，与调用图 `klass` + `file` basename 匹配；重载按报告行号最近节点合并，任一重载覆盖即入口覆盖；
- Python：coverage.py `files[rel].functions[name]` 与调用图 `file::qualname` 按文件、函数名、行区间匹配；嵌套函数用 qualname 尾部匹配；
- 调用图扫描按类字段声明推断变量接收者类型（如 `productService.page(...)` → `ProductService#page`），解决小写变量接收者无法按名唯一解析的问题；
- 无法唯一匹配的方法只计入服务整体覆盖率，不进入接口链路。

链路：

- 使用 `callgraph.chain(methods, entry, depth=8)`，包含运行时补图边，最多 8 层/2000 节点；超限标记 `chainTruncated`；
- `chainTotal` 是链中可匹配到本次报告的方法数，`chainCovered` 是其中被覆盖的方法数；一个方法都无法匹配时显示“未采集”而不是 0/0；
- 无入口/无调用图/无采集数据分别显示缺失原因；服务有数据但接口未执行显示真实 0 覆盖；
- 链路检查器返回 `tree`（父子嵌套）与扁平 `levels`；前端默认展开入口和前两层，支持逐节点展开/收起，节点标记全部覆盖/部分覆盖/未覆盖/运行时才发现；方法状态优先按方法范围内逐行状态统计，旧报告才回退方法计数；`chain` 返回当前调用图与运行快照的覆盖交集；
- 嵌套树由调用图 `allCallees` 构建，带访问路径防环；同一节点被多条路径调用时可重复展示，但每个节点的覆盖状态一致。

源码：

```text
GET /coverage/runs/{runId}/source?file=...&methodId=...
  -> { file, language, startLine, endLine, coveredLines, partialLines,
       lineDetails: [{ line, text, status }], method, truncated, missingReason }
```

- 只用已登记仓库内文件，`resolve()` 后校验 `is_relative_to(root)`；最多 2000 行；
- 逐行状态来自 `coverageReports.files[].lines.lineStatuses`：绿色=全部覆盖，黄色=部分覆盖（部分指令或分支未命中），红色=未覆盖；只输出方法起止行范围，不返回整文件给前端展示；
- 方法级状态取方法范围内行状态的汇总（全部绿=全覆，混合=部分，全部红=未覆盖）；旧报告没有 `lineStatuses` 时，先用方法计数判断，再用 `coveredLines` 兜底，禁止出现“节点未覆盖但方法体全绿”或“节点已覆盖但方法体有红行”；
- 方法没有出现在报告中时显示“报告未包含该方法”，与“明确未命中”区分；文件缺失显示“无法定位源码”；
- 源码为当前仓库版本，页面显示报告采集时间，不重新推断覆盖。

建议与补充用例：

```text
GET  /coverage/runs/{runId}/suggestions?apiId=...
  -> { entryMethod, suggestions: [{methodId,name,file,line,reason}], canGenerate }
POST /coverage/runs/{runId}/supplement-cases { apiId }
  -> { created, cases, message }
```

- 建议按未覆盖方法生成，说明“从哪个入口补充请求/分支”，没有未覆盖方法时显示已全部覆盖；
- 补充用例只创建接口用例草稿，带 `coverageRunId`/`coverageMethodId`/`coverageApiId`，按运行+方法幂等；不自动执行、不伪造通过；
- 生成数量最多 3 条，需项目编辑者权限；重复生成返回 `created=0`、`skipped>0`，并提示“已生成过补充用例，不重复创建”；建议接口返回 `existingCount`/`pendingCount`，全部已生成时前端隐藏生成按钮；
- 建议项带 `generated` 标记，前端显示“已生成草稿”，避免用户误以为没有生成成功。

### 9. 前端结构与交互

新增“API 测试 → 代码覆盖率”页签，路径 `api/coverage`：

- `src/pages/project/ApiCoverage.tsx`：页面骨架、运行目标选择、全量运行入口，≤300 行；
- `api/coverage/CoverageRuntimeCard.tsx`：Docker 可用性、最近构建/启动/清理状态、目标切换；
- `CoverageStats.tsx`：工程基线/最近运行统计；
- `CoverageTargetsCard.tsx`：隔离服务列表、启停、最近状态；
- `CoverageTargetModal.tsx`：仓库、Dockerfile、启动命令、端口、健康检查、环境变量；
- `DataDependenciesEditor.tsx`：PostgreSQL/MySQL/Redis/RabbitMQ/Kafka 依赖、初始化 SQL/Topic、环境变量占位符；
- `CoverageRunsTable.tsx`：范围、阶段、状态、用例数、环境结果、清理结果、日志入口；
- `EndpointCoverageTable.tsx`：接口覆盖列表、服务筛选、只看未覆盖、未覆盖方法展开；
- `CoverageInspectDrawer.tsx`：上方父子嵌套调用链树，下方方法代码、三色逐行覆盖、覆盖建议与“生成补充用例”；不再用两个分离抽屉；
- `CoverageRunModal.tsx`：API 用例页选择目标服务并确认部分运行；
- `src/api/coverage.ts`：请求封装；类型放入 `src/api/types.ts`。

API 用例页的 `ApiCaseBatchBar` 增加“覆盖率运行”按钮，打开 `CoverageRunModal` 选择目标服务；确认后调用部分运行并打开任务悬浮窗。执行记录抽屉增加“代码覆盖率”区块，读取报告新增的 `coverage` 摘要；普通报告没有该字段时不渲染。执行记录类型保持“单用例/场景/套件”，不新增“覆盖率”类型。

页面不引入第三方 UI 库，统计用 `Stat`、状态用 `Tag` 语义色，表单用 `Input`、`Select`、`Modal`、`Btn`；调用链树用缩进层级实现，源码用等宽文本行，不引入新编辑器依赖。页面单文件超过 300 行必须拆分。

### 10. API 设计

```text
GET    /coverage/runtime                      Docker 可用性与运行时说明
GET    /coverage/targets                      隔离服务列表
POST   /coverage/targets                      新建（editor）
PUT    /coverage/targets/{id}                 修改/启停（editor）
DELETE /coverage/targets/{id}                 删除（editor）
POST   /coverage/targets/{id}/check           配置与 Dockerfile/仓库预检（不构建）
GET    /coverage/overview                     基线 + 最近运行 + 接口覆盖 + 目标状态
GET    /coverage/runs?limit=                  运行记录
GET    /coverage/runs/{id}                    运行详情（阶段、依赖、探针、清理、错误）
GET    /coverage/runs/{id}/logs               构建/服务日志尾部
GET    /coverage/runs/{id}/chain?apiId=       接口调用链
GET    /coverage/runs/{id}/source?file=&methodId=  方法源码与三色逐行覆盖
GET    /coverage/runs/{id}/suggestions?apiId=  未覆盖方法覆盖建议
POST   /coverage/runs/{id}/supplement-cases   生成补充用例草稿
POST   /coverage/run                          { targetId, scope, caseIds?, envId?, timeoutSeconds?, retries? }
```

读取使用 `project_scope`，写入/运行使用 `project_editor_scope`；API Key 只读中间件继续生效。`run` 返回 `Task`，与现有异步任务约定一致。`chain`/`source` 校验 runId 属于当前项目，源码路径必须位于目标仓库根内。

### 11. 执行报告与执行类型

覆盖率执行器在 API 用例执行完成后创建 `reports` 文档，沿用既有 `executionType`：

- 全量或批量部分运行：`executionType: "套件"`（一次批量 API 用例执行）；
- 只选一条用例：`executionType: "单用例"`；
- 额外写入 `coverageScope: "全量" | "部分"`、`coverageRunId`、`coverage` 摘要；
- 不把“覆盖率”加入执行类型枚举，`ApiReports` 的类型筛选保持不变。

```text
coverage: {
  scope, status, linePercent, methodPercent,
  endpointsCovered, endpointsTotal, collectedAt, probeVersion, targetName, note
}
```

环境启动失败时不创建 `reports`；报告采集失败时仍创建执行报告，但覆盖率摘要为“未采集/采集失败”。覆盖率页与执行记录页互相链接。

### 12. 安全、取消与清理

- 构建/运行会执行仓库内代码：默认关闭，项目编辑者显式启用并二次确认；只对信任仓库启用；
- `startCommand` 为 argv 数组；仅 Python 探针使用受控 `sh -c` 包装，用户参数通过 `"$@"` 传入，不拼字符串；
- Dockerfile/context/初始化 SQL/源码路径都限制在仓库根；禁止挂载宿主 Docker socket、宿主根目录、生产数据卷；
- 容器使用 `--cap-drop ALL`、`--security-opt no-new-privileges`、资源与 pids 限制；端口只绑定 `127.0.0.1`；服务与依赖使用独立 bridge 网络（非宿主网络、非生产网络）；构建阶段可访问网络，但构建日志与镜像均带运行标签；
- 服务环境变量中 `secret` 项加密保存，日志、运行详情、接口响应均脱敏；
- 每个阶段检查取消标记；`finally` 必清理；异常退出后由启动清理任务按标签回收残留资源；
- 平台不读取生产环境数据库，P0 数据依赖使用临时容器；用户需提供初始化 SQL/认证种子，未提供时按真实缺数据失败展示。

## Risks / Trade-offs

- **构建/启动耗时长、资源占用高** → 后台任务、阶段进度、构建日志尾部、默认超时；P0 不做镜像缓存优化，后续按 commit/Dockerfile 哈希缓存。
- **Java 类文件目录配置不正确** → 预检与采集失败明确报错，保留 `.exec`；不伪造 XML。
- **Python 多进程覆盖不完整** → 文档要求镜像配置 coverage 并发采集；未配置时标注“可能不是全量进程覆盖”。
- **数据初始化不足导致认证/业务失败** → 页面提示需要初始化 SQL/认证种子；失败按真实执行结果展示，不归因于覆盖率。
- **端口/健康检查不稳定** → 随机主机端口、独立网络、可配置超时和健康路径；失败保留日志。
- **孤儿容器/卷** → 唯一标签 + 启动清理；清理失败在运行记录和页面显示，不静默。
- **静态调用图与运行时方法映射误差** → 无法唯一匹配的方法只进服务整体；链路标注“可匹配方法”和截断。
- **源码与运行快照不一致** → 源码抽屉显示“当前仓库版本”和报告采集时间。
- **P0 单服务限制** → 页面明确说明一次运行只覆盖一个服务；多服务链路后续阶段处理。

## Migration Plan

1. 新增 JSONB 集合与只读接口；隔离服务默认关闭，页面显示 Docker 状态与未配置提示，不影响既有 API 测试。
2. 抽取共享 API 用例执行函数时保持套件行为与报告字段不变，用既有 `test_suite_runner.py` 回归。
3. 新增 `api_coverage_run` 任务与前端页签/按钮；未启用或 Docker 不可用时禁止运行。
4. 回滚：移除覆盖率路由、任务注册与前端页签；已写入的 `coverageTargets/Reports/Runs/Baselines` 文档不影响其他集合，可按项目删除；残留容器按标签清理。

## Open Questions

无阻塞问题。P0 明确一次运行只支持一个服务、PostgreSQL/MySQL/Redis/RabbitMQ/Kafka 五类数据依赖、Java/Python 两种探针；其他语言/依赖/多服务链路不在本 change。
