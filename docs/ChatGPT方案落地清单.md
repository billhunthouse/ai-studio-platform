# ChatGPT《测试平台设计》方案落地清单

> 生成时间：2026-12-05
> 对话来源：https://chatgpt.com/share/6b13dcbd-1b5c-83ec-8616-7131e4fca8e6 （标题：测试平台设计，共 53 条有效消息）
> 对照对象：本地 `AI_Studio/方案交互页面设计` 平台（前端 8443 / 后端 8000，代码分支 `ls_optimize`）
> 说明：状态基于代码扫描、接口实测与 2026-12-05 本地验证结果；「部分完成」表示已有页面/接口但尚未达到方案描述的完整闭环。

---

## 一、ChatGPT 对话的预期是什么

对话最终收敛为一句话：**做一套「双体系协同的 FDE 实战教学与质量工程平台」**。

| 体系 | 内容 |
|---|---|
| 体系一：AI App 开发 | 需求分析 → 产品设计 → 架构设计 → 前端 → 后端 → 数据 → 联调 → 部署交付，共 8 个阶段，每阶段产出结构化产物（PRD / 原型 / OpenAPI / DB Schema 等） |
| 体系二：通用 AI 测试与质量平台 | 独立于被测 App 的「AI Native Quality Engineering Platform」，由 10 类专业 Agent + 可复用 Skills + Tools 驱动，覆盖需求评审到质量治理 |
| 核心机制 | 需求 → 设计 → API → 用例 → 自动化脚本 → 执行 → 缺陷 → 质量结论的全链路追踪（多对多） |
| 技术架构 | 接入层 / 数据层 / 知识层 / Agent 层 / 执行层 / 治理层六层；FastAPI + React + PostgreSQL + pgvector + Redis + Playwright + Pytest + k6 + Docker Compose |
| 建设节奏 | V1.0 最小可用质量平台（5 个 Agent）→ V2.0 AI 质量工程平台（诊断 / AI 评测 / 门禁）→ V3.0 企业级通用平台（多项目 / 多模型 / 多租户 / CI/CD） |

ChatGPT 在对话内还生成了两份可直接下载的文件（停留在 ChatGPT 沙箱，本地未找到）：
- `FDE双体系实战平台方案.md`
- `FDE实战训练营_完整课程资源目录与推进清单.pdf` / `.md`（含 10 大模块、双体系架构、12 周路线）

---

## 二、结论总览

| 维度 | 状态 | 判断 |
|---|---|---|
| 体系二：10 大质量 Agent | ✅ 已完成 | 后端注册表实有 10 个，接口 `/api/v1/agents` 返回 10 项 |
| 体系二：专业 Skills | ✅ 已完成并超额 | 质量目录 33 个 Skills（方案要求 30 个），通用技能列表 25 项，Hub 6 个设计包 |
| Agent / Skill / Tool 分层 | ✅ 已完成 | `agent_registry_data.py` 定义 10 Agent 各自绑定的 Skills 与 Tools，`skill_executor.py`、`agent_tools.py` 提供执行入口 |
| 需求到执行的全链路追踪 | 🟡 主体完成 | 需求覆盖率、全景矩阵、系统拓扑、调用链、变更影响、用例/缺陷关联、版本对比均有页面与接口；官方待办中「版本化质量链路」仍列 P1 |
| 质量工作台与人工审批 | ✅ 已完成 | 证据库、Agent 工作台、任务与审批、Skills 目录四个页签，发布门禁引用已审批报告与缺陷风险 |
| 体系一：App 开发 8 阶段 | 🟡 部分完成 | 平台侧具备需求、原型、API 契约、仓库导入、流程规范；AI IDE 编码/部署环节由学员在平台外完成，未做成平台内闭环 |
| 多项目 / 多租户 / 团队权限 | ✅ 基本完成 | 项目切换、成员/角色/项目分配、全局模型供应商与路由均已落地 |
| AI 评测与安全性能 | 🟡 部分完成 | 提示词/RAG/Agent 轨迹的规则化核对、安全设计检查、性能摘要阈值检查可用；真实模型评测运行与校准仍列 P1 |
| 六层技术架构 | 🟡 部分完成 | FastAPI + React + PostgreSQL + Playwright + Pytest + 规则引擎/看板已落地；Redis、pgvector、k6 执行器、LangGraph、Docker Compose 未进入代码依赖 |
| V1.0 / V2.0 目标 | ✅ 基本完成 | 10 Agent 与 30+ Skill 已覆盖 V1 的 5 个 Agent 及 V2 的诊断、评测、门禁范围 |
| V3.0 企业级目标 | 🟡 部分完成 | 多项目、多模型、自定义 Skills、知识库已具备；CI/CD 集成、可配置质量标准、多 Agent 自主协同尚未实现 |
| ChatGPT 建议的三份核心设计文档 | ❌ 未落地 | 未见《FDE App 开发体系 PRD》《AI 质量平台 PRD》《双体系集成架构设计》；现有 `技术方案.md` 与若干模块设计文档可作替代基础 |

---

## 三、逐项落地清单

### 3.1 质量平台 Agent 矩阵（10/10 完成）

| # | 方案中的 Agent | 平台对应 | 证据 |
|---|---|---|---|
| 01 | Requirement Review | 需求评审 Agent | `agent_registry_data.py`，绑定 4 个 Skills（完整性、歧义、业务规则、验收标准） |
| 02 | Product Design Review | 产品设计评审 Agent | 页面结构、交互流程、UI 一致性、体验评审 4 个 Skills |
| 03 | Architecture Review | 架构评审 Agent | 架构、数据库设计、API 契约、安全设计 4 个 Skills |
| 04 | Test Analysis | 测试分析 Agent | 测试范围、等价类、边界值、判定表 4 个 Skills |
| 05 | Test Case Generation | 用例生成 Agent | 用例生成、负向用例、测试数据 3 个 Skills |
| 06 | Automation Script | 自动化脚本 Agent | API 脚本、Playwright 脚本、自动化代码评审 3 个 Skills |
| 07 | Test Execution & Diagnosis | 执行诊断 Agent | 失败分类、波动分析、根因分析 3 个 Skills |
| 08 | AI Evaluation | AI 评测 Agent | 提示词、RAG、Agent 评测 3 个 Skills |
| 09 | Security & Performance | 安全与性能 Agent | 安全设计检查 + 性能摘要阈值检查（另有全局安全扫描中心） |
| 10 | Quality Governance | 质量治理 Agent | 缺陷风险、质量报告、发布就绪检查 3 个 Skills |

实测：`/api/v1/quality/catalog` 返回 `agents=10`，Skills 按 Agent 分布为 requirement 5 / design 4 / architecture 3 / analysis 4 / cases 4 / automation 3 / execution 3 / evaluation 3 / security-performance 1 / governance 3。

### 3.2 全链路追踪（主体完成）

| 链路节点 | 平台实现 | 状态 |
|---|---|---|
| REQ 需求 | 需求列表 / 详情 / 规范化导入 / PRD 文档 / 需求质量评估 | ✅ |
| DES 设计 | 原型编辑器、原型渲染、需求内原型区块、页面结构评审 | ✅ |
| API 契约 | 接口管理、OpenAPI 生成、API 契约评审、接口用例 | ✅ |
| TC 用例 | 用例列表、生成、评审、去重、绑定页面 | ✅ |
| AUTO 脚本 | WebUI 脚本、API 用例脚本、Playwright 生成、App UI Flow | ✅ |
| RUN 执行 | WebUI 执行记录/批次详情、API 报告、App 执行记录、单测运行 | ✅ |
| BUG 缺陷 | 缺陷管理、需求关联缺陷、失败聚类、根因分析 | ✅ |
| QR 质量结论 | 质量报告、发布门禁、版本对比、覆盖率趋势 | ✅ |
| 多对多追踪 | 全景矩阵、系统拓扑、图谱画布、调用链、变更影响、星图 | ✅ |
| 版本化链路与趋势 | 官方待办列为 P1（按项目/版本保存门禁策略与历史趋势） | 🟡 |

### 3.3 体系一：App 开发体系（部分完成）

| 阶段 | 平台能力 | 状态 |
|---|---|---|
| 01 需求分析 | 需求列表、导入流水线、需求拆解、需求质量评估 | ✅ |
| 02 产品设计 | 原型编辑器、原型渲染、页面/交互评审 | ✅ |
| 03 架构设计 | 架构评审 Skill、数据库设计评审、仓库接入、代码图谱 | ✅ |
| 04-06 前后端与数据开发 | AI IDE 主导，平台未内建编码工作台 | ❌（设计上由 AI IDE 完成） |
| 07 联调集成 | API 调试面板、接口管理、MCP 服务市场 | 🟡 |
| 08 部署交付 | 发布就绪检查、质量门禁、人工审批；无平台内容器部署流水线 | 🟡 |

### 3.4 技术与运营能力

| 方案能力 | 实现情况 |
|---|---|
| 后端 FastAPI + SQLAlchemy + PostgreSQL | ✅ 已实现（`backend/app`，`config.py` 默认 PostgreSQL 127.0.0.1:55432） |
| 前端 React + TypeScript + Vite | ✅ 已实现（`src/pages` 共 80+ 页面文件） |
| 统一认证、角色权限、审计日志 | ✅ 已实现 |
| 技能市场 / MCP 市场 / Skill 版本治理 | ✅ 已实现（`skill_hub.py` 含上传、版本、tag、回滚、上下架、订阅、反馈） |
| Playwright / Pytest 真实执行 | ✅ 已实现（中文步骤编译、共享浏览器池、真实单测运行与行覆盖率） |
| 安全扫描 | ✅ 已实现（bandit 适配器 + 安全中心） |
| 知识库 / RAG 召回 | ✅ 已实现（知识库列表、文档管理、召回测试） |
| Redis / Celery / pgvector / Qdrant | ❌ 未在依赖与代码中落地 |
| k6 性能执行器 | 🟡 仅支持导入 k6 自定义摘要 JSON 做阈值检查，未内置执行 |
| LangGraph Agent 编排 | ❌ 未使用；采用自研 `orchestrator.py` / `task_runner.py` + Skill 注册表 |
| Docker Compose 一键部署 | ❌ 仅见 `deploy/nginx.conf`，未找到 compose 文件 |
| CI/CD 集成 | ❌ 未实现 |

---

## 四、当前待办（直接来自平台自身清单，优先级已对齐方案）

来源：`docs/质量工作台-开发与待开发清单.md`

| 优先级 | 待办 | 对应 ChatGPT 方案 |
|---|---|---|
| P0 | 自动化执行联动：将质量脚本制品登记进 WebUI/API 流程，接入隔离执行与流水线回调 | 「Automation Script Agent」+「执行层」闭环 |
| P1 | 版本化质量链路：联通需求、用例、脚本、执行、缺陷、发布版本，支持覆盖率/版本差异/回归影响 | 「全链路追踪」多对多关系 |
| P1 | 原型、仓库与报告接入：更多项目资产与报告格式、截图评审、可检索原始出处 | 「接入层」 |
| P1 | AI 评测运行与校准：真实 RAG/LLM/Agent 评测任务、数据集、基线、人工标注 | 「AI Evaluation Agent」 |
| P1 | 质量趋势与发布策略：按项目/版本保存门禁策略与历史趋势，关联人工裁决 | 「治理层 / 质量门禁」 |

补充待办（由本次对照发现）：
- ChatGPT 建议的三份核心设计文档尚未成文，尤其《双体系集成架构设计》是打通两个系统的契约基础。
- V3.0 的多 Agent 自主协同与 CI/CD 集成尚未动工；当前为「主控 Agent + 专业 Agent + Skills」的静态注册模式。
- 技术选型文档 (`docs/技术方案.md`) 仍写 Vue 3 + Element Plus，与现有 React 实现不一致，建议同步。

---

## 五、验证依据

| 项目 | 结果 |
|---|---|
| `/api/v1/agents` | 10 个内置 Agent |
| `/api/v1/quality/catalog` | 10 个 Agent 分类、33 个 Skills |
| `/api/v1/skills?kind=Skill` | 25 项（20 项质量技能 + 5 项种子技能） |
| `/api/v1/hub/skills` | 6 个设计包 |
| `/api/v1/projects` | 多项目，含需求/用例/接口/任务统计 |
| 前端测试（2026-12-05） | 45 项通过，`tsc --noEmit` 通过，`pnpm build` 通过 |
| 后端测试（2026-12-05） | 350 通过 / 3 失败，失败集中在 `test_app_case_steps.py`，原因为缺少 appium 客户端与 `data/repos/P-learningback/learningback` 夹具，与技能市场改造无关 |

---

## 六、一句话结论

**方案里的「质量平台」部分已经基本建成并超出原始 10 Agent / 30 Skill 的规划；「App 开发体系」和「企业级 V3.0」仍是缺口，当前最值得投入的是 P0 自动化执行联动与 P1 版本化质量链路。**
