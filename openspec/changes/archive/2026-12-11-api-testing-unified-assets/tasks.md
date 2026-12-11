# Tasks

## 1. 后端：接口身份与合并台账

- [x] 1.1 新增 `backend/app/api_assets.py`：实现 `endpoint_key(method, path)` 归一（大小写、query、斜杠、`{id}`/`:id`/`<id>`）与 `merge_endpoint(existing, incoming, policy)` 字段级合并；验证：`backend/tests/test_api_assets.py` 覆盖四种路径写法归一、服务优先、规范契约优先、锁定字段不覆盖
- [x] 1.2 扩展 `apiDefs` 记录：写入 `sources[]`、`contractSource`、`contractUpdatedAt`、`services[]`、`stale`、`lockedFields`；在列表读取时惰性回填旧记录（`source` 字符串转 `sources`，按 `traceId` 或 `method+path` 关联扫描证据）；验证：旧数据读取后字段完整，重复回填幂等
- [x] 1.3 新增 `POST /api-defs/sync-preview` 与 `POST /api-defs/sync-apply`：返回 created/updated/stale/conflict/unchanged 与字段差异，支持 `add_only`/`merge_contract`/`apply_all`；验证：`backend/tests/test_api_assets.py` 覆盖四种状态与三种策略
- [x] 1.4 重写 `POST /api-defs/sync-trace` 为「预览 + 默认 add_only 应用」兼容入口，返回结构保留旧字段并新增计数；验证：旧字段仍存在，重复同步不新增记录
- [x] 1.5 修改 `POST /api-defs/import` 与 `POST /api-defs`：统一走 `merge_endpoint`，已存在接口合并来源而不是跳过；验证：同一 YAML 导入两次，接口数量不变、来源证据不重复

## 2. 后端：接口规范资产

- [x] 2.1 新增 `apiSpecs` 集合与 `POST /api-specs`（multipart）、`GET /api-specs`、`GET /api-specs/{id}`、`DELETE /api-specs/{id}`：校验扩展名 `.json/.yaml/.yml` 与 10MB 上限，保存文件名/大小/类型/状态；验证：`backend/tests/test_api_specs.py` 覆盖非法扩展名、超限、删除
- [x] 2.2 解析任务接入 `task_runner`：解析 OpenAPI 3.x 与 Swagger 2.0 的 JSON/YAML，状态按「待处理 → 处理中 → 处理完成/处理失败」更新，失败写原因；其他类型明确返回「暂不支持该类型解析」；验证：单测覆盖成功、格式错误、不支持类型三种终态
- [x] 2.3 解析完成后把端点写入 `apiSpecs.endpoints`，并通过 `merge_endpoint` 合并进 `apiDefs`（来源 SPEC、契约快照、规范版本）；验证：同一规范重复解析不产生重复接口，台账来源列出现「规范」证据
- [x] 2.4 新增 `POST /api-specs/{id}/generate-cases`：从规范端点生成用例草稿，复用用例来源逻辑；验证：单测覆盖端点选择、重复指纹跳过、证据强度为「单方」

## 3. 后端：用例来源与文档生成

- [x] 3.1 扩展 `TestCase` 字段并惰性回填：`origin`、`basis[]`、`sourceRefs[]`、`evidence`、`fingerprint`、`sync{state, changedLayers, sourceVersion}`、`manualEdited`、`lockedFields`、`revisionOf`；验证：旧用例读取后来源字段完整，指纹稳定（同输入两次一致）
- [x] 3.2 新增 `backend/app/case_origin.py`：指纹计算（接口 + 意图 + 规范化断言）、证据完整性检查（需求/代码/文档）、规范端点适配成 `api_case_gen` 契约形态、生成预检与去重；验证：`backend/tests/test_case_origin.py` 覆盖同指纹合并、标题变化不重复、意图不同保留两条
- [x] 3.3 扩展 `POST /api-defs/generate-cases` 支持 `basis` 与 `specId`，新增 `POST /testcases/generate-preview`（dry-run 返回新增/跳过/疑似重复）；验证：文档来源生成带 `origin=api_spec`、`evidence=single`，重复调用不新增
- [x] 3.4 新增 `POST /testcases/sync-preview` 与 `POST /testcases/sync-apply`：按来源版本标记 outdated，默认「仅追加缺失断言」；已评审用例生成 `revisionOf` 草稿，人工修改标记 conflict；验证：单测覆盖 outdated、conflict、approved 转草稿、manual 不动
- [x] 3.5 扩展 `run_case`：支持用例自带的 `requestBody`、`requestHeaders`、`requestQuery` 覆盖契约构造；验证：单测覆盖有/无 requestBody 两条路径，旧用例行为不变

## 4. 后端：套件与执行记录

- [x] 4.1 扩展 `suites`：`description`、`tags`、`status`、`caseIds`、`updatedAt`；新增 `PATCH /api-suites/{id}`、`DELETE /api-suites/{id}`、`POST /api-suites/batch-delete`；验证：`backend/tests/test_api_execution.py` 覆盖编辑、批量删除、`caseIds` 为空时仍执行全部 API 用例
- [x] 4.2 执行套件接受 `env`、`timeoutSeconds`、`retries` 参数并逐用例应用；验证：单测用 fake runner 断言超时与重试次数
- [x] 4.3 扩展 `reports`：`executionType`、`trigger`、`status`、`startedAt`、`durationMs`、`targetName`，`details[]` 增加请求/响应/断言；单条用例运行写入独立执行记录；验证：单用例运行后列表出现 `executionType=单用例` 记录，旧报告读取补默认值
- [x] 4.4 新增 `POST /api-reports/batch-delete` 与列表查询参数（`executionType/status/trigger/from/to`）；验证：单测覆盖筛选与批量删除

## 5. 前端：类型与路由

- [x] 5.1 `src/api/types.ts` 增加 `ApiSourceRef`、`ApiSpec`、`ApiSpecEndpoint`、`ApiContract`、`TestCaseOrigin`、`CaseBasis`、`CaseSyncState`、`CaseSourceRef`、`ApiExecution` 等类型；`src/api/api-test.ts` 增加规范、同步预览、用例同步、套件编辑、执行记录接口；验证：`pnpm exec tsc --noEmit` 通过
- [x] 5.2 `src/config/menu.ts` 的 `api` 页签新增「接口规范」、把「执行报告」改为「执行记录」；`src/router.tsx` 注册 `api/specs`；验证：侧栏可见，刷新后面包屑正确

## 6. 前端：接口规范页

- [x] 6.1 新增 `src/pages/project/ApiSpecs.tsx`（≤300 行）：卡片列表（名称/类型/端点数/创建时间/状态）、搜索、刷新；验证：页面在空态与有数据时均正常展示
- [x] 6.2 新增上传弹窗组件（名称/描述/类型/拖拽或点击上传/10MB 提示），提交后展示「处理中」并轮询刷新；验证：上传成功后状态从处理中变为处理完成，失败展示原因
- [x] 6.3 新增规范详情抽屉：端点清单、合并状态（新增/已存在）、按端点生成用例、删除确认；验证：生成后提示新增数量，重复生成提示跳过

## 7. 前端：接口管理来源与同步

- [x] 7.1 `ApiManage.tsx` 增加「来源」「契约」列与来源筛选、`stale` 标记「可能已删除」；新增来源详情抽屉；验证：多来源接口显示多个徽标，失效接口可筛选
- [x] 7.2 新增 `src/pages/project/api/SyncPreviewModal.tsx`：展示新增/更新/失效/冲突/未变化数量与字段差异，支持三种策略与「应用」；验证：应用后列表刷新，人工锁定字段保持不变

## 8. 前端：端点用例工作台

- [x] 8.1 重构接口用例页为 AITS 式「左侧接口树 + 右侧该接口全部用例」：`ApiCaseStats`、`ApiCaseTree`（模块→接口两级、搜索、类型筛选、展开/折叠、数量）、`ApiEndpointCases`（接口头、查看接口详情、AI 生成、新增、用例卡片）；验证：点击接口后右侧用例数量与树中数量一致
- [x] 8.2 新增 `ApiCaseEditorModal` 与 `ApiCaseRunModal`：宽幅单页展示「基本信息 + 用例步骤（自然语言/请求参数）+ 校验点（请求结果/数据库/Redis/MQ）」，并显示最近一次实际结果；测试脚本不在页面暴露；运行结果展示状态码、耗时、响应体、断言结果；验证：保存后卡片更新，失败断言标红
- [x] 8.3 新增 `ApiCaseBatchBar`：勾选后显示「已选 N / 一键编排为场景 / 加入测试套件 / 批量复制 / 批量删除 / 取消」；验证：批量加入套件后套件用例数更新
- [x] 8.4 删除旧「按接口聚合」组件与不再使用的展开逻辑，保留统计指标；验证：`rg "ApiCaseGroups" src` 无残留，页面无死代码

## 9. 前端：套件与执行记录

- [x] 9.1 升级 `ApiSuites.tsx`：描述/标签/状态/用例数量/创建时间列，新建/编辑/编辑用例/立即执行/批量删除；执行弹窗含环境、超时、重试；验证：编辑用例后数量更新，执行弹窗参数生效
- [x] 9.2 升级 `ApiReports.tsx` 为执行记录：四项指标（总执行/成功/失败/成功率）、类型/状态/触发方式/时间范围筛选、批量删除、展开逐条请求响应断言；保留失败聚类、三分法、AI 归因；验证：筛选结果正确，展开可见请求与断言

## 10. 集成检查

- [x] 10.1 `pnpm exec tsc --noEmit` 与 `pnpm build` 通过；验证：命令退出码为 0
- [x] 10.2 后端 `pytest backend/tests/test_api_assets.py backend/tests/test_api_specs.py backend/tests/test_case_origin.py backend/tests/test_api_execution.py` 通过；验证：无失败、无错误
- [x] 10.3 端到端走查（`liushu@corp.com`）：上传规范 → 合并台账 → 生成端点用例 → 加入套件执行 → 执行记录展开；验证：每一步有可见结果，旧调试面板与失败归因不受影响
- [x] 10.4 规范走查：无 emoji 图标、无第三方 UI 库、单文件 ≤300 行、文案中文、状态色复用 `Tag` 语义色；验证：人工走查并记录结论
- [x] 10.5 更新 `docs/前端模块清单.md` 的 API 测试行与 `docs/技术方案.md` 的接口资产说明；验证：文档描述与菜单/接口一致

## 11. 补充：中间件校验点

- [x] 11.1 用例编辑新增「中间件校验」页签：数据库只读 SQL（`dbCheck`）+ Redis/MQ 检查点（目标/命令/期望值/启用/必检），随用例持久化；验证：保存后重新打开仍在，卡片显示校验数量
- [x] 11.2 运行评审接入中间件真实执行：Redis（RESP：GET/HGET/TTL/EXISTS）与 RabbitMQ/Kafka（存在/数量/消费一条）按环境台账连接执行，失败判「不符」、未配置/客户端缺失标记「未执行」、必检未接入降级「无法执行」；运行结果与执行记录展示协议层/落库/Redis/MQ 分层结论；验证：`backend/tests/test_middleware_check.py` 与真实 Redis/RabbitMQ 端到端运行通过

## 12. 用例编辑与执行记录打磨

- [x] 12.1 用例编辑改为请求参数单页：移除自然语言步骤，打开时按真实样本填充查询串/请求体；功能用例转 API 时由后端从步骤识别接口与参数；验证：`/api-defs/sample` 填充生效，`derive_request_from_steps` 单测通过
- [x] 12.2 列表接口 DB 校验按「表结构 + 入参」构造同一页 SQL：`{{soft_delete}}`/`{{order_by}}`/`{{query_filters}}`/`{{query.page}}`/`{{query.size}}` 运行时展开，逐行比数量与字段；验证：`backend/tests/test_db_check_count.py` 通过，TC-1029 真实运行返回 5 行且 5 条记录字段一致
- [x] 12.3 响应体增加「格式化查看」弹窗；执行日志与「后台日志」可在用例编辑和执行记录中查看；验证：后端日志 tail 合并 `backend.log`/`backend-launchd.*`
- [x] 12.4 执行记录详情复用校验视图：DB 查询结果表、Redis/MQ、分层评审、执行日志、格式化响应；验证：单用例执行记录展开可见完整内容
- [x] 12.5 校验模块按需展示：无 DB SQL 不显示数据库区、无 Redis/MQ 检查点不显示中间件区，仅保留轻量添加入口；测试描述按断言/DB/中间件生成并自动修正通用文案；验证：TC-1029 描述更新为具体校验点，编辑页仅展示数据库校验

## Workflow follow-up

- 归档后在 `openspec/specs/api-testing/spec.md` 与 `openspec/specs/test-cases/spec.md` 核验 delta 合并结果。
- 归档前确认无旧「聚合视图」与旧「执行报告」入口残留。
