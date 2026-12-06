# ChatGPT 评审交接包（完整版）

> 版本：2026-12-05 18:30\
> 交接对象：ChatGPT（承接《测试平台设计》对话）\
> 交接目的：让评审方在不丢失上下文的前提下，对当前实现做逐条评审\
> 项目根目录：`/Users/imac/Desktop/AI_Studio/方案交互页面设计`\
> 运行地址：前端 `http://127.0.0.1:8443`，后端 `http://127.0.0.1:8000`

---

## 0. 给评审方的指令（先读这一节）

1. 本文件是**完整交接材料**，包含目标、已完成能力、实现逻辑、文档索引、验证结果和已知缺口。
2. 需要细节时，直接读取本文件第 7 节列出的文档与第 5 节列出的源码文件；所有路径均为本机绝对路径。
3. **本轮只做评审，不修改任何文件、不执行构建/测试命令、不部署**。
4. 输出必须覆盖本文件第 10 节的评审要求，按「问题编号 / 严重度 / 证据 / 影响 / 改进方案 / 优先级」逐条给出，最后给总体结论与建议的整改顺序。

---

## 1. 业务背景与目标

### 1.1 业务

- 用户运营一家教育培训/求职辅导业务，主打「真实 AI 项目实战 + 简历优化」，模式为「先就业后付费」。
- 正在建设一套 **FDE（Forward Deployed Engineer）实战训练营**：学员用 AI IDE 开发一个真实 App，同时用一套通用质量平台验证自己的交付质量，老师用同一平台评估学员的工程能力。
- 因此平台既是教学工具，也是可产品化的企业级质量平台原型。

### 1.2 ChatGPT 原方案的核心结论

原对话（share id `6b13dcbd-1b5c-83ec-8616-7131e4fca8e6`，标题《测试平台设计》）确定做「双体系协同」：

| 体系                | 方案要求                                                                                                                              |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| 体系一：AI App 开发     | 需求分析 → 产品设计 → 架构设计 → 前端 → 后端 → 数据 → 联调 → 部署交付，8 阶段，每阶段产出结构化产物（PRD、原型、OpenAPI、DB Schema 等）                                         |
| 体系二：通用 AI 测试与质量平台 | 独立于被测 App，10 类专业 Agent + 可复用 Skills + Tools，覆盖需求评审到质量治理                                                                           |
| 核心机制              | REQ → DES → API → TC → AUTO → RUN → BUG → QR 全链路追踪，多对多                                                                            |
| 技术架构              | 接入层 / 数据层 / 知识层 / Agent 层 / 执行层 / 治理层；FastAPI + React + PostgreSQL + pgvector + Redis + Playwright + Pytest + k6 + Docker Compose |
| 建设节奏              | V1 最小闭环（5 Agent）→ V2 诊断/评测/门禁 → V3 多项目/多模型/多租户/CI-CD                                                                              |

原方案还特别强调：

- Agent 负责决策与流程控制，Skill 是可复用专业能力，Tool 是实际执行动作。
- 质量平台必须独立于被测 App，不能只测试自己生成的代码。
- AI 判断不能成为唯一发布依据，必须「确定性规则 + AI 分析 + 人工审核」三层。
- 每个研发阶段要有质量门禁，未通过则退回上一阶段。

---

## 2. 当前系统形态

| 项    | 现状                                                                                                                                                                    |
| ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 前端   | React 18 + TypeScript + Vite，`src/pages` 下 138 个 `.tsx` 页面文件，路由见 `src/router.tsx`，菜单见 `src/config/menu.ts`                                                            |
| 后端   | FastAPI + SQLAlchemy 2.0 + PostgreSQL（默认 `127.0.0.1:55432/ai_test_platform`），`backend/app` 下 150 个 Python 模块，`backend/app/routers` 下 36 个文件（含 `__init__.py`，35 个路由模块） |
| 接口   | OpenAPI 实测 359 个 path                                                                                                                                                 |
| 执行器  | Playwright（WebUI 真实执行，中文步骤编译 + 共享浏览器池）、Pytest（真实单测运行与行覆盖率）、Appium/Maestro 适配层（App 自动化）                                                                                |
| 安全   | bandit 适配器 + 安全中心 + 安全设计评审 Skill                                                                                                                                      |
| 知识库  | 文档解析、分块、召回测试（`/api/v1/knowledge*`）                                                                                                                                    |
|  模型  | 全局模型供应商 / 路由规则 / 连接测试；支持本地 Ollama 辅助评审                                                                                                                                |
| 权限   | 登录、角色、项目成员、项目分配、审计日志                                                                                                                                                  |
| 部署   | 本地双进程（8000 + 8443）；`deploy/nginx.conf` 存在，未发现 Docker Compose                                                                                                          |
| 代码状态 | 分支 `ls_optimize`，最近提交 `bb412b3 add app相关`；工作区有未提交改动（质量工作台、技能市场合并、codex 额度等）                                                                                           |

启动方式（供复现，不要在本轮执行）：

```bash
cd backend && HOST=127.0.0.1 PORT=8000 ./start.sh
cd .. && FIGMA_DEV_SERVER_HOST=127.0.0.1 PORT=8443 pnpm dev
```

---

## 3. 已完成能力清单（按模块）

状态口径：✅ 已实现并有页面/接口；🟡 已实现但未达方案闭环；❌ 未实现。

### 3.1 质量平台：10 个专业 Agent（✅ 10/10）

实现位置：`backend/app/agent_registry_data.py`、`backend/app/agent_registry.py`、`backend/app/routers/core.py`（`/api/v1/agents`）。

| #  | Agent  | 职责                        | 绑定 Skills |
| -- | ------ | ------------------------- | --------- |
| 01 | 需求评审   | 完整性、歧义、业务规则、验收标准          | 4         |
| 02 | 产品设计评审 | 页面结构、交互流程、UI 一致性、体验       | 4         |
| 03 | 架构评审   | 架构、数据库、API 契约、安全设计        | 4         |
| 04 | 测试分析   | 测试范围、等价类、边界值、判定表          | 4         |
| 05 | 用例生成   | 正向用例、负向用例、测试数据            | 3         |
| 06 | 自动化脚本  | API 脚本、Playwright 脚本、脚本评审 | 3         |
| 07 | 执行诊断   | 失败分类、波动分析、根因分析            | 3         |
| 08 | AI 评测  | Prompt、RAG、Agent 轨迹       | 3         |
| 09 | 安全与性能  | 安全设计检查、性能摘要阈值             | 1（另绑工具）   |
| 10 | 质量治理   | 缺陷风险、质量报告、发布就绪            | 3         |

实测 `/api/v1/agents` 返回 10 项，`/api/v1/quality/catalog` 返回 `agents=10`。

### 3.2 质量平台：Skills 体系（✅ 33 个，超出原定 30）

实现位置：`backend/app/quality/skills/*/skill.json`、`SKILL.md`、`input.schema.json`、`cases.json`；加载器 `backend/app/quality/engine.py`。

- 质量目录实测 **33 个 Skills**，按 Agent 分布：需求 5、设计 4、架构 3、分析 4、用例 4、自动化 3、执行 3、评测 3、安全性能 1、治理 3。
- 通用技能列表 `/api/v1/skills?kind=Skill` 实测 **25 项**（20 项质量技能 + 5 项种子技能）。
- Hub 设计包 `/api/v1/hub/skills` **6 个**。
- 每个 Skill 都有：输入 JSON Schema、输出公共 Schema（`quality/skills/output.schema.json`）、正例/反例（`cases.json`）、执行指南（`SKILL.md`）、版本号。
- 技能可跨 Agent 复用，市场入口由 `backend/app/quality/market.py` 暴露。

已实现的代表能力：

- 需求：完整性、歧义、业务规则、验收标准、需求组合评审。
- 设计：页面结构、交互流程、UI 一致性、产品体验。
- 架构：架构评审、数据库设计、API 契约、安全设计。
- 分析：测试范围、等价类、边界值、判定表。
- 用例：正向用例、负向用例、测试数据、用例集组合。
- 自动化：API 脚本、Playwright 脚本、自动化代码评审。
- 诊断：失败分类、波动分析、根因分析。
- 评测：Prompt 评测、RAG 评测、Agent 评测。
- 治理：缺陷风险、质量报告、发布门禁。

### 3.3 质量工作台（✅ 主体完成）

实现位置：`backend/app/routers/quality.py`、`backend/app/quality/*`、`src/pages/project/Quality.tsx`、`src/pages/project/quality/*`。

- 四个页签：Agent 工作台、证据库、任务与审批、Skills 目录。
- 证据库：文本/Markdown/JSON/XML 上传；需求、设计、API 快照；JUnit 转换；性能摘要归一。
- 任务：选择 Agent + Skill + 输入 → 执行 → 产出 findings/artifacts → 进入原任务历史。
- 审批：执行结论与人工审批分开记录；审批人取自当前账号，保留意见与时间。
- 发布门禁：引用一份已审批质量报告 + 一份已审批缺陷风险任务，再检查通过率与开放关键缺陷。
- 证据与结果按项目隔离（`X-Project-Id`）。

接口：`/api/v1/quality/catalog`、`workspace`、`target`、`sources`、`evidence`、`runs`、`runs/{key}/review`。

### 3.4 全链路追踪（🟡 主体完成）

实现位置：`backend/app/trace_models.py`、`linkage.py`、`linkage_ops.py`、`panorama.py`、`topology.py`、`impact.py`、`callgraph.py`、`py_graph.py`；前端 `src/pages/project/Trace*.tsx`、`src/pages/project/trace/*`。

已具备：

- 需求列表/详情/规范化导入/PRD 文档/需求质量评估。
- 原型编辑与渲染、需求内原型区块、页面结构评审。
- 接口管理、OpenAPI 生成、API 契约评审、接口用例。
- 用例列表/生成/评审/去重/页面绑定。
- WebUI 脚本、API 用例脚本、Playwright 生成、App UI Flow。
- WebUI/API/App/单测执行记录与报告。
- 缺陷管理、失败聚类、根因分析。
- 质量报告、发布门禁、版本对比、覆盖率趋势。
- 全景矩阵、系统拓扑、图谱画布、调用链、变更影响、星图。

缺口：官方清单仍把「版本化质量链路（需求-用例-脚本-执行-缺陷-发布版本贯通、覆盖率/版本差异/回归影响）」列为 P1。

### 3.5 技能市场与 Skill Hub（✅ 生命周期完成）

实现位置：`backend/app/routers/skill_hub.py`、`market_registry.py`、`external_market.py`、`skillmd.py`；前端 `src/pages/global/SkillMarket.tsx`、`Skills.tsx`、`McpMarket.tsx`、`Agents.tsx`、`BuiltinSkills.tsx`。

- 上传、版本、tag（beta/stable/archived）、回滚、软/硬下架、重新上架、订阅、安装、反馈。
- 外部市场注册中心：注册、同步、同步日志、外部目录导入。
- 安全扫描卡点：发布前扫描，按风险等级阻断/豁免（与 `security_center` 联动）。
- 市场首页默认展示「可在项目中运行」的技能；下载/导入/发布收进「技能包与发布管理」。
- 技能合并：30 个质量技能收敛为 24 个项目执行入口；边界值/等价类/判定表/测试范围合并为「正反向用例设计 v2.0」。
- 市场入口可带项目与 Skill 跳转到质量工作台执行。

### 3.6 自动化执行（✅ WebUI/API/单测，🟡 App）

实现位置：`backend/app/ui_executor.py`、`ui_step_compiler.py`、`ui_batch_runner.py`、`ui_page_objects.py`、`api_case_script.py`、`case_runner.py`、`test_runner.py`、`app_executor.py`、`app_maestro_executor.py`、`app_step_compiler.py`。

- WebUI：中文步骤编译、共享浏览器池、Playwright 真实执行、步骤截图、批次详情。
- API：接口管理、用例、调试面板、套件与定时任务、执行报告。
- 单测：pytest 真实运行、行覆盖率、调用图探针。
- App：设备管理、UI Flow 编排、Maestro/Appium 适配、执行记录、治理看板。
- 失败诊断：失败分类、失败聚类、根因候选、波动检查。

### 3.7 安全与质量治理（✅ 基础能力，🟡 深度）

实现位置：`backend/app/security.py`、`security_scanner.py`、`security_tools.py`、`backend/app/routers/security.py`、`security_center.py`；前端 `src/pages/global/SecurityCenter.tsx`、`src/pages/project/TraceSecurity.tsx`。

- bandit 安全扫描、统一扫描任务、扫描报告、风险等级。
- 安全设计评审 Skill、越权/认证检查项。
- 质量治理：缺陷风险、质量报告、发布就绪检查、人工审批、发布门禁。

缺口：性能仅支持导入 k6 自定义摘要 JSON 做阈值检查，未内置 k6 执行；AI 评测仍是规则核对，未接真实模型运行与校准。

### 3.8 知识库与 AI 辅助（✅ 基础，🟡 深度）

实现位置：`backend/app/kb.py`、`backend/app/routers/`（knowledge 相关）、`src/pages/project/KnowledgeList.tsx`、`Documents.tsx`、`Recall.tsx`、`LearningCenter.tsx`。

- 知识库列表、文档管理、解析、分块、召回测试。
- 本地 Ollama 辅助需求/设计评审（可选，按任务启用）。
- AI 对话助手、工作流编排器页面。

缺口：未使用 pgvector/Qdrant；向量检索能力与方案中的「知识层」不完全一致。

### 3.9 项目、团队、权限、模型（✅）

实现位置：`backend/app/routers/projects.py`、`core.py`、`admin.py`、`auth.py`；前端 `src/pages/global/Team*.tsx`、`src/pages/admin/*`、`src/pages/project/Overview.tsx`。

- 多项目切换、项目创建、项目成员、角色权限、项目分配。
- 登录、刷新、邀请、审计日志。
- 全局模型供应商、模型路由规则、连接测试；个人模型配置。
- 订阅额度页面（`SubscriptionQuota.tsx`）、Codex 额度接口（`codex_quota.py`）。

### 3.10 流程规范与工作流（✅ 基础）

实现位置：`backend/app/routers/flow_specs.py`、`orchestrator.py`、`pipeline.py`、`task_runner.py`；前端 `src/pages/project/FlowTemplates.tsx`、`FlowRuns.tsx`、`FlowDashboard.tsx`、`Workflow.tsx`。

- 流程模板 CRUD、L1/L2/L3 分级、运行、人工干预、规则反馈、体系看板。
- 导入流水线：创建、恢复、跳过。
- 任务调度与后台执行（`task_runner.py`、`scheduler.py`）。

### 3.11 其他交付物（本线程）

| 交付物            | 位置                                              | 状态                |
| -------------- | ----------------------------------------------- | ----------------- |
| Mac 窗口录制 Skill | `~/.workbuddy/skills/mac-window-demo-recorder/` | ✅ 已创建并实测          |
| 演示视频包装 Skill   | `~/.workbuddy/skills/demo-video-packager/`      | ✅ 已创建并实测          |
| 录制成片           | `~/Desktop/UI自动化执行-录制-窗口版.mov`                  | ✅ 约 3 分钟、1350×868 |
| ChatGPT 方案落地清单 | `docs/ChatGPT方案落地清单.md`                         | ✅ 本次新增            |
| 本交接包           | `docs/ChatGPT评审交接包.md`                          | ✅ 本次新增            |

---

## 4. 关键实现逻辑（评审重点）

### 4.1 Agent / Skill / Tool 三层

- `agent_registry_data.py` 静态定义 10 个 Agent：`code/name/category/description/responsibilities/skills/tools/version/model_info/status/source`。
- `agent_registry.py` 负责落库与 id 生成；`/api/v1/agents` 返回注册表。
- `quality/engine.py` 加载每个 Skill 的 `skill.json`，校验输入 Schema，按 `tool` 字段分发到确定性 Python 函数（`text_review`、`boundary`、`decision_table`、`case_drafts`、`api_script`、`playwright_script`、`classify`、`root_cause`、`flaky`、`prompt_eval`、`rag_eval`、`agent_eval`、`defect_risk`、`quality_report`、`release_gate` 等）。
- `quality/engine.py::execute()` 统一产出 `{summary,status,findings,artifacts}`，并校验输出符合 `output.schema.json`。
- `combined_review` / `combined_cases` 支持多个原子 Skill 合并为一次执行（对应市场合并后的入口）。
- `skill_executor.py` 负责通用技能执行；`agent_tools.py` 提供 `doc_parse`、`rule_check` 等工具。

**需要评审的点**：目前 Agent 不是 LLM 决策，Skill 也不是模型调用，而是规则/模板函数；「AI 质量平台」的智能程度与方案预期有差距。规则命中可能出现误报/漏报，且 `text_review` 仅做正则匹配，不理解语义。

### 4.2 质量执行链路

1. 前端选项目 → `X-Project-Id`。
2. `/quality/catalog` 返回 Agent、Skills、输出 Schema、证据类型。
3. `/quality/sources` 登记被测应用地址/来源。
4. `/quality/evidence` 保存证据快照（文本/需求/设计/API/JUnit/性能摘要）。
5. `/quality/runs` 提交任务：Agent + Skill + 输入 + 证据 key + 上游任务 key。
6. 后端 `execute()` 校验输入 → 调 Tool → 产出 findings/artifacts → 校验输出 Schema → 落库。
7. `/quality/runs/{key}/review` 人工审批：通过/驳回 + 意见 + 审批人 + 时间。
8. 发布门禁 `release_gate` 读取已审批质量报告与缺陷风险任务，检查通过率、开放关键缺陷。

**需要评审的点**：证据快照与需求版本的绑定是否足够强；上游任务失败/缺失时是否阻断；审批权限与职责分离是否可审计；门禁是否可被绕过。

### 4.3 全链路追踪

- `trace_models.py` 定义需求、设计、API、用例、脚本、执行、缺陷、质量结论等实体及关系。
- `linkage.py` / `linkage_ops.py` 维护多对多关联；`panorama.py` 生成全景矩阵；`topology.py` 生成系统拓扑；`impact.py` 做变更影响；`callgraph.py` / `py_graph.py` 做 Python 调用图。
- 前端以「需求字段列」为入口，提供字段列表、全景矩阵、系统拓扑、图谱画布、变更影响、调用链、文件、热点、星图、安全扫描。

**需要评审的点**：关联是人工绑定还是自动推断？关联率基线如何测量？孤儿用例/孤儿需求如何发现？版本变更后旧关联是否失效？跨仓库/跨系统场景是否覆盖？

### 4.4 技能市场合并逻辑

- `quality/market.py` 只暴露不在 `GROUPED_MEMBERS` 中的技能作为市场入口。
- `skill.json` 的 `members` 字段声明被合并的原子技能。
- `combined_review` / `combined_cases` 根据 `methods` 选择原子 Tool 并汇总结果。
- 合并后：需求与验收评审、页面与交互评审、正反向用例设计、发布门禁等入口。

**需要评审的点**：合并是否损失了原子技能的独立可解释性？合并入口的输入 Schema 是否覆盖所有成员？结果中的来源追溯是否清晰？市场重复项是否真的消除？

### 4.5 执行与诊断

- `ui_step_compiler.py` 将中文步骤编译为 Playwright 动作；`ui_executor.py` 执行并截图；`ui_batch_runner.py` 批量调度；`ui_page_objects.py` 从真实前端代码补全元素库/PO。
- `test_runner.py` 运行 pytest、收集行覆盖率、静态/运行时调用图。
- `failure_analysis.py` / `failure_cluster.py` 做失败分类、聚类、根因候选。
- `app_executor.py` / `app_maestro_executor.py` 做 App 执行。

**需要评审的点**：中文步骤编译的容错与歧义处理；元素定位的稳定性（选择器策略、等待、重试）；执行环境隔离；失败归因的证据链；App 执行的真实性（是否依赖 mock）。


### 4.6 安全扫描

- `security_tools.py` 适配 bandit；`security_scanner.py` 统一扫描流程；`security.py` 提供扫描 API；`security_center.py` 提供服务。
- 技能上架前扫描：高危阻断，中低危可走豁免审批。

**需要评审的点**：扫描范围是否覆盖依赖/密钥/容器；豁免审批是否留痕；扫描结果是否与技能版本绑定；误报如何处理。

---

## 5. 关键源码索引（评审可直接读取）

| 领域 | 文件 |
|---|---|
| Agent 定义 | `backend/app/agent_registry_data.py`、`agent_registry.py` |
| 质量引擎 | `backend/app/quality/engine.py`、`quality/market.py`、`quality/advisory.py`、`quality/imports.py` |
| 质量接口 | `backend/app/routers/quality.py` |
| Skills 资产 | `backend/app/quality/skills/*/skill.json`、`SKILL.md`、`cases.json`、`input.schema.json` |
| 技能市场 | `backend/app/routers/skill_hub.py`、`market_registry.py`、`external_market.py`、`skillmd.py` |
| 追踪 | `backend/app/trace_models.py`、`linkage.py`、`linkage_ops.py`、`panorama.py`、`topology.py`、`impact.py`、`callgraph.py`、`py_graph.py` |
| WebUI 执行 | `backend/app/ui_executor.py`、`ui_step_compiler.py`、`ui_batch_runner.py`、`ui_page_objects.py` |
| API 执行 | `backend/app/api_case_script.py`、`case_runner.py`、`api_case_match.py` |
| 单测/覆盖率 | `backend/app/test_runner.py`、`frontend_coverage.py` |
| App 执行 | `backend/app/app_executor.py`、`app_maestro_executor.py`、`app_step_compiler.py`、`app_nodes.py` |
| 失败诊断 | `backend/app/failure_analysis.py`、`failure_cluster.py` |
| 安全 | `backend/app/security.py`、`security_scanner.py`、`security_tools.py`、`routers/security.py`、`security_center.py` |
| 知识库 | `backend/app/kb.py`、`routers/` 中 knowledge 相关 |
| 流程/编排 | `backend/app/routers/flow_specs.py`、`orchestrator.py`、`pipeline.py`、`task_runner.py`、`scheduler.py` |
| 模型配置 | `backend/app/llm.py`、`llm_config.py`、`routers/admin.py` |
| 前端路由/菜单 | `src/router.tsx`、`src/config/menu.ts` |
| 质量前端 | `src/pages/project/Quality.tsx`、`src/pages/project/quality/*` |
| 市场前端 | `src/pages/global/SkillMarket.tsx`、`Skills.tsx`、`Agents.tsx`、`BuiltinSkills.tsx`、`McpMarket.tsx` |
| 追踪前端 | `src/pages/project/Trace*.tsx`、`src/pages/project/trace/*` |

---

## 6. 数据与接口

### 6.1 主要接口族

- `/api/v1/auth/*`：登录、刷新、邀请、OAuth。
- `/api/v1/projects*`：项目 CRUD、成员、统计。
- `/api/v1/requirements*`、`/api/v1/prd*`：需求、PRD、覆盖率、回归计划。
- `/api/v1/testcases*`、`/api/v1/api-tests*`、`/api/v1/webui*`、`/api/v1/app/*`、`/api/v1/unit*`：用例与执行。
- `/api/v1/trace*`、`/api/v1/impact*`、`/api/v1/callgraph*`、`/api/v1/codeviews*`：追踪与代码分析。
- `/api/v1/quality/*`：质量目录、证据、任务、审批。
- `/api/v1/skills*`、`/api/v1/hub/skills*`、`/api/v1/mcp*`、`/api/v1/market/*`：技能与 MCP 市场。
- `/api/v1/knowledge*`：知识库与召回。
- `/api/v1/security*`：安全扫描。
- `/api/v1/agent-eval/*`：Agent 评测。
- `/api/v1/admin/*`、`/api/v1/profile/*`、`/api/v1/team/*`：管理与个人。

### 6.2 数据模型要点

- 项目是隔离边界：需求、证据、质量任务、执行记录、缺陷均带项目归属。
- 质量任务保留：输入快照、Skill 版本、上游任务、输出、审批状态、审批人、时间。
- 追踪关系支持多对多：需求↔用例、用例↔脚本、脚本↔执行、执行↔缺陷。
- 技能版本：semver + tag + changelog + 扫描报告 + 输入/输出 Schema。
- 审计日志记录关键操作。

**需要评审的点**：模型是否过度依赖 JSONB 导致约束缺失；多对多关系是否有唯一性/级联/软删除策略；证据快照是否不可篡改；跨项目数据泄漏风险。

---

## 7. 文档索引（按主题）

> 2026-12-05 校正：标题中的「49 份」为旧计数，下方索引实际逐条列出 43 份；`docs/` 下现有 Markdown 51 份，差额为 traceability 子目录 7 份（未逐条索引）、本交接包、ChatGPT 方案落地清单与评审意见。提交给 ChatGPT 的材料 B 收录了其中 48 份原文（不含 review-baseline、本交接包与落地清单）。

### 7.1 总览与方案

| 文档 | 作用 |
|---|---|
| `docs/技术方案.md` | 平台整体技术方案（注意：仍写 Vue 3 + Element Plus，与当前 React 实现不一致） |
| `docs/前端模块清单.md` | 前端模块与页面清单 |
| `docs/设计规范.md`、`docs/设计优化待办.md` | 设计规范与待办 |
| `docs/ChatGPT方案落地清单.md` | 本次对照 ChatGPT 方案的落地清单 |
| `docs/ChatGPT评审交接包.md` | 本文件 |

### 7.2 质量工作台与技能市场

| 文档 | 作用 |
|---|---|
| `docs/质量工作台-开发与待开发清单.md` | 已开发/待开发（P0/P1）与验证命令 |
| `docs/SkillHub技能市场设计.md` | Skill 元模型、生命周期、上传卡点、版本治理、权限、检索 |
| `docs/MCP服务市场设计.md` | MCP 市场设计 |
| `docs/市场联动与闭环设计.md` | 市场与项目/流程联动 |
| `docs/L分级规范质量体系设计.md` | L1/L2/L3 分级规范质量体系（33K） |
| `docs/统一安全扫描能力设计.md` | 统一安全扫描 |
| `docs/规范文档/测试用例设计agent.md` | 用例设计 Agent 规范 |
| `docs/规范文档/自动化测试框架设计.md` | 企业级 API 自动化框架方案（57K） |

### 7.3 质量地基与代码分析

| 文档 | 作用 |
|---|---|
| `docs/quality-assurance/质量保障体系说明文档_v1.2.md` | 全链路质量保障体系（31K） |
| `docs/quality-assurance/质量地基落地实施计划_v1.0.md` | 质量地基落地计划（27K） |
| `docs/quality-assurance/代码分析-与但问智测对照与补齐.md` | 代码分析能力对照（18K） |
| `docs/quality-assurance/地基四-代码图谱与变更影响分析-评估.md` | 代码图谱与变更影响评估（17K） |
| `docs/quality-assurance/地基四-关联率基线测量.md` | 关联率基线 |
| `docs/quality-assurance/仓库接入-设计说明.md` | 仓库接入 |
| `docs/quality-assurance/多仓库与跨系统联动-设计说明.md` | 多仓库/跨系统 |
| `docs/quality-assurance/截图-地基二三/README.md` | 实现效果截图 |

### 7.4 追踪与 UI 自动化

| 文档 | 作用 |
|---|---|
| `docs/traceability/README.md`、`README-数据模型说明.md` | 追溯平台设计包与数据模型 |
| `docs/traceability/001-api-contract.md`、`001-adapter-spec.md` | API 契约与扫描适配器规范 |
| `docs/traceability/TODO.md` | 追溯平台待办 |
| `docs/traceability/UI自动化执行-技术方案与使用手册.md` | UI 自动化技术方案（28K） |
| `docs/traceability/UI自动化执行架构-设计说明.md` | UI 自动化架构（23K） |
| `docs/traceability/UI自动化-项目复盘与改进路线.md` | 复盘与改进（21K） |
| `docs/traceability/UI自动化-面试与简历话术.md` | 面试话术 |
| `docs/traceability/ui-real-run-final.md`、`ui-coverage.md`、`coverage-report.md`、`case-coverage.md`、`覆盖率与用例分析报告.md` | 真实执行与覆盖率报告 |
| `docs/traceability/用例页面绑定与质量指标-设计说明.md` | 用例-页面绑定（25K） |
| `docs/traceability/用例去重与管理端PO补齐-实施说明.md` | 去重与 PO（14K） |
| `docs/traceability/产品文档AGENT-设计说明.md`、`测试工程师AGENT-设计说明.md` | 两个 Agent 设计 |
| `docs/traceability/api-cases-supplement.md` | 补充接口用例 |

### 7.5 需求与交付

| 文档 | 作用 |
|---|---|
| `docs/需求文档规范.md` | 需求文档规范（24K） |
| `docs/需求文档检查与整改报告.md` | 需求检查与整改（18K） |
| `docs/需求规范化导入与覆盖率指标-说明.md` | 规范化导入与覆盖率 |
| `docs/需求回归执行计划.md` | 回归执行计划 |
| `docs/prd-template.md` | PRD 模板 |
| `docs/电商搜索验收演示/验证报告.md` | 电商搜索验收记录 |
| `docs/demo-功能演示/README.md` | 平台功能演示 |
| `docs/系统优化教程.md` | 界面专业化改造 |
| `docs/项目启动与故障排查.md` | 启动与排障 |

---

## 8. 验证结果（2026-12-05）

| 项目 | 结果 |
|---|---|
| 前端测试 | 45 项通过 |
| TypeScript | `pnpm exec tsc --noEmit` 通过 |
| 前端构建 | `pnpm build` 通过 |
| 后端全量 | 350 通过 / 3 失败 |
| 失败原因 | `tests/test_app_case_steps.py` 缺 appium 客户端与 `data/repos/P-learningback/learningback` 真实仓库夹具；与技能市场改造无关 |
| 质量专项 | `tests/test_quality.py` 76 项通过（平台自述） |
| 接口实测 | `/agents`=10；`/quality/catalog`=10 agents/33 skills；`/skills?kind=Skill`=25；`/hub/skills`=6；OpenAPI 359 paths |
| 手工验收 | 电商项目需求评审、正反向用例设计、技能市场合并入口、执行结果页面均已实际走通 |

---

## 9. 已知缺口与风险（供评审对照）

### 9.1 方案明确要求但未完成

1. **App 开发体系八阶段**：平台内没有 AI 编码工作台，04-06 阶段依赖外部 AI IDE；部署交付无平台内流水线。
2. **版本化质量链路**：需求/用例/脚本/执行/缺陷/发布版本的贯通、覆盖率与版本差异、回归影响仍为 P1。
3. **AI 评测运行与校准**：当前是规则核对，未运行真实 RAG/LLM/Agent 评测任务，无数据集/基线/人工标注。
4. **质量趋势与发布策略**：未按项目/版本保存门禁策略与历史趋势。
5. **性能执行**：只导入 k6 摘要，不执行 k6。
6. **V3 企业级**：CI/CD 集成、多 Agent 自主协同、可配置质量标准未实现。
7. **三份核心设计文档**：FDE App 开发体系 PRD、AI 质量平台 PRD、双体系集成架构设计未成文。

### 9.2 技术选型与实现不一致

- `docs/技术方案.md` 写 Vue 3 + Element Plus，实际是 React；文档需同步。
- 方案写 pgvector/Redis/Celery/LangGraph/Qdrant/Docker Compose，实际依赖与代码中没有。
- 方案写「Agent 编排」，实际是静态注册 + 规则函数 + 任务表，不是 LangGraph 状态机。

### 9.3 质量与可信度风险

- 规则引擎的语义理解弱：`text_review` 用正则，可能误报/漏报；「AI 评审」名不副实。
- 证据快照的不可篡改性、版本绑定、审批权限分离需要评审。
- 发布门禁是否可被绕过、审批是否真正阻断发布，需要评审。
- 技能合并后原子技能的可解释性与来源追溯可能损失。
- 执行环境隔离、测试数据污染、并发/资源控制需要评审。
- 多项目数据隔离与越权风险需要评审。

### 9.4 体验风险

- 技能市场入口与「技能包与发布管理」的信息架构是否清晰。
- 质量任务失败时错误提示是否可操作。
- 长任务（评审/生成/执行）的进度、取消、重试是否完整。
- 证据上传/选择/复用的操作成本。
- 10 个 Agent + 33 个 Skill 的导航是否过重。

---

## 10. 评审要求（必须逐条输出）

请站在**资深质量平台架构师 + 测试平台产品经理 + 安全评审员**的三重视角，完成：

### 10.1 逐条问题清单

对以下维度逐项检查，不要只给总体评价：

1. **目标符合度**：10 Agent / 30 Skill / 全链路追踪 / 六层架构 / 质量门禁 / 双体系协同，哪些真正达成，哪些只是名义达成。
2. **逻辑漏洞**：状态机、审批、门禁、版本、关联关系、失败重试、并发、幂等、权限边界。
3. **数据与安全**：多项目隔离、越权、证据不可篡改、密钥/扫描、审计、注入/SSRF/文件上传。
4. **AI 能力真实性**：规则 vs 模型、误报漏报、可解释性、评测基线、幻觉与人工复核。
5. **执行可靠性**：Playwright/Pytest/Appium 的稳定性、隔离、超时、重试、资源回收、环境依赖。
6. **体验与信息架构**：导航、入口、空状态、错误提示、长任务反馈、批量操作、可访问性。
7. **工程质量**：测试覆盖、类型、错误处理、日志、可观测性、迁移、文档一致性。
8. **商业化/教学适配**：多学员、多项目、老师视角、交付评估、成本与配额。

每个问题必须包含：

| 字段 | 要求 |
|---|---|
| 编号 | Q-01 起 |
| 标题 | 一句话说清问题 |
| 严重度 | blocker / major / minor / suggestion |
| 证据 | 指向具体文件、接口、页面或文档（可引用本交接包） |
| 影响 | 对用户/教学/交付/安全的具体影响 |
| 改进方案 | 可落地的设计或代码级建议，必要时给替代方案 |
| 优先级 | P0（本轮必须）/ P1（下一迭代）/ P2（后续） |
| 验收标准 | 如何判断修好了 |

### 10.2 总体评审结论

- 当前版本距离「可用的通用 AI 质量平台」还差什么。
- 哪些是「必须现在修」的阻断项，哪些可以延后。
- 给出建议的整改顺序（按依赖关系，不按问题编号）。

### 10.3 不要做的事

- 不要修改任何文件。
- 不要执行构建、测试、部署、数据库变更。
- 不要假设未提供的实现存在；拿不准的标注「需代码确认」。
- 不要只给泛泛建议；每条必须能对应到具体位置和验收标准。

---

## 11. 附：本线程其他上下文

- 之前已完成 Mac 窗口录制 Skill 与演示视频包装 Skill，并产出 `~/Desktop/UI自动化执行-录制-窗口版.mov`；与本次质量平台评审无直接依赖，仅作为项目背景。
- 之前已为 GitHub 仓库 `billhunthouse/ai-studio-platform` 配置协作者 Write 权限，分支 `ls_optimize`；与本次评审无直接依赖。
- 当前分支 `ls_optimize` 的工作区有未提交改动（质量工作台、技能市场合并、Codex 额度、订阅额度等），评审时应以工作区当前代码为准，而不是仅看最后一次提交。

---

## 12. 交接完成标准

评审方读完本文件后，应能回答：
1. 这个平台现在到底能做什么、不能做什么？
2. 哪些能力是真实现，哪些是展示层/规则层？
3. 最大的三个风险是什么？
4. 如果只允许修 5 件事，应该修哪 5 件？

如评审方需要，可进一步读取第 5、7 节列出的源码与文档；本文件不替代那些细节，只保证索引完整、上下文不丢失。
