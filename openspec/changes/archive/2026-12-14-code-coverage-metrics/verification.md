# 验证记录（2026-12-14）

## 已执行

### 后端测试

```bash
cd backend
APP_ENV=test APP_SECRET=test-secret \
DATABASE_URL=postgresql+psycopg://ai:ai_local_password@127.0.0.1:55432/ai_test_platform_test \
python -m pytest tests/test_code_coverage.py tests/test_suite_runner.py \
  tests/test_db_check_modes.py tests/test_db_check_count.py tests/test_test_runner.py -q
```

结果：`68 passed, 6 warnings in 262.22s`。

覆盖到的验证：

- JaCoCo XML / coverage.py JSON / 归一化 JSON 解析与多报告汇总；
- Java/Python 覆盖方法到调用图的匹配；
- 隔离服务配置、仓库内路径校验、启动命令数组校验、密钥加密/脱敏；
- Docker 真实构建 Python fixture 镜像、启动服务、健康检查、coverage.py 报告、清理；
- 部分运行不更新基线；全量运行更新工程基线；
- 环境启动/预检失败时不生成 API 执行报告；
- MySQL 临时依赖、初始化 SQL、MySQL 只读校验与 `information_schema` 列查询；
- PostgreSQL/MySQL/Redis/RabbitMQ/Kafka 临时依赖启动、随机凭证与清理；
- JaCoCo 真实 Java fixture 构建、agent 注入、类文件复制、XML 生成与解析；
- Kafka KRaft 启动、Topic 初始化与服务环境变量占位符注入；
- 调用链树与源码接口、源码逐行覆盖只标记方法范围内命中的行；
- 套件执行抽取共享执行器后的原有 `test_suite_runner.py` 回归；
- 取消/初始化失败/构建失败/健康超时/探针预检失败的隔离与清理；
- fake runtime 下的成功、采集失败、取消清理、任务注册与重跑入口；
- 最近全量失败时保留旧基线，部分运行不更新基线；
- 多目标/空选/禁用目标的运行参数校验；
- JaCoCo 逐行三色状态、调用链嵌套树、方法范围源码与 `lineDetails`；
- 未覆盖方法建议、补充用例草稿生成与按运行+方法幂等；
- 旧报告缺少 `lineStatuses` 时按 `coveredLines` 兜底，子方法代码仍有绿/红状态，不再出现“只有第一层级有颜色”；
- 方法状态改为按方法范围内行状态汇总：`products` 同时有绿/黄/红行时节点显示“部分覆盖”；`applySort` 方法计数未覆盖时方法体不再显示绿色；
- 补充用例幂等提示：已生成过 `applySort` 草稿后，建议接口返回 `canGenerate=false`、`pendingCount=0`、`existingCount=1`，前端显示“补充用例已生成，不重复创建”，不再出现“已生成 0 条”；
- 调用图支持字段变量接收者：`private final ProductService productService;` 上的 `productService.page(...)` 现在解析为 `ProductService#page`；重扫真实仓库后，`ProductController#page` 链路由 1/3 扩展为 1/9，并出现 `ProductService#page`、`ProductService#enrichList` 等节点；
- 概览接口用当前调用图重算最新运行的接口链路，避免运行快照仍显示旧 1/3、检查器显示新 1/9 的不一致；
- 启动清理增加 15 分钟宽限期，避免后端守护进程重启时误杀正在运行的隔离容器；Docker 依赖测试全量回归通过。

### 前端检查

```bash
pnpm exec tsc --noEmit
pnpm test
pnpm build
```

结果：

- `tsc` 通过；
- `pnpm test`：5 个测试文件、45 个测试全部通过；
- `pnpm build`：构建成功（仅保留既有的大 chunk 警告）。

### 覆盖率页面（浏览器走查）

使用本地 Chrome headless + Playwright 连接 `http://127.0.0.1:8443`，以管理员登录后走查：

- 页面加载：`/project/ecommerce/api/coverage`，显示工程覆盖率、Docker 可用、隔离服务与运行记录；
- 隔离服务编辑弹窗：启动命令、服务环境变量、临时数据依赖均可见；
- 通过接口用例页勾选用例 → “覆盖率运行”入口打开运行弹窗 → 确认部分运行，实际创建并完成 `CVR-9YXN0O`；
- 运行弹窗隔离服务改为 id/value 选择：在“UI 验证服务”和“真实后端隔离验证”之间切换后，`targetId` 正确、确认运行按钮可点（截图 `/tmp/coverage-ui-runmodal-select.png`）；
- 运行记录显示全量/部分、状态、构建耗时、清理状态；
- 接口覆盖表显示 `GET /hello`、链路 1/1、已覆盖；服务筛选与“只看未覆盖”可用；
- 调用链抽屉显示 `app.py::health`，点击节点打开源码抽屉并显示覆盖行；
- 执行记录抽屉显示“代码覆盖率”区块：部分、71.4%、66.7%、1/1（通过代理把报告列表限制为单用例，避免既有 43MB 执行记录响应）；
- 检查器：嵌套调用链树显示 5/6、`applySort` 未覆盖；点击方法只显示 65–71 行；绿色/黄色/红色逐行状态和行首文字；覆盖建议高亮；点击生成后创建 `TC-1722` 草稿，重复点击按运行+方法幂等；
- 点击第二层 `CatalogReadService#productPage` 后，方法代码按旧报告兜底显示红/绿状态，验证子层级不再丢失颜色；
- 截图：`/tmp/coverage-ui-page-after.png`、`/tmp/coverage-ui-target-modal2.png`、`/tmp/coverage-ui-inspector.png`、`/tmp/coverage-ui-inspector-generated.png`、`/tmp/coverage-ui-child-source.png`、`/tmp/coverage-ui-method-consistency.png`、`/tmp/coverage-ui-applysort-source.png`、`/tmp/coverage-ui-idempotent.png`、`/tmp/coverage-ui-product-service-chain.png`、`/tmp/coverage-ui-report-drawer3.png`。

### 真实业务仓库验收

使用真实 `shang-pivot` Java 后端（已构建 jar 与各模块 class 的临时副本 `/tmp/shang-coverage-repo`）完成：

- PostgreSQL（Flyway 迁移）+ Redis 临时依赖启动；
- Java 服务在隔离容器启动，JaCoCo agent 注入；
- 部分运行 `CVR-10R9LM`：`GET /api/products` 通过，链路 6/6，源码覆盖行可见；
- 全量运行 `CVR-F2JNK6`（独立测试项目，全部用例 1 条）：行覆盖 273/3221、方法覆盖 77/478，写入工程基线；
- 运行结束后 `docker ps -a`、network、volume 均无覆盖率标签残留。

## 限制与边界

- **真实业务验收使用已构建 jar 与 class 的副本**：没有重新执行 Maven 构建，验收的是真实业务代码与启动链路，不是构建流水线。
- **Docker 网络边界**：因 Docker `--internal` 会阻止宿主端口映射，平台使用独立 bridge 网络（非宿主网络、非生产网络），未实现额外的出网限制代理。
- **Java/Kafka 镜像**：通过本地镜像加速源获取并打回标准标签；换环境需要预加载 `eclipse-temurin:21-jdk`、`apache/kafka:3.8.0`。
- **UI 走查为浏览器自动化**：使用 headless Chrome 完成页面与交互验证，不是人工目视评审；截图保留在 `/tmp`。
- **P0 单服务限制**：一次运行只启动一个业务服务；多服务链路覆盖不在本次范围。
- 本机安装/升级了测试依赖 `pymysql`、`langgraph`、`pytest-cov`、`coverage`；仓库依赖文件新增 `pymysql`。
- 未提交 Git；工作树中的实现与测试文件保持可审查状态。

## 结论

P0 的 52 项任务均已实现并完成对应验证：Python/Java 隔离运行、五类临时依赖、MySQL 方言、全量/部分基线、取消/失败清理、编排与重跑入口、接口链路/源码、浏览器 UI 走查和真实 shang-pivot 后端验收。限制项见上节，均不阻塞本次 P0 功能验收。
