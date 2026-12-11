# Design

## Context

- 现有接口数据分三层：`trace_apis`（SQL，代码扫描与部分规范/需求来源，带 `source`、`spec_ref`、`status=active/stale`）、`apiDefs`（JSON store，接口管理页读取）、以及即将新增的规范解析结果。
- `POST /api-defs/sync-trace` 目前按 `(method, path)` 判断已存在即跳过，扫描后的摘要、服务归属、契约变化不会回流，扫描消失也不会反映。
- `testCases` 是 JSON store，现有 `source` 字符串只记录来源名称；生成逻辑分散在 `api_case_gen`（契约）与 `requirement_case_gen`（需求挖掘），幂等键是「需求 + 类型 + 标题」。
- 执行结果写在 `reports` store，字段以套件报告为中心；单条用例运行只回写 `lastRun`，没有独立执行记录。
- 前端菜单 `src/config/menu.ts` 的 `api` 页签当前为：接口管理、接口用例、调试面板、套件与定时任务、执行报告。

## Goals / Non-Goals

**Goals:**

- 一条接口只出现一次，多个来源以证据形式挂在同一条记录上。
- 同步可预览、可回滚、不覆盖人工修改；失效接口可见但不删除。
- 用例能说明「基于哪几层证据生成」，重复生成不产生重复用例，源变更可被发现。
- 阶段一交付可独立使用：规范上传 → 台账合并 → 端点用例树/详情 → 套件执行 → 执行记录。

**Non-Goals:**

- 不把 `trace_apis` 改造成多来源宽表；不迁移追溯图谱的数据模型。
- 不在阶段一实现需求 + 代码、代码逆向需求、功能用例同步与三方联合生成。
- 不实现场景编排与智能场景生成；不引入第三方拖拽/表格库。
- 不做规范格式的完整兼容（Postman/RAML/Blueprint 阶段一只做上传与明确的「暂不支持解析」提示）。

## Decisions

### D1 分层：`apiDefs` 作为合并台账，`trace_apis` 与 `apiSpecs` 作为证据源

**选择**：`trace_apis` 保持代码扫描事实表；新增 `apiSpecs` 保存规范资产与解析出的端点；`apiDefs` 作为 UI 读取的合并台账，记录 `sources[]` 与合并后的契约快照。规范解析不写 `trace_apis`。

**理由**：直接改 `trace_apis` 会牵动图谱、义务、需求挖掘等多处，且其唯一约束 `(project, method, path)` 与单值 `source/spec_ref` 无法表达多来源。把合并放在 `apiDefs` 风险最低，旧读路径不受影响。

**备选**：让 `trace_apis` 成为唯一台账并在其上扩展 JSON 来源数组——改动面大，回滚困难，暂不选。

### D2 接口身份归一

**选择**：`endpoint_key(method, path)`：方法大写；去掉 scheme/host/query/hash；合并重复斜杠；`{id}`、`:id`、`<id>` 统一为 `{}`；去掉尾部斜杠（根路径除外）。规范、扫描、手工、用例指纹全部使用同一函数。

**理由**：代码注解、OpenAPI、手工输入对路径参数的写法不同，不归一会制造重复记录。

**边界**：服务作为属性而非身份的一部分；同一路径命中多个服务时记录 `services[]` 并在 UI 标「多服务」，不拆分记录。

### D3 字段级合并与人工锁定

**选择**：

| 字段 | 优先级 |
|---|---|
| 是否存在、服务归属、鉴权 | 代码扫描 > 规范 > 需求 > 人工 |
| 请求/响应契约 | 规范 > 代码扫描 > 需求 |
| 名称/摘要/描述 | 规范 > 需求 > 人工 > 代码扫描 |
| 状态 | 人工 > 扫描 |

人工编辑的字段进入 `lockedFields`，自动同步跳过；同一字段来源不一致且非空时标记「契约冲突」，保留双方值供人工选择。

**理由**：代码回答「实际是什么」，规范回答「声明是什么」，用途不同，不能一律按写入顺序覆盖。

### D4 同步两段式

**选择**：`POST /api-defs/sync-preview` 只计算差异（created/updated/stale/conflict/unchanged）；`POST /api-defs/sync-apply` 按策略写入。策略为 `add_only`、`merge_contract`、`apply_all`。原 `POST /api-defs/sync-trace` 改为「预览 + 默认 add_only 应用」的兼容入口，返回变更摘要。

**理由**：用户需要先看到影响面再决定；默认只补新增最安全，符合「不覆盖人工」的约束。

### D5 规范资产异步解析

**选择**：`apiSpecs` 文档保存文件名、大小、类型、状态、错误、端点清单与版本；上传走 multipart，落库后由 `task_runner` 异步解析，前端轮询列表。阶段一实际解析 OpenAPI 3.x 与 Swagger 2.0 的 JSON/YAML；其他类型接受上传但状态置「处理失败」，原因写「暂不支持该类型解析」。

**理由**：解析大规范可能耗时，必须走任务而不是阻塞请求；如实标注不支持比假装成功更可靠。

**权衡**：规范端点暂不进入追溯图谱，因此没有代码证据的规范端点不会产生测试义务；UI 明确显示「无代码证据」。

### D6 用例来源证据与指纹

**选择**：`TestCase` 增加 `origin`、`basis[]`、`sourceRefs[]`（含 `version`）、`evidence`（triangulated/dual/single）、`fingerprint`、`sync{state, changedLayers, sourceVersion}`。指纹为 `sha1(endpointKey + intent + 规范化后的断言签名)`，不包含标题。

**理由**：标题与措辞会变，接口、意图、断言才是用例的实质；按指纹去重才能让多来源合并不产生副本。

**迁移**：读取时惰性回填：`source` 映射到 `origin`，`relatedApi` 生成 `sourceRefs[0]`，缺失指纹即时计算并写回。

### D7 阶段一只开放「接口文档」来源

**选择**：生成入口增加 `basis` 参数；规范端点通过适配器转换成 `api_case_gen` 需要的契约形态（`request_schema` / `response_schema` / `auth_requirement`），复用既有断言分层。生成前返回证据完整性：需求关联、代码契约、文档证据，缺层明确降级。

**理由**：复用现有生成器比另写一套稳定；先把文档来源和证据模型跑通，后续来源只需扩展 `basis` 与入口。

### D8 同步不覆盖已评审/人工用例

**选择**：来源版本变化时只标记 `sync.state=outdated`；`sync-preview` 给出字段级差异；应用策略默认「仅追加缺失断言」。已评审用例不原地修改，复制为带 `revisionOf` 的草稿；人工修改或锁定字段标记冲突，交人工选择。

**理由**：测试用例一旦评审通过就是资产，自动改写会让评审失效。

### D9 前端页面拆分与组件复用

**选择**：菜单新增「接口规范」，执行报告更名「执行记录」。接口用例页按 AITS 的「接口为中心」布局重构：左侧 `ApiCaseTree` 只渲染「模块 → 接口」两级，右侧 `ApiEndpointCases` 展示选中接口下的全部用例卡片；编辑走宽幅单页 `ApiCaseEditorModal`，拆为 `CaseBasicInfoSection` / `CaseStepsSection` / `CaseChecksSection`：基本信息、用例步骤（自然语言 / 请求参数）与校验点（请求结果 / 数据库 / Redis / MQ）同页展示，并显示最近一次实际结果；测试脚本仅后端保存，不在页面暴露。运行结果走 `ApiCaseRunModal`；批量操作保留 `ApiCaseBatchBar`，统计抽为 `ApiCaseStats`。另新增 `ApiSpecs`、`SourceBadges`、`SyncPreviewModal`、`ExecutionDetailDrawer`。左右分栏用 flex。

**理由**：贴合 AITS 的「接口与用例一对多」心智，同时满足单文件 ≤300 行；不引入第三方 UI 与拖拽库；运行与编辑分离，避免详情面板过重。

### D10 执行记录复用 `reports` 并向后兼容

**选择**：`reports` 记录增加 `executionType`（单用例/场景/套件）、`trigger`（手动/计划任务/API 调用/Jenkins/CI）、`status`、`startedAt`、`durationMs`、`targetName`；`details[]` 补充请求、响应与断言结果。单条用例运行生成一条 `executionType=单用例` 的记录。旧记录在读取时补默认值。

**理由**：新建集合会让报告、缺陷草稿、AI 归因三处都要迁移；扩展字段成本更低。

### D11 套件扩展保持默认行为

**选择**：`suites` 增加 `description`、`tags`、`status`、`caseIds`、`updatedAt`；`caseIds` 缺省时仍执行项目内全部 API 用例，避免旧套件行为变化。执行参数（环境、超时、重试）放入任务 payload，逐用例应用。

### D12 惰性回填，不做破坏性迁移

**选择**：接口台账与用例来源均在列表读取时按项目惰性回填，幂等写入；不写一次性迁移脚本，不删旧字段。

**回滚**：新增字段被旧代码忽略；移除菜单页签与前端入口即可回到旧行为。

## Risks / Trade-offs

- **[路径归一误合并]** → 服务作为独立属性保留；多服务同路径标「多服务」并可人工拆分；归一函数有单测覆盖。
- **[规范端点没有代码证据，义务覆盖偏低]** → UI 明确显示「无代码证据」，不把缺失当成失败；后续可将规范端点投影进 `trace_apis`。
- **[异步解析状态竞态]** → 状态写入以任务终态为准；前端轮询 + 刷新按钮，失败保留原因。
- **[单用例运行产生大量执行记录]** → 列表支持按类型筛选与批量删除；后续可加保留策略。
- **[指纹对人工改写断言敏感]** → 人工修改后 `manualEdited=true`，指纹不再用于自动合并，只用于提示疑似重复。
- **[旧 `sync-trace` 调用方依赖返回结构]** → 保留字段名并新增计数，返回结构只增不改。

## Migration Plan

1. 后端先上线字段与惰性回填；旧接口返回结构保持兼容。
2. 前端先上「接口规范」与来源/契约列，再切换用例页与执行记录。
3. 数据无需停机迁移；回滚只需回退前端路由与菜单。
4. 回归检查：`pnpm exec tsc --noEmit`、后端 `pytest`、现有 API 测试页面手动走查。

## Open Questions

- Postman Collection、RAML、API Blueprint 的解析优先级，待阶段二按实际使用频率决定。
- 规范端点的测试义务是否需要投影到 `trace_apis`，待观察规范-only 项目的使用情况。
