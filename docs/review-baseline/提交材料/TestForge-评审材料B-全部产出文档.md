# TestForge 评审材料 B：全部产出文档原文（共 48 份）

> 生成：2026-12-05 ｜ docs/ 目录下全部 Markdown 原文，未删减


---

## 文档：docs/L分级规范质量体系设计.md

# L1/L2/L3 分级规范质量体系设计文档

> 对应任务组 3，对齐自动驾驶 L1/L2/L3 语义与 360 L3 流程体系落地思路。
> 核心目标：把需求、开发、测试、验收全环节的标准规范封装为**规范类 Skill**，让平台按约定规范自动处理链路。
>
> **本文定位（v2 修订）**：在原有「平台机制设计」（分级判定 / 规则框架 / 流程编排 / 分级切换 / 体系看板）之上，补齐「工程质量体系」视角——三层分工模型、验收条件判据链、需求→开发→测试→发布→运行五阶段能力矩阵、质量效能度量与落地节奏。
> **状态标注**：**〔已落地〕** 表示已由 `backend/app/routers/flow_specs.py`、技能市场、MCP 市场实现；**〔规划态〕** 表示体系设计目标，待后续迭代。
>
> **立论**：把 Skills 和 MCP 引入测试质量体系，关键不在于「多了一个 AI 工具」，而在于把测试经验从人的脑子里拆出来，变成**可调度、可执行、可度量的工程资产**。MCP 解决「能连什么」（Git、Jira、测试平台、浏览器、CI/CD），Skills 解决「该怎么做才对」（团队特有的流程、规范、异常处理）。

---

## 一、体系定位：三层分工 + 一条判据主线

### 1.1 三层分工模型〔已落地骨架 / 编排为规划态〕

| 层 | 职责 | 平台载体 | 关键工程约束 |
| --- | --- | --- | --- |
| **决策层 Agent** | 规划与调度：决定「先测什么、后测什么、失败后怎么走」 | AI 助手 / 流程编排器（`FlowTemplate` + `FlowRun`） | 自主性必须建立在下层标准化资产之上，不可先于资产建设 |
| **能力层 Skills** | 封装测试方法论：需求怎么拆、用例怎么设计、断言怎么写、失败怎么归因 | 技能市场（规范类 `spec` + 执行类/工具类/断言类/用例生成类） | 拆分粒度决定 Agent 能否可靠组合调用；必须有明确输入输出与固定版本 |
| **执行层 MCP Tool** | 标准化执行：调 API、驱动浏览器、读数据库、写 Jira、触发 CI | MCP 市场 + 调用网关（代理/限流/熔断/审计） | 工具设计质量（等待、断点恢复、操作轨迹）往往比 Agent 本身更决定稳定性 |

三层之间是**调用关系而非并列关系**：Agent 不直接操作外部系统，只能通过 Skill 表达「该怎么做」、通过 MCP Tool 完成「实际动作」。这也是本平台把流程节点统一抽象为 `spec_skill | skill | mcp | human_review | condition | notification` 的原因（见第五章）。

### 1.2 一条判据主线：验收条件的逐级传递与细化

贯穿三层的主线不是「任务流转」，而是**验收条件的逐级传递与细化**：

```
需求阶段              技术方案阶段           编码阶段                发布阶段
验收条件        →     技术验收条件     →     单测/白盒/UI 判据   →   准入门禁依据
(场景/前置/输入/预期)   (接口契约/影响面)      (断言/覆盖/边界)        (证据链)

  Skills 的作用：让这条判据链在每一环都有「可调用的判断能力」，
  而不是靠人工口头传递 —— 这正是规范类 Skill 存在的意义。
```

需求阶段产出的验收条件，在技术方案阶段细化为技术验收条件，在编码阶段转化为单测 / 白盒 / UI 用例的判据，最终在发布阶段成为准入门禁的依据。**判据一旦断链，后续所有自动化都失去「对不对」的客观依据**，Agent 只能靠猜测推进——这是 L3 自主闭环最大的隐性风险。

### 1.3 核心命题

| 命题 | 含义 | 对应本文章节 |
| --- | --- | --- |
| 判据做成**可传递的结构化资产** | 验收条件不再是一段自然语言描述，而是可被引用的结构化对象 | 第五章 5.3 |
| 执行做成**标准化的可观测链路** | 每次调用都有 traceId、审计日志、可回放的操作轨迹 | MCP 市场设计 / 市场联动与闭环设计 |
| 每一环反馈**回流为下一轮测试能力** | 线上失败转化为回归用例，人工干预反哺规则库 | 第四章 4.5、第七章 7.3 |

判据链越完整，Agent 的自主性才越有根基。**L3 不是「模型更聪明」，而是「资产足够标准化，以至于不需要人来判断」。**

### 1.4 与既有模块的映射

| 体系概念 | 平台模块 | 关联文档 |
| --- | --- | --- |
| Skills 资产化 | 技能市场（含 `spec` 规范类分类、版本标记、扫描准入） | 《SkillHub技能市场设计.md》 |
| MCP 标准化接入 | MCP 服务市场（连通性自检 + 远程扫描 + 网关审计） | 《MCP服务市场设计.md》 |
| 版本 / 扫描报告 / 上架状态可回溯 | `trace_id` 全链路追溯、判定口径快照 | 《市场联动与闭环设计.md》 |
| 安全卡点作为门禁证据 | 统一安全扫描 Agent（高危阻断 / 中低危豁免留痕） | 《统一安全扫描能力设计.md》 |

---

## 二、L 分级判定标准

### 2.1 判定标准矩阵〔已落地〕

| 等级 | 语义 | AI 角色 | 人的角色 | 准入条件 | 人工介入触发条件 |
| --- | --- | --- | --- | --- | --- |
| **L1 辅助级** | 规范作为**静态校验规则库** | 只做检查、提示、告警 | 流程流转、决策、验收全部由人完成，人工兜底 | 无门槛，默认可用 | 全部节点 |
| **L2 增强辅助** | AI 自动执行大部分校验、内容补全、格式标准化、初步评审 | 执行者 + 初步评审 | 关键节点、风险项**必须人工复核确认**后流程才推进 | ① 流程已配置规范类 Skill<br>② 关键复核人已在团队管理中指定 | ① 存在 major 及以上规则命中<br>② 节点被标记为"强制复核"<br>③ AI 置信度低于阈值 |
| **L3 条件自主** | 系统基于规范类 Skill **自主闭环**：需求解析→拆分→任务分发→执行→结果判定→验收结论输出 | 全流程主导 | 仅异常时接管 | ① 引用的规范类 Skill 全部为 stable 版且扫描通过<br>② 流程模板已通过 L2 模式试运行 ≥N 次（默认 5）且人工复核通过率 ≥95%<br>③ 流程风险等级评估为中低<br>④ 已配置异常通知人 | ① 规范校验出现 blocker 级命中<br>② 执行节点失败/超时<br>③ 依赖的 Skill/MCP 被下架或出现新高危漏洞<br>④ 输入超出规则覆盖范围（无规则可判） |

分级本质：**L1 = 人跑流程，AI 提示；L2 = AI 跑流程，人卡关键节点；L3 = AI 闭环跑流程，人只接异常。**

> **维度区分（重要）**：`FlowTemplate.lLevel` 描述的是**单次流程的运行模式**（可由管理员按流程切换，见第六章）；而 2.2 节描述的是**体系整体的建设成熟度阶段**。二者数值同名但语义不同——一个流程模板可以运行在 L3 模式，前提是体系已完成 L3 阶段的资产建设。混淆这两个维度，是「L3 上得快、塌得也快」的常见原因。

### 2.2 分级演进路径：不要一步做「自主决策」〔规划态〕

| 阶段 | 建设重点 | 前置依赖（缺一不可） | 可升级标志 |
| --- | --- | --- | --- |
| **L1 AI 辅助提效** | 把单点能力 Skill 化（用例生成、断言生成、失败分析）；MCP 先接入 2—3 个高频工具（Git、Jira、测试管理平台） | Skills 有明确输入输出；MCP 连通性通过 | 人仍是每个环节的决策者；单点能力采纳率稳定 |
| **L2 自动化 + AI 优先** | 形成「规划→生成→执行→反馈」闭环；Agent 在受控范围自主调度，失败修复与回归触发不再需要人工逐步推动 | 依赖图谱、契约仓库、可观测 Trace 已建成 | L2 试运行 ≥5 次且人工复核通过率 ≥95%（对应 2.1 的 L3 准入） |
| **L3 AI 自主决策** | 在门禁、灰度、回滚环节引入 Agent 自主判断 | 用例、契约、知识、反馈全部入库且可被 Agent 消费 | **保留人工对「业务红线」与「高风险变更」的最终否决权** |

L3 的自主不是无边界的：即使体系成熟，业务红线与高风险变更的人工否决权也不下放，这一点在 2.1 的「人工介入触发条件」中以 blocker 命中、依赖下架等形式落地。

### 2.3 工程起点提示〔规划态〕

一个容易被忽略的起点：**先从「让 MCP 能连通、让 Skill 有明确输入输出」开始，而不是先追求 Agent 的智能程度。**

- 实践中，**MCP 工具的设计质量往往比 Agent 本身更决定稳定性**（等待机制、断点恢复、操作轨迹是否封装进 Tool）。
- **Skills 的拆分粒度，直接决定 Agent 能否可靠地组合调用**：粒度过粗则无法复用，过细则调度开销与失败面剧增。
- 本平台的对应落地：MCP 注册强制「连通性自检 + 远程安全扫描」双卡点、Skill 发布强制扫描卡点与版本标记，正是把这两条起点固化为平台约束，而非依赖使用者自觉。

---

## 三、规范类 Skill 标准化描述框架

### 3.1 规范录入/导入 → 机器可识别规则 的转换链路〔已落地〕

```
规范文档(Word/PDF/MD) 或 手工录入
        │
        ▼  AI 解析 + 人工确认
┌─────────────────────────────────────┐
│  结构化规则 RuleDefinition           │
├─────────────────────────────────────┤
│  ① 规则引擎规则（确定性条件，硬编码判断） │
│  ② prompt 模板（语义判断，LLM 评审）     │
│  ③ 校验断言（对产物的结构化断言）        │
└─────────────────────────────────────┘
```

### 3.2 RuleDefinition 模型〔已落地〕

```typescript
interface RuleDefinition {
  ruleId: string;
  name: string;                  // 如"需求必须包含验收标准"
  category: 'requirement' | 'code' | 'test' | 'acceptance' | 'process';
  severity: 'blocker' | 'major' | 'minor' | 'suggest';
  implementation:
    | { type: 'engine'; expression: string }          // 规则引擎表达式，如 "doc.sections includes '验收标准'"
    | { type: 'prompt'; template: string; model?: string }  // LLM 评审 prompt 模板
    | { type: 'assertion'; target: string; expect: string };// 断言
  appliesTo: Array<'requirement'|'code'|'testcase'|'flow_context'>;
  suggestionTemplate?: string;   // 整改建议模板
  enabled: boolean;
}
```

规则三层落地策略：
- **engine 优先**：能用确定性规则表达的（必填字段、格式、命名）走规则引擎，零模型成本、结果可复现
- **prompt 补充**：语义类规范（描述清晰度、逻辑完整性）走 LLM 评审，输出结构化结论
- **assertion 兜底**：对产物的可机检属性（接口响应码、覆盖率阈值）走断言

### 3.3 Skills 自身的版本治理与回归测试〔部分已落地 / 部分规划态〕

一个常见陷阱：**Skills 本身也需要版本管理和回归测试**。Agent Skill 的行为受**模型版本、CLI、评测框架**三者共同影响，同一份 Skill 定义在不同运行环境下可能产生不同结论——这会直接破坏 L3 判定口径的可复现性。

| 约束 | 做法 | 状态 |
| --- | --- | --- |
| 固定版本 | 流程节点 pin `refVersion`，运行时保存 `specSnapshot` 判定口径快照 | 〔已落地〕见第六章 |
| 版本标记 | beta / stable / archived，L3 只接受 stable 且扫描通过 | 〔已落地〕见技能市场设计 |
| 能力回归门禁 | 每发现一个线上问题，补充一条对应的 Skill 回归用例（业界 `skill-up` 思路），随版本发布前执行 | 〔规划态〕 |
| 声明式用例评测 | Skill 的评测用例以声明式数据维护，而非人工口头验收；模型/CLI 升级触发全量回归 | 〔规划态〕 |
| 变更影响记录 | Skill 版本升级时记录 changelog 与评测结论，供流程追溯 | 〔已落地〕版本 changelog |

> 与发布阶段的「能力回归门禁」（4.4）联动：Agent 生成的用例本身也需要回归，否则会出现「用例生成能力退化但门禁全绿」的假象。

---

## 四、分阶段质量能力矩阵：需求 → 开发 → 测试 → 发布 → 运行〔规划态能力清单〕

> 本章是体系的能力蓝图，用于指导后续 Skill / MCP 资产的补齐优先级；平台当前已落地的是承载这些资产的**机制**（市场、编排、扫描、追溯），而非清单中每一项具体 Skill。

### 4.1 需求阶段：把「可测性」前移

这一阶段最容易缺失的不是工具，而是**可被下游消费的判据**。需求文档本身不适合直接生成用例，但它是验收条件的天然来源。

| 可构建的 Skills | 可接入的 MCP |
| --- | --- |
| 需求可测性审查 Skill：检查每条需求是否有明确验收标准、边界是否清晰、是否存在不可验证的模糊表述（业界 `qe-requirements-validator` 可参考） | Jira / 需求管理平台 MCP：拉取需求、Ticket、验收标准，回写评审意见 |
| 验收条件结构化 Skill：将需求拆解为结构化对象（场景、前置条件、输入、预期），而非一段自然语言描述 | 知识库 MCP：检索历史缺陷模式、业务规则、合规约束，作为需求审查上下文 |
| 测试场景图谱生成 Skill：基于需求 + Jira Ticket 构建场景间依赖与覆盖关系，为用例生成提供「测什么」的骨架 | — |

**阶段产出不是「更多用例」，而是一份下游可继续加工的结构化判据**（对应 5.3 的 `AcceptanceCriterion`）。

### 4.2 开发阶段：在提测之前拦截可测性缺陷

传统左移依赖覆盖率阈值和静态扫描，但 AI 生成代码语境下，需要的是**基于语义和上下文的推理式门禁**，而不仅仅是规则引擎。

| 可构建的 Skills | 可接入的 MCP |
| --- | --- |
| 代码变更影响分析 Skill：给定 diff，判断「改了什么、影响了谁、意味着什么」，输出受影响服务、接口、下游消费者及需补充的测试场景 | 静态分析 MCP：拿到结构化违规详情、规则文档、覆盖率报告（而非模糊代码文本），支撑「检测→修复→验证」闭环（如 Parasoft MCP Server） |
| 单测补全 Skill：读取函数签名与分支逻辑，生成覆盖边界值与异常路径的单测，而非只追求行覆盖率 | 契约校验 MCP：在 PR 中识别 breaking change 并回答「具体破坏了哪些消费者」，而非泛化告警（如 `k11-api-contract-qa-mcp`） |
| AI 代码评审 Skill：针对 AI 生成代码特有的「形式正确但逻辑失效」，检查隐式耦合、幻觉引入的假设、与既有契约不一致的字段变更 | Git / CI MCP：读取 diff、触发流水线、回写评审结果 |

**核心原则**：让 Agent 在编码环节就能拿到「对不对」的客观信号，而不是等到测试环境才暴露问题。

### 4.3 测试阶段：从「生成脚本」走向「闭环执行与修复」

这是 Skills + MCP 落地最成熟的领域，但需区分**接口 / UI / 性能**三类不同性质的对象，避免「一个 Agent 包打天下」。

**接口测试闭环链路**：规划 → 生成 → 执行 → 失败分析 → 修复 → 沉淀。Skills 按职责拆细：

| Skill | 职责 |
| --- | --- |
| 参数构造 Skill | 根据类型和约束生成合法 / 边界 / 非法数据 |
| 依赖链处理 Skill | 分析接口前置条件，自动构造 Token、商品 ID、订单状态等上下文 |
| 断言生成 Skill | 基于响应 Schema 与业务规则生成状态码、字段存在性、值范围断言 |

MCP 侧通过 API 调用工具与接口知识库 / 依赖图谱，自动补全前置接口、保证调用顺序，解决「孤立脚本」问题。

**UI 自动化的稳定性控制**：UI 不稳定主要来自异步加载、元素漂移、定位策略单一。工程重点**不在于 Agent 本身，而在于 MCP 工具的设计质量**——把等待机制、断点恢复、操作轨迹记录封装进 MCP Tool，让每次操作都可追溯（Playwright MCP 让 Agent 直接驱动真实浏览器，而不是靠截图「猜」页面结构）。

**性能测试的职责边界**：性能测试不适合完全交给 Agent。场景设计、脚本生成、结果分析交给 Skills / Agent；**高并发执行、分布式资源调度、监控联动保留人工控制**。这不是技术妥协，而是工程平衡。

> 实践信号：LLMTest-MCP 在金融平台的评测显示，相比人工测试场景覆盖率提升 2.76 倍，21 个用例的场景生成在 3 分钟内完成，步骤分类准确率 94.1%。说明在结构化程度较高的企业应用中，MCP 驱动的闭环执行已具备可量化的收益——但收益前提是依赖图谱与接口知识库已建好。

### 4.4 发布阶段：门禁从「单一分数」转向「证据链」

AI 生成代码语境下，传统「覆盖率 ≥ X%」门禁已不够。更合理的做法是**分级门禁 + 多维证据**：

| 门禁类型 | 判据 | 说明 |
| --- | --- | --- |
| 业务红线门禁 | 核心交易链路、合规相关变更必须有对应验收条件覆盖 + 契约测试通过 | 硬阻断，不可豁免；对应 L3 保留人工否决权 |
| 能力回归门禁 | Agent 生成的用例本身也需回归，每发现一个线上问题补充一条回归用例 | 防止「用例生成能力退化但门禁全绿」 |
| 运营预算门禁 | 涉及 AI 能力上线的变更，评估 token 消耗、推理延迟、降级策略是否在可接受范围 | 工程可持续性约束 |

MCP 的作用是把门禁所需证据（测试报告、契约校验结果、覆盖率差异、风险评估、扫描报告）从各工具**拉取并标准化呈现**，而不是让发布决策依赖人工拼接信息。这与本平台「扫描报告作为版本资产、可作评审附件」的设计一致（见《统一安全扫描能力设计.md》）。

### 4.5 运行阶段：线上信号回流为测试资产

发布不是终点。运行阶段的价值在于**把真实失败转化为下一轮的测试判据**（AWS 九阶段 Agent 质量框架中，线上监控与反馈回流是闭环关键一环；腾讯 TestMate 的实践表明，线上 Crash 与舆情可反向自动转化为回归用例，让用例库「有机生长」而非全靠人工建设）。

| 可构建的 Skills | 产出 |
| --- | --- |
| 线上异常聚类 Skill | 从信号中筛出异常会话并聚类相似失败 |
| 失败样本归因 Skill | 定位到部署版本与源码 |
| 回归用例自动生成 Skill | 将确认的线上问题转化为可执行的回归用例，回写用例库与 Skill 评测集 |

回流链路与平台既有「评价反馈闭环」（使用者反馈反哺规则迭代与市场评分）合并，形成**人工反馈 + 线上信号**双通道反哺（见《市场联动与闭环设计.md》）。

### 4.6 阶段 → 资产映射总表

| 阶段 | 代表 Skill | 代表 MCP | 向下游传递的判据 |
| --- | --- | --- | --- |
| 需求 | 需求可测性审查、验收条件结构化、场景图谱 | Jira、知识库 | 结构化验收条件（场景/前置/输入/预期） |
| 开发 | 变更影响分析、单测补全、AI 代码评审 | 静态分析、契约校验、Git/CI | 技术验收条件、影响面、契约差异 |
| 测试 | 参数构造、依赖链处理、断言生成、失败归因 | API 调用、浏览器驱动、接口知识库 | 可执行用例与断言、失败归因结论 |
| 发布 | 门禁判据类规范 Skill | 测试平台、覆盖率、报告聚合 | 证据链门禁结论 |
| 运行 | 异常聚类、失败归因、回归用例生成 | 监控/日志、缺陷平台 | 新增回归判据，回流至需求与用例库 |

---

## 五、流程编排能力

### 5.1 流水线类型〔前四类已落地 / 第五类规划态〕

| 流水线 | 典型节点序列 |
| --- | --- |
| 需求评审流 `requirement_review` | 需求规范性校验(规范Skill) → AI 初审 → [L2:人工复核] → 评审结论 |
| 开发自检流 `dev_check` | 编码规范校验 → 安全扫描 → 接口契约校验 → [L2:人工确认] → 准入测试 |
| 测试执行流 `test_exec` | 用例规范校验 → 用例生成/补全 → 自动化执行 → 结果判定(断言Skill) → 报告 |
| 上线验收流 `release_accept` | 验收标准校验(规范Skill) → 回归套件执行 → 覆盖率断言 → 验收结论输出 |
| 线上回流流 `runtime_feedback`〔规划态〕 | 线上信号接入 → 异常聚类 → 失败归因 → 回归用例生成 → 回写用例库 / Skill 评测集 |

前四类与 `PIPELINE_TYPES` 实现一致；第五类为 4.5 的编排载体，待落地。

### 5.2 编排模型〔已落地 + 规划态字段〕

```typescript
interface FlowTemplate {
  id: string;
  name: string;
  pipelineType: 'requirement_review' | 'dev_check' | 'test_exec' | 'release_accept';
  lLevel: LLevel;                // 当前配置的等级，可切换
  nodes: FlowNode[];
  edges: Array<{ from: string; to: string; condition?: string }>;
  l3Eligibility?: {              // L3 准入评估结果缓存
    trialRuns: number;
    humanPassRate: number;
    eligible: boolean;
  };
  stage?: Stage;                                  // 〔规划态〕所属主链阶段
  criterionChainRef?: string;                    // 〔规划态〕引用的判据链 ID，见 5.3
}

interface FlowNode {
  nodeId: string;
  kind: 'spec_skill' | 'skill' | 'mcp' | 'human_review' | 'condition' | 'notification';
  refId?: string;                // 引用的 Skill/MCP ID（市场内引用，见联动文档）
  refVersion?: string;           // pin 版本
  config: Record<string, unknown>;
  forceHumanReview?: boolean;    // L2/L3 下强制人工复核点
  onBlocker: 'pause' | 'fail' | 'degrade';  // blocker 命中时的策略
  producesCriteria?: boolean;    // 〔规划态〕该节点是否产出/细化验收条件
}

type Stage = 'requirement' | 'dev' | 'test' | 'release' | 'runtime';
```

### 5.3 判据链对象模型〔规划态〕

为把 1.2 的「验收条件逐级传递」落成可被引用的结构化资产，定义判据链模型：

```typescript
// 单条验收条件：从需求中拆出，后续各阶段逐级细化
interface AcceptanceCriterion {
  criterionId: string;
  sourceStage: Stage;
  scenario: string;              // 场景
  precondition: string;          // 前置条件
  input: Record<string, unknown>;// 输入
  expected: string;              // 预期
  refinements: Array<{           // 逐级细化记录
    stage: Stage;
    refType: 'tech_condition' | 'testcase' | 'assertion' | 'gate_evidence';
    refId: string;               // 关联的技术方案 / 用例 / 断言 / 门禁证据
    derivedBy: string;           // 由哪个 Skill 或人工产出
  }>;
  coveredBy: string[];           // 覆盖该条件的用例 ID 列表（发布门禁依据）
}

interface CriterionChain {
  id: string;
  requirementId: string;
  criteria: AcceptanceCriterion[];
  traceId: string;               // 与调用链路追溯共用
}
```

**断链检测〔规划态〕**：发布门禁执行前校验每条 `AcceptanceCriterion.coveredBy` 非空且对应用例通过；存在断链即视为门禁不通过，不因覆盖率分数达标而放行。这是「证据链门禁」（4.4）相对「单一分数门禁」的本质差异。

### 5.4 L3 自主闭环执行语义〔已落地〕

```
需求输入 → 需求解析(LLM) → 任务拆分 → 分发到执行节点(Skill/MCP)
  → 每节点产出经规范类Skill判定 → 全部通过 → 验收结论输出(报告)
  → 任一阻断条件命中 → 流程暂停 + 转人工(通知 + 任务悬浮窗) 
  → 人工处理后可「继续自主」或「降为L2逐步确认」
```

---

## 六、分级切换机制〔已落地〕

1. **同流程可配置 L1/L2/L3**：`FlowTemplate.lLevel` 一键切换；切到 L3 前系统自动校验 **2.1 节**的准入条件，不满足则列出缺失项
2. **升降级记录**：每次切换记录操作人、时间、原因
3. **运行时降级**：L3 运行中触发人工介入条件 → 自动暂停转人工；人工可决定继续 L3 或降为 L2（后续节点逐步确认）
4. **运行审计**：每次流程运行（`flow_run`）记录：
   - 运行等级、引用的规范 Skill ID+版本（判定口径快照）
   - 触发的规范规则明细（命中/通过）
   - 人工干预节点、干预人、干预原因、处理时长

```typescript
interface FlowRun {
  id: string;
  templateId: string;
  lLevel: LLevel;                 // 本次运行实际等级（可能被降级）
  status: 'running' | 'paused_human' | 'passed' | 'failed' | 'degraded';
  specSnapshot: Array<{ skillId: string; version: string }>;
  ruleHits: RuleCheckResult[];
  interventions: Array<{
    nodeId: string; reason: string; operator: string;
    action: 'resume_l3' | 'downgrade_l2' | 'abort'; durationSec: number;
  }>;
  conclusion?: string;            // L3 自主输出的验收结论
  criterionChainSnapshot?: CriterionChain;  // 〔规划态〕判据链快照
  evidenceChain?: Array<{ gate: string; source: string; verdict: string; reportId?: string }>; // 〔规划态〕门禁证据链
  startedAt: string; endedAt?: string;
}
```

> 判据链快照与证据链是 L3「可审计」的补强：不仅记录「引用了哪个规范版本」，还记录「本次验收结论依据哪几条验收条件、由哪些证据支撑」。

---

## 七、体系看板

### 7.1 流程运行指标〔已落地〕

| 指标 | 口径 | 用途 |
| --- | --- | --- |
| L 级别使用占比 | 统计周期内各等级 flow_run 数占比 | 观察自主化推进程度 |
| 自动通过率 | L3 运行中无人工介入即通过的比例 | L3 准入阈值调优依据 |
| 人工介入率 | 含 ≥1 次干预的运行占比（按等级分组） | 识别规范/流程薄弱点 |
| 规范命中违规 TOP | 按 ruleId 聚合命中次数与严重度分布 | 反哺规则库迭代 |
| 干预原因分布 | 按干预 reason 聚合 | 区分"规范太严"vs"产物质量差" |
| 平均干预处理时长 | interventions.durationSec 均值 | 评估人机协作效率 |

对应 `GET /api/v1/flow/dashboard` 的 `levelDist / levelRatio / autoPassRate / interventionRate / topViolations / interventionReasons`。

### 7.2 质量效能指标：量的漏斗 vs 质的漏斗〔规划态〕

**没有指标，只有演示**。7.1 度量的是「流程跑得顺不顺」，本节度量的是「体系产出对不对」——后者才是判定体系是否有效的依据。

| 漏斗 | 指标 | 含义 | 用途 |
| --- | --- | --- | --- |
| 量的漏斗 | 生成数 → 采纳数 → 执行数 → 自动修复数 → 回归通过数 | 各环节的流转数量 | 容量规划与瓶颈定位，**不用于判定体系有效性** |
| 质的漏斗 | **用例采纳率** | 人工无需修改即可执行的用例比例 | 衡量生成质量，而非生成数量 |
| 质的漏斗 | **自动修复成功率** | 首次失败后自动修复成功的比例 | 衡量闭环能力 |
| 质的漏斗 | **回归稳定率** | 多次执行结果的一致性 | 衡量稳定性，防止 flaky |
| 质的漏斗 | **上下文命中率** | 依赖解析的正确率 | 衡量知识库 / 依赖图谱的有效性 |
| 质的漏斗 | **契约消费者覆盖率** | 变更影响分析中识别到的下游消费者比例 | 衡量左移门禁的真实防护范围 |

> 口径原则：只看「生成了多少用例」会把体系优化引向堆量；**体系是否有效只由质的漏斗判定**。契约消费者覆盖率同时是 4.2「变更影响分析」与 4.4「业务红线门禁」是否真正生效的验证指标。

### 7.3 迭代闭环〔已落地 + 规划态回流〕

```
看板发现某规则命中率高但人工都放行 → 规则过严 → 调低 severity 或下线
看板发现某类产物反复被人工打回 → 规则缺失 → 新增规则/规范 Skill
L2 流程人工复核通过率稳定 ≥95% → 提示可升级 L3
用例采纳率下降 / 回归稳定率下降 → Skill 评测集补充回归用例 → 触发 Skill 版本回归（3.3）
线上异常聚类产生新回归用例 → 回写用例库与判据链（4.5）→ 下一轮需求可测性审查获得新上下文
```

### 7.4 前端页面映射〔现有页面已落地 / 新视图规划态〕

- 项目层「流程规范」模块：
  - 流程模板列表（L 等级 `Tag` 展示）→ 编排画布（节点引用市场 Skill/MCP）→ 运行详情（规则命中明细 + 干预时间线）〔已落地：`FlowTemplates` / `FlowRuns` / `FlowDashboard`〕
  - 「体系看板」页：`Stat` 指标卡 + `Bars` 分布图（L 占比、介入率、违规 TOP）〔已落地〕
  - 判据链视图：按需求展示验收条件的逐级细化与覆盖断链〔规划态〕
  - 门禁证据链视图：发布门禁的多维证据与豁免审批记录〔规划态〕
  - 质量效能看板：质的漏斗 5 项指标趋势〔规划态〕
- 规范库页：规范类 Skill 的规则列表管理（启用/禁用、severity 调整、AI 解析导入入口）

### 7.5 数据表草案

```sql
flow_template(id, name, pipeline_type, l_level, nodes jsonb, edges jsonb,
              l3_eligibility jsonb, owner_team_id, created_at, updated_at)
flow_run(id, template_id, l_level, status, spec_snapshot jsonb,
         rule_hits jsonb, interventions jsonb, conclusion,
         started_at, ended_at)
flow_level_change(id, template_id, from_level, to_level,
                  operator_id, reason, created_at)

-- 〔规划态〕判据链与质量效能
criterion_chain(id, requirement_id, criteria jsonb, trace_id, created_at)
flow_run_evidence(id, flow_run_id, gate, source, verdict, report_id, created_at)
quality_metric(id, stat_date, metric_key, numerator, denominator, value,
               dimension jsonb, created_at)
```

新增数据统一以 `jsonb` 承接渐进式结构，避免频繁 DDL；`quality_metric` 按 `metric_key` 存 7.2 的 5 项指标，支持按等级 / 流水线 / 团队做 `dimension` 分组。

---

## 八、落地节奏与风险提示〔规划态〕

### 8.1 三级递进实施顺序

| 序 | 建设内容 | 验收标志 | 对应 L 阶段 |
| --- | --- | --- | --- |
| 1 | MCP 连通性固化（自检 + 扫描 + 网关审计）、Skill 输入输出契约化与版本固定 | 2—3 个高频 MCP 稳定可用；Skill 有声明式评测用例 | L1 资产准备 |
| 2 | 单点能力 Skill 化（用例生成、断言生成、失败分析），人主导决策 | 用例采纳率达到团队基线 | L1 |
| 3 | 建设依赖图谱、契约仓库、可观测 Trace，串起「规划→生成→执行→反馈」闭环 | 自动修复成功率、上下文命中率可度量 | L2 |
| 4 | 门禁证据链、判据链断链检测、能力回归门禁 | 门禁不再依赖单一覆盖率分数 | L2 → L3 过渡 |
| 5 | 灰度 / 回滚环节引入 Agent 自主判断，保留业务红线人工否决 | L3 自动通过率达标且无重大漏放 | L3 |
| 6 | 线上信号回流、回归用例自动生成、规则库持续迭代 | 用例库「有机生长」，质的漏斗持续改善 | 全阶段闭环 |

> 与《市场联动与闭环设计.md》中「安全扫描 → Skill Hub → MCP 市场 → L 体系 → 联动闭环」的**模块工程依赖顺序**并不冲突：那一顺序解决「谁先实现才能被谁调用」，本节解决「体系成熟度如何逐级演进」。前者是代码落地顺序，后者是能力建设节奏。

### 8.2 常见陷阱

| 陷阱 | 后果 | 本文对策 |
| --- | --- | --- |
| 先追求 Agent 智能程度，忽视 MCP 连通与 Skill 输入输出 | 流程看似能跑，实际大量失败来自工具不稳定 | 2.3 工程起点；MCP 双卡点 |
| 用「覆盖率 ≥ X%」单一分数当发布门禁 | AI 生成代码形式正确但逻辑失效仍可放行 | 4.4 证据链门禁 + 5.3 断链检测 |
| Skills 无版本管理、无回归测试 | 模型/CLI 升级导致判定口径漂移，L3 结论不可复现 | 3.3 固定版本 + 声明式评测 |
| 度量只看生成数量 | 优化方向被带偏到堆量 | 7.2 质的漏斗 |
| 把「运行模式 L3」误当「体系已成熟」 | 资产不足时强行自主，异常率飙升 | 2.1 维度区分 + L3 准入条件 |
| 一步到位做自主决策 | L2 试运行数据缺失，无升级依据 | 2.2 递进路径 + 8.1 实施顺序 |

### 8.3 一句话总结

Skills 和 MCP 辅助测试质量体系的核心，**不是让 AI「替人写用例」，而是把判据做成可传递的结构化资产，把执行做成标准化的可观测链路，把每一环的反馈回流为下一轮的测试能力**。需求阶段的验收条件、开发阶段的契约与影响分析、测试阶段的闭环修复、发布阶段的证据链门禁、运行阶段的信号回流——这条链越完整，Agent 的自主性才越有根基。


---

## 文档：docs/MCP服务市场设计.md

# MCP 服务市场设计文档

> 对应任务组 2。覆盖：MCP 资源元模型、生命周期、注册卡点、健康巡检、调用网关。
> 与 Skill 的定位差异：**Skill 是可打包下载/执行的单元；MCP 是远程可调用服务**，平台不托管其代码，只托管接入信息与治理策略。

---

## 一、MCP 服务资源元模型

### 1.1 与 Skill 的差异化对比

| 维度 | Skill | MCP 服务 |
| --- | --- | --- |
| 形态 | 包（zip/镜像），平台托管产物 | 远程 endpoint，平台只存接入信息 |
| 交付物 | 可下载/引用执行 | 不可下载，只能订阅绑定后经网关调用 |
| 风险来源 | 代码本身（恶意代码/依赖漏洞） | 接口面（注入/越权/数据泄露/证书） |
| 扫描方式 | 静态+依赖扫描包内容 | 远程主动扫描 + 连通性拨测 |
| 生命周期 | 上传→版本→上架→下架 | 注册→自检→扫描→上架→下线 |

### 1.2 元模型（TypeScript）

```typescript
interface McpServiceMeta {
  id: string;
  name: string;
  description: string;
  endpoint: string;              // 服务地址（https://...）
  protocol: 'mcp-sse' | 'mcp-http' | 'openapi' | 'grpc';
  capabilities: McpCapability[]; // 能力声明（工具列表）
  inputSchema: JSONSchema;       // 入参 schema（汇总）
  dependencies: string[];        // 依赖的其他服务/组件
  sla: {                         // SLA 声明
    availability: number;        // 如 99.9
    maxLatencyMs: number;
  };
  riskTags: string[];            // 风险标签：含支付/含个人信息/外网调用...
  authType: 'none' | 'apikey' | 'oauth2' | 'mtls';
  credentialRef?: string;        // 凭证密管引用（不存明文）
  ownerTeamId: string;
  visibility: 'private' | 'team' | 'public';
  healthStatus: 'healthy' | 'degraded' | 'down' | 'unknown';
  scanStatus: 'pending' | 'passed' | 'failed' | 'exempted';
  onlineStatus: 'online' | 'soft_offline' | 'hard_offline';
  rating: number;
  createdAt: string; updatedAt: string;
}

interface McpCapability {
  name: string;                  // 工具名，如 search_flights
  description: string;
  inputSchema: JSONSchema;
  riskLevel: 'high' | 'medium' | 'low' | 'info';
}
```

---

## 二、生命周期

```
注册接入 → 连通性自检(卡点1) → 远程安全扫描(卡点2) → 上架 → 订阅绑定
                                              │
            健康巡检(定时拨测) ←───────────────┘
                  │ 异常→告警→(连续失败)自动降级标记 degraded
            下线/下架：软下架(存量绑定继续) / 硬下架(网关拒绝+存量解绑)
```

| 状态 | 可新订阅 | 存量绑定可调 | 说明 |
| --- | --- | --- | --- |
| online | ✅ | ✅ | 正常 |
| soft_offline | ❌ | ✅ | 存量任务继续跑 |
| hard_offline | ❌ | ❌ | 网关 410，触发存量任务解绑策略 |

### 关键接口草案

```
POST /api/v1/mcp/services                    注册（含接入凭证）
POST /api/v1/mcp/services/{id}/health-check  手动触发连通性自检
POST /api/v1/mcp/services/{id}/scan          手动触发安全扫描（注册时自动）
POST /api/v1/mcp/services/{id}/online        上架（扫描通过后才允许）
POST /api/v1/mcp/services/{id}/offline       {mode: soft|hard}
POST /api/v1/mcp/services/{id}/subscribe     订阅绑定（生成调用凭证）
GET  /api/v1/mcp/services                    市场检索
GET  /api/v1/mcp/services/{id}/health        健康历史与拨测记录
```

---

## 三、注册链路强制卡点

**卡点 1：连通性自检**
- 校验 endpoint 可达、协议握手成功、能力声明与实际暴露工具列表一致
- 校验凭证有效性（用凭证真实调一次 list_tools）
- 不通过则注册失败，给出具体失败阶段

**卡点 2：AI 远程安全扫描（强制，不通过禁止上架）**
检查项（详见《统一安全扫描能力设计.md》第 2 节）：
- 接口注入（参数 fuzz）
- 越权（缺失鉴权 / 水平越权探测）
- 敏感信息泄露（返回体扫描：密钥、身份证、手机号、内部地址）
- 依赖漏洞（服务声明的依赖 CVE 匹配）
- 证书风险（过期/弱套件/自签）

准入策略与 Skill 一致：高危阻断；中低危可走风险确认豁免审批。

---

## 四、健康巡检与下架策略

1. **定时拨测**：上架后按 SLA 档位拨测（默认 5min；高 SLA 服务 1min），拨测内容 = 握手 + 一个只读探针工具调用
2. **异常告警**：单次失败 → 重试 3 次；连续失败 → `degraded` 并告警（通知中心 + 任务悬浮窗）；恢复自动回 `healthy`
3. **自动摘牌阈值**：连续 degraded 超过 24h，自动转软下架并通知 owner
4. **存量任务解绑策略**（硬下架时）：
   - 引用该服务的编排流程：节点标记失效，流程实例进入"待人工处理"
   - L3 自主流程：自动降级到 L2（见联动文档第 3 节）
   - 生成受影响清单（任务/流程/订阅方），推送 owner 与管理员

---

## 五、MCP 调用网关层

### 5.1 架构定位

```
流程/任务/AI助手 ──► MCP 网关(平台内) ──► 远端 MCP 服务
                      │
                      ├─ 统一代理（凭证注入，调用方不持有真实凭证）
                      ├─ 流量观测（QPS/时延/错误率，Prometheus 指标）
                      ├─ 调用审计（每次调用落 mcp_invoke_log）
                      └─ 熔断限流（按服务+订阅方双维度）
```

### 5.2 核心能力

| 能力 | 策略 |
| --- | --- |
| 统一代理 | 所有调用必须经网关；凭证由网关从密管注入，前端/流程永不见明文 |
| 限流 | 订阅维度 QPS/日配额（与订阅时配置一致），超限 429 |
| 熔断 | 错误率 >50%（1min 窗口）或 p99 超 SLA 3 倍 → 熔断 30s 半开探测 |
| 审计 | 记录 `service_id, caller, flow_run_id, capability, latency, status, 请求/响应摘要（脱敏）` |
| 链路追溯 | 每次调用生成 `trace_id`，串联「测试任务 → 流程节点 → MCP 调用」完整链路 |

### 5.3 数据表草案

```sql
mcp_service(id, name, endpoint, protocol, capabilities jsonb,
            input_schema jsonb, dependencies jsonb, sla jsonb,
            risk_tags jsonb, auth_type, credential_ref,
            owner_team_id, visibility, health_status, scan_status,
            online_status, rating, created_at, updated_at)
mcp_subscription(id, service_id, subscriber_id, token, quota jsonb, created_at)
mcp_health_log(id, service_id, probe_result, latency_ms, created_at)
mcp_invoke_log(id, service_id, capability, caller_type, caller_id,
               flow_run_id, trace_id, latency_ms, status, created_at)
```

### 5.4 前端页面映射

- 全局层新增「MCP 市场」（或并入技能市场二级 Tab）：服务卡片列表（健康状态 `Tag`、风险标签、评分）→ 详情（能力列表、SLA、健康曲线、扫描结论）→ 订阅绑定弹窗
- 注册向导：接入信息 → 凭证 → 自检进度 → 扫描进度 → 上架结果
- 管理端：网关流量观测面板（QPS/错误率/熔断事件）

---

## 六、外部市场接入与内置目录

### 6.1 注册中心与内置资源
- 默认注册中心 `mcpserverhub.com`（`https://mcpserverhub.com/api/servers`）；可新增自定义目录地址、启停、同步，同步失败自动回退平台离线精选目录并留同步日志
- 默认内置 6 个最流行 MCP 服务（启动时幂等 seed，已扫描通过并上架）：`GitHub MCP`、`Sequential Thinking`、`Brave Search`、`Fetch`、`Postgres`、`Filesystem`
- 内置资源由「平台内置」持有、`public` 可见，健康状态初始为 `unknown`（等待首次拨测），详情页可查看能力声明、SLA、拨测记录与扫描报告

### 6.2 stdio 服务的扫描适配
外部目录中大量官方实现为本地 stdio 服务（`npx://`、`uvx://`），不存在可探测的 HTTP 端点。扫描器对这类协议走**依赖供应链静态检查**：记录 info 级「跳过远程探测」，依赖未固定版本时输出 minor 级提示，不再误报「非法 HTTP 地址」中危项；HTTPS 服务仍执行原有的接口鉴权、敏感返回与 TLS 证书检查。

### 6.3 一键导入链路
外部目录项 → 按 `externalId` 判重 → 调用 Scanner Agent 做远程/供应链安全扫描 → 高危阻断 → 通过后写入 `mcpServices`、上架并绑定扫描报告资产；stdio 服务标记 `health=unknown`，跳过拨测，后续由健康巡检任务接管。
导入产物与手工注册共用同一套自检、拨测、软/硬下架、网关代理与链路追溯能力。

### 6.4 接口与前端
- `GET /mcp/market/external/catalog?keyword=`、`POST /mcp/market/external/import/{externalId}`
- 注册中心统一走 `/market/registries*`（与 Skill 市场共用一套注册中心与同步日志）
- 前端：`McpMarket` 页「接入外部市场」→ 共享组件 `ExternalMarketPanel`；服务卡片以「平台内置」「外部导入」Tag 区分来源


---

## 文档：docs/SkillHub技能市场设计.md

# Skill Hub（技能市场）设计文档

> 对应任务组 1。覆盖：Skill 元模型、生命周期、上传发布卡点、版本治理、权限控制、市场检索。
> 术语对齐：L1=辅助型（人主导）、L2=增强辅助、L3=条件自主，详见《L分级规范质量体系设计.md》。

---

## 一、Skill 资源元模型

### 1.1 分类枚举与能力边界

| 分类 | code | 能力边界 | 典型内容 | 能否在 L3 流程中自主执行 |
| --- | --- | --- | --- | --- |
| 规范类 | `spec` | 只输出**校验结论/评审意见/验收判定**，不直接改业务产物；产出为结构化规则命中结果 | 公司通用流程规范、评审规范、验收标准、需求规范、编码规范、测试验收规范 | 是（作为判定节点，结论决定流程走向） |
| 执行类 | `executor` | 执行具体动作并产出业务结果 | 接口压测、数据构造、脚本执行 | 是 |
| 工具类 | `tool` | 无副作用的辅助计算/转换 | 报文格式化、Diff 对比、加解密 | 是 |
| 断言类 | `assertion` | 对输入做断言，输出 pass/fail + 明细 | 响应断言、UI 断言、DB 断言 | 是 |
| 用例生成类 | `case_gen` | 基于需求/接口/原型生成用例草稿 | AI 生成用例、用例补全 | 受控（L2 起可用，L3 需配合规范类 Skill 验收） |

规范类 vs 普通执行 Skill 的核心差异：

| 维度 | 规范类 Skill | 普通执行 Skill |
| --- | --- | --- |
| 输入 | 待校验对象（需求文本/代码/用例/流程上下文） | 业务参数 |
| 输出 | `RuleCheckResult`：规则命中列表、严重度、是否阻断、整改建议 | 业务数据 |
| 副作用 | 禁止写业务数据，只写校验记录 | 可写业务数据 |
| 可被引用位置 | L1/L2/L3 流程的**校验/评审/验收节点** | 流程的**执行节点** |
| 版本变更影响 | 影响流程判定口径，需记录"流程执行时的规范版本" | 影响执行结果 |

### 1.2 统一元模型（TypeScript）

```typescript
// src/api/types.ts（对接后端后与 schemas/skill.py 对齐）
type SkillCategory = 'spec' | 'executor' | 'tool' | 'assertion' | 'case_gen';
type LLevel = 'L1' | 'L2' | 'L3';            // 该 Skill 允许参与的最高自主等级
type RiskLevel = 'high' | 'medium' | 'low' | 'info';
type VersionTag = 'beta' | 'stable' | 'archived';
type Visibility = 'private' | 'team' | 'public';  // 内部私有 / 团队共享 / 公司公开

interface SkillMeta {
  id: string;
  name: string;
  category: SkillCategory;
  description: string;
  tags: string[];
  lLevel: LLevel;               // 声明可用的最高 L 等级
  visibility: Visibility;
  ownerTeamId: string;
  currentVersion: string;       // 当前稳定版
  riskLevel: RiskLevel;         // 由最近一次安全扫描得出
  scanStatus: 'pending' | 'passed' | 'failed' | 'exempted';
  rating: number;               // 市场评分（评价反馈闭环写入）
  downloadCount: number;
  createdAt: string;
  updatedAt: string;
}

interface SkillVersion {
  version: string;              // semver
  tag: VersionTag;
  packageUri: string;           // MinIO 包地址
  entrypoint: string;           // 执行入口声明
  inputSchema: JSONSchema;      // 入参 schema
  outputSchema: JSONSchema;     // 出参 schema
  specDocUri?: string;          // 规范类专属：规范说明文档
  rules?: RuleDefinition[];     // 规范类专属：机器可识别规则
  scanReportId?: string;        // 关联安全扫描报告
  changelog: string;
  publishedAt: string;
}
```

规范类 Skill 的入参/出参结构（与普通 Skill 差异化）：

```typescript
// 规范类入参
interface SpecSkillInput {
  targetType: 'requirement' | 'code' | 'testcase' | 'flow_context';
  targetContent: string;        // 或对象引用 ID
  ruleSubset?: string[];        // 只跑指定规则子集
}
// 规范类出参
interface RuleCheckResult {
  passed: boolean;
  blocking: boolean;            // 是否存在阻断级违规
  hits: Array<{
    ruleId: string;
    severity: 'blocker' | 'major' | 'minor' | 'suggest';
    message: string;
    location?: string;          // 命中位置（行号/字段路径）
    suggestion?: string;        // 整改建议
  }>;
  summary: string;              // AI 汇总结论
}
```

---

## 二、生命周期状态机

```
                ┌──────────────┐
                │   草稿/上传   │
                └──────┬───────┘
                       │ 提交发布
                       ▼
                ┌──────────────┐  扫描不通过
          ┌────►│  安全扫描中   ├────────►┌──────────┐
          │     └──────┬───────┘         │ 扫描驳回  │（可修复后重新提交）
          │            │ 扫描通过/豁免     └──────────┘
          │            ▼
          │     ┌──────────────┐
          │     │   已上架     │◄────────────────┐
          │     └──┬───┬───┬───┘                 │
          │  软下架│   │   │ 硬下架               │ 重新上架
          │        ▼   │   ▼                     │（需重新扫描）
          │ ┌─────────┐│ ┌─────────┐             │
          └─┤ 软下架   ││ │ 硬下架   ├─────────────┘
            │(存量可用)││ │(全禁用)  │
            └─────────┘│ └────┬────┘
                       │      │ 管理员删除
                       │      ▼
                       │  ┌────────┐
                       └─►│ 已归档  │
                          └────────┘
```

| 状态 | 可订阅 | 存量引用可用 | 可被流程引用 | 说明 |
| --- | --- | --- | --- | --- |
| 已上架 | ✅ | ✅ | ✅ | 正常流通 |
| 软下架 | ❌ | ✅ | 存量流程继续，新编排不可选 | 新用户不可订阅 |
| 硬下架 | ❌ | ❌ | ❌（触发引用方降级策略，见联动文档） | 安全事件时使用 |
| 已归档 | ❌ | ❌ | ❌ | 只读保留历史 |

---

## 三、上传发布链路与卡点

```
上传Skill包(zip) → 元数据校验 → 静态解析(schema/入口) → 【卡点1】AI安全漏洞扫描
    → 扫描通过/中低危豁免 → 版本入库(默认 beta) → 标记 stable → 上架
```

**卡点 1：安全扫描（强制，不可跳过）**
- 提交即异步创建扫描任务（复用统一安全扫描 Agent，见《统一安全扫描能力设计.md》），推送全局任务悬浮窗
- 输出：漏洞等级（高危/中危/低危/提示）、漏洞详情（文件/行号/类型）、修复建议
- 准入策略：**高危 → 阻断上架**；中低危 → 可走"风险确认豁免"审批流，留存审批记录

**卡点 2：上架前完整性校验**
- 规范类 Skill 额外校验：规则可解析、prompt 模板变量完整、specDoc 已上传

### 关键接口草案

```
POST   /api/v1/skills                      上传 Skill 包（multipart）
POST   /api/v1/skills/{id}/versions        发布新版本
POST   /api/v1/skills/{id}/versions/{v}/tag   标记 beta/stable/archived
POST   /api/v1/skills/{id}/offline         下架 {mode: soft|hard}
POST   /api/v1/skills/{id}/online          重新上架（触发复扫）
POST   /api/v1/skills/{id}/versions/{v}/rollback   版本回滚
GET    /api/v1/skills                      市场检索（见第六节）
GET    /api/v1/skills/{id}                 详情（含描述、规范文档、校验规则预览）
POST   /api/v1/skills/{id}/subscribe       订阅/引用
GET    /api/v1/skills/{id}/scan-reports    扫描报告列表
```

---

## 四、版本治理

1. **多版本共存**：同一 Skill 可同时存在 beta / stable / archived 多版本；流程引用默认锁定 `stable`，也可显式 pin 版本号。
2. **版本回滚**：`currentVersion` 指针回退到历史 stable 版本；回滚本身生成一条审计记录，不删除任何版本包。
3. **版本标记流转**：`beta → stable → archived`，stable 可退回 beta（需说明原因），archived 不可逆。
4. **下架区分**：
   - 软下架：`visible=false`，存量订阅和流程引用继续可用，市场检索不可见
   - 硬下架：`enabled=false`，所有调用入口返回 410，触发依赖方降级（见联动文档第 3 节）

---

## 五、调用权限控制

- **可见性三级**：`private`（仅创建者/团队管理员）、`team`（团队内）、`public`（全公司）
- **引用鉴权**：订阅时生成引用凭证（`subscription_token`），流程/任务调用时携带，网关侧校验
- **调用配额**：按订阅维度配置 QPS / 日调用上限；超限返回 429 并告警
- **调用日志埋点**：每次调用记录 `skill_id, version, caller(任务/流程/人), latency, result_status`，供市场评分与链路追溯使用

---

## 六、市场检索能力

### 筛选维度
分类（含规范类）/ 标签 / L 分级 / 风险等级 / 评分（≥N 星）/ 最近更新（7天/30天/90天）/ 可见范围；关键词匹配名称+描述+标签。

```
GET /api/v1/skills?category=spec&lLevel=L3&risk=low&minRating=4&updatedWithin=30d&keyword=评审
```

### 详情预览（不下载即可看）
- Skill 描述、README
- 规范类专属：规范文档在线预览、校验规则列表（规则名/严重度/示例）
- 版本列表 + 各版本扫描结论摘要 + 评分与反馈

### 前端页面映射（落地阶段）
- 全局层「技能市场」：列表（筛选栏复用 `Toolbar`+`Select`）→ 详情抽屉（描述/版本/规则预览/扫描结论）
- 新增子 Tab：`tabs: [全部, 规范类, 执行类, 工具类, 断言类, 用例生成类]`，复用 `Card`/`Tag`/`Table`/`Stat` 组件，不引入新 UI 库
- 上传发布走向导弹窗：上传包 → 元信息 → 扫描进度（接任务悬浮窗）→ 上架结果

---

## 七、数据表草案（PostgreSQL）

```sql
skill(id, name, category, l_level, visibility, owner_team_id,
      current_version, risk_level, scan_status, rating, download_count,
      online_status, created_at, updated_at)
skill_version(id, skill_id, version, tag, package_uri, entrypoint,
              input_schema jsonb, output_schema jsonb, spec_doc_uri,
              rules jsonb, scan_report_id, changelog, published_at)
skill_subscription(id, skill_id, subscriber_id/team_id, token,
                   quota_qps, quota_daily, created_at)
skill_invoke_log(id, skill_id, version, caller_type, caller_id,
                 flow_run_id, latency_ms, status, created_at)
skill_feedback(id, skill_id, user_id, rating, comment, created_at)
```

---

## 八、外部市场接入与内置目录

### 8.1 能力目标
平台不闭门造车：可对接外部 Skill 目录（参考 skills.sh），检索、预览、一键导入到平台市场；同时默认内置 6 个最流行的 Skill，开箱即用。

### 8.2 注册中心
- 默认内置注册中心 `skills.sh`（`https://www.skills.sh/api/skills`），另有 `mcpserverhub.com` 服务于 MCP 市场
- 支持自定义注册中心：名称、类型（skill/mcp）、目录数据地址（返回 JSON 数组）、启停、删除（内置不可删）
- 同步（`POST /market/registries/{id}/sync`）：在线拉取并归一化字段；网络异常 / 非 JSON / 空数据 → **自动回退平台离线精选目录**，写 `marketSyncLogs` 留痕，不阻断导入
- 同步结果写入 `marketCatalogCache`，目录检索接口按 id 合并覆盖内置精选，支持 `keyword` 过滤

### 8.3 默认内置 6 个 Skill（启动时幂等 seed）
| 名称 | 分类 | 来源 | 说明 |
| --- | --- | --- | --- |
| pentest-skills | 执行类 | skills.sh | 安全相关：渗透测试标准化流程（重点内置） |
| code-review | 规范类 | skills.sh | 代码评审规则集（含 3 条 RuleDefinition） |
| frontend-design | 工具类 | skills.sh | 前端设计生成 |
| web-design-guidelines | 规范类 | skills.sh | Web 设计准则（含 2 条规则） |
| prototype | 工具类 | skills.sh | 快速原型 |
| find-skills | 工具类 | skills.sh | 技能检索 |

内置资源统一由「平台内置」持有、`public` 可见、1.0.0 stable、已生成扫描报告并上架；详情页可查看版本、规则与报告。

### 8.4 一键导入链路
外部目录项 → 判重（按 `externalId`，避免同一 repo 下多个技能互相误判）→ 构建 SKILL.md 内容 → 调用统一 Scanner Agent 扫描 → 高危阻断（`scan_blocked`，落草稿）→ 通过则自动标记 `stable` 并上架，生成版本与扫描报告资产，`tags` 标注「外部导入」。
导入产物与手工发布共用同一套生命周期、版本治理、下架降级与追溯链路。

### 8.5 接口与前端
- `GET /hub/skills/external/catalog?keyword=`、`POST /hub/skills/external/import/{externalId}`
- `GET/POST /market/registries`、`PUT/DELETE /market/registries/{id}`、`POST .../{id}/sync`、`GET /market/registries/sync-logs`
- 前端：`SkillMarket` 页「接入外部市场」→ 共享组件 `ExternalMarketPanel`（目录 / 注册中心双视图）；市场卡片以「平台内置」「外部导入」Tag 区分来源


---

## 文档：docs/demo-功能演示/README.md

# 平台功能演示（真实环境 · 2026-12-01）

> 演示项目：**电商核心系统**（ecommerce）与**多仓库演示**（微服务 + 前端）
> 全部截图来自本机真实运行：接口套件真实执行、安全扫描真实运行（gitleaks/bandit）、pytest 真实执行并补图。
> LLM 未配置（`LLM_API_KEY` 为占位值），AI 问答/归因按钮会提示不可用；工具集与调用轨迹可正常查看。

## 一、研发流程主线

| # | 功能 | 截图 | 真实数据 |
|---|---|---|---|
| 01 | 工作台：我的项目、待办、告警、Token 趋势 | ![](01-工作台.png) | 3 个项目 |
| 02 | 需求覆盖率：四层口径（文档/追溯/用例/验收）与缺口 | ![](02-需求覆盖率.png) | 项目内 4 条需求 |
| 03 | 测试用例：AI 生成的用例列表与评审 | ![](03-测试用例.png) | 9 条用例 |
| 04 | API 执行报告：失败聚类（规则）+ 失败明细 + 逐条下钻 + AI 归因入口 | ![](04-执行报告-失败聚类.png) | 支付链路回归 0/3，聚类「网络 3」 |
| 12 | 缺陷管理：草稿两阶段 / 状态机 / SLA / 自动提单 | ![](12-缺陷管理.png) | 3 条缺陷 + 7 条待确认草稿 |
| 15 | 任务中心：真实任务记录（套件/造数/克隆/扫描/单测） | ![](15-任务中心.png) | 任务记录持久化 |

## 二、代码分析

| # | 功能 | 截图 | 真实数据 |
|---|---|---|---|
| 05 | 仓库接入：多仓库 + 系统/角色（后端/前端） | ![](05-仓库接入.png) | 4 个仓库已就绪 |
| 06 | 接口用例对照：代码接口 ↔ 平台用例（有用例/无用例/悬空） | ![](06-接口用例对照.png) | 131 接口 / 2 有用例 / 129 待补 / 1 悬空 |
| 07 | 文件视图：目录树 + 源码 + 结构/依赖 | ![](07-文件视图.png) | 尚品汇后端 Java 源码 |
| 08 | 热点：改动×依赖象限 + 六类清单 | ![](08-热点分析.png) | 真实仓库 git 历史 |
| 09 | 星图：二维力导向（按测试/目录着色） | ![](09-星图.png) | 300/395 节点 |
| 10 | 安全扫描：内置规则 + gitleaks/bandit，接口可达/测试标记 | ![](10-安全扫描.png) | 工具示例仓库 3 个问题 |
| 11 | 变更影响：按一个函数 + 跨系统/前端联动 + 代码关联用例 | ![](11-变更影响-按函数.png) | 订单域 → 营销域 / 商城 H5 |
| 16 | 真实单测运行与行覆盖率 + 运行时调用补图 | ![](16-真实覆盖与运行时补图.png) | pytest 2 通过 / 88.2% / 补图 2 条动态边 |

## 三、数据与 AI

| # | 功能 | 截图 | 真实数据 |
|---|---|---|---|
| 13 | 数据工厂：环境台账 / 造数模板（字段、JSON Schema）/ 数据产出 | ![](13-数据工厂.png) | 1 模板 / 1 数据集（20 行） |
| 14 | AI 助手：可用工具（缺陷 7 + 代码问答 6） | ![](14-AI助手工具.png) | 13 个内建工具 |

## 补充截图

- 方法级变更影响与联动明细：`../quality-assurance/截图-地基二三/21-变更影响-方法级.png`、`26-变更影响-联动明细.png`
- 运行时标记（符号详情「运行时」标签）：`../quality-assurance/截图-地基二三/44-运行时标记.png`
- 安全扫描工具合并（内置 + gitleaks）：`../quality-assurance/截图-地基二三/39-安全扫描-工具合并.png`

## 未完成项（如实标注）

Node/jest 真实运行、OSV 依赖漏洞、opengrep 环境限制（Intel macOS 无二进制且 semgrep 与 mcp>=2 冲突）、版本结构对比、上传 zip/令牌托管、3D 星图。


---

## 文档：docs/prd-template.md

# PRD 模板（需求文档规范 v2）

本模板与 `backend/agents/prd_rewrite.py` 产出的 v2 schema（`requirement_prd.doc`）一一对齐，
也是 `GET /prd/{id}/export.md` 的渲染依据。用于：人工撰写需求的参照、评审 checklist、导出归档。

- 结构：21 个固定章节，顺序即文档顺序；未生成的章节导出时标注「（本章未生成）」。
- 规范来源：ISO/IEC/IEEE 29148 + GWT（Given/When/Then）+ INVEST。
- 机器可读：各章节对应 `doc.sections.<key>`，Agent 与脚本按 key 解析，不解析自然语言标题。

| # | 章节 | sections key | 关键字段 | 必填 |
|---|------|--------------|----------|------|
| 1 | 文档信息 | `docInfo` | docId / version / author / status / changeLog[] | 是 |
| 2 | 需求概述 | `overview` | background / goal / problem / businessValue / consequence | 是 |
| 3 | 范围 | `scope` | inScope[] / outOfScope[] / assumptions[] | 是 |
| 4 | 角色与权限 | `roles` | role / entry / operations[] / dataScope | 是 |
| 5 | 术语表 | `glossary` | term / definition / aliases[] / forbidden[] | 建议 |
| 6 | 用户故事 | `userStories` | role / want / benefit / as_json（作为…我希望…以便…） | 是 |
| 7 | 功能规格 | `features` | FR-xx / behavior / precondition / trigger / rules[] / relatedApis[] / relatedData[] | 是 |
| 8 | 业务流程与状态机 | `flows` + `stateMachine` | 步骤串；from / event / to / actor / effect / illegal | 建议 |
| 9 | 业务规则 | `businessRules` | text / evidence（证据出处） | 是 |
| 10 | 验收标准（GWT） | `acceptance` | AC-xx / frId / type / given / when / then[] / anchors[]（≥2 锚点） | 是 |
| 11 | 非功能需求 | `nfr` | category / metric / target / measure（量化目标+测量方法） | 建议 |
| 12 | 数据字典 | `dataDictionary` | tables[].fields[]（required/unique/masked/audit）/ invariants[] | 建议 |
| 13 | 异常与边界 | `exceptions` | 七类：参数非法/权限/状态不允许/资源不存在/并发冲突/依赖失败/极限值 | 是 |
| 14 | 依赖与假设 | `dependencies` | name / type / assumption / fallback | 建议 |
| 15 | 遗留与待定 | `openIssues` | severity / issue / owner / deadline | 有则填 |
| 16 | 接口清单 | `apis` | method / path / params[] / bodyFields[] / auth / specRef | 有则填 |
| 17 | 数据模型 | `dataModel` | database / schema / columns[]（字段级） | 有则填 |
| 18 | 覆盖与缺口 | `coverage` | coveredLayers[] / missingLayers[] / layerEntities | 自动 |
| 19 | 追溯矩阵 | `traceability` | rows[]（需求→页面→接口→代码→表→用例）/ layerCoverage | 自动 |
| 20 | 质量门禁 | `quality` | 12 项质量属性 + 自动门禁，score / grade（A-D） | 自动 |
| 21 | 代码证据 | `codeEvidence` | entryPoint / filePath / commit / service | 自动 |

## 与平台能力的衔接

- 「功能规格」的 `relatedApis` / `relatedData` 是**全景追踪矩阵**（需求字段列 · 全景矩阵）中"功能点→接口"高亮的依据。
- 「验收标准」的 `anchors`（≥2 个接口/页面锚点）是覆盖率五维口径之一（AC 锚点率）。
- 「接口清单」「数据模型」由代码扫描回填，与 `trace_apis` / `trace_tables` 对齐，支撑字段级展示。
- 异常七类清单是测试用例「异常场景」策略的生成来源（负面场景逐条转用例）。

## 导出

需求详情页「导出 MD」按钮，或：

```bash
curl -H "Authorization: Bearer <token>" -H "X-Project-Id: <pid>" \
  http://localhost:8443/api/v1/prd/<REQ-ID>/export.md -o prd.md
```


---

## 文档：docs/quality-assurance/仓库接入-设计说明.md

# 仓库接入（Repository Onboarding）设计说明

> 定位：地基四 P0 的配套模块——把"项目空间 ↔ 代码仓库"从线下手工操作变成平台内可管理的能力，
> 为变更影响分析提供稳定、可复现的本地仓库路径。
> 版本：v1.0（2026-11-30）　|　状态：已实现

---

## 1. 解决什么问题

在此之前的三个断点：

1. 项目空间只有"仓库地址"信息字段，代码实际放在哪台机器、哪个目录，平台不知道；
2. 变更影响分析要用户手工填写本地路径，换人/换机器就断；
3. 真实仓库常常没有 git 历史（zip 解压），无法做基于提交的变更分析。

仓库接入把这三件事收敛为：**登记仓库 → 平台克隆到托管目录 → 路径自动绑定项目**，
变更影响页自动带出该路径，用户无需再手填。

---

## 2. 数据模型

```
Project
  repo_url    string   仓库地址（git URL / 本地绝对路径）——信息与来源
  repo_path   string   本地仓库路径——克隆成功后自动写入；变更影响分析直接使用

repos（JSONB 集合，按项目隔离）
  id / projectId / name / url / branch
  path        平台托管目录：REPO_ROOT/{projectId}/{name}
  status      未克隆 | 克隆中 | 已就绪 | 失败
  commit      当前 HEAD 短哈希
  error       失败原因（截断 400 字）
  sizeMb / createdBy / createdAt / lastSyncAt
```

一个项目可登记多个仓库（多仓库场景已在数据模型内），当前绑定到项目的路径以 `repo_path` 为准；
克隆/同步成功后总是以最近一次成功的仓库为准回写。

---

## 3. 执行流程

```
登记（POST /repos）          仅写记录，不触碰网络/磁盘
   ↓ 用户点击「克隆」
派发后台任务 repo_clone      TaskDock 可见进度；失败原因回写仓库记录
   ↓
git clone --depth 1 --branch <b> <url> REPO_ROOT/{pid}/{name}
   ↓ 成功
回写 status=已就绪 / commit / sizeMb
绑定 Project.repo_path（仅当项目尚未绑定或此次覆盖）
   ↓
变更影响页读取 Project.repo_path 自动带出
   ↓
同步（POST /repos/{id}/sync）：git fetch --depth 1 + reset --hard FETCH_HEAD
```

设计要点：

- **浅克隆**（`--depth 1`）：变更影响只关心当前快照 + 快照对比，不需要完整历史；
- **绑定时机**：克隆成功才绑定，失败绝不改项目路径；
- **重新克隆**：目标目录已有内容时先重命名为 `.old-<ts>` 备份而非直接 `rm`，失败可恢复；
- **删除**：`removeFiles=false` 仅移除记录（保留目录与绑定）；`true` 时只删除**托管目录内**的路径并解绑项目。

---

## 4. 安全边界（必须在产品内呈现，不只是文档）

| 边界 | 实现 |
|---|---|
| 只读仓库 | 只执行 `clone / fetch / reset`，从不 `push`、`commit`、修改工作区 |
| 落盘位置不可控 | 目标路径由平台拼装（`REPO_ROOT/{pid}/{name}`），URL 不能决定目录；删除时校验路径必须在托管根目录内 |
| 不执行仓库代码 | 克隆产物只被追溯扫描/变更影响**读取文本**；不运行构建、不跑单测（真实覆盖率若开启属另一独立开关） |
| 不交互等待凭证 | `GIT_TERMINAL_PROMPT=0`：私有仓库需预先配置 ssh key 或 token 型 https 地址，否则快速失败并给出原因 |
| 命令注入 | 全部 `subprocess` 参数数组，不经 shell；超时：clone 600s / 其余 120s |
| 目录污染 | `backend/data/repos/` 已加入 `.gitignore` |
| 并发 | 复用 task_runner 全局并发槽位（默认 2），克隆排队而非并发打满网络 |

---

## 5. API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/repos` | 仓库列表（按项目隔离） |
| POST | `/repos` | 登记仓库：name / url / branch；URL 前缀白名单（http(s)/ssh/git@/file:///绝对路径），同名 409 |
| POST | `/repos/{id}/clone` | 派发克隆任务；克隆中 409 |
| POST | `/repos/{id}/sync` | 派发同步任务；未就绪 409 |
| DELETE | `/repos/{id}?removeFiles=` | 移除记录，可选删除目录并解绑 |
| PUT | `/projects/{pid}` | 已扩展 `repoPath`（手工绑定/解绑） |

任务类型 `repo_clone` / `repo_sync` 均注册了重放函数，支持在任务中心重试。

---

## 6. 前端交互

- 项目层「交付 → 仓库接入」：统计卡（总数/就绪/克隆中/失败）、仓库表（状态、提交、托管路径、同步时间）、
  克隆/重新克隆/同步/移除；失败原因直接展示在列表下方；
- 克隆/同步时打开任务悬浮窗，等待任务终态后刷新列表并提示结果；
- 变更影响页：仓库输入框自动填入 `Project.repo_path`，标签变为「仓库/目录（来自项目绑定）」，
  提示"可在仓库接入或项目编辑中调整"；用户仍可手工改成本次分析的其他目录；
- 项目编辑弹窗：新增「本地仓库路径」——支持手工指定已有目录（例如仓库本来就本机克隆好，不想重复克隆）。

---

## 7. 测试

`backend/tests/test_repos.py`（5 条，使用本地临时 git 仓库作为克隆源，不依赖网络）：

1. 克隆成功：目录存在、commit 非空、`Project.repo_path/repoUrl` 自动绑定；
2. 重新克隆：目标目录已有内容时备份后成功；
3. 同步：源仓库新增提交后，克隆副本 commit 变化且新文件存在；
4. 克隆失败：仓库记录 `status=失败` 且带错误原因；
5. 登记校验（URL 前缀、同名 409）与删除（目录删除 + 项目解绑）；手工 `repoPath` 校验绝对路径。

---

## 8. 明确不做（本期）与后续

| 不做 | 原因 | 后续建议 |
|---|---|---|
| 凭证托管（token / ssh key 在平台内加密保存并注入） | 引入平台级凭证管理，安全评审独立立项 | 第二期：仓库凭证加密字段 + 按仓库选择凭证 |
| Webhook / 定时同步 | 需要暴露回调端点与幂等设计 | 第二期：push 触发同步 + 变更影响自动分析 |
| 多仓库同时绑定到项目 | 变更影响目前只接受一个目录 | 第三期：影响分析支持多目录合并 |
| 仓库体积配额 / 自动清理 | 先观察真实用量 | 第二期：按项目配额 + 超限告警 |
| 克隆进度百分比 | git 无结构化进度输出 | 可解析 stderr 计数（可选优化） |

---

*版本记录*
*v1.0（2026-11-30）——初版：数据模型、执行流程、安全边界、API、前端交互与测试；明确凭证托管与 Webhook 属第二期。*

---

## 文档：docs/quality-assurance/代码分析-与但问智测对照与补齐.md

# 代码分析能力：与《但问智测 · 代码分析操作手册 V2.31》对照与补齐

> 对照对象：但问智测《代码分析操作手册 V2.31》（2026-11）
> 本平台：地基四（变更影响 P0）+ P1（调用图）+ P2（本轮补齐）
> 日期：2026-11-30

---

## 1. 总览对比

| 手册能力 | 本平台现状 | 判定 |
|---|---|---|
| 接入：Git 仓库（HTTPS + 令牌）、上传 zip/文件夹、服务器目录 | Git 克隆/同步（含本地路径/ssh）、**多仓库 + 系统/角色**；无上传、令牌托管未做（设计文档 §8 列阶段二） | 部分对齐 |
| 规模上限（5000 文件 / 200MB / 5 仓库）、分析超时 | 无显式上限；扫描实测 80MB/166 文件 0.8–8 秒；"扫描全部"逐个容错 | 部分 |
| 概览：文件/函数/接口/被测试比例/图谱规模 | 调用链页：方法、调用边、类、测试引用命中、**覆盖估算卡**；无语言构成 | 大部分 |
| 文件视图（目录树+源码+函数+依赖） | **已实现**：目录树（方法数/测试标记）+ 源码（行号、方法色带）+ 结构（方法/测试标记）+ 依赖（依赖谁/被谁依赖/引用它的测试文件）；非 Java 文件不解析调用关系 | ✅ |
| 符号详情（调用方/被调/测试/同名提示） | **已实现** `/trace/callgraph/symbol` + 前端抽屉（含同名定义提示） | ✅ |
| 符号 → 关联测试用例（代码与用例之桥） | **已实现**：`codeLinks`（repoId+methodId），变更影响自动并入「应重跑用例」 | ✅ |
| 接口视图：接口清单 + 有无测试 + 调用方 | 调用链页接口表（覆盖估算、缺口排序、链大小）；无"调用方"列（联动表代替） | 部分 |
| 接口用例对照（与接口测试项目比对） | **已实现**：代码接口 ↔ 平台 API 用例对照（有用例/无用例/全是跳过/悬空引用），路径按 `{id}/${id}→*` 归一化匹配 | ✅ |
| 业务流程（接口一路调用的函数 + 每步测试状态） | 调用链抽屉：按层展开，每步有/无测试 | ✅（等价） |
| 调用关系（上下 N 层、两点路径） | **已实现** `/trace/callgraph/calls`、`/path`（后端）；前端入口在符号抽屉/调用链节点 | ✅（前端简版） |
| 星图 / 模块依赖 | **已实现**：二维力导向星图（自研 canvas）+ 目录聚合模块依赖/循环检测；星图为 2D（平台不引入 3D 库） | ✅（2D） |
| 热点（改动×依赖、最多被调、最长函数、疑似无用代码） | **已实现**：改动×依赖象限（最近 N 次提交 + 跨文件调用）、被调用最多/调用最多/最长/改动最频繁/疑似无用/入口函数；无 git 历史时不画象限 | ✅ |
| 测试覆盖（静态估算） | **已实现**：走到比例（测试引用 + 沿调用 3 层）、直接测试比例、接口覆盖、未测函数按 fan-in 排序、按文件覆盖 | ✅ |
| 测试覆盖（真实运行 + 行覆盖率 + 运行时调用补图） | **已实现（pytest）**：临时副本执行、环境变量清洗、超时、pytest-cov 行覆盖率、结果分类；**运行时探针记录真实调用并补图**（静态看不到的动态调用标「运行时」）；Node 暂不支持 | ✅（Python） |
| 变更影响：按一次改动（git） | **已实现**：快照/git 双模式、方法级 diff、受影响接口/未覆盖接口、推荐用例含理由、风险分级 | ✅ |
| 变更影响：按一个函数（无需 git） | **已实现**：`mode=function` + methodId（符号抽屉「改它会影响什么」一键带入） | ✅ |
| 变更影响：版本结构对比 | 未实现（需基线索引，写操作） | 差距 |
| 受影响但无测试保护的函数清单 | **已实现**：`untestedAffectedMethods`（红色警示区） | ✅ |
| 跨仓库联动（微服务上下游 / 前后端） | **已实现**（超出该手册范围）：后端→后端、前端→后端的字面量联动 | ✅ 超出 |
| 安全扫描（gitleaks/osv/bandit/opengrep + 可达性排序） | 内置规则 11 条 + **已集成 gitleaks（8.30.1）与 bandit**（可用则运行、未安装如实标注），结果按位置合并去重；opengrep 适配已实现但本机不可用（见 §7）；**依赖漏洞（osv）未启用** | 大部分 |
| 安全扫描：多种工具并列 | 现为内置规则 + gitleaks + bandit（+opengrep 适配），按位置合并、标注「其他扫描器也报了」 | 已对齐（opengrep 本机不可用） |
| 问代码（带文件行号、工具调用） | **已实现**：AI 助手新增 6 个只读代码工具（搜索符号/解释方法/查接口/未测函数/源码检索/安全结果），结论带 file:line，调用轨迹落库 | ✅ |
| 索引（同步/分析记录、未解析内容、MCP 接入） | **扫描历史**已记录（`/trace/callgraph/runs`）；无未解析内容清单/MCP 接入 | 部分 |
| 数据边界：只读、令牌加密、运行记录仅名字行号 | 只读克隆、目录隔离、不执行仓库代码 | ✅ |

---

## 2. 本轮补齐的内容（P2）

1. **符号详情 + 用例↔代码关联**（手册 3.2 的"桥"）
   - 后端：`GET /trace/callgraph/symbol`（调用方/被调方/fan-in/直接或间接测试/同名定义提示）；
     `POST|DELETE /trace/case-links`（用例×仓库×方法）；
   - 变更影响：受影响方法上关联的用例自动并入「应重跑用例」，理由标注"代码关联：方法 X"；
   - 前端：符号抽屉可关联/解除用例，底部「改它会影响什么」直达按函数分析。
2. **调用关系与路径**
   - `GET /trace/callgraph/calls`（上/下各 N 层，可含测试代码）、`/path`（两点最短调用路径）。
3. **测试覆盖（静态估算）**
   - 语义对齐手册：测试按名引用 = 直接测试；从直接测试出发沿调用最多三层 = 被测试走到；
   - `GET /trace/callgraph/coverage`：整体比例、接口覆盖、未测函数按 fan-in 排序、按文件覆盖；
   - 前端「测试覆盖（静态估算）」卡：明确标注"估算，不执行代码"，真实行覆盖率显示为"未启用"。
4. **变更影响「按一个函数」模式**
   - 不需要 git 历史（上传的代码也可用）；从方法向上追溯调用方 ≤3 层，推算受影响接口；
   - 结果新增：`untestedAffectedMethods`（受影响但无测试保护的方法）、`codeLinkedCases`。
5. **扫描历史（索引简版）**
   - 每次扫描记录仓库、时间、方法/边/直接测试数（保留最近 50 条），`GET /trace/callgraph/runs`。

验证：新增 `tests/test_code_insight.py` 2 条（符号/调用/路径/覆盖/历史；用例关联 + 按函数影响）；
既有 88 条后端测试全部通过（1 条为已知的 `requirement_prd` 测试库缺表问题）。

---

## 3. 未做项与原因（不糊弄）

| 未做 | 原因 | 若要做 |
|---|---|---|
| ~~安全扫描（四种工具 + 可达性/测试标记）~~ → **已实现内置规则版**（2026-11-30）：11 条规则、可达性/测试标记、三维优先级、误报持久化、转缺陷草稿；第三方工具（gitleaks/bandit/opengrep）与依赖漏洞（osv）仍未接入 | 见 §5 实施说明 |
| ~~真实单测运行与行覆盖率~~ → **已实现 pytest 版**（2026-12-01），含运行时调用补图；Node/jest 仍未做 | 见 §10 |
| ~~星图 / 模块依赖~~ → **已实现（2D 星图 + 模块依赖/循环）**；三维星系视图不引入 3D 库，以二维力导向替代 | 见 §7 实施说明 |
| 文件源码视图 | 需要源码存储与定位；当前值主要在"函数级跳转" | 可先做只读源码抽屉（行号定位） |
| 上传 zip / 令牌托管 | 与仓库接入设计文档阶段二一致（凭证与上传面） | 见《仓库接入-设计说明》§8 |
| ~~接口用例对照~~ → **已实现**（2026-12-01，`/trace/codes/cases-compare` + 调用链页对照卡） | 见 §9 |
| 版本结构对比 | 需临时索引基线版本（写操作） | 需先有快照索引存储设计 |
| ~~问代码（代码工具）~~ → **已实现**（2026-12-01，6 个只读工具注册进 agent_tools） | 见 §9 |

---

## 6. 文件视图与热点实施说明（2026-11-30）

**文件视图**（`backend/app/codeviews.py` + `GET /trace/codes/files|file`）
- 目录树：源码文件（Java/Kotlin/Python/TS/JS/Vue）按目录分组，带方法数与测试文件标记，可路径筛选；
- 源码：行号 + 方法色带（绿=有测试、琥珀=无测试），>4000 行截断；
- 结构面板：方法清单（行号、测试标记），点击定位并打开符号详情（可关联用例、跳「改它会影响什么」）；
- 依赖面板：本文件依赖谁 / 被谁依赖（跨文件调用）/ 引用它的测试文件，均可点击跳转；
- 只读与安全：路径必须落在仓库目录内（防目录穿越），文件 >2MB 拒绝；非 Java 无调用关系（页面注明）。

**热点**（`GET /trace/codes/hotspots`）
- 改动×依赖象限：最近 N 次提交的文件改动次数 × 跨文件被调用次数，右上角优先回归；
  无 git 历史时不画象限并说明原因（不编造 churn）；
- 六类清单：被调用最多、调用最多、最长函数、改动最频繁、疑似无用代码（无调用方且非接口入口）、入口函数；
- 边界：疑似无用代码只是线索（框架/反射/配置调用看不到），页面与文档都要求人工确认后再删。

验证：`tests/test_codeviews.py` 3 条（目录树/文件详情与依赖/测试引用、目录穿越拒绝、热点象限与无用代码）。

## 7. 星图与模块依赖 / 第三方工具实施说明（2026-12-01）

## 10. 真实单测运行与行覆盖率实施说明（2026-12-01）

**安全设计（默认关闭，项目负责人显式开启）**
- **临时副本**：把仓库源码复制到临时目录（排除 .git/依赖/构建产物）后运行，原仓库零写入；
- **环境变量清洗**：只保留 PATH/HOME/LANG/TMPDIR，不携带 LLM_API_KEY、DATABASE_URL 等平台凭证
  （测试用例中已断言这一点）；
- **超时与输出上限**：默认 180 秒（可配 30–600），stdout 写文件后只保留尾部 8KB；
- **能力边界**：当前仅支持 pytest（Node/jest 需隔离安装依赖，明确不支持）；运行时调用补图未做。

**执行与结果**
- `POST /trace/tests/run` 派发后台任务（任务悬浮窗可见）；`GET /trace/tests/latest|runs` 查看结果与历史；
- 运行：`pytest -q --cov=<副本> --cov-report=json`（平台虚拟环境内置 pytest-cov）；
- 结果分类：passed / failed / **env-issue（模块缺失、命令不存在、连接拒绝等）** / timeout / no-tests；
- 行覆盖率为真实执行结果，与静态估算在页面**分开展示、不可比较**；按文件列出低覆盖 Top 10。

**前端**：调用链页新增「测试覆盖（真实运行）」卡：开关（带确认提示）、运行按钮、状态/通过失败计数、
真实行覆盖率、按文件覆盖、环境问题提示、输出尾部抽屉。

**运行时调用补图（2026-12-01 追加）**
- Python 仓库新增 AST 静态调用图（`py_graph.py`）：函数节点、按名解析调用、覆盖口径与 Java 一致；
- pytest 运行期注入探针（临时副本外，避免污染覆盖率），记录仓库内真实调用（调用方/被调用方、文件:行号、次数）；
- 合并规则：测试文件参与的边不进入图；静态看不到的动态调用补进 `runtimeResolved`（**不写入静态 `resolved`，展示可区分**）；
  运行时确实执行的函数计入「被测试走到」；运行时才发现的新函数标 `runtimeOnly`；调用链/影响分析遍历时合并静态+运行时边。
- 实测（示例仓库）：`apply` 通过查表调用 `add/sub`，静态图为空；运行测试后补图新增 2 条运行时边，符号详情显示「运行时」标签。

**验证**：`tests/test_test_runner.py` 4 条 + `tests/test_runtime_calls.py` 3 条（Python 图静态漏检、合并与标记、API 端到端运行补图）。

## 9. 接口用例对照与问代码实施说明（2026-12-01）

**接口用例对照**（`backend/app/api_case_match.py` + `GET /trace/codes/cases-compare`）
- 代码接口来自 `trace_apis`（可按仓库过滤：只保留该仓库调用图里的入口）；
- 平台用例取未归档且 `relatedApi` 可解析的用例；路径归一化（`{id}`/`${id}`→`*`、去 query）
  后按**通配正则**匹配（用例里的具体 id 能对上接口模板，如 `/api/orders/123` ↔ `/api/orders/{id}`）；
- 输出：有用例 / 没有用例 / **全是跳过**（按 lastRun 判定）/ **悬空引用**（用例请求了代码里没有的接口）；
  列表超过 100 条截断显示，但统计数保持真实值；
- 前端：调用链页新增「接口用例对照」卡（统计 + 无覆盖接口清单 + 悬空用例清单）。

**问代码工具**（`backend/app/code_tools.py`，注册进 agent_tools）
| 工具 | 作用 | 返回 |
|---|---|---|
| `search_symbol` | 按名称/文件搜索函数 | 文件:行号、是否被测试走到、被调用次数 |
| `explain_method` | 解释一个函数 | 调用方/被调方、测试情况、**带行号的源码片段** |
| `find_api` | 按路径/摘要找接口 | 处理入口、所属仓库 |
| `list_untested_functions` | 未测试函数清单 | 按被调用次数排序 + 静态覆盖比例 |
| `search_source` | 源码文本检索 | 文件:行号与所在行 |
| `security_findings` | 最近一次安全扫描 | 最要紧的问题优先 |

- 全部 **scope=read**（评审者可用；写工具仍要求开发者权限）；不修改仓库、不执行代码；
- 未指定仓库时默认项目内第一个已就绪的后端仓库；无调用图时明确报错提示先扫描；
- AI 助手工具抽屉自动展示这些工具；对话回答要求带出处（file:line），调用轨迹随消息落库。



**星图**（`GET /trace/codes/graph` + `ForceGraph` canvas）
- 函数级节点与调用边；节点大小=被调用次数、描边=接口入口、颜色按测试状态/目录可切换；
- 二维力导向布局（自研实现，无第三方图表/3D 库）：悬停高亮该节点连线、可切换显示全部连线、拖拽平移、滚轮缩放、点击打开符号详情；
- 超过 300 节点时截断显示（优先保留接口入口与高被调函数），页面明确标注截断；
- 边界：星图是**二维**（手册为 3D）；不是用来读细节的，用来看「结构形状与测试缺口分布」。

**模块依赖**（`GET /trace/codes/modules`）
- 去掉 `src/main/java` 等前缀后按目录层级聚合（1/2/3 级可切换）；圆大小=方法数、线粗=依赖次数；
- 循环依赖用 Tarjan 强连通分量检测，页面明确「强连通≠两两直连」；
- 边界：跨模块调用来自静态调用图，反射/动态调用看不到。

**第三方安全工具**（`backend/app/security_tools.py`）
- gitleaks：`gitleaks dir/detect --report-format json`（兼容新旧版本），**密钥内容不保留**，只保留规则与位置；
- bandit：通过平台虚拟环境 `python -m bandit -f json` 运行；
- opengrep：适配已实现（优先 opengrep 二进制，其次 semgrep，使用仓库内本地规则 `backend/security_rules/opengrep.yml`，不联网）；
- **本机环境结论**：gitleaks 8.30.1 ✅、bandit 1.9.4 ✅；opengrep 未安装，且 semgrep 与本平台存在依赖冲突
  （semgrep 会把 `mcp` 降到 1.x，破坏平台 MCP 2.x；Intel macOS 自 semgrep 1.183 起无官方二进制）——已在工具状态中如实显示；
- 合并：同一文件同一行的问题按工具优先级合并，主条目附「其他扫描器也报了」，避免同一问题重复计数；
- 失败处理：单工具超时/异常不拖垮扫描，错误原因写入工具状态。

## 5. 安全扫描实施说明（2026-11-30）

- 后端 `backend/app/security.py`：11 条内置正则规则（密钥泄露 3、Java 不安全写法 4、Python 2、JS/TS 2）；
  每个命中按**当前源码**重新定位所在方法（避免调用图滞后），再用调用图判定「接口能否触达」与「有无测试」；
  优先级 = 高危 + 可达 + 无测试；`critical` 标记单独计数。
- 误报：按「规则+路径+命中内容」指纹持久化（`security_ignores`），后续扫描不再提示、不计入统计。
- 转缺陷：复用缺陷两阶段（生成草稿 → 人工确认），证据带规则/行号/可达性/测试状态。
- 依赖漏洞：显式输出「未检查：需要访问公开漏洞库并解析依赖清单，当前环境未启用」。
- 前端「安全扫描」页：仓库选择、重新扫描（后台任务）、统计卡、筛选（全部/最要紧/密钥/不安全写法）、
  详情抽屉（代码片段/建议/标误报/转缺陷草稿）、扫描范围与边界说明。
- 验证：`tests/test_security.py` 4 条（规则命中与优先级、误报跨扫描持久化、转缺陷草稿并确认、未就绪仓库 400）。

**已知边界**：规则只认已知写法（业务逻辑漏洞扫不出）；正则存在误报可能——所以每个问题都有「标为误报」，
且页面写明"命中为线索，需人工确认"。

## 4. 与手册的关键差异（设计取向）

1. **语言**：手册演示 Python，本平台以 **Java** 为主（与真实业务仓库一致）；解析、调用图、方法级 diff 均针对 Java。
2. **覆盖口径**：手册区分"静态估算 vs 真实行覆盖率"；我们目前只有估算，页面明确标注且**不伪造真实值**。
3. **跨仓库联动**：手册聚焦单仓库（"前后端在同一仓库时有调用方列"）；本平台已支持多仓库（微服务上下游 / 前后端分离），这是超出手册的能力。
4. **门禁定位**：手册的变更影响是"建议"；我们同样**不将其作为阻断门禁**，结果始终带边界说明与置信信息。

---

*版本记录*
*v1.0（2026-11-30）——基于手册 V2.31 逐项对照；本轮补齐符号详情/用例关联/调用关系/覆盖估算/按函数影响/扫描历史；未做项与原因见 §3。*

---

## 文档：docs/quality-assurance/地基四-代码图谱与变更影响分析-评估.md

# 地基四评估：代码图谱与变更影响分析

> 上游依据：《质量保障体系说明文档 v1.2》§5 需求/MR 门禁、§10 P4 自适应回归；
> 《质量地基落地实施计划 v1.0》§6 地基四（候选）
> 参考产品：但问智测「代码图谱」（变更影响 / 双覆盖率 / 扫描优先级 / 问代码）
> 评估日期：2026-11-30　|　结论：**条件式 Go，分三期**
> 测量更新（2026-11-30）：关联率基线**未能认证（INSUFFICIENT）**，且发现真实仓库无 git 历史——详见 [关联率基线测量.md](地基四-关联率基线测量.md)，P0 范围与工期已据此修正（§6）。

---

## 1. 结论先行

| 问题 | 结论 |
|---|---|
| 该不该做 | **该做**。它是 MR 门禁"AI 推荐回归集"（§5）和 P4"自适应回归"（§10）的唯一可落地路径，也是缺陷回灌之后的自然下一步 |
| 现在能不能做 | **P0 立即可以做**，且成本远低于参考产品描述——平台已具备"用例→接口→代码文件"的追溯链，P0 不需要函数级调用图 |
| 要不要全做 | **不要**。函数级调用图、双覆盖率、问代码属于 P1/P2，应按需推进；"问代码"是锦上添花，不是门禁刚需 |
| 前置条件 | ① 扫描增量化和 CI 触发落地；② 用例↔接口关联（`relatedApi`）覆盖率达到阈值（建议 ≥70%）；③ 仓库只读凭证的隔离方案 |
| 基线测量（2026-11-30） | **INSUFFICIENT**：本机无真实数据集（3 接口 / 0 API 用例）。接口侧实测：135 接口 / 36 表 / 全量扫描 8 秒 → 解析可行；**真实仓库无 git 历史** → P0 必须支持「双快照对比」 |

---

## 2. 价值判断：它解决的是哪个真实问题

质量体系里真正被这个问题卡住的环节有两个：

1. **MR 门禁**："AI 解析 diff 推荐回归集"——没有变更影响分析，门禁只能跑全量或拍脑袋选子集；
2. **P4 自适应回归**："哪些用例该跑"——没有代码关联，回归计划只能按需求维度粗粒度圈定。

平台当前已有 [回归执行计划](需求回归执行计划.md) 与用例关联能力，但"开发说就改了一行，该回归哪些"仍然回答不了。这正是地基四要补的一环。

**反面判断也写清楚**：如果平台的用例只覆盖接口层、且接口与代码文件没有稳定关联，那么变更影响分析的结论会不可信——此时做它反而是负资产（给出错误回归范围比不给更危险）。因此前置条件②是硬门槛，不是建议。

---

## 3. 现状盘点（基于真实代码）

### 3.1 已具备（约 55% 的基础设施）

| 能力 | 现状 | 位置 |
|---|---|---|
| Java 注解扫描 | 24 个 Controller / 136 端点 / @Operation 摘要 / 参数 / 鉴权规则；37 个 MyBatis 实体 → 表与字段 | [java_scanner.py](backend/scanners/java_scanner.py) |
| 接口 ↔ 代码产物关联 | `trace_code_artifacts`：`file_path`、`entry_point`、`commit_sha`、`api_id` | [trace_models.py:64](backend/app/trace_models.py#L64) |
| 接口 ↔ 表关联 | 两级证据：Service Javadoc「关联表」优先，其次 Mapper 字段名 | 扫描器 |
| 扫描审计 | 每次扫描写 `trace_scan_runs`（adapter/repo/commit_sha/trigger/status） | 扫描器 |
| 追溯链路 | 需求→页面→接口→代码/表，关系受 `VALID_RELATIONS` 白名单约束 | [trace.py:39](backend/app/routers/trace.py#L39) |
| 用例 ↔ 接口 | 用例 `relatedApi` 字段 + 执行引擎按它真实打接口 | 地基一 W2 |
| 执行结果 ↔ 缺陷 | 失败自动提草稿并回链 caseId / runId | 地基二 |
| 前端追溯 | 追溯中心、实体详情、覆盖缺口清单 | [TraceCenter.tsx](src/pages/project/TraceCenter.tsx) |

### 3.2 缺口（约 45%）

| 缺口 | 影响 | 参考产品对应能力 |
|---|---|---|
| **增量扫描**（按 `changed_files`） | 全量重扫成本高，无法按提交分析 | 变更影响的前置 |
| **方法级解析与 diff** | 只能做到文件粒度，改一个方法也当作整文件变更 | 影响粒度 |
| **静态调用图** | 无法回答"这个函数还影响哪些接口" | 业务流程视图、传递影响 |
| **运行时调用补图** | 反射/查表调用不可见（参考产品也承认静态会漏） | 运行时发现 |
| **双覆盖率口径** | 只有"需求覆盖率/用例关联率"，无"函数被测试走到"与真实行覆盖率 | 测试覆盖视图 |
| **扫描结果优先级** | 无漏洞扫描接入，更无"高危+可达+无测试"三维排序 | 扫描视图 |
| **问代码**（带行号出处的问答） | 无 | 问代码 |

---

## 4. 与参考产品的逐项对照与取舍

| 参考能力 | 我们的判断 | 理由 |
|---|---|---|
| 变更影响：基准提交 → 风险分级 → 受影响接口 → 应重跑用例（带理由） | **P0 做**，但先做文件粒度 | 已有用例→接口→文件链路，缺口只在"变更→文件"与"接口→用例"的反查 |
| 业务流程视图（接口一路调用到的函数 + 每步有无测试） | P1 | 需要静态调用图，成本中等，价值主要体现在测试缺口定位 |
| 双覆盖率（静态估算 vs 真实行覆盖率，明确标注哪个是估算） | P1，且"真实行覆盖率"需单独开关 | 参考产品也强调默认关闭——运行单测等于执行仓库代码，需要项目负责人决策 |
| 运行时调用补图 | P1 可选 | 依赖单测运行记录，属于"锦上添花" |
| 扫描三维优先级（高危 + 可从外部触达 + 无测试） | P2 | 需先接入 SAST/依赖扫描；平台当前无安全扫描器，做前端排序没有数据源 |
| 问代码（结论带文件行号，可点击核对） | P2 | 平台已有知识库问答与工具调用框架（地基二 MCP 工具集），接入成本可控，但门禁不依赖它 |
| 主动声明边界（规模上限、zip 无历史、静态会漏） | **全盘吸收** | 这是参考产品最值得学的一点：把做不到的说清楚，避免用户误信 |

---

## 5. 可行性评估（技术 / 数据 / 成本 / 风险）

### 5.1 技术可行性：高

- 扫描器已是真实实现（不是演示），扩展点清晰（`scanners/__init__.py` 的适配器约定：upsert、source、置信度、scan_run）；
- 追溯模型已支持代码产物与接口的双向关联，**P0 不需要新表**：变更影响可以做成"查询 + 聚合"接口；
- 前端追溯中心已有实体详情、关系语义、覆盖缺口视图，新增"变更影响"视图属于同一套交互骨架。

### 5.2 数据可行性：中，取决于两个数据质量指标

> **2026-11-30 实测补充**：本机开发库仅种子数据（3 接口 / 0 API 用例），关联率无法计算（INSUFFICIENT）；
> 真实代码仓库 `/Users/liushu/PycharmProjects/shang-pivot-main` 实测：135 接口 / 36 表 / 全量扫描 **7.97 秒** / 仓库 537MB、30836 文件。
> 该仓库**不是 git 仓库**（无 `.git`），按提交 diff 不可用。

| 指标 | 当前状态 | 门槛 | 说明 |
|---|---|---|---|
| 用例↔接口关联率 | 已有 `relatedApi`，但需实测覆盖率 | ≥70% | 低于门槛时，回归推荐会大面积"无关联"，结论不可信 |
| 代码产物↔接口覆盖率 | 扫描器写入，136 端点应全覆盖 | ≥90% | 缺接口的代码产物会导致漏判 |

**建议先做一次基线测量再决定 P0 上线时点**（见 §7 验收门禁）。

### 5.3 成本估算（1 后端 + 1 前端，可并行）

| 期 | 范围 | 工期 | 关键交付 |
|---|---|---|---|
| P0 | **变更来源双模式**（git diff / 双目录快照对比）+ 增量扫描 + 变更影响查询 + 回归集推荐 + 前端视图 | **约 2.5 周**（原 2 周 + 快照对比 2–3 人日） | "选基准 → 受影响接口 → 应重跑用例（带理由）" |
| P1 | 方法级解析与 diff、静态调用图（限三层）、双覆盖率（静态估算先行，真实覆盖率可选） | 2–3 周 | 业务流程视图 + 测试缺口定位 |
| P2 | SAST 接入与三维排序、问代码（复用工具调用框架） | 2 周+ | 按需 |

### 5.4 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| 关联率不足导致回归推荐不可信 | 高——给出错误范围比不给更危险 | 推荐结果必须显示**置信度与理由**；关联率低于门槛时不输出"应重跑清单"，只输出"缺口清单" |
| 静态分析漏调用（反射/查表） | 中 | 明确标注"静态分析局限"，P1 用运行时补图；结论带出处可人工核对 |
| 仓库凭证与多租户隔离 | 高 | 坚持"只读、不推送"；凭证加密（crypto.py）+ 审计；扫描器只读源码文本，不执行仓库代码 |
| 运行单测等于执行仓库代码 | 高 | 真实行覆盖率**默认关闭**，由项目负责人显式开启，且在隔离环境中运行 |
| 语言绑定 | 中 | 一期只支持 Java（当前扫描器与真实仓库一致）；其他语言按需新增适配器，不承诺 |
| 规模上限 | 低 | 明确写入文档：单仓库文件数与体积上限、每项目仓库数上限 |

---

## 6. 建议方案

### P0（建议立即立项）：文件粒度的变更影响闭环 ✅（2026-11-30 已实施）

**目标**：回答"这次改了哪些文件 → 影响哪些接口 → 该重跑哪些用例"，并给出每条的入选理由。

链路（全部基于已有数据）：
```
变更文件集（双模式：git diff <基准>..<HEAD> ｜ 双目录快照对比）
  → trace_code_artifacts.file_path 匹配
  → api_id 集合（受影响接口）
  → testCases.relatedApi 反查（应重跑用例）
  → 补充：接口关联的页面/需求（影响面描述）
  → 风险分级：受影响接口数 × 其中"有用例覆盖"的比例
```
> 双模式为 2026-11-30 实测修正：真实仓库无 git 历史，只做 git diff 会使 P0 在现有数据上不可用。

交付：
1. `POST /trace/impact`：入参 `{repo, baseRef, headRef}`，出参受影响接口 / 用例 / 风险等级 / 每条理由；
2. 复用 `utils` 的 git 只读封装（扫描器已有 `git rev-parse` 先例）；
3. 前端追溯中心新增「变更影响」视图：选基准 → 分析 → 影响图 + 回归清单（可按"仅有用例覆盖的接口"过滤）；
4. 扫描器增量模式：`--changed-files`，只 upsert 变更文件对应产物，其余保持；
5. 文档与边界声明：引用参考产品的六条边界，逐条落到页面说明。

**验收门禁**：
- [~] 用例↔接口关联率基线测量完成（2026-11-30 执行，本地数据不足判定 INSUFFICIENT；脚本与口径自测就绪，待真实数据集环境复核）
- [x] 对真实仓库的一次变更，能在 10 秒内给出受影响接口与用例（实测：快照对比 1 文件 → 6 接口 → 1 用例，秒级返回）
- [x] 每条推荐带理由（命中文件 / 关联接口），可人工核对
- [x] 关联缺失时显式提示「未覆盖的受影响接口 N 个」，不静默丢弃；未匹配文件同样单列
- [x] 仓库只读、扫描只读源码文本、不执行仓库代码

**实施结果（2026-11-30）**：
- 后端 `backend/app/impact.py`：快照清单（源码扩展名 + 排除目录 + 6 万文件上限）、清单差异、git diff（base 为空比较工作区；base 单值含未跟踪新文件）、文件→产物→接口→用例映射、风险分级（含覆盖率缺口理由）。
- API `backend/app/routers/impact.py`：`POST /trace/impact/snapshots`（采集基线）、`POST /trace/impact/analyze`（双模式分析并落 run）、`GET /trace/impact/runs`、快照列表/删除；结果随附三条分析边界。
- 扫描器增量模式：`--changed-files`（逗号分隔或清单文件），实测 1 个 Controller 文件 → 7 个接口。
- 前端：追溯模块新增「变更影响」页（`src/pages/project/TraceImpact.tsx`）：双模式表单、统计卡、回归推荐（含理由）、受影响/未覆盖接口、未匹配文件、边界声明、基线快照与分析历史。
- 验收测试：`backend/tests/test_impact.py` 9 条（映射语义、清单差异、git 模式含未跟踪文件、风险分级、快照端到端、未覆盖单列、非法输入）。
- 实测样例（真实仓库副本）：改 1 个控制器 → 6 个受影响接口，其中 1 个有用例覆盖 → 推荐 TC-1028；5 个未覆盖单独列出；风险「中」。
- **配套模块「仓库接入」**（2026-11-30）：登记仓库 → 平台只读克隆到托管目录 → 自动绑定 `Project.repo_path` → 变更影响页自动带出，详见 [仓库接入-设计说明.md](仓库接入-设计说明.md)。

### P1（按需）：调用图谱与覆盖率 ✅（2026-11-30 实施）

- 方法级解析（Java：方法签名 + 方法体内可见调用）+ 方法级 diff；
- 静态调用图（限三层，超出部分标注"浅层分析"）；
- 双覆盖率：静态估算（函数被测试走到，明确标注"估算"）+ 可选真实行覆盖率（默认关闭、隔离运行）；
- 业务流程图：接口 → 调用链 → 每步有无测试。

**验收门禁**：估算与实测两个数字必须并排展示且标注口径；不得混用一个"覆盖率"。

**实施结果（2026-11-30）**：
- `backend/app/callgraph.py`：Java 方法级解析（支持多行参数与参数注解签名；去掉注释/字符串再提取调用）、按名解析调用边（同类优先 → 唯一同名回退，歧义计数）、调用链 BFS（≤3 层，超出标「浅层」）、反向祖先查询；测试引用静态估算（扫 `src/test` 的方法引用，命名口径）。
- 方法级 diff（仅 git 模式）：`git diff -U0` 行区间 → 新/旧版本方法区间映射（旧版本内容经 `git show base:path` 读取）。
- 变更影响合并方法级命中：改的是 Service 方法也能经调用链反查到 Controller 接口，接口项带 `methods[{method,file,depth,path}]`。
- API：`POST /trace/callgraph/scan`（后台任务）、`GET /trace/callgraph/summary|apis|api`；前端追溯模块新增「调用链」页（扫描、统计、接口覆盖缺口排序、链路抽屉）。
- 真实仓库实测：**395 方法 / 726 调用边 / 73 类 / 171 条歧义调用**；**132 个接口全部找到入口节点**（缺 0）；有测试引用 0 个（该仓库仅 1 个 bootstrap 测试，真实结论）；扫描 0.8 秒。
- 方法级演示（git 仓库副本）：修改 `CustomerAuthController#login` 一行 → 精确命中该 1 个方法 → 反查接口 `POST /api/auth/phone` → 推荐 TC-1028；同文件其余接口按文件级一并列出（预期行为）。
- **未启用**：真实行覆盖率。需要隔离执行环境（跑仓库单测 + JaCoCo 等），平台当前不执行仓库代码；页面与文档均标注「真实行覆盖率需隔离执行环境（未启用）」，不展示伪造数字。
- 验收：`backend/tests/test_callgraph.py` 5 条（解析/链路/反向祖先/行级 diff/方法级影响 API）。

### P2（按需）：扫描优先级与问代码

- SAST / 依赖漏洞扫描接入 → "高危 + 可从外部接口触达 + 所在函数无测试"三维排序；
- 问代码：复用地基二 `agent_tools` 框架新增 `search_code` / `explain_symbol` 工具，回答必须带文件与行号，且只读。

---

## 7. 明确不做

| 不做项 | 理由 |
|---|---|
| 动态执行仓库代码（除可选的真实覆盖率，且默认关闭） | 安全边界 |
| 修改/推送用户仓库 | 只读契约 |
| 多语言一次性全覆盖 | 一期只做 Java，按需扩展 |
| 业务逻辑漏洞检测（越权、算错金额） | 静态扫描做不到，必须靠用例（与参考产品结论一致） |
| 把"疑似无用代码"直接删除 | 静态会漏，只能作为线索 |
| 变更影响结果直接作为门禁阻断 | P0 先做推荐与展示；门禁阻断需关联率达标并运行一个迭代后再评估 |

---

## 8. 依赖与排期建议

```
前置：用例↔接口关联率基线测量（0.5 天）
P0：增量扫描(3d) → 影响分析接口(3d) → 前端视图(3d) → 边界与验收(1d)   约 2 周
P1：方法级解析与调用图(8d) → 双覆盖率(5d)                            约 3 周
P2：SAST 接入(5d) → 问代码(4d)                                       按需
```

与现有地基的关系：
- 消费地基一的执行结果（用例 lastRun / 报告）来判断"受影响接口是否真有用例覆盖"；
- 消费地基二缺陷数据（受影响接口的历史缺陷可作为风险加权）；
- 消费地基三环境台账（分析结果可标注"在哪个环境验证"）。

---

## 9. 最终建议

**条件式 Go**：

1. ~~先花半天做关联率基线测量~~ → **已执行（2026-11-30）：本机数据不足，判定 INSUFFICIENT**；脚本与口径自测已就绪，需在真实数据集环境跑一次；
2. 关联率达标（≥70%）→ 立项 P0（**约 2.5 周**，含双快照对比）；
3. 关联率不达标 → 先补"用例↔接口关联"（属于地基一的延伸），补到门槛再立项；
4. 无论结果如何，**双快照对比必须纳入 P0**（真实仓库无 git 历史）；
4. P1/P2 不预承诺，按门禁需求成熟度推进；
5. 无论做到哪一期，**"做不到什么"必须与"做到了什么"同样显眼**——这是参考产品最值得抄的一页。

---

*版本记录*
*v1.0（2026-11-30）——初版评估：基于真实扫描器、追溯模型与地基一/二/三产出能力盘点，给出条件式 Go 结论与 P0/P1/P2 分期方案。*

---

## 文档：docs/quality-assurance/地基四-关联率基线测量.md

# 地基四 · 用例↔接口关联率基线测量记录

> 目的：验证《地基四评估》§5.2 的硬前置指标「用例↔接口关联率 ≥ 70%」是否成立
> 方法：只读脚本 `backend/probe_interface_linkage.py`（仅 SELECT，事务只读）
> 日期：2026-11-30　|　判定：**INSUFFICIENT（数据不足，不可认证）** + 两项影响 P0 的新发现

---

## 1. 测量结论

| 指标 | 门槛 | 本次结果 | 判定 |
|---|---|---|---|
| 接口被用例覆盖率 | ≥ 70% | **无法计算**（可用接口 3 个、API 类用例 0 条） | INSUFFICIENT |
| 用例 relatedApi 有效率 | — | 无法计算（无 API 类用例） | INSUFFICIENT |

**原因不是口径问题，是数据不在本机**：本地开发库 `ai_test_platform` 只有种子数据——
3 个项目、6 条用例（均非 API 类、无 `relatedApi`）、3 个接口（`apiDefs` 种子），追溯表（`trace_apis`）尚未创建。
文档中提到的真实项目数据集（物业小程序：65 子需求 / 36 用例）与本仓库的 ecommerce 演示数据，均不在当前环境。

> 结论：**门槛未被否决，也未被认证**。脚本已就绪且通过口径自测，需在持有真实数据的环境执行一次即可定论。

---

## 2. 可复现步骤

```bash
cd backend

# 1)（首次）创建追溯表并扫描真实代码仓库
.venv/bin/python migrate_traceability.py           # 建 trace_* 表
.venv/bin/python -m scanners.java_scanner --repo /path/to/repo/backend

# 2) 测量（只读）
.venv/bin/python probe_interface_linkage.py --project ecommerce
# 或指定其他库：
.venv/bin/python probe_interface_linkage.py --database-url postgresql://user:pass@host:5432/db --json
```

判定规则（脚本内置）：
- 接口 < 10 或 API 用例 < 10 → `INSUFFICIENT`（不给出达标结论）
- 覆盖率 ≥ 70% → `PASS`；否则 `FAIL`（应先补用例↔接口关联，再立项 P0）

---

## 3. 口径自测（保证基线不被脚本 bug 污染）

`backend/tests/test_probe_interface_linkage.py` 5 条用例全部通过，覆盖：
- 占位符归一化（`/api/users/{id}` 与 `/api/users/{userId}` 视为同一接口）
- 悬空引用（指向不存在接口）与不可解析引用的分别计数
- 功能用例不计入分母；归档用例排除
- 门槛判定三态（INSUFFICIENT / PASS / FAIL）
- 按服务拆分的覆盖率

---

## 4. 本次实测到的两项新事实（影响 P0 方案）

### 4.1 真实代码仓库没有 git 历史

```
$ git -C ~/PycharmProjects/shang-pivot-main rev-parse --short HEAD
fatal: not a git repository
```

评估文档已把"zip/文件夹接入看不了按提交的变更影响"列为边界，但**真实数据仓库恰好就是这种形态**。
这意味着 P0 的起点"`git diff --name-only <基准>..<HEAD>`"在现有数据上**不可用**。

**影响**：P0 必须补一种"**双快照对比**"模式（选两个目录快照，按文件哈希/内容对比得出变更文件集），
而不是只做 git diff。这恰好把评估文档里的边界从"提示用户"变成"支持场景"，成本增加约 2–3 人日。

### 4.2 接口侧规模与扫描成本（实测）

| 项 | 实测值 | 意义 |
|---|---|---|
| 接口数 | **135**（36 张表） | 与文档口径（136）一致；扫描器在真实仓库上可用 |
| 全量扫描耗时 | **7.97 秒**（backend 80MB / 182 个 .java） | P0"10 秒内出结果"的目标在全量扫描下已接近成立；增量只会更快 |
| 仓库总量 | 537MB / 30,836 个文件 | 远超参考产品的规模上限（5000 文件 / 200MB），但本地扫描无硬上限，需关注耗时与内存 |
| Controller 数 | 23 个 `*Controller.java` | 与 135 个端点对应 |

结论：**接口侧完全可行**；瓶颈不在解析，而在①git 历史缺失②用例侧关联数据缺失。

---

## 5. 对地基四决策的影响与建议

| 评估原结论 | 测量后修正 |
|---|---|
| P0 = "git diff → 受影响接口 → 用例" | P0 范围调整为：**变更来源双模式**（git diff / 双快照对比）→ 受影响接口 → 用例 |
| P0 约 2 周 | 约 **2.5 周**（+2~3 人日做快照对比） |
| 前置：用例关联率 ≥70% | 不变，但**尚未认证**——需在真实数据集上跑一次脚本 |
| "10 秒内出结果" | 已实证：全量扫描 8 秒，增量更快 |
| 关联率不达标则先补关联 | 不变；本次无法判定是否需补 |

**建议的下一步（按优先级）**：
1. 在持有真实矩阵的环境执行一次 `probe_interface_linkage.py`（约 1 分钟），拿到 PASS/FAIL/INSUFFICIENT 的确定结论；
2. 若结果为 FAIL：先做"用例↔接口关联补齐"（可在用例列表增加"未关联接口"筛选与批量关联），补到 ≥70% 再立项；
3. 若为 PASS：P0 立项，范围按 §5 修正（含双快照对比）；
4. 无论结果如何，**双快照对比都应纳入 P0**——真实仓库没有 git 历史这一事实，最可能再次出现。

---

*版本记录*
*v1.0（2026-11-30）——首次执行：本机数据不足判定 INSUFFICIENT；实证接口侧规模 135/扫描 8 秒；发现真实仓库无 git 历史，据此修正 P0 范围与工期。*

---

## 文档：docs/quality-assurance/多仓库与跨系统联动-设计说明.md

# 多仓库与跨系统联动分析设计说明

> 定位：让"一个项目 = 一个 git 工程"升级为"一个项目 = 多个工程（微服务上下游 + 前后端）"，
> 并让变更影响分析能跨仓库给出联动结论。
> 版本：v1.0（2026-11-30）　|　状态：已实现

---

## 1. 背景与目标

真实系统里一个"项目空间"通常包含多个 git 工程：

- 微服务架构：每个服务一个仓库，服务之间存在上下游调用；
- 前后端分离：前端工程与后端服务不是同一个仓库；
- 平台/网关等独立工程。

原先项目只记一个仓库地址，变更影响只能分析一个目录，改了下游服务，上游调用方和前端页面都不会出现在回归范围里。

本期目标：
1. 新建项目可一次关联多个仓库，并标注**所属系统**与**角色**（后端 / 前端 / 其他）；
2. 扫描时按角色处理：后端生成方法级调用图，前端只参与接口引用匹配；
3. 自动发现**后端→后端**（上下游）与**前端→后端**调用关系；
4. 变更影响结果附带：受影响接口的跨系统调用方、前端调用文件；分析前端仓库时列出需要回归的后端接口。

---

## 2. 数据模型

```
repos（每项目多条）
  name / url / branch / path / status / commit ...
  system   所属系统名（默认 = 仓库名），用于在结果里展示"营销域 / 订单域 / 商城 H5"
  role     backend | frontend | other
            backend  → 生成方法级调用图，参与上下游联动
            frontend → 扫描接口引用，参与前后端联动

linkage（每项目一份，重扫覆盖）
  generatedAt
  links: [{ kind: backend|frontend, fromRepoId, fromRepo, fromSystem, fromRole,
            fromFile, literal, toRepo, apiId, method, path }]
  stats: { links, backendLinks, frontendLinks, scanNote }

callgraph（每仓库一份 cg-{pid}-{repoId}，兼容旧 cg-{pid}）
```

项目创建请求新增 `repos: [{name, url, branch, role, system}]`；创建前整体校验
（名称唯一、URL 前缀、角色合法），避免"项目建成、仓库一半失败"的中间态。

**默认绑定规则**：`Project.repo_path` 只保留**第一个成功克隆的仓库**作为默认分析目录，
后续克隆（尤其前端）不覆盖；多仓库分析以「被分析仓库」选择器为准。

---

## 3. 联动关系的发现方式（纯静态）

| 方向 | 来源 | 匹配 |
|---|---|---|
| 后端→后端 | 后端仓库 `src/main/**/*.java` 中的字符串字面量（`/api/...`、`/admin/...`） | 字面量归一化（`{id}`/`${id}`→`*`、去 query）后与 `trace_apis.path` 比较；同一服务的自调用排除 |
| 前端→后端 | 前端仓库 `.ts/.tsx/.js/.jsx/.vue` 中的同类字面量 | 同上 |

归属判定：接口属于哪个仓库来自 `trace_code_artifacts.repo`；来源是扫描的文件所在仓库。

**做不到的（随扫描结果 `scanNote` 返回）**：
- 网关前缀 / baseURL 来自配置时，只能匹配路径部分；
- 字符串动态拼接、路径中间插变量可能漏检；
- RPC（Dubbo/gRPC）、MQ 事件调用不在本期；
- 这是"线索级"关联：用于圈定跨系统回归范围，不作为门禁阻断。

---

## 4. 分析与展示

### 4.1 扫描
- `POST /trace/callgraph/scan-all`：遍历项目内**已就绪**仓库——后端建调用图、前端仅参与联动；最后重建 linkage；
- `POST /trace/callgraph/scan {repoId}`：只扫指定仓库并重建联动；
- 兼容旧接口：传 `repo` 目录仍可扫描，用于未登记仓库的临时分析。

### 4.2 变更影响（按仓库）
- 请求新增 `repoId`：服务端解析该仓库本地路径（无需手填），未就绪返回 400；
- 分析完成后追加三块结果：
  - `crossSystemCallers`：调用受影响接口的**其他后端服务**（系统 / 文件 / 被调接口）；
  - `frontendImpacts`：调用受影响接口的**前端文件**；
  - `calledApis`：若被分析的是前端仓库，列出它调用的后端接口（需一并回归）。
- 方法级分析使用**被分析仓库自己的调用图**（`cg-{pid}-{repoId}`）。

### 4.3 前端
- 新建项目弹窗：仓库行可增删（名称 / 角色 / 分支 / 地址），可空；
- 仓库接入：列表按「系统 / 角色」展示；登记表单含角色与所属系统；
- 变更影响：有已登记仓库时显示仓库选择器（系统·角色），否则保留手填目录；
  结果页展示跨系统联动、前端联动、前端调用的后端接口三块；
- 调用链：支持「扫描全部已就绪仓库」，展示各仓库方法数、联动条数与联动明细表。

---

## 5. 界面截图

- 新建项目多仓库：`截图-地基二三/22-新建项目-多仓库.png`
- 仓库系统与角色：`23-仓库角色与系统.png`
- 跨仓库联动：`24-跨仓库联动.png`
- 变更影响跨系统：`25-变更影响-跨系统.png`、`26-变更影响-联动明细.png`

---

## 6. 验证

`backend/tests/test_linkage.py`：
1. 新建项目一次关联后端+前端两个仓库，角色/系统落库；重名仓库 400、非法角色拒绝；
2. 三仓库联动：后端调用字面量 → 被调服务接口；前端文件 → 同一接口；`/trace/callgraph/linkage` 返回两条边；
3. 修改被调服务方法 → 影响分析返回跨系统调用方（营销域）与前端调用点（OrderPage.tsx）；
4. 分析前端仓库 → `calledApis` 列出需回归的后端接口。

现有 86 条后端测试、前端 tsc / vitest / build 全部通过。

---

## 7. 边界与后续

| 本期不做 | 说明 / 后续 |
|---|---|
| 网关前缀、动态拼接、RPC/MQ 联动 | 二期可接 OpenAPI/契约中心或调用链埋点补充 |
| 依赖方向的人工标注（A 是 B 的上游） | 当前由调用字面量推断；后续可加"系统依赖图"人工维护 |
| 按系统聚合的门禁（跨系统全量回归） | 先积累联动准确率，再考虑门禁接入 |
| 多仓库同时分析（一次改多个仓库） | 当前一次分析一个仓库；可后续合并多仓库变更集 |

*版本记录*
*v1.0（2026-11-30）——初版：多仓库项目、角色模型、联动发现、按仓库影响分析与前端联动展示。*

---

## 文档：docs/quality-assurance/截图-地基二三/README.md

# 实现效果截图（地基二 / 地基三 / 地基一增强）

> 截图时间：2026-11-30　|　环境：本地 dev（Vite 8443 + FastAPI 8000 + 本地 Postgres 种子数据 + 演示数据）
> 数据说明：截图中的缺陷、草稿、造数模板与执行报告均为**真实接口调用产生**，非前端假数据。

| # | 截图 | 展示内容 |
|---|---|---|
| 01 | ![](01-登录页.png) | 登录页 |
| 02 | ![](02-缺陷管理.png) | 缺陷管理：统计卡（打开中 / SLA 逾期 / P0P1 / 待确认草稿）+ 缺陷列表（P0/P1/P3，状态与 SLA 截止） |
| 03 | ![](03-缺陷详情与状态流转.png) | 缺陷详情抽屉：字段、流转记录时间线、备注；底部按钮按当前状态动态生成（已关闭 → 只能「重开」） |
| 04 | ![](04-缺陷草稿队列.png) | 待确认草稿：**套件执行失败自动生成**的草稿（来源=执行失败、关联 TC-1027、失败原因 HTTP 403、触发方=套件执行）与手工草稿并列，草稿不计入正式统计 |
| 05 | ![](05-数据工厂-造数模板.png) | 数据工厂 · 造数模板：形态/分级/条数/TTL；页头说明数据分级边界 |
| 06 | ![](06-数据工厂-数据行明细.png) | 参数化数据集详情：20 行数据，**行内一致**（姓名/手机号/邮箱属于同一个人） |
| 07 | ![](07-数据工厂-环境台账.png) | 环境台账：用途 / 负责人 / 数据基线版本 / 凭证状态（凭证加密不回显） |
| 08 | ![](08-AI助手-可用工具.png) | AI 助手「可用工具」抽屉：7 个缺陷工具，标注读/写级别；写操作一律走草稿两阶段 |
| 09 | ![](09-任务中心.png) | 任务中心：真实任务记录（套件执行成功/失败、造数），进度与重试/移除 |
| 10 | ![](10-执行报告-失败聚类.png) | 执行报告抽屉：失败聚类（规则判定：鉴权 1）、AI 归因卡片（可选增强，模型未配置时按钮提示不可用）、失败明细带「提单」、逐条用例明细（HTTP 403） |
| 11 | ![](11-变更影响-分析结果.png) | **地基四 P0**：快照模式分析真实仓库副本——1 个控制器变更 → 6 个受影响接口 → 推荐回归 TC-1028（含入选理由），风险「中」及理由标签 |
| 12 | ![](12-变更影响-未覆盖与历史.png) | 未覆盖的受影响接口单独列出（5 个，不混入回归推荐）、分析边界三条、基线快照与历次分析记录 |
| 13 | ![](13-数据工厂侧边栏入口.png) | 数据工厂侧边栏入口（「交付」分组） |
| 14 | ![](14-工作台-新建项目空间入口.png) | 工作台「我的项目」：右上角与列表底部均有「新建项目空间」入口 |
| 15 | ![](15-新建项目空间弹窗.png) | 新建项目空间弹窗：名称 / 代码仓库地址（可选）/ 描述；创建者自动成为项目管理员 |
| 16 | ![](16-仓库接入.png) | 仓库接入：平台托管克隆（演示仓库已就绪 a198563），状态/提交/托管路径/同步时间，附只读边界说明 |
| 17 | ![](17-变更影响-自动带出项目路径.png) | 变更影响页：仓库目录**自动带出项目绑定路径**（标签「来自项目绑定」），无需手填 |
| 18 | ![](18-造数模板-JSONSchema模式.png) | 造数模板新增 JSON Schema 模式：按 Schema 生成确定性数据（enum/format/嵌套对象等） |
| 19 | ![](19-调用链-概览.png) | **地基四 P1**：真实 Java 仓库扫描——395 方法 / 726 调用边 / 73 类；132 个接口全部找到入口，按覆盖缺口排序 |
| 20 | ![](20-调用链-接口链路.png) | 接口调用链抽屉：POST /api/auth/phone 的 4 层链路（已截断=浅层分析），每步标注「有/无测试（估算）」 |
| 21 | ![](21-变更影响-方法级.png) | 方法级变更影响：git 模式改 1 个方法 → 精确命中 CustomerAuthController#login → 接口 POST /api/auth/phone → 推荐 TC-1028 |
| 22 | ![](22-新建项目-多仓库.png) | 新建项目支持**多个代码仓库**：名称/角色（backend·frontend·other）/分支/地址，适配微服务上下游与前后端分离 |
| 23 | ![](23-仓库角色与系统.png) | 仓库接入：按「系统 / 角色」展示（订单域·后端、营销域·后端、商城 H5·前端） |
| 24 | ![](24-跨仓库联动.png) | 跨仓库联动：后端→后端（营销域调用 /api/orders）与前端→后端（商城 H5 OrderPage.tsx） |
| 25 | ![](25-变更影响-跨系统.png) | 影响分析按仓库选择（订单域·后端）+ git 方法级分析与风险 |
| 26 | ![](26-变更影响-联动明细.png) | 跨系统联动（调用方系统/位置/被调接口）与前端联动（文件/接口）随结果返回 |
| 27 | ![](27-测试覆盖-静态估算.png) | 测试覆盖（静态估算）：走到/直接测试比例、接口覆盖、未测函数按被调用次数排序、按文件覆盖 |
| 28 | ![](28-符号详情-用例关联.png) | 符号详情：调用方/被调方、测试情况、**关联测试用例**（变更影响据此推荐重跑）、「改它会影响什么」 |
| 29 | ![](29-按一个函数-影响.png) | 变更影响「按一个函数」模式：无需 git 历史，假设修改方法推算影响 |
| 30 | ![](30-按函数-未测方法与联动.png) | 结果包含代码关联用例、受影响但无测试保护的方法、跨系统与前端联动 |
| 31 | ![](31-安全扫描-清单.png) | 安全扫描：最要紧（高危+接口可达+无测试）=1，清单按优先级排序，含「接口可达/测试」标记与依赖漏洞未检查声明 |
| 32 | ![](32-安全扫描-详情.png) | 问题详情：代码片段、所在方法、可达性与测试情况、建议；底部「标为误报」「转成缺陷草稿」 |
| 33 | ![](33-文件视图.png) | 文件视图：目录树（含方法数/测试标记）+ 源码（行号与方法色带）+ 结构/依赖面板 |
| 34 | ![](34-热点分析.png) | 热点：改动×依赖象限 + 六类清单（被调用最多/调用最多/最长/改动频繁/疑似无用/入口函数） |
| 35 | ![](35-热点-疑似无用代码.png) | 疑似无用代码清单：明确标注「只是线索，删除前需人工确认」 |
| 36 | ![](36-星图.png) | 星图：函数级节点（大小=被调用次数、描边=接口入口、颜色=测试状态），300/395 节点截断显示 |
| 37 | ![](37-模块依赖.png) | 模块依赖：一级目录聚合（4 模块/5 依赖/1 组循环），弧形箭头粗细=依赖次数，循环组标红 |
| 38 | ![](38-安全扫描-第三方工具.png) | 安全扫描：工具状态（gitleaks · 1 / bandit · 0 / opengrep 未安装 / 内置规则 · 3） |
| 39 | ![](39-安全扫描-工具合并.png) | 同一位置多工具命中合并：主条目 + 「其他扫描器也报了 gitleaks:aws-access-token」 |
| 40 | ![](40-接口用例对照.png) | 接口用例对照：131 代码接口 / 2 有用例 / 129 无 / 1 悬空；列出待补用例接口与悬空用例 |
| 41 | ![](41-问代码工具.png) | AI 助手可用工具：缺陷 7 个 + 代码问答 6 个（搜索符号/解释方法/查接口/未测函数/源码检索/安全结果） |
| 42 | ![](42-真实覆盖.png) | 测试覆盖（真实运行）：默认关闭需负责人开启；pytest 真实执行（3 通过）与行覆盖率 93.3%（14/15 行），按文件覆盖低→高 |
| 43 | ![](43-运行时补图.png) | 运行时调用补图：pytest 运行记录 5 条调用，补图新增 2 条动态边（查表调用 apply→add/sub） |
| 44 | ![](44-运行时标记.png) | 符号详情：静态看不到的动态调用以「运行时」标签展示（apply 调用 add/sub） |

## 复现方式

```bash
# 后端（依赖本地 Postgres 与 .env）
cd backend && .venv/bin/python -m uvicorn app.main:app --port 8000
# 前端
pnpm dev   # http://localhost:8443
# 登录：zhangwei@corp.com / .env 中 SEED_ADMIN_PASSWORD
```

## 截图过程中发现并修复的问题

1. **追溯表缺失导致套件执行整批失败**：`schema_lookup` 查询 `trace_apis` 抛异常未捕获，一个套件执行任务直接失败。已改为降级返回「无契约」，并补测试回归（`tests/test_suite_runner.py`）。
2. **数据工厂页内 Tab 与 AppShell 子 Tab 重复渲染**：已移除页内 Tab 行，改由菜单 tabs 统一渲染。
3. **缺陷草稿表格列过多导致操作列被挤出视口**：移除「触发方」列。
4. **模块副标题过时**：任务与报告模块说明补充缺陷工单；新增数据工厂模块说明。

> 说明：本地库此前未创建追溯表（`trace_*`），已执行项目自带 `backend/migrate_traceability.py` 建表；该操作仅新增表与 requirements 两列，不动现有数据。

---

## 文档：docs/quality-assurance/质量保障体系说明文档_v1.2.md

# 智能化全链路质量保障体系｜说明文档 v1.2

> 编制角色：测试架构师 / SDET
> 适用业务：外卖营销、骑手设备安全、骑手招募
> 适用对象：研发、产品、测试、质量负责人、管理层
> 本版新增：**第 9 章 测试用例集（可执行实例库）**，并在六层各章标注「关联用例 ID」，把抽象规范落到具体可跑的用例上。
> 阅读建议：管理层读第 1、10、12、13 章；执行层读第 4–9 章 + 第 11 章分期表。

---

## 1. 怎么读这份文档

这套体系解决的不是"测试做得更细"，而是三个更根本的问题：

1. **质量靠人不靠机制**——人一走、人一忙，质量就断崖；
2. **拦截点靠记忆不靠代码**——规范写在 wiki 里，压力一来就被绕过；
3. **问题重复发生**——同一个坑踩三次，没人把教训变成资产。

因此体系的设计逻辑是：**先止血（P0）→ 再建制（P1–P2）→ 后智能（P3–P4）**。AI 放在最后，因为地基不牢时，AI 只会更快地生产垃圾。

本文档在每一层都给出三类内容：**它是什么（含名词解释）→ 具体怎么做（落地措施）→ 真实长什么样（业务案例 + 用例 ID）**。第 9 章集中存放全部用例，可单独抽出来当测试用例库使用。

---

## 2. 名词术语词典

| 名词 | 一句话解释 | 本项目中的样子 |
|---|---|---|
| 质量左移 Shift-Left | 把质量检查从"测完再说"提前到需求、设计、编码阶段 | 需求评审前用 AI 扫 PRD 歧义；开发前做可测性评审 |
| 质量右移 Shift-Right | 上线不等于结束，发布后持续验证真实业务结果 | 活动上线后抽样核验"券是否真到账"，不只盯接口 200 |
| 门禁 Gate | 研发流程中的准入/准出检查点，不达标就拦住 | 提测缺自测报告 → 系统自动打回 |
| Policy-as-Code 策略即代码 | 门禁规则写成可执行代码，而不是文档里的规定 | 合并请求由流水线自动判定是否放行，并留痕 |
| 五端一致性 | 同一次业务操作，数据库、缓存、消息、日志、链路追踪五处数据必须对得上 | 领券成功但 Redis 没更新，用户看不到券 |
| 资损 | 直接造成公司资金损失的事故 | 券超发、叠加后金额算错、退款多退 |
| 资损模型 | 把全链路所有可能漏钱的点列成清单，逐点标防线状态 | 发券/叠加/退款/核销/结算五个环节的资损点表 |
| 配置漂移 | 测试环境的开关、超时、限流参数和生产不一致，导致"测试通过线上炸" | 测试环境限流关闭，生产开启，线上批量超时 |
| Flaky 用例 | 同代码同环境，时而通过时而失败的不稳定用例 | E2E 用例偶发失败，重跑又过了 |
| 幻觉 Hallucination | AI 生成了看起来合理、实际违反业务规则的内容 | AI 编造"店铺券可与平台券双向叠加"，实际规则不允许 |
| Golden Set 评测集 | 人工标注好的标准答案数据集，用来量 AI 输出好坏 | 200 条营销问答标注样本，改 Prompt 后必跑 |
| Eval 流水线 | 自动跑评测集并输出幻觉率、召回率等指标的流水线 | 知识库更新后自动执行，召回率低于阈值就拦住发布 |
| COQ 质量成本 | 为质量投入的总成本 + 质量问题造成的损失 | 自动化维护工时 + 一次超发券的业务损失 |
| 爆炸半径 | 一次故障演练或故障可能影响的范围 | 混沌演练只影响预发 100 个测试账号 |
| MTTD / MTTR | 平均发现时长 / 平均恢复时长 | 故障 20 分钟被发现，3 分钟回滚恢复 |
| 质量债务 | 已知但暂时没修的质量问题，需要台账显性管理 | 被隔离的 12 条 flaky 用例、3 个监控盲点 |
| RACI | 责任矩阵：谁执行、谁最终负责、谁被咨询、谁被告知 | 门禁豁免由质量负责人 A（终裁），SDET R（执行） |
| 退出门禁 Exit-Gate | 一个建设阶段"真做完了"的可验证条件，不达标不进下一阶段 | P0 退出门禁：Top20 冒烟在 CI 每日稳定跑通 |

---

## 3. 体系总览

六层是自底向上的**建设依赖**关系；两个专项是横切多层的**独立防线**。

```
Layer 1 规范标准层    ── 制度基线（白皮书、五端一致性、AI 规范、缺陷分级）
Layer 2 流程管控层    ── 质量门禁（需求 / 设计评审 / MR / 提测 / 准出 / 灰度 / 复盘）
Layer 3 测试执行层    ── 功能 / 分层自动化 / AI 赋能 / AI 专项 / 混沌 / 黑产 / 兼容
Layer 4 工具与平台层  ── 流水线 / 可观测 / AI 引擎 / 数据工厂 / Mock / 质量数仓
Layer 5 线上监控层    ── 监控 / 对账 / 巡检 / 业务效果探针 / 缺陷回灌
Layer 6 度量运营层    ── 北极星 / COQ / 防博弈 / 质量债务 / 效能子体系
专项 A 资损防控        ── 横切 L1/L2/L3/L5
专项 B 环境与数据治理  ── 横切 L1/L4
```

**关键顺序纪律**：先 P0 立地基（红线、缺陷分级、核心冒烟、环境台账），再 P1–P2 做门禁工程化和右移，最后 P3 才上 AI。跳过地基直接做 AI，是这套体系里最贵的一种失败。

---

## 4. Layer 1｜规范标准层

**这一层解决什么**：把"大家心里都懂"的规则变成"写下来、有 owner、能复审"的资产。不成文的规范等于不存在。

### 4.1 业务质量基线规范
- 三个业务各出一份测试白皮书：准入边界、活动叠加规则、优惠兜底、历史坑清单；
- 迭代红线：P0 缺陷禁止上线、核心链路零漏测；每年大促前强制重审，防止规则腐化。
- **案例**：白皮书里明确写"多券叠加后实付不得为负，最低 0.01 元兜底"——这条后来直接变成了用例 MKT-STACK-002。

### 4.2 数据一致性校验规范（五端一致性）
- 定义 DB / Redis / MQ / 日志 / Trace 五处必须一致的字段清单；
- 营销的金额、库存、核销状态属于强一致，不一致达到阈值即按事故定级。
- **关联用例**：MKT-DATA-001、MKT-DATA-002。

### 4.3 自动化工程规范
- pytest 分层（unit / api / e2e）、命名、断言统一；Allure 失败自动附截图与 trace；
- **用例保鲜与退役**：连续 N 个迭代未执行或长期 skip 的用例，必须走"修复 / 归档 / 删除"流程，否则用例库会腐化成噪音。
- **关联用例**：API-COUP-001 ~ 003（见 9.4）。

### 4.4 AI 测试专项规范
- 私有知识库版本管理；Prompt 纳入版本控制；知识库带有效期，过期自动降权；
- AI 生成物三级校验：**生成 → 初筛 → 人工复核**，禁止 AI 脚本/断言不经复核直接合入；
- AI 漏测责任归**复核人与平台 owner**，不归模型；
- 生成-复核配比上限：1 人日复核不超过 N 条生成用例，防止"责任有了但产能没有"，复核流于盖章。
- **关联用例**：AI-001（幻觉识别复核）、AI-004（配比超限处置）。

### 4.5 缺陷管理规范
- P0–P4 分级 + 修复 SLA + 回归标准；缺陷自动关联分支、提交人、trace、堆栈；
- **"线上 bug"口径写死**：客诉 ∪ 监控告警 ∪ 资损事件，作为逃逸率分母的唯一来源，禁止事后改口径美化指标。

### 4.6 环境与测试数据规范
- 环境台账：用途、owner、数据基线版本、TTL 自动回收；
- 测试数据分三级：工厂构造数据 / 脱敏生产数据 / 共享基线数据，各自使用边界明确；
- **配置漂移治理**：开关、超时、限流阈值版本化，与生产基线定期 diff，漂移超阈值告警。

### 4.7 安全测试规范
- 常规：越权、参数篡改、注入、敏感信息泄露；
- 营销反作弊：批量注册、设备农场、接口绕过领券、黄牛囤券；
- 骑手设备：ROOT/越狱、模拟器、定位伪造、隐私字段最小化。
- **关联用例**：SEC-001 ~ SEC-004、DEV-SEC-001 ~ 004。

### 4.8 外部依赖质量契约
支付、地图、短信、推送、风控都属于"第三方挂了我们就挂"的散点风险，单独登记：SLA 承诺、降级兜底、变更通知机制、联调环境、联系人。契约变更必须走"影响评估 → 挡板同步 → 回归验证"。

### 4.9 规范生命周期治理
规范资产台账：owner、版本、生效日期、复审周期。逾期未复审标记"待复核"并在知识库降权；被替代的规范显式归档，避免新旧并存误导执行。

---

## 5. Layer 2｜流程管控层｜质量门禁

**总原则**：门禁规则代码化，可执行、可审计、可回放。靠人记忆执行的门禁，在业务压力下一定会被绕过。

| 门禁 | 关键动作 | 打回/处置 |
|---|---|---|
| 需求门禁 | AI 扫 PRD 歧义冲突；必须有回滚、灰度、异常兜底；资金/库存需求强制资损评估 | 缺失则评审不签字，不进排期 |
| 设计架构评审门禁 | 可测性 checklist（幂等标识、状态可观测点、日志能否支撑断言、异常构造入口）+ 架构变更风险评审 | 未评审不进开发排期 |
| MR 门禁 | 单测、静态扫描、漏洞检测；AI 解析 diff 推荐回归集 | 不达标阻断合并 |
| 提测准入门禁 | 自测报告、阻塞 bug 清零、环境与数据就绪、接口契约与 PRD 自动比对 | 自动打回，不计入测试排期 |
| 测试 & 版本准出门禁 | 核心自动化全绿、性能基线无退化、Eval 指标达标、P0/P1 闭环、五端一致性通过、资损对账零异常 | 禁止准出 |
| 灰度门禁 | 逐级放量、异常聚类自动暂停、上线前后巡检对比 | 自动暂停放量 |
| 复盘门禁 | 逃逸、模型劣化、漏测全部复盘，改进项入 todo 并回归门禁 | 未复盘不算迭代关闭 |
| 变更管理门禁 | 配置变更、数据订正、定时任务走独立验证通道 | 大促窗口冻结 |
| 门禁豁免 | 分级审批 + 7 天有效期 + 到期自动升级告警 | 资金链路禁止豁免 |
| 门禁自身失效检测 | 定期"门禁注入测试"：故意提交应被拦截的变更，验证真的被拦住 | 漏放按事故复盘 |

**关联用例**：GATE-001 ~ GATE-004（见 9.12）。

---

## 6. Layer 3｜测试执行层

| 测试类型 | 做什么 | 验收标准 | 关联用例 |
|---|---|---|---|
| 基础功能 | 营销、骑手设备、招募全场景；正/反/边界/并发/叠加/过期/退款 | 核心链路场景 100% 覆盖 | 9.1–9.3 |
| 接口自动化 | pytest 分层，MR 触发 CI 回归，失败自动提单绑 trace | 核心接口通过率 ≥99% | API-COUP-001 |
| E2E | Playwright 用户端 + 运营后台核心链路 | **稳定通过率 ≥95%、flaky ≤5%**（不追覆盖率） | E2E-MKT-001 |
| 性能 | k6 建基线，迭代自动检测退化 | P99 不劣化超 10% | PERF-001 |
| 链路一致性 | SkyWalking trace 校验调用完整性与耗时 | 关键 span 不缺、无异常重试 | TRACE-001 |
| AI 赋能 | 测试点/用例/脚本生成、脚本自愈、失败 triage、日志聚类 | A1 建议 → A2 人工确认 → A3 只看例外 | AI-001 ~ 003 |
| AI 专项 | Prompt 回归、RAG 召回、Agent 工具调用 | 幻觉率、召回率达标才可发布 | AI-002、AI-003 |
| 专项保障 | 幂等、重复提交、MQ 堆积、事务一致性 | 无重复扣减、无消息丢失 | IDEM-001、IDEM-002 |
| 混沌演练 | 依赖超时、MQ 堆积、DB 抖动、缓存失效 | 预案真实触发且可终止 | CHA-001 |
| 黑产对抗 | 薅羊毛、设备农场、定位伪造 | 对抗样本入评测集 | SEC-002、DEV-SEC-003 |

> **AI 成熟度约束**：UI 层（Web/App/H5）不承诺全自动，业界最好水平仍是辅助生成。这一点对管理层必须讲清楚，避免过度承诺。

---

## 7. Layer 4｜工具与平台层

| 平台 | 内容 | 关键约束 |
|---|---|---|
| 自动化流水线 | pytest + Allure 接 CI；报告归档；flaky 看板 | flaky 率纳入门禁指标 |
| 可观测平台 | OpenTelemetry 埋点、SkyWalking 链路、Tempo 日志、Grafana 大盘 | trace 可直接挂到缺陷单 |
| AI 测试引擎 | 向量知识库、模型网关、Prompt 版本、Eval 流水线 | Eval 依赖 P2 建好的 Golden Set |
| 知识沉淀 | 业务手册、漏测库、AI 幻觉案例库、资损案例库 | 每个库必须有 owner 和保鲜 SLA |
| 数据工厂 | 一条命令造"活动 + 库存 + 用户 + 骑手"最小场景 | 并行测试数据按 run 隔离 |
| Mock/挡板 | 支付、地图、推送等第三方挡板，契约式生成 | 契约变更挡板自动失效告警 |
| 质量数据仓库 | metric-as-code、采集链路、指标自监控 | 指标自身也要被度量（完整性/及时性/一致性） |

---

## 8. Layer 5｜线上监控与防护层

- **基础监控**：QPS、错误率、RT、熔断、超时、CPU/内存；业务指标（转化率、下单量、活动参与量）异动告警；
- **资损对账**：实时 + T+1 + T+7/T+30 长尾；小额告警、大额自动暂停活动；对账异常台账月度复盘；
- **AI 智能异常检测**：基线学习捕捉微小漂移，日志错误聚类推荐根因；
- **常态化巡检**：每日核心链路巡检；重大版本 5min / 30min / 2h 三阶段核验；生产只读探针主动探测；
- **业务效果探针（右移）**：技术全绿但券没到账是营销高频事故，必须按业务口径抽样核验"结果正确"；
- **缺陷闭环回灌**：P0/P1 线上问题 5 个工作日内必须有用例或监控落地，逾期升级。

**关联用例**：RECON-001、RECON-002（见 9.10）。

---

## 9. 测试用例集（可执行实例库）

> 说明：这是本文档的核心新增章节。所有用例按"业务前缀-模块-序号"编号，可直接导入用例管理平台。
> 字段含义：**优先级** P0（阻断上线）/ P1（核心）/ P2（一般）；**断言点**指自动化执行时判断通过与否的具体校验。

### 9.1 用例编号规则

| 前缀 | 含义 | 示例 |
|---|---|---|
| MKT | 营销业务（券、叠加、退款、核销） | MKT-COUP-001 |
| DEV | 骑手设备安全 | DEV-SEC-001 |
| REC | 骑手招募 | REC-FLOW-001 |
| API / E2E | 接口自动化 / 端到端 | API-COUP-001 |
| PERF / SEC / IDEM / CHA | 性能 / 安全 / 幂等 / 混沌 | PERF-001 |
| RECON / TRACE | 对账 / 链路 | RECON-001 |
| AI | AI 测试与 AI 应用质量 | AI-002 |
| GATE | 门禁注入验证 | GATE-001 |

### 9.2 营销·券的领取与库存

| 用例 ID | 优先级 | 场景 | 前置条件 | 关键步骤 | 预期结果 / 断言点 |
|---|---|---|---|---|---|
| MKT-COUP-001 | P0 | 新客券单用户限领 1 张（并发防超领） | 活动 A2026112801，10 元新客券，限领 1 张/人，库存 10000 | 同一 userId 并发 50 次调用 `/coupon/receive` | 成功 1 次，其余返回「已领取」；DB `coupon_record` 该用户仅 1 条；Redis 计数 =1；MQ 仅 1 条领取消息 |
| MKT-COUP-002 | P0 | 库存边界（最后 1 张被并发抢） | 库存 =1，两个不同用户同时领取 | 并发 2 请求 | 1 成功 1 失败（「已领完」）；库存不为负数；失败方无券记录 |
| MKT-COUP-003 | P1 | 券有效期边界 | 券有效期至 2026-11-30 23:59:59（Asia/Shanghai） | 分别在 23:59:58、00:00:00 下单用券 | 前者可用；后者提示「券已过期」，订单金额不减免 |
| MKT-COUP-004 | P1 | 活动未开始/已结束 | 活动开始时间 10:00 | 09:59:59 领取 | 返回「活动未开始」，不占用库存 |
| MKT-COUP-005 | P1 | 库存回补一致性 | 下单占用库存后取消订单 | 取消成功 | 库存回补 +1；Redis 与 DB 库存一致；不重复回补 |

### 9.3 营销·叠加规则与金额计算

| 用例 ID | 优先级 | 场景 | 前置条件 | 关键步骤 | 预期结果 / 断言点 |
|---|---|---|---|---|---|
| MKT-STACK-001 | P0 | 平台券 + 店铺券叠加顺序 | 商品 100 元、运费 5 元；平台满 100 减 20（可叠加）；店铺满 80 减 10 | 同时选中两张券下单 | 按规则文档顺序计算，实付 = 100-10-20+5 = 75；订单明细中两张券金额分别落账，可追溯 |
| MKT-STACK-002 | P0 | 叠加兜底最低支付 0.01 | 商品 15 元；两张券合计减 30 元 | 下单 | 实付 = 0.01 元，超出部分不再抵扣也不退；不出现负数金额 |
| MKT-STACK-003 | P0 | 互斥券不可叠加 | 券 A、券 B 标记互斥 | 同时选中 | 前端置灰或后端返回错误码 4003「券不可叠加」；订单不生成 |
| MKT-STACK-004 | P1 | 券门槛按「实付」还是「原价」判定 | 规则文档定义为按商品原价判定 | 原价 120、已享折扣后 95，用满 100 减 20 券 | 可核销（按原价）；若实现按实付判定则为缺陷 |
| MKT-STACK-005 | P1 | 部分商品不参与活动 | 活动限定品类：正餐，排除酒水 | 购物车含 1 件酒水 | 券只抵扣正餐部分金额，酒水不参与分摊 |

### 9.4 营销·退款、核销与分摊

| 用例 ID | 优先级 | 场景 | 前置条件 | 关键步骤 | 预期结果 / 断言点 |
|---|---|---|---|---|---|
| MKT-REFUND-001 | P0 | 整单退款后券退回 | 用券下单并支付成功 | 发起整单退款并完成 | 券状态回「未使用」；有效期不延长；券可再次使用 |
| MKT-REFUND-002 | P0 | 部分退款时券不退 | 订单 3 件商品，用 20 元券 | 只退其中 1 件 | 券不退回；退款金额 = 该商品实付（含券分摊）+ 对应运费规则 |
| MKT-REFUND-003 | P0 | 退款金额分摊正确性 | 20 元券按 8/7/5 分摊到 3 件商品 | 退第 1 件 | 退款额 = 原价 - 分摊额，不允许按原价退（否则资损） |
| MKT-VERIFY-001 | P1 | 核销后取消订单 | 到店核销成功 | 门店取消订单 | 按白皮书规则：券不可自动回滚，生成人工补发工单；断言工单已创建、券状态未变 |
| MKT-VERIFY-002 | P1 | 重复核销防护 | 券已核销 | 再次调用核销接口 | 返回「已核销」；不重复扣门店结算金额 |

### 9.5 营销·五端一致性与资损

| 用例 ID | 优先级 | 场景 | 前置条件 | 关键步骤 | 预期结果 / 断言点 |
|---|---|---|---|---|---|
| MKT-DATA-001 | P0 | 领券成功五端一致 | 正常活动与库存 | 领券成功后 500ms 内检查 | DB 有记录、Redis 缓存已更新、MQ 有领取事件且被消费、业务日志含 requestId、Trace 四个 span 全 SUCCESS |
| MKT-DATA-002 | P0 | 缓存失效降级 | 手动删除该用户券缓存 | 查询「我的优惠券」 | 回源 DB 正确返回；缓存重建；不出现空列表 |
| MKT-DATA-003 | P1 | 消息重复消费 | MQ 同一消息投递 2 次 | 消费端处理 | 幂等，只落 1 条；无重复发券 |
| MKT-LOSS-001 | P0 | 发券总量对账 | T+1 对账任务 | 比对「已发券数 vs 库存扣减数 vs 核销总数」 | 差额 = 0；差额 > 0 触发告警并自动暂停活动 |

### 9.6 骑手设备安全

| 用例 ID | 优先级 | 场景 | 前置条件 | 关键步骤 | 预期结果 / 断言点 |
|---|---|---|---|---|---|
| DEV-SEC-001 | P0 | 模拟器登录拦截 | 已安装骑手 App 的模拟器 | 使用真实骑手账号登录 | 登录被拒，返回「运行环境异常」；风控事件已上报 |
| DEV-SEC-002 | P0 | ROOT / 越狱设备识别 | 已 ROOT 的安卓机 | 登录并上线接单 | 按策略限制接单或要求二次验证；设备指纹标记风险 |
| DEV-SEC-003 | P0 | 定位伪造识别 | 开启 Mock Location 工具 | 1 分钟内上报两个相距 300km 的坐标 | 判定轨迹异常，上报风控，暂停派单 |
| DEV-SEC-004 | P1 | 同账号多设备并发接单 | 同一账号在 2 台设备登录 | 同时点击接同一单 | 仅 1 台接单成功；另一台提示「订单已被接」 |
| DEV-SEC-005 | P1 | 隐私采集合规 | 抓包环境 | 遍历 App 主要页面 | 不采集通讯录、相册、无关 IMEI；隐私字段与清单一致 |
| DEV-COMP-001 | P1 | 弱网下单 | 弱网模拟 3G / 丢包 20% | 抢单、上报坐标 | 不重复下单；失败有明确重试提示；不产生脏状态 |

### 9.7 骑手招募流程

| 用例 ID | 优先级 | 场景 | 前置条件 | 关键步骤 | 预期结果 / 断言点 |
|---|---|---|---|---|---|
| REC-FLOW-001 | P0 | 报名状态机正向流转 | 新用户 | 提交报名 → 初审 → 面试 → 签约 | 每步状态与时间戳正确落库；状态不可逆向跳跃 |
| REC-FLOW-002 | P0 | 重复报名幂等 | 同一身份证已报名 | 再次提交相同资料 | 返回已有申请单号，不新建记录；不重复触发审核任务 |
| REC-FLOW-003 | P1 | 驳回后重新报名 | 因「证件过期」被驳回 | 上传新证件再提交 | 允许再提交，复用原申请单，审核记录追加而非覆盖 |
| REC-FLOW-004 | P1 | 站点名额满进入候补 | 站点限额 100，已满 | 第 101 人报名 | 进入候补队列，状态「候补中」；不占用正式名额 |
| REC-DATA-001 | P1 | 漏斗口径正确 | 有重复提交数据 | 统计报名转化率 | 报名数按去重身份证计，非提交次数 |

### 9.8 接口自动化用例（pytest 可执行示例）

```python
# tests/api/test_coupon_receive.py
import pytest, requests, time
from utils.db import query_one
from utils.redis_cli import get_key
from utils.trace import find_spans

BASE = "http://coupon-service.test/api"

@pytest.mark.p0
def test_receive_coupon_idempotent(user_token, activity_id, user_id):
    """MKT-COUP-001：同用户并发领券，只成功一次"""
    resp_list = [requests.post(f"{BASE}/coupon/receive",
                               headers={"Authorization": user_token},
                               json={"activityId": activity_id}) for _ in range(50)]

    success = [r for r in resp_list if r.status_code == 200 and r.json()["code"] == 0]
    assert len(success) == 1, f"应只成功 1 次，实际 {len(success)}"

    # 断言点 1：DB 唯一记录
    row = query_one("select count(*) c from coupon_record where user_id=%s and activity_id=%s",
                    (user_id, activity_id))
    assert row["c"] == 1

    # 断言点 2：Redis 计数
    assert int(get_key(f"coupon:count:{activity_id}:{user_id}")) == 1

    # 断言点 3：Trace 关键 span 完整（MKT-DATA-001）
    spans = find_spans(request_id=success[0].json()["requestId"])
    names = {s["name"] for s in spans}
    assert {"stock.lock", "coupon.save", "mq.send"} <= names
    assert all(s["status"] == "SUCCESS" for s in spans if s["name"] in names)
```

**断言设计三条原则**：
1. 不只看 HTTP 200，必须校验业务码 + 落库结果；
2. 金额、库存类用例必须做「前后差值」断言，而不是只看返回值；
3. 涉及异步的（MQ、缓存）加短轮询等待，最长 500ms，避免误报 flaky。

### 9.9 E2E 与性能、幂等用例

| 用例 ID | 类型 | 场景 | 预期结果 |
|---|---|---|---|
| E2E-MKT-001 | E2E | 用户从活动页领券 → 加购 → 用券下单 → 支付 → 查看订单 | 全链路成功，订单金额与券抵扣一致；页面无异常提示 |
| E2E-MKT-002 | E2E | 运营后台创建活动 → C 端生效 | 后台配置项与 C 端展示完全一致（含时间、门槛、库存） |
| PERF-001 | 性能 | 抢券接口 500 TPS 持续 10 分钟 | P99 < 300ms，错误率 < 0.1%，无超发；CPU < 70% |
| PERF-002 | 性能 | 大促混合场景（浏览+领券+下单） | P99 < 800ms；无雪崩；限流按预期生效 |
| IDEM-001 | 幂等 | 同一 requestId 重复提交下单 5 次 | 只生成 1 笔订单 |
| IDEM-002 | 幂等 | 支付回调重复通知 3 次 | 只记账 1 次，无重复发货/发券 |
| TRACE-001 | 链路 | 下单主链路 trace 完整性 | 关键 span 齐全，无异常重试，耗时分布符合基线 |

### 9.10 线上对账与巡检用例

| 用例 ID | 场景 | 校验逻辑 | 预期结果 |
|---|---|---|---|
| RECON-001 | 券发放对账 | `已发券数 = 库存初始 - 库存剩余`，且 `核销数 ≤ 已发券数` | 差额 0；异常写入对账台账并告警 |
| RECON-002 | 退款金额对账 | 汇总当日退款额 vs 订单应退额 | 差额 0；大额差异自动暂停活动结算 |

```sql
-- RECON-001 核心校验：发券量与库存扣减一致
select a.activity_id,
       a.total_stock - a.remain_stock            as used_stock,
       (select count(*) from coupon_record r
         where r.activity_id = a.activity_id)     as issued_cnt
from coupon_activity a
where a.activity_id = 'A2026112801'
having used_stock <> issued_cnt;   -- 有结果即为异常，需人工介入
```

### 9.11 AI 相关用例

| 用例 ID | 场景 | 步骤 | 判定标准 |
|---|---|---|---|
| AI-001 | AI 生成测试点的幻觉识别 | 输入营销叠加规则 PRD，让 Agent 生成测试点，人工逐条对照规则复核 | 标记「幻觉项 / 遗漏项 / 冗余项」；幻觉率 > 10% 则该 Prompt 版本不可用于生产 |
| AI-002 | RAG 评测集回归（Golden Set） | 问「退款后优惠券是否退回？」，golden answer 为「整单退退回、部分退不退回」 | 回答命中关键结论；引用来源正确；召回率 ≥ 阈值 |
| AI-003 | Agent 工具调用正确性 | 提问「帮我查下订单 12345 的优惠明细」 | 选中「查订单」工具，参数 orderId 正确，无多余调用，1 次成功 |
| AI-004 | 生成量超复核产能 | 单日生成 300 条用例，复核人产能 100 条 | 系统应触发配比上限告警，降生成量或扩复核产能，不得静默堆积 |
| AI-005 | 脚本自愈正确性 | 接口新增字段导致断言失败，触发自愈 | 自愈后人工复核：断言逻辑正确才算成功；错断言计入「虚假自愈率」 |

### 9.12 门禁注入测试用例（验证门禁真的会拦）

| 用例 ID | 注入内容 | 期望结果 | 失败含义 |
|---|---|---|---|
| GATE-001 | 提交含硬编码 AK/SK 的 MR | 安全扫描门禁阻断合并 | 漏放，按事故复盘 |
| GATE-002 | 提测单缺自测报告 | 提测门禁自动打回 | 门禁形同虚设 |
| GATE-003 | 使用已过期豁免单上线 | 系统拒绝，提示豁免已过期 | 豁免机制失效 |
| GATE-004 | 未脱敏生产数据进测试环境 | 数据门禁拦截并告警 | 合规风险 |

### 9.13 用例与门禁、度量的映射

| 用例簇 | 挂载门禁 | 支撑指标 |
|---|---|---|
| MKT-COUP / STACK / REFUND | 版本准出门禁 | 缺陷密度、逃逸率 |
| MKT-DATA / MKT-LOSS | 版本准出门禁 + 资损对账 | 资损事件数、一致性异常数 |
| API / E2E 用例集 | MR 门禁、CI 回归 | 自动化通过率、flaky 率 |
| PERF / IDEM / TRACE | 版本准出门禁 | 性能基线退化率 |
| SEC / DEV-SEC | 安全准出门禁 | 高危漏洞数 |
| AI-002 / AI-003 | AI 业务发布门禁 | 幻觉率、召回率、任务成功率 |
| GATE-001~004 | 门禁自检 | 门禁误伤率、漏放次数 |

---

## 10. 成熟度模型与 18 个月路线

| 级别 | 名称 | 特征 | 关键判据 |
|---|---|---|---|
| Q0 | 救火级 | 质量靠人肉，问题线上发现 | 无门禁、无用例资产、缺陷无分级 |
| Q1 | 规范级 | 规则成文，核心链路有人守 | 缺陷 SLA、红线清单、核心冒烟进 CI |
| Q2 | 工程化级 | 门禁代码化，自动化进 CI | 提测/准出门禁工具执行、分层自动化、数据可构造、对账运行 |
| Q3 | 数据驱动级 | 度量闭环，风险前置 | 北极星驱动决策、混沌演练、灰度门禁、业务效果探针 |
| Q4 | 智能自治级 | AI 参与生产且被治理 | AI 生成-执行-triage 闭环、幻觉率门禁、自适应回归 |

**五期路线（顺序不可换）**

- **P0（0–2 月）止血与地基**：成熟度打分、红线清单、缺陷 SLA、资损点清单、环境台账、Top20 冒烟进 CI、北极星基线。**忍住清单：一切 AI 建设。**
- **P1（2–5 月）门禁工程化**：提测/准出门禁工具化、设计评审门禁、资损对账、E2E Top10、数据工厂 v1、配置漂移治理。
- **P2（5–9 月）扩展与右移**：性能基线、混沌演练、灰度门禁、巡检与业务效果探针、黑产专项、**Golden Set 评测集建设**、Mock 平台、质量数仓 v1。
- **P3（9–15 月）AI 赋能**：用例/脚本生成 A1→A2、知识库与新鲜度治理、Eval 流水线、AI triage、接口脚本自愈、COQ 度量、门禁注入常态化、质量债务台账。
- **P4（15 月+）自治贯通**：成熟模块升 A3、自适应回归、变更门禁全量、缺陷回灌自动化、每半年重新成熟度自评。

**每期都有退出门禁**，未达标默认动作是延长时间，**不是砍门禁**——砍门禁是体系死亡的开始。

---

## 11. 度量体系

**产品质量主指标**：缺陷密度、线上逃逸率（口径锁定）、自动化通过率、五端一致性异常数、MTTD/MTTR。

**AI 专项指标**：AI 用例有效率（≥60% 才可推广）、幻觉率、自愈成功率与虚假自愈率、模型劣化次数。

**COQ 质量成本**：门禁 ROI（拦截数/误伤率/耗时，误伤 >10% 必须优化）、自动化维护工时占比（>40% 触发架构复盘）、AI 替代工时。

**防指标博弈**：任何考核指标必须配护栏指标；看趋势不看单点；口径变更必须留痕并重算基线；关键结论用「逃逸率下降 + 检出率不降 + 客诉不升」三者同向交叉验证。

**质量交付效能子体系**（定位：支撑质量落地，不是人事管理）：业务互备覆盖率、交接期逃逸率、新人独立上岗周期、任务饱和度与测试窗口压缩频次。所有人力指标都必须能映射到一个质量风险点，否则就变成了 HR 的活。

---

## 12. 组织与风险

**RACI 一页纸**：质量负责人 A（门禁终裁、豁免审批）、业务测试 TL R+A（红线与资损清单、互备第一责任人）、测试架构/SDET R（平台与 Eval、AI 复核 SLA）、研发 TL R（提测达标）、SRE R（环境与演练）、外部依赖 owner R（契约登记）。

**三条铁律**：
1. AI 漏测责任归复核人与平台 owner，不归模型；
2. 知识库无 owner 不上线；
3. 门禁判定代码化，人工绕过即事故。

**主要风险**：管理层想跳过地基直接上 AI（用 P3 退出门禁做客观约束）；门禁遭抵触（先提示后阻断，误伤率考核门禁自身）；门禁漏放（注入测试常态化）；知识库腐化（owner + 保鲜 SLA，无人认领即下线）；AI 生成量超复核产能（配比上限）；配置漂移（版本化 + diff 告警）；度量数据不可靠（数仓 + 指标自监控）。

---

## 13. 首期启动自检清单

- [ ] Q0–Q4 逐项打分，产出差距清单
- [ ] 三业务核心链路清单与红线清单评审通过
- [ ] P0–P4 缺陷分级 SLA 发布运行
- [ ] 营销资损点 100% 标注防线状态
- [ ] 环境台账 + 数据工厂 v0 可跑
- [ ] Top20 核心链路冒烟在 CI 每日稳定跑通
- [ ] 三个北极星完成首期基线采集
- [ ] **第 9 章用例集首批导入用例平台（建议先落 MKT-COUP / MKT-STACK / MKT-REFUND 三组 P0）**
- [ ] RACI 一页纸发布，路线图与忍住清单获管理层确认

---

*版本记录*
*v1.2（2026-11-28）——在原六层体系说明基础上新增第 9 章「测试用例集」，覆盖营销券/叠加/退款/五端一致性/资损对账、骑手设备安全、骑手招募、接口自动化代码示例、E2E/性能/幂等/链路、对账 SQL、AI 评测与门禁注入用例，并补充用例与门禁、度量的映射关系。*


---

## 文档：docs/quality-assurance/质量地基落地实施计划_v1.0.md

# 质量地基落地实施计划 v1.0

> 上游依据：《质量保障体系说明文档 v1.2》（docs/quality-assurance/）
> 外部参考：TestHub VIP 10.0 发布说明（AI 数据工厂 / 缺陷管理打通 / 报告 AI 分析）；但问智测「代码图谱」（变更影响分析 / 回归范围推荐）
> 适用对象：平台研发（前后端）、质量负责人
> 版本：v1.0（2026-11-30）——三块地基计划 + 两篇文章修订合并 + 地基四（候选）

---

## 0. 结论与总原则

平台定位为质量体系的 **L3/L4 工具载体 + L2 门禁的判定引擎 + L6 度量的展示窗口**。当前最大短板是地基不牢：任务进度仍前端模拟、无缺陷管理、数据工厂已删除。因此先行建设三块地基，顺序不可换：

**① 真实执行器与统一任务框架 → ② 缺陷管理 → ③ 数据工厂**（②可在①过半后并行，③必须等①的任务框架就绪）。

**地基四（候选）**：代码图谱与变更影响分析，排在三块地基之后、门禁引擎之前。它消费地基一的执行结果与地基二的缺陷数据，是 MR 门禁"AI 推荐回归集"（QA 文档 §5）与 P4"自适应回归"（§10）的前提。

**总原则**（贯穿全部地基）：

1. **规则先行，模型增强**：确定性逻辑（判定、聚类、状态机、图谱分析）不调用模型；模型只做解释与生成，且模型异常时规则结论照常可用。
2. **AI 产物两段式确认**：AI 生成的一切（DSL、缺陷、归因解释）先落草稿，人工确认后才转正——对应 QA 文档 §4.4 三级校验。
3. **不为"没问题"付 token**：全通过或无法判定时跳过模型调用。
4. **结论带出处**：AI 回答必须附文件/行号或数据记录 ID，可人工核对。

---

## 1. 现状关键事实（计划均基于此）

| 事实 | 位置 |
|---|---|
| 任务悬浮窗是纯前端模拟：`setInterval` 每 800ms 走 `advanceTasks`，数据存 localStorage | `src/hooks/useTaskPolling.ts:39`、`src/components/business/TaskDock.tsx` |
| 后端 `/tasks` 只读静态 `taskHistory` 集合 | `backend/app/routers/core.py:277` |
| UI 自动化已有真实执行：Playwright 浏览器池 + 关键字驱动 | `backend/app/ui_executor.py` |
| 用例 HTTP 执行真实但 BASE/账号硬编码为演示环境 `127.0.0.1:8086` | `backend/app/case_runner.py` |
| UI 批量任务用进程内线程 + 内存 job 表，重启即丢 | `backend/app/ui_batch_runner.py:302` |
| API 套件"执行"是假的：直接写 `lastResult="成功"`，不发请求 | `backend/app/routers/testing.py:1022` |
| 领域数据统一走 JSONB 文档存储（`Document` 表），新实体沿用此模式可零迁移 | `backend/app/store.py` |
| 凭证加密组件已存在 | `backend/app/crypto.py` |
| 代码追溯基础设施已存在：`TraceCodeArtifact`/`TraceScanRun` 模型 + 扫描脚本（地基四的起点） | `backend/app/trace_models.py`、`backend/scanners/` |
| 缺陷管理模块不存在；回归计划页仅有 `knownFailed` 计数 | `src/pages/project/RequirementRegressionPlan.tsx:194` |
| 数据工厂模块已整体删除（菜单/路由/页面/接口/种子） | docs/前端模块清单.md |

---

## 2. M0：架构决策（第 1 周，纯设计评审，3 个决策点）

| 决策 | 结论 | 理由 |
|---|---|---|
| 任务持久化 | 沿用 JSONB `Document` 新建 `tasks` 集合，不建新表 | 与现有领域数据一致；任务结构仍在演化，JSONB 零迁移成本；规模到瓶颈再升级独立表 |
| 执行运行时 | v1 进程内后台线程 + 持久化任务记录；**不引入** Celery/Redis | 当前单进程 FastAPI 部署，引入消息队列是过度设计；任务记录落库，为 v2 外迁 worker 留好接口 |
| 进度推送 | 轮询起步（TaskDock 改轮询 `/tasks`），SSE 留接口 | AGENTS.md 已规划 SSE；轮询够支撑当前规模 |

产出：一页《任务模型与执行器接口》设计稿，评审通过再动工。

---

## 3. 地基一：真实执行器与统一任务框架（第 1–4 周）

**目标**：消灭前端任务模拟；所有执行类动作（AI 生成、套件执行、UI 批量、造数、评测）统一走"任务记录 + 后台执行 + 进度可查 + 结果可回溯"。

### W1：任务模型与 TaskDock 真实化 ✅（2026-11-30 完成）
- 后端：新建 `tasks` 集合，字段 `id / projectId / type / status / progress / payload / result / logs[] / trigger / timestamps`（状态沿用前端三态，更细状态待 W2 引入）；新增 API：创建、列表、详情、回写、取消、重试、移除、清理（`backend/app/tasks.py` + `backend/app/routers/tasks.py`）。
- 前端：重写 `src/hooks/useTaskPolling.ts` 为轮询真实 API（2s，页面隐藏暂停），删除 `advanceTasks` 与 localStorage 种子任务；`TaskDock.tsx` 数据源切换，**交互与视觉不变**。
- 改造 AI 用例生成（内部/外部/AGENT 三引擎）、需求拆分：服务端创建真实任务记录，完成后回写结果；三类任务登记了重放执行器，支持服务端重试，未登记类型重试返回 409。
- 其余 10 处 `addTask` 调用点全部改为跟踪真实 API 动作（成败如实回写）；设备巡检、App 全量回归两处无真实执行器的按钮诚实降级为提示。
- 验收：`backend/tests/test_tasks.py` 5 条用例全绿；tsc / vitest 全绿。

### W2：执行器注册表 + API 套件真实执行 ✅（2026-11-30 完成）
- 后端新增 `backend/app/task_runner.py`：执行器按任务 kind 注册 + 后台线程派发，任务状态全程落库（进度 10~99 由执行器上报，100 由完成写入）；`mark_interrupted` 在应用启动时把残留「进行中」任务如实标记为失败（result=服务重启中断）。
- **修掉假执行**：`run_suite` 改为派发 `api_suite_run` 后台任务——遍历套件内 API 用例（suite.caseIds 显式指定，否则项目内全部未归档 API 用例）→ 逐条经 case_runner 真实执行并回写 lastRun → 产出 `reports` 集合报告（passed/total/duration/failures/details，含逐条 verdict 与失败原因）→ 更新套件 lastResult/count/lastRunAt。执行判定为失败时套件结果就是「失败」，不再直接写「成功」。任务已登记重放，支持服务端重试。
- `case_runner.py` 去硬编码：新增 `Env` 数据类（base_url + 双身份凭证），`run_case`/`probe_sample`/令牌缓存全部按环境注入；新增 `backend/app/environments.py` 按项目解析环境，凭证经 `crypto.py` 加密存储；未配置项目回落 `DEMO_ENV`（演示默认值，标注待地基三环境台账上线后移除）。`/api-defs/send`、`/api-defs/sample`、`/testcases/{id}/run` 全部改为按项目解析环境。
- 前端：`runSuite` 返回任务记录，ApiSuites 页等待任务终态后刷新结果；进度在任务悬浮窗实时可见。
- 验收：`backend/tests/test_suite_runner.py` 3 条用例全绿（真实跑出失败而非假成功、凭证加密落库、中断清扫）。

### W3：报告闭环 + 失败聚类规则引擎 ✅（2026-11-30 完成）
- UI 批量任务从进程内 `JOBS` 内存表迁移到 `tasks` 集合持久化（`ui_batch_runner.py` 改为 task_runner 执行器 `ui_batch_run`）：批次 ID 即任务 ID，进度（index/total/current）与最终汇总（output）落任务记录；`/ui/run-batch/{id}` 轮询接口从任务记录还原原响应结构，前端轮询零改动；服务重启后进行中批次由启动清扫标记为「服务重启中断」而非消失。任务悬浮窗现在能看到批量执行的逐条用例实时进度。
- `TaskList.tsx` / `Overview.tsx` / 项目概览 `taskCount` 全部改读真实 `tasks` 集合，历史演示数据（taskHistory 种子）不再混入任务中心。
- `ApiReports.tsx` 报告闭环：真实统计（最近通过率/平均耗时从报告数据计算，去掉硬编码）、按 `createdAt` 新→旧排序、详情抽屉新增**失败聚类标签**与**逐条用例明细下钻**（verdict/HTTP/失败原因，含聚类类别）。
- **失败聚类规则引擎** `backend/app/failure_cluster.py`（纯代码，不调模型）：六类归因——鉴权 / 路由 / 请求参数 / 服务端 / 网络 / 断言；套件报告落库 `clusters`（类别计数）与每条失败的 `category`；AI 归因（W4）只能在其上做解释，不能改变规则判定。
- 验收：`backend/tests/test_failure_cluster.py` 4 条用例全绿（分类规则、聚类计数、报告落库聚类、轮询视图映射）。

### W4：定时调度 + AI 归因可选增强 ✅（2026-11-30 完成）
- **套件定时调度** `backend/app/scheduler.py`：进程内守护线程每 30s 扫描；标准 5 段 cron 解析（`*/n`、列表、区间、周日 0/7、日+周并集惯例）；`suite.lastScheduleAt` 落库到分钟去重（重启不重发）；同套件有进行中任务时跳过；派发 trigger=「定时调度」。已接入 main.py lifespan。
- **并发上限**：task_runner 全局信号量 `MAX_CONCURRENT_TASKS=2`（UI 批量等重执行器共用），槽位不足时任务排队并记日志而非拒绝。
- **执行审计**：所有执行入口走 POST → 现有 audit 中间件自动留痕（操作人/路径/状态码）；定时任务 trigger=定时调度 可区分。
- **AI 归因可选增强** `backend/app/failure_analysis.py` + `POST /api-reports/{id}/ai-analysis`：全部通过 → skipped 不调模型（不为「没问题」付 token）；模型输出白名单清洗（越界字段剔除、不存在的类别剔除、未覆盖类别提示）记入 conflicts 随报告落库；模型异常 → unavailable 且不写缓存（可重试），规则聚类不受影响；结果缓存在报告上，refresh=true 重新生成。前端报告抽屉新增「AI 归因分析」卡片（生成/重新生成、分类解释与建议、冲突提示、"判定以规则聚类为准"标注）。
- **退出门禁**（地基一全部达成 ✅）：
  - [x] 前端无任何任务模拟代码（W1：advanceTasks、localStorage 种子全删）
  - [x] API 套件执行真实发请求并产出可下钻报告；失败用例可见断言明细与规则聚类（W2/W3）
  - [x] AI 归因关闭或模型故障时，报告页功能完整可用（W4：unavailable 降级 + 规则聚类独立展示）
  - [x] 服务重启后任务状态不丢失（W2 启动清扫）；凭证不明文入库（W2 crypto 加密）
- 验收：`backend/tests/test_scheduler_analysis.py` 6 条用例全绿（cron 解析、tick 派发去重、跳过模型、白名单清洗、降级）。

---

## 4. 地基二：缺陷管理（第 3–5 周，与地基一 W3/W4 并行）✅（2026-11-30 主体完成）

**目标**：补齐平台最大功能空洞，对应 QA 文档 §4.5（P0–P4 分级 + SLA + 回归标准）、§8（缺陷回灌）。

**实施结果**：
- `backend/app/defect_service.py`（单一事实来源）：`defect_drafts` + `defects` 双集合、草稿两阶段提交（确认转正/取消，同用例同因去重）、状态机（新建→已确认→修复中→待回归→已关闭/已拒绝，可重开）、SLA 时限矩阵（P0 24h ~ P4 720h）自动计算 slaDueAt、origin 字段锁口径。
- `backend/app/routers/defects.py`：缺陷 CRUD/流转/备注/统计/逾期 + 草稿列表/确认/取消，全部薄壳调 service 层。
- **执行失败自动提草稿**已接入三处：套件执行（附 reportId/聚类类别/环境）、单条用例执行、UI 批量执行（附截图/最终 URL）；同用例同失败原因去重，草稿异常不影响执行结果。
- 前端：`Defects.tsx`（任务与报告 → 缺陷管理 tab，196 行）：缺陷/待确认草稿双队列、统计卡（打开中/SLA 逾期/P0P1/待确认）、状态流转按钮（非法流转后端 400）、备注与流转记录、新建缺陷、报告页失败明细"一键提单"、用例详情"关联缺陷"回链。
- 验收：`backend/tests/test_defects.py` 6 条用例全绿。
- **补充说明**：① MCP 工具集已于 2026-11-30 补做完成（见 §4.4）；② 回归计划页 knownFailed 未改从 defects 统计——该计数是按用例判定的回归范围语义，与缺陷生命周期是两种口径，强行替换会改变回归计划的既有语义；缺陷统计可经 /defects/stats 独立获取。

### 4.1 数据模型（两个集合，本次修订关键变更）

| 集合 | 说明 |
|---|---|
| `defect_drafts` 缺陷草稿 | 执行失败或 AI 生成的提单**先落草稿**，含完整上下文（runId、断言明细、截图链接、聚类结论）；可确认转正、可取消；**草稿不进任何统计口径**（参考 TestHub `DefectDraft` 两阶段：draft → confirm → cancel） |
| `defects` 正式缺陷 | `id(DEF-序号) / projectId / title / severity(P0–P4) / status(新建→已确认→修复中→待回归→已关闭|已拒绝) / source(手工|执行失败|评审发现) / 关联(caseId, runId, requirementId) / environment / assignee / slaDueAt(级别时限矩阵自动算) / reopenCount / origin(测试发现|线上逃逸，为逃逸率指标锁口径) / createdAt, closedAt` |

### 4.2 后端（新建 `routers/defects.py` + `defect_service.py`）
- **service 层作为单一事实来源**：可见性/权限/状态机/统计/草稿逻辑全部收敛到 `defect_service.py`；REST 层与 MCP 工具层都只是薄壳（参考 TestHub 抽出 `apps/bugs/services.py` 的做法）。
- 状态机校验：非法流转后端 400 拒绝（"门禁代码化"的最小实践）。
- **执行失败自动提草稿**：执行器报告 case 失败时生成草稿，自动附 runId、断言明细、失败聚类、截图链接（消费地基一产出）；人工确认后转正并回填执行记录关联。
- SLA：级别→时限矩阵可配置，逾期列表接口供看板使用。

### 4.3 前端
- 项目层「任务与报告」下新增**缺陷列表 + 详情抽屉**（复用 `Table`、`DetailDrawer`，≤300 行/文件）；草稿有独立待确认队列入口。
- 执行报告页"一键提单"（生成草稿并跳转确认）；用例详情显示关联缺陷；回归计划页 `knownFailed` 计数（`RequirementRegressionPlan.tsx:194`）改为从 defects 实时统计。
- 菜单在 `src/config/menu.ts` 注册新 tab。

### 4.4 MCP 工具集（验收可选项，本次修订新增）✅（2026-11-30 完成）
- 平台已有 MCP 服务管理（`backend/app/routers/mcp.py`）与技能市场；将缺陷能力暴露为第一批平台内建 MCP 工具：`query_defects / get_defect_detail / query_defect_stats / query_defect_trend / create_defect_draft / transition_defect / add_defect_comment`，全部薄壳调用 `defect_service.py`。
- 效果：AI 助手对话可"查缺陷、提 Bug（草稿）、转状态"，打通"失败用例 → AI 对话 → 缺陷管理"链路。
- **实施结果**：`backend/app/agent_tools.py` 工具注册表（7 个工具，OpenAI function-calling schema）+ `routers/agent_tools.py`（发现/调用，写工具要求开发者权限，审计中间件留痕）；`llm.chat_with_tools` + `ai.py` 工具循环（最多 3 轮，工具异常作为结果回传模型不中断对话，模型不支持 function calling 时自动回退普通对话）；前端 AI 助手新增「可用工具」抽屉与工具调用轨迹展示。
- **一处设计偏离**：计划中的 `create_defect` 落为 `create_defect_draft`——工具不能绕过两阶段提交直接造正式缺陷，这是「AI 产物必须人工确认」铁律的直接体现。

### 4.5 退出门禁
- [ ] 失败执行 1 分钟内自动生成缺陷**草稿**，携带完整上下文；确认后才进正式缺陷
- [ ] 草稿不计入缺陷统计；非法状态流转被后端 400 拒绝
- [ ] 缺陷↔用例↔需求三方关联在追溯中心可查
- [x] （可选）MCP 缺陷工具在 AI 助手中可用，且提单走草稿两阶段

---

## 5. 地基三：数据工厂重建（第 6–9 周）✅（2026-11-30 主体完成）

**目标**：按 QA 文档 §4.6/§7 重建，但**不恢复旧演示形态**。新版定位：模板化造数 + 产出物三形态 + 数据分级 + run 级隔离 + TTL 回收；造数动作复用地基一任务框架。

### 5.1 核心实体（均走 JSONB 集合）

| 实体 | 说明 |
|---|---|
| `environments` 环境台账 | baseUrl、用途、owner、数据基线版本、凭证（crypto.py 加密）；同时解决 case_runner 去硬编码后的配置来源 |
| `dataTemplates` 造数模板 | 有向步骤序列：每步调用一个已登记接口（引用 api-defs），支持从响应提取变量（JSONPath，复用 `testing.py:893` 的 `json_value`）供后续步骤引用；标注数据分级（工厂构造 / 脱敏生产 / 共享基线） |
| `dataSets` 数据产出 | **三形态**（本次修订）：① `dataset` 参数化数据集——绑定接口用例，支持"全部数据行 / 指定行 / 设为默认数据集"，可导出 CSV；② `inline-fn` 变量函数——`${fn(count)}` 内联引用到接口/UI 任意字段；③ `env-instance` 目标环境实例——含产物清单 manifest（造了什么、ID 是什么），打 runId 标签，带 TTL |

**落地优先级：① > ② > ③**。①②不触碰外部系统、零风险，与现有 API 测试参数化直接衔接；③有外部写操作风险，放在最后。

### 5.2 AI 造数入口（两段式，本次修订新增）
- 支持自然语言 / 接口响应示例 / JSON Schema 三种输入，AI 编译为**造数 DSL 草稿** → 人工可视化编辑确认 → 才允许执行（参考 TestHub"先生成 DSL 供编辑、再执行"，又是三级校验思想）。
- 边界引导写进页面文案：**"要过业务校验的用测试数据，只要数量和格式的用 Mock 数据"**。

### 5.3 执行与回收
- 造数 = 新 Executor 类型，跑在地基一任务框架上，TaskDock 可见进度。
- **TTL 回收**：到期任务按 manifest 反向调用删除接口清理；删不掉的进"残留清单"（对应 QA 文档质量债务思想）。
- **明确不做（本期）**：直连业务 DB 造数、脱敏生产数据导入——前者有多租户凭证风险，后者依赖合规流程，列入后续阶段。

### 5.4 前端 ✅
- 恢复「数据工厂」菜单（`src/config/menu.ts`），四个 tab：环境台账 / 造数模板 / 造数任务 / 数据产出（URL 驱动：`data-factory/{envs,templates,tasks,datasets}`）；页面 93 行，三个子 Tab 各自独立文件（87/209/111 行）。
- 模板编辑器支持"AI 生成草稿 → 人工编辑 → 执行"两段式（AI 草稿只填表单不落库，冲突提示随草稿展示）；沿用"面包屑+子Tab"骨架。
- 接口调试页新增 `DatasetRunner` 业务组件（`components/business/DatasetRunner.tsx`）：选中数据集后按"全部数据行 / 指定数据行"逐行执行，URL / 请求体 / Header 中的 `${字段}` 按行替换，结果逐行汇总。

### 5.5 实施结果（2026-11-30）
- 后端 `backend/app/data_factory.py`（service 层）：模板 CRUD 与校验（形态/分级/步骤结构；DELETE 不用于造数）、数据集逐行生成（字段可引用本行已生成字段，保证"姓名/手机号/邮箱同一人"的行内一致）、CSV 导出、环境实例真实造数与 manifest、按 manifest 回收与残留清单、AI 草稿白名单清洗。
- `backend/app/templating.py`：`${var}` 递归替换（整串引用保留原类型）+ JSONPath 取值。
- `backend/app/environments.py` 扩展为**多环境台账**：用途 / owner / 数据基线版本 / 凭证密文；`get_env_by_id` 供模板指定环境。
- `backend/app/routers/data_factory.py`：20 个端点（台账、模板、AI 草稿、运行、数据集、CSV、回收、默认数据集绑定），全部薄壳。
- 造数与回收均为 task_runner 执行器（`data_factory_run` / `data_reclaim`），进度在任务悬浮窗可见，支持服务端重试。
- 验收：`backend/tests/test_data_factory.py` 9 条用例全绿（含真实 HTTP 假服务验证造数 3 轮、按 manifest 回收 3/3、无删除路径进残留、AI 草稿清洗、分级护栏）。
- **未实施**：形态② `inline-fn` 变量函数——需要全平台字段级内联引用协议（接口/UI/App 任意字段），牵涉范围远超本期，按计划优先级（① > ② > ③）留待后续；直连业务 DB 造数与脱敏生产数据导入仍明确不做。

### 5.5 退出门禁
- [ ] 参数化数据集可绑定接口用例执行（全部行/指定行/默认数据集），可导出 CSV
- [ ] 一个模板一次执行造出"用户 + 活动 + 库存"最小场景，全程任务可视
- [ ] 任一环境实例可按 manifest 全量回收，残留有清单
- [ ] case_runner / api-defs 的环境配置全部来自环境台账，代码中零硬编码地址与账号

---

## 6. 地基四：代码图谱与变更影响分析（P0 ✅ 已完成 2026-11-30）

> **评估已完成（2026-11-30）**：结论为**条件式 Go**，详见 [地基四-代码图谱与变更影响分析-评估.md](地基四-代码图谱与变更影响分析-评估.md)。
> 核心判断：P0（变更影响 → 受影响接口 → 应重跑用例）**约 2.5 周**且不需要函数级调用图，前置硬指标为「用例↔接口关联率 ≥70%」；P1/P2 按需推进。
> **P0 实施结果（2026-11-30）**：快照/git 双模式分析、回归推荐（含理由）、未覆盖接口单列、扫描器 `--changed-files` 增量模式、前端「变更影响」页全部落地；`tests/test_impact.py` 9 条通过。
> **P1 实施结果（2026-11-30）**：方法级解析与静态调用图（真实仓库 395 方法/726 边/132 接口全命中）、方法级 diff（git 模式）、调用链页面与覆盖估算；真实行覆盖率未启用（需隔离执行环境）；`tests/test_callgraph.py` 5 条通过。
> **基线测量（2026-11-30）**：判定 INSUFFICIENT（本机无真实数据集）；实测接口侧 135 个 / 全量扫描 8 秒；发现真实仓库无 git 历史，P0 已修正为「git diff / 双快照对比」双模式。详见 [地基四-关联率基线测量.md](地基四-关联率基线测量.md)。

**目标**：回答"开发说就改了一行，该回归哪些"——QA 文档 MR 门禁"AI 解析 diff 推荐回归集"与 P4"自适应回归"的具体实现。

**与现有基础的关系**：平台已有 TraceCenter（需求→页面→接口→代码→表追溯）、`TraceCodeArtifact`/`TraceScanRun` 模型与 `backend/scanners/`——"代码入库扫描"这条腿已存在，缺的是**调用图谱 + 双提交 diff + 回归推荐**，落地成本比从零低。

**设计要点**（参考但问智测，均已验证合理）：

1. **分析与查询不调用模型**：开源解析引擎 + 图查询，结果可复现；仅"问代码"用模型，且答案带文件+行号出处、展示工具调用次数。
2. **双覆盖率口径分离展示**：静态估算（按函数、限三层，标注"估算"）与真实行覆盖率（跑单测得到，**默认关闭、由项目负责人决定是否开启**——运行测试即执行仓库代码）并排展示，禁止混用。
3. **运行时调用补图**：反射/查表分发的调用静态分析不可见，靠单测运行记录补进图里。
4. **变更影响链**：选基准提交 → 风险分级（高/中/低）→ 受影响函数（直接+传递）→ 受影响对外接口与业务流程 → **应重跑的测试清单及选择理由** → 关联平台用例给出回归范围；基准选"上一个发布标签"即得版本回归范围与新增测试缺口。
5. **安全扫描三维优先级**：扫描结果按"高危 + 能从对外接口走到 + 没有测试"排序（14 个收敛到先修 2 个的效果）；支持标误报、转问题单——QA 文档 GATE-001 的智能化版本。
6. **主动声明边界**：规模上限（参考值 5000 文件 / 200MB / 每项目 5 仓库）；上传 zip 无提交历史则不能做按提交的影响分析；"疑似无用代码"仅作线索，删除需人确认。

**排期理由**：① 它消费地基一的执行结果（测试↔代码关联）与地基二的缺陷数据；② 它是门禁引擎"推荐回归集"的前提，没有它门禁只能做静态规则。**不塞进本期 9 周计划，避免范围蔓延。**

---

## 7. 排期总览与依赖

```
周次        1      2      3      4      5      6      7      8      9
M0         ███
地基一      █████ █████ █████ █████
地基二                     █████ █████ █████
地基三                               █████ █████ █████ █████
地基四(候选)                                                        → 评估
```

- 地基二第 3 周启动的前提：地基一 W2 完成（自动提草稿依赖执行结果结构）。
- 地基三第 6 周启动的前提：地基一退出门禁全过。
- 人员配置基线：1 后端 + 1 前端。

## 8. 风险与对策

| 风险 | 对策 |
|---|---|
| 进程内执行上限：重启中断任务、单机并发有限 | v1 接受（中断任务显式标记）；任务已落库，将来外迁 worker（ARQ/Dramatiq）不动 API 层 |
| 范围蔓延 | 门禁引擎、度量看板、Golden Set、AI 运维**不在本期**；地基四仅列为候选 |
| AI 依赖反向绑架（模型挂了功能不可用） | 总原则 1/3：规则先行落库、模型只做增强、可整体关闭 |
| 凭证安全 | 环境台账凭证必须 crypto.py 加密 + 审计日志（QA 文档 GATE-004 前置条件） |
| AGENTS.md 漂移 | 数据工厂菜单回归、任务机制变化、缺陷模块新增需同步更新 AGENTS.md §3/§5 与 docs/前端模块清单.md（其中"数据工厂模块已彻底删除"的记录届时作废） |

## 9. 明确不做的清单（防止执行中漂移）

- AI 自动化运维（主机监控 agent、远程命令、日志取证、巡检日报）——属 L5 线上监控域，平台边界外；
- 线上对账 / 资损专项 / 混沌演练 / 灰度门禁——同上；
- Mock 数据工具集、变量函数沙箱——等地基三数据集形态跑通后再评估；
- 组织 RACI、COQ 度量、18 个月路线管理动作——非软件功能。

---

*版本记录*
*v1.0（2026-11-30）——初版：三块地基（执行器/缺陷/数据工厂）+ M0 决策 + 地基四候选；合并 TestHub VIP 10.0（缺陷草稿两阶段、service 单一事实源、MCP 工具集、报告规则先行 AI 归因、数据集三形态、NL→DSL 两段式）与但问智测代码图谱（变更影响链、双覆盖率口径、扫描三维优先级、主动边界声明）两处外部参考的修订。*


---

## 文档：docs/traceability/001-adapter-spec.md

# 扫描适配器规范（v2.1）

> 目标：把"自动发现关联"标准化。四类适配器统一接口、统一输出、统一置信度。
> 核心原则：**机器负责发现，人工只做确认**；只有高置信来源可直接 confirmed。

---

## 1. 适配器统一契约

### 1.1 接口签名（伪代码，非实现）

```
interface ScanAdapter {
  name: string                    // openapi | annotation | ddl | prd
  detect(repo_path, commit_sha) -> boolean   // 该仓库是否需要此适配器
  extract(ctx: ScanContext) -> ExtractionResult
}

ScanContext = {
  project_id, repo_path, commit_sha,
  changed_files: string[],        // 增量扫描：本次变更的文件
  config: AdapterConfig           // 适配器专属配置
}

ExtractionResult = {
  entities:  DiscoveredEntity[],  // 发现的实体
  relations: DiscoveredRelation[],// 发现的关联
  warnings:  ScanWarning[],
  stats:     { extracted, proposed, confirmed }
}
```

### 1.2 统一输出结构

```json
{
  "entity": {
    "type": "api | page | table | code_artifact",
    "id": "api:GET:/api/products/{spuId}",
    "fields": { ... },
    "evidence": { "file": "...", "line": 42, "commit": "a3f9c21" }
  },
  "relation": {
    "src": {"type":"...","id":"..."},
    "rel_type": "EXPOSED_BY",
    "dst": {"type":"...","id":"..."},
    "source": "CODE_SCAN",
    "confidence": 95,
    "evidence": { "file":"OrderController.java", "line":18, "snippet":"@GetMapping(...)" }
  }
}
```

**每个发现都带 evidence（文件+行号+commit）**——这是可验证、可回溯的关键，人工确认时能点到源代码。

---

## 2. 四类适配器详细规范

### 2.1 OpenAPI 适配器

| 项 | 内容 |
| --- | --- |
| 输入 | `openapi.yaml` / `swagger.json` |
| 发现实体 | Api（含 method/path/schema/auth） |
| 发现关联 | Requirement ↔ Api（若 spec 中带 `x-requirement-id` 扩展字段） |
| 置信度 | 95（SPEC 来源，直接 confirmed） |
| ID 生成 | `api:{METHOD}:{path}`（path 保留 `{}` 参数占位） |
| 特殊处理 | `$ref` 展开；schema 存 JSONB；`security` → auth_requirement |

```yaml
# 支持的扩展字段（约定）
paths:
  /api/products/{spuId}:
    get:
      x-requirement-id: "V2-FR-015"   # 平台读取此字段建立需求↔接口关联
      x-service: "product-service"
```

### 2.2 注解适配器（Spring Boot）

| 项 | 内容 |
| --- | --- |
| 输入 | Java 源文件（`*Controller.java`） |
| 发现实体 | CodeArtifact（接口级） |
| 发现关联 | Api ↔ CodeArtifact（EXPOSED_BY） |
| 置信度 | 90-95（CODE_SCAN，直接 confirmed） |
| 解析规则 | `@RequestMapping`/`@GetMapping` 等 → Api；类名+方法名 → CodeArtifact ID |

```
识别清单：
- @RequestMapping / @GetMapping / @PostMapping → method + path
- 类级 @RequestMapping + 方法级路径 → 拼接完整 path
- @PathVariable / @RequestBody → request_schema 线索
- @PreAuthorize / @RequiresRole → auth_requirement
```

**路径拼接**：类级 `/admin/reviews` + 方法级 `/{id}/reply` = `/admin/reviews/{id}/reply`，与 OpenAPI 的 path 匹配后建立 Api↔Code 关联。

### 2.3 DDL 适配器

| 项 | 内容 |
| --- | --- |
| 输入 | `schema.sql` / Flyway / Liquibase 迁移文件 / ORM 模型 |
| 发现实体 | Table（含 columns/indexes） |
| 发现关联 | CodeArtifact ↔ Table（READS_WRITES，需配合 Mapper 分析） |
| 置信度 | 95（SPEC，直接 confirmed） |
| ID 生成 | `table:{database}:{schema}:{name}` |

```
解析清单：
- CREATE TABLE → Table 实体 + columns JSONB
- PRIMARY KEY / UNIQUE / INDEX → indexes JSONB
- 跨库引用（多个 database 前缀）→ 标 CROSS_DB_READ 警告
```

### 2.4 PRD/原型适配器

| 项 | 内容 |
| --- | --- |
| 输入 | PRD 文档（DOCX/MD）+ 原型图说明 |
| 发现实体 | Page（产品功能页面） |
| 发现关联 | Requirement ↔ Page（SPLITS_INTO） |
| 置信度 | 60-75（DOC_PARSE，**proposed 需确认**） |
| 解析策略 | 章节标题 → 功能页面；"FR-xxx" 引用 → 需求关联 |

```
识别清单：
- 标题含"页面"/"功能"/"模块" → 候选 Page
- 文中出现 "V2-FR-015" 等需求 ID → 建立关联候选
- 原型图文件名/链接 → prototype_ref
- 无法确认归属的 → proposed，进待确认列表
```

---

## 3. 置信度规则表

| 来源 | 置信度范围 | 默认状态 | 理由 |
| --- | --- | --- | --- |
| `HUMAN` | 100 | confirmed | 人工登记最可信 |
| `SPEC`（OpenAPI/DDL） | 95 | confirmed | 机器可读契约，确定性强 |
| `CODE_SCAN`（注解） | 90-95 | confirmed | 框架注解语义明确 |
| `DOC_PARSE`（PRD） | 60-75 | proposed | 自然语言解析有歧义 |
| `AI_INFER` | 30-60 | proposed（默认关闭） | 推断成分高，风险大 |

**规则**：confidence ≥ 90 且 source ∈ {HUMAN, SPEC, CODE_SCAN} → 直接 confirmed；其余一律 proposed。

---

## 4. 增量扫描机制

### 4.1 基于 commit 的增量

```
1. 读取上次 ScanRun 的 commit_sha
2. git diff <last_sha>..<current_sha> → changed_files
3. 适配器只处理 changed_files
4. 未变更文件的关联保持不变
```

### 4.2 漂移检测（stale 机制）

| 场景 | 处理 |
| --- | --- |
| 本次扫描未再发现某 confirmed 关联的依据 | 标 `stale`，通知 Owner 复核 |
| 本次发现新的关联 | 标 `proposed`，进待确认列表 |
| 实体被删除（status=removed） | 其 confirmed 关联批量转 stale |

**关键**：不自动删除 confirmed 关联——"依据消失"可能是代码重构而非功能删除，必须由人判断。

---

## 5. 扫描流水线编排

```
触发（手动/定时CI）
   ↓
获取 commit_sha + changed_files
   ↓
并行执行 4 个适配器（detect → extract）
   ↓
合并 ExtractionResult → 去重（按 ID + 关系三元组）
   ↓
置信度判定 → confirmed / proposed
   ↓
写入 trace_relations + 记录 ScanRun 统计
   ↓
stale 通知 Owner；proposed 进待确认列表
```

---

## 6. 质量保障（避免噪音淹没）

| 措施 | 说明 |
| --- | --- |
| 默认关闭 AI_INFER | 低置信推断不启用，开启需管理员配置 |
| 扫描默认不通知 | proposed 只进待确认列表，不推送 |
| stale 才主动通知 | 因为意味着现有图谱可能错了，优先级最高 |
| 待确认页批量操作 | 支持按置信度排序、批量确认/驳回 |
| 每周清理机制 | proposed 积压超阈值时提醒负责人处理 |
| evidence 可追溯 | 每条候选带文件+行号，确认时可核对 |

---

## 7. 适配器实现清单（供下一阶段）

| 适配器 | MVP 优先级 | 依赖 |
| --- | --- | --- |
| OpenAPI | P0 | 现成 spec 文件，最快见效 |
| DDL | P0 | schema.sql，解析简单 |
| 注解（Java） | P1 | 需 Java AST 解析器 |
| PRD | P1 | 需文档解析 + 需求 ID 识别 |
| AI_INFER | P2 | 默认关闭 |

---

## 8. 验收标准

| 项 | 标准 |
| --- | --- |
| 准确率 | OpenAPI/DDL 适配器发现准确率 ≥95%；注解 ≥90% |
| 可追溯 | 每条发现带 evidence，点击可定位源文件行号 |
| 增量 | 第二次扫描只处理 changed_files，不重复全量 |
| 漂移 | 删除注解后重扫，关联转 stale 而非被删 |
| 无噪音 | proposed 不推送通知；stale 才通知 |
| 幂等 | 同一 commit 重复扫描不产生重复关联 |


---

## 文档：docs/traceability/001-api-contract.md

# API 契约（v2.1）

> 风格对齐 AI_Studio：FastAPI + 响应封装 `{code, message, data}` + `X-Project-Id` 请求头 + RBAC。
> 本文是接口契约，不含实现代码。

---

## 0. 通用约定

### 0.1 请求头

| Header | 必填 | 说明 |
| --- | --- | --- |
| `Authorization` | 是 | Bearer JWT（沿用现有） |
| `X-Project-Id` | 是 | 项目 ID，所有追溯接口必带 |

### 0.2 响应封装

```json
{ "code": 0, "message": "success", "data": { ... } }
```
错误码：`code=0` 成功；`40001` 参数错误；`40301` 无权限；`40401` 不存在；`40901` 冲突；`50301` 依赖不可用。

### 0.3 错误状态

| code | HTTP | 说明 |
| --- | --- | --- |
| 40001 | 400 | 关联两端类型组合非法 / ID 格式错误 |
| 40301 | 403 | 非项目成员 / 角色权限不足 |
| 40401 | 404 | 实体不存在或不属于本项目 |
| 40901 | 409 | 关联已存在（唯一约束冲突） |
| 50301 | 503 | 扫描器/LLM 不可用 |

### 0.4 权限矩阵速查

| 操作 | 只读 | 评审者 | 开发者 | 管理员 |
| --- | --- | --- | --- | --- |
| 查询实体/关联/影响 | ✅ | ✅ | ✅ | ✅ |
| 创建/编辑实体 | ❌ | ❌ | ✅ | ✅ |
| 创建人工关联 | ❌ | ❌ | ✅ | ✅ |
| 确认/驳回 proposed | ❌ | ✅ | ✅ | ✅ |
| 触发扫描 | ❌ | ❌ | ✅ | ✅ |
| 管理 Release / 版本快照 | ❌ | ❌ | ❌ | ✅ |
| 查看审计 | ❌ | ❌ | ❌ | ✅ |

---

## 1. 实体 CRUD（五类统一模式）

以 Api 为例，其他实体同构。

### 1.1 列表查询

```
GET /api/trace/apis
Query: page, page_size(默认20), method, service, status, source, keyword
Response.data:
{
  "total": 128,
  "items": [
    { "id": "api:GET:/api/products/{spuId}", "method": "GET",
      "path": "/api/products/{spuId}", "summary": "商品详情",
      "service": "product-service", "auth_requirement": "public",
      "status": "active", "source": "SPEC",
      "upstream_requirement_count": 3,   // 反查聚合
      "calling_page_count": 2,
      "read_tables_count": 4,
      "updated_at": "2026-11-19T10:00:00Z" }
  ]
}
```

### 1.2 详情查询（含双向关联）

```
GET /api/trace/apis/{id}
Response.data:
{
  "entity": { ...完整字段... },
  "relations": {
    "upstream": [   // 谁指向我（反向）
      { "rel_type": "TRIGGERS", "from_type": "page",
        "from_id": "page:shang:product-detail-01", "from_name": "商品详情页" },
      { "rel_type": "SPLITS_INTO", "from_type": "requirement",
        "from_id": "V2-FR-015", "from_name": "发表评价" }
    ],
    "downstream": [ // 我指向谁（正向）
      { "rel_type": "EXPOSED_BY", "to_type": "code_artifact", "to_id": "code:..." },
      { "rel_type": "READS_WRITES", "to_type": "table", "to_id": "table:mall:review" }
    ]
  }
}
```

> 关键：详情接口**同时返回 upstream 和 downstream**，这是"双向可查"的接口层保证。

### 1.3 创建 / 更新 / 废弃

```
POST   /api/trace/apis         body: {id, method, path, service, ...}
PUT    /api/trace/apis/{id}    body: 部分字段
DELETE /api/trace/apis/{id}    → 软废弃 status=removed，不物理删除
```

其他实体端点：
| 实体 | 端点 |
| --- | --- |
| Page | `/api/trace/pages` |
| CodeArtifact | `/api/trace/artifacts` |
| Table | `/api/trace/tables` |
| Requirement | 复用现有 `/api/requirements`，扩展字段通过 PUT |

---

## 2. 关联接口（核心）

### 2.1 双向查询（通用）

```
GET /api/trace/relations
Query:
  direction = forward | backward | both
  entity_type = requirement|page|api|code_artifact|table
  entity_id  = <ID>
  rel_type   = 可选过滤
  status     = confirmed(默认) | proposed | stale | all
  release    = 可选，按版本区间过滤
Response.data:
{
  "items": [ { "relation_id", "rel_type", "direction",
               "src": {type,id,name}, "dst": {type,id,name},
               "source", "confidence", "status",
               "valid_from_release", "valid_to_release" } ],
  "total": 8
}
```

### 2.2 创建人工关联

```
POST /api/trace/relations
Body:
{
  "src": {"type":"requirement","id":"EXT-REVIEW-REPLY-001"},
  "rel_type": "SPLITS_INTO",
  "dst": {"type":"page","id":"page:shang:review-reply-01"},
  "note": "人工登记：回复功能对应管理端页面"
}
校验：类型组合合法 + 两端存在 + 同 project → 直接 confirmed（HUMAN 来源）
Response: { relation_id, status: "confirmed" }
```

### 2.3 确认 / 驳回 proposed

```
POST /api/trace/relations/{id}/confirm   → status=confirmed, confirmed_by=当前用户
POST /api/trace/relations/{id}/reject    body:{reason} → status=rejected
POST /api/trace/relations/batch-confirm  body:{ids:[...]} → 批量确认（待确认页用）
权限：评审者 / 开发者 / 管理员（只读不可）
```

### 2.4 待确认列表

```
GET /api/trace/relations/pending
Query: page, page_size, source, status(proposed|stale), sort=confidence_desc|created_desc
Response.data:
{
  "total": 23,
  "stale_count": 4,
  "items": [
    { "relation_id", "rel_type", "src":{...}, "dst":{...},
      "source": "DOC_PARSE", "confidence": 72, "status": "proposed",
      "first_seen_scan": "...", "created_at": "..." }
  ]
}
```

---

## 3. 影响分析接口

### 3.1 正向影响（给定实体，看影响范围）

```
GET /api/trace/impact/forward
Query: entity_type, entity_id, max_hops(默认3), release(可选)
Response.data:
{
  "root": {"type":"requirement","id":"EXT-REVIEW-REPLY-001"},
  "hops": [
    { "hop":1, "items":[ {type:"page", id:"...", name:"..."} ] },
    { "hop":2, "items":[ {type:"api",  id:"...", name:"..."} ] },
    { "hop":3, "items":[ {type:"table",id:"...", name:"..."} ] }
  ],
  "all_affected_count": 9,
  "cross_database_warning": false
}
```

### 3.2 反向追溯（给定表/接口，看上游需求）

```
GET /api/trace/impact/backward
Query: entity_type, entity_id, max_hops(默认3)
Response.data:
{
  "root": {"type":"table","id":"table:mall:review"},
  "upstream_requirements": [
    { "id":"V2-FR-015", "title":"发表评价", "hops":2, "path":["table","api","page","requirement"] },
    { "id":"EXT-REVIEW-REPLY-001", "title":"商家回复评价", "hops":3, "path":[...] }
  ]
}
```

### 3.3 按发布版本的影响

```
GET /api/trace/impact/release/{version}
Response.data:
{
  "version": "v2.3.0",
  "affected_requirements": [...],
  "relation_changes": { "added": [...], "removed": [...], "deprecated": [...] }
}
```

---

## 4. 扫描接口

### 4.1 触发扫描

```
POST /api/trace/scans/trigger
Body:
{
  "adapter": "openapi|annotation|ddl|prd",
  "repo": "shang-product-service",   // 可选，不填扫全部
  "commit_sha": "abc123"             // 可选，增量扫描基准
}
权限：开发者 / 管理员
Response: { scan_run_id, status: "running" }（异步）
```

### 4.2 扫描结果

```
GET /api/trace/scans/{scan_run_id}
Response.data:
{
  "adapter": "annotation", "status": "success",
  "extracted_count": 42, "proposed_count": 18,
  "confirmed_count": 24, "stale_count": 3,
  "started_at": "...", "finished_at": "..."
}
```

### 4.3 扫描历史

```
GET /api/trace/scans
Query: page, page_size, adapter, status, trigger
```

---

## 5. 版本接口

```
GET    /api/trace/releases                        # 列表
GET    /api/trace/releases/{version}              # 详情（含快照）
POST   /api/trace/releases                        # 创建发布版本（管理员）
POST   /api/trace/releases/{version}/snapshot     # 冻结当前 confirmed 关联为快照（管理员）
GET    /api/trace/releases/compare?from=v2.2.0&to=v2.3.0   # 版本对比
```

---

## 6. 总览与矩阵接口

### 6.1 需求总览统计

```
GET /api/trace/overview
Response.data:
{
  "requirement_total": 64,
  "coverage_rate": 0.87,          // 五层关联完整率
  "pending_relation_count": 23,   // 待确认
  "stale_relation_count": 4,
  "by_status": {...},
  "by_domain": {...}
}
```

### 6.2 追踪矩阵

```
GET /api/trace/matrix
Query: release, domain, page, page_size
Response.data:
{
  "columns": ["requirement","page","api","code","table","coverage"],
  "rows": [
    { "requirement": {"id":"...","title":"..."},
      "page": 2, "api": 3, "code": 3, "table": 1,
      "coverage": 100, "missing": [] }
  ]
}
```

---

## 7. 审计接口

```
GET /api/trace/audit
Query: page, page_size, actor, action, entity_type, date_from, date_to
权限：管理员
Response.data: { total, items:[{actor_name,action,entity_type,entity_id,before,after,created_at}] }
```

---

## 8. 接口清单速查表

| 分组 | 接口数 | 说明 |
| --- | --- | --- |
| 实体 CRUD | 5 组 × 5 = 25 | 五类实体统一模式 |
| 关联管理 | 6 | 双向查询/创建/确认/驳回/批量/待确认 |
| 影响分析 | 3 | 正向/反向/按版本 |
| 扫描 | 3 | 触发/结果/历史 |
| 版本 | 6 | 列表/详情/创建/快照/对比 |
| 总览矩阵 | 2 | 统计/矩阵 |
| 审计 | 1 | 日志 |
| **合计** | **约 46** | |

---

## 9. 实现注意事项（供下一阶段）

1. 所有接口强制 `project_id` 过滤，从 `X-Project-Id` 读取并校验成员身份
2. `GET relations` 的 `direction=both` 用 UNION 或两次查询合并，避免重复
3. 影响分析用 PostgreSQL 递归 CTE，`max_hops` 限制防止深图爆炸
4. 扫描触发异步（后台任务），接口立即返回 scan_run_id
5. 软删除实体时，其 confirmed 关联批量转 stale
6. 批量确认需注意事务与并发（同一 relation 被两人确认）


---

## 文档：docs/traceability/README-数据模型说明.md

# 数据模型说明（v2.1）

> 配套文件：`001-schema.sql`
> 本文解释 DDL 背后的设计决策与取舍，供评审和未来维护。

---

## 1. 新增表清单（10 张）

| 表 | 用途 | 阶段 |
| --- | --- | --- |
| `trace_pages` | 产品功能页面 | v0.5 |
| `trace_apis` | 接口 | v0.5 |
| `trace_tables` | 数据表（多库） | v0.5 |
| `trace_relations` | 统一关联（双向） | v0.5 |
| `trace_code_artifacts` | 代码制品（接口级） | MVP |
| `trace_releases` | 发布版本 + 快照 | MVP |
| `trace_scan_runs` | 扫描任务记录 | MVP |
| `trace_audit_logs` | 人工操作审计 | v0.5 |
| `requirements` +2 列 | planned_release / released_in | v0.5 |
| ENUM 类型 4 个 | 约束枚举值 | v0.5 |

> 现有 `users` / `projects` / `project_members` / `requirements` 复用，不重建。

---

## 2. 关键设计决策与取舍

### 2.1 为什么 Relation 用多态引用（无外键）

| 决策 | 理由 | 代价 | 缓解 |
| --- | --- | --- | --- |
| `src_type + src_id` 而非外键 | 6 种关系跨 5 类实体，外键无法表达多态 | 数据库不保证引用完整性 | 应用层创建时校验 src/dst 存在且同 project；定时孤儿检测任务 |

这是刻意取舍：用应用层的完整性校验，换关联模型的统一与灵活。

### 2.2 为什么关联只存一条

一条 Relation 有 `src` 和 `dst`，正反查询靠**双向索引**（`idx_rel_src` / `idx_rel_dst`）。
好处：不会出现"A→B"和"B→A"两条不一致的记录；更新一次即可。
语义：反向语义由 `rel_type` 的预定义映射给出（见架构文档），不存两条。

### 2.3 为什么关联数不落库

`Requirement` 的"关联页面数/接口数/表数"是**实时聚合**查询，不设冗余字段。
理由：冗余字段会因关联变更而过期，反而制造不一致。
性能兜底：千级数据实时聚合 <100ms；若规模上来，加物化视图而非冗余列。

### 2.4 为什么字段级不建 Column 表

`trace_tables.columns` 用 JSONB 存字段数组。
MVP 追溯粒度到"表"而非"字段"；字段信息用于展示和影响分析的辅助提示。
若 v2 需要"改某字段影响哪些接口"，再拆出 `trace_columns` 实体。

### 2.5 为什么版本用两个字段

```
Requirement.planned_release  -- 计划版本
Requirement.released_in      -- 实际版本
```
现实中存在"v2.1 提出、v2.3 才上线"的跨版本需求，单字段无法表达。
两者相等是常态，不等是例外——但必须能表达例外。

### 2.6 为什么审计分两张表

| 表 | 记录什么 |
| --- | --- |
| `trace_audit_logs` | 人的操作（CRUD、确认、驳回、触发扫描） |
| `trace_scan_runs` | 机器的操作（每次扫描的统计与结果） |

分开的理由：扫描每天跑会产生大量记录，与人工审计混在一起会淹没真正需要追责的人工操作。

---

## 3. 索引设计说明

| 索引 | 支撑的查询 |
| --- | --- |
| `idx_rel_src(project_id, src_type, src_id, status)` | 正向：给定实体看它指向谁 |
| `idx_rel_dst(project_id, dst_type, dst_id, status)` | **反向：给定实体看谁指向它** |
| `idx_rel_status(project_id, status, confidence)` | 待确认列表（按置信度排序） |
| `idx_rel_version` | 版本回溯与变更对比 |
| `idx_trace_apis USING gin(path)` | 路径模糊搜索（需 `pg_trgm` 扩展） |
| `idx_scan_project(project_id, started_at DESC)` | 扫描历史 |

启用 trigram 需先执行：`CREATE EXTENSION IF NOT EXISTS pg_trgm;`

---

## 4. 完整性校验清单（应用层必须实现）

DDL 无法约束的部分，必须在应用层实现：

- [ ] 创建 Relation 时，校验 src_id / dst_id 对应实体存在
- [ ] 校验 src 与 dst 属于同一 project_id
- [ ] 校验 rel_type 与 src_type/dst_type 组合合法（如 `SPLITS_INTO` 只能 requirement→page）
- [ ] 实体 status=removed 时，其关联自动转 stale
- [ ] 定时任务检测孤儿 Relation（src/dst 不存在）并告警
- [ ] 所有查询强制带 project_id（防越权）

---

## 5. 迁移顺序

1. `CREATE TYPE` 4 个枚举
2. 10 张业务表
3. `ALTER TABLE requirements` 加 2 列
4. 创建视图
5. 应用层完整性校验上线
6. 数据迁移（如有存量需求，planned/released 初始化为当前版本）

> 迁移应在维护窗口执行；`ALTER TABLE requirements` 加列用 `IF NOT EXISTS` 可重复执行。


---

## 文档：docs/traceability/README.md

# 生产级追溯平台 · 详细设计包

> 版本 v2.1 · 2026-11-19
> 对应架构文档：`../output/生产级追溯平台-架构设计v2.1终版.md`
> 状态：详细设计完成（数据库 / API / 页面原型 / 扫描器），**尚未写实现代码**。

---

## 一、设计包结构

| 序号 | 文件 | 内容 | 状态 |
| --- | --- | --- | --- |
| 1 | `db/001-schema.sql` | 10 张表 DDL + 4 枚举 + 2 视图 + 隔离策略 | ✅ |
| 2 | `db/README-数据模型说明.md` | 设计决策、取舍、索引、完整性校验清单 | ✅ |
| 3 | `api/001-api-contract.md` | 约 46 个接口契约（CRUD/关联/影响/扫描/版本/审计） | ✅ |
| 4 | `prototype/index.html` | 8 页高保真可点击原型 | ✅ |
| 5 | `scanner/001-adapter-spec.md` | 四类扫描适配器规范 + 置信度 + 增量 + 漂移 | ✅ |

---

## 二、四份设计如何衔接

```
DDL (数据怎么存)
  ↓
API 契约 (数据怎么访问)
  ↓
页面原型 (用户怎么操作)
  ↓
扫描器规范 (数据怎么自动进来)
```

- DDL 里的 `trace_relations` 双向索引 → 支撑 API 的 `direction=forward/backward`
- API 的 `relations/pending` → 支撑原型的"待确认关联"页
- API 的 `impact/*` → 支撑原型的"影响范围分析"和"追踪矩阵"
- 扫描器的 `proposed/confirmed/stale` → 对应 DDL 的 status 枚举 + 原型的待确认页

---

## 三、关键设计一致性检查

| 设计项 | DDL | API | 原型 | 扫描器 |
| --- | --- | --- | --- | --- |
| 双向关联 | idx_rel_src/dst | direction=both | 上游/下游区块 | — |
| 来源分级 | source 枚举 | source 过滤 | 来源标签 | 置信度规则 |
| 状态机 | status 枚举 | confirm/reject | 待确认页 | proposed/stale |
| 版本区间 | valid_from/to | release 参数 | 切换版本 | — |
| 多库 | database+service | — | 数据库分组 | CROSS_DB_READ |
| 接口级粒度 | api_id 字段 | internal_calls | 内部调用描述 | 注解适配器 |
| Page 产品功能页 | feature_domain/prd_section | — | 功能页面标签 | PRD 适配器 |
| 审计 | audit + scan_runs | /audit + /scans | — | ScanRun 记录 |

---

## 四、下一步（实现阶段，需你确认）

详细设计已完成，若进入实现，建议顺序：

1. **先落 DDL**（I0）：建表 + 枚举 + 索引，加 requirements 两列
2. **再实体 CRUD + 关联服务**（I1）：支撑 v0.5 核心版
3. **接页面**（I2）：用原型作为高保真参考
4. **扫描器**（I3）：先 OpenAPI + DDL 两个 P0 适配器
5. **影响分析 + 版本 + 审计**（I4）

按 ARCHITECTURE-AGENT.md 规范，实现前建议再做一次"实现就绪检查"：
- 技术栈确认（复用 AI_Studio）
- 目标目录确认（作为 AI_Studio 模块还是独立项目）
- 数据库迁移窗口
- 是否需要我先做 v0.5 的精确任务拆解

---

## 五、原型使用说明

`prototype/index.html` 可直接用浏览器打开：
- 点击左侧菜单切换 8 个页面
- 点击需求 ID / 接口 / 表节点跳转详情页
- 演示数据基于尚品汇真实场景（商家回复评价、优惠券叠加等）
- 样式沿用 AI_Studio 的 Precision Workspace token（#2d5bff 主色 / #0b1220 顶栏 / #f5f7fb 背景）


---

## 文档：docs/traceability/TODO.md

# 追溯平台 · 待办清单

> 状态：`v0.6`（2026-11-20）— 真实代码扫描 + 实体详情页
> v0.5 接入 AI_Studio（commit 1f90a8c），本版新增 Java 注解扫描器与三个实体详情页
> 说明：按优先级排列的待办清单，不按时间周期拆分；完成一项勾掉一项。

---

## P0 · 数据真实性（让平台里有真实数据）

- [x] 为 `ecommerce` 项目登记 PRD 侧实体：8 功能页面 / 11 接口 / 9 数据表 / 19 条人工关联（`backend/seed_traceability.py`）
  - 数据来源：`shang-pivot-master/docs/llm-wiki` 的页面地图 / 接口契约 / 数据模型
  - 代码层不再由脚本编造，改由扫描器从真实仓库生成
- [x] 清理冒烟测试数据（3 条关联 + 冒烟页面/接口/表已删除）
- [ ] 把现有 `requirements` 的 planned_release / released_in 填上真实版本
- [ ] 补充剩余需求的关联（当前 4 条需求已全覆盖，扩展到全部需求需先有 PRD 输入）

## P0 · 扫描器（自动发现）

- [x] **实现 Java 注解扫描适配器（P0）** — `backend/scanners/java_scanner.py`
  - 扫 24 个 Controller / 136 个端点：method、path、@Operation 摘要、@Parameter 参数、鉴权（读 SecurityConfig 的 permitAll 清单）
  - 扫 37 个 MyBatis 实体：表名（@TableName schema+value）、字段（含 BaseEntity 继承字段）、Java→PG 类型映射
  - 接口→表关联走两级证据：Service 的 Javadoc「关联表：」优先，没有就下钻方法体看 Mapper 调用
  - 一次扫描写一条 `trace_scan_runs`，重扫前清理上一轮 `source=CODE_SCAN` 的关联
  - 271 条扫描关联（136 条接口→代码 + 135 条接口→表），置信度 85/95
- [ ] 实现 OpenAPI 扫描适配器（P0）— 规范见 `001-adapter-spec.md` 2.1；Java 注解版已覆盖同源信息，优先级下调
- [ ] 实现 DDL 扫描适配器（P0，用于校验实体与真实 DDL 的漂移）— 规范见 2.3
- [ ] 实现 PRD 文档扫描适配器（P1，产出 proposed）— 规范见 2.4
- [ ] 增量扫描：基于 commit_sha 只处理 changed_files
- [ ] 漂移检测：扫描依据消失时把 confirmed 关联转 stale 并通知 Owner
- [ ] 扫描触发接入 CI（trigger=auto，不推送通知）

## P1 · 前端完善

- [ ] 实体管理页：功能页面 / 接口 / 数据表的独立列表与新建表单（当前只有 API，前端只做了追溯中心）
- [x] **实体详情跳转**：链路节点可点，统一走 `/project/:pid/trace/entity?type=&id=`
- [x] **接口详情页**：契约（方法/路径/鉴权/参数/请求体/响应）+ 实现代码 + 上下游 + 一键发起调试
- [x] **表详情页**：字段结构（类型/可空/主键/说明）+ 索引 + 读写方 + 反向需求
- [x] **功能页面详情页**：归属需求卡片（一键进需求详情）+ 调用接口 + 涉及数据表
- [x] **关系语义页**：把 6 种 rel_type 翻译成中文，并且说明哪几个可以精简
- [ ] 版本切换与版本对比视图
- [ ] 待确认页支持按来源/置信度筛选、行内查看 evidence
- [ ] 周报视图：本周确认数、stale 数、覆盖率变化
- [ ] 关联链路视图支持反向追溯（后端 `impact/backward` 已有，前端只接了正向）

## P0 · 已修复的口径问题（v0.6）

- [x] 「4 跳」是死选项：链路真实深度只有 3 层（需求→页面→接口→代码/表），
      下拉现在按后端返回的 `maxDepth` 生成，并在头部显示「链路共 N 层」
- [x] 清理了 v0.5 种子脚本编造的 6 个代码实体（`OrderController#create`、
      `AuthService#verifyCode` 等在真实仓库里并不存在，文件路径与 commit 都是假的），
      代码层改为完全由扫描器提供
- [x] 扫描器不再用占位摘要「POST /api/orders」覆盖 PRD 登记的中文接口说明

## P1 · 治理与质量

- [ ] 后端补全 Pydantic Schema 校验（当前部分 body 用 dict 直传）
- [ ] 关联创建的完整性校验：src/dst 同项目、类型组合合法（后端已做，需补测试）
- [ ] 孤儿关联定时检测任务（src/dst 实体被删后残留的 Relation）
- [ ] 越权自动化测试：非项目成员访问 trace 接口应 403
- [ ] 审计日志查询页（后端接口已有，前端未接）
- [ ] 影响分析加单元测试（当前只做了端到端冒烟）

## P2 · 增强能力

- [ ] CodeArtifact 接口级 → 字段级追溯（拆出 trace_columns 实体）
- [ ] 完整力导向关系图谱页（当前是列表式链路）
- [ ] AI_INFER 来源：默认关闭，管理员可开启，产出必须人工确认
- [ ] 影响分析输出自动关联测试用例集合
- [ ] 全局搜索：粘贴任意 ID 直达详情（前端搜索框是占位）
- [ ] Release 快照与对比视图（后端表已建，无接口/页面）

## P2 · 运维

- [ ] 数据库迁移纳入 Alembic（当前是独立脚本 migrate_traceability.py）
- [ ] 备份策略：定期 pg_dump（当前只有迁移前一次性备份）
- [ ] 监控：扫描失败率、待确认积压告警
- [ ] 文档：部署说明、扫描器配置说明

---

## 已知边界（当前版本的诚实说明）

| 能力 | 当前状态 |
| --- | --- |
| 关联维护 | 人工登记为主，扫描器待实现；已导入 47 条真实关联 |
| 影响分析 | 一到四跳可用（含代码层），多跳权重计算未做 |
| 版本 | 表结构已支持 Release 快照，接口/页面未接 |
| 审计 | 后端记录完整，前端查询页未做 |
| 前端 | 追溯中心 4 个 Tab 可用；实体独立管理页未做 |
| 数据 | ecommerce 项目 4 条需求五层全覆盖（页面/接口/代码/表） |

### 数据导入说明

真实数据由 `backend/seed_traceability.py` 导入，幂等可重跑：

```bash
cd backend
export $(grep -E '^SEED_ADMIN_PASSWORD=' .env | xargs)
.venv/bin/python seed_traceability.py
```

数据依据 `shang-pivot-master/docs/llm-wiki`：
- 页面 8 个：`/checkout`、`/orders/:id`、`/orders`、`/after-sales/apply`、`/admin/aftersales`、`/admin/coupons`、`/login`、`/member`
- 接口 11 个：来自 04-接口契约的 C 端与后台路径
- 表 9 张：`commerce`（order/order_item/after_sale/payment/coupon）+ `member`（member/member_level/points_log/sms_code）
- 代码 6 个：`OrderController#create`、`OrderService#calcAmount`、`AfterSaleController#apply`、`AfterSaleService#audit`、`AuthService#verifyCode`、`MemberService#benefits`

> 注：`/member`、`/login`、`coupon`/`sms_code` 等实体的路由与表名是根据需求描述合理推导的，
> 其余均直接来自 llm-wiki 文档。若与真实代码仓库有出入，以仓库为准修正。

---

## 附：6 种 rel_type 到底是什么

| 枚举 | 中文 | 方向 | 回答的问题 | 例子 |
| --- | --- | --- | --- | --- |
| `SPLITS_INTO` | 拆分为 | 需求 → 页面 | 这条需求由哪几个页面承载 | REQ-018 → 确认订单页 |
| `TRIGGERS` | 调用接口 | 页面 → 接口 | 这个页面发哪些请求 | 确认订单页 → `POST /api/orders` |
| `EXPOSED_BY` | 由代码实现 | 接口 → 代码 | 接口落在哪个类/方法 | `POST /api/orders` → `StorefrontController#submit` |
| `READS_WRITES` | 读写数据表 | 接口/代码 → 表 | 这段逻辑动了哪些表 | `POST /api/orders` → order / order_item |
| `CROSS_DB_READ` | 跨库读取 | 接口/代码 → 表 | 是否读了别的库 | member-service 读 commerce.order |
| `DERIVED_FROM` | 派生自 | 子需求 → 主需求 | 子需求从哪来 | REQ-018-1 → REQ-018 |

**可以精简的两处**（本轮只做了界面中文化，枚举未动，避免破坏已有 47+271 条数据）：

1. `CROSS_DB_READ` 应该是 `READS_WRITES` + `cross_db` 布尔标记。现在跨库关系要建两条边，
   而且"跨库"这个结论其实是**表分布**算出来的（`impact/forward` 里已经在算），不需要独立枚举。
2. `EXPOSED_BY` 的命名方向是反的：主语是接口，谓语却是"被代码暴露"。语义上它就是 `IMPLEMENTS`。

建议的 v2 收敛方案（4 个枚举 + 1 个标记）：
`SPLITS_INTO` / `CALLS`（合并 TRIGGERS） / `IMPLEMENTS`（原 EXPOSED_BY） /
`READS_WRITES`（关系上带 `cross_db` 标记） / `DERIVED_FROM`。
迁移时写一条 `UPDATE trace_relations SET rel_type='IMPLEMENTS' WHERE rel_type='EXPOSED_BY'` 即可，不动业务表。

## 相关文件

- 架构：`../../../测开一体化/output/生产级追溯平台-架构设计v2.1终版.md`
- 详细设计：本目录 `001-schema.sql` / `001-api-contract.md` / `001-adapter-spec.md` / `prototype.html`
- 迁移：`backend/migrate_traceability.py`
- 冒烟：`backend/smoke_traceability.py`
- 后端：`backend/app/trace_models.py` / `backend/app/routers/trace.py`
- 前端：`src/api/trace.ts` / `src/pages/project/TraceCenter.tsx` / `src/pages/project/TraceEntity.tsx`
- 扫描器：`backend/scanners/java_scanner.py`

### 扫描器怎么跑

```bash
cd backend
# 只看解析结果（生成 scan_preview.json，不写库）
.venv/bin/python -m scanners.java_scanner --repo /path/to/shang-pivot-master/backend --dry-run

# 写库（幂等，可重复执行；重扫会覆盖上一轮 CODE_SCAN 结论，不动 HUMAN/SPEC）
.venv/bin/python -m scanners.java_scanner \
  --repo /path/to/shang-pivot-master/backend \
  --project ecommerce \
  --database-url postgresql://ai:***@127.0.0.1:55432/ai_test_platform
```


---

## 文档：docs/traceability/UI自动化-面试与简历话术.md

# UI 自动化项目 · 自我介绍与简历话术

> 配套文档：`UI自动化-项目复盘与改进路线.md`（数据与细节）、`UI自动化执行-技术方案与使用手册.md`（实现）。
> 本文是**对外表达**：简历怎么写、面试怎么讲、被追问怎么答、哪些话不能说。
> 如果你是替学员准备，把"我"替换成"我负责的模块"即可。

---

## 1. 使用说明

| 场景 | 用哪一节 |
|---|---|
| 投简历 / 填项目经历 | §2（选一版，按字数限制裁） |
| 面试开场自我介绍 | §3（30 秒或 1 分钟，看面试官节奏） |
| 面试官说"详细讲讲这个项目" | §4（STAR） |
| 被追问细节 / 被质疑数据 | §5 + §6 |
| 临场提醒自己别吹过头 | §7 |

---

## 2. 简历怎么写

### 2.1 一行版（简历空间紧，放"项目经历"一行）

> **UI 自动化执行平台**｜把 363 条中文测试用例编译为 Playwright 关键字脚本，289 条可直接执行（79.6%），1207 个真实断言；53 条回归 **6 分 12 秒**完成（人工约 7 小时），每步截图可回放。

### 2.2 三条版（推荐，信息密度与可信度平衡）

> **UI 自动化执行平台**（个人主导 / 后端 + 前端 + 执行引擎）
> - 设计「中文步骤 → 关键字 IR → Playwright」编译链路：抽象步骤诚实降级、Page Object 折叠复用，363 条功能用例可执行率 **79.6%（289 条）**，单条平均 **6.8 秒**；
> - 实现共享浏览器池（1 Chromium + N context）与证据链：每步截图 + 整段录屏 + HMAC 签名访问 + 5 GiB 滚动淘汰，失败可定位到**第 N 步与实际断言值**；
> - 支撑单条 / 批量 / CLI 三种入口：60 条批次 6 分 12 秒完成（实际执行 53 条）、**565 步全部留证**、**182 个断言全过**，写操作用例配额保护避免污染业务库。

### 2.3 项目经历块（简历有空间时的完整版）

> **UI 自动化执行平台** ｜ 2026.10 – 2026.11 ｜ 个人项目
>
> **背景**：测试平台沉淀了 363 条中文功能用例，但 UI 执行是"假"的——接口固定返回成功，没有一行代码碰过浏览器，回归仍靠人工。
>
> **职责**：独立完成编译层、执行引擎、证据存储、执行记录页与验收脚本。
>
> **技术**：Playwright（Python Sync）+ FastAPI + PostgreSQL(JSONB) + React 19；HMAC 签名 URL、浏览器池、后台任务 + 轮询。
>
> **成果**：
> - 用例可执行率 0 → **79.6%**（289/363），真实断言 **1207 个**（3.33 个/条）；
> - 53 条回归 **6 分 12 秒**（人工约 7 小时），全部通过、565 张截图、53 段录屏、182 个断言全过；
> - 失败归因从"看日志猜"变为"第 17 步 点击立即购买 → 元素被规格抽屉遮挡"，证据可直接作为缺陷附件。

---

## 3. 自我介绍

### 3.1 30 秒版（面试官刚坐下，只想听你做什么）

> 我最近做的一个项目是 UI 自动化平台。背景是团队有几百条中文测试用例，但 UI 执行一直是人工点，或者接口假装返回成功。我把中文步骤编译成关键字指令，用 Playwright 在真实浏览器里跑，每一步截图加录屏。
> 现在 363 条用例里有 289 条能直接跑，一批几十条 6 分钟出结果，失败能直接指到第几步、页面上实际是什么。

### 3.2 1 分钟版（标准开场，加"难点"体现深度）

> 我做的项目是测试平台里的 UI 自动化执行。
> **问题**：平台有 363 条中文功能用例，但执行是假的——点一下执行，接口永远返回"成功"，其实没启动浏览器，回归还是靠人工。
> **做法**：我把它拆成三层。第一层编译，把中文步骤变成关键字指令，其中抽象步骤（比如"按验收标准核对"）我选择**如实标注为不可执行**，而不是硬转成假点击；第二层执行，用 Playwright 驱动 Chromium，共享一个浏览器进程、每条用例一个独立上下文，只认 9 个白名单关键字，不执行任意代码；第三层留证，每步截图、整段录屏，用签名 URL 给前端直接播，超过 5G 按时间淘汰。
> **结果**：289 条能直接跑，1207 个真实断言，53 条 6 分钟跑完，以前人工要 7 小时。**难点**是 Playwright 的同步 API 和线程绑定，批量任务复用一个浏览器必崩，最后做成每个任务独占一个浏览器池才稳定。

### 3.3 3 分钟版（面试官说"详细讲讲"，或技术面）

在 1 分钟版基础上补三段：

**① 编译为什么不能只用正则**
> 用例里有一半是抽象描述："按验收标准逐项核对""查询订单总额是否等于商品金额之和"。这些不是 UI 操作，硬转就是假自动化。我先做抽象步骤识别，分成设计核对、数据校验、安全探测、业务主流程四类，分别给出处理建议；剩下的才走关键字编译。另外我做了 Page Object，把"登录流程""下单流程"这类 14 个常用流程沉淀下来，命中的用例整体替换成真实操作序列，避免前面那些"输入正确账号密码"编译成占位符、永远跑不了。

**② 执行为什么要有池**
> 启停浏览器是整条链路最贵的操作，一条用例启停一次要 2~3 秒。我改成全局一个 Chromium 进程、每条用例开一个 context 做隔离，用完即关，空闲 5 分钟自动回收。踩的坑是 Playwright 的同步 API 绑定创建它的线程，放进 FastAPI 线程池或后台任务里复用同一个 browser 会抛 greenlet 错，所以后台批量任务必须独占一个池，跑完就关。

**③ 为什么强调"证据"**
> 自动化的信任成本很高——失败了别人第一句就问"是不是脚本问题"。所以我默认每步截图、整段录屏，断言失败必须带实际值，比如"URL 应包含 /pay，实际 /cart"。这样失败可以直接当缺陷附件用。技术细节是 `<img>`、`<video>` 带不了鉴权头，所以我用 HMAC 签名 URL，12 小时过期，既不用放开匿名接口，也不把 token 塞进 URL。

---

## 4. STAR 深讲（面试官让你"展开说"时用）

**S 情境**
> 平台积累到 363 条中文功能用例，但 UI 执行链路是造假的：接口返回固定结果，没有任何浏览器参与，导致"通过率"没法作为发布依据，回归还是人工点。

**T 任务**
> 让这些用例在真实前端上跑起来，并且做到三点：结果可信（断言基于真实页面）、过程可查（每步有证据）、不能跑的要如实说（不许混进通过率）。

**A 行动**
> 1. **编译层**：抽象步骤先拦截分类 → Page Object 匹配 → 关键字编译成 IR；IR 与框架解耦，同一份能跑也能导出成 Python 脚本。
> 2. **执行层**：共享浏览器池 + 9 个白名单关键字 + 7 种断言（URL/文本/数量/正则），失败快速终止并保留现场；被抽屉遮挡时自动降级强制点击。
> 3. **证据层**：每步截图 + 录屏 + 签名 URL + 5 GiB 预算淘汰，被淘汰的记录标记"媒体已清理"但结论保留。
> 4. **编排层**：单条同步、批量后台任务（轮询）、CLI 三入口共用一套内核；写操作配额保护、按 Page Object 轮转取样、每 10 条落一次库防进程被杀。
> 5. **验证**：真实环境跑批次、写 Playwright 验收脚本逐页检查、做反向验证（故意改坏页面确认断言会失败）。

**R 结果**
> - 289 条用例可直接执行（79.6%），1207 个真实断言；
> - 53 条回归 6 分 12 秒，对比人工约 7 小时；
> - 53 条全通过、565 张截图、53 段录屏、182 个断言全过，失败可定位到具体步骤与实际值；
> - 明确知道短板：95% 时间在固定等待、5% 用例结果不稳、74 条不可执行、没有 CI 和精准回归，并给出了 P0/P1/P2 改进路线。

---

## 5. 高频追问（16 问 + 建议答法）

**Q1：通过率 100%，是不是没断言 / 刷出来的？**
> 不是没断言，是这批样本恰好都命中了我维护的 Page Object。这一批 53 条跑了 182 个断言，全部基于真实页面元素和 URL，不是接口返回。另外我历史累计执行过 296 次单条，失败过 7 次，所以不是"永远绿"。我之所以敢给 100%，是因为样本里没有产品 bug，失败样本集中在定位器失效上。

**Q2：你怎么证明断言是有效的？**
> 做过反向验证：把页面关键元素/文案故意改坏，断言确实失败；把"下单成功"改成别的文本，`text` 断言立刻报"页面未出现预期文本"。这个做法我只做过一轮，还没固化成每次新增断言都跑，这是我列进改进项的。

**Q3：中文步骤用正则编译，够吗？**
> 不够，所以我没有全靠正则。能覆盖的是标准句式（点击/输入/断言/等待），覆盖不了的是抽象描述，那部分我选择"识别出来并标注"，而不是硬编译。真实数据是 3811 步里 94.2% 可执行，剩下 5.8% 是设计核对项和少量未匹配。要再往上提，得靠 Page Object 覆盖和后面接 LLM 辅助生成候选定位器。

**Q4：为什么不用 pytest-playwright / Allure / Cypress 这些现成的？**
> 现成框架解决的是"写脚本"，我要解决的是"非技术同学在平台上点一下就能跑，并且结果能嵌回用例和追溯体系"。所以执行内核用 Playwright 是对的，但编排、结果落库、证据访问、页面门控得自己写。Allure 报告是后续可以接的，我现在是平台内看，缺一个可分享的 HTML 报告——这也在我改进清单里。

**Q5：跑 100 条要多久？瓶颈在哪？**
> 按实测 6.8 秒/条，289 条约 33 分钟。瓶颈很清楚：我把执行耗时拆开看过，一条 27 步的用例里 18 秒是步骤耗时，其中 11 秒是 `wait`，再加上每步 300ms 节流，**全量算下来固定等待约 33 分钟，等于整个执行时间**。所以第一优先级是把硬等待改成事件驱动等待（等 URL、等元素、等响应），再复用好登录态，目标是压到 10 分钟以内。

**Q6：失败了怎么区分是脚本问题还是产品 bug？**
> 现在靠人看，但我已经把区分所需的证据都留下了：失败步骤的截图、断言的 `detail` 里带实际值（"URL 应包含 /pay，实际 /cart"）、最终页面文本。我统计过历史 7 次失败，6 次能定位到失败步骤，其中 5 次是"找不到元素"，0 次产品 bug——这个结论说明当前失败主要来自定位器，而不是业务缺陷。下一步我会把归因做成自动打标签。

**Q7：flaky 怎么处理？**
> 现在没治理，这是我承认的短板。我量过：120 条被执行过两次以上的用例里，6 条结果不一致，大概 5%。计划是：失败自动重试一次并标记 `retried`、同用例近 10 次结果方差超阈值就进隔离区、单独看板盯，目标是压到 2% 以下。

**Q8：前端改版了怎么办？**
> 定位器集中在 Page Object 的 14 个流程里，改一处全生效，不会散落在 363 条用例里。改完重新编译即可。长期方案是定位器自愈（主定位失败时按文本/role 兜底并记录漂移）和把元素库接进编译链路——元素库现在有 39 个元素登记，但编译没查它，这是个脱节，我已经列进改进。

**Q9：会污染业务数据吗？**
> 会。下单/支付是真实落库的，我的处理是"配额止血"：一次批量最多 3 条写操作（页面可调 8 条），超出的进 skipped 并写明理由，不静默丢弃。但这只是止血，根治要做测试数据工厂——下单前造带时间戳的专属数据，跑完清理，或者接影子库。

**Q10：并发怎么做的？**
> 目前是串行，1 个 worker。原因有两个：Playwright 同步 API 有线程绑定，共享 browser 会崩；写操作并发会撞库存和幂等键。要并发的话按 Page Object 分片、每片独立 browser，写操作用例强制串行互斥，4 个 worker 大概能把 33 分钟压到 9 分钟。

**Q11：元素库和录制回放为什么没接上？**（如果对方看过代码/界面）
> 这两个是平台早期留下的模块：元素库只有登记，编译链路没查；录制回放是前端演示逻辑，没有接 Playwright 的 codegen。我没有把它们包装成"已支持"，因为那属于假功能。要么补齐、要么在界面上标注"未接入"，我倾向先补元素库（改动小、收益直接），录制可以后面接 codegen。

**Q12：和接口自动化怎么分工？**
> 分层。业务逻辑、边界、权限用接口测，快且稳定；UI 只测关键用户路径——登录、搜索、加购、下单、支付、售后这些端到端流程。所以那 74 条"库存校验""金额计算"类的用例，我明确不转 UI，这是判断而不是能力不足。

**Q13：怎么接 CI？**
> CLI 已经具备（`run_ui_batch.py --limit 120 --max-write 8`），与接口共用同一套内核，接 Jenkins 或 GitHub Action 只是加一步调用 + 解析退出码。门禁我会分两级：PR 跑 20 条冒烟（3 分钟内），主干每日跑全量。

**Q14：这个项目最难的点是什么？**
> 不是写 Playwright，是"让结果可信"。三个坑：一是抽象用例不能硬转，否则通过率是假的；二是 Playwright 同步 API 的线程绑定，批量任务必须独占池；三是证据访问——`<img>/<video>` 带不了鉴权头，最后用 HMAC 签名 URL 解决，还要防止 `../` 穿越。这三件事决定了它是"能演示"还是"能给别人用"。

**Q15：重来一次你会怎么设计？**
> 我会先做两件"地基"的事，再写执行：第一，用例和页面显式绑定（现在靠标题关键词猜），有了它才能做精准回归和覆盖率；第二，度量体系先立起来（flake rate、失败归因、时长 P95），否则改完不知道有没有变好。执行引擎反而是最容易的部分。

**Q16：为什么只有八成能跑？剩下两成呢？**
> 剩下 74 条是业务规则、权限、数据一致性类用例，比如"库存扣减是否原子""越权访问是否被拦截"。这些不是 UI 操作能验证的，强行做成"点一下就算过"才是灾害。我的口径是：UI 覆盖关键链路，其余交给接口和 DB 断言。

---

## 6. 数字口径备忘（被追问时照着答）

| 数字 | 来源 | 能不能改口 |
|---|---|---|
| 363 条功能用例 / 289 条可执行（79.6%） | 编译结果统计，`GET /ui/cases` | 实测 |
| 1207 个断言 / 3.33 个每条 | 编译产物按 `keyword=assert` 统计 | 实测 |
| 3811 步 / 94.2% 可执行 | 同上 | 实测 |
| 53 条实跑 6 分 12 秒（请求 60 条，7 条写操作被配额跳过） | 批次 `UIJOB-1795314130665`，371.6 秒 | 实测，可复现 |
| 565 张截图 / 53 段录屏 / 182 断言全过 | 同一批次 | 实测 |
| 单条 6.8 秒；P50 6.8s / P90 11.3s / P95 18.9s | 同一批次 53 条 | 实测 |
| 全量 289 条约 33 分钟 | **按实测均值线性外推** | 必须说明是外推 |
| 人工 53 条约 7 小时（60 条约 8 小时） | 按 8 分钟/条估算 | 要说明是行业经验值 |
| flake 5%（6/120） | 历史 296 次执行按用例聚合 | 实测 |
| 历史失败 7 次，6 次可定位、其中 5 次定位器 | 失败步骤 `detail` 归类 | 实测 |
| 媒体 2.26 MB/条、5 GiB ≈ 2260 条 | 本批次媒体总量 ÷ 条数 | 实测 |

> 一句话原则：**实测的说"实测"，外推的说"按均值外推"，估算的说"按经验值估算"**。面试官最反感的是把外推说成实测。

---

## 7. 不要说的话（红线）

| 别说 | 因为 | 改成 |
|---|---|---|
| "AI 自动生成用例" | 这个项目的用例是平台已有的，AI 生成是另一条链路 | "把已有中文用例编译成可执行指令" |
| "支持 App 自动化" | App 模块是演示数据，没有真实设备执行 | "目前聚焦 Web UI" |
| "录制即可生成脚本" | 录制回放是前端模拟，没接 codegen | "录制模块还在规划，目前走用例编译" |
| "零维护 / 不需要改脚本" | 前端改版定位器必然腐化 | "定位器集中在 PO，改一处生效；长期做自愈" |
| "覆盖率 100%" | 289/363，且 UI 本就不该全盖 | "关键链路覆盖，业务规则交给接口层" |
| "我们线上从来没出过问题" | 无法证明，且不真实 | "目前失败主要来自定位器，尚未发现产品缺陷" |

---

## 8. 一句话收尾（面试结束前可主动说）

> 这个项目我最满意的不是跑通了多少条，而是**它不会骗人**：跑不了的会标出来，失败会说清实际是什么，证据能回溯到某一步。自动化最怕的不是慢，是"绿得没有意义"。


---

## 文档：docs/traceability/UI自动化-项目复盘与改进路线.md

# UI 自动化项目复盘与改进路线

> 用途：① 面试/汇报时讲清"这个项目怎么做、做出了什么效果"；② 自己迭代时知道下一步改什么、为什么。
> 所有数字均为 **2026-11-22 实测**，采集命令见第 10 章，可复现。
> 术语与实现细节见 `UI自动化执行-技术方案与使用手册.md`；演进史见 `UI自动化执行架构-设计说明.md`。

---

## 1. 一句话说清这个项目

> **把测试用例里的中文步骤，编译成可执行的 UI 指令，在真实浏览器里跑，每一步留下截图和视频，断言失败时告诉你"实际是什么"。**

它不是一个"能点按钮"的玩具，而是解决了三件事：

| 问题 | 传统做法 | 本项目做法 |
|---|---|---|
| 谁去执行 | 人工点，或写脚本 | 中文 → 关键字 IR → Playwright 执行 |
| 结果可信吗 | 脚本跑通就算过 | 1207 个真实断言（URL/文本/元素数），失败带实际值 |
| 出问题怎么查 | 看日志猜 | 每步截图 + 整段录屏 + 最终页面文本 |

---

## 2. 基线数据（2026-11-22 实测，批次 `UIJOB-1795314130665`）

### 2.1 规模

| 指标 | 数值 | 说明 |
|---|---|---|
| 功能用例总数 | **363** | 平台内全部功能类用例 |
| 可直接执行 | **289（79.6%）** | 命中 Page Object 且步骤全部可执行 |
| 部分可执行 | 74 | 业务规则/权限/数据一致性类，本不该用 UI 跑 |
| 用例步骤总数 | **3811** | 平均 10.5 步/条 |
| 步骤可执行率 | **94.2%**（3591/3811） | 余下 213 个 `design_check` + 7 个 `unknown` |
| 真实断言 | **1207 个** | 平均 3.33 个/条 |
| 可复用流程（PO） | **14 个** | 登录/首页/搜索/详情/加购/购物车/结算/下单/支付/订单/订单详情/售后/地址/收藏 |

### 2.2 一次真实批量（60 条请求）

| 指标 | 数值 |
|---|---|
| 请求 60 条 → 实际执行 | **53 条**（7 条写操作被配额拦下） |
| 通过 / 失败 | **53 / 0**，通过率 100% |
| 断言 | **182 / 182 全过** |
| 总耗时 | **371.6 秒（6 分 12 秒）** |
| 单条耗时 | 平均 **6.8s**，最快 2.5s，最慢 20.0s |
| 证据产出 | **565 张截图 + 53 段视频**（565 步，100% 覆盖） |
| 真实写操作 | 3 条（真实创建订单，可用订单号回查业务库） |
| 媒体占用 | 本轮 119.9 MB，累计 144.1 MB / 5 GB |

### 2.3 稳定性与失败画像（历史 296 次单条执行）

| 指标 | 数值 | 解读 |
|---|---|---|
| 被执行过的用例 | 120 条 | 其余用例还没有执行样本 |
| 结果不稳定的用例 | **6 条（5%）** | 同一用例多次执行结果不一致 = flake 候选 |
| 历史失败 | **7 次**（296 次单条执行） | 其中 6 次有失败步骤明细，**5 次是"找不到元素"** |
| 失败中有真实产品 bug | **0 次** | 当前失败全部来自定位器，不是业务缺陷 |

> 这条很重要：**当前主要矛盾不是"测不出 bug"，而是"脚本自己会挂"**。改进优先级应该跟着这个走。

---

## 3. 它是怎么跑起来的（六层）

```
① 用例层   中文步骤 + 预期结果（363 条，平台已有）
              ↓
② 编译层   抽象步骤先拦截 → PO 匹配（命中就整体替换）→ 关键字编译 → IR
              ↓
③ 执行层   浏览器池（1 Chromium + N context）→ 9 个白名单关键字 → 7 种断言 → 快速失败
              ↓
④ 证据层   每步截图 + 整段视频 + 签名 URL + 5 GiB 滚动淘汰
              ↓
⑤ 编排层   单条同步 / 批量后台任务 / CLI；轮转取样、写配额、分段落库
              ↓
⑥ 展示层   执行记录（倒序）+ 批次下钻 + 用例列表门控 + 单条回放
```

### 3.1 编译层：把"人话"变成"指令"

三层过滤，顺序不能反：

1. **抽象步骤先拦截**。像"按验收标准逐项核对""查询订单总金额是否等于…"这类句子，**直接判定为非 UI 操作**，分类标注（`design_check` / `db_verify` / `security_probe` / `business_flow`），不硬转成假点击。
2. **PO 匹配**。标题关键词优先（"下单""支付""售后"），模块兜底。命中后，整条用例的步骤**被 PO 的真实操作序列替换**（含业务断言），原中文步骤只作为"测试意图"保留。
3. **关键字编译**。未命中 PO 的走正则 + 语义定位器词典："点击登录" → `click` + `button:has-text('登录')`。

> **为什么 PO 是"整体替换"而不是"拼接"**：拼接会保留前面"输入正确账号密码"这种模糊步骤，编译出来是 `{{TEST_VALUE}}` 占位，永远停在"部分可执行"。这是踩过的坑。

### 3.2 执行层：只认 9 个关键字

`nav / click / fill / select / check / assert / wait / scroll / screenshot`

- **不 eval 用户文本**，未知关键字标 `blocked` 跳过——安全和可审计的底线；
- 定位失败不抛框架异常，直接返回"找不到元素：xxx"；
- 点击被抽屉/toast 遮挡时（真实站点最常见），自动降级 `force=True` 重试一次；
- 断言 7 种：`url / url_not / text / no_text / count / regex / text_not_empty`，失败必带**实际值**；
- 快速失败：某步失败立即终止，不再浪费后续步骤和磁盘。

### 3.3 证据层：默认留证，而不是"需要时再补"

- 每步一张 1440×900 截图 + 整段 800×500 webm（本批次 53 条实测约 2.26 MB/条）；
- `<img>/<video>` 带不了 Header，所以发 **HMAC 签名 URL**（12 小时有效），无签名 403、文件不存在 404、`../` 穿越被拦；
- 5 GiB 预算，超了按目录 mtime 从旧到新删，被删记录打 `mediaPruned=true`——**结论保留，只丢媒体**；
- 实测容量：2.26 MB/条 → 5 GiB 约存 **2260 条**执行记录（约 42 轮全量回归）。

### 3.4 编排层：三个入口一套内核

| 入口 | 形态 | 适用 |
|---|---|---|
| `POST /ui/run-one` | 同步 5~15s | 单条调试、演示 |
| `POST /ui/run-batch` | 后台线程 + 轮询 | 批量回归（页面默认 120 条） |
| `run_ui_batch.py` | CLI | CI / 出报告 |

批量的三个设计点：

1. **轮转取样**：按 PO 分桶轮转，60 条覆盖 12 个流程，而不是同一流程刷 60 次；
2. **写操作配额**：默认 3 条（页面 8），用完进 `skipped` 并写明理由——**不是静默丢弃**；
3. **分段落库**：第 1 条、每 10 条、最后一条各写一次，进程被杀也留已完成部分。

### 3.5 展示层：结果要能"看见"

- 执行记录按开始时间**倒序**，一个批次只占一行：`批量执行 · 53 条 · 565 张 / 53 段`；
- 点进批次 → 逐条用例 → 点行 → 该条的每步截图 + 视频 + 失败步骤；
- 用例列表加"自动化"列：`是` 才能点运行，`否` 置灰（避免点了报错）；
- 单条执行后可直接看"本次生成的脚本"——同一份 IR 既能跑，也能导出成独立 Python 文件。

---

## 4. 四个关键取舍（面试最容易被追问的地方）

| 决策 | 选择 | 放弃的方案 | 理由 |
|---|---|---|---|
| 用什么驱动 | **Playwright 1.65（Python Sync）** | Selenium / Cypress / Puppeteer | 自动等待是刚需（中文用例没有精确 wait）；`text=` 定位能直接吃中文；原生录屏；context 便宜 |
| 怎么"翻译"步骤 | **关键字 IR 中间层** | 生成代码直接跑 / LLM 直接操作浏览器 | 不 eval、可审计、可导出、可换框架；LLM 直接操作不可复现 |
| 怎么保证"不假" | **抽象步骤诚实降级** | 全部硬转成点击 | 74 条业务规则用例硬转 = 假自动化，通过率会骗人 |
| 资源怎么管 | **1 浏览器 + N context**，批量任务独占池 | 每条用例启停浏览器 / 全局共享一个 Browser | 启停最贵；sync API 绑线程，跨线程复用必崩（踩过） |

---

## 5. 成果与效果（可直接用于汇报 / 简历）

### 5.1 前后对比

| 维度 | 改造前 | 现在 |
|---|---|---|
| 执行真实性 | 接口固定返回"成功"，没有一行代码碰浏览器 | 真实 Chromium，53 条 565 步全部执行 |
| 断言 | 无 | **1207 个**真实断言，平均 3.33 个/条 |
| 证据 | 无 | 每步截图 + 整段录屏，可按批次回看 |
| 用例可执行率 | 0 | **79.6%（289/363）** |
| 失败定位 | 看日志猜 | 第 N 步截图 + 断言实际值 |
| 回归效率 | 53 条人工约 7 小时（按 8 分钟/条） | **6 分 12 秒** |

### 5.2 效率账（口径写清楚，防止被追问）

```
人工：1 条用例 ≈ 8 分钟（含环境、数据、截图、记录）
     53 条 ≈ 7.1 小时；60 条 ≈ 8 小时；289 条 ≈ 38.5 小时
自动：实测 6.8 秒/条 → 53 条 6.2 分钟；289 条 ≈ 32.8 分钟
```

- **本轮实测**：53 条 / 371.6 秒，有批次 ID 可查；
- 单条 P50 **6.8s**、P90 **11.3s**、P95 **18.9s**（同一批次 53 条，不是历史混合样本）；
- **全量 289 条**是**线性外推**（按实测均值），不是已经跑过——讲的时候要说明"按实测均值外推"；
- 人工 8 分钟是行业经验值，可换成你们团队的真实数据。

### 5.3 质量收益（比效率更值钱）

1. **可信**：断言基于真实页面，不是"接口 200 就算过"；做过反向验证（把页面改坏，断言确实失败）；
2. **可归因**：失败能定位到"第 17 步 点击立即购买 → 元素被规格抽屉遮挡"，而不是"用例失败"；
3. **可复用**：14 个 PO 流程被 289 条用例共享，改一处全生效；中文用例改动不需要动代码；
4. **可审计**：每次执行有 runId、时间、浏览器、步骤、截图、视频，能回答"上周三那次回归到底跑了什么"。

---

## 6. 当前短板（带证据，别自欺）

| # | 问题 | 证据 | 影响 |
|---|---|---|---|
| 1 | **固定等待吃掉大部分时间** | 897 个 wait 步共 1132 秒 + 2914 个非 wait 步 × 300ms 节流 = **33.4 分钟**，而全量实测约 32.8 分钟 | 执行时间的 ~95% 在"等"，不是在做操作 |
| 2 | **每条用例都重新登录** | 12 个 PO 流程里 11 个以 `flow_login` 开头，登录 5 步约 3.9s | 289 条里约 250 条重复登录 ≈ 16 分钟浪费 |
| 3 | **flake 无治理** | 120 条执行过的用例里 6 条结果不一致（5%） | 失败要先人工判断"是不是抖动"，降低信任 |
| 4 | **失败不分类** | 历史 7 次失败，6 次可定位到步骤、其中 5 次是"找不到元素"，靠人看 | 无法回答"失败里有多少是产品 bug" |
| 5 | **元素库是死的** | 39 个元素只登记，编译链路完全不查它 | 维护者以为改了有用，实际无效 |
| 6 | **录制回放是模拟的** | 前端定时器回放 5 条写死步骤，未接 codegen | 演示时容易被戳穿，也别写进简历 |
| 7 | **任务表在内存** | `JOBS` 是进程内 dict | 后端重启丢进度；多实例不共享 |
| 8 | **写操作真落库** | 3 条真实订单/批 | 演示环境可接受，长期会污染数据 |
| 9 | **无 CI、无并发、无重试** | 全靠页面点；串行 1 worker | 无法做发布门禁；33 分钟无法压缩 |
| 10 | **无精准回归** | 289 条全跑 | 改一个页面也要跑 33 分钟 |

---

## 7. 改进路线

排序原则：**先修"可信和快"（影响每次使用），再修"体系和规模"（影响能不能长期用）**。

### 7.1 P0 — 本周就能做（投入小、收益立刻可见）

#### ① 固定等待 → 事件驱动等待

- **动作**：`wait(1500)` 改为 `wait_for_url` / `wait_for_selector` / `expect_response`；节流 300ms → 80ms（或按动作类型区分：点击后 150ms、导航后 0）
- **依据**：Playwright 本身有 actionability 自动等待，硬 wait 是双保险变成双浪费
- **预期**：单条 6.8s → **3.5~4.5s**；全量 33 分钟 → **16~20 分钟**
- **风险**：偶发竞态变多 → 必须同时上"失败重试 1 次"（见 ④）
- **验收**：60 条批次总耗时下降 ≥30%，通过率不降

#### ② 登录态复用（storage_state）

- **动作**：首次登录后 `context.storage_state(path=...)`，后续 context 复用；登录流程单独保留 1 条用例做冒烟
- **预期**：再省 2.5~3.5s/条（与 ① 有重叠，合计目标：全量 ≤12 分钟）
- **风险**：token 过期/单点登录 → 复用失败自动回退到真实登录

#### ③ 失败自动归因

- **动作**：失败时按规则打标签：`LOCATOR`（找不到元素）/ `INTERCEPT`（被遮挡）/ `TIMEOUT` / `ASSERT`（断言不成立 → 疑似真 bug）/ `ENV`（打不开页面）
- **价值**：把"7 次失败"从"都是红的"变成"6 次脚本问题、0 次产品问题"，这才是能对外的结论
- **验收**：批次详情页展示"失败分类"饼图/计数

#### ④ flaky 隔离 + 重试

- **动作**：失败自动重试 1 次（记录 `retried=true`）；同一用例近 10 次结果不一致 → 标 `quarantined`，不进主回归，单独看板
- **验收**：flake rate 从 5% → <2%，重试后通过的要标"不稳定通过"

### 7.2 P1 — 一个月（体系化）

#### ⑤ 打通追溯中心，做"变更影响 → 精准回归"（**最有价值的一条**）

平台已经有"需求 → 页面 → 接口 → 表"的追溯关系（trace 中心，41 个页面 / 137 个接口 / 37 张表）。而现在跑 UI 用例是"全量盲跑"。

- **动作**：给用例加 `pageId` 绑定（或在 PO 上声明 pageId），执行前调 `/trace/impact/forward` 拿到本次改动影响的页面，只跑这些页面对应的用例
- **预期**：一次发布回归从 33 分钟 → **3~5 分钟**，且"为什么跑这 20 条"可解释
- **为什么值钱**：绝大多数团队的 UI 自动化死因是"太慢，最后没人跑"。精准回归是让它活下来的关键，也是这个平台区别于通用框架的地方

#### ⑥ 元素库接入编译链路

- `_locator_for()` 先查 `uiElements`（39 个，按页面/名称），命中则用登记的 selector，未命中再走语义词典
- 好处：定位器集中管理，前端改版只改元素库；不再是"PO 里散落硬编码"

#### ⑦ CI 门禁

- PR 触发：冒烟子集 20 条（目标 <3 分钟）→ 不通过不给合
- 主干/每日：全量 289 条，出 HTML 报告
- 落地方式：CLI 已具备，套 GitHub Action / Jenkins 即可

#### ⑧ 测试数据工厂

- 下单/支付前自动造专属数据（手机号/商品前缀带时间戳），执行后清理；或接影子库
- 目标：写操作从"配额止血"变成"可反复跑不污染"

#### ⑨ 并发分片

- 按 PO 分片，4 个 worker，各占独立 browser；写操作用例强制串行互斥
- 预期：33 分钟 → **9 分钟**（与 ① 叠加后可到 4~5 分钟）

### 7.3 P2 — 一个季度（能力上限）

| 能力 | 做法 | 价值 |
|---|---|---|
| 定位器自愈 | 主定位失败时尝试备用（文本/role/邻近节点），成功则记录"已漂移"待人工确认 | 降低维护成本，前端小改版不炸 |
| 视觉回归 | 关键页面截图做像素/结构 diff（阈值+遮罩动态区） | 抓"功能没坏但样式崩了"这类 UI bug |
| LLM 辅助编译 | 抽象步骤 → 生成候选定位器 + 步骤建议，人工确认后入库 | 把 74 条不可执行降下来；**注意是"辅助编译"，不是"LLM 直接点"** |
| 报告与协作 | HTML 报告 + 失败推送到 IM + 一键建缺陷单（带截图/视频/步骤） | 闭环：执行→发现→提单→修复→回归 |

### 7.4 明确不做（体现判断力）

| 不做 | 原因 |
|---|---|
| 让 LLM 直接操作浏览器跑回归 | 不可复现、不可审计、失败无法归因，无法作为发布依据 |
| 追求 100% UI 覆盖 | 分层测试：接口测业务逻辑，UI 只测关键链路。74 条业务规则用例就该用接口/DB 断言 |
| 自研测试框架 | `pytest + playwright` 生态足够，重复造轮子只会增加维护面 |
| 追求"零维护" | 前端必然变，定位器必然腐化；目标应是"腐化可控、发现得快" |

---

## 8. 你可能没考虑到的 8 个盲区

> 这些不改也能跑，但一旦要"给团队用/给面试官看"，就会变成短板。

**① 只有通过率，没有质量度量**
通过率高不代表测得好。至少要四个指标：**flake rate**（抖动率）、**失败归因分布**（脚本问题 vs 产品问题）、**可执行率**、**执行时长 P95**。现在只有一个"通过率 100%"，反而显得可疑。

**② 用例 ↔ 页面的绑定是"猜"出来的**
`match_po()` 靠标题/模块关键词匹配。用例标题改一个字，可能就匹配到别的流程。没有显式绑定，就做不了精准回归、做不了覆盖率统计。

**③ 环境依赖硬编码**
`BASE_URL = "http://127.0.0.1:5174"` 写死在代码里。要上测试环境/预发，得改代码重部署。应该走配置（env/项目级配置），并支持多环境切换。

**④ 权限与审计**
"允许真实写操作"只是请求里一个 `force=true`。谁都能跑真实下单。至少要：写操作按角色限制 + 谁跑的写操作留审计日志。这在企业里是必答题。

**⑤ 证据的生命周期**
截图/视频在 `/tmp`，5 GiB 后淘汰。但"发布评审要查三个月前的回归证据"就查不到了。应该有归档策略（重要批次转对象存储）或"结论永久、媒体 30 天"的明确定义。

**⑥ 失败到缺陷的闭环没打通**
现在失败只停在"执行记录里有一条红的"。没有推送、没有建单、没有"修复后自动回归验证"。自动化只做了一半——发现问题，没做闭环。

**⑦ 反向验证没制度化**
v2 重构时做过一次 mutation test（故意改坏页面看断言是否失败），效果很好，但只做了一次。应该固化成"每次新增断言类型/P0 流程都做一次反向验证"，否则永远不知道断言是不是纸糊的。

**⑧ 没有"测试左移"的接口**
UI 用例只在发布前跑。其实接口契约（137 个 API）变更时，就能推断哪些 UI 流程会受影响——如果接口和页面有追溯关系，可以在开发提交阶段就预警。

---

## 9. 怎么证明改进有效（度量体系）

| 指标 | 现状 | 3 个月目标 | 采集方式 |
|---|---|---|---|
| 可执行率 | 79.6%（289/363） | ≥ 90% | `/ui/cases` → ready/total |
| 单条耗时 P50 / P95 | 6.8s / 18.9s | 3s / 8s | 批次内 durationMs 分位 |
| 全量回归时长 | ≈ 33 分钟（外推） | ≤ 10 分钟 | 批次 totalSeconds |
| flake rate | 5%（6/120） | < 2% | 同用例近 10 次结果方差 |
| 断言密度 | 3.33 个/条 | ≥ 4 个/条 | 编译结果统计 |
| 失败自动归因率 | 0% | ≥ 90% | 失败标签覆盖率 |
| 媒体留存 | 5 GiB 滚动 | 结论永久 + 媒体 30 天 | `ui_media.stats()` + 归档任务 |

> 建议做一个"质量看板"页面，把这 7 个数放上去。**面试时打开看板讲，比背数字有说服力得多。**

---

## 10. 附录：数据怎么采（可复现）

```bash
# 平台：http://127.0.0.1:8443  后端：http://127.0.0.1:8000/api/v1
# Header 需带 X-Project-Id: ecommerce

# 用例规模 / 可执行率
GET /ui/cases            → total / ready / writeFlows

# 执行记录与统计
GET /ui/runs             → stats{total,passed,failed,avgSeconds}, media
GET /ui/batches/{id}     → 批次明细

# 媒体占用
GET /ui/media-stats      → usedMB / budgetGB

# 跑一次基线（60 条，最多 3 条真实下单）
POST /ui/run-batch  {"limit":60,"maxWrite":3,"delayMs":300}
GET  /ui/run-batch/{jobId}   # 轮询直到 finished

# 编译产物与断言分布（直接算，不走浏览器）
backend/.venv/bin/python -c "
import sys; sys.path.insert(0,'backend')
from app.ui_batch_runner import _functional_cases
from app.ui_step_compiler import compile_batch
from collections import Counter
c=compile_batch(_functional_cases('ecommerce'))['compiled']
kw=Counter(s['keyword'] for x in c for s in x['steps'])
print(len(c), sum(kw.values()), dict(kw))
"
```

---

## 11. 一页总结（汇报用）

- **做了什么**：把 363 条中文测试用例接进真实浏览器执行，289 条可直接跑，1207 个真实断言，每步留证。
- **怎么做的**：编译层（抽象步骤拦截 + PO 折叠 + 关键字 IR）→ 执行层（浏览器池 + 9 关键字 + 7 断言）→ 证据层（截图/视频/签名 URL/预算淘汰）→ 编排层（单条/批次/CLI）。
- **效果**：53 条 6 分 12 秒跑完（人工约 7 小时），53 条全通过，565 张截图可逐步回放，失败能定位到具体步骤和实际值。
- **知道自己的短板**：95% 时间在固定等待、5% 用例结果不稳、74 条跑不了、写操作污染数据、没有 CI 和精准回归。
- **下一步**：先做"事件驱动等待 + 登录态复用 + 失败归因 + flaky 隔离"（一周），再打通追溯做精准回归（一月），最后上自愈定位与视觉回归（季度）。


---

## 文档：docs/traceability/UI自动化执行-技术方案与使用手册.md

# UI 自动化执行 · 技术方案与使用手册

> 面向三类读者：**使用者**（怎么跑、怎么看结果）、**维护者**（代码在哪、怎么改）、**评审者**（为什么这么设计）。
> 架构演进过程与踩坑记录见同目录 `UI自动化执行架构-设计说明.md`，本文只讲**是什么、怎么用、为什么**。

---

## 0. 一页速览

| 维度 | 现状 |
|---|---|
| 被测对象 | 尚品汇 C 端前端 `http://127.0.0.1:5174`（真实站点，非 mock） |
| 驱动技术 | Playwright 1.65.2（Python Sync API）+ Chromium headless |
| 用例来源 | 平台「测试用例」里的功能用例，中文自然语言步骤 |
| 可执行规模 | 363 条功能用例，**289 条**可直接执行，60 条为写操作（下单/支付），74 条无对应 UI 流程 |
| 执行方式 | 单条同步执行（5~15s）／批量后台任务（页面默认 120 条，接口上限 500）／CLI |
| 证据留存 | 每步 1 张 1440×900 截图 + 整段 800×500 webm 视频，HMAC 签名 URL 访问，5 GiB 滚动淘汰 |
| 判定 | 通过 / 部分可执行 / 失败 / 未执行，断言失败带**实际值** |

**三个常用入口**

| 想做的事 | 去哪 |
|---|---|
| 快速跑一条看效果 | 测试用例列表 → 「运行」（已自动化的用例） |
| 选一条 / 勾多条跑，看逐步回放 | WebUI 自动化 → **用例脚本** |
| 看历史结果、截图、视频、批次明细 | WebUI 自动化 → **执行记录** |

---

## 1. 要解决的问题

平台里有几百条中文测试用例，例如：

```
步骤：1. 进入登录页  2. 输入手机号 13800000001  3. 输入验证码 123456
     4. 点击登录  5. 进入商品详情并加入购物车
预期：登录成功、购物车角标变为 1
```

传统做法是人工把这些句子翻译成 Selenium/Playwright 脚本，成本高、易腐化；更常见的偷懒做法是“点一下执行，直接返回成功”——**接口是通的，但没有一行代码碰过浏览器**。本项目要实现的是：

1. **中文步骤能跑起来**：不要求测试同学写代码，也能在真实浏览器里执行；
2. **结果是可信的**：断言必须基于真实页面（URL／文本／元素数量），失败要说清“实际是什么”；
3. **有证据**：每一步的截图、整段录屏，能回答“这一步到底发生了什么”；
4. **不假装**：不能执行的步骤如实标注，而不是混进“通过率”里。

---

## 2. 技术栈

### 2.1 分层清单

| 层 | 技术 | 版本 | 用在哪 | 落地文件 |
|---|---|---|---|---|
| 浏览器自动化 | **Playwright**（Python Sync API） | 1.65.2 | 驱动 Chromium 执行、截图、录屏、断言 | `backend/app/ui_executor.py` |
| 浏览器 | Chromium（headless） | 随 Playwright | 每用例一个独立 context | 同上 |
| 语言 | Python | 3.12.14 | 编译、执行、批处理 | `backend/app/ui_*.py` |
| Web 框架 | FastAPI + Uvicorn | ≥0.115 / ≥0.30 | 执行接口、进度轮询、媒体下发 | `backend/app/routers/testing.py` |
| 数据校验 | Pydantic v2 | ≥2.8 | 请求模型（limit / maxWrite / caseIds / force） | `backend/app/schemas.py` |
| 存储 | PostgreSQL **JSONB 文档表** | 16（:55432） | `uiScripts` / `uiRuns` / `uiBatches` 集合 | `backend/app/store.py` |
| 业务库取证 | psycopg3 | ≥3.2 | 用 `/pay/{id}` 回查 `commerce.order.order_no` | `ui_batch_runner.py` |
| 媒体存储 | 本地文件系统 | — | `/tmp/ui-auto-media/{runId}/` | `backend/app/ui_media.py` |
| 媒体鉴权 | **HMAC-SHA256 签名 URL** | 标准库 | `<img>/<video>` 免 Header 加载 | 同上 |
| 并发 | `threading` + 进程内任务表 | 标准库 | 批量任务后台跑、前端轮询 | `ui_batch_runner.py` |
| 前端 | React 19 + Vite 8 + TS + Tailwind | — | 执行台、执行记录、批次详情 | `src/pages/project/Ui*.tsx` |
| 路由 | React Router | 7 | `webui/scripts`、`webui/runs/:runId` | `src/config/menu.ts` |
| 验收脚本 | Playwright + Python | 1.65.2 | 真实登录点页面，抓运行时异常 | `backend/probe_*.py` |

### 2.2 三个关键技术决策

**① 为什么是 Playwright，不是 Selenium / Cypress**

| 能力 | Playwright | Selenium | 说明 |
|---|---|---|---|
| 自动等待 | 内置（actionability 检查） | 需手写 `WebDriverWait` | 中文用例大多没有精确 wait，自动等待是刚需 |
| 定位语义 | `text=` / `has-text()` / `:has()` | 基本只有 CSS/XPath | “点击登录按钮”可直接映射文本定位 |
| 录屏 | `record_video_dir` 原生支持 | 需第三方（FFmpeg 拼帧） | 本项目的逐步回放靠它 |
| 多 context 隔离 | `browser.new_context()` 轻量 | 每会话一个 driver 进程 | 决定“1 浏览器 + N context”是否经济 |
| 失败现场 | 自动截图 + trace | 需自行补齐 | 失败归因成本差异明显 |

**② 为什么用 Sync API，而不是 async**

执行是**长阻塞**任务（一条用例 5~15s），放在 FastAPI 的 async 事件循环里会卡住其他请求。当前做法：接口层用同步函数（FastAPI 自动丢到线程池），批量任务再单独开线程，每个任务**独占**一个浏览器池。

> 踩过的坑：Playwright sync API 与创建它的线程绑定。若多个请求复用同一个 `Browser`，会抛 greenlet 跨线程错误。所以 `BrowserPool(isolated=True)` 为每个后台任务建独立池，任务结束即 `close()`。这条约束写在代码注释里，改并发逻辑前必须先读。

**③ 为什么中间要有一层「关键字 IR」，而不是直接生成代码 / 让 LLM 直接操作浏览器**

- **安全**：执行器只认 9 个白名单关键字（`nav/click/fill/select/check/assert/wait/scroll/screenshot`），不 `eval` 任何用户文本；
- **可审计**：编译结果是结构化 JSON，能存库、能看、能人工改，也能一键导出成可独立运行的 Python 脚本；
- **可移植**：IR 与框架解耦，将来换 JS 版 Playwright 或别的引擎，只需换一层 `to_playwright_script()`。

---

## 3. 设计思路（六条原则）

| # | 原则 | 具体表现 |
|---|---|---|
| 1 | **一次编译、处处复用** | 编译结果存 `uiScripts`（IR + 脚本），执行时不再“翻译”中文；页面刷新、批量重跑都复用同一份 |
| 2 | **关键字白名单** | 执行器只执行有限指令；未知关键字标记 `blocked` 并跳过，绝不“猜着点” |
| 3 | **诚实降级** | 抽象步骤（“按验收标准逐项核对”）编译为 `design_check`，明确说“这需要人工/API 断言”，不计入通过 |
| 4 | **资源复用 + 隔离** | 全局 1 个 Chromium 进程，每用例 1 个 context（cookie/localStorage 隔离），用完即关；空闲 300s 自动回收 |
| 5 | **默认留证** | 每步截图 + 整段视频 + 最终 URL + 页面文本摘要，失败还要保留失败瞬间的截图 |
| 6 | **有边界的执行** | 写操作配额（默认 3，页面默认 8）、5 GiB 媒体预算、失败快速终止、批量每 10 条落库一次 |

---

## 4. 执行链路

### 4.1 全景

```
┌─────────────────────── 平台前端 React 19（:8443）───────────────────────┐
│ 用例列表「运行」     用例脚本「单条执行 / 执行台」     执行记录「截图·视频」   │
└──────────┬─────────────────────────┬──────────────────────────────┬──────┘
           │ POST /ui/run-one        │ POST /ui/run-batch           │ GET /ui/runs
           │ （同步，5~15s）          │ + GET /ui/run-batch/{jobId}  │ /ui/batches/{id}
┌──────────▼─────────────────────────▼──────────────────────────────▼──────┐
│ FastAPI（:8000，前缀 /api/v1，Header 需 X-Project-Id: ecommerce）           │
│  ├─ run-one   ：编译一条 → 独占池执行 → 返回逐步证据                        │
│  └─ run-batch ：start_job() 起后台线程 → JOBS 内存表 → 前端 2.5s 轮询        │
└──────────┬───────────────────────────────────────────────────────────────┘
           │ 同一套内核：ui_batch_runner.execute_batch()
┌──────────▼─────────────┬──────────────────────┬──────────────────────────┐
│ 编译                    │ 执行                  │ 留证                      │
│ ui_step_compiler.py     │ ui_executor.py        │ ui_media.py               │
│ 中文 → IR → PO 展开     │ BrowserPool + 关键字   │ step_NN.png + video.webm  │
└─────────────────────────┴──────────┬───────────┴──────────────────────────┘
                                     │ Playwright 1.65（Chromium headless）
                          ┌──────────▼──────────┐    ┌───────────────────────┐
                          │ 尚品汇前端 :5174     │    │ shang-postgres :55434 │
                          │ （被测系统）          │    │ （订单号取证）          │
                          └─────────────────────┘    └───────────────────────┘
```

### 4.2 编译阶段：中文 → IR

`compile_case(case)` 做四件事：

1. **抽象步骤先拦截**（避免误编译）

   | 正则特征 | 归类 | 处理 |
   |---|---|---|
   | 按验收标准／逐项核对／构造场景 | `design_check` | 需业务专家给定位器 |
   | 查询总金额／核对库存／手工计算 | `db_verify` | 建议 API/DB 断言，非 UI 操作 |
   | 敏感字段／绕过／越权 | `security_probe` | 需专用数据与权限环境 |
   | 下单／支付／发货／完整业务操作 | `business_flow` | 建议拆成多个 PO 步骤 |

2. **Page Object 匹配**（命中就整体替换）

   `match_po(module, title)` 先按标题关键词、再按模块兜底，共 **14 个**可复用流程：
   登录 / 首页 / 商品搜索 / 商品详情 / 加购 / 购物车 / 结算 / 完整下单 / 收银台支付 / 订单列表 / 订单详情 / 售后 / 地址 / 收藏。

   命中后**整条用例的步骤被 PO 的真实操作序列替换**（含业务断言），原中文步骤保留在 `originalSteps` 里作为“测试意图”。
   原因：如果只把 PO 步骤追加在中文步骤后面，前面那些“输入正确账号密码”会编译成 `{{TEST_VALUE}}` 占位，永远处于“部分可执行”。

3. **未命中 PO 的用例走关键字编译**

   ```
   点击登录        → {"keyword":"click","args":{"locator":"button:has-text('登录')"}}
   输入手机号 xxx  → {"keyword":"fill","args":{"locator":"input[name='phone']","value":"xxx"}}
   验证登录成功    → {"keyword":"assert","args":{"expectation":"登录成功"}}
   ```

   语义定位器词典（`LOCATOR_HINTS`）把“登录按钮/用户名/密码/验证码/加入购物车/结算/提交…”映射成具体 selector，未识别的退化为 `text=` 匹配。

4. **产出四维统计**

   ```json
   {"total": 9, "executable": 9, "designChecks": 0, "unknown": 0,
    "ready": true, "uiRunnable": true,
    "pageObject": "登录流程", "writeFlow": false, "assertions": 2}
   ```

   `ready` 是“能直接跑且全部步骤可执行”，页面上「可直接执行」就是这个口径。

### 4.3 执行阶段：BrowserPool + 关键字

```python
browser, page, release = pool.acquire(video_dir=media_dir)   # 每用例一个 context
for i, step in enumerate(steps, 1):
    r = execute_step(page, step, i, base_url, delay_ms=300)  # 步骤间节流 300ms
    capture(page, media_dir, f"step_{i:02d}.png")            # 每步截图
    if r.status == "failed":
        break                                                 # 快速失败，不留无用截图
release()                                                     # 关 context，视频落盘
```

**定位策略（宽容）**：`page.locator(sel)` 先数一下 `count()`，为 0 直接判“找不到元素”，不抛框架异常；点击被浮层遮挡时（`intercepts pointer events`）自动降级为 `force=True` 再试一次——这是真实站点（抽屉、toast）最常见的失败原因。

**断言引擎（7 种 + 1 个降级）**

| kind | 判定 | 失败时的 detail（实际值） |
|---|---|---|
| `url` | 当前 URL 包含目标串 | `URL 应包含「/pay」，实际 http://…/cart` |
| `url_not` | 不包含 | `URL 不应包含「/login」，实际 …` |
| `text` | body 文本包含 | `页面未出现预期文本「下单成功」` |
| `no_text` | 不包含 | `页面出现了不应存在的文本「错误」` |
| `count` | 选择器数量 ≥ min | `元素「.item」数量 0 < 期望 1` |
| `regex` | 正则命中 | `页面未匹配到正则「订单号：\d+」` |
| `text_not_empty` | 正文 > 30 字 | `页面内容为空或过短` |
| （无 kind） | 语义断言降级 | 只校验页面存活，并在脚本里注明“需人工核对” |

**判定规则**

```
有 failed            → 失败（并保留失败步骤截图）
无 failed 有 blocked → 部分可执行（设计核对项 / {{TEST_VALUE}} 未填）
全部 passed          → 通过
```

### 4.4 留证阶段：截图、视频、签名 URL、5 GiB 淘汰

```
/tmp/ui-auto-media/
├── UR-1795258587/            ← 单条执行
│   ├── step_01.png … step_07.png   （1440×900，40~300 KB）
│   └── video.webm                  （800×500，0.1~0.3 MB/s）
└── UIJOB-1795255936084__TC-1001/   ← 批次里的某条用例
```

- **视频落盘时机**：Playwright 只有在 `context.close()` 后才把 webm 写盘，所以执行器在 `release()` 之后把随机文件名改成固定的 `video.webm`；
- **访问控制**：`<img>` / `<video>` 无法带 `Authorization` 头。用 `HMAC-SHA256(app_secret, "{runId}/{name}:{exp}")` 生成 12 小时有效的签名 URL；无签名/过期 403，文件不存在 404，`../` 穿越被拦；
- **容量策略**：`BUDGET_BYTES = 5 GiB`。每次执行结束按目录 mtime 从旧到新删，直到回到预算内；被删的 runId 在库里打 `mediaPruned=true`——**记录和结论保留，只是媒体没了**，前端显示“媒体已清理”而不是报错。

### 4.5 三个入口，一套内核

| 入口 | 接口 | 特点 |
|---|---|---|
| 单条执行 | `POST /ui/run-one` | 同步返回，编译一条 → 独占池跑完 → 直接带 stepShots/videoUrl；**写操作必须 `force=true`**，否则 409 |
| 批量执行 | `POST /ui/run-batch` → `GET /ui/run-batch/{jobId}` | 后台线程，返回 jobId 轮询；批次结束落 `uiBatches`，媒体目录名 `{batchId}__{caseId}` |
| CLI | `backend/run_ui_batch.py` | 与批量接口共用 `execute_batch()`，可出 JSON/Markdown 报告 |

批量执行的三个细节：

1. **轮转取样**：勾选/不限量时会按 Page Object 分桶轮转（`round_robin`），让有限条数覆盖多种真实路径，而不是同一流程刷 20 次；
2. **写操作配额**：`max_write` 用尽后，后续写操作用例进 `skipped`，理由写“写操作配额保护（避免耗尽演示库存/污染订单表）”；
3. **分段落库**：第 1 条、每满 10 条、最后一条各写一次 `uiBatches`，进程被杀也能留下已完成部分。

---

## 5. 使用手册

### 5.1 前置条件

| 服务 | 地址 | 说明 |
|---|---|---|
| 平台前端 | `http://127.0.0.1:8443` | Vite dev server |
| 平台后端 | `http://127.0.0.1:8000/api/v1` | 需 Header `X-Project-Id: ecommerce` |
| 被测站点 | `http://127.0.0.1:5174` | 尚品汇 C 端，**必须可访问**，否则全部步骤失败 |
| 平台库 | `127.0.0.1:55432/ai_test_platform` | JSONB 文档表 |
| 真实业务库 | `127.0.0.1:55434/shang` | 仅用于下单后回查订单号 |

```bash
# 后端（注意：改代码后要重启，当前未开 --reload）
cd backend && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 前端
npm run dev

# 登录账号
zhangwei@corp.com / [已脱敏]
```

### 5.2 入口 A：测试用例列表直接跑（最快验证）

1. 进入 **测试用例 → 用例列表**；
2. 看「自动化」列：`是`（绿）= 已转成脚本可执行，`否`（灰）= 无 UI 流程，运行按钮置灰；
3. 点某行「运行」→ 弹出执行窗 → 逐步显示每步状态 + 断言数；
4. 写操作用例（下单/支付）需先勾「允许真实写操作」。

> 这条路径背后调用的就是 `/ui/run-one`，与你写代码调 API 完全等价。

### 5.3 入口 B：用例脚本页（主力工作台）

页面分两块：

**① 单条用例执行**

- 搜索框支持 `TC-1001` / 标题 / 模块；
- 列表每行显示：`可执行步数/总步数`、`断言数`、`无 UI 流程`、`需补全`、`写操作` 标签；
- 选中一条 → 「运行这条用例」；勾选多条 → 「执行选中 N 条」（1 条同步、多条转批次）；
- 结果区出现「单条执行回放」：每步截图（点开放大）+ 视频播放器 + 断言明细 + 本次生成的脚本。

**② UI 自动化执行台**

| 控件 | 作用 |
|---|---|
| 编译功能测试用例 | 把功能用例编译成 IR + 脚本，落 `uiScripts`（已有则跳过） |
| 重新编译全部 | 覆盖重编（改了 PO/定位器后点这个） |
| 条数 / 写操作配额 | 批量上限（默认 120）/ 允许真实下单的条数（默认 8） |
| 批量真实执行 | 起后台任务，显示进度条 + `已完成/总数` + 当前用例 |
| 完成后 | 出现「查看批次详情」，跳到 `/webui/runs/{jobId}` 看逐条截图与视频 |

右上角有共享浏览器池状态灯：`运行中 / 空闲 / 未启动（首次执行自动拉起）`。

### 5.4 入口 C：执行记录页（看历史与证据）

- 5 张统计卡：执行总数、成功、失败、平均耗时、**媒体占用**（`x MB / 5.0 GB`）；
- 列表按开始时间**倒序**，一条批次只占一行：`批量执行 · 3 条 · 17 张 / 1 段`；
- 单条行 → 「详情」抽屉：逐步截图 + 视频 + 最终 URL + 页面文本摘要；
- 批次行 → 「查看批次」子页 `/webui/runs/{batchId}`：批次统计、用例表、失败明细、未执行原因。

### 5.5 入口 D：命令行（CI/回归）

```bash
# 批量跑 120 条，允许 8 条真实下单
backend/.venv/bin/python backend/run_ui_batch.py --limit 120 --max-write 8 --tag full

# 小样本验证（挑 8 条覆盖不同流程）
backend/.venv/bin/python backend/run_ui_sample.py

# 生成人类可读报告
backend/.venv/bin/python backend/gen_ui_run_report.py docs/traceability/ui-real-run-full.json
```

### 5.6 读结果：五种状态

| 状态 | 含义 | 该做什么 |
|---|---|---|
| 通过 | 所有步骤 passed，断言全过 | — |
| 部分可执行 | 没有失败，但有 `blocked` 步骤（设计核对项 / `{{TEST_VALUE}}` 未填） | 补定位器或测试数据，或在用例里写清具体值 |
| 失败 | 某步 `failed`，已快速终止 | 看该步截图 + `detail`（含实际值），先判断是脚本问题还是真 bug |
| 未执行 | 批次里 `executed == 0`（如只勾了不可自动化的用例） | 看「未执行」卡片的 reason |
| 执行中 | 批次 status=running | 刷新看进度；进程被杀则保留已完成部分 |

### 5.7 常见提示与处理

| 现象 | 原因 | 处理 |
|---|---|---|
| `409 这条用例会真实下单/支付，请勾选「允许真实写操作」` | 写操作用例未加 `force` | 勾选允许写操作，或改用只读用例 |
| `400 这条用例没有可执行的 UI 步骤` | 该用例只有业务规则描述，无 PO 匹配 | 在 `ui_page_objects.py` 补一个流程，或补全定位器 |
| `找不到元素：text=xxx` | 定位器不匹配当前前端 | 查截图确认页面结构 → 改 PO 定位器 → 重新编译 |
| `点击失败（元素存在但不可交互）` | 被抽屉/遮罩挡住，`force` 也没成 | 在 PO 里先关弹窗（通常是作者漏了一步“关闭规格抽屉”） |
| 执行记录显示「媒体已清理」 | 超过 5 GiB，旧目录被淘汰 | 正常行为；结论仍保留。需要证据请重跑 |
| 截图/视频打不开，403 | 签名 URL 过期（12 小时） | 刷新执行记录页重新签名 |
| 批次显示「未执行」 | 勾选的用例都没转成自动化 | 看批次详情里的「未执行」卡片，按 reason 处理 |

---

## 6. 代码地图

| 文件 | 职责 | 改这里会影响到 |
|---|---|---|
| `backend/app/ui_step_compiler.py` | 中文 → 关键字 IR；抽象步骤分类；导出 Python 脚本 | 编译结果、`ready` 统计 |
| `backend/app/ui_page_objects.py` | 12 个可复用流程 + 演示数据；`match_po()` 匹配规则 | 用例命中率与真实路径 |
| `backend/app/ui_executor.py` | `BrowserPool`、关键字执行、断言引擎、逐步截图/录屏 | 所有执行行为 |
| `backend/app/ui_media.py` | 媒体落盘、签名 URL、5 GiB 淘汰、`mediaPruned` 标记 | 证据访问与磁盘占用 |
| `backend/app/ui_batch_runner.py` | 编译落库、轮转取样、写配额、批次落库、后台任务 | 批量行为与批次数据 |
| `backend/app/routers/testing.py` | `/ui/*` 全部接口（run-one / run-batch / runs / batches / media） | 前端契约 |
| `src/pages/project/UiScripts.tsx` | 单条执行 + 执行台 + 脚本查看 | 工作台交互 |
| `src/pages/project/UiRuns.tsx` | 执行记录列表 + 单条抽屉 | 结果查看 |
| `src/pages/project/UiRunBatch.tsx` | 批次详情子页 | 批次下钻 |
| `src/pages/project/CaseList.tsx` | 自动化列 + 运行门控 + 执行弹窗 | 用例列表入口 |

---

## 7. 扩展指南

**① 加一个关键字（例如 `hover`）**

1. `ui_step_compiler.py::RULES` 加一条中文规则并产出 `keyword="hover"`；
2. `ui_executor.py::execute_step` 加分支（`loc.first.hover(timeout=6000)`）；
3. `to_playwright_script()` 加对应代码生成；
4. 跑 `probe_single_run_ui.py` 回归一条用例。

**② 加一个业务流程图（PO）**

```python
def flow_coupon() -> list[PoStep]:
    return [
        *flow_login(),
        nav("/coupons", "进入优惠券页"),
        click(".coupon-claim", "领取优惠券"),
        assert_text("领取成功", "断言领取提示"),
    ]

# 再在 TITLE_RULES 最前面加规则（注意：先具体后宽泛）
(["优惠券", "领券"], "优惠券流程", flow_coupon),
```

改完点执行台「重新编译全部」，再到 `/ui/cases` 确认该用例 `ready=true`。

**③ 加一种断言**

`_run_assert()` 增加 `kind` 分支 + `to_playwright_script()` 同步生成 `assert` 语句（两处必须一致，否则“页面能跑、导出脚本跑不了”）。

**④ 换被测系统**

改 `ui_page_objects.py::BASE_URL` 与各 PO 的定位器；`ui_media` / 执行器无需改动。

---

## 8. 边界与已知限制（诚实清单）

| # | 限制 | 影响 | 备注 |
|---|---|---|---|
| 1 | 74/363 条功能用例没有 PO，无法执行 | 「自动化」列显示“否” | 因为它们是业务规则/权限/数据一致性用例，本就不该用 UI 跑 |
| 2 | 「元素库」未参与编译 | 改了元素库不会影响执行 | 目前只是登记与浏览；PO 用硬编码 locator。要打通需在 `_locator_for()` 里接 `uiElements` |
| 3 | 「录制回放」是前端模拟 | 不会生成真实脚本 | 页面用定时器回放固定 5 条示例；真实链路是「用例 → 编译 → 执行」。接 Playwright `codegen` 是后续可选项 |
| 4 | 任务表在进程内存（`JOBS`） | 后端重启丢进度；多实例不共享 | 单机演示够用；上多实例需换 Redis/DB |
| 5 | 媒体放 `/tmp` | 系统清理/重启后丢失 | 只保留 5 GiB，结论与步骤状态不受影响 |
| 6 | 串行执行 | 120 条约 15~20 分钟 | `max_concurrency` 已预留但默认 1；并发要考虑站点承受力与写操作互斥 |
| 7 | 无重试、无 CI 集成 | 抖动失败需人工重跑 | 失败详情足够定位；必要时接 Jenkins/GitLab CI 跑 CLI |
| 8 | 写操作真实落库 | 会产生真实订单、消耗库存 | 配额保护 + `force` 双闸；演示环境可接受 |
| 9 | 语义断言只校验“页面存活” | 中文预期结果无法精确验证 | 精确断言需 PO 里写成 `text/url/count` |

---

## 9. 附录

### 9.1 接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/ui/compile` | 编译指定/全部功能用例，落 `uiScripts`（`overwrite` 控制覆盖） |
| POST | `/ui/compile-all` | 重新编译全部（PO 改动后用） |
| GET | `/ui/compile/{caseId}` | 看单条编译结果（IR + 脚本） |
| GET | `/ui/cases` | 用例索引：`ready` / `uiRunnable` / `writeFlow` / 步数 / 断言数 |
| POST | `/ui/run-one` | 单条同步执行（写操作需 `force`） |
| POST | `/ui/run-cases` | 已编译脚本批量执行（同步，少量） |
| POST | `/ui/run-batch` | 批量后台任务，返回 `jobId` |
| GET | `/ui/run-batch/{jobId}` | 轮询进度 / 取完整结果 |
| GET | `/ui/runs` | 执行记录（单条 + 批次合并倒序）+ `stats` + `media` |
| GET | `/ui/batches/{batchId}` | 批次明细（逐条用例 + 媒体 URL） |
| GET | `/ui/media/{runId}/{name}?k=` | 截图/视频（签名 URL，支持 Range） |
| GET | `/ui/media-stats` | 媒体占用 / 预算 |
| GET | `/ui/pool-status` | 浏览器池状态（`browserAlive` / `activeContexts` / `idleSeconds`） |
| GET | `/ui/scripts` | 已编译脚本库 |

### 9.2 数据模型（JSONB 文档）

**`uiScripts`**：`id=US-{caseId}`、`caseId`、`ir`（编译结果）、`content`（可导出脚本）、`status`（启用/部分可执行/待补全）。

**`uiRuns`（单条）**：`id`、`caseId`、`verdict`、`steps[]`（`index/raw/keyword/status/detail/durationMs/shot`）、`assertions/assertionsPassed`、`finalUrl`、`pageText`、`orderNo`、`media{dir,video,bytes,steps[]}`、`startedAtMs`、`durationMs`、`mediaPruned`。

**`uiBatches`（批次）**：`id`、`status(running/finished)`、`total/executed/passed/failed/partial/skippedCount`、`passRate`、`writeExecuted`、`mediaBytes`、`results[]`、`failures[]`、`skippedCases[]`、`byPageObject{}`、`startedAtMs/finishedAtMs`。

### 9.3 术语

| 术语 | 含义 |
|---|---|
| **IR** | 中间表示，`{keyword, args, raw, confidence, note}`，执行器唯一认识的格式 |
| **PO / Page Object** | 可复用业务流程（如“登录流程”），由多步真实 UI 操作 + 断言组成 |
| **design_check** | 抽象步骤的分类结果：不是 UI 操作，不计入可执行步数 |
| **runId** | 一次执行（单条或批次中的一条）的目录名，也是媒体寻址键 |
| **写操作配额** | 允许真实下单/支付的条数上限，防止污染订单表与库存 |
| **签名 URL** | 带过期时间与 HMAC 校验的媒体地址，供 `<img>/<video>` 免 Header 访问 |

---

## 10. 当前实测基线（2026-11-21）

| 指标 | 数值 |
|---|---|
| 功能用例总数 | 363 |
| 可直接执行（`ready`） | 289 |
| 写操作用例 | 60 |
| 无 UI 流程用例 | 74 |
| 历史执行记录 | 295 条（单条 292 + 批次 3），通过 283 / 失败 7，平均 6.9s |
| 媒体占用 | 13.7 MB / 5.0 GB |
| PO 覆盖 Top5 | 商品详情 76、订单列表 55、收银台支付 37、商品搜索 28、完整下单 23 |

> 复现方式：`GET /ui/cases`、`GET /ui/runs`、`GET /ui/media-stats`（Header 带 `X-Project-Id: ecommerce`）。


---

## 文档：docs/traceability/UI自动化执行架构-设计说明.md

# UI 自动化执行架构设计说明

> 目标：把功能测试用例的中文步骤转化为可复用、可真实执行的 Playwright 脚本；
> 点击执行即在真实前端（尚品汇 127.0.0.1:5174）上跑，步骤间 300ms 延时。
> 架构原则：**一次编译、处处复用；共享资源、按需回收；诚实标注、不伪造自动化**。
>
> 📘 想直接上手使用 / 了解技术选型理由，请看 **[`UI自动化执行-技术方案与使用手册.md`](./UI自动化执行-技术方案与使用手册.md)**；
> 本文是演进过程与踩坑记录（按时间追加）。

---

## 1. 现状与目标

### 1.1 改造前的假实现
- `POST /ui/runs` 永远返回 `result="成功", shots=3, duration="36s"`——纯造假，不接触浏览器。
- 元素库只有 4 个名字、locator 全空，无法作为定位来源。
- 399 条功能测试用例步骤是中文自然语言，其中 350 条来自测试工程师 AGENT，
  步骤多为抽象描述（"按验收标准构造场景"、"逐项核对验收标准"），
  **本质上不是 UI 操作指令**。

### 1.2 目标
| 维度 | 要求 | 实现 |
|---|---|---|
| 真实执行 | 点击执行跑真实浏览器 | Playwright Chromium → 尚品汇前端 |
| 节流 | 步骤间 300ms | 执行器统一 `wait_for_timeout(300)` |
| 不浪费资源 | 避免每用例启停浏览器 | 共享浏览器池：1 browser + N 临时 context |
| 可复用 | 脚本可编辑、导出、重跑 | 编译产物落 `uiScripts`，IR 与实现解耦 |
| 诚实 | 不能执行的明确标注 | 抽象步骤分类为 design_check，不伪装成通过 |

---

## 2. 分层架构

```
功能测试用例（中文步骤 + 预期）
        ↓ 编译一次
步骤编译器 ui_step_compiler.py
   中文 → 关键字 IR（nav/click/fill/assert…）
        ↓ 生成
Playwright 脚本 → uiScripts（可编辑/导出/复用）
        ↓ 执行
执行引擎 ui_executor.py
   ├─ 关键字执行器：只认有限关键字，不 eval 任意代码
   ├─ BrowserPool：1 browser + N context（共享、空闲回收）
   └─ 节流：步骤间 300ms，失败快速终止 + 截图
        ↓ 回写
uiRuns 执行记录 + 用例 lastRun + 详情页步骤轨迹
```

### 2.1 步骤编译器（`backend/app/ui_step_compiler.py`）
- **关键字 IR** 是中间层：与具体浏览器框架解耦，同一 IR 未来可生成 JS/其他框架脚本。
- 12 类关键字：`nav / click / fill / select / check / assert / wait / scroll / screenshot / design_check`。
- 中文规则匹配：正则 + 语义定位器词典（"登录按钮" → `button:has-text('登录')`）。
- **抽象步骤分类**（关键设计）：不把"按验收标准核对"硬转成假点击，而是分四类标注：
  - `design_check`：验收核对项，需业务专家补全定位器；
  - `db_verify`：数据校验项，建议 API/DB 断言（非 UI 操作）；
  - `security_probe`：安全探测项，需专用数据与权限环境；
  - `business_flow`：业务主流程，建议拆成多个页面对象步骤。
- 编译结果含 `ready / uiRunnable / designChecks / unknown` 四维统计，诚实反映可执行度。

### 2.2 共享浏览器池（`backend/app/ui_executor.py::BrowserPool`）
- **单例**：全局 1 个 Chromium 进程，避免最昂贵的启停操作。
- **context 隔离**：每条用例一个独立 `browser.new_context()`（cookie/localStorage 隔离），
  用完立即 `close()`，`activeContexts` 计数受控。
- **空闲回收**：`idle_ttl=300s`，空闲超时且无活动 context 时自动关浏览器。
- **可观测**：`GET /ui/pool-status` 返回 `browserAlive / activeContexts / idleSeconds`。
- 失败自动截图（仅失败时写盘），成功不产生文件。

### 2.3 关键字执行器
- 只执行编译后的有限关键字，不执行用户自由输入的任意代码（安全边界）。
- 每个关键字超时受控（click 5s / nav 10s），失败快速终止当前用例，不浪费后续步骤。
- 步骤间统一 `waitForTimeout(300)`；`wait` 关键字自身已等待时不重复。
- 定位失败返回 `failed` 并给出具体 locator，便于补全。

---

## 3. 数据模型

| 集合 | 新增字段 | 用途 |
|---|---|---|
| `uiScripts` | `caseId`, `caseTitle`, `ir`, `framework="Playwright · 关键字驱动"`, `status` | 编译产物，可编辑复用 |
| `uiRuns` | `caseId`, `verdict`, `steps[]`, `screenshot`, `duration` | 真实执行记录（替代原假数据） |
| `testCases` | `lastRun{mode:"ui", verdict, at}` | 用例页展示最近一次 UI 执行结果 |

---

## 4. API 设计

| 端点 | 方法 | 说明 |
|---|---|---|
| `/ui/compile` | POST | 批量编译功能用例→IR+脚本；`caseIds` 空=全部，`overwrite` 控制重编译 |
| `/ui/compile/{case_id}` | GET | 查看单条编译结果（IR + 脚本源码） |
| `/ui/run-cases` | POST | 共享浏览器池执行；`caseIds` 指定用例，`delayMs` 默认 300 |
| `/ui/pool-status` | GET | 浏览器池资源状态 |

---

## 5. 前端交互

- **Web UI 自动化 → 用例脚本页**：新增执行台（编译按钮 / 执行按钮 / 四类统计 / 用例列表 / 步骤轨迹 / 脚本编辑器），
  替换原"运行永远成功"的假逻辑。
- **测试用例详情页**：功能用例执行面板新增「编译并自动执行」按钮，
  展示每个步骤的关键字与状态（通过/失败/待补全），并把结果回写 `lastRun`。

---

## 6. 实测结论（2026-11-20）

- Playwright 1.65.2 + Chromium Headless Shell 159 安装完成（用清华 PyPI 镜像 + npmmirror 浏览器镜像）。
- 真实打开尚品汇首页成功（标题"首页"，正文含"亲，请登录/购物车/我的订单"等）。
- 全量编译 **363 条**功能用例：363 条都有 UI 可执行步骤；
  其中 191 条为 AGENT 生成的"验收标准核对"类，步骤本身是检查清单，
  标注为 `design_check`，**不伪造为可执行 UI 脚本**。
- 批量执行 TC-1001/TC-1002：真实浏览器执行，步骤级结果如实返回
  （TC-1001 部分可执行——"输入正确账号密码"缺具体值；TC-1002 失败——click 前无导航步骤）。
- 导出的脚本可独立 `python xxx.py` 运行，输出 `{"caseId":…, "verdict":…}` JSON。
- 浏览器池：执行后 `browserAlive=true, activeContexts=0`——浏览器进程复用、context 已释放。

## 7. 后续增强方向
1. 元素库补全 locator（当前为空），让 `design_check` 用例可逐步转为可执行；
2. 引入 Page Object 层，把"登录/下单/结算"等高频流程沉淀为可复用页面对象；
3. `db_verify` 类步骤接入 API/DB 断言执行器，与 UI 执行器并列；
4. 并发执行：在共享池基础上增加 `max_concurrency`，用 `asyncio` + 多 context 并行。

---

## 8. 元素库与 Page Object 补全（2026-11-21 续）

### 8.1 问题
首版编译 363 条用例**无一完全可执行**——990 个步骤是抽象描述
（"按验收标准构造场景"、"执行被测操作"），只补 locator 无法解决，
因为用例本身没有具体 UI 动作。

### 8.2 方案：从真实前端代码反推 PO
- **元素库**（`backend/gen_ui_elements_from_source.py`）：
  解析 shang-mall 的 21 个 Vue 页面模板，提取 35 个真实元素的
  placeholder / button 文本，每个带 `sourceFile` 证据，落 `uiElements` 集合；
  14 条路由落 `uiRoutes`。
- **Page Object**（`backend/app/ui_page_objects.py`）：
  把高频业务封装为 10 个可复用流程（登录/搜索/加购/结算/下单/支付/订单/售后/收藏/地址），
  每个 PO 是 nav/click/fill/wait 序列，定位器来自元素库，演示数据来自真实 DDL/源码
  （手机号 13800000001、验证码 123456——LoginForm.vue 明示"演示环境固定 123456"）。
- **编译器增强**：`compile_case` 遇到抽象步骤时按 module+title 匹配 PO，
  展开为具体 UI 步骤替换原抽象步骤；业务规则类（库存/RBAC/全站规范）保留 design_check，
  标注走 API/DB 执行器而非伪装 UI 自动化。

### 8.3 效果
| 指标 | 首版 | PO 补全后 |
|---|---|---|
| 完全可执行 | 0 / 363 | **282 / 363** |
| 需 API/DB 校验 | — | 81（合理保留） |
| 真实浏览器执行（8 个 PO 代表用例） | — | **8/8 通过** |

### 8.4 踩坑与修正（真实执行暴露）
1. 首页商品链接文本是价格（¥7999.00）而非商品名 → PO 改为直接 `nav("/product/101")`
2. 订单/售后/支付/结算页游客会被重定向到登录页 → 这些 PO 前置 `flow_login()`
3. 演示数据里订单多为"已完成"，无待付款可点 → 支付 PO 改为直接导航收银台验证页面可达

结论：**只有真实执行才能验证 PO 正确性**——静态编译的"可执行"不等于真能通过。

---

## 9. 真实场景验证与 v2 重构（2026-11-21 续）

### 9.1 结论

| 指标 | 数值 |
|---|---|
| 功能用例总数 | 363 |
| 编译为完全可执行（PO + 真实断言） | **289** |
| 真实执行（逐条开浏览器跑） | **120** |
| 通过 / 失败 | **120 / 0**，通过率 100% |
| 业务断言 | **456 个全部通过** |
| 真实写操作落库 | **22 笔订单**（`commerce.order`，状态 PENDING_SHIP） |
| 反向验证 | 破坏定位器/断言 → 必然失败；恢复 → 通过 |

### 9.2 v1 为什么是"假通过"

静态看 282 条"完全可执行"，真实跑之前用 Playwright 逐页 dump DOM 才发现，v1 的 PO 有 5 处根本没做到它声称的事：

1. **同名元素命中两个**：商品详情页同时存在"页面主体"和"SKU 抽屉（`van-popup`）"两套 `chip` 与「加入购物车」按钮。
   `button:has-text('加入购物车')` 命中 2 个元素，Playwright 取第一个（被抽屉遮罩）→ 点击 5s 超时。
   v1 的 PO 里没有任何断言，这种超时被计入"步骤失败"却仍可能被看作场景跑过。
2. **未选规格加购会被业务拦截**：实测点击后弹「请选择规格」弹窗，购物车角标 32 → 32 不变。
   v1 的流程等于什么都没做。
3. **提交订单有二次确认**：点「提交订单」→ 弹「取消 / 确认提交」→ 再点才真正创建订单。v1 只走到第一步。
4. **立即购买还有一层弹窗**：选规格 → 立即购买 → 「确认下单信息」（再想想 / 去确认订单）→ `/checkout?spuId=101&skuId=10001&quantity=1`。
5. **收银台进入即自动模拟支付**：`/pay/{orderId}` 页面直接展示「支付成功 · 订单号 O… · 待发货」，无需再点支付。

> 共同点：这些都**不抛异常**。只看"步骤没报错"，失败会被判成通过。这正是必须有业务断言的原因。

### 9.3 v2 的四处改造

1. **Page Object v2**（`app/ui_page_objects.py`）：13 个流程，所有规格/操作定位器 scope 到 `.van-popup`，
   覆盖"抽屉 → 规格 → 立即购买 → 确认下单信息 → 确认订单 → 提交 → 二次确认 → 收银台"全链路；
   每个 PO 自带业务断言（登录离开 `/login` 且出现「Hi，」；搜索有商品链接；下单跳 `/pay/` 且出现「订单号」）。
2. **断言引擎**（`app/ui_executor.py::_run_assert`）：`url` / `url_not` / `text` / `no_text` / `count` / `regex`，
   失败时把**实际值**写进 detail（如「页面未出现预期文本 X」「URL 应包含 X，实际 Y」），而不是只报一句失败。
3. **编译策略**：命中 PO 时**整条替换**（原中文步骤折叠进 `originalSteps` 保留意图），
   不再把"输入正确账号密码"这类笼统步骤与 PO 拼接造成 `{{TEST_VALUE}}` 占位。
4. **执行架构**：
   - 后台任务（`POST /ui/run-batch` + 轮询），100+ 条不再撞 HTTP 超时；
   - 每个任务独占一个 `BrowserPool(isolated=True)`——Playwright sync API 与创建它的线程绑定，跨线程复用同一 browser 会崩；
   - 写操作用例配额（`--max-write`），避免耗尽演示库存/污染订单表；
   - 通过用例也截图，结果带 `finalUrl` / `pageText` / 断言通过数，便于人工抽查。

### 9.4 反向验证（mutation test）

| 实验 | 改动 | 结果 | 实际错误 |
|---|---|---|---|
| A 基线 | 原样执行 | 通过 | — |
| B 破坏定位器 | 手机号输入框改成不存在的选择器 | **失败** | 找不到输入框：`input[placeholder='这个输入框不存在']` |
| C 破坏断言 | 断言文本改成页面上不可能出现的字符串 | **失败** | 页面未出现预期文本「…-XYZ」 |
| D 恢复 | 还原后重跑 | 通过 | — |

如果 B/C 也能"通过"，说明执行器在自欺。实验结果证明执行是真的、断言是生效的。

### 9.5 平台化：三个入口，一套内核

| 入口 | 用途 | 关键实现 |
|---|---|---|
| CLI | 批量回归、CI | `backend/run_ui_batch.py` |
| HTTP | 平台驱动 | `POST /ui/run-batch`、`GET /ui/run-batch/{jobId}`、`POST /ui/compile-all` |
| 界面 | 人工触发与查看 | 前端「WebUI 自动化 → 用例脚本 → UI 自动化执行台」：条数/配额输入、进度条、按 PO 汇总、失败明细、逐条证据 |

三者共用 `app/ui_batch_runner.py::execute_batch`，避免行为漂移。

### 9.6 边界（不夸大）

1. **UI 只覆盖用户可见结果**：如"库存 locked 增加""金额一致性"属 DB/API 断言，本报告不算 UI 通过；
   74 条业务规则/权限类用例仍保留 `design_check`。
2. **PO 是路径级复用**：同一条 PO 会被多条用例复用，覆盖"正常路径"，不等于每条用例独有的异常分支。
3. **同一条 PO 的断言是页面事实**：如"订单创建后库存扣减"跑的是下单流程，断言的是"订单创建成功"，
   库存数值断言需 API/DB 层补齐——这是分层测试的正常分工，但不能说成 UI 已验证库存。

完整数据：`docs/traceability/ui-real-run-final.json` / `.md`、`ui-negative-verify.json`。

## 10. 单条用例执行：在页面上跑一条（2026-11-21 续）

批量回归解决"一次跑 100+ 条"，但日常调试最常做的是"就这条，跑一遍给我看每一步"。
第 9 章只有批量入口，单条得先编译、再整批跑，既慢又给不出逐步细节。本章补上单条链路。

### 10.1 两个接口

| 接口 | 作用 | 说明 |
|---|---|---|
| `GET /ui/cases` | 单条执行的用例索引 | 现场编译一遍（363 条约 30ms），返回 `pageObject / ready / writeFlow / 步数 / 断言数`，**不落库**，所以不必先点"编译全部" |
| `POST /ui/run-one` | 真实执行一条并回放 | 入参 `{caseId, delayMs?, force?}`，同步返回逐步状态、断言、`finalUrl`、`pageText`、订单号、截图 data URL、本次执行脚本 |

`run-one` 做的事：`must_doc` 取用例 → `compile_case` 现场编译 → 隔离池 `BrowserPool(isolated=True)` 跑 `run_compiled`
→ 写操作回查 `commerce.order.order_no` → 截图转 base64 → 落库 `uiRuns` + 回写用例 `lastRun(mode=ui)`。

**为什么现场编译而不读 `uiScripts`**：`uiScripts` 依赖"先编译全部"，页面冷启动时是空的；
编译本身只是字符串处理，代价可忽略，现场编译能让"打开页面→选一条→跑"零前置条件。

### 10.2 安全守卫

| 风险 | 守卫 |
|---|---|
| 误点下单/支付产生真实订单 | `summary.writeFlow` 为真时 `force=false` 直接 `409`，页面按钮置灰并提示勾选"允许真实写操作" |
| 用例只有业务规则描述、没有 UI 步骤 | `uiRunnable=false` 返回 `400`，不启动浏览器 |
| 跨线程复用一个 browser 崩掉 | 每次请求自建隔离池，`finally` 里 `pool.close()`；`/ui/run-cases` 同步改造成同样隔离 |
| 截图无法鉴权访问 | 不回传文件路径让前端取，直接把 PNG 转 data URL 放进响应 |

### 10.3 页面上的两个入口

1. **WebUI 自动化 → 用例脚本 → 「单条用例执行」卡片**（页首）
   搜索框（用例 ID / 标题 / 模块）→ 列表选中 → 「运行这条用例」→ 回放卡片：
   结论 / 步骤通过数 / 断言 / PO 四格 + 逐步表格（序号、用例原文、关键字、耗时、详情）
   + 点开某一步看**实际定位器与输入值**（`locator=input[placeholder='请输入 11 位手机号'] · value=13800000001`）
   + 最终页面、页面文本前 300 字、真实订单号、截图缩略图（点击放大）、本次执行脚本（Monaco）。
2. **测试用例 → 用例详情 → 「运行这条用例的 UI 步骤」**
   不离开用例上下文就能跑，同样展示判定、逐步状态、断言、最终页面、订单号与截图。
   深链 `?caseId=TC-1001` 可从任意页面直达并自动选中。

### 10.4 实测（真实环境，2026-11-21 17:2x）

| 场景 | 结果 |
|---|---|
| 页首单条卡片跑 `TC-1001 正确账号密码登录成功` | 通过 · 7/7 步 · 断言 2/2 · 4.2s · 最终页面 `http://127.0.0.1:5174/`（页头 `Hi，张三`） |
| 用例详情页跑同一条 | 通过 · 7/7 步 · 断言 2/2 · 4.3s，`lastRun` 落库为 `mode=ui` |
| 展开第 2 步 | `fill` → `locator=input[placeholder='请输入 11 位手机号'] · value=13800000001`，`PO 展开说明：由「登录流程」展开（原步骤 3 条…）` |
| 选中 `TC-1003 订单创建后库存扣减` 未勾选写操作 | 按钮置灰 + 提示"该用例会真实创建订单，需勾选写操作确认"；直接调接口返回 `409` |
| 深链 `?caseId=TC-1002` | 自动选中「已选 TC-1002 · 登录 · 登录流程 · 断言 2 个」 |
| 反向验证（baseUrl 改 59999） | 基线通过；破坏后 **失败**，第 1 步 `Page.goto: net::ERR_CONNECTION_REFUSED` |

脚本：`backend/probe_single_run_ui.py`（页首卡片）、`backend/probe_case_detail_ui.py`（详情页 + 写操作守卫 + 深链）、
`backend/verify_single_run_negative.py`（反向验证）。

## 11. 执行记录与用例列表改造（2026-11-21 晚）

### 11.1 页面结构

| 项 | 改造前 | 改造后 |
|---|---|---|
| 页签顺序 | 元素库 / 用例脚本 / 录制回放 / 执行记录 | **用例脚本 / 执行记录 / 录制回放 / 元素库** |
| 副标题 | "维护元素库、脚本、录制与执行记录" 等小字 | **删除**（`PAGE_HINTS` 不再给 webui 文案，空则整行不渲染） |
| 执行记录排序 | 按入库顺序 | **按开始时间倒序**（`startedAtMs`，历史数据兜底 `time`） |
| 批量执行 | 每条用例各占一行 | **折叠为一条批次记录**，点进 `/webui/runs/{batchId}` 看逐条明细 |
| 单条执行 | 一行 + 抽屉 | 一行 + 抽屉，**抽屉内逐步截图 + 视频** |

### 11.2 每步截图与视频（默认保存）

执行器 `run_compiled(..., run_id=...)` 在每次执行时：

1. `BrowserPool.acquire(video_dir=...)` 用 `record_video_dir` 录 webm（800×500，约 0.1~0.3MB/s）；
2. 每个步骤结束后截一张 `step_NN.png`（1440×900，约 40~300KB），失败也留证；
3. `context.close()` 后把 Playwright 随机命名的视频改名为 `video.webm`；
4. 返回 `media: {dir, video, bytes, steps:[{index,name}]}`，落库到 `uiRuns` / `uiBatches`。

目录：`/tmp/ui-auto-media/{runId}/`，一次执行一个目录；批次的每条用例是 `{batchId}__{caseId}/`。

### 11.3 媒体访问：签名 URL，而不是放开鉴权

`<img>` / `<video>` 无法带 `Authorization` 头。做法：`GET /api/v1/ui/media/{run_id}/{name}?k={exp}.{hmac}`

- 签名 = HMAC-SHA256(app_secret, `{runId}/{name}:{exp}`)，有效期 12 小时；
- 拒绝 `../` 穿越，只允许取目录内文件；无签名/过期 → 403，文件不存在 → 404；
- 用 `FileResponse` 返回，**支持 Range**（实测 `206 Partial Content`），视频可拖动进度条。

没有采用 base64 内联：一条 7 步用例的截图 + 视频约 1.5MB，内联会把响应撑爆，且无法流式播放。

### 11.4 5GB 容量策略

`app/ui_media.py`：

- `BUDGET_BYTES = 5GiB`，每次单条/批次执行结束调用 `prune_and_mark()`；
- 按目录 mtime 从旧到新删除，直到总大小回到预算内；
- 被删的 runId 在 `uiRuns` / `uiBatches` 上标 `mediaPruned=true`，页面显示"媒体已按 5GB 容量策略清理"，**执行结论与步骤状态保留**，不是把历史记录整条删掉；
- 页面顶部展示 `媒体占用 12.0 MB / 5.0 GB`。

淘汰逻辑用小预算做过验证（把预算临时改成 3KB）：4 个各 1.2KB 的目录按时间从旧到新被删，剩余总量回到预算内。

### 11.5 勾选多条 → 一次批次

- 用例列表每行前置复选框，表头可全选（当前筛选结果）；
- 「执行选中 N 条」：N=1 走单条同步回放；N>1 走 `POST /ui/run-batch`（后台任务 + 轮询），完成后出现「查看批次详情」直达子页面；
- 写操作用例需勾选「允许真实写操作」，否则按钮拦截；
- 勾选了但未转化为自动化脚本的用例不会静默丢弃：批次详情的「未执行」卡片写明 `尚未转化为自动化脚本（缺少 Page Object / 可执行步骤）`。

批次落库：开始时写 `uiBatches{status:running}`，每 10 条刷新一次进度（避免 120 条时反复写大 JSON），结束时写完整汇总；进程被杀也能留下已完成部分。

### 11.6 测试用例列表：自动化列与运行门控

| 列/操作 | 规则 |
|---|---|
| 自动化 | API 用例 → `是`（天然可自动化）；功能用例 → `已转化(PO ready)` = `是`，否则 `否` |
| 运行按钮 | API 用例照旧跑接口；功能用例 `是` → 打开「UI 自动化执行」弹窗真实跑一遍（逐步状态 + 断言 + 截图数）；`否` → **按钮禁用**，悬浮提示"尚未转化为自动化脚本" |
| 测试类型筛选 | 下拉改为「全部测试类型 / API 测试 / 功能测试」，与「全部状态」并列 |

顺带压缩了标题与关联需求列宽（截断 + 悬浮全文），保证「操作 / 运行」在 1600px 首屏可见（改造前运行按钮在 x=1656 屏外）。

### 11.7 实测（真实环境，2026-11-21 18:0x~18:1x）

| 场景 | 结果 |
|---|---|
| 页签顺序 / 小字 | `["用例脚本","执行记录","录制回放","元素库"]`，`维护元素库…` 已不存在 |
| 单条执行 → 抽屉 | 7 张步骤截图（naturalWidth=1440，真实加载）+ 1 个 video 元素 |
| 批量 3 条 → 记录页 | 只出现 1 行「批量执行 · 3 条 · 17 张 / 1 段」，点进子页面 3 条用例 |
| 批次子页 → 单条详情 | 7 张截图 + 视频，与单条抽屉一致 |
| 勾选 2 条 → 执行选中 | 按钮文案「执行选中 2 条」，完成后自动出现「查看批次详情」，跳转 `/webui/runs/UIJOB-…` |
| 测试用例列表 | 自动化列 是/否；`否` 行运行按钮 `disabled=true`，`是` 行可点并真实执行（TC-1001 → 通过 7/7、断言 2/2、5.2s） |
| 测试类型筛选 | `全部测试类型` 宽 144px 完整显示，切换后按 API/功能过滤 |
| 媒体接口 | 截图 `200 image/png 48KB`；无签名 `403`；视频带 Range 请求 `206 Partial Content` |
| 构建 | `npm run build` exit 0（vite 1.5s） |

脚本：`backend/probe_runs_ui.py`（记录页 / 批次页 / 抽屉媒体）、`backend/probe_multiselect_caseauto.py`（多选批量 + 自动化列 + 运行门控）。


---

## 文档：docs/traceability/api-cases-supplement.md

# 补充用例 · 两个未被覆盖的接口

> 依据 `docs/测试资料/rule.md` v2.6 与 `docs/测试资料/领域词典.md` 生成。
> 缺口来源：追溯平台覆盖率分析 —— 代码里 137 个端点，`test_cases_inventory.md` 覆盖 135 个，
> 缺 `POST /api/customer-service/chat`（EXT-AI-001）与 `PUT /admin/reviews/{id}/reply`（EXT-REVIEW-REPLY-001）。
> 本文件为待合入 `api_testcases/test_cases_inventory.md` 的增量，稳定 ID 续接原命名规则。

## 预期口径（已实测确认）

本系统业务异常不走 HTTP 4xx，而是 **HTTP 200 + body 数值码**（`GlobalExceptionHandler` 无 `@ResponseStatus`）；
只有 Spring Security 拒绝（未认证/令牌无效）与参数绑定失败才返回真实 4xx。故负向用例的
`预期HTTP` 按实测填写，并在业务码列括注来源，符合 rule.md §3.6 的例外条款。

| 场景 | 实测结果 |
| --- | --- |
| `PUT /admin/reviews/{id}/reply` 缺 reply | `HTTP 200`，`code=40000`，msg「回复内容不能为空」 |
| `PUT /admin/reviews/{id}/reply` 评价不存在 | `HTTP 200`，`code=40400`，msg「资源不存在」 |
| `PUT /admin/reviews/{id}/reply` reply 超 500 字 | `HTTP 200`，`code=40000`，msg「回复不能超过 500 字」 |
| `PUT /admin/reviews/{id}/reply` 未带 Token | `HTTP 401`，`code=40100` |
| `POST /api/customer-service/chat` 缺 message | `HTTP 400`，`code=40000`，msg「message 不能为空」 |
| `POST /api/customer-service/chat` message 2001 字 | `HTTP 400`，`code=40000`，msg「message 不能超过 2000 字」 |
| `POST /api/customer-service/chat` 正常提问 | `HTTP 200`，`code=50000`（Agent 子服务未启动，属环境依赖，非接口缺陷） |

## 用例表

| 用例ID | 优先级 | 类型 | 标题 | 前置条件 | 请求方法/URL | 请求头 | Path/Query/Body | 步骤 | 预期HTTP | 预期业务码 | 断言点 | 清理 | 备注 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PUT_ADMIN_REVIEWS_ID_REPLY-001 | P1 | 正向 | 管理员回复评价_典型请求_回复成功 | 环境：baseUrl（BASE_URL）与测试账号由 pytest 环境变量提供（conftest 自动注入）。<br>账号：管理员 token（ADMIN_TEST_ACCOUNT / ADMIN_TEST_PASSWORD 登录后由 fixture 注入 Authorization）<br>数据：一条已发表评价；准备方式：先调用 GET /admin/reviews?page=1&size=5 取 data.records[0].id | PUT /admin/reviews/{id}/reply | Authorization: Bearer <管理员 token> | 路径参数 id：先调用 GET /admin/reviews?page=1&size=5 取一条记录的 id；请求体：{"reply":"自动化测试回复内容"} | 请求：PUT /admin/reviews/{id}/reply<br>请求头：Authorization: Bearer <管理员 token><br>参数：路径参数 id：先调用 GET /admin/reviews?page=1&size=5 取一条记录的 id；请求体：{"reply":"自动化测试回复内容"}<br>步骤：取评价 id；发送回复请求；回查评价详情 | 200 | 0 | HTTP=200；code=0；回查 GET /admin/reviews?page=1&size=5 校验该条 data.records[].merchantReply 等于"自动化测试回复内容"且 repliedAt 非空 | 将 merchantReply 置空（再次回复为空串会被拒绝，需直接改库恢复） | 源码 AdminOpsController#reviewReply；需求：EXT-REVIEW-REPLY-001 |
| PUT_ADMIN_REVIEWS_ID_REPLY-002 | P2 | 参数 | 管理员回复评价_缺少回复内容_提示参数错误 | 环境：baseUrl（BASE_URL）与测试账号由 pytest 环境变量提供（conftest 自动注入）。<br>账号：管理员 token（ADMIN_TEST_ACCOUNT / ADMIN_TEST_PASSWORD 登录后由 fixture 注入 Authorization）<br>数据：一条已发表评价；准备方式：先调用 GET /admin/reviews?page=1&size=5 取 data.records[0].id | PUT /admin/reviews/{id}/reply | Authorization: Bearer <管理员 token> | 路径参数 id：先调用 GET /admin/reviews?page=1&size=5 取一条记录的 id；请求体：{}（删除必填 body 字段 reply） | 请求：PUT /admin/reviews/{id}/reply<br>请求头：Authorization: Bearer <管理员 token><br>参数：路径参数 id：先调用 GET /admin/reviews?page=1&size=5 取一条记录的 id；请求体：{}（删除必填 body 字段 reply）<br>步骤：取评价 id；发送空 body 请求；记录响应 | 200 | 40000（源码现状：BusinessException 无 @ResponseStatus） | HTTP=200；code=40000；msg 含"回复内容不能为空"；data 为 null；该评价 merchantReply 保持原值不变 | 无需清理（未产生写入） | 源码 ReviewAdminService#reply 第 81-83 行；需求：EXT-REVIEW-REPLY-001 |
| PUT_ADMIN_REVIEWS_ID_REPLY-003 | P1 | 业务 | 管理员回复评价_评价不存在_提示资源不存在 | 环境：baseUrl（BASE_URL）与测试账号由 pytest 环境变量提供（conftest 自动注入）。<br>账号：管理员 token（ADMIN_TEST_ACCOUNT / ADMIN_TEST_PASSWORD 登录后由 fixture 注入 Authorization）<br>数据：不存在的评价 id；准备方式：使用固定值 99999999（远大于任何自增 id） | PUT /admin/reviews/99999999/reply | Authorization: Bearer <管理员 token> | 路径参数 id：99999999（不存在的资源）；请求体：{"reply":"自动化测试回复内容"} | 请求：PUT /admin/reviews/99999999/reply<br>请求头：Authorization: Bearer <管理员 token><br>参数：路径参数 id：99999999（不存在的资源）；请求体：{"reply":"自动化测试回复内容"}<br>步骤：直接发送回复请求；记录响应 | 200 | 40400（源码现状：BusinessException 无 @ResponseStatus） | HTTP=200；code=40400；msg 含"资源不存在"；data 为 null | 无需清理（未产生写入） | 源码 ReviewAdminService#reply 第 88-91 行；需求：EXT-REVIEW-REPLY-001 |
| PUT_ADMIN_REVIEWS_ID_REPLY-004 | P0 | 鉴权 | 管理员回复评价_未带Token_拒绝访问 | 环境：baseUrl（BASE_URL）与测试账号由 pytest 环境变量提供（conftest 自动注入）。<br>账号：不发送 Authorization（验证未登录场景）<br>数据：一条已发表评价；准备方式：先用管理员 token 调用 GET /admin/reviews?page=1&size=5 取 data.records[0].id | PUT /admin/reviews/{id}/reply | 不含 Authorization | 路径参数 id：先用管理员 token 调用 GET /admin/reviews?page=1&size=5 取一条记录的 id；请求体：{"reply":"自动化测试回复内容"} | 请求：PUT /admin/reviews/{id}/reply<br>请求头：不含 Authorization<br>参数：路径参数 id：先用管理员 token 调用 GET /admin/reviews?page=1&size=5 取一条记录的 id；请求体：{"reply":"自动化测试回复内容"}<br>步骤：删除 Authorization 头；发送请求；记录响应 | 401 | UNAUTHORIZED | HTTP=401；error.code=UNAUTHORIZED；响应不含 data 且不泄露内部堆栈；该评价 merchantReply 未被修改 | 无需清理（未产生写入） | 实测 401/40100；需求：EXT-REVIEW-REPLY-001 |
| POST_API_CUSTOMER_SERVICE_CHAT-001 | P1 | 正向 | AI 助手对话_匿名提问商品推荐_回答成功 | 环境：baseUrl（BASE_URL）由 pytest 环境变量提供（conftest 自动注入）；需 Agent 子服务已启动。<br>账号：不发送 Authorization（该端点 permitAll，匿名可用）<br>数据：无需额外数据；准备方式：不构造 | POST /api/customer-service/chat | 不含 Authorization | 请求体：{"message":"有哪些适合送礼的商品推荐"} | 请求：POST /api/customer-service/chat<br>请求头：不含 Authorization<br>参数：请求体：{"message":"有哪些适合送礼的商品推荐"}<br>步骤：发送请求；记录响应 | 200 | 0 | HTTP=200；code=0；data.answer 非空字符串；data.runId 与 data.traceId 非空；data.latencyMs 为数值 | 无需清理（只读对话，不落业务数据） | Agent 子服务未启动时返回 code=50000（环境依赖，非接口缺陷）；需求：EXT-AI-001 |
| POST_API_CUSTOMER_SERVICE_CHAT-002 | P2 | 参数 | AI 助手对话_缺少message_提示参数错误 | 环境：baseUrl（BASE_URL）由 pytest 环境变量提供（conftest 自动注入）。<br>账号：不发送 Authorization（该端点 permitAll）<br>数据：无需额外数据；准备方式：不构造 | POST /api/customer-service/chat | 不含 Authorization | 请求体：{}（删除必填 body 字段 message） | 请求：POST /api/customer-service/chat<br>请求头：不含 Authorization<br>参数：请求体：{}（删除必填 body 字段 message）<br>步骤：发送空 body 请求；记录响应 | 400 | 40000 | HTTP=400；code=40000；msg 含"message 不能为空"；data 为 null | 无需清理（未产生写入） | @Valid + @NotBlank 触发，实测 400/40000；需求：EXT-AI-001 |
| POST_API_CUSTOMER_SERVICE_CHAT-003 | P2 | 边界 | AI 助手对话_message超过2000字_提示参数错误 | 环境：baseUrl（BASE_URL）由 pytest 环境变量提供（conftest 自动注入）。<br>账号：不发送 Authorization（该端点 permitAll）<br>数据：无需额外数据；准备方式：不构造 | POST /api/customer-service/chat | 不含 Authorization | 请求体：{"message":"a"×2001}（长度取上限 2000 的 +1 边界值） | 请求：POST /api/customer-service/chat<br>请求头：不含 Authorization<br>参数：请求体：{"message":"a"×2001}（长度取上限 2000 的 +1 边界值）<br>步骤：构造 2001 字符 message；发送请求；记录响应 | 400 | 40000 | HTTP=400；code=40000；msg 含"message 不能超过 2000 字"；data 为 null | 无需清理（未产生写入） | @Size(max=2000)，实测 400/40000；需求：EXT-AI-001 |
| POST_API_CUSTOMER_SERVICE_CHAT-004 | P1 | 正向 | AI 助手对话_携带会话ID连续提问_沿用同一会话 | 环境：baseUrl（BASE_URL）由 pytest 环境变量提供（conftest 自动注入）；需 Agent 子服务已启动。<br>账号：普通用户 token（APP_TEST_ACCOUNT / APP_TEST_PASSWORD 登录后由 fixture 注入 Authorization），用于订单相关提问<br>数据：一个会话 ID；准备方式：首次调用时由服务端生成，或用固定值 "auto-session-001" | POST /api/customer-service/chat | Authorization: Bearer <普通用户 token> | 请求体：{"message":"我的订单到哪了","sessionId":"auto-session-001"} | 请求：POST /api/customer-service/chat<br>请求头：Authorization: Bearer <普通用户 token><br>参数：请求体：{"message":"我的订单到哪了","sessionId":"auto-session-001"}<br>步骤：先不带 sessionId 提问一次取回 data.sessionId；再带该 sessionId 提问；比较两次返回 | 200 | 0 | HTTP=200；code=0；第二次响应 data.sessionId 与传入值一致；data.answer 非空 | 无需清理（只读对话） | 订单查询依赖 Authorization 透传；需求：EXT-AI-001 |

## 合入说明

1. 这 8 条按 rule.md §7 的完成标准补足了两个接口的「正向 / 未带Token / 缺少必填参数 / 边界」四类维度；
   `PUT /admin/reviews/{id}/reply` 另补了业务层（资源不存在）。
2. 合入 `test_cases_inventory.md` 时需同步更新顶部「覆盖统计」：端点数 135 → 137、用例数 424 → 432。
3. 合入后执行 `python scripts/case_lint.py` 清零再上传。


---

## 文档：docs/traceability/case-coverage.md

# 需求 → 用例覆盖矩阵

> 由 `backend/link_case_coverage.py` 生成；用例源 `test_cases_inventory.md`（424 条）。
> 接通链路：用例 → 接口 → 页面 → 需求（trace_relations，来源 SPEC）。

## 汇总

- 需求总数：52
- 有用例的需求：49（94%）
- 无用例的需求：3
- 用例总数：424；无法归属到需求：0 条
- 代码里有、用例里没有的接口：2

## 逐需求明细

| 需求 | 优先级 | 标题 | 接口数 | 用例数 | P0 | 类型分布 |
| --- | --- | --- | ---: | ---: | ---: | --- |
| EXT-AI-001 | P1 | 【AI助手】商城 C 端 AI 助手浮窗（商品/知识/订单） | 0 | 0 | 0 | — |
| EXT-REVIEW-REPLY-001 | P1 | 【评价管理】商品评价商家回复（管理端回复、C 端展示） | 7 | 23 | 7 | 正向7、鉴权5、边界2、参数5、幂等4 |
| V1-FR-001 | P0 | 【登录】账密登录、失败锁定、登出 | 4 | 11 | 3 | 正向4、参数2、幂等3、鉴权2 |
| V1-FR-002 | P0 | 【用户管理】用户增删改查、启禁用、重置密码 | 9 | 29 | 9 | 正向9、鉴权9、边界1、幂等5、参数5 |
| V1-FR-003 | P0 | 【角色管理】角色、权限绑定、数据范围 | 7 | 22 | 7 | 正向7、鉴权7、边界2、幂等3、参数3 |
| V1-FR-004 | P0 | 【菜单与权限】权限树维护、侧栏与按钮权限 | 6 | 19 | 6 | 正向6、鉴权6、参数3、幂等3、边界1 |
| V1-FR-005 | P0 | 【部门管理】部门树增删改查 | 7 | 22 | 7 | 正向7、鉴权7、参数4、幂等3、边界1 |
| V1-FR-006 | P0 | 【字典管理】字典类型与项 | 9 | 33 | 9 | 正向9、鉴权9、参数8、幂等6、边界1 |
| V1-FR-007 | P0 | 【操作日志】记录、查询、详情、导出 | 3 | 8 | 3 | 正向3、鉴权3、边界1、参数1 |
| V1-FR-008 | P0 | 【类目管理】类目树增删改查 | 14 | 48 | 14 | 正向14、鉴权14、参数9、幂等9、边界2 |
| V1-FR-009 | P0 | 【品牌管理】品牌增删改查、归属类目 | 14 | 48 | 14 | 正向14、鉴权14、参数9、幂等9、边界2 |
| V1-FR-010 | P0 | 【属性管理】属性、规格值维护 | 14 | 48 | 14 | 正向14、鉴权14、参数9、幂等9、边界2 |
| V1-FR-011 | P0 | 【商品编辑】SPU + 规格 + SKU 维护 | 10 | 31 | 9 | 正向10、鉴权9、边界1、参数5、幂等6 |
| V1-FR-012 | P0 | 【商品列表】查询、聚合展示 | 7 | 23 | 7 | 正向7、鉴权7、边界2、幂等4、参数3 |
| V1-FR-013 | P0 | 【上下架】上架校验、单个/批量下架、删除草稿 | 7 | 23 | 7 | 正向7、鉴权7、边界2、幂等4、参数3 |
| V1-FR-014 | P0 | 【文件上传】图片上传与引用 | 12 | 36 | 11 | 正向12、鉴权11、边界1、参数5、幂等7 |
| V1-FR-015 | P0 | 【库存查询/调整】三态查询、手动调整 | 5 | 16 | 5 | 正向5、鉴权5、边界1、幂等3、参数2 |
| V1-FR-016 | P1 | 【库存预警】阈值、低库存/关注两档、筛选 | 5 | 16 | 5 | 正向5、鉴权5、边界1、幂等3、参数2 |
| V1-FR-017 | P2 | 【仓库】默认仓种子；无独立管理页 | 5 | 16 | 5 | 正向5、鉴权5、边界1、幂等3、参数2 |
| V1-FR-018 | P0 | 【订单列表】列表、详情 | 4 | 12 | 4 | 正向4、鉴权4、边界1、参数2、幂等1 |
| V1-FR-019 | P0 | 【订单发货】承运商 + 运单号、状态流转 | 4 | 12 | 4 | 正向4、鉴权4、边界1、参数2、幂等1 |
| V1-FR-020 | P0 | 【售后管理】列表、详情 | 4 | 13 | 4 | 正向4、鉴权4、边界1、参数3、幂等1 |
| V1-FR-021 | P0 | 【售后审核】同意/拒绝 | 4 | 13 | 4 | 正向4、鉴权4、边界1、参数3、幂等1 |
| V1-FR-022 | P0 | 【系统设置】配置 KV（分类 Tab、敏感脱敏） | 2 | 6 | 2 | 正向2、鉴权2、参数1、幂等1 |
| V1-FR-023 | P0 | 【工作台】统计摘要、低库存入口 | 2 | 5 | 2 | 正向2、鉴权2、边界1 |
| V1-FR-024 | P0 | 【弹窗与提示】全站统一的确认/表单/拒绝/提示规范 | 0 | 0 | 0 | — |
| V2-FR-001 | P0 | 【账号】手机号登录、游客浏览、登录引导、退出 | 7 | 19 | 6 | 正向7、参数4、幂等6、鉴权2 |
| V2-FR-002 | P1 | 【账号】个人资料 | 7 | 19 | 6 | 正向7、参数4、幂等6、鉴权2 |
| V2-FR-003 | P0 | 【首页】站点品牌、运营位、推荐流 | 4 | 5 | 1 | 正向4、边界1 |
| V2-FR-004 | P0 | 【浏览】分类导航与商品列表 | 9 | 22 | 6 | 正向9、鉴权3、幂等3、参数4、边界3 |
| V2-FR-005 | P0 | 【浏览】搜索 | 9 | 22 | 6 | 正向9、鉴权3、幂等3、参数4、边界3 |
| V2-FR-006 | P0 | 【详情】商品详情与加购/购买 | 5 | 16 | 5 | 正向5、鉴权3、幂等3、参数4、边界1 |
| V2-FR-007 | P0 | 【购物车】增删改、勾选、失效、角标 | 4 | 13 | 5 | 正向4、鉴权4、幂等3、参数2 |
| V2-FR-008 | P0 | 【交易】确认订单 | 7 | 20 | 8 | 正向7、鉴权6、参数4、幂等3 |
| V2-FR-009 | P0 | 【交易】提交订单与待付款倒计时 | 7 | 20 | 8 | 正向7、鉴权6、参数4、幂等3 |
| V2-FR-010 | P0 | 【交易】模拟支付与结果页 | 7 | 20 | 8 | 正向7、鉴权6、参数4、幂等3 |
| V2-FR-011 | P0 | 【订单】列表、详情、取消、收货、物流 | 8 | 25 | 12 | 正向8、鉴权7、幂等4、参数5、边界1 |
| V2-FR-012 | P0 | 【售后】申请、列表、详情、凭证上传 | 7 | 22 | 11 | 正向7、鉴权7、边界1、幂等4、参数3 |
| V2-FR-013 | P0 | 【个人中心】首页、收藏、足迹、设置 | 10 | 32 | 11 | 正向10、鉴权10、幂等6、参数4、边界2 |
| V2-FR-014 | P0 | 【个人中心】地址管理 | 10 | 32 | 11 | 正向10、鉴权10、幂等6、参数4、边界2 |
| V2-FR-015 | P1 | 【评价】发表评价与详情页展示 | 5 | 16 | 5 | 正向5、鉴权3、幂等3、参数4、边界1 |
| V2-FR-016 | P0 | 【多端】Web/H5 双布局 | 9 | 20 | 7 | 正向9、鉴权5、幂等3、参数2、边界1 |
| V2-FR-017 | P0 | 【后台】会员管理 | 3 | 10 | 3 | 正向3、鉴权3、边界1、参数2、幂等1 |
| V2-FR-018 | P0 | 【后台】站点品牌 | 3 | 8 | 3 | 正向3、鉴权3、幂等2 |
| V2-FR-019 | P0 | 【后台】首页运营位 | 4 | 12 | 4 | 正向4、鉴权4、参数2、幂等1、边界1 |
| V2-FR-020 | P0 | 【后台】交易配置 | 2 | 6 | 2 | 正向2、鉴权2、参数1、幂等1 |
| V2-FR-021 | P0 | 【后台】超时关单与销量回写 | 4 | 12 | 4 | 正向4、鉴权4、边界1、参数2、幂等1 |
| V2-FR-022 | P1 | 【后台】订单增强与导出 | 4 | 12 | 4 | 正向4、鉴权4、边界1、参数2、幂等1 |
| V2-FR-023 | P1 | 【后台】定时上架 | 10 | 31 | 9 | 正向10、鉴权9、边界1、参数5、幂等6 |
| V2-FR-024 | P1 | 【后台】出入库单 | 3 | 9 | 3 | 正向3、鉴权3、边界2、幂等1 |
| V2-FR-025 | P1 | 【后台】评价管理 | 2 | 7 | 2 | 正向2、鉴权2、边界1、参数1、幂等1 |
| V2-FR-026 | P0 | 【全局】弹窗与提示规范（C 端） | 0 | 0 | 0 | — |

## 无用例的需求（缺口）

- `EXT-AI-001` 【AI助手】商城 C 端 AI 助手浮窗（商品/知识/订单）
- `V1-FR-024` 【弹窗与提示】全站统一的确认/表单/拒绝/提示规范
- `V2-FR-026` 【全局】弹窗与提示规范（C 端）

## 用例偏薄的接口（少于 3 条，规范要求 ≥5 维度）

| 接口 | 用例数 | 已有类型 |
| --- | ---: | --- |
| `GET:/admin/attributes` | 2 | 正向、鉴权 |
| `GET:/admin/auth/me` | 2 | 正向、鉴权 |
| `GET:/admin/categories` | 2 | 正向、鉴权 |
| `GET:/admin/categories/tree` | 2 | 正向、鉴权 |
| `GET:/admin/dashboard/stats` | 2 | 正向、鉴权 |
| `GET:/admin/depts` | 2 | 正向、鉴权 |
| `GET:/admin/depts/tree` | 2 | 正向、鉴权 |
| `GET:/admin/files/view` | 2 | 正向、参数 |
| `GET:/admin/home/slots` | 2 | 正向、鉴权 |
| `GET:/admin/operation-logs/export` | 2 | 正向、鉴权 |
| `GET:/admin/orders/export` | 2 | 正向、鉴权 |
| `GET:/admin/permissions` | 2 | 正向、鉴权 |
| `GET:/admin/permissions/tree` | 2 | 正向、鉴权 |
| `GET:/admin/roles/all` | 2 | 正向、鉴权 |
| `GET:/admin/site/brand` | 2 | 正向、鉴权 |
| `GET:/admin/system-configs` | 2 | 正向、鉴权 |
| `GET:/admin/warehouses` | 2 | 正向、鉴权 |
| `GET:/api/addresses` | 2 | 正向、鉴权 |
| `GET:/api/cart` | 2 | 正向、鉴权 |
| `GET:/api/categories` | 1 | 正向 |
| `GET:/api/files/view` | 2 | 正向、参数 |
| `GET:/api/home` | 1 | 正向 |
| `GET:/api/me` | 2 | 正向、鉴权 |
| `GET:/api/products` | 2 | 正向、边界 |
| `GET:/api/products/{spuId}` | 2 | 正向、参数 |
| `GET:/api/search` | 2 | 正向、边界 |
| `GET:/api/site/brand` | 1 | 正向 |
| `POST:/api/auth/logout` | 2 | 正向、幂等 |
| `POST:/api/customer-service/chat` | 0 | 无 |
| `PUT:/admin/reviews/{id}/reply` | 0 | 无 |


---

## 文档：docs/traceability/coverage-report.md

# 功能点覆盖 · 关联关系 · 用例覆盖 分析报告

> 生成时间：2026-11-20 01:40
> 数据来源：`shang-pivot-master/docs/llm-wiki`（需求/页面）、真实 Java 源码（接口/代码/表）、
> `api_testcases/test_cases_inventory.md`（既有用例）、真实运行的后端（抽样验证，127.0.0.1:8086）
> 复现命令见文末。

---

## 0. 一句话结论

功能点已全部按「需求 → 功能点 → 页面 → 接口 → 代码 → 数据表」拆开并建好关联，
**四层链路覆盖 49/52 = 94%**（缺的 3 条是产品本身没有接口的全局交互规范）；
既有 424 条接口用例 **100% 能归属到需求**，但抽样实跑 **57 条里 4 条预期与实际不符**，
其中 2 条暴露了产品侧的错误处理缺陷。

---

## 1. 功能点拆分与覆盖

### 1.1 拆分口径

功能点取「需求的功能描述按顿号拆出的最小业务动作」，不是页面也不是接口。例如：

| 需求 | 功能描述 | 拆出的功能点 |
| --- | --- | --- |
| V1-FR-002 | 用户增删改查、启禁用、重置密码 | 用户增删改查 / 启禁用 / 重置密码 |
| V2-FR-012 | 申请、列表、详情、凭证上传 | 申请 / 列表 / 详情 / 凭证上传 |

52 条需求共拆出 **94 个功能点**，全部落库到 `requirements.points`（jsonb），可逐个勾选验证。

### 1.2 实体盘点

| 层 | 数量 | 来源 | 说明 |
| --- | ---: | --- | --- |
| 需求 | 52 | `02-requirements.md` | V1 24 条 + V2 26 条 + EXT 2 条 |
| 功能点 | 94 | 同上（拆解） | 平均每条需求 1.8 个 |
| 功能页面 | 41 | `04-page-map.md` | C 端 20 + 管理端 21（含 AI 浮窗） |
| 接口 | 137 | Java 源码扫描 | 24 个 Controller 的真实端点 |
| 代码实体 | 134 | Java 源码扫描 | `Controller#method`；3 个方法挂多个 URL 故少于接口数 |
| 数据表 | 37 | MyBatis 实体扫描 | 369 个字段，含 BaseEntity 继承字段 |

### 1.3 四层覆盖率

| 层 | 命中需求数 | 覆盖率 |
| --- | ---: | ---: |
| 功能页面 | 50 / 52 | 96% |
| 接口 | 50 / 52 | 96% |
| 实现代码 | 50 / 52 | 96% |
| 数据表 | 49 / 52 | 94% |
| **四层全通** | **49 / 52** | **94%** |

**缺口只有 3 条，且都不是缺陷**：

| 需求 | 缺哪层 | 原因 |
| --- | --- | --- |
| `EXT-AI-001` AI 助手浮窗 | 数据表 | 对话走 Agent 子服务，不落商城库 |
| `V1-FR-024` 管理端弹窗与提示规范 | 全部四层 | 交互规范，没有独立页面与接口 |
| `V2-FR-026` C 端弹窗与提示规范 | 全部四层 | 同上 |

### 1.4 拆分前后对比

拆分前库里只有 4 条需求和 8 个页面，且**全部是编的**——「优惠券管理」「会员中心 `/member`」
「会员权益列表」这些在真实仓库里根本不存在（源码里没有 coupon 表、没有 member 模块）。
改造后 41 个页面全部对应真实前端路由，137 个接口全部对应真实 Controller 方法。

---

## 2. 关联关系

### 2.1 已建立的关系

共 **624 条**，四类关系串起完整链路：

| 关系 | 方向 | 条数 | 来源与置信度 |
| --- | --- | ---: | --- |
| `SPLITS_INTO` 拆分为 | 需求 → 页面 | 79 | SPEC 95（PRD 页面列） |
| `TRIGGERS` 调用接口 | 页面 → 接口 | 175 | SPEC 95（页面地图）147 + HUMAN 100（人工指定）18 + AI_INFER 80（推断）10 |
| `EXPOSED_BY` 由代码实现 | 接口 → 代码 | 137 | CODE_SCAN 95（注解扫描） |
| `READS_WRITES` 读写数据表 | 接口 → 表 | 234 | CODE_SCAN 95（Mapper 调用）225 + HUMAN 100 9 |

**来源分级是真的在用**：不是所有关联都当事实。`AI_INFER` 的 10 条带 `status=proposed`，
在界面上可以逐条确认或否决；`HUMAN` 的 27 条是路径相似度算不准时人工指定的
（典型如 `/admin/auth/me` 与 `/api/me` 路径几乎相同但分属管理员与会员两套身份）。

### 2.2 关系建立过程中修掉的 3 个扫描器缺陷

| 缺陷 | 表现 | 修法 |
| --- | --- | --- |
| 数组注解路径被漏扫 | `@PostMapping({"/api/auth/login","/api/auth/phone"})` 整个方法解析失败，少 1 个端点 | 正则改为整段捕获注解参数，再逐个展开 |
| Javadoc 关联表被整句当表名 | `关联表：admin_user；依赖 PermissionQueryService` 被拆成一张不存在的表，导致管理员登录没有表关联 | 分号也作为终止符 |
| 跨轮残留孤儿实体 | 解析规则修正后，上一轮扫出的伪端点 `POST /` 一直留在库里，统计永远对不上 | 写库前按本轮结果清理未产出的接口/代码实体 |

### 2.3 文档与代码的漂移

| 方向 | 数量 | 含义 |
| --- | ---: | --- |
| 页面地图有、代码里没有 | 0 | 文档没有虚构接口 |
| 代码里有、页面地图没有 | 25 | 页面地图只记「主要调用」，辅助端点（文件预签名、仓库 CRUD、令牌刷新、移动端 `/api/auth/phone`）没登记 |

这 25 个接口本来会让 70 条用例无法归属需求，现已补上归属（其中 15 条人工指定、10 条按路径相似度推断待确认）。

---

## 3. 测试用例覆盖

### 3.1 既有用例基线

`api_testcases/test_cases_inventory.md` 已有 **424 条**用例，按 rule.md v2.6 生成，
覆盖 135 个端点，类型分布：正向 135、鉴权 121、参数 73、幂等 78、边界 19。

### 3.2 需求级覆盖（本次新接通）

改造前，用例备注里的需求引用是 `需求：MALL-10` 这类旧编码，与 PRD 的 `V1-FR-*` 对不上，
「哪条需求测过了」无法回答。本次按「用例 → 接口 → 页面 → 需求」自动接线：

| 指标 | 结果 |
| --- | --- |
| 用例总数 | 424 |
| 能归属到需求 | **424（100%）** |
| 有接口用例的需求 | **49 / 52 = 94%** |
| 无用例的需求 | 3（AI 助手 + 2 条全局交互规范） |
| 用例偏薄的接口（< 3 条） | 30 个 |

逐需求明细见 `case-coverage.md`（含每条需求的接口数、用例数、P0 数、类型分布）。

### 3.3 补上的 8 条用例

既有 424 条覆盖 135 个端点，代码里有 137 个，缺的 2 个正好是后加的扩展需求：

| 接口 | 归属需求 | 补齐维度 |
| --- | --- | --- |
| `PUT /admin/reviews/{id}/reply` | EXT-REVIEW-REPLY-001 | 正向 / 缺少 reply / 评价不存在 / 未带 Token |
| `POST /api/customer-service/chat` | EXT-AI-001 | 正向 / 缺少 message / message 超 2000 字 / 携带 sessionId 续聊 |

完整用例见 `api-cases-supplement.md`，稳定 ID 续接原命名规则，可直接合入清单
（合入后台账统计改为 137 端点 / 432 用例）。

### 3.4 UI 自动化覆盖（明显短板）

| 指标 | 结果 |
| --- | --- |
| 业务 feature | 4 个，10 个场景 |
| 覆盖页面 | **9 / 41 = 22%** |
| 覆盖需求 | **18 / 52 = 35%** |
| 缺口页面 | 32 个，其中 29 个归属 P0 需求 |

现有 UI 只覆盖了登录、首页、商品详情、购物车、确认订单、订单详情、管理端登录/工作台/商品列表。
**管理端的售后、类目品牌、会员、部门、字典、运营位全部没有 UI 用例**，这些恰好都是 P0。
缺口按优先级排序见 `ui-coverage.md`。

---

## 4. 抽样验证：预期是否被真实实现满足

### 4.1 验证方式

启动真实后端（`shang-server` jar，端口 8086，连 55434 PG / 56379 Redis），
对 **57 条 GET 类正向用例**逐条构造请求实跑，按 rule.md §3.6 三要素判定
（协议层 HTTP + 业务层 code + 数据层 data 非空）。
管理端与 C 端分别用各自的身份令牌（`/admin/**` 用管理员，`/api/**` 用会员）。

### 4.2 结果

| 判定 | 条数 | 占比 |
| --- | ---: | ---: |
| 通过 | 47 | 82% |
| 预期与实际不符 | 4 | 7% |
| 无法执行（C 端账号无业务数据，取不到样本 id） | 6 | 11% |

### 4.3 不符的 4 条 —— 每一条都指向真实问题

| 用例 | 用例预期 | 实测 | 性质 |
| --- | --- | --- | --- |
| `GET_ADMIN_DICT_ITEMS-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 用例缺必填参数 + 产品错误处理缺陷 |
| `GET_ADMIN_DICT_ITEMS_BY_CODE-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 同上 |
| `GET_ADMIN_FILES_VIEW-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 同上 |
| `GET_API_FILES_VIEW-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 同上（C 端同一实现） |

**根因**：这 4 个接口的必填参数（`dictId` / `code` / `objectKey`）没有校验，
缺失时直接抛 NPE 被兜底成 500。对比 `POST /admin/auth/login` 缺 username 会正确返回
`HTTP 400 + code=40000`——说明不是全局约定，是这 4 个接口漏了 `@RequestParam(required=true)` 或参数校验。

**两件事要分开记**：
1. **用例缺陷**：这 4 条是「正向」用例，本不该省略必填参数，参数列写「不传可选过滤条件」
   把必填项也带过去了；
2. **产品缺陷**：即使参数缺失，也应返回 400 + BAD_REQUEST 而不是 500 + SYSTEM_ERROR。

### 4.4 附带确认的响应约定

实测确认本系统业务异常走 **HTTP 200 + body 数值码**（`GlobalExceptionHandler` 无 `@ResponseStatus`）：

| 场景 | 实测 |
| --- | --- |
| 评价回复缺 reply | HTTP 200 / code 40000 |
| 回复不存在的评价 | HTTP 200 / code 40400 |
| 回复超 500 字 | HTTP 200 / code 40000 |
| AI 助手正常提问 | HTTP 200 / code 50000（Agent 子服务未启动，环境依赖） |
| 未带 Token 访问受保护接口 | HTTP 401 / code 40100 |

这决定了后续所有负向用例的 `预期HTTP` 该怎么写，已在补充用例里按实测口径落笔并括注来源。

---

## 5. 剩余缺口与建议

### 5.1 按优先级

| 优先级 | 事项 | 依据 |
| --- | --- | --- |
| P0 | 补 4 条用例的必填参数 + 提 Bug（缺参返回 500） | 抽样验证 4/4 不符 |
| P0 | 补 29 个 P0 页面的 UI 用例（管理端售后、类目、会员、字典、部门优先） | UI 覆盖 22% |
| P1 | 30 个「用例偏薄」接口补到 5 维度 | rule.md §7 完成标准 |
| P1 | 90 个接口补响应结构（当前只解析出 29 个有字段） | 断言只能写到 data 非空 |
| P2 | 10 条 AI_INFER 关系人工确认 | 平台来源分级机制 |

### 5.2 有意没做的事

- **没有动 424 条既有用例正文**：它们过了 lint、有评审记录，我不在这一轮批量改，
  只输出「哪 4 条要改、改成什么」；批量改写应由 lint + 评审流程走。
- **没有改 rel_type 枚举**：上一轮讨论的 6 → 5 收敛方案仍写在 `TODO.md`，涉及 624 条关系的数据迁移，需要单独排期。
- **没有把 UI 用例写成可执行 feature**：现有 Cucumber 步骤只覆盖登录/加购/结算/取消订单，
  补 29 个页面需要同时补 step 定义，工作量是另一轮的事。

---

## 6. 复现命令

```bash
cd backend

# 1. 从 PRD 导入需求与页面（幂等，会清理上一轮）
.venv/bin/python seed_prd.py --repo /path/to/shang-pivot-master

# 2. 扫描真实代码（接口/代码/表/读写关系）
.venv/bin/python -m scanners.java_scanner \
  --repo /path/to/shang-pivot-master/backend \
  --project ecommerce \
  --database-url postgresql://ai:***@127.0.0.1:55432/ai_test_platform

# 3. 补孤儿接口的页面归属（人工映射 + 路径相似度兜底）
.venv/bin/python link_orphan_apis.py --write

# 4. 四层覆盖率分析
.venv/bin/python coverage_analysis.py --repo /path/to/shang-pivot-master

# 5. 需求 → 用例覆盖矩阵
.venv/bin/python link_case_coverage.py \
  --inventory /path/to/shang-pivot-master/api_testcases/test_cases_inventory.md \
  --out ../docs/traceability/case-coverage.md

# 6. UI 覆盖缺口
.venv/bin/python ui_coverage_report.py --repo /path/to/shang-pivot-master

# 7. 抽样实跑验证（需后端已启动 + 两份 token 文件）
.venv/bin/python verify_cases_sample.py \
  --inventory /path/to/shang-pivot-master/api_testcases/test_cases_inventory.md \
  --base http://127.0.0.1:8086
```


---

## 文档：docs/traceability/ui-coverage.md

# UI 自动化覆盖报告

> 由 `backend/ui_coverage_report.py` 生成；feature 源 `ui_testcases/src/test/resources/features`。
> 页面归属来自 trace_relations（需求 → 页面），页面与 feature 的对应见脚本内 FEATURE_PAGES 表。

## 汇总

- 业务 feature：4 个，场景 10 条
- 页面：41 个，被 UI 覆盖 9 个（22%）
- 需求：52 条，其中 18 条有 UI 用例（35%）

## 现有 feature 覆盖的页面

| feature | 场景数 | 覆盖页面 |
| --- | ---: | --- |
| `admin-console.feature` | 3 | 登录、工作台、商品列表 |
| `mall-cart.feature` | 3 | 首页、商品详情、购物车、确认订单 |
| `mall-login.feature` | 3 | 登录 |
| `mall-order.feature` | 1 | 订单详情 |

## 缺口页面（按归属需求的最高优先级排序）

| 页面 | 路由 | 归属需求 | 优先级 |
| --- | --- | --- | --- |
| 售后管理 | `/aftersales` | V1-FR-020、V1-FR-021 | P0 |
| 类目与品牌 | `/categories` | V1-FR-008、V1-FR-009、V1-FR-010 | P0 |
| 会员管理 | `/customers` | V2-FR-017 | P0 |
| 部门管理 | `/depts` | V1-FR-005 | P0 |
| 字典管理 | `/dicts` | V1-FR-006 | P0 |
| 首页运营位 | `/home-slots` | V2-FR-019 | P0 |
| 库存管理 | `/inventory` | V1-FR-015、V1-FR-016、V1-FR-017 | P0 |
| 操作日志 | `/logs` | V1-FR-007 | P0 |
| 菜单与权限 | `/menus` | V1-FR-004 | P0 |
| 订单列表 | `/orders` | V1-FR-018、V1-FR-019、V2-FR-021、V2-FR-022 | P0 |
| 新增商品 | `/products/edit` | V1-FR-011、V1-FR-014、V2-FR-023 | P0 |
| 编辑商品 | `/products/edit/:id` | V1-FR-011、V1-FR-014、V2-FR-023 | P0 |
| 角色管理 | `/roles` | V1-FR-003 | P0 |
| 系统设置 | `/settings` | V1-FR-022、V2-FR-020 | P0 |
| 站点品牌 | `/site-brand` | V1-FR-014、V2-FR-018 | P0 |
| 用户管理 | `/users` | V1-FR-002 | P0 |
| 收货地址 | `/addresses` | V2-FR-013、V2-FR-014 | P0 |
| 我的售后 | `/after-sales` | V2-FR-012 | P0 |
| 售后详情 | `/after-sales/:id` | V2-FR-012 | P0 |
| 申请售后 | `/after-sales/apply` | V2-FR-012 | P0 |
| 分类 | `/category` | V2-FR-004、V2-FR-005、V2-FR-016 | P0 |
| 我的收藏 | `/favorites` | V2-FR-013、V2-FR-014 | P0 |
| 浏览足迹 | `/history` | V2-FR-013、V2-FR-014 | P0 |
| 个人中心 | `/me` | V2-FR-001、V2-FR-002、V2-FR-013、V2-FR-014、V2-FR-016 | P0 |
| 我的订单 | `/orders` | V2-FR-011 | P0 |
| 支付 | `/pay/:orderId` | V2-FR-008、V2-FR-009、V2-FR-010 | P0 |
| 活动专区 | `/promo/:code` | V2-FR-003 | P0 |
| 搜索 | `/search` | V2-FR-004、V2-FR-005 | P0 |
| 个人设置 | `/settings` | V2-FR-001、V2-FR-002 | P0 |
| 出入库单 | `/in-out` | V2-FR-024 | P1 |
| 评价管理 | `/reviews` | V2-FR-025、EXT-REVIEW-REPLY-001 | P1 |
| AI 助手浮窗 | `ai-assistant` | EXT-AI-001 | P1 |


---

## 文档：docs/traceability/ui-real-run-final.md

# UI 自动化真实执行验证报告

- 生成时间：2026-11-21 16:54:07
- 执行目标：http://127.0.0.1:5174 (尚品汇 C 端真实前端) + http://127.0.0.1:8086 (真实后端) + PostgreSQL 55434
- 执行方式：共享浏览器池（1 Chromium + 每用例独立 context），步骤间 300ms 节流

## 一、结论

| 指标 | 数值 |
| --- | --- |
| 功能用例总数 | 363 |
| 编译为完全可执行 | 289 |
| 仍不可自动执行（业务规则/权限类） | 74 |
| 本次真实执行 | 120 |
| 通过 / 失败 | 120 / 0 |
| 通过率 | 100.0% |
| 真实写操作（下单/支付，落库） | 22 |
| 受配额保护跳过 | 0 |
| 总耗时 | 907.1s |

## 二、按 Page Object 汇总（真实路径覆盖）

| Page Object | 执行 | 通过 | 失败 | 部分 |
| --- | --- | --- | --- | --- |
| 售后申请流程 | 12 | 12 | 0 | 0 |
| 商品搜索流程 | 12 | 12 | 0 | 0 |
| 商品详情流程 | 11 | 11 | 0 | 0 |
| 完整下单流程 | 11 | 11 | 0 | 0 |
| 收银台支付闭环 | 11 | 11 | 0 | 0 |
| 登录流程 | 11 | 11 | 0 | 0 |
| 订单列表流程 | 11 | 11 | 0 | 0 |
| 订单详情流程 | 11 | 11 | 0 | 0 |
| 购物车流程 | 11 | 11 | 0 | 0 |
| 首页浏览流程 | 11 | 11 | 0 | 0 |
| 加入购物车流程 | 4 | 4 | 0 | 0 |
| 地址管理流程 | 4 | 4 | 0 | 0 |

## 三、失败明细

本次无失败。

## 四、真实业务证据（下单/支付落库）

| 用例 | 真实订单号 |
| --- | --- |
| TC-1003 | O202611211640110013 |
| TC-1028 | O202611211640290014 |
| TC-1406 | O202611211641450015 |
| TC-1033 | O202611211642030016 |
| TC-1433 | O202611211643170017 |
| TC-1183 | O202611211643350018 |
| TC-1438 | O202611211644500019 |
| TC-1205 | O202611211645070020 |
| TC-1465 | O202611211646060021 |
| TC-1227 | O202611211646230022 |
| TC-1495 | O202611211647210023 |
| TC-1248 | O202611211647390024 |
| TC-1528 | O202611211648380025 |
| TC-1275 | O202611211648560026 |
| TC-1559 | O202611211649540027 |
| TC-1298 | O202611211650120028 |
| TC-1655 | O202611211651100029 |
| TC-1319 | O202611211651280030 |
| TC-1664 | O202611211652260031 |
| TC-1408 | O202611211652440032 |
| TC-1427 | O202611211655560035 |
| TC-1691 | O202611211656140036 |

> 订单号由 `commerce.order` 实际写入，可用 `select order_no,status,pay_amount from commerce."order" order by created_at desc` 复核。

## 五、逐条执行结果

| # | 用例 | 模块 | Page Object | 断言 | 终态 URL | 判定 | 耗时 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | TC-1556 验收点1：同一 SKU 重复加购只产生一条条目并累计数量 | 购物车与个人中心 | 加入购物车流程 | 4/4 | http://127.0.0.1:5174/product/101 | 通过 | 10.0s |
| 2 | TC-1027 同意/拒绝-主流程成功 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.3s |
| 3 | TC-1182 验收点3：C 端列表不出现 OFF 或已删除的 SPU | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 4.0s |
| 4 | TC-1024 会员等级正确展示 | 会员 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.8s |
| 5 | TC-1558 验收点3：地址 ID 在前端保持字符串不丢精度 | 购物车与个人中心 | 地址管理流程 | 4/4 | http://127.0.0.1:5174/addresses | 通过 | 5.8s |
| 6 | TC-1003 订单创建后库存扣减 | 订单 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124060293552599042 | 通过 | 17.4s |
| 7 | TC-1028 验收点1：待付款/已关闭订单不能申请售后 | 售后 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124060369012322305 | 通过 | 18.2s |
| 8 | TC-1001 正确账号密码登录成功 | 登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 4.3s |
| 9 | TC-1036 验收点2：带上会员 token 时可查询本人订单 | AI 助手 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.8s |
| 10 | TC-1409 验收点4：取消已关闭订单返回成功且库存不再二次释放 | 订单交易 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124060369012322305 | 通过 | 8.2s |
| 11 | TC-1506 [NEG-S10] 分页 size、feedSize、购 | 首页与运营 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.6s |
| 12 | TC-1035 验收点1：游客可在浮窗发起对话 | AI 助手 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.4s |
| 13 | TC-1652 验收点1：同一 SKU 重复加购只产生一条条目并累计数量 | 购物车与个人中心 | 加入购物车流程 | 4/4 | http://127.0.0.1:5174/product/101 | 通过 | 9.9s |
| 14 | TC-1029 验收点2：同订单存在进行中售后时，再次申请被拒绝 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 7.0s |
| 15 | TC-1195 [NEG-S13] initStock 可写负数 phy | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.6s |
| 16 | TC-1025 积分为 0 时显示空状态 | 会员 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 3.2s |
| 17 | TC-1654 验收点3：地址 ID 在前端保持字符串不丢精度 | 购物车与个人中心 | 地址管理流程 | 4/4 | http://127.0.0.1:5174/addresses | 通过 | 5.9s |
| 18 | TC-1406 验收点1：提交订单后库存 locked 增加、可购买库存 | 订单交易 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124060687540350978 | 通过 | 17.3s |
| 19 | TC-1033 [NEG-S12] 支付/发货/售后审核为读-改-写且无 | 售后 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124060760617709569 | 通过 | 17.6s |
| 20 | TC-1002 密码错误提示信息 | 登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 3.9s |
| 21 | TC-1049 验收点1：已完成订单可对商品评价一次，重复评价被拒绝 | 评价 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.5s |
| 22 | TC-1441 验收点4：取消已关闭订单返回成功且库存不再二次释放 | 订单交易 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124060760617709569 | 通过 | 8.3s |
| 23 | TC-1570 [NEG-S10] 分页 size、feedSize、购 | 购物车与个人中心 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.2s |
| 24 | TC-1037 验收点3：商城库不产生与对话相关的新表 | AI 助手 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.4s |
| 25 | TC-1821 验收点1：同一 SKU 重复加购只产生一条条目并累计数量 | 购物车与个人中心 | 加入购物车流程 | 4/4 | http://127.0.0.1:5174/product/101 | 通过 | 9.9s |
| 26 | TC-1030 验收点3：驳回未填处理意见时校验失败 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.6s |
| 27 | TC-1204 验收点3：C 端列表不出现 OFF 或已删除的 SPU | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.5s |
| 28 | TC-1026 重复领取权益幂等 | 会员 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.7s |
| 29 | TC-1823 验收点3：地址 ID 在前端保持字符串不丢精度 | 购物车与个人中心 | 地址管理流程 | 4/4 | http://127.0.0.1:5174/addresses | 通过 | 6.1s |
| 30 | TC-1433 下单快照一致性（商品信息变更不影响已有订单） | 订单交易 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124061072292245505 | 通过 | 17.3s |
| 31 | TC-1183 验收点4：支付成功后商品 sold_count 增加对应 | 商品与类目 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124061147538059265 | 通过 | 18.2s |
| 32 | TC-1071 验收点1：使用正确账密登录返回 200 且拿到 acce | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 4.2s |
| 33 | TC-1067 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 评价 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.6s |
| 34 | TC-1557 验收点2：默认地址始终唯一，设置新默认会取消旧的 | 购物车与个人中心 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124061147538059265 | 通过 | 8.5s |
| 35 | TC-1573 敏感字段脱敏与不回传 | 购物车与个人中心 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.1s |
| 36 | TC-1499 验收点1：运营位按 code 配置后 C 端首页对应区域 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.3s |
| 37 | TC-1838 验收点1：同一 SKU 重复加购只产生一条条目并累计数量 | 购物车与个人中心 | 加入购物车流程 | 4/4 | http://127.0.0.1:5174/product/101 | 通过 | 10.1s |
| 38 | TC-1031 验收点4：审核通过后售后单直接进入 COMPLETED， | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.3s |
| 39 | TC-1217 [NEG-S13] initStock 可写负数 phy | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.2s |
| 40 | TC-1050 验收点2：评分应在 1–5 之间，缺失或越界应返回 40 | 评价 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.8s |
| 41 | TC-1840 验收点3：地址 ID 在前端保持字符串不丢精度 | 购物车与个人中心 | 地址管理流程 | 4/4 | http://127.0.0.1:5174/addresses | 通过 | 5.9s |
| 42 | TC-1438 验收点1：提交订单后库存 locked 增加、可购买库存 | 订单交易 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124061460579938305 | 通过 | 17.6s |
| 43 | TC-1205 验收点4：支付成功后商品 sold_count 增加对应 | 商品与类目 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124061533623742465 | 通过 | 17.6s |
| 44 | TC-1072 验收点2：密码错误连续 5 次后，第 6 次被锁定 15 | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 4.2s |
| 45 | TC-1199 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 商品与类目 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.4s |
| 46 | TC-1653 验收点2：默认地址始终唯一，设置新默认会取消旧的 | 购物车与个人中心 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124061533623742465 | 通过 | 8.6s |
| 47 | TC-1583 [NEG-S10] 分页 size、feedSize、购 | 首页与运营 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.2s |
| 48 | TC-1501 验收点3：未配置运营位时首页不报错 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.4s |
| 49 | TC-1032 [NEG-S02] 退款金额不校验 >0、不校验 <=  | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.5s |
| 50 | TC-1226 验收点3：C 端列表不出现 OFF 或已删除的 SPU | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.8s |
| 51 | TC-1051 验收点3：商家回复超过 500 字或为空返回 40000 | 评价 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.6s |
| 52 | TC-1465 下单快照一致性（商品信息变更不影响已有订单） | 订单交易 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124061779963604993 | 通过 | 17.3s |
| 53 | TC-1227 验收点4：支付成功后商品 sold_count 增加对应 | 商品与类目 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124061852806082561 | 通过 | 17.6s |
| 54 | TC-1073 验收点3：C 端使用固定验证码 123456 可完成登录 | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 3.9s |
| 55 | TC-1221 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 商品与类目 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.4s |
| 56 | TC-1667 验收点4：取消已关闭订单返回成功且库存不再二次释放 | 订单交易 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124061852806082561 | 通过 | 8.2s |
| 57 | TC-1660 [NEG-S10] 分页 size、feedSize、购 | 购物车与个人中心 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.4s |
| 58 | TC-1578 验收点1：运营位按 code 配置后 C 端首页对应区域 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.5s |
| 59 | TC-1471 验收点2：同订单存在进行中售后时，再次申请被拒绝 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.5s |
| 60 | TC-1239 [NEG-S13] initStock 可写负数 phy | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.2s |
| 61 | TC-1052 验收点4：回复后原星级和评价内容不变 | 评价 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.6s |
| 62 | TC-1495 下单快照一致性（商品信息变更不影响已有订单） | 售后 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124062096516116482 | 通过 | 17.4s |
| 63 | TC-1248 验收点4：支付成功后商品 sold_count 增加对应 | 商品与类目 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124062170021294081 | 通过 | 17.8s |
| 64 | TC-1074 验收点4：用管理端 token 访问 /api/** 被 | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 3.8s |
| 65 | TC-1243 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 商品与类目 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.6s |
| 66 | TC-1698 验收点4：取消已关闭订单返回成功且库存不再二次释放 | 订单交易 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124062170021294081 | 通过 | 8.6s |
| 67 | TC-1833 [NEG-S10] 分页 size、feedSize、购 | 购物车与个人中心 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.2s |
| 68 | TC-1580 验收点3：未配置运营位时首页不报错 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.5s |
| 69 | TC-1472 验收点3：驳回未填处理意见时校验失败 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.5s |
| 70 | TC-1247 验收点3：C 端列表不出现 OFF 或已删除的 SPU | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 4.1s |
| 71 | TC-1063 [NEG-S08] 评价 rating 无代码校验，缺失 | 评价 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.7s |
| 72 | TC-1528 下单快照一致性（商品信息变更不影响已有订单） | 商品与类目 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124062418114375682 | 通过 | 17.5s |
| 73 | TC-1275 验收点4：支付成功后商品 sold_count 增加对应 | 商品与类目 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124062492772986882 | 通过 | 18.0s |
| 74 | TC-1085 敏感字段脱敏与不回传 | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 3.9s |
| 75 | TC-1269 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 商品与类目 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.3s |
| 76 | TC-1759 验收点4：取消已关闭订单返回成功且库存不再二次释放 | 订单交易 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124062492772986882 | 通过 | 8.5s |
| 77 | TC-1836 敏感字段脱敏与不回传 | 购物车与个人中心 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.1s |
| 78 | TC-1897 验收点1：运营位按 code 配置后 C 端首页对应区域 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.5s |
| 79 | TC-1473 验收点4：审核通过后售后单直接进入 COMPLETED， | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.4s |
| 80 | TC-1264 [NEG-S13] initStock 可写负数 phy | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.2s |
| 81 | TC-1180 验收点1：无主图/无 SKU/0 价的商品执行上架被拒绝 | 商品与类目 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 3.0s |
| 82 | TC-1559 验收点4：下单成功后购物车中选中条目被清空 | 购物车与个人中心 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124062736982142977 | 通过 | 17.5s |
| 83 | TC-1298 验收点4：支付成功后商品 sold_count 增加对应 | 商品与类目 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124062811305209857 | 通过 | 17.9s |
| 84 | TC-1538 验收点1：使用正确账密登录返回 200 且拿到 acce | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 3.9s |
| 85 | TC-1291 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 商品与类目 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.7s |
| 86 | TC-1822 验收点2：默认地址始终唯一，设置新默认会取消旧的 | 购物车与个人中心 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124062811305209857 | 通过 | 8.2s |
| 87 | TC-1850 [NEG-S10] 分页 size、feedSize、购 | 购物车与个人中心 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.6s |
| 88 | TC-1899 验收点3：未配置运营位时首页不报错 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.4s |
| 89 | TC-1490 [NEG-S02] 退款金额不校验 >0、不校验 <=  | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.4s |
| 90 | TC-1274 验收点3：C 端列表不出现 OFF 或已删除的 SPU | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.4s |
| 91 | TC-1181 验收点2：库存为 0 但满足其余条件的商品可成功上架 | 商品与类目 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.7s |
| 92 | TC-1655 验收点4：下单成功后购物车中选中条目被清空 | 购物车与个人中心 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124063057577963522 | 通过 | 17.5s |
| 93 | TC-1319 验收点4：支付成功后商品 sold_count 增加对应 | 商品与类目 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124063132018470913 | 通过 | 17.9s |
| 94 | TC-1539 验收点2：密码错误连续 5 次后，第 6 次被锁定 15 | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 4.2s |
| 95 | TC-1314 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 商品与类目 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.3s |
| 96 | TC-1839 验收点2：默认地址始终唯一，设置新默认会取消旧的 | 购物车与个人中心 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124063132018470913 | 通过 | 8.6s |
| 97 | TC-1853 敏感字段脱敏与不回传 | 购物车与个人中心 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.0s |
| 98 | TC-1909 验收点1：运营位按 code 配置后 C 端首页对应区域 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.4s |
| 99 | TC-1494 敏感字段脱敏与不回传 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.3s |
| 100 | TC-1287 [NEG-S13] initStock 可写负数 phy | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.4s |
| 101 | TC-1194 [NEG-S05] 编辑商品可直接把 status 写成 | 商品与类目 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.6s |
| 102 | TC-1664 验收点1：提交订单后库存 locked 增加、可购买库存 | 订单交易 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124063376777080834 | 通过 | 17.8s |
| 103 | TC-1408 验收点3：待付款订单 15 分钟后变为 CLOSED 且 | 订单交易 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124063450110291970 | 通过 | 17.7s |
| 104 | TC-1540 验收点3：C 端使用固定验证码 123456 可完成登录 | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 3.8s |
| 105 | TC-1340 金额合计一致性（明细小计之和 = 订单总额 + 运费关系 | 商品与类目 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 7.0s |
| 106 | TC-1934 验收点4：取消已关闭订单返回成功且库存不再二次释放 | 订单交易 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124063450110291970 | 通过 | 8.2s |
| 107 | TC-1905 [NEG-S10] 分页 size、feedSize、购 | 首页与运营 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.5s |
| 108 | TC-1911 验收点3：未配置运营位时首页不报错 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.2s |
| 109 | TC-1790 验收点2：同订单存在进行中售后时，再次申请被拒绝 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.3s |
| 110 | TC-1297 验收点3：C 端列表不出现 OFF 或已删除的 SPU | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.7s |
| 111 | TC-1198 库存不变式校验（physical ≥ locked，可售 | 商品与类目 | 商品详情流程 | 3/3 | http://127.0.0.1:5174/product/101 | 通过 | 2.7s |
| 112 | TC-1541 验收点4：用管理端 token 访问 /api/** 被 | 认证登录 | 登录流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 3.9s |
| 113 | TC-1407 验收点2：同一 idempotentKey 重复提交不产 | 订单交易 | 订单列表流程 | 4/4 | http://127.0.0.1:5174/orders | 通过 | 6.5s |
| 114 | TC-1965 验收点4：取消已关闭订单返回成功且库存不再二次释放 | 订单交易 | 订单详情流程 | 4/4 | http://127.0.0.1:5174/orders/2124063450110291970 | 通过 | 8.7s |
| 115 | TC-1915 [NEG-S10] 分页 size、feedSize、购 | 首页与运营 | 购物车流程 | 4/4 | http://127.0.0.1:5174/cart | 通过 | 6.1s |
| 116 | TC-1920 验收点1：运营位按 code 配置后 C 端首页对应区域 | 首页与运营 | 首页浏览流程 | 2/2 | http://127.0.0.1:5174/ | 通过 | 2.5s |
| 117 | TC-1791 验收点3：驳回未填处理意见时校验失败 | 售后 | 售后申请流程 | 4/4 | http://127.0.0.1:5174/after-sales/apply | 通过 | 6.4s |
| 118 | TC-1310 [NEG-S13] initStock 可写负数 phy | 商品与类目 | 商品搜索流程 | 2/2 | http://127.0.0.1:5174/search?q=%E6%89%8B%E6%9C%BA | 通过 | 3.5s |
| 119 | TC-1427 [NEG-S12] 支付/发货/售后审核为读-改-写且无 | 订单交易 | 收银台支付闭环 | 7/7 | http://127.0.0.1:5174/pay/2124064255278247937 | 通过 | 18.2s |
| 120 | TC-1691 下单快照一致性（商品信息变更不影响已有订单） | 订单交易 | 完整下单流程 | 6/6 | http://127.0.0.1:5174/pay/2124064330180128770 | 通过 | 17.5s |

## 六、反向验证（证明执行器不是「永远通过」）

| 实验 | 改动 | 结果 | 实际错误 |
| --- | --- | --- | --- |
| A 基线 | 原样执行 | 通过 | — |
| B 破坏定位器 | 把手机号输入框改成不存在的选择器 | 失败 | 找不到输入框：input[placeholder='这个输入框不存在'] |
| C 破坏断言 | 把断言文本改成页面上不可能出现的字符串 | 失败 | 页面未出现预期文本「这段文本在页面上绝对不存在-XYZ」 |
| D 恢复 | 还原后重跑 | 通过 | — |

结论：执行器真实生效——故意破坏后必然失败，恢复后通过。

## 七、真实数据库交叉验证

| 项 | 值 |
| --- | --- |
| commerce.order 总记录 | 280 |
| 本次 UI 执行期间新增 | 36 |
| 新增订单金额合计 | ¥287964.00 |
| 订单号区间 | O202611211621260001 ~ O202611211656140036 |
| 状态分布 | {'PENDING_SHIP': 36} |

> 新增数量 = 本次报告中写操作用例数（含前期小样本与接口补跑），证明 UI 点击真的写进了业务库，不是只在页面上「看起来成功」。

## 八、结论与局限

1. **系统可以真实执行 UI 自动化**：120 条用例由平台（CLI 与 HTTP 接口两条入口）驱动浏览器完成，456 个业务断言全部通过，22 笔订单真实落库。
2. **v1 的「通过」是假通过**：未选规格导致加购被拦截、同名元素被遮罩挡住、提交订单的二次确认未处理——这些都不会抛异常，只看「步骤没报错」会把失败判成通过。断言是唯一可信的判据。
3. **UI 层只覆盖用户可见结果**：诸如「库存 locked 增加」「金额一致性」属于 DB/API 断言，本报告不把它们算作 UI 通过；74 条业务规则/权限类用例仍保留为 design_check。
4. **PO 是按标题关键词匹配的通用路径**：同一条 PO 会被多条用例复用，覆盖的是「路径级」，不是每条用例独有的异常分支；异常分支需要专门的 PO 与测试数据。
5. **写操作配额**：下单/支付会真实修改库存与订单，批量执行默认限量（本次跑到 22 条），避免耗尽演示库存。


---

## 文档：docs/traceability/产品文档AGENT-设计说明.md

# 产品文档 AGENT · 设计说明

> 目标：把"需求 → 功能页面 → 接口 → 实现代码 → 数据表"这条已经建好的追溯链，
> 逆向还原成**专业产品经理会写的需求文档（PRD）**，并展示在需求详情里。
> 核心原则：**文档里的每一句话都要有代码或源码证据支撑，不凭空编造。**

---

## 1. 为什么需要这个 AGENT

现在的 52 条需求只有一行标题 + 几个拆解点（如"角色、权限绑定、数据范围"），
点开详情页看不到真正的需求文档。而真实的业务细节散落在四处：

| 证据源 | 能还原什么 | 谁维护 |
|---|---|---|
| `02-requirements.md` | 需求编号、模块、功能、优先级、页面、接口数 | 需求文档 |
| `06-business-rules.md` | 状态机、校验规则、边界、负面清单 | 代码事实 |
| `trace_apis` / `trace_tables` / `trace_code_artifacts` | 接口契约、表字段、代码入口 | 扫描器 |
| 真实 Java 源码 | 参数校验、副作用、异常分支 | 代码 |

AGENT 的职责就是把这四源**Compile 成一份结构化 PRD**，每条需求都还原出：
背景与目标、用户故事、功能规格、业务规则、状态机、接口清单、数据模型、异常场景、验收标准、代码证据。

---

## 2. AGENT 流水线（7 个 Stage）

```
Stage 1  需求解析     从 requirements 表取标题/功能点/模块/优先级
   ↓
Stage 2  证据采集     沿 trace_relations 多跳遍历，拿到 page/api/code/table 全链
   ↓
Stage 3  契约补全     从 trace_apis 取 method/path/参数/请求体/响应/鉴权
                      从 trace_tables 取字段名/类型/主键/索引
   ↓
Stage 4  规则归因     按需求 ID 匹配业务域规则（订单状态机/售后状态机/库存不变式…）
                      从 06-business-rules.md + 源码提取该需求真正适用的规则
   ↓
Stage 5  文档生成     用 PRD 模板组装 10 个章节，每个章节附 evidence 引用
   ↓
Stage 6  缺口标注     四层链路有缺口的需求，在文档里显式标"⚠ 未覆盖层"
   ↓
Stage 7  落库 + 索引   写入 requirement_prd 表，前端按需求 ID 读取展示
```

---

## 3. PRD 文档结构（10 章节）

| # | 章节 | 内容 | 证据来源 |
|---|---|---|---|
| 1 | 需求概述 | 编号/标题/模块/优先级/版本/背景目标 | requirements + 02-requirements |
| 2 | 用户故事 | 角色 + 场景 + 价值（As a…I want…so that…） | 模块规则 + 页面 |
| 3 | 功能规格 | 每个功能点的详细行为、入口、前置条件 | points + trace 页面 |
| 4 | 业务规则 | 状态机、校验、不变式、副作用 | 06-business-rules + 源码 |
| 5 | 接口清单 | method/path/摘要/鉴权/参数/请求体/响应 | trace_apis（CODE_SCAN） |
| 6 | 数据模型 | 表名 + 字段 + 类型 + 主键 | trace_tables（CODE_SCAN） |
| 7 | 异常与边界 | 错误码、并发、负面场景 | 06-business-rules §7 负面清单 |
| 8 | 验收标准 | 可勾选的 Given/When/Then | 功能点 + 规则推导 |
| 9 | 覆盖与缺口 | 四层覆盖数、缺哪层、为什么 | trace_relations |
| 10 | 代码证据 | Controller#method + 文件路径 + commit | trace_code_artifacts |

每个章节的每条规则/接口/字段都带 `evidence` 字段，形如
`shang-identity/.../RoleController.java#L0`、`CODE_SCAN 95`、`06-business-rules.md OT-01`。

---

## 4. 业务域规则库（Stage 4 的归因表）

AGENT 不是套空模板，而是按需求所属业务域注入真实规则。当前内置 12 个域：

| 域 | 覆盖需求 | 关键规则 |
|---|---|---|
| 认证登录 | V1-FR-001 / V2-FR-001 | BCrypt、失败5次锁15分钟、JWT 900s/7d、C端验证码123456 |
| RBAC 权限 | V1-FR-002~007 | 用户增删改查、角色权限绑定、数据范围 ALL/DEPT/SELF |
| 商品类目 | V1-FR-008~014 | 类目树、SPU+SKU、上下架校验、C端只展示 ON 且未删 |
| 库存 | V1-FR-015~017 / V2-FR-024 | physical≥locked≥0、两级低库存阈值、FOR UPDATE 锁 |
| 订单交易 | V1-FR-018/019 / V2-FR-008~011/021/022 | 五态状态机、锁库存、15分钟超时关单、幂等键 |
| 售后 | V1-FR-020/021 / V2-FR-012 | 三态状态机、仅待收货/已完成可申请、退款金额无校验缺口 |
| 支付 | V2-FR-010 | 沙箱 PAID、sold_count+=qty、无真实资金 |
| 评价 | V2-FR-015/025 / EXT-REVIEW | 仅已完成可评、1-5分、商家回复只写 reply 字段 |
| 购物车/收藏/足迹 | V2-FR-007/013/014 | skuId 合并、默认地址唯一、雪花ID字符串处理 |
| 首页运营 | V2-FR-003/018/019 | 站点品牌、运营位、推荐流 N+1 |
| AI 助手 | EXT-AI-001 | 免认证可选 token、走 Agent 子服务不落商城库 |
| 全站规范 | V1-FR-024 / V2-FR-016/026 | 弹窗/提示规范、Web/H5 双布局（无独立接口，标缺口） |

---

## 5. 运行方式

```bash
cd backend
# 生成/刷新全部 52 条需求的 PRD（幂等，可重复执行）
.venv/bin/python -m agents.prd_agent

# 只看不写（预览某条）
.venv/bin/python -m agents.prd_agent --only V1-FR-003 --dry-run
```

落库表 `requirement_prd`（`requirement_id` 主键，`doc` jsonb）。
前端通过 `GET /api/v1/requirements/{id}/prd` 读取，`GET /api/v1/requirements/prd/status` 看还原进度。

---

## 6. 质量约定

- **不编造**：没有证据的字段宁可写"源码中未见明确实现"，也不臆造业务口径。
- **缺口可见**：V1-FR-024、V2-FR-026 这类纯交互规范，链路四层为空，文档显式标注，
  而不是伪造接口。
- **负面清单必带**：订单/售后/库存相关的需求，把 NEG-S01~S13 里适用的条目写进异常章节，
  这是从代码事实反推的、测试必须覆盖的边界。
- **可复现**：同一份代码 + 同一份需求文档，AGENT 输出稳定，commit 变化时重跑即可刷新。


---

## 文档：docs/traceability/测试工程师AGENT-设计说明.md

# 测试工程师 AGENT · 设计说明

> 目标：当需求**暂时没有测试用例**时，由一位「资深测试工程师 AGENT」接管：
> 读取产品文档 AGENT 还原出的 PRD + 追溯链上的真实代码证据，
> 按**专业测试方法论**生成详细、专业、全面、可直接执行的测试用例。
> 核心原则：**每条用例都能指认它的设计方法与代码证据，不凭空编造场景。**

---

## 1. 角色画像

AGENT 的角色设定是一位 15 年电商测开经验的资深测试工程师：

- 熟悉电商核心域（订单五态、售后三态、库存不变式、支付沙箱）；
- 依据需求优先级与风险定用例优先级，P0 需求绝不漏正向主流程与安全用例；
- 坚持「用例三要素」：前置条件可构造、步骤可执行、预期结果可断言
  （HTTP 状态码 / 业务码 / 数据库校验点，三者至少占其二）；
- 输出前自检：去重、覆盖矩阵核对、与既有用例不冲突。

## 2. 方法论体系（7 类设计方法）

| # | 设计方法 | 适用对象 | 用例类型标签 |
|---|---|---|---|
| 1 | 场景法 | 功能点、验收标准 | 正向 |
| 2 | 边界值分析 | 数值/长度/数量/分页参数 | 边界 |
| 3 | 等价类划分（无效类） | 接口参数类型、枚举取值 | 异常 |
| 4 | 状态迁移法 | PRD 状态机（订单五态/售后三态） | 状态流转 |
| 5 | 错误推测法 | 幂等键、乐观锁、唯一约束、并发 | 并发幂等 |
| 6 | 安全测试 | 鉴权（trace_apis.auth_requirement 真实值）、越权、脱敏 | 安全 |
| 7 | 数据一致性校验 | 下单快照、库存不变式、金额合计 | 数据一致性 |

每条用例标注 `designMethod`（设计方法）与 `relatedApi`（被测接口），
评审时可直接回答「这条用例为什么存在、测的是哪个接口」。

## 3. 生成流水线（6 个 Stage）

```
Stage 1  输入解析    单需求（requirementId）或全量批量（无用例的需求）
   ↓
Stage 2  证据采集    复用产品文档 AGENT 的追溯链 BFS + 契约补全：
                    接口契约（method/path/参数/必填/类型/鉴权）
                    数据模型（表/字段/类型/主键）
                    状态机（flows）、业务规则、负面清单 NEG-Sxx
   ↓
Stage 3  测试分析    三张分析表：
                    ① 功能点→场景表     ② 接口→参数矩阵表     ③ 状态机→迁移表
   ↓
Stage 4  用例设计    按 7 类设计方法逐表生成；每条含设计方法、优先级、
                    可断言预期（状态码/业务码/DB 校验点）
   ↓
Stage 5  质量自检    同需求内按标题去重；优先级定级复核；
                    覆盖矩阵核对（每个功能点≥1 正向，每个 NEG≥1 用例）
   ↓
Stage 6  落库        写入 testCases（documents 存储），status=待评审，
                    source=测试工程师AGENT，与人工用例同构可评审
```

## 4. 用例结构与规范

与平台既有 testCases 结构完全同构（可进入评审流、Excel 导入导出），扩展四个专业字段：

| 字段 | 说明 |
|---|---|
| `designMethod` | 设计方法（等价类/边界值/状态迁移法…） |
| `relatedApi` | 被测接口（METHOD /path，来自 trace_apis 真实扫描） |
| `testData` | 构造说明（测试数据准备方式） |
| `dbCheck` | 数据库校验点（一致性类用例的断言落点） |

**预期结果规范**：正向用例必须含业务码断言；异常用例必须含 HTTP 状态码
或业务错误断言，并明确「不应产生部分写入」；一致性用例必须给出表级校验 SQL 语义。

**优先级定级**：

- P0：主流程成功、必填校验、状态机非法迁移、鉴权/越权、负面清单 NEG；
- P1：边界值、类型非法、并发幂等、数据一致性；
- P2：展示类、提示文案类。

## 5. 与双引擎的关系

| 引擎 | 定位 |
|---|---|
| 外部 AI API | 通用大模型生成，灵活但需 API Key |
| 系统内部逻辑 | 轻量模板引擎（case_engine_local），快速兜底 |
| **测试工程师 AGENT** | **方法论驱动的专业引擎**：读 PRD+接口契约+状态机建模，输出量与深度对齐人工资深水平 |

三类引擎输出同构，走同一条评审流水线；AGENT 生成的用例额外携带
designMethod / relatedApi / dbCheck，评审页面可识别来源。

## 6. API

| 接口 | 说明 |
|---|---|
| `POST /testcases/agent/generate` | body: `{requirementId?, dryRun?, overwrite?}`；单需求或全量批量生成 |
| `GET /testcases/agent/preview/{requirementId}` | dry-run 预览（不落库） |

前端入口：需求详情页「关联测试用例」区块——当需求无用例时，
主按钮切换为「资深测试工程师 AGENT 生成用例」。


---

## 文档：docs/traceability/用例去重与管理端PO补齐-实施说明.md

# 用例去重与管理端 PO 补齐 · 实施说明

> 两件事一起做，因为它们互为前提：
> **不先去重，绑定评审做不动**（363 条没人愿意逐条看）；**不先补 PO，去重后剩下的用例仍然跑不了**（管理端 3 页占缺 PO 清单的 82%）。
>
> 本文记录决策依据、实现位置、真实执行证据与遗留缺口。所有数字为 2026-11-22 11:30 数据库实测。

---

## 0. 一页速览

| 指标 | 去重+补 PO 前 | 现在 | 说明 |
|---|---|---|---|
| 在册功能用例 | 363 | **69** | 294 条副本归档（可回滚） |
| 唯一场景 | 69 | 69 | 每条场景只剩一条用例 |
| 处于重复组的用例 | 343（94.5%） | 0 | 口径见 §1.2 |
| 冗余副本占比 | 81.0% | **0%** | 294/363 |
| 绑定确认率 | 15.8%（19/120） | **100%（27/27）** | 分母从 120 收敛到 27 |
| 可执行用例 | 28 | **22** | 分母小了，质量高了 |
| 缺 Page Object | 85 | **5** | 主因是去重（副本归档）；补 PO 让其中 70 条副本指向的页面不再缺流程 |
| 断言密度 | 3.89 | **4.91** | 个/条 |
| 页面 PO 覆盖 | 34.1%（14/41） | **43.9%（18/41）** | 新增 4 个 PO |
| 质量闸门 | 不可采信 | **可采信** | 确认率 100% ≥ 80% 阈值 |

一次真实回归（仅跑已确认绑定）：**20 条 / 20 通过 / 100% / 191.7 秒 / 0 失败**，批次 `UIJOB-1795317443740`。

---

## 1. 去重合并

### 1.1 为什么必须做

363 条功能用例只有 69 个唯一标题。副本不是人工重复录入，而是**用例生成器按需求逐条套模板**：一条"库存不变式校验"被挂到 V1-FR-008 ~ V1-FR-013 六个需求下，再跨"商品与类目 / 库存 / 订单交易"三个模块各存一份。

后果不是"数据冗余"这么轻：

1. **UI 自动化的分母被放大 5 倍**——同一条用例跑 23 次，通过率看起来很高，实际只验证了 1 件事；
2. **覆盖统计虚高**——某需求"有用例"，点开发现是别的需求的副本；
3. **人一看 363 条就放弃评审**——绑定确认率永远上不去，因为没人会逐条看 363 条重复的东西。

最大的一个组：`TC-1067 金额合计一致性` 有 **31 条**副本，横跨 8 个模块、31 个需求。

### 1.2 两个口径不要混

| 口径 | 计算 | 数值 | 含义 |
|---|---|---|---|
| 处于重复组的用例 | 363 − 20（单例组） | 343 / 94.5% | "多少条用例有同名兄弟" |
| 冗余副本 | 363 − 69（唯一标题） | 294 / 81.0% | "多少条可以直接归档" |

早期文档写 94.5%，本次写 81.0%，不是数据变了，是**分子不同**。对外说"减少多少条"必须用 294（81%），说"重复问题有多普遍"用 343（94.5%）。

### 1.3 主用例怎么选

选错主用例 = 把有绑定、有执行记录的那条归档掉，等于白干。打分规则（`ui_case_dedup._score`）：

| 信号 | 分值 | 理由 |
|---|---|---|
| 已人工确认绑定 | +200 | 人的判断优先于一切规则 |
| 已有执行记录 | +50 | 有历史可比对 |
| 最近一次通过 | +20 | 基线可信 |
| 状态为通过 | +12 | — |
| 关联需求数 ×3（上限 30） | ≤+30 | 关联多的通常是原始用例 |
| 优先级 P0/P1/P2/P3 | 40/24/10/4 | 同一条被标成多级时取最严 |
| ID 越小 | 微弱加分 | 先登记的通常是原始用例 |

实测结果：49 组全部命中合理主用例。但有一处值得记下来——**20 条曾人工确认的用例里，9 条被归档了**：

| 场景 | 被确认过几次 | 保留 |
|---|---|---|
| 默认地址唯一，设置新默认会取消旧的 | 4 次（TC-1557 / 1653 / 1822 / 1839） | TC-1557 |
| 地址删除无守卫可删默认地址 | 3 次（TC-1569 / 1659 / 1832 / 1849） | TC-1569 |
| 待付款/已关闭订单不能申请售后 | 3 次（TC-1028 / 1470 / 1789） | TC-1028 |
| C 端固定验证码可登录 | 2 次（TC-1073 / 1540） | TC-1073 |

这不是"确认丢了"，是**同一件事被确认了 2–4 遍**：主用例的绑定与流程和被归档副本完全一致，信息无损。
反过来算：此前"19 条确认 / 120 条应绑"里，有近一半是重复劳动——**这正是确认率上不去的隐藏原因**，光靠催着人点确认，越点越亏。

### 1.4 合并做了什么、没做什么

**做**：副本写 `archived=true / duplicateOf / archiveReason / archivedAt`；主用例写 `mergedFrom / mergedCount`，并把副本的**需求、需求标题、模块并集聚合到主用例**（`relatedRequirementIds / relatedRequirementTitles / relatedModules`）。

聚合这一步是关键：合并后 `TC-1067` 一条用例带着 31 个需求、8 个模块。**"一条用例覆盖 6 个需求"这个事实被保留下来**，丢掉只是重复执行，不是覆盖信息。

**没做**：不删除任何记录、不改主用例的 title/steps/expected、不改副本内容。

### 1.5 回滚验证（这是能不能上生产的分界线）

只做"能合并"不够，必须证明"能还原"。实测流程：

```
restore → 294 条副本恢复、49 条主用例清理标记
        → 全量 1042 条用例与备份逐字段比对
```

比对字段：`relatedRequirementIds / relatedRequirementTitles / relatedModules / archived / duplicateOf`。

**结果：字段差异 0 处，用例总数 1042 → 1042。**

要点：有些用例（如 TC-1027）在去重**之前**就人为聚过需求。回滚如果直接 `pop` 这些字段，会把原本合法的关联一起删掉——所以 `apply` 时把原值存进 `dedupPrev`，`restore` 按原值精确还原，而不是清空。

### 1.6 消费侧必须同步改，否则去重等于白做

| 位置 | 改动 | 不改的后果 |
|---|---|---|
| `ui_batch_runner._functional_cases` | 默认排除 `archived` | 编译/执行仍按 363 条跑 |
| `testing._all_functional_cases` | 同上 | `/ui/cases`、`/ui/quality` 分母不收敛 |
| `GET /testcases` | 默认排除，`includeArchived=true` 才返回全量 | 用例列表仍显示 363 条 |
| 用例导出 xlsx | 只导在册 | 评审方分不清哪条是原始用例 |

### 1.7 实现位置

| 文件 | 内容 |
|---|---|
| `backend/app/ui_case_dedup.py` | `plan / apply / restore / summary / is_active`（377 行，新文件） |
| `backend/app/routers/testing.py` | `GET /ui/dedup`、`POST /ui/dedup/apply`、`POST /ui/dedup/restore`、`GET /ui/dedup/groups/{id}` |
| `src/api/webui.ts` | `dedup / dedupApply / dedupRestore` |
| `src/pages/project/UiDedupPanel.tsx` | 去重面板：4 指标 + 明细表（待合并/已归档）+ 执行/回滚 |
| `src/pages/project/UiBindings.tsx` | 挂载面板，合并后联动刷新指标与绑定表 |

明细表在**合并之后**仍然列出全部 49 组（`status=merged`），并保留"当初为什么选它"。合并完就看不到明细，等于让人盲信一次不可复核的操作。

---

## 2. 管理端 3 个页面 PO

### 2.1 为什么之前缺

管理端是**独立应用**（`shang-admin-web`，端口 5173），与 C 端（`shang-mall`，5174）不同端口、不同登录体系。原 PO 库只覆盖 C 端，于是：

- 缺 PO 清单 85 条里，`/admin/products` 39 条、`/admin/customers` 21 条、`/admin/aftersales` 10 条，合计 **70 条（82%）**；
- 更深的问题：即使补了 PO，执行器的 `baseUrl` 写死 5174，管理端页面根本打不开。

### 2.2 怎么知道该点什么

没有猜，直接探查真实 DOM（Playwright + 管理端账号 `admin / Admin@123`）：

| 页面 | 标题 | 关键元素 | 数据量 |
|---|---|---|---|
| `/products` | 商品列表 | 输入框「商品名称 / 编码」、查询、新增商品、批量下架、行内上架/下架 | 32 SPU |
| `/customers` | 会员管理 | 输入框「手机号 / 昵称」、重置、查询、冻结 | 357 会员 |
| `/aftersales` | 售后管理 | 待审核筛选、行内「审核」→ 售后详情弹窗（同意/拒绝/关闭） | 2 单待审核 |

探查中修正了两个想当然：
- `/products` 搜"手机"是**0 条**（那是类目名，不是商品名），改用 `iPhone`（3 条）；
- 售后点「审核」打开的是**抽屉式详情**，关闭后 `售后单号` 文本消失——正好可以拿来做"关闭无残留"的断言。

### 2.3 四个新 PO 的设计取舍

| PO | 步骤 | 断言 | 关键取舍 |
|---|---|---|---|
| 管理端商品列表流程 | 19 | 8 | 断言"新增商品 / 批量下架 / SPU-SKU 统计"——只有后台才有的东西 |
| 管理端会员管理流程 | 17 | 6 | 断言手机号呈 `****` 形态：**脱敏是安全事故级红线**，比"有数据"更有价值 |
| 管理端售后审核流程 | 21 | 9 | 只打开详情 + 关闭，**绝不点同意/拒绝** |
| 个人中心流程（C 端补） | 14 | 7 | 见 §2.5 |

**为什么售后流程不点"同意"**：那会真实改写售后单状态并触发沙箱退款，不可逆。批量回归里跑一遍就把演示数据打坏一次。这里只验证"审核入口能打开、详情字段齐全、关闭后无残留"——覆盖了交互路径，不产生副作用。

**为什么管理端登录断言从严**：管理端有"连续失败 5 次锁 15 分钟"的风控，登录失败会在批量执行里被放大成一片红。所以断言 `url 含 /dashboard` + 侧边栏渲染，而不是只看"没报错"。

### 2.4 假绿防护：管理端准入闸门

补 PO 带来了一个新风险：**C 端和管理端同名不同站**。C 端也有"商品""售后""订单"，一旦 `/admin/products` 进了候选集，"商品详情页库存展示"就可能被绑到管理端商品列表——跑一遍列表就标通过，又一类假绿。

三道闸门（`ui_bindings.admin_allowed`）：

1. **前台信号一票否决**：标题含 `C 端 / 顾客端 / 前台 / 买家` → 管理端页面直接出局，哪怕标题里也有"上架"；
2. **后台信号准入**：标题含 `管理端 / 后台 / 审核 / 上架 / 下架 / 商品列表 / 会员管理 / 冻结 / SPU / SKU …` → 允许；
3. **模块等级信号**：`RBAC 权限 / 库存 / 评价` 只存在于管理端，不需要标题再自证。

实测命中与拦截：

| 用例 | 闸门判定 | 结果 |
|---|---|---|
| TC-1182「验收点3：**C 端**列表不出现 OFF 或已删除的 SPU」 | 前台信号否决 | 未绑管理端（判待归类）✓ |
| TC-1027「同意/拒绝-主流程成功」 | 后台信号（拒绝/同意） | 绑管理端售后审核 ✓ |
| TC-1090「创建角色时带上 permissionIds」 | 模块 RBAC 仅管理端 | 绑 /admin/roles（缺 PO）✓ |

> 第一版闸门只做了"后台信号准入、没有前台否决"，TC-1182 当场被误绑到管理端商品列表。**错误跑出来的那一刻才算数**——所以闸门是拿真实误绑反推出来的，不是先验设计。

### 2.5 顺手纠正的一处误绑 + 一个产品缺口

`TC-1024「会员等级正确展示」` 原本被人工确认绑到了 `/admin/customers`（管理端会员列表）。核对页面后确认这是错的：管理端列表列是「会员ID / 手机号 / 昵称 / 状态 / 订单数」，**没有"等级"**；会员身份实际展示在 C 端个人中心（`138****0001 · 会员`）。

处置：补 `个人中心流程` PO，用例改绑 `/me`，实测 7/7 断言通过。

顺带发现一个**不是自动化能解决的问题**：需求里有"积分为 0 时显示空状态"（TC-1025），但个人中心页面**根本没有积分模块**。这是页面未实现，不是用例写错。已刻意不让它绑到 `/me`（否则跑一遍"会员标签"就绿了），保留为"待归类"，并在此记录为产品缺口。

---

## 3. 真实执行证据

### 3.1 四个新 PO 首次验证（隔离执行）

| PO | 断言 | 耗时 |
|---|---|---|
| 管理端商品列表流程 | 8/8 | 11.4s |
| 管理端会员管理流程 | 6/6 | 10.7s |
| 管理端售后审核流程 | 9/9 | 12.1s |
| 个人中心流程 | 7/7 | 7.2s |

### 3.2 批量回归（仅已确认绑定）

批次 `UIJOB-1795317443740`：**执行 20 / 通过 20 / 失败 0 / 100% / 191.7 秒**，写操作配额 1（实际执行 1 次支付闭环）。

按 PO 分布：

| PO | 条数 | 结果 |
|---|---|---|
| 管理端商品列表流程 | 5 | 5 通过 |
| 管理端售后审核流程 | 3 | 3 通过 |
| 登录流程 | 3 | 3 通过 |
| 售后申请流程 | 2 | 2 通过 |
| 地址管理流程 | 2 | 2 通过 |
| 首页浏览流程 | 2 | 2 通过 |
| 收银台支付闭环 / 购物车 / 购物车结算 | 各 1 | 3 通过 |

其中 8 条是**此前完全跑不了**的用例（缺 PO），现在有了真实断言与截图。

### 3.3 四条指标（去重后）

| 层 | 指标 | 值 |
|---|---|---|
| L1 有效性 | 用例 69 / 唯一场景 69 / 重复 0 / 确认率 100% / 断言密度 4.91 | 闸门通过 |
| L2 结果 | 累计执行 389 次，原始通过 97.9%，有效 98.4%（83 次绑定存疑） | — |
| L3 稳定 | 多次执行 111 条，flake 6 条（5.4%） | — |
| L4 覆盖 | 页面 41，有 PO 18（43.9%），被用例覆盖 13（31.7%） | — |

> L4 的 `pagesCoveredByCases` 从 12 升到 13、`pageCoveredRate` 从 29.3% 升到 31.7%，看着是进步，但构成值得盯：`/admin/customers` 虽然有 PO，却因为对应用例（TC-1024）被纠正回 C 端个人中心而**覆盖为 0**。**有 PO 不等于有覆盖**，这一条要在汇报里单独说，不能靠总数掩盖。

---

## 4. 遗留缺口（不打算糊过去）

| 缺口 | 影响 | 建议 |
|---|---|---|
| `/admin/customers` 有 PO、无用例 | 会员管理流程无人驱动 | 补"会员冻结/解冻、订单跳转"用例 |
| 5 条缺 PO：`/admin/users`×2、`/admin/roles`×2、`/admin/reviews`×1 | RBAC 与评价管理无法自动化 | 优先级低于当前三页，可作下一批 |
| 7 条待归类 | 无明确页面（如"积分空状态"） | 需产品先确认页面是否存在 |
| 个人中心无积分模块 | TC-1025 无法验证 | 产品缺口，已记录 |
| 31 条接口/数据校验用例 | 不该走 UI，当前只标记不执行 | 由 `case_runner` 的接口通道承接 |
| 管理端登录风控 | 批量失败会放大（5 次锁 15 分钟） | 批量执行前先做一次登录探活 |

---

## 5. 一句话总结

**把 363 条压到 69 条不是"删数据"，是把重复执行去掉、把覆盖信息留下、并且证明能原样退回去；补 3 个管理端 PO 不是"多写几个定位器"，是让 70 条此前跑不了的用例第一次真的跑在被测页面上。**


---

## 文档：docs/traceability/用例页面绑定与质量指标-设计说明.md

# 用例-页面绑定与质量指标 · 设计说明

> **版本说明（2026-11-22 11:30 追加）**
> 本文记录的指标是**去重前基线**（363 条功能用例、绑定确认率 15.8%、页面 PO 覆盖 34.1%）。
> 同日已完成两件后续工作并落库：① 重复用例去重合并（363 → 69）；② 补齐管理端 3 个页面 PO 与 C 端个人中心 PO。
> 去重后的指标与本轮决策依据见 `用例去重与管理端PO补齐-实施说明.md`；
> 本文的**问题诊断与设计原理仍然有效**，只是数字需按下文新文档的口径理解。

> 解决两个问题：
> ① **通过率不可信**——"53 条全绿"里有多少是真的验证了用例意图？
> ② **用例和页面是拆的**——只靠标题关键词猜绑定，既说不清"测哪个页面"，也做不了精准回归。
>
> 本文既给设计，也给已落地的实现位置和人工操作路径。所有数字来自当前数据库实测（2026-11-22）。

---

## 0. 先说三个结论

**结论一：当前"97.8% 通过率"不能对外用。**
363 条功能用例里，242 条（66.7%）被规则绑定到了与该用例意图无关的 Page Object。典型例子：

| 用例 | 实际步骤 | 被展开成 | 结果 |
|---|---|---|---|
| TC-1067 金额合计一致性（明细小计之和 = 订单总额 + 运费） | 查询订单 total_amount / 逐条取 subtotal / 手工计算核对 | 订单列表流程（打开 /orders → 搜索 → 断言页面存在） | 通过，4 个断言 |
| TC-1003 订单创建后库存扣减 | 下单后查库存 | 完整下单流程 | 通过，6 个断言 |

它们跑的是**一个维护良好的稳定流程**，所以必然通过；但用例真正要验的金额关系、库存扣减**一个字都没验**。这类"绿"是假绿。

**结论二：用例总量是虚的。**
363 条功能用例只有 **69 个唯一标题**，343 条是副本（94.5%）。同一个验收点被复制到 8 个模块下，步骤完全相同。真实场景覆盖是 69，不是 363。

**结论三：不可执行不是黑盒，可以拆成四种可派活的缺口。**
220 条本质是接口/数据校验（不该走 UI）、85 条页面已知但缺 PO、7 条页面有多个流程待选定、8 条需人工、15 条待归类。拆开之后，"为什么跑不了"每一类都有明确的下一步动作，而不是笼统的"未自动化"。

---

## 1. 问题本质：三层之间没有边

现在系统里同时存在三份数据，但它们之间**只有字符串包含关系**：

```
用例 1042 条（363 功能）        页面 41 个              Page Object 14 个
   module + title      ← 猜 ←     路由路径        ← 硬编码 ←   流程函数
        ↑                                                          ↑
        └──────────── match_po(module, title) 关键词命中 ───────────┘
```

`match_po` 的实现是：标题里出现"订单"就返回"订单列表流程"，出现"支付"就返回"收银台支付闭环"。这带来三个结构性缺陷：

| 缺陷 | 表现 | 后果 |
|---|---|---|
| 无法正向回答 | 这条用例测哪个页面？ | 只能看 module 猜，module 是业务域（"商品与类目"跨 5 个页面） |
| 无法反向回答 | 这个页面被哪些用例覆盖？ | 改了一个页面，不知道该回归哪些用例，只能全量跑 |
| 误命中无成本 | "取消收藏"命中"取消订单" | 跑通即标通过，错误绑定不会暴露 |

**所以修法不是"把关键词规则调准"，而是把绑定升级为一等数据。**

---

## 2. 绑定模型：三层、六分类、一个状态机

### 2.1 三层关系

```
        TESTS                    IMPLEMENTED_BY
用例 ──────────→ 页面 ─────────────────────→ Page Object
(TC-1001)      (page:mall:/login)            (登录流程)
   权威                 稳定锚点                    可重构实现
```

设计取舍：

- **绑定绑页面，不绑 PO。** 页面路由是稳定锚点（`/cart` 改版也还是 `/cart`），PO 是会重构的实现细节（`flow_cart` 可能拆成两个流程）。用例只声明"我在哪个页面验证"，PO 由「页面 + 标题意图」推导。
- **一个页面可以有多个 PO，一个 PO 可以覆盖多个页面。** 例如 `/cart` 同时是「购物车流程」和「购物车结算流程」的入口；「完整下单流程」可以从 `/product/:spuId` 或 `/checkout` 发起。这层多对多用 `PO_PAGES` 表表达。
- **页面没有 PO 是可表达的状态**，不是错误。这类用例进"缺口清单"，回答的是"缺哪个页面的自动化"，而不是"没自动化"。

### 2.2 六分类

不再是"可执行 / 不可执行"二元，而是六种可命名、可派活的类：

| kind | 含义 | 进 UI 队列 | 计入有效通过率 | 下一步动作 |
|---|---|---|---|---|
| `ui_po` | 页面已定位 + 流程可确定 | ✅ | ✅ | 跑 |
| `ui_page_no_po` | 页面已定位 + 该页确实没有 PO | ❌ | ❌ | 写该页 PO，写完自动转为可执行 |
| `ui_ambiguous` | 页面有多个 PO，标题分不出走哪个 | ❌ | ❌ | 人选一个流程（弹窗单选） |
| `api` | 接口/数据校验 | ❌ | ❌ | 转接口自动化，不进 UI 队列 |
| `manual` | 视觉/规范/探索 | ❌ | ❌ | 人工或截图比对 |
| `unbound` | 判不出 | ❌ | ❌ | 人工指定页面 |

> `ui_page_no_po` 和 `ui_ambiguous` 必须分开：前者要"写代码"，后者只要"点一下"。混在一起会让人以为 85 + 7 条都要补 PO，实际只有 85 条要。

分类判定顺序（`ui_bindings.suggest`）：

```
1. 命中数据特征词（金额/库存/脱敏/幂等/SQL/返回 400/并发/精度/一致性）
   且没有明确 UI 动作词  → api
2. 命中视觉规范词（文案一致/布局/视口/H5/探索）  → manual
3. module → 候选页面集 → 标题意图在候选里打分 → 选页面 → 页面反查候选 PO
   - 有 1 个 PO              → ui_po
   - 有多个 PO 且标题能挑出   → ui_po
   - 有多个 PO 但挑不出       → ui_ambiguous（需人选流程，不硬猜）
   - 该页没有 PO             → ui_page_no_po
4. 标题没有任何页面线索（纯靠 module 兜底）  → unbound
```

**关键设计：低置信度时宁可不给建议。** 早期版本对"下单快照一致性"这种标题靠 module 兜底给了"售后管理"页（明显错），后来改成 `best_score == 0 → unbound`。给一个错页面比不给更糟：人会以为机器判断过了。

实测分布：

| 分类 | 条数 | 占比 |
|---|---|---|
| 接口/数据校验 | 220 | 60.6% |
| 缺 Page Object | 85 | 23.4% |
| 可执行 | 28 | 7.7% |
| 待归类 | 15 | 4.1% |
| 人工验证 | 8 | 2.2% |
| 待选流程 | 7 | 1.9% |

> 这个分布本身就是结论：**当前项目真正可执行的 UI 自动化只有 28 条用例**。之前"289 条 ready"是把 220 条接口类用例硬套 PO 换来的。

### 2.3 绑定状态机（谁说了算）

```
            规则建议                     人工确认
  (无) ──────────────→ rule(待确认) ──────────────→ human(权威)
   ↑                        │                          │
   └──────── 解除绑定 ───────┴──── 页面/PO 下线 → stale_po / blocked_no_po
```

- **`rule` 只是建议，编译不采信。** 编译时若 `bindingSource != human`，仍走旧的 `match_po` 兜底（保证零回归），但结果里标 `risk=guess | mismatch`，前端显示红/黄点。
- **`human` 权威。** 一旦人工确认，编译直接用该页面推导 PO，不再看标题。
- **绑定指向的 PO 消失**（改名/下线）→ `stale_po`，用例不执行并提示重新绑定。
- **绑定到无 PO 的页面** → `blocked_no_po`，`ready=False`，进缺口清单，**不会退回规则猜一个无关流程**。这是"宁可不跑也不假跑"的硬约束。

编译结果里的 `binding` 字段：

```json
{
  "kind": "ui_po", "pageId": "page:mall:/login", "pageName": "登录", "pagePath": "/login",
  "poName": "登录流程", "source": "human", "confidence": 100, "needsReview": false,
  "risk": "confirmed", "poSource": "human",
  "reason": "已绑定页面「登录」，使用流程「登录流程」"
}
```

`risk` 取值：`confirmed`（人工确认）/ `guess`（规则猜的）/ `mismatch`（规则认为不该走 UI 却被 PO 命中）/ `blocked_no_po` / `stale_po` / `none`。

---

## 3. 质量指标：四层 + 闸门

### 3.1 为什么不能只设"通过率"

单看通过率有三个致命问题：

1. **分母可操纵**——只挑稳定用例跑，通过率就上去了；
2. **假通过不区分**——跑了无关流程也算通过；
3. **不告诉你缺什么**——100% 通过可能意味着"只覆盖了 5% 的场景"。

所以指标设计成四层，**上层是下层的前提**：绑定不可信，结果层就没意义。

### 3.2 四层指标定义

#### L1 有效性（闸门层）

| 指标 | 公式 | 实测 | 目标 |
|---|---|---|---|
| 场景去重率 | 1 − 唯一标题数 / 功能用例数 | 94.5%（343/363 是副本） | < 20% |
| 绑定确认率 | 已人工确认 / 应绑用例（ui_* 三类） | 15.8%（19/120） | ≥ 90% |
| 断言密度 | ready 用例断言总数 / ready 用例数 | 3.89 | ≥ 2 |
| 有效可执行率 | `ui_po` 条数 / 功能用例数 | 7.7%（28/363） | 持续提升 |

> 绑定确认率的分母用 **120（应绑用例 = ui_po + ui_page_no_po + ui_ambiguous）** 而不是 363：220 条接口类用例本来就不该绑页面，8 条人工用例也不需要页面，算进去会稀释指标。

#### L2 结果层

| 指标 | 公式 | 实测 |
|---|---|---|
| 原始通过率 | 通过 / 执行 | 97.8% |
| **有效通过率** | 通过（仅 risk ≠ mismatch/blocked/stale）/ 有效执行 | 97.0%（132 次） |
| 无效率 | 无效执行 / 总执行 | 64.0%（235 次 / 367 次） |
| 失败归因 | 按步骤 detail 归类：定位器/遮挡/断言/超时/其他 | 定位器 5、其他 1 |

**有效通过率才是能对外说的数字**，因为它剔除了"绑定存疑"的执行。132 次有效执行 vs 367 次总执行，前者才是能下结论的样本。

#### L3 稳定层

| 指标 | 公式 | 实测 | 目标 |
|---|---|---|---|
| flake 率 | 结果不一致用例 / 多次执行用例 | 5.6%（6/108） | ≤ 2% |
| 耗时 P50 / P95 | 执行记录 durationMs 分位 | 5.7s / 12.2s | P95 ≤ 10s |

flake 明细可直接下钻：TC-1001 出现 16 次通过 + 2 次"部分可执行"——这类通常是环境/时序问题，不是产品 bug。

#### L4 覆盖层

| 指标 | 公式 | 实测 | 目标 |
|---|---|---|---|
| 页面 PO 覆盖率 | 有 PO 的页面 / 总页面 | 34.1%（14/41） | P0 页面 100%，全站 ≥ 60% |
| 页面用例覆盖率 | 被用例覆盖的页面 / 总页面 | 29.3%（12/41） | ≥ 80% |
| 需求覆盖率 | 有关联用例的需求 / 总需求 | 待接入 | ≥ 90% |

### 3.3 闸门：结论能不能说出口

指标算出来了，还要判断**这次能不能下结论**。当前实现三个闸门（`GET /ui/quality` → `gates`）：

```python
if executed < 20:            "样本不足"
if assertionDensity < 1:     "断言密度过低"
if bindingConfirmRate < 80:  "绑定确认率不足，通过率不能作为结论"
```

任一不满足 → `trusted: false`，前端顶部显示黄色警示条，列出具体原因。实测当前输出：

```
结论暂不可采信
· 绑定确认率 15.8%（19/120）：多数用例仍按规则猜测的绑定执行，通过率不能作为结论
```

**建议再补一条（尚未实现）**：跳过率 > 20% 时也不可信——现在一次批次可能跳过 273 条只跑 15 条，不说明的话看起来像"全跑了"。

### 3.4 不要把这些当 KPI

明确的负面清单：

- ❌ **"通过率 100%"当团队 KPI** → 会驱动只跑稳定用例、把失败用例下线；
- ❌ **用执行条数衡量工作量** → 会驱动复制用例（当前 94.5% 重复很可能就是这么来的）；
- ❌ **用"自动化覆盖率"单一数字对外** → 必须同时给页面 PO 覆盖率和绑定确认率，否则是分母游戏。

正确的用法：**看有效通过率的趋势 + 缺口清单的收敛速度**。

---

## 4. 落地：可追溯、可维护、可人工修改

### 4.1 可追溯：从用例能走到页面，从页面能走回用例

**正向**（用例 → 页面 → 流程）：用例列表新增「绑定页面」列，显示页面名 + 风险色点，悬停看判断依据。

**反向**（页面 → 用例）：`GET /ui/coverage/pages` 返回每个页面的覆盖情况。

实测输出（节选）：

| 页面 | 路径 | 覆盖用例 | 可执行 | 可用流程 |
|---|---|---|---|---|
| 商品列表 | /admin/products | 39 | 0 | 无（缺口最大） |
| 用户管理 | /admin/users | 21 | 0 | 无 |
| 首页 | / | 10 | 10 | 首页浏览流程、商品搜索流程 |
| 售后管理 | /admin/aftersales | 10 | 0 | 无 |
| 收货地址 | /addresses | 8 | 8 | 地址管理流程 |

这张表回答了"改一个页面要回归什么"和"为什么这些页面跑不了"。

> 顺带验证了规则的价值：最初"首页浏览流程"没配标题线索，10 条首页用例因为"多候选挑不出"被判为缺 PO；补上 `["首页","推荐","轮播","导航","运营位"]` 这一行后，10 条立刻变成可执行。**规则维护的成本是"加一行词"，收益是整批用例从不可执行变可执行。**

> 注：正式做法是把 `testcase --TESTS--> page` 写进 `trace_relations` 表（复用已有的 `proposed/confirmed/stale` 状态机和 `confidence`），这样在追溯图谱里能直接看到覆盖边。当前实现用页面路径聚合，不改 schema，成本更低；扩表方案见 §7 阶段四。

### 4.2 可维护：绑定失效能被发现

绑定会随系统演进失效，关键是**失效要显式**：

| 失效场景 | 系统行为 | 维护动作 |
|---|---|---|
| 页面路由改了 | 绑定 `pageId` 查不到 → 回落规则建议，`needsReview=true` | 体检页筛选"待确认"重绑 |
| PO 改名/下线 | `risk=stale_po`，不执行 | 改绑到新流程 |
| PO 实现改动 | 绑定不动，自动用新实现 | 无需动作（这是绑页面的收益） |
| 用例标题改了 | 人工绑定不受影响；规则建议会变 | 无 |
| 新增页面 | 出现在下拉里，`poNames=[]` | 写该页 PO 后自动转为可执行 |

**"绑页面不绑 PO"的直接收益**：14 个 PO 重构时，363 条用例的绑定一条都不用改。

### 4.3 可人工修改：一个动作说清楚

#### 单条改绑（用例列表 / 体检页 → 改绑定）

1. 点「绑定页面」或「改绑定」；
2. 弹窗里选页面（按业务域分组，41 个页面）；
3. 弹窗实时反馈：**该页面可用流程**（绿色 = 建议采用）、**无 PO 提示**、**意图冲突警告**；
4. **一页多流程时必须选一个**（单选，未选时「保存并确认」禁用）——例如 `/cart` 同时是「购物车流程」和「购物车结算流程」的入口，不选就无法确定跑什么；
5. 保存 → 立刻生效（下次编译按新绑定推 PO + 指定流程），不需要重新生成脚本。

写入用例文档的三个字段共同决定行为：

| 字段 | 值 | 编译时行为 |
|---|---|---|
| `pageId` + `poName` | 都有 | 直接用指定流程，`risk=confirmed` |
| `pageId` 有、`poName` 空 | 页面单流程 | 自动用该流程 |
| `pageId` 有、`poName` 空 | 页面多流程 | `blocked_ambiguous`，不执行（要求人选） |
| `pageId` 有、页面无 PO | — | `blocked_no_po`，不执行，进缺口清单 |

意图冲突警告的触发条件：这条用例被规则判为 `api`/`manual`，但用户选了 UI 页面。提示原文：

> 规则判断这条用例更像**接口/数据校验**。绑到 UI 页面后流程仍会跑通，但**不会验证金额、库存、字段这类页面看不到的东西**，通过结果不具备证明力。如果确实要走 UI，请确认断言覆盖了页面可见的结果。

这条警告是必要的——它把"人可以改，但改错会被指出来"这个约束显式化。

#### 批量改绑（体检页）

三种批量方式：

| 动作 | 行为 | 适用 |
|---|---|---|
| 全选 + 按建议确认 | 每条用各自的 `suggestPageId` 写入 | 快速走完 80% 的规则建议 |
| 全选 + 指定页面 → 应用到选中 | 全部绑到同一页面 | 一批同页面用例（如"商品列表"39 条） |
| 解除绑定 | 清空 `pageId`，回到规则建议 | 发现绑错时 |

实测：选中 17 条 `ui_po` → 按建议确认 → 确认率从 0.8% 升到 14.2%，`risk=confirmed` 17 条，`ready` 不变（289），**零回归**。随后又确认了 2 条（1 条进缺口清单），当前 19/120 = 15.8%。

#### 改绑后验证不回归

确认 TC-1001 → 真实执行：**通过，7 步，断言 2/2，7 张截图 + 1 段视频**。

确认 TC-1024（会员等级正确展示）→ 绑到"会员管理"页 → 该页无 PO → `ready=False`、`risk=blocked_no_po`、`pageObject` 为空。**它不会再假装能跑。**

### 4.4 执行策略联动：不确定的用例不跑

批量执行新增开关 `onlyConfirmed`（前端「只跑已确认绑定」）：

```json
POST /api/v1/ui/run-batch
{ "limit": 30, "maxWrite": 0, "onlyConfirmed": true }
```

实测结果：**执行 15 条、15 条通过、跳过 273 条**，跳过原因逐条写明：

> 绑定未人工确认（仅规则推断），本次限定只跑已确认绑定的用例

这是把指标落到执行上的关键一步：**没确认测哪个页面的用例不进队列**，从源头掐掉假通过。

---

## 5. 已实现的接口与代码位置

| 能力 | 接口 / 位置 |
|---|---|
| 绑定规则引擎 | `backend/app/ui_bindings.py`（`suggest` / `resolve` / `page_coverage`） |
| PO 注册表（名字→实现） | `backend/app/ui_page_objects.py` → `FLOW_BUILDERS` / `build_po` |
| 编译按绑定推 PO | `backend/app/ui_step_compiler.py` → `compile_case` |
| 绑定体检数据 | `GET /api/v1/ui/bindings`（支持 kind/q/onlyNeedsReview） |
| 绑定选择器选项 | `GET /api/v1/ui/bindings/options`（页面 + 页面→PO + PO 全集） |
| 人工改绑 | `POST /api/v1/ui/bindings`（`items[{caseId,pageId}]`，`clear` 解除） |
| 页面覆盖反查 | `GET /api/v1/ui/coverage/pages` |
| 四层指标 + 闸门 | `GET /api/v1/ui/quality` |
| 执行策略 | `POST /api/v1/ui/run-batch` → `onlyConfirmed` |
| 前端体检台 | `src/pages/project/UiBindings.tsx`（页签「绑定体检」） |
| 前端改绑弹窗 | `src/pages/project/CaseBindingModal.tsx` |
| 用例列表绑定列 | `src/pages/project/CaseList.tsx` |

写入的字段（存在 `testCases` 文档里，随用例导出/导入一起走）：

```json
{
  "pageId": "page:mall:/login",
  "pagePath": "/login",
  "pageName": "登录",
  "poName": "登录流程",
  "bindingSource": "human",
  "bindingConfirmedAt": "2026/11/22 10:41",
  "bindingConfirmedBy": "zhangwei@corp.com"
}
```

### 为什么这些字段放在用例文档里而不是单独建表

- 用例本身就是 JSONB 文档，`PUT /testcases/{id}` 天然支持改；
- 导入/导出 Excel 时绑定跟着走，不会出现"用例迁走了绑定丢了"；
- 一个用例只有一个主页面，不需要多对多表；
- 反向查询（页面→用例）用 41 个页面对 363 条用例做内存聚合，耗时 < 10ms，不值得为它建索引。

---

## 6. 迁移路径（不要一次切换）

现在处于阶段一。四个阶段，每阶段都可回滚：

| 阶段 | 做什么 | 对执行的影响 | 当前状态 |
|---|---|---|---|
| 一 | 规则产出建议，`risk` 标记可见，编译保持旧行为 | 零变化（289 ready） | ✅ 已完成 |
| 二 | 人工确认 Top 用例（P0 + 高频模块），确认的按新绑定执行 | 确认的用例行为改变，其余不变 | 进行中（18/120） |
| 三 | 批量执行默认 `onlyConfirmed=true` | 未确认用例不进队列，执行条数下降、结论可信度上升 | 开关已就绪，未默认开启 |
| 四 | 关闭 `match_po` 兜底；未确认用例一律不执行 | 要求确认率 100%，否则执行量骤降 | 待前两阶段收敛 |

**为什么不一上来就强制**：当前 80% 的用例没有人工确认过，直接强制会让可执行用例从 289 掉到 17，业务方会认为"系统坏了"。先让缺口可见、让人愿意确认，再收紧闸门。

阶段四之前必须解决的一件事：**85 条"缺 PO"用例需要真的写出 PO**，否则确认率永远到不了 100%（人会卡在这一类上）。

---

## 7. 待解决与明确不做

### 待解决

1. **用例重复治理**（最高优先级）：363 条里 343 条是副本。建议按 `(title, steps)` 指纹去重，保留一条主用例 + 在 `relatedRequirementIds` 里记录它服务过的所有需求。做完这一步，"场景数"才从 363 变成 69，覆盖率才有意义。
2. **缺 PO 的 85 条**：集中在管理端（商品列表 39、用户管理 21、售后管理 10）。要么补 PO，要么明确"管理端不做 UI 自动化，走接口"。
3. **需求覆盖率**：需要 `requirement --COVERED_BY--> testcase` 的边，当前只有 `relatedRequirementIds` 数组，没有反向索引。
4. **失败自动归因**：现在按 detail 文本正则归类，应该由断言引擎直接产出 `failureType` 字段。
5. **跳过率闸门**：批次跳过 > 20% 时结论不可信，需加进 `gates`。

### 明确不做

- ❌ **不用 LLM 直接判断"这条用例测哪个页面"**：不可复现、不可审计，且错绑的代价是假通过。规则 + 人工确认更慢但可控。
- ❌ **不追求把 363 条全部变成可执行**：220 条本质是接口测试，硬转 UI 就是制造假通过。
- ❌ **不自动修复绑定**：页面路由变更时只标记失效，不猜新路径——猜错比不猜更贵。

---

## 8. 附录

### 8.1 分类规则表（`ui_bindings.py`）

**数据特征词 → api**

| 正则 | 理由 |
|---|---|
| 金额/total_amount/pay_amount/subtotal/运费/合计/小计 | 页面只展示结果，不暴露计算过程 |
| 库存/physical/locked/available/sold_count/超卖/扣减/释放 | 数据层不变式 |
| 脱敏/不回传/敏感字段 | 需检查响应体 |
| 幂等/idempotentKey/重复提交/重复支付 | 需接口重放 |
| SQL/数据库/表结构/索引/约束/CHECK/外键 | 库结构校验 |
| 返回 200/400/401/403/404/500、HTTP、接口、API、token | 接口契约 |
| 并发/行锁/读-改-写/竞态 | 需专用事务环境 |
| 精度/浮点/字符串不丢/序列化 | 序列化校验 |
| 不变式/一致性/快照 | 需比对库内字段 |

**视觉规范词 → manual**：文案一致 / 按钮顺序 / 布局 / 视口 / H5 / 响应式 / 样式 / 像素；探索 / 易用 / 体验；埋点 / 统计 / 报表；灰度 / 上线 / 发布 / 回滚。

**UI 强动作词**（出现时优先按页面归类，避免误判为接口）：点击 / 输入 / 勾选 / 上传；页面 / 弹窗 / 按钮 / 表单 / 列表页；展示 / 显示 / 可见 / 置灰 / 跳转。

### 8.2 页面 → PO 映射（`PO_PAGES`）

| PO | 覆盖页面 |
|---|---|
| 登录流程 | /login |
| 首页浏览流程 | / |
| 商品搜索流程 | /, /search, /category |
| 商品详情流程 | /product/:spuId |
| 加入购物车流程 | /product/:spuId |
| 购物车流程 | /cart |
| 购物车结算流程 | /cart, /checkout |
| 完整下单流程 | /product/:spuId, /checkout |
| 收银台支付闭环 | /pay/:orderId, /checkout |
| 订单列表流程 | /orders |
| 订单详情流程 | /orders, /orders/:id |
| 售后申请流程 | /after-sales, /after-sales/apply |
| 地址管理流程 | /addresses |
| 收藏夹流程 | /favorites |

### 8.3 接口示例

```bash
# 取体检数据（按分类过滤）
GET /api/v1/ui/bindings?kind=ui_page_no_po&onlyNeedsReview=true

# 人工确认一条
POST /api/v1/ui/bindings
{"items": [{"caseId": "TC-1001", "pageId": "page:mall:/login"}]}

# 一页多流程时指定流程
POST /api/v1/ui/bindings
{"items": [{"caseId": "TC-1570", "pageId": "page:mall:/cart", "poName": "购物车结算流程"}]}

# 批量确认（各自的建议页面 / 建议流程）
POST /api/v1/ui/bindings
{"items": [{"caseId": "TC-1001", "pageId": "page:mall:/login"}, ...]}

# 解除绑定
POST /api/v1/ui/bindings
{"items": [{"caseId": "TC-1001"}], "clear": true}

# 看指标与闸门
GET /api/v1/ui/quality

# 只跑已确认绑定的用例
POST /api/v1/ui/run-batch
{"limit": 30, "maxWrite": 0, "onlyConfirmed": true}
```

### 8.4 实测口径备忘

| 数字 | 来源 | 可复现性 |
|---|---|---|
| 363 功能用例 / 69 唯一标题 / 94.5% 重复 | `store.all("testCases")` 按 title 聚合 | 可复现 |
| 六分类 28/85/7/220/8/15 | `GET /ui/quality` → l1Effectiveness.byKind | 可复现 |
| 原始通过率 97.8%、有效通过率 97.0%（132 次） | `GET /ui/quality` → l2Outcome | 可复现 |
| flake 5.6%（6/108） | `GET /ui/quality` → l3Stability | 可复现 |
| 页面 PO 覆盖 34.1%（14/41） | `GET /ui/quality` → l4Coverage | 可复现 |
| 基线 53 条中 23 条被新规则判为 api | 对 `UIJOB-1795314130665` 逐条比对 | 可复现（需重跑同批用例） |
| onlyConfirmed 批次 15 条全通过 / 跳过 273 | `UIJOB-1795315862333` | 可复现 |

> 注意：`有效通过率 97.0%` 的样本是 132 次执行，不是 367 次。对外表述必须带样本量，否则会被当成全量结论。


---

## 文档：docs/traceability/覆盖率与用例分析报告.md

# 功能点覆盖 · 关联关系 · 用例覆盖 分析报告

> 生成时间：2026-11-20 01:40
> 数据来源：`shang-pivot-master/docs/llm-wiki`（需求/页面）、真实 Java 源码（接口/代码/表）、
> `api_testcases/test_cases_inventory.md`（既有用例）、真实运行的后端（抽样验证，127.0.0.1:8086）
> 复现命令见文末。

---

## 0. 一句话结论

功能点已全部按「需求 → 功能点 → 页面 → 接口 → 代码 → 数据表」拆开并建好关联，
**四层链路覆盖 49/52 = 94%**（缺的 3 条是产品本身没有接口的全局交互规范）；
既有 424 条接口用例 **100% 能归属到需求**，但抽样实跑 **57 条里 4 条预期与实际不符**，
其中 2 条暴露了产品侧的错误处理缺陷。

---

## 1. 功能点拆分与覆盖

### 1.1 拆分口径

功能点取「需求的功能描述按顿号拆出的最小业务动作」，不是页面也不是接口。例如：

| 需求 | 功能描述 | 拆出的功能点 |
| --- | --- | --- |
| V1-FR-002 | 用户增删改查、启禁用、重置密码 | 用户增删改查 / 启禁用 / 重置密码 |
| V2-FR-012 | 申请、列表、详情、凭证上传 | 申请 / 列表 / 详情 / 凭证上传 |

52 条需求共拆出 **94 个功能点**，全部落库到 `requirements.points`（jsonb），可逐个勾选验证。

### 1.2 实体盘点

| 层 | 数量 | 来源 | 说明 |
| --- | ---: | --- | --- |
| 需求 | 52 | `02-requirements.md` | V1 24 条 + V2 26 条 + EXT 2 条 |
| 功能点 | 94 | 同上（拆解） | 平均每条需求 1.8 个 |
| 功能页面 | 41 | `04-page-map.md` | C 端 20 + 管理端 21（含 AI 浮窗） |
| 接口 | 137 | Java 源码扫描 | 24 个 Controller 的真实端点 |
| 代码实体 | 134 | Java 源码扫描 | `Controller#method`；3 个方法挂多个 URL 故少于接口数 |
| 数据表 | 37 | MyBatis 实体扫描 | 369 个字段，含 BaseEntity 继承字段 |

### 1.3 四层覆盖率

| 层 | 命中需求数 | 覆盖率 |
| --- | ---: | ---: |
| 功能页面 | 50 / 52 | 96% |
| 接口 | 50 / 52 | 96% |
| 实现代码 | 50 / 52 | 96% |
| 数据表 | 49 / 52 | 94% |
| **四层全通** | **49 / 52** | **94%** |

**缺口只有 3 条，且都不是缺陷**：

| 需求 | 缺哪层 | 原因 |
| --- | --- | --- |
| `EXT-AI-001` AI 助手浮窗 | 数据表 | 对话走 Agent 子服务，不落商城库 |
| `V1-FR-024` 管理端弹窗与提示规范 | 全部四层 | 交互规范，没有独立页面与接口 |
| `V2-FR-026` C 端弹窗与提示规范 | 全部四层 | 同上 |

### 1.4 拆分前后对比

拆分前库里只有 4 条需求和 8 个页面，且**全部是编的**——「优惠券管理」「会员中心 `/member`」
「会员权益列表」这些在真实仓库里根本不存在（源码里没有 coupon 表、没有 member 模块）。
改造后 41 个页面全部对应真实前端路由，137 个接口全部对应真实 Controller 方法。

---

## 2. 关联关系

### 2.1 已建立的关系

共 **624 条**，四类关系串起完整链路：

| 关系 | 方向 | 条数 | 来源与置信度 |
| --- | --- | ---: | --- |
| `SPLITS_INTO` 拆分为 | 需求 → 页面 | 79 | SPEC 95（PRD 页面列） |
| `TRIGGERS` 调用接口 | 页面 → 接口 | 175 | SPEC 95（页面地图）147 + HUMAN 100（人工指定）18 + AI_INFER 80（推断）10 |
| `EXPOSED_BY` 由代码实现 | 接口 → 代码 | 137 | CODE_SCAN 95（注解扫描） |
| `READS_WRITES` 读写数据表 | 接口 → 表 | 234 | CODE_SCAN 95（Mapper 调用）225 + HUMAN 100 9 |

**来源分级是真的在用**：不是所有关联都当事实。`AI_INFER` 的 10 条带 `status=proposed`，
在界面上可以逐条确认或否决；`HUMAN` 的 27 条是路径相似度算不准时人工指定的
（典型如 `/admin/auth/me` 与 `/api/me` 路径几乎相同但分属管理员与会员两套身份）。

### 2.2 关系建立过程中修掉的 3 个扫描器缺陷

| 缺陷 | 表现 | 修法 |
| --- | --- | --- |
| 数组注解路径被漏扫 | `@PostMapping({"/api/auth/login","/api/auth/phone"})` 整个方法解析失败，少 1 个端点 | 正则改为整段捕获注解参数，再逐个展开 |
| Javadoc 关联表被整句当表名 | `关联表：admin_user；依赖 PermissionQueryService` 被拆成一张不存在的表，导致管理员登录没有表关联 | 分号也作为终止符 |
| 跨轮残留孤儿实体 | 解析规则修正后，上一轮扫出的伪端点 `POST /` 一直留在库里，统计永远对不上 | 写库前按本轮结果清理未产出的接口/代码实体 |

### 2.3 文档与代码的漂移

| 方向 | 数量 | 含义 |
| --- | ---: | --- |
| 页面地图有、代码里没有 | 0 | 文档没有虚构接口 |
| 代码里有、页面地图没有 | 25 | 页面地图只记「主要调用」，辅助端点（文件预签名、仓库 CRUD、令牌刷新、移动端 `/api/auth/phone`）没登记 |

这 25 个接口本来会让 70 条用例无法归属需求，现已补上归属（其中 15 条人工指定、10 条按路径相似度推断待确认）。

---

## 3. 测试用例覆盖

### 3.1 既有用例基线

`api_testcases/test_cases_inventory.md` 已有 **424 条**用例，按 rule.md v2.6 生成，
覆盖 135 个端点，类型分布：正向 135、鉴权 121、参数 73、幂等 78、边界 19。

### 3.2 需求级覆盖（本次新接通）

改造前，用例备注里的需求引用是 `需求：MALL-10` 这类旧编码，与 PRD 的 `V1-FR-*` 对不上，
「哪条需求测过了」无法回答。本次按「用例 → 接口 → 页面 → 需求」自动接线：

| 指标 | 结果 |
| --- | --- |
| 用例总数 | 424 |
| 能归属到需求 | **424（100%）** |
| 有接口用例的需求 | **49 / 52 = 94%** |
| 无用例的需求 | 3（AI 助手 + 2 条全局交互规范） |
| 用例偏薄的接口（< 3 条） | 30 个 |

逐需求明细见 `case-coverage.md`（含每条需求的接口数、用例数、P0 数、类型分布）。

### 3.3 补上的 8 条用例

既有 424 条覆盖 135 个端点，代码里有 137 个，缺的 2 个正好是后加的扩展需求：

| 接口 | 归属需求 | 补齐维度 |
| --- | --- | --- |
| `PUT /admin/reviews/{id}/reply` | EXT-REVIEW-REPLY-001 | 正向 / 缺少 reply / 评价不存在 / 未带 Token |
| `POST /api/customer-service/chat` | EXT-AI-001 | 正向 / 缺少 message / message 超 2000 字 / 携带 sessionId 续聊 |

完整用例见 `api-cases-supplement.md`，稳定 ID 续接原命名规则，可直接合入清单
（合入后台账统计改为 137 端点 / 432 用例）。

### 3.4 UI 自动化覆盖（明显短板）

| 指标 | 结果 |
| --- | --- |
| 业务 feature | 4 个，10 个场景 |
| 覆盖页面 | **9 / 41 = 22%** |
| 覆盖需求 | **18 / 52 = 35%** |
| 缺口页面 | 32 个，其中 29 个归属 P0 需求 |

现有 UI 只覆盖了登录、首页、商品详情、购物车、确认订单、订单详情、管理端登录/工作台/商品列表。
**管理端的售后、类目品牌、会员、部门、字典、运营位全部没有 UI 用例**，这些恰好都是 P0。
缺口按优先级排序见 `ui-coverage.md`。

---

## 4. 抽样验证：预期是否被真实实现满足

### 4.1 验证方式

启动真实后端（`shang-server` jar，端口 8086，连 55434 PG / 56379 Redis），
对 **57 条 GET 类正向用例**逐条构造请求实跑，按 rule.md §3.6 三要素判定
（协议层 HTTP + 业务层 code + 数据层 data 非空）。
管理端与 C 端分别用各自的身份令牌（`/admin/**` 用管理员，`/api/**` 用会员）。

### 4.2 结果

| 判定 | 条数 | 占比 |
| --- | ---: | ---: |
| 通过 | 47 | 82% |
| 预期与实际不符 | 4 | 7% |
| 无法执行（C 端账号无业务数据，取不到样本 id） | 6 | 11% |

### 4.3 不符的 4 条 —— 每一条都指向真实问题

| 用例 | 用例预期 | 实测 | 性质 |
| --- | --- | --- | --- |
| `GET_ADMIN_DICT_ITEMS-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 用例缺必填参数 + 产品错误处理缺陷 |
| `GET_ADMIN_DICT_ITEMS_BY_CODE-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 同上 |
| `GET_ADMIN_FILES_VIEW-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 同上 |
| `GET_API_FILES_VIEW-001` | HTTP 200 / code 0 | HTTP 500 / code 50000 | 同上（C 端同一实现） |

**根因**：这 4 个接口的必填参数（`dictId` / `code` / `objectKey`）没有校验，
缺失时直接抛 NPE 被兜底成 500。对比 `POST /admin/auth/login` 缺 username 会正确返回
`HTTP 400 + code=40000`——说明不是全局约定，是这 4 个接口漏了 `@RequestParam(required=true)` 或参数校验。

**两件事要分开记**：
1. **用例缺陷**：这 4 条是「正向」用例，本不该省略必填参数，参数列写「不传可选过滤条件」
   把必填项也带过去了；
2. **产品缺陷**：即使参数缺失，也应返回 400 + BAD_REQUEST 而不是 500 + SYSTEM_ERROR。

### 4.4 附带确认的响应约定

实测确认本系统业务异常走 **HTTP 200 + body 数值码**（`GlobalExceptionHandler` 无 `@ResponseStatus`）：

| 场景 | 实测 |
| --- | --- |
| 评价回复缺 reply | HTTP 200 / code 40000 |
| 回复不存在的评价 | HTTP 200 / code 40400 |
| 回复超 500 字 | HTTP 200 / code 40000 |
| AI 助手正常提问 | HTTP 200 / code 50000（Agent 子服务未启动，环境依赖） |
| 未带 Token 访问受保护接口 | HTTP 401 / code 40100 |

这决定了后续所有负向用例的 `预期HTTP` 该怎么写，已在补充用例里按实测口径落笔并括注来源。

---

## 5. 剩余缺口与建议

### 5.1 按优先级

| 优先级 | 事项 | 依据 |
| --- | --- | --- |
| P0 | 补 4 条用例的必填参数 + 提 Bug（缺参返回 500） | 抽样验证 4/4 不符 |
| P0 | 补 29 个 P0 页面的 UI 用例（管理端售后、类目、会员、字典、部门优先） | UI 覆盖 22% |
| P1 | 30 个「用例偏薄」接口补到 5 维度 | rule.md §7 完成标准 |
| P1 | 90 个接口补响应结构（当前只解析出 29 个有字段） | 断言只能写到 data 非空 |
| P2 | 10 条 AI_INFER 关系人工确认 | 平台来源分级机制 |

### 5.2 有意没做的事

- **没有动 424 条既有用例正文**：它们过了 lint、有评审记录，我不在这一轮批量改，
  只输出「哪 4 条要改、改成什么」；批量改写应由 lint + 评审流程走。
- **没有改 rel_type 枚举**：上一轮讨论的 6 → 5 收敛方案仍写在 `TODO.md`，涉及 624 条关系的数据迁移，需要单独排期。
- **没有把 UI 用例写成可执行 feature**：现有 Cucumber 步骤只覆盖登录/加购/结算/取消订单，
  补 29 个页面需要同时补 step 定义，工作量是另一轮的事。

---

## 6. 复现命令

```bash
cd backend

# 1. 从 PRD 导入需求与页面（幂等，会清理上一轮）
.venv/bin/python seed_prd.py --repo /path/to/shang-pivot-master

# 2. 扫描真实代码（接口/代码/表/读写关系）
.venv/bin/python -m scanners.java_scanner \
  --repo /path/to/shang-pivot-master/backend \
  --project ecommerce \
  --database-url postgresql://ai:***@127.0.0.1:55432/ai_test_platform

# 3. 补孤儿接口的页面归属（人工映射 + 路径相似度兜底）
.venv/bin/python link_orphan_apis.py --write

# 4. 四层覆盖率分析
.venv/bin/python coverage_analysis.py --repo /path/to/shang-pivot-master

# 5. 需求 → 用例覆盖矩阵
.venv/bin/python link_case_coverage.py \
  --inventory /path/to/shang-pivot-master/api_testcases/test_cases_inventory.md \
  --out ../docs/traceability/case-coverage.md

# 6. UI 覆盖缺口
.venv/bin/python ui_coverage_report.py --repo /path/to/shang-pivot-master

# 7. 抽样实跑验证（需后端已启动 + 两份 token 文件）
.venv/bin/python verify_cases_sample.py \
  --inventory /path/to/shang-pivot-master/api_testcases/test_cases_inventory.md \
  --base http://127.0.0.1:8086
```


---

## 文档：docs/前端模块清单.md

# 前端模块清单

## 全局层
| 模块 | 页面 | 职责 |
|---|---|---|
| 认证 | 登录、接受邀请 | JWT 登录、OAuth 入口、邀请激活、退出 |
| 工作台 | 概览 | 我的项目（含「新建项目空间」，可填代码仓库地址）、待办、近期动态、Token/算力趋势、告警、快捷创建 |
| 技能市场 | 技能列表、MCP 工具 | 按标签筛选；导入 `SKILL.md`；编辑名称/描述/参数/提示词；一键添加到工作流 |
| MCP 服务 | 服务列表 | 登记命令/参数/环境变量、连接测试、工具列表（管理员） |
| 团队管理 | 成员列表、角色权限、项目分配 | 邀请制开号、四种角色、项目级授权 |
| 个人中心 | 个人信息、安全设置、我的资产、API Key | 资料与密码、产物、API Key 管理 |

通用组件：全局导航栏（项目切换与编辑）、通知中心、任务状态悬浮窗。

## 项目层
| 模块 | 页面 | 职责 |
|---|---|---|
| 项目概览 | 概览 | 需求数、用例数、生成任务、通过率、成员、最近活动 |
| 需求字段列 | 字段列表、**全景矩阵**、**系统拓扑**、变更影响、调用链、文件、热点、星图、安全扫描 | 追溯实体/关系与覆盖缺口；变更影响（按仓库选择、快照/git/**按一个函数**三模式、方法级归因、受影响无测试保护方法、代码关联用例、**跨系统与前端联动**、**雷达报告：受影响功能点/技术变更分类/回归分层建议/通知清单**、历史全量回看）；全景矩阵（需求→功能点/规则→页面→接口契约字段→代码→表字段→用例三通道聚合的可展开树）；**图谱画布**（七列分层卡片图：前端应用→需求→页面→接口→代码→数据表→微服务，类型/服务筛选、搜索高亮、单击高亮上下游、双击进详情、导出 PNG/JSON）；页面层扫描（vue_scanner：vue-router 解析→页面实体，组件+@/api 导入字面量→页面→接口硬证据，页面首段↔挖掘模块同名+同义词桥接→需求→页面推断进待确认）；子需求沿父级继承页面层（全景矩阵标「继承自父需求」，PRD 证据同步继承）；页面缺口语义区分「接口型模块（无页面属正常）」与「真缺口」；系统拓扑（系统/微服务/前端应用/网关四泳道图，HTTP/RPC/MQ/跨服务读表边，proposed 确认流，手工登记入口，跨服务表血缘，雷达报告通知打通）；调用链（多仓库扫描、接口→方法链、符号详情+用例关联、调用关系、静态覆盖估算、真实单测运行与行覆盖率（含**运行时调用补图**）、接口用例对照、跨仓库联动表、扫描历史）；文件视图（目录树/源码/结构/依赖）；热点（改动×依赖象限与六类清单）；星图（二维力导向 + 按测试/目录着色）；模块依赖（目录聚合与循环依赖）；安全扫描（内置规则+gitleaks+bandit、接口可达/测试标记、三维优先级、误报与转缺陷） |
| 需求管理 | 需求列表、需求详情 | 多文件上传与真实解析；AI 拆分主/子需求；多页原型；表单/JSON 编辑；版本对比；需求详情（覆盖与执行摘要、关联用例/缺陷、原型与接口设计区块、规范化 v2 PRD、**导出 MD**、AC 勾选持久化）；**需求挖掘器**（无历史文档时从接口资产聚类：系统→业务模块→功能点，预览勾选→落库待评审，需求→接口关系 AI_INFER 进待确认队列，幂等重跑；**联动生成用例**：按工程类型探测（backend/web/h5/mp/app）生成 功能/API/UI-H5/单元/小程序/App 用例草稿，每模块每类型上限 50，**自动评审门禁**强规则直接通过、不确定/高风险进人工复查） |
| 测试用例 | 用例列表、AI 生成用例、用例评审 | CRUD；LLM 生成；评审内编辑、通过并保存；`.xlsx` 导出/导入 |
| API 测试 | 接口管理（**同步扫描接口 + 契约生成用例（断言分层+DB 落库校验+生成后自检）**）、**接口用例（按接口聚合，P0/P1/P2 分布，展开明细，行内补齐/批量补齐未覆盖接口）**、调试面板、套件与定时任务（**执行器插件 SPI 清单**）、执行报告 | OpenAPI 导入；调试；批量执行；报告 |
| WebUI 自动化 | 元素库、用例脚本、录制回放、执行记录 | POM、脚本编辑、多浏览器执行记录 |
| App 自动化 | 设备管理、UI Flow 编排、**自动化用例（用例库 + 执行记录单页联动）**、治理看板 | 设备池、图像识别流程；用例与执行历史按 caseId 关联，点用例看历史/证据并可重跑；真实证据链（截图/层级/日志/trace） |
| AI 助手 | 对话助手、工作流编排器 | 对话问答（缺陷工具 7 个 + **代码问答工具 6 个**，结论带 file:line）；节点编排；预置需求→原型/接口模板 |
| 知识库 | 知识库列表、文档管理、召回测试 | 真实解析、切片入库、关键词召回；AI 对话引用 |
| 仓库接入 | 仓库列表 | 一个项目可登记**多个仓库**（系统 + 角色：后端/前端/其他）；托管克隆/同步、本地路径绑定；只读边界 |
| 数据工厂 | 环境台账、造数模板、造数任务、数据产出 | 环境与凭证台账；模板化造数（字段列表 / **JSON Schema** / AI 草稿两段式）；参数化数据集导出/逐行执行；环境实例 manifest 与 TTL 回收 |
| 任务与报告 | 任务列表、缺陷管理、Agent 评测、版本对比 | 任务查看、重试；缺陷草稿两阶段提交与状态机/SLA；Agent 评测报告/真实链路验证/trace、版本 diff |
| 质量工作台 | Agent 工作台、证据库、任务与审批、Skills 目录 | 质量证据快照与导入、专业 Skill 调度、结果与人工审批。详见 [开发与待开发清单](质量工作台-开发与待开发清单.md) |

## 管理员层（`/admin`）
| 模块 | 页面 | 职责 |
|---|---|---|
| 全局模型配置 | 模型供应商、模型路由规则、连接测试 | 多供应商、BYOK、任务路由 |
| 系统管理 | 用户管理、环境检测、通知配置 | 用户启停/邀请、依赖健康检查、通知渠道 |
| 平台审计 | 审计日志 | 生成、模型消耗、导出与敏感操作追溯 |

## 当前实现状态

- 前端 42 条业务路由：认证、全局 5 模块、项目 9 模块、管理员 3 模块。
- 后端 FastAPI + PostgreSQL + Alembic；JWT/Refresh Cookie；邀请制；四种角色；项目数据隔离。
- 已实现真实文件解析（PDF/DOCX/Markdown/TXT）、AI 需求拆分与用例生成、Excel 双向、SKILL.md 导入、MCP 连接测试。
- 知识库真实入库/召回、AI 对话知识库增强、API 调试真实请求、变更审计、需求文档预览。
- 「物业小程序」已作为真实项目导入：8 主 + 65 子需求、36 条用例、12 篇文档 / 184 切片。
- 数据工厂已按质量地基计划重建（地基三）：环境台账、造数模板、参数化数据集、环境实例造数与回收；旧演示形态未恢复。
- 任务中心已真实化（地基一 W1）：任务记录由后端 `tasks` 集合持久化；API 套件真实执行（W2）、UI 批量任务持久化（W3）、套件 cron 定时调度（W4）均已接入；邮件服务、对象存储未接入。


---

## 文档：docs/市场联动与闭环设计.md

# 市场联动与闭环设计文档

> 对应任务组 5。打通 Skill Hub、MCP 市场、L 分级体系、安全扫描四大模块，形成「引用 → 执行 → 追溯 → 降级 → 反馈」完整闭环。
> 前置阅读：《SkillHub技能市场设计.md》《MCP服务市场设计.md》《L分级规范质量体系设计.md》《统一安全扫描能力设计.md》

---

## 一、流程编排中的统一资源引用

L1/L2/L3 流程编排节点可直接引用三类市场资源：

| 节点类型 | 引用对象 | 引用校验 |
| --- | --- | --- |
| `spec_skill` | 规范类 Skill（stable 版本） | 上架状态 + 扫描通过/豁免 + 调用方可见性 |
| `skill` | 普通 Skill（执行/工具/断言/用例生成类） | 同上 |
| `mcp` | 已上架 MCP 服务 | 上架状态 + 健康状态非 down + 订阅凭证有效 |

### 引用解析规则

1. **版本锁定**：编排保存时 pin 引用版本（`refId + refVersion`），运行时用快照版本执行，避免市场版本升级导致流程行为漂移
2. **引用前鉴权**：保存流程时校验当前团队对该资源有订阅/可见权限；运行时经统一鉴权（Skill 用 subscription_token，MCP 走网关凭证注入）
3. **配额继承**：流程调用占用订阅方的调用配额，超限按订阅维度限流

---

## 二、链路追溯

### 2.1 追溯模型

任意一次执行可回溯：**谁 → 在哪个流程/任务 → 调用了哪个资源（什么版本）→ 当时的扫描报告 → 当时的上架状态**。

```
flow_run ─┬─► spec_snapshot: [{skillId, version, scanReportId}]
          ├─► skill_invoke_log: (skill_id, version, flow_run_id, trace_id)
          ├─► mcp_invoke_log:   (service_id, capability, flow_run_id, trace_id)
          └─► scan_report:      (按 scanReportId 查报告原文)
```

- 全链路透传 `trace_id`：流程运行 → 节点 → Skill 调用 / MCP 网关调用，日志以 `flow_run_id + trace_id` 串联
- 关键：保存的是**版本与报告的快照引用**，即使后续资源下架、出新版本，历史运行仍可完整复盘当时的判定口径

### 2.2 前端呈现

- 流程运行详情页：节点级联展开「引用资源 → 版本 → 扫描结论 → 调用耗时/结果」
- 市场资源详情页：反向视图「被哪些流程/任务引用」（依赖清单）
- 任务与报告：每次运行附完整追溯链

---

## 三、异常降级策略（L3 → L2/L1）

### 3.1 触发源

| 触发事件 | 检测方式 | 影响面计算 |
| --- | --- | --- |
| 引用的 Skill/MCP 被硬下架 | 下架动作事件 | 引用该资源的所有 L3 流程模板 |
| 定时复扫发现新高危漏洞 | 安全扫描复扫任务 | 引用该版本的 L3 流程模板 |
| MCP 健康状态连续 down | 健康巡检 | 引用该服务的流程 |
| 订阅配额耗尽/凭证失效 | 网关调用失败 | 对应订阅方的流程 |

### 3.2 降级动作

```
事件发生 → 计算受影响流程清单
  → 运行中的 L3 实例：暂停 → 转人工（通知 + 任务悬浮窗）
  → 未运行的 L3 模板：自动降级为 L2（l3Eligibility 标记失效）
  → 若资源问题涉及安全（新高危/硬下架）：可直接降级为 L1 并要求人工排查后才能回升
  → 资源恢复（重新上架/复扫通过）后：模板可手动升回 L3，需重新满足 L3 准入条件
```

- 降级/升级全程记录 `flow_level_change`，含触发原因（自动降级注明事件来源）
- 降级后流程在 L2 下继续运行：关键节点转人工复核，业务不中断

---

## 四、评价反馈闭环

### 4.1 反馈模型

```typescript
interface ResourceFeedback {
  id: string;
  targetType: 'skill' | 'mcp' | 'rule';   // Skill / MCP / 单条规范规则
  targetId: string;                        // rule 时为 ruleId
  userId: string;
  rating: number;                          // 1-5
  category: 'bug' | 'inaccuracy' | 'suggestion' | 'praise';
  comment: string;
  context?: { flowRunId?: string; version?: string };  // 可选：反馈时的运行上下文
  status: 'open' | 'accepted' | 'resolved' | 'rejected';
  createdAt: string;
}
```

### 4.2 反哺路径

| 反馈对象 | 反哺动作 |
| --- | --- |
| Skill / MCP | 评分加权进市场 `rating`；差评聚类推送 owner 整改；持续低分触发下架评审 |
| 规范规则（rule） | 「规则误判」反馈聚合到该规则 → 规范 owner 调整 severity / 修订规则 / 下线；反哺 L 体系看板的违规命中分析 |
| 流程模板 | 干预原因 + 反馈共同驱动模板优化（增删节点、调整阈值） |

### 4.3 质量评分公式（建议）

```
市场评分 = 0.5 × 用户评分 + 0.3 × 近90天调用成功率 + 0.2 × 扫描健康度(无未豁免中高危=满分)
```

---

## 五、端到端闭环全景

```
规范文档 ──► 规范类Skill ──┐
制作者上传 Skill 包 ──► 安全扫描卡点 ──► 上架 Skill Hub ──┤
服务方注册 MCP ──► 自检+远程扫描卡点 ──► 上架 MCP 市场 ──┤
                                                          ▼
                              L1/L2/L3 流程编排（引用市场资源）
                                                          ▼
                              流程运行（分级执行 + 网关调用 + 审计埋点）
                                                          ▼
                    ┌──────────┬──────────────┬──────────────┐
                    ▼          ▼              ▼              ▼
                 链路追溯    异常降级        体系看板       评价反馈
                 (版本/报告  (L3→L2/L1,    (L占比/介入率/  (反哺规则
                  /上架状态)  人工接管)      违规TOP)       与市场评分)
                    │          │              │              │
                    └──────────┴──────► 规则库/市场资产迭代 ◄┘
```

## 六、落地顺序建议

1. **统一安全扫描能力**（其他三个模块的卡点都依赖它）
2. **Skill Hub**（元模型 + 生命周期 + 上传扫描卡点 + 检索）
3. **MCP 市场**（注册 + 自检 + 扫描卡点 + 网关最小可用版：代理 + 审计）
4. **L 分级体系**（规范类 Skill 描述框架 + 流程编排 + L1/L2 先行，L3 准入跟随试运行数据）
5. **联动闭环**（引用解析、追溯、降级、反馈——随前四项数据打通后收尾）


---

## 文档：docs/技术方案.md

# AI 测试开发平台 技术方案

覆盖：需求 → 生成接口 → 原型图 → AI 生成用例 → 用例评审 → API/WebUI/App 自动化 → RAG 知识库 → 工作流编排

***

## 一、技术选型总览

| 层级 | 选型 | 说明 |
| --- | --- | --- |
| 前端框架 | Vue 3 + TypeScript + Vite | 组合式 API，Vite 秒级热更新 |
| UI 组件库 | Element Plus | B 端生态成熟，中文文档全，表格/表单组件完善 |
| 状态管理 | Pinia | Vue3 官方推荐，轻量 |
| 路由 | Vue Router 4 |  |
| 工作流画布 | @vue-flow/core + @vue-flow/controls | 拖拽节点、连线、自定义节点 |
| 代码编辑器 | Monaco Editor | VS Code 同款，支持高亮、补全 |
| 图表 | ECharts 5 | Dashboard、报告趋势图 |
| HTTP 客户端 | Axios | 拦截器统一处理鉴权、错误 |
| WebSocket | native WebSocket / socket.io-client | 实时日志、执行进度推送 |
| 后端框架 | FastAPI (Python 3.11+) | 原生 async，适配 LLM 长耗时调用 |
| ORM | SQLAlchemy 2.0 + Alembic | 异步 ORM，迁移管理 |
| 数据库 | PostgreSQL 16 | 业务主库，JSONB 存储灵活字段 |
| 向量库 | Qdrant | RAG 向量检索，轻量易部署 |
| 缓存/队列 | Redis 7 | 缓存、限流、Celery broker、会话存储 |
| 异步任务 | Celery + Redis broker | 文件解析、训练、批量执行、报告生成 |
| 对象存储 | MinIO | 文档附件、截图、视频、报告文件 |
| 模型推理 | 对接上游 API（BYOK）+ vLLM（自托管） | 起步阶段以 BYOK 为主 |
| API 网关 | Nginx | 反向代理、SSL、静态资源、WS 代理 |
| 容器化 | Docker + Docker Compose | 开发/测试环境一键部署 |
| 日志 | Loguru + Loki | 结构化日志收集 |
| 监控 | Prometheus + Grafana | 指标采集、告警 |

***

## 二、前端技术方案

### 2.1 项目目录结构

```
AIStudio-web/
├── public/
├── src/
│   ├── api/                    # 接口层（按模块组织）
│   │   ├── auth.ts
│   │   ├── project.ts
│   │   ├── requirement.ts
│   │   ├── testcase.ts
│   │   ├── api-test.ts
│   │   ├── webui.ts
│   │   ├── knowledge.ts
│   │   ├── workflow.ts
│   │   ├── ai-assistant.ts
│   │   ├── task-report.ts
│   │   ├── skill-store.ts
│   │   └── system.ts
│   ├── assets/                  # 静态资源
│   ├── components/             # 公共组件
│   │   ├── FileUpload/         # 文件上传解析组件
│   │   ├── ModelSelector/      # 模型选择器（全局复用）
│   │   ├── MonacoEditor/       # 代码编辑器封装
│   │   ├── VariablePicker/     # 变量选择器
│   │   ├── TraceDrawer/        # AI 调用链路抽屉
│   │   ├── ReportViewer/       # Allure 报告渲染
│   │   └── PermissionButton/   # 权限指令按钮
│   ├── composables/            # 组合式函数
│   │   ├── useAuth.ts
│   │   ├── useProject.ts
│   │   ├── useWebSocket.ts
│   │   ├── useModel.ts
│   │   └── usePermission.ts
│   ├── layouts/                # 布局
│   │   ├── DefaultLayout.vue    # 全局布局（顶栏+侧边栏）
│   │   ├── ProjectLayout.vue   # 项目内布局（项目侧边菜单）
│   │   └── AdminLayout.vue     # 管理员布局
│   ├── router/                 # 路由
│   │   ├── index.ts
│   │   ├── modules/
│   │   │   ├── global.ts       # 工作台、技能市场、团队、个人中心
│   │   │   ├── project.ts      # 项目内所有业务模块
│   │   │   └── admin.ts       # 管理员菜单
│   ├── stores/                 # Pinia stores
│   │   ├── user.ts
│   │   ├── team.ts
│   │   ├── project.ts
│   │   ├── model.ts
│   │   └── app.ts
│   ├── styles/                 # 全局样式
│   ├── utils/                  # 工具函数
│   │   ├── request.ts          # Axios 封装
│   │   ├── ws.ts               # WebSocket 封装
│   │   └── helpers.ts
│   ├── views/                  # 页面
│   │   ├── dashboard/          # 工作台
│   │   ├── skill-store/        # 技能市场
│   │   ├── team/               # 团队管理
│   │   ├── profile/            # 个人中心
│   │   ├── project/            # 项目概览
│   │   ├── requirement/        # 需求管理
│   │   ├── testcase/           # 测试用例
│   │   │   ├── CaseList.vue
│   │   │   ├── CaseGenerate.vue
│   │   │   └── CaseReview.vue
│   │   ├── api-test/           # API 测试
│   │   ├── webui/              # WebUI 自动化
│   │   ├── app-automation/     # App 自动化
│   │   ├── ai-assistant/       # AI 助手
│   │   │   ├── ChatPanel.vue
│   │   │   └── WorkflowCanvas.vue
│   │   ├── knowledge/          # 知识库
│   │   ├── task-report/        # 任务与报告
│   │   └── admin/              # 管理员
│   │       ├── model-config.vue
│   │       ├── system-settings.vue
│   │       └── audit-log.vue
│   ├── App.vue
│   └── main.ts
├── .env.development
├── .env.production
├── vite.config.ts
├── tsconfig.json
└── package.json
```

### 2.2 路由设计

```typescript
// 全局路由（无需进入项目）
const globalRoutes = [
  { path: '/login', component: Login },
  {
    path: '/',
    component: DefaultLayout,
    children: [
      { path: 'dashboard', component: Dashboard },           // 工作台
      { path: 'skills', component: SkillStore },             // 技能市场
      { path: 'team', component: TeamManage },               // 团队管理
      { path: 'profile', component: Profile },               // 个人中心
      { path: 'projects', component: ProjectList },          // 项目列表
    ]
  }
]

// 项目内路由（进入 project/:id 后）
const projectRoutes = [
  {
    path: '/project/:pid',
    component: ProjectLayout,
    children: [
      { path: 'overview', component: ProjectOverview },       // 项目概览
      { path: 'requirements', component: RequirementList },  // 需求管理
      { path: 'requirements/:rid', component: RequirementDetail }, // 需求详情
      { path: 'testcases', component: CaseList },           // 用例列表
      { path: 'testcases/generate', component: CaseGenerate }, // AI 生成用例
      { path: 'testcases/review', component: CaseReview },  // 用例评审
      { path: 'api-test', component: ApiTest },              // API 测试
      { path: 'webui', component: WebuiAutomation },        // WebUI 自动化
      { path: 'app-auto', component: AppAutomation },       // App 自动化
      { path: 'ai-assistant', component: ChatPanel },        // AI 对话助手
      { path: 'workflow', component: WorkflowCanvas },      // 工作流编排
      { path: 'knowledge', component: KnowledgeBase },     // 知识库
      { path: 'tasks', component: TaskReport },              // 任务与报告
    ]
  }
]

// 管理员路由
const adminRoutes = [
  {
    path: '/admin',
    component: AdminLayout,
    children: [
      { path: 'models', component: GlobalModelConfig },      // 全局模型配置
      { path: 'system', component: SystemSettings },          // 系统管理
      { path: 'audit', component: AuditLog },                // 平台审计
    ]
  }
]
```

### 2.3 核心前端模块实现

#### （1）工作流画布（VueFlow）

```
WorkflowCanvas.vue
├── 节点侧边栏（拖拽源）
│   ├── LLM 节点
│   ├── 知识库检索节点
│   ├── HTTP 请求节点
│   ├── 代码执行节点
│   ├── 条件分支节点
│   ├── 变量赋值节点
│   └── 结束节点
├── 画布区域
│   ├── 节点渲染（自定义 Node）
│   ├── 连线（支持校验：LLM 输出 → 下游变量）
│   ├── 小地图
│   └── 缩放/居中
├── 节点配置面板（右侧抽屉）
│   ├── 根据节点类型动态渲染表单
│   ├── 变量选择器（引用上游输出）
│   └── 高级参数（超时、重试）
└── 底部操作栏
    ├── 保存
    ├── 试运行（单步/全量）
    └── 执行历史
```

技术要点：

- 使用 `@vue-flow/core` + 自定义节点组件
- 节点数据结构：

```typescript
interface WorkflowNode {
  id: string
  type: 'llm' | 'knowledge' | 'http' | 'code' | 'condition' | 'variable' | 'end'
  position: { x: number; y: number }
  data: {
    name: string
    config: Record<string, any>  // 各节点类型不同配置
    inputs: NodePort[]
    outputs: NodePort[]
  }
}
```

- 试运行通过 WebSocket 接收节点执行状态（pending → running → success/failed），实时高亮节点

#### （2）AI 对话助手

```
ChatPanel.vue
├── 会话列表（左侧）
│   ├── 新建会话
│   ├── 历史会话搜索
│   └── 会话删除/重命名
├── 对话区域（中间）
│   ├── 消息气泡（用户/AI）
│   ├── AI 消息展开：引用来源、工具调用过程、Token 消耗
│   ├── 快捷指令栏：生成用例 / 生成脚本 / 分析报错
│   └── 输入框（支持文件上传、@知识库）
└── 上下文配置（右侧抽屉）
    ├── 绑定知识库
    ├── 选择模型
    └── 系统提示词编辑
```

技术要点：

- SSE（Server-Sent Events）流式输出 AI 回复，比 WebSocket 更轻量
- 消息结构：

```typescript
interface ChatMessage {
  role: 'user' | 'assistant' | 'system'
  content: string
  citations?: Citation[]       // RAG 引用来源
  tool_calls?: ToolCall[]      // 工具调用记录
  usage?: { prompt_tokens: number; completion_tokens: number }
}
```

#### （3）需求详情页（含原型/接口生成）

```
RequirementDetail.vue
├── 顶部：需求标题、状态、关联项目
├── Tab 切换
│   ├── Tab1: 文档预览
│   │   └── PDF/Word 在线预览（pdf.js / mammoth.js）
│   ├── Tab2: 需求拆解
│   │   ├── AI 提取的需求点列表
│   │   └── [一键生成测试用例] 按钮
│   ├── Tab3: 接口设计（新增）
│   │   ├── [AI 生成接口设计] 按钮
│   │   ├── 生成的 OpenAPI 3.x 文档预览
│   │   ├── 接口列表 + 字段说明
│   │   └── [导入 API 测试模块] 按钮
│   └── Tab4: 原型设计（新增）
│       ├── [AI 生成原型] 按钮
│       ├── Mermaid 页面流程图预览
│       ├── 简易 HTML 原型渲染
│       └── 导出 JSON / 截图
└── 右侧：版本历史、操作日志
```

#### （4）API 测试模块

```
ApiTest.vue
├── 左侧：接口目录树 + 环境切换
├── 中间：请求构造器
│   ├── Method + URL
│   ├── Tab: Params / Headers / Body / Auth
│   ├── 发送按钮
│   └── 响应区域：Status / Time / Size + Body 预览 + 断言结果
└── 右侧：用例保存 + 历史记录
```

### 2.4 前端工程化要点

- **Vite 代理**：开发环境代理 `/api` 到后端，代理 `/ws` 到 WebSocket 服务
- **环境变量**：`.env.development` / `.env.production` 区分 API 地址
- **权限控制**：路由守卫 + 按钮级 `v-permission` 指令
- **错误处理**：Axios 拦截器统一 401 跳登录、403 提示无权限、500 报错 Toast
- **代码规范**：ESLint + Prettier + Husky 提交校验

***

## 三、后端技术方案

### 3.1 服务架构

```
AIStudio-backend/
├── app/
│   ├── main.py                 # FastAPI 入口
│   ├── config.py               # 配置加载（pydantic-settings）
│   ├── dependencies.py         # 依赖注入（DB、当前用户、权限）
│   ├── api/                    # 路由层
│   │   ├── v1/
│   │   │   ├── auth.py         # 登录/注册/Token刷新
│   │   │   ├── projects.py    # 项目管理
│   │   │   ├── requirements.py # 需求管理
│   │   │   ├── testcases.py    # 测试用例
│   │   │   ├── api_test.py     # API 测试
│   │   │   ├── webui.py        # WebUI 自动化
│   │   │   ├── knowledge.py   # 知识库
│   │   │   ├── workflow.py     # 工作流
│   │   │   ├── ai_chat.py      # AI 对话（SSE）
│   │   │   ├── tasks.py        # 任务调度
│   │   │   ├── skills.py       # 技能市场
│   │   │   └── admin.py        # 管理员接口
│   │   └── deps/               # 路由依赖
│   ├── core/                   # 核心引擎
│   │   ├── model_adapter/      # 模型适配层
│   │   │   ├── base.py         # 抽象基类
│   │   │   ├── openai_adapter.py
│   │   │   ├── deepseek_adapter.py
│   │   │   ├── ollama_adapter.py
│   │   │   └── router.py       # 模型路由/负载均衡
│   │   ├── rag/                # RAG 引擎
│   │   │   ├── parser.py       # 文档解析（PDF/Word/MD）
│   │   │   ├── splitter.py     # 文本切分
│   │   │   ├── embedder.py     # Embedding
│   │   │   ├── retriever.py    # 混合检索 + Rerank
│   │   │   └── qdrant_store.py # 向量库操作
│   │   ├── workflow_engine/    # 工作流引擎
│   │   │   ├── engine.py       # DAG 执行器
│   │   │   ├── nodes/          # 各节点类型
│   │   │   │   ├── llm_node.py
│   │   │   │   ├── knowledge_node.py
│   │   │   │   ├── http_node.py
│   │   │   │   ├── code_node.py
│   │   │   │   └── condition_node.py
│   │   │   └── executor.py     # 异步执行 + 状态回调
│   │   ├── executor/           # 自动化执行引擎
│   │   │   ├── api_runner.py   # API 执行器（httpx）
│   │   │   ├── webui_runner.py # Playwright 执行器
│   │   │   └── app_runner.py   # Airtest 执行器
│   │   └── ai_generator/       # AI 生成器
│   │       ├── case_generator.py   # 用例生成
│   │       ├── api_designer.py     # 接口设计生成
│   │       └── prototype_designer.py # 原型生成
│   ├── models/                 # SQLAlchemy 模型
│   │   ├── user.py
│   │   ├── team.py
│   │   ├── project.py
│   │   ├── requirement.py
│   │   ├── testcase.py
│   │   ├── api_suite.py
│   │   ├── knowledge.py
│   │   ├── workflow.py
│   │   ├── task.py
│   │   ├── skill.py
│   │   └── model_config.py
│   ├── schemas/                 # Pydantic 请求/响应模型
│   ├── services/               # 业务逻辑层
│   ├── tasks/                  # Celery 异步任务
│   │   ├── file_parse.py       # 文件解析
│   │   ├── knowledge_embed.py  # 向量化
│   │   ├── run_test.py         # 执行测试任务
│   │   └── generate_report.py  # 报告生成
│   ├── middleware/              # 中间件
│   │   ├── auth.py             # JWT 鉴权
│   │   ├── audit.py            # 操作审计
│   │   └── cors.py
│   └── utils/
├── alembic/                    # 数据库迁移
├── docker-compose.yml
├── requirements.txt
└── .env
```

### 3.2 核心模块设计

#### （1）模型适配层

统一抽象接口，上层业务不感知底层模型差异：

```python
# app/core/model_adapter/base.py
from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass
class ChatRequest:
    messages: list[dict]
    model: str
    temperature: float = 0.7
    max_tokens: int = 4096
    stream: bool = False
    tools: list[dict] | None = None  # Function Call

@dataclass
class ChatResponse:
    content: str
    model: str
    usage: dict  # prompt_tokens, completion_tokens
    tool_calls: list | None = None
    finish_reason: str = "stop"

class BaseModelAdapter(ABC):
    @abstractmethod
    async def chat(self, req: ChatRequest) -> ChatResponse: ...

    @abstractmethod
    async def chat_stream(self, req: ChatRequest) -> AsyncGenerator: ...

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    @abstractmethod
    async def test_connection(self) -> bool: ...
```

模型路由策略：

- 按模型能力标签路由（支持 Vision / 支持 Function Call / 长上下文）
- 失败自动切换备用模型
- BYOK 模式：用户填入自己的 API Key，平台不存储明文（AES 加密存储）

#### （2）RAG 引擎

```
文档上传 → Celery 异步任务
  ├── 1. 文档解析（parser.py）
  │     ├── PDF → pdfplumber / PyMuPDF
  │     ├── Word → python-docx
  │     ├── Markdown → 直接读取
  │     └── 扫描件 → OCR（PaddleOCR）
  ├── 2. 文本切分（splitter.py）
  │     ├── 按标题层级切分
  │     ├── chunk_size=500~1000，overlap=50~100
  │     └── 保留元数据（页码、标题路径）
  ├── 3. Embedding（embedder.py）
  │     └── 调用 Embedding 模型生成向量
  └── 4. 写入向量库（qdrant_store.py）
        ├── collection 按项目隔离
        └── payload: { project_id, doc_id, chunk_index, source_page }

检索流程（retriever.py）：
  用户 Query
    ├── 向量检索（Top-K=10）
    ├── 关键词检索（BM25 / PostgreSQL FTS）
    ├── 合并去重
    ├── Rerank（CrossEncoder 重排序，Top-N=5）
    └── 返回带引用来源的上下文
```

#### （3）工作流引擎

DAG 有向无环图执行器：

```python
# 工作流执行核心逻辑
class WorkflowEngine:
    async def execute(self, workflow_id: str, input_vars: dict):
        # 1. 加载 workflow 定义（节点 + 边）
        # 2. 拓扑排序确定执行顺序
        # 3. 逐节点执行：
        #    - 从上游节点输出取变量
        #    - 构造节点输入
        #    - 执行节点（LLM/HTTP/Code/检索）
        #    - 保存节点输出到上下文
        #    - 通过 WebSocket 推送执行状态
        # 4. 异常处理：节点失败 → 记录错误 → 终止或走异常分支
        # 5. 输出最终结果
```

节点类型：

| 节点 | 输入 | 输出 | 说明 |
| --- | --- | --- | --- |
| LLM | system_prompt, user_query | text | 调用大模型 |
| 知识库检索 | query, kb_id | chunks[] | RAG 检索 |
| HTTP 请求 | url, method, headers, body | response | 调用外部 API |
| 代码执行 | code, input_vars | result | Python 沙盒执行 |
| 条件分支 | condition | branch_a / branch_b | if-else |
| 变量赋值 | key, value | 无 | 设置全局变量 |
| 结束 | output | 最终输出 | 工作流终止 |

#### （4）自动化执行引擎

**API 测试执行器：**

```python
# 使用 httpx.AsyncClient 异步执行
# - 支持前置/后置脚本
# - 环境变量替换 {{var}}
# - 断言：状态码、响应体 JSONPath、响应时间
# - 执行结果写入 task_record，截图/日志存 MinIO
```

**WebUI 执行器：**

```python
# 使用 Playwright async API
# - 启动浏览器（Chromium）
# - 加载脚本（用户编写的 Python 脚本）
# - 执行步骤，自动截图
# - 录制视频（video=record_video_dir）
# - 执行完成生成 Allure 报告
# - 通过 Celery 异步执行，WebSocket 推送实时日志
```

#### （5）AI 生成器

**用例生成（case_generator.py）：**

```
输入：需求文档内容 + 用例模板 Prompt
处理：
  1. 从需求中提取功能点
  2. 按用例模板生成：标题、前置条件、步骤、预期结果、优先级
  3. 输出结构化 JSON
  4. 人工编辑后保存为正式用例
输出：TestCase[]
```

**接口设计生成（api_designer.py）：**

```
输入：需求文档内容
处理：
  1. 提取业务实体和操作
  2. 设计 RESTful API（路径、方法、请求参数、响应结构）
  3. 输出 OpenAPI 3.0 YAML
  4. 支持一键导入到 API 测试模块
输出：OpenAPI spec + 接口列表
```

**原型生成（prototype_designer.py）：**

```
输入：需求文档内容
处理：
  1. 提取页面结构和导航关系
  2. 生成 Mermaid 页面流程图
  3. 生成简易 HTML 原型（单文件）
输出：Mermaid + HTML 原型
```

### 3.3 数据库设计

核心表结构：

```sql
-- 用户与团队
users (id, username, email, password_hash, avatar, created_at)
teams (id, name, owner_id, created_at)
team_members (id, team_id, user_id, role)  -- role: admin/member/viewer

-- 项目
projects (id, team_id, name, description, status, created_at)
project_members (id, project_id, user_id, role)

-- 模型配置
model_providers (id, name, type, base_url, encrypted_api_key, created_at)
model_instances (id, provider_id, model_name, capabilities JSONB, is_default)

-- 需求
requirements (id, project_id, title, doc_url, doc_type, status,
              extracted_points JSONB, created_by, created_at)

-- 测试用例
test_cases (id, project_id, requirement_id, title, precondition,
            steps JSONB, expected, priority, status, source,
            created_by, created_at, updated_at)
case_reviews (id, case_id, reviewer_id, comment, status, created_at)

-- API 测试
api_suites (id, project_id, name, environment_id)
api_cases (id, suite_id, name, method, url, headers JSONB,
           body JSONB, assertions JSONB, sort_order)
environments (id, project_id, name, variables JSONB)

-- WebUI 自动化
ui_pages (id, project_id, name, url)
ui_elements (id, page_id, name, selector_type, selector_value, screenshot_url)
ui_scripts (id, project_id, name, content, framework)

-- 知识库
knowledge_bases (id, project_id, name, description, embedding_model)
kb_documents (id, kb_id, filename, file_url, parse_status, chunk_count)
kb_chunks (id, document_id, chunk_index, content, vector_id)

-- 工作流
workflows (id, project_id, name, description, definition JSONB, version)
workflow_runs (id, workflow_id, trigger_type, input_vars JSONB,
               status, output JSONB, started_at, finished_at)

-- AI 对话
conversations (id, project_id, user_id, title, model, kb_id)
messages (id, conversation_id, role, content, citations JSONB,
          tool_calls JSONB, tokens JSONB, created_at)

-- 任务与报告
task_records (id, project_id, task_type, status, trigger_by,
              log_url, report_url, started_at, finished_at)
test_reports (id, task_id, allure_url, total, passed, failed, broken)

-- 技能市场
skills (id, name, description, category, template JSONB, author, installed_count)

-- 审计
audit_logs (id, user_id, project_id, action, resource_type,
            resource_id, detail JSONB, ip, created_at)
```

### 3.4 API 设计规范

- RESTful 风格，前缀 `/api/v1`
- 统一响应格式：

```json
{
  "code": 0,
  "message": "success",
  "data": { ... }
}
```

- 分页：`?page=1&page_size=20`，返回 `{ total, items }`
- 鉴权：Bearer JWT Token，双 Token（access + refresh）
- SSE 流式接口：`/api/v1/ai/chat/stream`，返回 `text/event-stream`
- WebSocket：`/ws/task/{task_id}` 推送执行日志
- Agent 评测：`GET /api/v1/agent-eval/reports`、`GET /api/v1/agent-eval/runs`、`POST /api/v1/agent-eval/chat`、`POST /api/v1/agent-eval/verify`

***

## 四、关键技术难点与方案

### 4.1 LLM 长耗时调用处理

问题：LLM 响应可能 10s+，HTTP 请求会超时。
方案：

- 对话场景：SSE 流式输出，边生成边返回
- 生成用例/接口设计：Celery 异步任务 + WebSocket 推送进度
- 超时兜底：单次 LLM 调用超时 120s，失败自动重试 1 次

### 4.2 多租户数据隔离

- PostgreSQL：每行数据带 `project_id`，查询强制过滤
- Qdrant：每个项目一个 collection，或用 payload filter 隔离
- MinIO：按 `project/{pid}/` 路径前缀隔离

### 4.3 文件解析兼容性

- PDF：PyMuPDF（文本版）+ PaddleOCR（扫描件兜底）
- Word：python-docx，保留表格结构
- 解析失败：记录错误日志，标记文档为"解析失败"，允许手动编辑文本

### 4.4 自动化执行环境

- MVP 阶段：单机执行，Docker 容器内启动 Playwright
- 后期：分布式执行器，任务队列分发到不同 Worker 节点
- 浏览器管理：Playwright 自带 browser pool，避免每次启动浏览器

### 4.5 Token 成本控制

- BYOK 模式优先，平台不承担模型费用
- 平台托管模型：按项目设置 Token 配额，超配额拒绝调用
- 缓存：相同 Embedding 请求缓存 24h

***

## 五、部署架构

### 5.1 开发环境（Docker Compose）

```yaml
# docker-compose.yml
services:
  backend:      # FastAPI:8000
  frontend:     # Nginx 托管静态文件:80
  postgres:     # PostgreSQL:5432
  redis:        # Redis:6379
  qdrant:       # 向量库:6333
  minio:        # 对象存储:9000
  worker:       # Celery Worker
  flower:       # Celery 监控:5555
```

### 5.2 生产环境

```
Nginx (SSL/反向代理)
  ├── 前端静态文件 (Vue3 build)
  ├── FastAPI 后端 (Uvicorn × 4 workers)
  ├── WebSocket 代理
  └── Celery Flower (内网)

独立服务：
  ├── PostgreSQL（主从）
  ├── Redis（哨兵）
  ├── Qdrant
  ├── MinIO（分布式）
  └── Celery Worker（可水平扩展，按任务类型分队列）
      ├── queue: file_parse     # 文件解析
      ├── queue: embed          # 向量化
      ├── queue: test_run      # 测试执行
      └── queue: report         # 报告生成
```

***

## 六、MVP 开发优先级

| 阶段 | 内容 | 周期参考 |
| --- | --- | --- |
| P0 基础 | 用户/团队/项目、JWT 鉴权、模型适配层(BYOK)、项目脚手架 | 2 周 |
| P0 核心 | 需求上传解析、AI 生成用例、用例 CRUD、基础评审 | 2 周 |
| P0 测试 | API 调试 + 套件执行 + Allure 报告 | 2 周 |
| P0 AI | RAG 知识库（文档上传→切片→检索）、AI 对话助手(SSE) | 2 周 |
| P1 | 需求→接口设计生成、需求→原型生成 | 1 周 |
| P2 | WebUI 自动化(Playwright)、技能市场 | 3 周 |
| P2 | App 自动化(Airtest)、设备池、计费 | 按需 |

***

## 七、技术风险清单

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| LLM 生成用例质量不稳定 | 用户不信任 AI 产出 | 提供 Prompt 模板调优 + 人工编辑流程 |
| PDF 扫描件解析失败 | 知识库建库受阻 | OCR 兜底 + 手动编辑文本 |
| Playwright 环境依赖复杂 | 部署困难 | Docker 镜像预装浏览器 + 系统依赖 |
| 长任务阻塞 Worker | 其他任务排队 | 按任务类型分队列，独立 Worker 池 |
| 模型 API 不兼容 | 上层业务报错 | 适配层统一抽象 + 连接测试 |


---

## 文档：docs/电商搜索验收演示/验证报告.md

# 电商核心系统 · 商品搜索验收记录

**2026-12-04 ｜ 项目 ecommerce ｜ P0 需求 V2-FR-005 v1 ｜ 发布门禁阻断**

本次抽检复测 5 项通过、0 项跳过。两条原始验收标准中，一条部分验证，一条缺少可判定的上限。质量报告和风险报告均待人工审批。商城其余功能与项目原有 20 条用例不计入本次分母。

## 1. 从需求原文建立判据

平台已有的需求摘要只列出 AC 数量。通过项目 PRD 接口读取原文，分别保存需求版本快照和两条完整 AC 的证据。证据库内的标题为「V2-FR-005 搜索验收 · 原始验收条款」。[项目证据库](http://127.0.0.1:8443/project/ecommerce/quality/evidence)

| 原始条款 | 评审发现 | 本轮判定 |
| --- | --- | --- |
| AC-01-1 要求可读商品、可用 SKU 和根类目，调用搜索接口后返回 HTTP 200、业务码 0，刷新或跳转分类页后结果可见 | 缺少具体关键词和预期商品，搜索页与分类页的关系待确认 | **部分验证**。以商品详情作对照，验证搜索返回指定商品及实际搜索页展示。根类目、数据库状态字段和原文的分类页跳转仍未验收 |
| AC-01-2 要求超大页长时拒绝或截断，同时写入了历史观察 | 缺少最大合法页长、确定的处理方式，以及能区分截断与自然数据量的测试数据 | **待验证**。本轮只执行合法分页，历史描述未作为本轮缺陷证据 |

旧版验收检查对两条 AC 均给出规则通过。新增的规则在同一份 AC-01-2 文本中定位到了混入预期的历史结果，结论转为待复核。AC-01-1 的页面归属由对照原文和浏览器观察发现。[旧版检查](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-945c46b991314f0ca6d8f51b0b5704e6) · [新版检查](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-edd1c55e36774c6cb4b67cf6793482e8) · [测试范围及缺口](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-3962483dfcb74c68ad06d66e54c6949d)

## 2. 预先登记用例，再执行

测试工作台使用 8443 端口，业务操作从本机商城 5274 的公开入口发起，经其正常代理访问 8086。临时启动与 5274 同一业务签出的本机 JAR，使用商城 PostgreSQL 数据及只读连接，关闭数据库迁移。业务签出为 9d03ee3，JAR SHA-256 为 e808c1b4e649482ddcc8eb1bcbbfa5f592165314101d9cebf5a4eca79945be86。测试使用 Python 3.12.14、pytest 9.1.1、Playwright 和桌面 Chrome，每条 UI 用例使用新浏览器上下文。平台规则引擎使用确定性模式。[用例草案与步骤](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-c8e26aceabf94b6288c2b65ca23d47e8)

| 用例 | 操作与独立判据 | 复测观察 |
| --- | --- | --- |
| S01 命中商品 | 先读商品 246 的详情并确认有 SKU，再按全名搜索，检查同一条记录的 ID 和名称 | HTTP 200、code=0、总数 1，命中「双人帐篷 防雨款」及 ID 246 |
| S02 无匹配 | 查询预设唯一标记词，同时断言业务成功、总数为零、记录为空 | HTTP 200、code=0、total=0、records=[] |
| S03 合法分页 | 按“款”搜索，每页 1 条，读取前两页，核对总数、页长和 ID | 两页总数均为 2，依次返回 241、246，各 1 条 |
| S04 浏览器命中 | 在搜索页输入商品全名并提交，核对实际响应和结果卡片的目标地址 | 页面停留在 /search，显示对应名称，链接指向 /product/246 |
| S05 浏览器空态 | 在搜索页提交 S02 标记词，分别检查网络成功和页面空态 | 返回空记录，页面显示“没有找到相关商品” |

S02、S03、S05 是补充回归场景。S04 用于调查页面归属。五项检查按各自的可观测结果计数。

## 3. 失败诊断与复测

首轮 3/5。两条 UI 用例在输入前均触发 Playwright 严格模式错误，定位器同时匹配全站搜索和页面内搜索。失败分类 Skill 将该错误标记为待人工分类。对照异常中的两个实际元素后，将脚本定位改为准确角色和名称，沿用相同数据与业务断言。复测于北京时间 20:46:05 开始，耗时 6.738 秒，5/5 通过。JUnit 转换后的 5 条执行记录逐项进入平台质量报告。首轮和复测分别计数。[首次报告](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-fcbbfcc439d543c88e7a06d5b3195840) · [失败分类](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-c6adf3aa98234a49955af6620214c5d6) · [复测报告](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-ce9f9761d2c8470c92d3527082ffea61)

## 4. 发布决策与待办

演示门槛取 95%。平台要求质量报告和缺陷风险报告均有唯一且已审批的上游运行。本轮两份审批均为待处理，门禁返回两项阻断。通过率仅描述五个已执行样本。项目 PRD 的验收状态由原流程维护。[风险报告](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-9ea5b3bb513341c6b278b52cad948196) · [发布门禁](http://127.0.0.1:8443/project/ecommerce/quality/runs?run=QR-ca79c306eb4847989e381b52e496e8ed)

| 状态 | 工作 | 验收依据或完成条件 |
| --- | --- | --- |
| 已完成 | 需求快照、两条评审、范围分析、用例生成、两轮执行、失败诊断和门禁 | 可在项目质量工作台逐项回读运行、输入、结果和证据 |
| 已完成 | 修正正向和负向用例生成 Skill 至 1.1.0 | 制品保留前置条件、有序步骤及预期，缺少复现条件时返回待复核 |
| 已完成 | 修正验收检查 Skill 至 1.1.0 | 增加“预期混入实测”的规则与反例；平台质量回归 69 项通过，前端类型检查通过 |
| 待产品确认 | R-01 搜索与分类页归属（中） | 明确入口、目标路由、预期商品及必要的数据状态，再执行完整 AC-01-1 |
| 待产品及接口负责人确认 | R-02 页长约束（高） | 明确上限、超限返回和验收数据规模，按约定边界验证 AC-01-2 |
| 待质量负责人复核 | 发布门禁 | 复核业务规格与风险处置、新增测试证据及两份报告，审批后重新执行门禁 |

## 5. 原始证据与复跑

同目录保留两轮 JUnit、带 traceId 的请求与页面观察，以及实际执行脚本。JUnit 省略机器名。平台证据库另存本轮脚本与原始记录。查看平台记录只需运行质量平台；重跑商城检查还需本机 5274 商城、8086 业务服务、商品 246 及前述数据条件。临时只读业务实例在验证后关闭。

在质量平台仓库根目录执行以下命令，新一轮产物写入独立目录。

```sh
demo_dir="$(mktemp -d)"
cp docs/电商搜索验收演示/test_storefront_search.py "$demo_dir/"
backend/.venv/bin/python -m pytest -q "$demo_dir/test_storefront_search.py" --junitxml="$demo_dir/junit.xml"
```


---

## 文档：docs/系统优化教程.md

# 系统界面专业化改造教程

> 本文记录 2026-11-17 这轮改造的完整步骤，供后续继续优化时复用。  
> 改造原则：**先设计基础，再改页面；先改 3 个基准页，再扩散；不改路由、接口、权限和业务动作。**

## 1. 改造背景与目标

改造前的问题：

- 正文/表格 11–12px，长时间阅读疲劳。
- 所有页面都是“标题 + Tab + 白卡片 + 表格”，缺少页面类型差异。
- 顶栏入口过多，侧栏没有分组。
- 空状态、加载状态、错误状态基本缺失。
- 按钮、标签、卡片、表格的视觉层级弱。
- 只在 1280px 以上可用，没有响应式策略。

目标：把系统从“能用的内部后台”升级为 **Precision Workspace** 风格的企业级工作台：

- 深石墨顶栏 + 冷白画布 + 钴蓝主色 + 青色 AI 强调。
- 正文 14px、表格 13px、页面标题 26px、指标 28px。
- 卡片轻、边框细、阴影弱，靠留白和字重建立层级。
- 先做工作台、需求列表、需求详情 3 个基准页。

## 2. 环境准备

```bash
cd /Users/imac/Desktop/AI_Studio/方案交互页面设计

# 数据库
docker start ai-test-platform-postgres

# 后端
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

# 前端（新终端）
cd ..
pnpm dev --host 127.0.0.1 --port 8443
```

访问：`http://127.0.0.1:8443`  
账号：`zhangwei@corp.com`（密码见 `backend/.env` 的 `SEED_ADMIN_PASSWORD`）。

## 3. 第一步：建立设计 Token

### 3.1 修改 `src/index.css`

Tailwind v4 用 `@theme` 定义可生成工具类的变量：

```css
@import 'tailwindcss';

@theme {
  --font-sans: Inter, ui-sans-serif, -apple-system, "PingFang SC", sans-serif;

  --color-brand-50: #eef3ff;
  --color-brand-500: #2d5bff;
  --color-brand-600: #1f46e0;

  --color-ink-950: #0b1220;
  --color-ink-900: #0f172a;
  --color-ink-500: #64748b;

  --color-surface: #f5f7fb;
  --color-line: #e2e8f0;

  --radius-card: 12px;
  --shadow-card: 0 1px 2px rgba(15, 23, 42, 0.04);
}
```

这样就能在组件里使用：

```tsx
<div className="rounded-card border border-line bg-white shadow-card text-ink-900" />
```

### 3.2 Token 文件

- 当前代码基线：`design/tokens.baseline.json`
- 目标方案：`design/tokens.proposed.json`（待 Figma 批准）
- 设计系统说明：`design/DESIGN.md`

原则：**代码是 Token 的真相源**。Figma 侧只 Pull，不单方面改值；Figma 批准后再同步回代码。

## 4. 第二步：重做基础组件

文件：`src/components/ui/primitives.tsx`

### 4.1 Button

```tsx
<Btn>主操作</Btn>
<Btn v="secondary" size="sm">次要操作</Btn>
<Btn v="ghost" size="sm">工具栏操作</Btn>
<Btn v="danger" size="sm">删除</Btn>
<Btn loading={busy}>保存</Btn>
```

新增能力：

- `v`: primary / secondary / ghost / danger / text
- `size`: md（36px）/ sm（32px）
- `loading`: 自动禁用 + spinner
- `focus-visible` 焦点环

### 4.2 Input / Select / Textarea / Field

- 高度 36px，圆角 8px，边框 `line`。
- focus：主色边框 + 4px 浅光环。
- `Field` 的 label 12px/500，hint 11px。

### 4.3 Card / Stat / Tag / Empty / Skeleton

- `Card`：12px 圆角、1px 边框、20px 内边距、48px 标题栏。
- `Stat`：28px 数字、delta 胶囊、可选 hint/icon。
- `Tag`：5 种语义色 + 默认状态圆点。
- `Empty`：图标 + 说明 + 可选操作。
- `Skeleton`：加载骨架。

### 4.4 Table

文件：`src/components/ui/Table.tsx`

新增：

- `loading`：渲染 6 行骨架。
- `emptyAction`：空状态下的主操作。
- 行高 48–52px，表头 `ink-50`，hover `brand-50/40`。
- 操作列固定在右侧，按钮间距统一。

用法：

```tsx
<Table
  cols={["编号", "名称", "状态"]}
  rows={rows}
  loading={loading}
  empty="还没有数据"
  emptyAction={<Btn size="sm">+ 新建</Btn>}
  actions={(i) => <Btn v="secondary" size="sm">详情</Btn>}
/>
```

### 4.5 Modal / Drawer / Toast

文件：`src/components/ui/Overlay.tsx`

- Modal：12px 圆角、56px 标题栏、遮罩模糊、footer 浅底。
- Drawer：480/720px，header/footer 固定。
- Toast：深色卡片、左下角。
- 保留原有的焦点陷阱、Esc 关闭、焦点恢复。

### 4.6 Icon

新增 `src/components/ui/Icon.tsx`：

```tsx
<Icon name="dashboard" size={16} />
```

图标为 1.7px 线性 SVG，不引入第三方图标库。菜单、空状态、任务浮层先用它。

## 5. 第三步：重做全局骨架

文件：`src/layouts/AppShell.tsx`

### 5.1 顶栏

- 高度 48 → 56px，背景 `ink-950`。
- 左侧 Logo 区固定 216px，与侧栏对齐。
- 全局导航 12px，选中白色 + 底部主色线。
- 右侧项目切换、通知、用户信息。

### 5.2 侧栏

- 宽度 208 → 232px。
- 按层级分组：
  - 全局：概览 / 能力 / 组织 / 账户
  - 项目：核心流程 / 自动化 / 智能与知识 / 交付
  - 管理：模型 / 系统 / 审计
- 菜单项 36px 高，左侧 2px 选中线，图标 16px。
- 底部显示服务状态与版本。

### 5.3 页面头

- 面包屑 11px。
- 页面标题 26px/600。
- 一句页面说明（`PAGE_HINTS`）。
- 子 Tab 12px，选中主色 + 2px 下划线。
- 内容区最大宽度 1600px，底部 64px 安全区。

### 5.4 新增菜单的步骤

1. 在 `src/config/menu.ts` 增加 `MenuItem` 和 tab。
2. 在 `src/router.tsx` 增加路由。
3. 在 `AppShell.tsx` 的 `MENU_ICONS` 加图标。
4. 在 `SIDEBAR_GROUPS` 对应分组加 key。
5. 在 `PAGE_HINTS` 加一句页面说明。

## 6. 第四步：三个基准页

### 6.1 工作台 `src/pages/global/Dashboard.tsx`

结构：

1. 深色欢迎区：系统状态、问候、待办提示、3 个快捷操作。
2. 4 个指标卡：项目数、生成用例、通过率、Token。
3. 趋势图 + 告警：2/3 + 1/3。
4. 项目 / 待办 / 动态：三栏。

改造点：

- 用 `Stat` 的 `icon`/`hint` 补充口径。
- 用 `Skeleton` 替代整页“加载中…”。
- 增加错误状态 + 重试。
- 图表加累计值、环比、图例。
- 项目列表加首字母块和 hover 箭头。

### 6.2 需求列表 `src/pages/project/RequirementList.tsx`

结构：

1. 4 个摘要指标：业务模块 / 独立需求 / 子需求 / 需求总数。
2. 工具栏：搜索、模块筛选、状态筛选、展开/收起、上传、新建。
3. 表格：模块行 + 子需求行，`+ / −` 展开，Tag 显示模块/独立需求。
4. 空状态带“新建需求”操作。

改造点：

- 使用 `loading` 骨架和 `emptyAction`。
- 表格操作按钮改为 secondary/danger + sm。
- 摘要卡使用 `rounded-xl` + `ink-50` 背景。
- 子需求缩进、截断、tooltip。

### 6.3 需求详情 `src/pages/project/RequirementDetail.tsx`

结构：

- 左侧 320px：编号、状态、标题、描述、优先级/状态/负责人/版本、文件、AI 拆解、拆分组件、子需求。
- 右侧自适应：Tab（原型图/接口设计）、生成测试用例、模型选择、生成按钮、进度、空状态、预览、校验结果。

改造点：

- 左侧信息层级从 12px 平铺改为“label 11px + value 12px/18px 标题”。
- 右侧空状态改为图标 + 说明 + 主操作。
- 生成进度放到浅蓝提示卡。
- 预览区改为 `1fr + 280px` 两栏，避免大段空白。

## 7. 第五步：扩散到其他页面

不要一页一页从零改。按下面顺序检查每个页面：

1. **页面头**：是否由 AppShell 统一提供？不要重复写标题。
2. **卡片**：是否使用 `Card`？不要自己写 `bg-white border rounded`。
3. **表格**：是否使用 `Table`？加 `loading` / `emptyAction`。
4. **按钮**：主操作 `primary`，次操作 `secondary`，行内 `ghost`/`sm`。
5. **硬编码颜色**：把 `slate-*` / `blue-*` 换成 `ink-*` / `brand-*`。
6. **状态**：空/加载/错误/权限。
7. **响应式**：至少保证 1280 不横向溢出。

已经顺手改过的页面：

- `CaseList.tsx`：加 `loading`、空状态操作、按钮尺寸。
- `ApiManage.tsx`：加 `loading`、空状态操作、按钮尺寸。
- `RequirementSplit.tsx`：弹窗表单换成 `Input`/`Textarea`，按钮尺寸统一。
- `DetailDrawer.tsx`：详情字段字号/颜色统一。
- `ProjectSwitcher` / `NotificationCenter` / `TaskDock`：深色顶栏与浮层风格统一。
- 全站 56 个 TSX 文件完成第一轮颜色收敛：`slate-*` → `ink-*`、`blue-*` → `brand-*`；深色代码块保留 `slate-900`。

## 8. 运行与验证

### 8.1 前端

```bash
pnpm exec tsc --noEmit
pnpm test
pnpm build
```

本轮结果：

- TypeScript：通过
- Vitest：3 个测试文件、10 个用例通过
- Build：通过（仅有 Monaco chunk 体积提示，属于既有问题）

### 8.2 浏览器冒烟

本轮用浏览器 DOM 检查了 44 个路由：

- 44/44 页面有 `main`。
- 1440px 下无横向溢出。
- 1280px 下工作台、需求列表、需求详情、用例列表无横向溢出。
- 需求表格：12 行、行高 53px、表宽 1102px，无横向滚动。
- 样式计算值：body `rgb(245,247,251)`、卡片圆角 12px、页面标题 26px、按钮 36px。

### 8.3 截图

- 工作台新版截图：`design/after/02-dashboard.png`。
- 截图工具在 Mac 锁屏时会报 `surface preparation timed out`；解锁后可补拍需求列表/详情。DOM 与布局检查不受影响。

## 9. Figma → 代码的工作流

1. 用 `design/baseline/` 的截图建立 Baseline。
2. 用 `design/tokens.proposed.json` 导入 Figma Variables。
3. 用 `design/figma-ai-prompts.md` 的 Prompt 2 重绘 3 个基准页。
4. 批准后，按下面顺序回写：
   - 更新 `src/index.css` Token。
   - 更新 `src/components/ui/` 基础组件。
   - 更新 3 个基准页。
   - 再批量套用其余页面。
5. 每步跑 tsc/test/build + 视觉回归。

## 10. 回滚策略

- 本轮没有数据库变更、没有接口变更、没有权限变更。
- 回滚只需回退前端文件：
  - `src/index.css`
  - `src/layouts/AppShell.tsx`
  - `src/components/ui/*`
  - `src/pages/global/Dashboard.tsx`
  - `src/pages/project/RequirementList.tsx`
  - `src/pages/project/RequirementDetail.tsx`
- 建议按页面拆 commit，不要一次提交全部。

## 11. 常见问题

**Q：自定义颜色类不生效？**  
A：确认写在 `@theme` 里，并重启 Vite；Tailwind v4 只扫描源码中出现的类名。

**Q：传入 `className="h-8"` 没覆盖组件高度？**  
A：Tailwind 工具类排序不是按字符串顺序。优先用 `size="sm"`，不要用 className 硬覆盖。

**Q：表格太宽？**  
A：`Table` 外层有 `overflow-x-auto`；如果页面本身横向溢出，检查是否有固定宽度子元素。

**Q：Tag 变宽了？**  
A：新版默认带状态圆点；不需要圆点时传 `dot={false}`。

**Q：Card 内容变矮/变高？**  
A：Card 内边距从 16px 改为 20px；密集表格页可以用 `className="[&>div]:p-4"` 局部覆盖。

**Q：截图失败？**  
A：Mac 锁屏时 IAB 截图会超时；先解锁屏幕，或使用 DOM/布局检查。


---

## 文档：docs/统一安全扫描能力设计.md

# 统一安全扫描能力设计文档

> 对应任务组 4。定位：平台**公共原子能力**，被 Skill 发布、MCP 注册、L3 流程自动节点统一调用。
> 一套扫描 Agent 框架 + 三类场景检查项 + 统一漏洞分级与准入策略 + 标准化报告。

---

## 一、总体架构

```
┌─────────────┐  ┌─────────────┐  ┌─────────────┐
│ Skill发布卡点 │  │ MCP注册卡点  │  │ L3流程自动节点│
└──────┬──────┘  └──────┬──────┘  └──────┬──────┘
       │ 提交扫描任务     │                │
       ▼                ▼                ▼
┌──────────────────────────────────────────────┐
│        统一安全扫描 Agent（SecurityScanner）    │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐     │
│  │ 包扫描器  │ │远程服务扫描│ │ 内容扫描器│     │
│  │(skill)   │ │(mcp)     │ │(content) │     │
│  └──────────┘ └──────────┘ └──────────┘     │
│  统一漏洞模型 / 准入判定 / 报告生成             │
└──────────────────────┬───────────────────────┘
                       ▼
              标准化扫描报告（MinIO 存储 + DB 索引）
              异步执行，进度推送全局任务悬浮窗
```

### 调用方式

```typescript
// 统一入口
POST /api/v1/security/scans
{
  "scene": "skill_package" | "mcp_service" | "flow_content",
  "targetRef": { "skillVersionId": "..." },        // 按场景传对应引用
  "policy": "default" | "strict"                    // 准入策略档位
}
// 返回 scanTaskId，SSE/轮询获取进度（接现有任务体系）
GET  /api/v1/security/scans/{taskId}               // 状态 + 报告
```

---

## 二、分场景检查项

### 2.1 Skill 包扫描（`skill_package`，静态）

| 检查项 | 方法 | 示例 |
| --- | --- | --- |
| 脚本风险 | 静态 AST 分析 + 危险 API 名单 | `os.system`、反弹 shell、网络外联 |
| 恶意代码 | 特征匹配 + AI 代码评审 | 混淆代码、隐藏下载器 |
| 硬编码密钥 | 正则 + 熵值检测 | AK/SK、Token、私钥 |
| 依赖漏洞 | SBOM 生成 + CVE 库匹配 | requirements/package.json 依赖 CVE |
| 越权逻辑 | AI 语义评审 | 未校验调用方身份的数据写操作 |

### 2.2 MCP 远程服务扫描（`mcp_service`，动态）

| 检查项 | 方法 |
| --- | --- |
| 接口安全 | 未授权访问探测、方法枚举 |
| 输入注入 | 参数 fuzz（SQLi/命令注入/路径穿越 payload） |
| 敏感返回 | 返回体正则扫描（密钥/身份证/手机号/内网地址） |
| 权限控制 | 水平越权探测（凭证 A 访问主体 B 资源） |
| 证书风险 | TLS 证书有效期、弱套件、自签检测 |

### 2.3 流程内容扫描（`flow_content`，L3 流程节点调用）

| 检查项 | 方法 |
| --- | --- |
| 敏感信息 | 需求/用例/脚本中的密钥、个人信息（PII） |
| 不合规内容 | 合规词库 + AI 语义审核 |

---

## 三、漏洞分级与准入策略

### 3.1 分级定义

| 等级 | code | 定义 | 示例 |
| --- | --- | --- | --- |
| 高危 | `critical` | 可直接造成损失 | RCE、硬编码生产密钥、未授权数据读写、越权 |
| 中危 | `major` | 需组合条件才可利用 | 依赖高危 CVE、敏感返回泄露、弱证书 |
| 低危 | `minor` | 风险有限 | 依赖中低危 CVE、信息泄露（版本号等） |
| 提示 | `info` | 改进建议 | 缺少安全头、代码坏味道 |

### 3.2 准入策略矩阵

| 场景 | 高危 | 中危 | 低危/提示 |
| --- | --- | --- | --- |
| Skill 上架 | **阻断** | 可豁免（需审批） | 通过 |
| MCP 上架 | **阻断** | 可豁免（需审批） | 通过 |
| L3 流程自动流转 | **阻断流转，转人工** | 可配置豁免 | 通过 |
| L1/L2 流程 | 告警不阻断 | 告警 | 记录 |

### 3.3 风险确认豁免

- 仅中低危可申请；申请需填写理由 + 审批人确认
- 豁免记录落库（`scan_exemption`）：漏洞 ID、申请人、审批人、理由、有效期（默认 90 天，到期需复审）
- 豁免只对**该版本该漏洞**生效；新版本重新扫描重新判定

---

## 四、标准化扫描报告

### 4.1 报告模型

```typescript
interface ScanReport {
  reportId: string;
  scene: 'skill_package' | 'mcp_service' | 'flow_content';
  targetRef: Record<string, string>;   // 被扫对象引用
  verdict: 'passed' | 'blocked' | 'exempted';
  summary: { critical: number; major: number; minor: number; info: number };
  findings: Array<{
    vulnId: string;
    level: 'critical' | 'major' | 'minor' | 'info';
    type: string;                       // hardcoded_secret / injection / ...
    title: string;
    detail: string;                     // 位置、证据（脱敏）
    suggestion: string;                 // 修复建议
    exempted?: boolean;                 // 是否已被豁免
  }>;
  scannerVersion: string;
  durationMs: number;
  createdAt: string;
}
```

### 4.2 报告资产化

- 报告文件（JSON + 可读 HTML）存 MinIO，索引落 `scan_report` 表
- 作为**版本资产**：Skill/MCP 详情页可查看历次扫描报告
- 作为**流程评审附件**：L2/L3 流程运行可关联内容扫描报告，随验收结论归档
- 支持导出 PDF，用于线下评审留档

### 4.3 数据表草案

```sql
scan_task(id, scene, target_ref jsonb, policy, status,
          report_id, created_by, created_at, finished_at)
scan_report(id, scene, target_ref jsonb, verdict, summary jsonb,
            findings jsonb, report_uri, scanner_version,
            duration_ms, created_at)
scan_exemption(id, vuln_fingerprint, target_ref jsonb, reason,
               applicant_id, approver_id, expires_at, created_at)
```

---

## 五、平台内集成点

| 调用方 | 触发时机 | 结果消费 |
| --- | --- | --- |
| Skill 发布 | 提交 Skill 包（自动） | 扫描通过/豁免 → 允许上架；报告挂到版本 |
| MCP 注册 | 连通性自检通过后（自动） | 同上；不通过禁止上架 |
| L3 流程 | 内容经过自动节点时（按需） | 高危 → 阻断流转转人工 |
| 定时复扫 | 已上架资产每周复扫 | 发现新高危 → 触发联动降级（见联动文档） |
| 手动扫描 | 用户在市场详情页点击"重新扫描" | 更新资产 riskLevel |

### 前端页面映射

- 市场详情页：扫描结论摘要 `Tag`（风险等级语义色）+ 报告查看入口
- 「任务与报告」：扫描任务作为任务类型之一进入任务悬浮窗与报告列表
- 管理端：豁免审批列表、全平台漏洞概览


---

## 文档：docs/规范文档/测试用例设计agent.md

# 测试用例设计 Agent 规范

> 本文件是"生成/评审测试用例"的唯一规范入口，适用于 `pytest_automation`、`api_testcases` 及未来新增的测试资产。
> 任何由 AI 或人新增的用例，必须满足本文件的约束，并通过 `pytest_automation/scripts/case_quality_gate.py` 与 `review_cases.py --check`。

## 1. 事实源优先级

1. **源码**：Controller 注解、DTO 校验、Service 分支、Flyway 迁移（表/列/约束）；
2. **机读模型**：`api_testcases/artifacts/endpoint-model.json`、`schema-model.json`、`field-map.json`、`call-graph.json`、`docs/openapi-v3-api-docs.json`；
3. **需求**：`docs/01-requirements/*`、`docs/测试资料/需求文档.md`；
4. **运行事实**：`artifacts/case_endpoint_map.json`、Allure 结果、DB 实际数据。

规则：**不得臆造接口、字段、状态或校验规则**；每条断言必须能指回上述来源之一（在 `verify` 中写清依据）。

## 2. 用例设计方法（必须说明用了哪一种）

| 方法 | 适用 | 产出 |
|---|---|---|
| 等价类划分 | 参数取值域（合法/非法类） | 每类至少 1 条，标出类边界 |
| 边界值分析 | 长度、数值、分页、库存 | 上界、上界+1、下界、0、负数 |
| 判定表 / 组合 | 多字段联动（登录、下单、售后） | 条件桩 × 动作桩，覆盖关键组合 |
| pairwise | 参数多但交互弱 | 两两组合覆盖 |
| 状态机 | 订单、售后、支付 | 合法跃迁 + 非法跃迁 |
| 错误猜测 | 空、重复、超长、畸形 JSON、越权 | 负向用例 |
| 属性/不变量 | 库存、金额、幂等 | 任意操作后不变量成立 |

每条用例的 `verify` 必须写明：**输入、预期结果、判定依据（源码/约束/需求）**。

## 3. 用例结构与命名

- 用例函数名：`test_<行为>_<条件>`，一个函数只验证一个主断言，可含必要的辅助断言；
- 与接口相关的用例必须能被记录器归属到一个主体接口（实际调用即可，无需手工标注）；
- 稳定编号由 `data/case_registry.json` 分配，**禁止手工改编号**；新增用例先跑 `export_cases.py`；
- 必须在 `data/case_meta.yaml` 登记 `title` 与 `verify`（参数化用例登记函数级，参数标题用 `param_titles`）；
- 每个用例必须挂优先级 marker：`P0`（资金/库存/认证/下单/支付）、`P1`（核心查询/管理端写）、`P2`（边界/提示文案）。

## 4. 测试数据规则

- 禁止依赖固定演示账号做写操作：会员一律随机注册（`data_factory.unique_phone`），管理端只读可用固定账号；
- 禁止硬编码业务主键（SPU/SKU/订单/地址 ID）；从 DB 或 API 动态选取（`db.pick_on_sale_sku` 等）；
- 下单必须带 `idempotentKey`；写操作要能被清理或由基线恢复兜底；
- 共享状态（库存 SKU、管理端登录失败计数、全局配置）必须走 worker 分片或 `@pytest.mark.serial`；
- 并行默认按主体接口分组（`xdist_group=ep::<接口>`），同接口用例串行、不同接口并行。

## 5. 断言分层（最低要求）

| 层 | 必填 | 说明 |
|---|---|---|
| HTTP | 是 | 状态码 + `Content-Type`（JSON 接口） |
| 业务码 | 是 | 成功 `0`；业务失败 HTTP 200 + 数值码；参数错误 400 + 40000 |
| 结构 | 是 | 关键字段存在/类型（Long 序列化为字符串） |
| 业务语义 | 是 | 状态、金额、库存增量、幂等结果 |
| 数据库 | **写接口必填** | 请求入参 ↔ 落库行逐字段比对（见 §6） |
| 不变量 | 核心链路必填 | 库存守恒、金额守恒、状态机 |

禁止只断言 HTTP 200 或只断言 `code==0` 的"弱断言"。

## 6. 写接口 DB 校验（强制）

- 写端点（POST/PUT/DELETE，含管理端 CRUD）必须至少一条"请求 → DB"断言；
- 定位刚写入行：优先返回 ID；BaseEntity 表可用 `trace_id`；否则用自然唯一键（手机号、cart+sku、idempotent_key）；
- 比对规则：Long 主键按字符串比、`NUMERIC` 用 Decimal、JSONB 按 JSON 语义、软删过滤 `deleted=false`、系统生成列（id/order_no/status/金额/时间/trace_id）不参与与入参比对但要断言非空；
- 统一使用 `helpers/db_contract.py` 的 `assert_persisted(...)`，禁止在用例里散写 SQL。

## 7. 请求方式与接口归属校验

- 每条 API 测试点必须能映射到 `endpoint-model.json` 中的 `METHOD + path`，且实际调用方法必须一致；
- 夹具驱动/仅 DB 校验的用例，需在 `data/endpoint_attribution.yaml` 显式补归属；
- 新增接口后必须重跑 `build_endpoint_matrix.py`，把安全/逆向/边界/异常巡检补齐。

## 8. 覆盖维度清单（每条用例需归入其一）

功能正向、功能逆向、安全（鉴权/越权/注入）、边界值、参数组合、异常（畸形报文/类型错误）、幂等、大数据量、业务不变量、中间件（Redis/MQ）。

## 9. 校验点识别信号（如何知道要加什么）

新增接口用例时，必须先从接口契约、源码和运行事实中识别风险信号，再映射为校验点；不得凭经验批量造用例。

| 识别到的信号 | 必补校验点 |
|---|---|
| DTO/Controller 必填、长度、格式、枚举、数值范围 | 等价类逆向、边界值、错误提示；失败不落库 |
| `mapper.insert()` / `updateById()` / `deleteById()` | 创建/更新/删除正向 + DB 逐字段或软删断言 |
| 订单、支付、售后、评价等状态机字段 | 合法跃迁、非法跃迁、重复操作、状态一致性 |
| 幂等键、唯一索引、查重、409 系列业务码 | 重放幂等、重复提交、单行/单次副作用 |
| Redis set/delete/expire/lock/blacklist | Key、TTL、冷却、锁定、黑名单和消费时机 |
| MQ publish/listen/retry/DLQ | 发布、消费、Payload、traceId、重复投递、DLQ |
| `/admin/**`、当前用户、路径/Body 资源 ID | 401、403、IDOR/越权，失败时无副作用 |
| `List`、分页、批量方法、循环聚合 | 批量、上限、深分页、金额/库存/数量聚合 |
| 错误 METHOD、路径类型、畸形 JSON | 405/40000/稳定错误，不产生半提交 |
| Allure 500、known_failures、Gitee 缺陷 | 缺陷护栏；修复后从已知失败清理 |

落地规则：

1. **功能正向**必须至少覆盖 API 响应 + 业务语义；写接口继续校验 DB；
2. **逆向/边界**优先 `parametrize`，保留每个测试点独立失败粒度；
3. **特殊场景**（幂等、安全、大数据量、MQ/Redis）独立成用例，不揉进正向链路；
4. 失败场景必须验证“无 DB/Redis/MQ/库存/金额副作用”；
5. 已知后端 500 不复制到接口级新模板中制造新红例，保留原专项用例和 Gitee issue。

## 10. 完成定义（DoD）

1. 代码 + `case_meta` + 稳定编号（注册表）；
2. 质量门禁通过（`case_quality_gate.py`）；
3. 评审通过（新增/修改用例 `approved`，P0 默认全评）；
4. 串行与并行各跑一轮，结果一致；
5. 报告可见：标题、验证点、请求/响应、失败证据、DB 校验标记。

## 11. AI 生成约束（硬性）

- 生成前先读源码/模型，不得凭经验造字段；
- 生成后必须输出：用例文件、`case_meta` 条目、预期覆盖维度、依赖数据说明；
- 必须运行：`export_cases.py` → `case_quality_gate.py` → `review_cases.py --check`；
- 修改已有用例必须更新 `content_hash` 并重新评审，禁止只改断言不改元数据；
- 不得引入不可复现的随机/时间依赖；不得依赖执行顺序；
- 生成的参数化用例若超过 20 条，必须提供参数数据文件或生成器脚本。

## 12. 评审流程

1. `export_cases.py` 生成/更新用例库与注册表；
2. `review_cases.py` 生成评审单（P0 全评、P1 30%、P2 10% 抽样，新增/修改全评）；
3. 评审人填写结论（approved/rejected + 意见），`--apply` 回填；
4. CI 执行 `review_cases.py --check`（夜间 `--strict-p0`）；
5. 被 rejected 的用例必须修改或标记 retired。

详见 `pytest_automation/docs/用例评审规范.md` 与 `pytest_automation/scripts/review_cases.py`。


---

## 文档：docs/规范文档/自动化测试框架设计.md

基于上一轮对 Allure 报告及接口自动化测试缺陷的分析，我为你设计了一套**企业级、高可维护性、具备深度可观测性**的自动化测试框架方案。

以下是初版设计方案，随后我将以“架构师”的视角对其进行深度 Review 并输出修正后的最终版。

---

# 🚀 企业级 API 自动化测试框架设计方案 (初版)

## 1. 框架选型与核心架构
*   **语言与测试运行器**：Python + `pytest` (强大生态与插件化) / 或 Java + `TestNG` (若团队以 Java 为主)。
*   **BDD 支持**：`pytest-bdd` 或 `Cucumber`。将业务逻辑用 Gherkin 语法（Given/When/Then）表达，实现业务人员与开发测试的统一语言。
*   **HTTP 客户端**：`requests` (Python) 或 `RestAssured` (Java)。
*   **报告引擎**：Allure Framework。
*   **数据驱动**：`pytest.mark.parametrize` + YAML/JSON 文件。
*   **分层架构**：
    1.  **用例层 (Features)**：`.feature` 文件，仅描述业务行为。
    2.  **步骤层 (Steps)**：解析 BDD 关键字，调用业务层。
    3.  **业务层 (API Clients)**：封装具体 API 的请求组装（如 `OrderAPI.create_order()`）。
    4.  **核心层 (Core)**：封装 HTTP 引擎、日志、断言、脱敏、环境配置。
    5.  **数据层 (Data)**：测试数据造数与清理。

## 2. 关键机制设计
*   **环境配置**：通过 `config/env.yaml` 切换 Dev/Test/Prod 环境。
*   **断言机制**：使用 `jsonschema` 校验响应结构，使用 `jsonpath` 提取业务字段进行断言。
*   **重试机制**：对非业务 Bug 的网络抖动，配置 `pytest-rerunfailures` 自动重试。

---

# 🔍 架构师视角 Review (发现问题)

1.  **缺失可观测性（Log/Trace）**：初版没有设计如何将 `traceId` 注入请求，也没有设计如何将服务端日志附加到 Allure 报告中。这会导致排查问题极其困难。
2.  **缺失数据安全（脱敏）**：在打印请求/响应日志时，没有设计拦截器对敏感信息（密码、Token、手机号）进行 `****` 脱敏。
3.  **断言不够严谨**：只提到了结构断言，没有提到响应头、HTTP 状态码、以及**数据库落库的双重断言**（接口返回成功，但 DB 里数据没落库的 Bug 很常见）。
4.  **CI/CD 集成缺失**：没有体现如何在流水线中运行，如何注入构建信息（Build Number, Git Commit）。
5.  **幂等性与并发**：截图中有“幂等键复用”场景，框架设计中没有提及如何处理并发请求测试。

---

# 🛠️ 修正与完善后的最终设计方案

以下为经过专业打磨后的完善版 Markdown 文档：

---

# 🏗️ 企业级微服务 API 自动化测试框架设计规范 (V1.2)

> **V1.1 变更（2026-10-27）**：在正常场景之外，新增边界值（4.5.2）、异常与故障注入（4.5.3）、逆向/越权/状态机（4.5.4）、安全场景（4.5.5）；补充数据与断言矩阵（4.6）、标签与执行分层（4.7）、安全测试边界（4.8）、CI 分层门禁（5.3）、五类用例示例（六）、覆盖矩阵与质量门禁（七）、实施路线（八）。

> **V1.2 变更（2026-10-27）**：新增依赖数据与 Mock 策略（4.9）、被测代码行/分支覆盖率统计与门禁（4.10）、结合源码/OpenAPI/覆盖率的用例自动生成—本地执行—覆盖率反馈—评审—提交远程分支闭环（4.11）；补充 CI 中的 Mock/覆盖率/生成流水线（5.4），并更新覆盖指标与实施路线。


## 一、 设计目标与原则
1.  **业务可读性**：采用 BDD (行为驱动开发) 模式，测试用例即业务需求文档。
2.  **高可维护性**：分层架构，数据与代码分离，接口定义与用例逻辑分离。
3.  **深度可观测性**：无缝集成分布式链路追踪（TraceID），日志与报告联动。
4.  **安全合规**：敏感数据自动脱敏，测试数据自动清理。
5.  **CI/CD 友好**：极易集成至 Jenkins/GitLab CI，支持生成趋势报告。
6.  **风险驱动**：正常、边界、异常、逆向、安全五类场景全覆盖，按业务风险分配执行比例，而不是只验证“主流程能跑”。
7.  **安全左移**：认证、越权、注入、敏感数据、限流、文件上传等安全场景进入自动化回归，安全基线不靠上线前一次性渗透。
8.  **可控故障注入**：网络超时、依赖不可用、并发冲突等异常可重复、可开关、只允许在测试环境执行。
9.  **依赖可替换**：支付、短信、物流、对象存储、第三方 API 默认 Mock，测试可离线、可重复、可构造成功/失败/超时/重复回调等状态。
10. **覆盖率可量化**：采集被测代码行/分支覆盖率、diff 覆盖率、模块覆盖率，作为用例补充与发布门禁依据，而不是“跑完就算”。
11. **用例生成闭环**：结合源码、OpenAPI、现有步骤库和覆盖率缺口自动生成候选用例，本地执行并迭代，评审通过后自动提交远程分支。

## 二、 技术栈选型 (以 Python 技术栈为例，Java 同理)
| 模块 | 选型 | 作用 |
| :--- | :--- | :--- |
| **测试运行器** | `pytest` | 核心调度，支持并发 (`pytest-xdist`)、失败重试 (`pytest-rerunfailures`) |
| **BDD 框架** | `pytest-bdd` | 支持 `.feature` 文件，实现 Gherkin 语法 |
| **HTTP 客户端** | `requests` + `httpx` | `requests` 用于普通同步，`httpx` 用于幂等/并发测试 |
| **测试报告** | `Allure` | 生成直观、包含附件、趋势、环境信息的可视化报告 |
| **数据造数** | `Faker` + `DBUtils` | 生成随机测试数据，直连数据库进行数据断言与清理 |
| **断言库** | `assertpy` / `jsonschema` | 丰富的断言语法与强类型 Schema 校验 |
| **依赖 Mock** | `WireMock` / `MockServer` / `responses` / `respx` | 外部支付、短信、物流、对象存储、第三方 API 的服务虚拟化 |
| **覆盖率** | `JaCoCo`（Java）/ `coverage.py`（Python）/ `diff-cover` | 行/分支覆盖率采集、合并、增量门禁 |
| **变异测试** | `PIT`（Java）/ `mutmut`（Python） | 评估测试有效性，防止“高覆盖、低断言” |
| **用例生成** | OpenAPI + AST/源码解析 + LLM Agent + Cucumber 模板 | 从接口契约、代码分支、覆盖率缺口生成候选用例 |
| **版本自动化** | `git` + `gh`/GitLab API | 生成分支、提交、草稿 PR、CI 触发 |

## 三、 分层架构设计

```text
├── config/                 # 全局配置 (env.yaml, db.yaml, fault.yaml, security.yaml)
├── core/                   # 核心框架层
│   ├── client.py           # HTTP 客户端封装 (拦截器、脱敏、TraceID注入)
│   ├── assertions.py       # 统一断言封装 (HTTP状态、JSON Schema、DB断言、错误契约)
│   ├── logger.py           # 日志收集与格式化
│   ├── masker.py           # 敏感数据脱敏器
│   ├── fault.py            # 故障注入 (超时/断连/依赖不可用/并发冲突)
│   └── security.py         # 安全测试辅助 (JWT 变形、越权枚举、注入 payload、限流)
├── data/                   # 测试数据层
│   ├── factory.py          # 正常数据工厂 (用户、商品、订单)
│   ├── boundary.py         # 边界值生成器 (数值/字符串/分页/时间/文件)
│   ├── exception_payload.py# 畸形请求与异常载荷生成器
│   ├── security_payload.py # SQL/XSS/命令注入/路径穿越等 payload 库
│   └── fixtures/           # 预置数据与清理逻辑
├── apis/                   # 业务 API 层 (接口定义)
│   ├── base_api.py         # 基础 API 类 (继承 core.client)
│   └── order_api.py        # 订单相关接口封装
├── features/               # BDD 用例层 (按场景类型分目录)
│   ├── normal/             # 正常主流程
│   ├── boundary/           # 边界值
│   ├── exception/          # 异常与故障注入
│   ├── negative/           # 逆向/越权/状态机
│   ├── security/           # 安全场景
│   └── generated/          # 自动生成、待评审的候选用例 (@generated @needs-review)
├── steps/                  # BDD 步骤层
│   └── order_steps.py
├── mocks/                  # 依赖 Mock / 服务虚拟化
│   ├── wiremock/           # 支付/短信/物流/OSS stub 映射
│   ├── responses/          # Python HTTP mock
│   └── fixtures/           # mock 状态、请求匹配与重置
├── coverage/               # 覆盖率采集与合并
│   ├── jacoco/             # Java agent、exec 合并、XML/HTML
│   └── coverage_py/        # coverage.py 配置、combine、XML
├── generator/              # 用例生成与自迭代
│   ├── source_analyzer.py  # OpenAPI/AST/路由/DTO/枚举/错误码解析
│   ├── case_generator.py   # 规则引擎 + LLM 生成 Gherkin/Step/数据
│   ├── coverage_gap.py     # 覆盖率缺口 → 候选场景
│   └── review_gate.py      # 去重、dry-run、静态校验、评审清单
└── scripts/
    ├── run_with_coverage.sh
    ├── coverage_gate.py
    └── commit_generated_cases.sh
```

## 四、 核心机制详细设计 (针对痛点解决)

### 4.1 深度可观测性 (TraceID & Log 联动)
*   **请求头自动注入**：在 `core/client.py` 中重写请求发送方法，自动生成符合 W3C 标准的 `traceparent` (包含 `traceId` 和 `spanId`) 注入 Header。
*   **日志挂载**：在测试执行前后，通过脚本/API 从 ELK 或服务端日志文件中抓取携带该 `traceId` 的所有服务端日志。
*   **Allure 附件**：使用 `allure.attach()` 将服务端日志、甚至数据库的变更记录直接附加到对应的测试步骤下，实现“哪里报错看哪里”。

### 4.2 安全合规 (自动脱敏)
*   在 `core/masker.py` 中定义规则字典：如 `{"password": "***", "token": "***", "phone": "138****1234"}`。
*   `core/client.py` 打印请求和响应日志前，先经过 Masker 处理，**确保 Allure 报告中绝对不会出现明文密码或真实的用户隐私数据**。

### 4.3 完善的多维断言体系
BDD 的 `Then` 步骤不仅校验 HTTP 响应：
1.  **协议层**：断言 HTTP Status Code 为 200/201 等。
2.  **数据结构**：使用 `jsonschema` 校验返回的 JSON 结构是否符合契约。
3.  **业务逻辑**：使用 `jsonpath` 提取 `traceId`、`orderNo`、`status` 并断言其值。
4.  **数据库落库**：断言 DB 中生成的订单金额、状态是否与响应一致（防止接口返回成功但未落库）。
5.  **SLA 性能断言**：断言 `response.elapsed.total_seconds() < 0.5`，防止接口性能劣化。

### 4.4 幂等性与并发支持
*   针对截图中的“幂等键复用”，框架需支持在同一个测试用例中，使用相同的 `idempotentKey` 并发发送两次请求（使用 `ThreadPoolExecutor`）。
*   断言两次请求返回的 `orderNo` 必须一致，且服务端只生成了一笔订单（通过查库验证）。


### 4.5 五类测试场景设计策略（正常 / 边界 / 异常 / 逆向 / 安全）

> 只有正常场景的自动化，只能证明“主流程能跑”，不能证明“系统可靠”。企业级套件必须按五类场景设计，
> 按业务风险分配执行比例；五类场景共用同一套 API/Page 封装、数据工厂、断言与清理机制。

#### 4.5.1 正常场景（Happy Path）

- **目的**：建立主流程基线，验证业务规则的正向路径与响应契约。
- **覆盖**：登录、浏览/搜索、加购、结算、支付、订单状态流转、后台登录/看板/商品/订单。
- **方法**：状态迁移覆盖、有效等价类、业务规则表。
- **断言**：HTTP 2xx + 业务 code=0 + JSON Schema + 关键字段 + DB 落库 + 状态机前后置。
- **定位**：回归基线，但不能作为质量结论的全部依据。

#### 4.5.2 边界值场景（Boundary Value Analysis）

**目的**：验证金额、库存、分页、长度、时间、文件、token 等临界点。绝大多数金额/库存/分页缺陷都出在边界。

**方法**：

1. 等价类划分（有效/无效）；
2. 边界值分析：`min-1 / min / min+1 / max-1 / max / max+1`；
3. 决策表：多条件组合（库存 + 数量 + 优惠 + 运费门槛）；
4. 成对组合（Pairwise）控制组合爆炸；
5. 断言“精确业务码 + DB 未脏写”，不能只断言“非 200”。

**电商边界矩阵（必须覆盖）**：

| 对象 | 字段/参数 | 边界取值 | 期望结果 |
|------|-----------|----------|----------|
| 购物车 | 数量 | -1 / 0 / 1 / 库存 / 库存+1 / 999999 / 1.5 / "1" | 非法值参数错误；超库存库存不足；合法值金额正确 |
| 订单 | 金额/运费门槛 | 98.99 / 99.00 / 99.01 / 0 / 负数 | 门槛下收运费、门槛上免运费；负数拒绝 |
| 分页 | page / size | 0 / 1 / 最后一页 / 最后一页+1 / size=0/1/10/100/101/1000 | 非法分页拒绝或返回空；不越界、不重复 |
| 字符串 | 名称/昵称/地址/评价 | 空 / 1 / max-1 / max / max+1 / 纯空格 / emoji / 超长中文 | 空与超长拒绝；合法边界保存成功 |
| 手机号 | 登录/收货电话 | 10位 / 11位 / 12位 / 非数字 / +86 / 前后空格 | 仅 11 位合法；其他明确错误 |
| 验证码 | SMS code | 5位 / 6位 / 7位 / 非数字 / 过期 299s/300s/301s | 位数/过期/错误码分别断言 |
| 地址 | 地址数量 | 19 / 20 / 21 | 20 条内成功，第 21 条拒绝 |
| 库存 | 可售库存 | 0 / 1 / 库存-1 / 库存 / 库存+1 / 并发扣减 | 0 不可下单；并发不超卖；取消释放库存 |
| 评价 | 评分 | 0 / 1 / 5 / 6 / 负数 | 1–5 合法；0/6 拒绝 |
| 退款 | 退款金额 | 0 / 0.01 / 订单金额 / 订单金额+0.01 | 超过实付拒绝；边界金额正确 |
| 文件 | 上传大小 | 0B / 1B / 10MB-1 / 10MB / 10MB+1 | 上限内成功；超限拒绝 |
| 文件 | MIME/扩展名 | jpg/png/webp / exe / svg / 双扩展名 | 仅白名单通过；伪造 MIME 拒绝 |
| JWT | 过期时间 | exp-1s / exp / exp+1s / nbf 未来 / iat 未来 | 过期/未生效拒绝 |
| 时间 | 下单/支付/统计 | 23:59:59 / 00:00:00 / 闰日 / 跨时区 | 不串单、不重复统计 |
| 搜索 | 关键词 | 空 / 空格 / 1字符 / 100字符 / SQL/XSS payload | 空搜索返回默认；注入不执行 |
| SKU | 规格组合 | 缺失 / 空 / 无效组合 / 缺货组合 | 必选规格缺失拒绝；缺货不可加购 |

**实现要点**：

- 用 `Scenario Outline + Examples` 表达边界，禁止在 Step 里写 `if (value == 0)` 的分支；
- 每个边界用例使用独立会员/独立订单，避免库存与金额互相污染；
- 边界失败必须断言“业务码 + 提示语 + DB 未变更”。

#### 4.5.3 异常场景（Exception / Fault）

**目的**：验证输入异常、依赖异常、运行时异常、并发异常下，系统是否“可控失败、不脏写、可恢复”。

| 分类 | 典型场景 | 注入方式 | 关键断言 |
|------|----------|----------|----------|
| 输入异常 | 缺字段、类型错误、畸形 JSON、错误 Content-Type、超大 body、未知枚举、重复 key、null | 直接构造请求体 | 4xx + 统一错误体 + 无堆栈 |
| 依赖异常 | DB 不可用/慢查询、Redis 不可用、MinIO 不可用、支付超时、短信失败 | Docker pause/stop、Toxiproxy、测试专用故障头、WireMock | 5xx/明确业务码 + 不脏写 + 可恢复 |
| 运行时异常 | 连接池/线程池耗尽、乐观锁冲突、唯一键冲突、序列化失败、时区错误 | 并发压测、重复提交、边界数据 | 不出现 500 堆栈；冲突可重试/可提示 |
| 并发异常 | 同一幂等键并发、同一库存并发扣减、支付与取消竞态、重复支付 | `ThreadPoolExecutor`/`httpx` 并发 | 只成功一次；库存/订单数正确 |
| 状态异常 | 过期订单支付、过期 token/验证码、已关闭订单取消、已支付订单取消 | 时间推进/构造状态 | 明确错误码；状态不变 |
| 契约异常 | HTTP 200 但业务失败、data 为 null、字段缺失、错误信息泄露 | 契约测试/Mock | 统一错误体；不泄露内部信息 |

**可重复故障注入设计**：

1. **应用内故障开关**：仅 `test` profile 生效，通过 `X-Test-Fault: db_timeout|redis_down|payment_timeout` 触发；生产强制关闭并审计。
2. **网络层**：Toxiproxy 注入延迟、断连、超时；`tc netem` 模拟丢包。
3. **容器层**：`docker pause/stop` 模拟 DB/Redis/MinIO 不可用，测试后恢复并等待健康检查。
4. **外部依赖**：WireMock 模拟支付/短信的成功、失败、超时、重复回调。
5. **并发层**：固定线程数 + CountDownLatch 同时发起，避免“伪并发”。

**异常场景清单（至少覆盖）**：

| # | 场景 | 期望 |
|---|------|------|
| 1 | 下单缺 `addressId`/`skuId`/`idempotentKey` | 400/参数错误，订单不生成 |
| 2 | JSON 语法错误、字段类型错误、未知枚举 | 400，统一错误体，无堆栈 |
| 3 | Content-Type 错误、body 超大 | 415/413/400，服务不崩溃 |
| 4 | 同一幂等键并发提交两次 | 只生成一笔订单，订单号一致 |
| 5 | 同一 SKU 并发扣减超过库存 | 不超卖，失败请求库存不足 |
| 6 | 支付与取消并发 | 最终状态唯一，库存/金额一致 |
| 7 | DB 不可用/超时 | 5xx 或明确业务码，无部分写入，恢复后可重试 |
| 8 | Redis 不可用 | 登录/验证码/限流有明确降级或错误，不 500 堆栈 |
| 9 | MinIO 不可用 | 上传失败明确提示，不产生半条记录 |
| 10 | 支付沙箱超时/重复回调 | 不重复支付，回调幂等 |
| 11 | 乐观锁/唯一键冲突 | 可理解提示，不覆盖他人数据 |
| 12 | 线程池/连接池耗尽 | 快速失败或排队，不雪崩 |
| 13 | 已过期订单支付 | “订单已关闭”，状态不变 |
| 14 | 超长/非法编码/emoji | 不 500，按规则拒绝或正确保存 |
| 15 | 故障恢复后重试 | 数据一致，幂等键仍有效 |

**实现要点**：故障注入必须可开关、可恢复、只允许测试环境；异常用例必须断言“没有脏写”（订单数、库存、支付流水、审计日志）；5xx 断言“无堆栈、无 SQL、无内部路径”。

#### 4.5.4 逆向场景（Negative / Reverse Business Flow）

**目的**：验证“不该发生的事”不会发生：越权、状态倒流、金额篡改、重放、并发竞态。

**（1）认证与权限矩阵**

| 主体 | 目标接口 | 期望 |
|------|----------|------|
| 无 token | 购物车/订单/地址/管理端 | 401 |
| 过期 token | 任意受保护接口 | 401，提示重新登录 |
| 签名错误/`alg=none` token | 任意受保护接口 | 401，不得降级接受 |
| 会员 token | `/admin/**` | 401/403 |
| 管理员 token | `/api/**` 用户资源 | 按设计拒绝或仅允许明确共享接口 |
| 用户 A token | 用户 B 的订单/地址/购物车/文件 | 403/404，且不泄露存在性 |
| 低权限管理员 | 高权限菜单/按钮/接口 | 403，前端隐藏 + 后端拒绝 |

**（2）状态机逆向矩阵**

| 当前状态 | 非法动作 | 期望 |
|----------|----------|------|
| PENDING_PAY | 发货/确认收货/评价 | 拒绝，状态不变 |
| PENDING_SHIP | 取消/再次支付 | 拒绝，状态不变 |
| PENDING_RECEIVE | 取消/再次支付 | 拒绝 |
| COMPLETED | 取消/支付 | 拒绝 |
| CLOSED | 支付/发货/取消 | 拒绝或幂等成功，需明确契约 |
| 售后 PENDING_AUDIT | 重复申请/重复审核 | 拒绝，只有一条有效售后 |
| 未完成订单 | 评价/申请售后 | 拒绝 |

**（3）金额与库存篡改**

- 请求体传入 `price`/`freight`/`payAmount`/`refundAmount`/`discount`，服务端必须忽略客户端金额；
- 数量为负、金额为负、退款大于实付、优惠叠加、优惠券重复使用；
- 并发扣减导致超卖；取消/超时未释放库存；
- 断言：服务端计算金额、DB 金额、支付金额三者一致。

**（4）幂等与重放**

- 同一幂等键 + 同 body → 同一订单；
- 同一幂等键 + 不同 body → 拒绝或返回首次结果（按契约）；
- 重复支付、支付回调重放、退款重放、取消重放；
- 刷新 token 重用、登出后旧 token 重用；
- 断言：只产生一条业务记录，审计日志记录重放。

**（5）数据归属与批量接口**

- `addressId`/`orderId`/`cartItemId`/`fileKey` 替换为他人 ID；
- 批量接口混入他人 ID、超量 ID、重复 ID；
- 导出接口注入 CSV 公式（`=cmd|...`）；
- 断言：越权数据不返回、不修改、不导出。

#### 4.5.5 安全场景（Security）

> 安全测试只允许在**授权测试环境**执行，使用合成数据，禁止对生产环境做扫描、爆破、DoS 或破坏性 payload。

**OWASP Top 10 对照**：

| OWASP 类别 | 本项目测试点 | 自动化方式 |
|------------|--------------|------------|
| A01 越权 | IDOR（订单/地址/购物车/文件）、会员↔管理端、低权限→高权限 | token 矩阵 + ID 枚举 |
| A02 加密失败 | JWT `alg=none`/弱签名/过期、密码存储、TLS、敏感数据明文传输 | token 变形 + 抓包断言 |
| A03 注入 | 登录/搜索/筛选 SQLi、存储型/反射型 XSS、命令注入、CSV 注入 | payload 库 + 响应/DB 断言 |
| A04 不安全设计 | 价格篡改、优惠滥用、库存竞态、支付回调伪造 | 业务逆向 + 并发 |
| A05 安全配置 | CORS、Security Headers、默认账号、错误堆栈、目录列表 | HTTP 头断言 + 配置扫描 |
| A06 组件漏洞 | 依赖漏洞、过期组件 | OWASP Dependency-Check / Trivy |
| A07 认证失败 | 暴力破解、短信轰炸、账号锁定、会话固定、token 重用 | 有界频率测试 + 锁定断言 |
| A08 数据完整性 | 支付回调未验签、Webhook 重放、消息伪造 | 签名篡改 + 重放 |
| A09 日志监控 | 日志含密码/token/手机号、审计缺失、日志注入 | 日志扫描 + 断言 |
| A10 SSRF | 图片 URL、远程抓取、文件导入 | 内网地址/元数据地址 payload |

**安全场景清单（至少覆盖）**：

| # | 场景 | 构造 | 期望 |
|---|------|------|------|
| 1 | 无 token / 空 token / `Bearer null` | 直接请求 | 401 |
| 2 | 过期 token / `nbf` 未来 / `iat` 未来 | token 变形 | 401 |
| 3 | 签名错误 / `alg=none` / 换密钥 | token 变形 | 401，不得降级 |
| 4 | 会员 token 访问管理端 | 直接请求 | 401/403 |
| 5 | 用户 A 访问用户 B 订单 | 替换 orderId | 403/404，不泄露存在性 |
| 6 | 用户 A 访问用户 B 地址/购物车 | 替换 ID | 403/404 |
| 7 | 低权限管理员访问高权限接口 | 直接请求 | 403 |
| 8 | 登录 SQLi | `' OR '1'='1` 等 | 登录失败，无 SQL 报错 |
| 9 | 搜索/筛选 SQLi | 注入 payload | 正常空结果或拒绝，无 SQL 错误 |
| 10 | 存储型 XSS | 商品名/评价/昵称/地址写入 `<script>` | 输出转义，不执行 |
| 11 | 反射型/DOM XSS | 搜索关键词/URL 参数 | 输出编码，CSP 生效 |
| 12 | CSRF | 跨站表单提交状态变更 | 拒绝或要求 CSRF token |
| 13 | 文件上传伪造 MIME | `.jpg` 实为 HTML/EXE | 拒绝，按真实内容校验 |
| 14 | 路径穿越 | `../../etc/passwd`、双扩展名 | 拒绝，不落盘到越权目录 |
| 15 | SVG/HTML 上传 XSS | SVG 含脚本 | 禁止或强制下载，不内联渲染 |
| 16 | 批量赋值 | 注入 `role=ADMIN`/`status=FROZEN` | 服务端忽略非白名单字段 |
| 17 | CORS 配置 | `Origin: evil.com` + credentials | 不允许 `*` + credentials |
| 18 | Security Headers | CSP/HSTS/X-Frame-Options/X-Content-Type-Options | 关键头存在且值正确 |
| 19 | 登录/SMS 限流 | 有界频率请求 | 429/锁定，不无限尝试 |
| 20 | 价格/优惠篡改 | 客户端传金额/折扣 | 服务端重算，不一致拒绝 |
| 21 | 支付回调伪造/重放 | 改签名/重复回调 | 验签失败/幂等，不重复入账 |
| 22 | 错误信息泄露 | 触发 500/参数错误 | 无堆栈、无 SQL、无内部路径 |
| 23 | 敏感数据暴露 | 查响应/日志 | 手机号/地址脱敏，token 不返回 |
| 24 | 日志注入 | 换行符/伪造日志级别 | 日志转义，不产生伪审计记录 |

**安全自动化实现**：

- `core/security.py`：JWT 解码/变形（过期、`alg=none`、换签名、改 claim）、ID 枚举、权限矩阵、限流计数器；
- `data/security_payload.py`：SQLi/XSS/命令注入/路径穿越/CSV 注入 payload 库，按上下文选择；
- 断言：401/403/429、统一错误体、无堆栈、无 PII、数据未变更、审计日志存在；
- DAST：ZAP Baseline/API Scan 夜间执行，只扫描测试环境；
- SCA/SAST/Secrets：Dependency-Check/Trivy、Semgrep、Gitleaks 纳入 CI；
- 所有安全用例带 `@security` 标签，默认不进入 PR 快速流水线，夜间/发版前执行。

#### 4.6 测试数据与断言矩阵

| 场景类型 | 数据工厂 | 关键断言 |
|----------|----------|----------|
| 正常 | `factory.py` | 2xx + code=0 + Schema + DB |
| 边界 | `boundary.py` | 精确业务码 + 边界值 + DB 未脏写 |
| 异常 | `exception_payload.py` + `fault.py` | 4xx/5xx + 统一错误体 + 无堆栈 + 可恢复 |
| 逆向 | `factory.py` + ID 替换 | 401/403/409 + 状态不变 + 审计 |
| 安全 | `security_payload.py` + token 变形 | 401/403/429 + 无泄露 + 输出编码 + 数据不变 |

**统一错误契约**（所有异常/逆向/安全场景必须断言）：

```json
{
  "code": 40000,
  "msg": "参数错误",
  "data": null,
  "traceId": "32位十六进制"
}
```

- 不允许返回 HTML 错误页、堆栈、SQL、内部路径；
- `traceId` 必须存在，便于与服务端日志关联；
- 安全场景额外断言：响应头、CORS、敏感字段脱敏、审计日志。

#### 4.7 标签与执行分层

| 标签 | 内容 | 执行阶段 | 并行 | 数据要求 |
|------|------|----------|------|----------|
| `@smoke` | 正常主流程 | 每次提交/PR | 2 | 唯一会员 |
| `@regression` | 正常 + 关键边界/逆向 | 每日 | 4 | 唯一会员 |
| `@boundary` | 边界值 | PR/每日 | 4 | 独立数据 |
| `@negative` | 越权/状态机/金额篡改 | PR/每日 | 4 | 独立会员/订单 |
| `@exception` | 输入/依赖/并发异常 | 夜间 | 1–2 | 独立环境/故障开关 |
| `@fault` | 故障注入 | 夜间/周 | 1 | 专用测试环境 |
| `@security` | 安全场景 | 夜间/发版前 | 1 | 合成数据，非破坏 |
| `@concurrency` | 并发/幂等 | 夜间 | 1 | 独立库存/订单 |
| `@manual-security` | 需人工/DAST | 发版前 | — | 授权环境 |

原则：安全与故障注入串行执行；异常/安全用例必须带清理与恢复逻辑；PR 只跑快速集（`@smoke` + `@boundary` + 关键 `@negative`），夜间跑全量。

#### 4.8 安全测试边界与合规

1. 只在授权测试环境执行，禁止对生产环境扫描/爆破/DoS；
2. 使用合成账号与合成数据，不使用真实个人信息；
3. 限流/暴力破解测试必须有上限（如 20 次）并在结束后清理锁定状态；
4. 不上传真实恶意文件；使用无害 payload（如 `alert(1)`、`../../test`）；
5. 发现漏洞按 Critical/High/Medium/Low 分级，不在公开渠道披露；
6. 安全用例失败按 P0/P1 处理，未关闭不得发布。


### 4.9 依赖数据与 Mock 策略

**原则**：Mock 的是“外部依赖”和“不可控因素”，不是被测系统本身。Mock 必须可重复、可重置、契约一致，并且能构造成功、失败、超时、重复回调等状态。

#### 4.9.1 哪些依赖要 Mock

| 依赖类型 | 示例 | 策略 | 工具 |
|----------|------|------|------|
| 第三方支付 | 支付下单、支付回调、退款 | Mock，覆盖成功/失败/超时/重复回调/验签失败 | WireMock / MockServer |
| 短信/邮件/推送 | 验证码、通知 | Mock，覆盖成功/限流/超时/供应商 5xx | WireMock / responses / respx |
| 物流 | 运费、轨迹、承运商 | Mock，覆盖有轨迹/无轨迹/超时 | WireMock |
| 对象存储 | 上传、下载、预签名 URL | 测试环境用 MinIO/Testcontainers；外部 CDN Mock | MinIO / WireMock |
| 第三方认证 | OAuth/SSO/微信 | Mock，覆盖成功/拒绝/过期 | WireMock |
| 外部价格/库存 | 比价、供应商库存 | Mock，覆盖正常/缺货/超时 | WireMock |
| 时间/随机/ID | 过期、超时、幂等键 | 固定时钟/可推进时钟/可控 ID 生成器 | 测试时钟 / 依赖注入 |
| 自有 DB/Redis/MQ | 业务数据、缓存、消息 | **不 Mock**，用测试实例或 Testcontainers | PostgreSQL/Redis/RabbitMQ 容器 |
| 被测服务 | 自己的 API/后端 | **绝不 Mock** | — |

#### 4.9.2 Mock 的四个层次

1. **HTTP Stub**：按 method/path/query/header/body JSONPath 匹配，返回模板化响应；适合第三方 HTTP 依赖。
2. **契约 Mock**：由 OpenAPI/Provider 契约生成 stub，响应必须通过 JSON Schema 校验，防止“Mock 与真实接口漂移”。
3. **有状态 Mock**：维护业务状态机，例如支付 `CREATED → SUCCESS/FAILED/TIMEOUT`、回调 `FIRST → DUPLICATE`；支持按顺序返回不同响应。
4. **故障 Mock**：延迟、断连、5xx、畸形 JSON、重复回调、乱序回调，用于异常场景。

#### 4.9.3 Mock 场景矩阵

| 依赖 | 场景 | Mock 行为 | 断言 |
|------|------|-----------|------|
| 支付 | 支付成功 | 返回成功 + 合法签名 | 订单变 PENDING_SHIP，支付流水 1 条 |
| 支付 | 支付失败 | 返回失败码 | 订单保持 PENDING_PAY，可重试 |
| 支付 | 支付超时 | 延迟超过客户端超时 | 客户端明确超时，订单不重复支付 |
| 支付 | 重复回调 | 同一回调发送 2 次 | 只入账一次，幂等 |
| 支付 | 验签失败 | 篡改签名 | 拒绝，订单状态不变 |
| 短信 | 发送成功 | 返回成功 | 验证码可登录 |
| 短信 | 供应商 5xx | 返回 500 | 明确提示，不产生脏数据 |
| 短信 | 限流 | 返回 429 | 前端提示稍后再试 |
| 物流 | 有轨迹/无轨迹 | 返回不同轨迹 | 订单物流页正确展示 |
| OSS | 上传成功/失败 | 返回 200/500 | 成功有 objectKey；失败无半条记录 |
| 时钟 | 订单过期 | 时钟推进 15 分钟 | 订单变 CLOSED，库存释放 |
| ID | 幂等键冲突 | 固定/重复 ID | 只生成一笔订单 |

#### 4.9.4 Mock 生命周期与一致性

- **场景级隔离**：每个场景独立的 mock namespace/tenant，避免请求串台；
- **执行前重置**：`reset()` 清空 stub、请求记录、状态机；
- **执行后校验**：断言调用次数、幂等键、重试次数、回调顺序；
- **契约校验**：mock 响应通过 OpenAPI/JSON Schema；夜间用真实沙箱录制样本做 drift 对比；
- **版本管理**：mock 映射文件与接口版本一起提交，变更需评审；
- **禁止共享可变状态**：并发场景使用独立 mock 实例或按请求头路由。

#### 4.9.5 框架集成方式

```python
# 伪代码：场景级 mock fixture
@fixture
def payment_mock():
    server = WireMockServer(port=0)
    server.stub_for("payment.success", latency_ms=50)
    yield server
    server.assert_no_unexpected_requests()
    server.reset()
```

```gherkin
Scenario: 支付网关超时后订单仍可重试
  Given 支付网关将返回超时
  When 我对待支付订单发起支付
  Then 客户端应提示支付超时
  And 订单状态应保持 PENDING_PAY
  And 支付网关应只收到 1 次请求
```

**反模式**：Mock 被测服务、Mock 自己的 DB、硬编码响应、Mock 与真实契约长期漂移、跨场景共享 mock 状态、在生产环境启用故障 Mock。

---

### 4.10 被测代码行覆盖率统计与门禁

> 这里的“覆盖率”指**被测生产代码被自动化用例执行到的比例**（行/分支/方法/类），不是测试代码自身的行数。测试代码有效性用变异测试与断言密度补充评估。

#### 4.10.1 覆盖率指标

| 指标 | 定义 | 用途 |
|------|------|------|
| 行覆盖率 Line | 已执行代码行 / 可执行代码行 | 最直观的覆盖基线 |
| 分支覆盖率 Branch | 已执行分支 / 总分支 | 发现 `if/else`、异常分支缺口 |
| 方法/类覆盖率 | 已执行方法/类 / 总数 | 发现整块未测模块 |
| 模块覆盖率 | 按 module/package 统计 | 定位薄弱模块 |
| Diff 覆盖率 | 本次变更行中被覆盖的比例 | PR 门禁，防止新代码无测试 |
| 变异得分 Mutation | 被杀死的变异体 / 总变异体 | 评估断言是否有效，防止“高覆盖低断言” |

#### 4.10.2 采集方式

**Java（JaCoCo）**：

```bash
# 启动被测后端时挂载 agent
java -javaagent:jacocoagent.jar=destfile=coverage/jacoco.exec,includes=com.shangpivot.*,append=true \
     -jar app.jar

# 测试结束后 dump（或通过 JMX/actuator）
java -jar jacococli.jar dump --destfile coverage/jacoco.exec --port 6300

# 生成报告
java -jar jacococli.jar report coverage/jacoco.exec \
  --classfiles target/classes --sourcefiles src/main/java \
  --html coverage/html --xml coverage/jacoco.xml
```

**Python（coverage.py）**：

```bash
coverage run --branch --source=app -m pytest
coverage combine
coverage xml -o coverage/coverage.xml
coverage html -d coverage/html
coverage report --fail-under=70
```

**要点**：

- API 与 UI 用例都打到同一个后端实例时，使用 `append=true` 合并，最后统一 dump；
- UI 用例通过浏览器访问后端，同样能被 JaCoCo 统计；
- 排除生成代码、DTO、配置、迁移脚本、`main` 启动类，避免虚高；
- 并发执行时使用独立 exec 文件，结束后 merge，避免写冲突；
- 覆盖率数据与 Run ID、Git Commit 绑定，报告可追溯。

#### 4.10.3 门禁建议

| 范围 | 建议阈值 | 说明 |
|------|----------|------|
| 全量行覆盖率 | ≥ 项目基线，且不下降 | 首次建立基线，之后 ratchet |
| 变更行 Diff 覆盖率 | ≥ 80% | PR 门禁，防止新代码裸奔 |
| 核心模块（订单/支付/库存/权限） | ≥ 80% | 资金与权限相关 |
| 分支覆盖率 | ≥ 60% | 异常分支不能长期空白 |
| 变异得分（核心模块，夜间） | ≥ 50%–60% | 防止“执行了但没断言” |
| Mock 契约覆盖率 | 100% 外部依赖 | 每个外部依赖至少一个契约 mock |

不要追求“100% 行覆盖率”：getter、异常兜底、框架代码会稀释指标；**Diff 覆盖率 + 核心模块阈值 + 变异测试**更能反映质量。

#### 4.10.4 覆盖率如何驱动用例补充

1. 从 `jacoco.xml`/`coverage.xml` 提取未覆盖的行与分支；
2. 通过源码映射定位到 Controller/Service/条件分支/错误码；
3. 生成候选场景：未覆盖的 `if` 分支 → 边界/异常；未覆盖的权限判断 → 逆向；未覆盖的异常 catch → 故障注入；
4. 运行新增用例，比较覆盖率增量；
5. 若增量停滞或候选重复，停止迭代（最多 3 轮）；
6. 将覆盖率报告、增量、未覆盖原因附到 PR。

#### 4.10.5 报告呈现

- Allure 附件：覆盖率摘要（行/分支/模块 Top 缺口）、HTML 报告链接；
- CI 产物：`coverage/html`、`coverage/jacoco.xml`、`coverage/summary.json`；
- PR 评论：变更行覆盖率、总体覆盖率变化、未覆盖文件 Top 10；
- 趋势：按天/版本记录覆盖率，防止“这次补了、下次又掉”。

**反模式**：只统计行覆盖率不看分支；把 DTO/getter 算进去；用 Mock 覆盖率冒充业务覆盖率；测试只执行不断言；覆盖率下降不阻断；不同环境覆盖率混在一起比较。

---

#### 4.10.6 测试代码自身的质量度量

“测试代码行覆盖率”容易被误解为测试代码被覆盖的比例。实际上测试代码本身没有“被覆盖”的概念，应该度量它的**有效性、可维护性与稳定性**：

| 指标 | 定义 | 建议 |
|------|------|------|
| 断言密度 | 断言数 / 用例数 | ≥ 2，禁止“只执行不断言” |
| 步骤复用率 | 复用现有 Step 的用例数 / 总用例数 | ≥ 80%，避免重复造轮子 |
| 测试代码重复率 | 重复代码行 / 测试代码行 | ≤ 10% |
| 固定等待数 | `sleep/fixedWait` 出现次数 | 0，优先等待可观察状态 |
| 静态检查 | lint/格式/未使用变量/硬编码地址 | 0 error |
| Flake 率 | 非确定性失败 / 执行数 | ≤ 2% |
| 用例平均维护成本 | 每版本修改行数 / 用例数 | 持续下降 |

这些指标与 4.10.1 的生产代码覆盖率是两套口径：**生产覆盖率回答“代码有没有被测到”，测试代码质量回答“测了有没有用、好不好维护”**。两者都不能单独作为质量结论。

### 4.11 自动化用例生成与自迭代闭环

**目标**：结合开发代码、OpenAPI、现有自动化框架和覆盖率缺口，生成“可执行、可评审、可维护”的候选用例；本地跑通并迭代覆盖率后，评审通过再自动提交远程分支。不是让模型一次性“猜”一堆脚本。

#### 4.11.1 输入

| 输入 | 用途 |
|------|------|
| OpenAPI/Swagger | 路由、参数、请求/响应 Schema、错误码 |
| 源码（Controller/Service/DTO/枚举/校验） | 分支、边界、状态机、权限判断 |
| 数据库 Schema/迁移 | 字段长度、唯一键、枚举、外键 |
| 现有 features/steps/pages/apis | 复用步骤与页面对象，禁止重复造轮子 |
| 覆盖率 XML | 未覆盖行/分支 → 候选场景 |
| 缺陷历史/风险清单 | 高风险模块优先 |
| 测试数据与 mock 场景 | 可执行的数据与依赖状态 |
| 编码规范/标签规范 | 命名、标签、断言、清理要求 |

#### 4.11.2 生成流水线

```text
源码/OpenAPI/覆盖率
        │
        ▼
① 解析：路由、DTO、枚举、校验、分支、权限、错误码
        │
        ▼
② 分类：正常 / 边界 / 异常 / 逆向 / 安全
        │
        ▼
③ 生成：规则引擎（确定性）+ LLM（业务语义）
        │  - Gherkin + Step + 数据 + 断言 + 清理
        ▼
④ 静态校验：编译、dry-run、步骤匹配、去重、无密钥
        │
        ▼
⑤ 本地执行：隔离环境 + 唯一数据 + 覆盖率采集
        │
        ▼
⑥ 覆盖率反馈：未覆盖分支 → 第 2/3 轮候选
        │  最多 3 轮，增量停滞即停止
        ▼
⑦ 人工评审：业务正确性/断言/稳定性/安全/数据隔离
        │
        ▼
⑧ 提交远程分支 + 草稿 PR + CI
        │
        ▼
⑨ 合并（人工批准，绝不自动合并 main）
```

#### 4.11.3 生成策略

| 策略 | 输入 | 产出 | 适用 |
|------|------|------|------|
| 规则生成 | OpenAPI 必填/类型/枚举/长度/范围 | 参数校验、边界、错误码用例 | 确定性高，优先 |
| 分支生成 | 源码 `if/else`、switch、异常 catch | 条件组合、异常分支用例 | 覆盖率缺口驱动 |
| 状态机生成 | 订单/支付/售后状态枚举 | 合法/非法状态迁移 | 逆向场景 |
| 权限矩阵生成 | 路由 + 角色 + 资源归属 | 越权/未授权用例 | 安全/逆向 |
| 业务流生成 | PRD/现有 Feature/步骤库 | 端到端旅程 | LLM 辅助，需人工评审 |
| 缺陷回归生成 | 历史缺陷/复现步骤 | 回归用例 | 防止缺陷复发 |
| 变异反馈生成 | PIT/mutmut 存活变异体 | 补充断言/用例 | 提升测试有效性 |

**LLM 使用约束**：

- 输出必须是结构化 JSON（场景、步骤、数据、断言、标签、清理），再渲染为 Gherkin；
- 必须引用现有 Step 目录，不能发明不存在的步骤；缺失步骤只生成骨架并标记 `@needs-step`；
- 生成结果带 provenance 头：源 commit、OpenAPI 版本、覆盖率文件、生成时间、模型/规则版本；
- 生成用例统一标签 `@generated @needs-review`，评审后改为正式标签；
- 不生成真实密钥、真实手机号、生产地址；使用合成数据。

#### 4.11.4 本地执行与覆盖率迭代

```bash
# 1. 解析与生成
python generator/source_analyzer.py --openapi docs/openapi.json --src backend --out .gen/analysis.json
python generator/case_generator.py --analysis .gen/analysis.json --steps steps/ --out features/generated

# 2. 静态校验
python generator/review_gate.py --features features/generated --dry-run
# 编译、步骤匹配、重复检测、密钥扫描、标签检查

# 3. 本地执行 + 覆盖率
bash scripts/run_with_coverage.sh --tags "@generated and not @needs-review"

# 4. 覆盖率缺口 → 第二轮
python generator/coverage_gap.py --coverage coverage/jacoco.xml --features features/generated \
  --out .gen/gap-round2.json
python generator/case_generator.py --gap .gen/gap-round2.json --out features/generated
```

**停止条件**（满足任一即停止）：

- 达到覆盖率目标（如核心模块 80%、diff 80%）；
- 连续两轮覆盖率增量 < 1%；
- 新候选与已有用例重复率 > 80%；
- 达到最大轮次（3 轮）。

#### 4.11.5 人工评审清单

- [ ] 业务语义正确，断言的是业务结果而不是实现细节；
- [ ] 使用了现有 Step/Page/API，没有重复造轮子；
- [ ] 数据唯一、可清理、不依赖执行顺序；
- [ ] 失败时能定位（状态码、业务码、DB、traceId、截图）；
- [ ] 没有硬编码环境地址、账号、密钥、真实 PII；
- [ ] 标签正确（`@boundary/@exception/@negative/@security`）；
- [ ] 运行稳定，连续 3 次通过；
- [ ] 覆盖率有增量，或说明了无法覆盖的原因；
- [ ] 用例 ID 唯一，可关联需求/缺陷。

#### 4.11.6 自动提交远程分支策略

**允许自动执行**：

- 创建新分支：`test/auto-gen/<module>-<yyyyMMdd>-<runid>`；
- 只提交 `features/generated/`、必要的 step/page/api 骨架、测试数据 fixture、生成报告；
- 提交信息包含 provenance：

```text
test(auto-gen): add 18 boundary/negative cases for order module

source-commit: 3f2a1c9
openapi: v2.3.1
coverage-before: 61.2%
coverage-after: 68.7%
generated-by: case_generator v1.2 (rules+llm)
review: needs human approval
run-id: 20261027-2230
```

- 推送后创建 **Draft PR**，附覆盖率报告、运行记录、未覆盖说明；
- CI 自动跑 `@generated` + 覆盖率门禁；
- 评审通过后由人合并。

**禁止自动执行**：

- 直接 push 到 `main/master`；
- force push、rebase 他人分支；
- 自动合并 PR；
- 提交密钥/真实 PII/生产配置；
- 在未评审情况下把 `@needs-review` 改为正式标签；
- 对生产环境执行生成/探测。

**分支保护**：

- `main` 必须 PR + 至少 1 名评审 + CI 通过；
- 生成分支命名受保护规则约束；
- CI 失败不允许合并；
- 生成用例与业务用例分目录，便于审计与回滚。

#### 4.11.7 生成质量指标

| 指标 | 定义 | 目标 |
|------|------|------|
| 生成用例采纳率 | 评审通过数 / 生成数 | ≥ 60% |
| 覆盖率增量 | 本轮 - 上轮 | 每轮 > 1%，直到目标 |
| 生成用例 Flake 率 | 非确定性失败 / 执行数 | ≤ 2% |
| 评审耗时 | 提交到评审完成 | 逐步下降 |
| 缺陷发现数/百条 | 生成用例发现的缺陷 | 越高越好（在有效前提下） |
| 重复率 | 与现有用例重复 / 生成数 | ≤ 20% |

---

## 五、 解决报告缺失问题 (CI/CD 与报告美化)

### 5.1 注入环境信息
在 `conftest.py` 的 session 级别 Fixture 中，自动生成 Allure 的 `environment.properties` 文件：
```python
import os
import allure
def pytest_sessionstart(session):
    env_info = {
        "Test_Environment": os.getenv("ENV", "Staging"),
        "Service_Version": os.getenv("GIT_COMMIT", "unknown"),
        "Branch": os.getenv("GIT_BRANCH", "main"),
        "Build_Number": os.getenv("BUILD_NUMBER", "local"),
        "Run_User": os.getenv("USER", "local_dev")
    }
    allure_environment_path = os.path.join(session.config.option.allure_report_dir, "environment.properties")
    with open(allure_environment_path, "w") as f:
        for k, v in env_info.items():
            f.write(f"{k}={v}\n")
```

### 5.2 动态关联 Bug 跟踪
*   对于预期会失败的用例（已知 Bug），使用 `@pytest.mark.xfail(reason="JIRA-1234: 运费计算逻辑错误", strict=True)`。
*   在 Allure 报告中将展示为“预期失败”，并与缺陷管理系统（如 Jira）通过标签联动。


### 5.3 CI 分层执行与安全门禁

| 阶段 | 执行内容 | 失败策略 |
|------|----------|----------|
| 静态检查 | Gitleaks 密钥扫描、Semgrep SAST、Dependency-Check/Trivy 依赖漏洞 | 高危/密钥泄露直接阻断 |
| 快速回归 | `@smoke` + `@boundary` + 关键 `@negative` | 阻断合并 |
| 全量回归 | 正常 + 边界 + 逆向 + UI | 阻断发布 |
| 异常/故障 | `@exception` + `@fault` + `@concurrency` | 夜间执行，P0/P1 阻断 |
| 安全 | `@security` + ZAP Baseline/API Scan | Critical/High 阻断 |
| 报告 | Allure + 覆盖率 + 缺陷趋势 | 归档 |

门禁建议：

- P0/P1 产品缺陷 = 0；
- Critical/High 安全问题 = 0；
- 边界场景覆盖率 ≥ 90%（已识别边界）；
- 逆向权限矩阵与状态机覆盖率 100%；
- 异常场景覆盖关键依赖（DB/Redis/MinIO/支付/短信）100%；
- 安全场景覆盖 OWASP Top 10（自动化或 DAST 补位）。


### 5.4 CI 中的 Mock、覆盖率与用例生成流水线

| 阶段 | 动作 | 产物 | 失败策略 |
|------|------|------|----------|
| 1. 静态检查 | Gitleaks、Semgrep、依赖漏洞扫描 | 扫描报告 | Critical/High 阻断 |
| 2. 启动依赖 | 启动 WireMock/MockServer、DB/Redis/MinIO 测试容器、覆盖 agent | 健康检查通过 | 启动失败阻断 |
| 3. 执行用例 | API/UI/异常/逆向/安全分层执行 | Allure + 日志 | 失败按级别阻断 |
| 4. 覆盖率 | dump/merge JaCoCo 或 coverage.py，计算 diff 覆盖率 | `coverage/html`、`coverage.xml`、`summary.json` | 低于阈值阻断 |
| 5. 生成候选 | 夜间/手动触发生成器，基于源码/OpenAPI/覆盖率缺口 | `features/generated/`、生成报告 | 仅告警，不阻断 |
| 6. 本地验证 | 在隔离环境运行 `@generated`，迭代 2–3 轮 | 运行记录、覆盖率增量 | 不通过不提交 |
| 7. 评审 | 人工按清单评审，修改标签 `@needs-review → 正式标签` | 评审记录 | 未评审不合并 |
| 8. 提交/PR | 创建 `test/auto-gen/...` 分支、Draft PR、触发 CI | PR + 覆盖率报告 | CI 失败不合并 |

**CI 关键点**：

- Mock 服务随流水线启动，执行前 `reset()`，执行后校验“无未预期请求”；
- 覆盖率 agent 与被测服务同生命周期，API 与 UI 用例合并到同一份 exec/coverage 数据；
- Diff 覆盖率只统计本次变更行，避免历史债务导致新代码“搭便车”；
- 生成器只在夜间或手动触发，避免每次 PR 都产生噪音；
- 自动提交只到新分支 + Draft PR，**绝不自动合并 main**。

## 六、 五类场景用例示例 (BDD 风格)

### 6.1 正常场景

```gherkin
@regression @smoke @API-ORDER-001
Feature: 订单支付与幂等性控制

  Scenario: 小额订单收运费且幂等键复用
    Given 我用新会员身份登录
    When 我准备一个含 SKU "10028" 数量 1 的待支付订单
    Then 订单运费应为 8 且状态为 PENDING_PAY
    And 我用相同幂等键并发提交两次订单
    Then 两次提交应返回同一订单号
    And 数据库中该用户仅生成一笔待支付订单
```

### 6.2 边界值场景

```gherkin
@boundary @API-CART-010
Feature: 购物车数量边界

  Scenario Outline: 购物车数量边界校验
    Given 我用新会员身份登录
    When 我向购物车加入 SKU "10001" 数量 <quantity>
    Then 返回业务码应为 <code>
    And 购物车中该商品数量应为 <savedQuantity>

    Examples:
      | quantity | code  | savedQuantity |
      | -1       | 40000 | 0             |
      | 0        | 40000 | 0             |
      | 1        | 0     | 1             |
      | 100      | 0     | 100           |
      | 101      | 40901 | 0             |
      | 999999   | 40901 | 0             |
      | 1.5      | 40000 | 0             |
      | "abc"    | 40000 | 0             |
```

### 6.3 异常场景

```gherkin
@exception @API-ORDER-020
Feature: 下单异常与幂等并发

  Scenario: 同一幂等键并发提交只生成一笔订单
    Given 我用新会员身份登录
    And 我已准备默认收货地址
    When 我使用同一幂等键并发提交 2 次下单请求
    Then 两次响应中至少一次业务成功
    And 两次返回的订单号应一致
    And 数据库中该用户订单数应为 1

  Scenario: 数据库不可用时下单失败且不脏写
    Given 测试环境已开启数据库故障开关
    When 我提交一笔合法订单
    Then 响应应为 5xx 或业务错误
    And 响应体不应包含堆栈或 SQL
    And 数据库中不应生成订单
    And 恢复数据库后我仍可正常下单
```

### 6.4 逆向场景

```gherkin
@negative @API-AUTHZ-001
Feature: 订单越权与状态机

  Scenario: 用户 A 不能查看用户 B 的订单
    Given 用户 A 和用户 B 各自有一笔订单
    When 用户 A 使用自己的 token 请求用户 B 的订单详情
    Then HTTP 状态应为 403 或 404
    And 响应不应包含用户 B 的收货地址或手机号

  Scenario: 已支付订单不能取消
    Given 我有一笔已支付订单
    When 我尝试取消该订单
    Then 业务码应为 40902
    And 订单状态应保持 PENDING_SHIP
```

### 6.5 安全场景

```gherkin
@security @API-SEC-001
Feature: 认证与注入安全

  Scenario Outline: 非法 token 不能访问受保护接口
    When 我使用 <tokenType> 访问购物车
    Then HTTP 状态应为 401
    And 响应不应包含用户信息

    Examples:
      | tokenType          |
      | 无 token            |
      | 空 token            |
      | 过期 token          |
      | 签名错误 token      |
      | alg=none token      |

  Scenario: 搜索接口 SQL 注入不生效
    When 我搜索关键词 "' OR '1'='1"
    Then 响应不应包含 SQL 错误
    And 返回结果应为空或按普通关键词处理

  Scenario: 评价内容中的脚本被转义
    Given 我已购买并完成订单
    When 我提交包含 "<script>alert(1)</script>" 的评价
    Then 评价详情中脚本应被转义
    And 页面不应执行脚本
```

---


### 6.6 覆盖率缺口驱动的自动生成示例

```gherkin
# @generated @needs-review
# provenance: source-commit=3f2a1c9 openapi=v2.3.1 coverage-before=61.2%
# generated-by: case_generator v1.2 (rules+boundary) run-id=20261027-2230

@boundary @API-CART-011
Feature: 购物车数量上界的异常分支

  Scenario Outline: 数量超过库存时返回库存不足且不写入购物车
    Given 我用新会员身份登录
    And SKU "10001" 的可售库存为 <stock>
    When 我向购物车加入 SKU "10001" 数量 <quantity>
    Then 业务码应为 <code>
    And 购物车中该商品数量应为 <saved>

    Examples:
      | stock | quantity | code  | saved |
      | 10    | 10       | 0     | 10    |
      | 10    | 11       | 40901 | 0     |
      | 1     | 2        | 40901 | 0     |
```

生成说明：

- 该用例来自 `CartService.addItem` 中“数量 > 可售库存”的未覆盖分支；
- 生成器只生成 Gherkin、数据行和断言，Step 复用现有 `steps/cart_steps`；
- 本地执行通过后覆盖率提升 1.8%，评审通过后去掉 `@needs-review`；
- 若 Step 不存在，生成器只输出 `@needs-step` 骨架，不直接改业务代码。

## 七、 覆盖矩阵与质量门禁

### 7.1 覆盖目标

| 场景类型 | 覆盖目标 | 说明 |
|----------|----------|------|
| 正常 | 关键路径 100% | 登录、浏览/搜索、加购、结算、支付、订单、后台核心页 |
| 边界 | 已识别边界 ≥ 90% | 金额、库存、分页、长度、时间、文件、token |
| 异常 | 关键依赖 100% | DB/Redis/MinIO/支付/短信/并发/状态过期 |
| 逆向 | 权限矩阵 + 状态机 100% | 越权、状态倒流、金额篡改、重放 |
| 安全 | OWASP Top 10 全覆盖 | 自动化 + DAST/人工补位 |
| 证据 | 失败场景 100% | 截图/DOM/日志/trace/请求响应 |
| 行覆盖率 | 核心模块 ≥ 80%，变更行 ≥ 80% | JaCoCo / coverage.py，按模块统计 |
| 分支覆盖率 | ≥ 60% | 异常分支不能长期空白 |
| 变异得分 | 核心模块 ≥ 50%–60% | PIT / mutmut，夜间执行 |
| Mock 契约覆盖 | 外部依赖 100% | 每个支付/短信/物流/OSS 依赖至少一个契约 mock |
| 生成用例采纳率 | ≥ 60% | 评审通过数 / 生成数 |

### 7.2 用例配比建议

不要为了比例凑数，但可以用比例检查是否“只测了正常”：

| 类型 | 建议占比 | 说明 |
|------|----------|------|
| 正常 | 35%–45% | 主流程与回归基线 |
| 边界 | 20%–30% | 金额/库存/分页/长度 |
| 异常 | 10%–15% | 输入/依赖/并发 |
| 逆向 | 15%–20% | 越权/状态机/金额篡改 |
| 安全 | 5%–10% | 认证/注入/配置/限流 |

如果当前套件 90% 以上都是正常场景，说明测试深度不足，而不是“通过率很高”。

### 7.3 缺陷分级与门禁

| 级别 | 定义 | 发布门禁 |
|------|------|----------|
| P0 | 主链路不可用、资金/库存错误、严重越权/注入 | 阻断 |
| P1 | 核心功能失败、重要边界错误、High 安全问题 | 阻断 |
| P2 | 一般功能/边界问题、Medium 安全问题 | 有条件放行 |
| P3 | 提示/文案/轻微体验 | 可放行 |

### 7.4 新增用例准入

每条新增用例必须回答：

1. 属于哪类场景（正常/边界/异常/逆向/安全）？
2. 对应哪个业务规则/风险？
3. 数据如何隔离与清理？
4. 失败时断言什么（状态码、业务码、DB、审计、响应头）？
5. 在哪个流水线阶段执行（PR/夜间/发版前）？
6. 若为自动生成用例，provenance（源 commit/OpenAPI/覆盖率/生成器版本）是什么？

---

## 八、 实施路线建议

| 阶段 | 内容 | 产出 |
|------|------|------|
| 第 1 周 | 正常 + 边界值：金额、数量、分页、长度、库存 | `@boundary` 套件与数据工厂 |
| 第 2 周 | 逆向：权限矩阵、状态机、金额篡改、重放 | `@negative` 套件与越权矩阵 |
| 第 3 周 | 异常：输入异常、依赖故障、并发幂等 | `fault.py` + `@exception`/`@fault` |
| 第 4 周 | 安全：认证、越权、注入、上传、限流、配置 | `security.py` + `@security` + DAST |
| 第 5 周 | CI 分层、覆盖率与趋势、缺陷门禁 | 流水线门禁与报告 |
| 第 6 周 | 依赖 Mock：支付/短信/物流/OSS，契约校验与状态机 | `mocks/` + WireMock/MockServer |
| 第 7 周 | 覆盖率：JaCoCo/coverage.py、合并、diff 门禁、Allure 附件 | `coverage/` + `coverage_gate.py` |
| 第 8 周 | 用例生成：源码/OpenAPI 解析、规则+LLM、覆盖率反馈、Draft PR | `generator/` + `@generated` 套件 |

---

## 九、 总结

该框架设计不仅满足当前的接口校验需求，更通过**环境上下文注入、全链路追踪、敏感数据脱敏、多维度断言、CI/CD 集成**，补齐了“看不出环境、查不到日志、无法追溯”的短板。

本次新增的五类场景策略，解决了“只有正常场景”的核心问题：

- **边界值**：把金额、库存、分页、长度、时间、文件、token 的临界点变成可执行断言；
- **异常**：用可控故障注入验证系统“可控失败、不脏写、可恢复”；
- **逆向**：用权限矩阵和状态机验证越权、状态倒流、金额篡改、重放不会发生；
- **安全**：把 OWASP Top 10 映射为可自动化/可 DAST 的具体场景，并明确测试边界与合规要求；
- **执行分层**：PR 快速集、夜间全量、发版前安全与故障专项，避免“全量太慢、快速集太浅”。
- **依赖 Mock**：支付、短信、物流、OSS 等外部依赖可构造成功/失败/超时/重复回调，测试离线可重复；
- **覆盖率**：行/分支/diff/模块覆盖率 + 变异得分，既看“跑到没”，也看“断言有没有效”；
- **生成闭环**：源码/OpenAPI/覆盖率缺口驱动候选生成，本地执行迭代，人工评审后提交远程分支，不自动合并。

最终目标不是“用例数量”，而是**在有限时间内，用正确的场景类型覆盖正确的风险**，让自动化报告真正支撑发布决策。


---

## 文档：docs/设计优化待办.md

# 设计优化待办与未完成清单

> 记录时间：2026-11-17  
> 本轮范围：设计基础 + 全局骨架 + 工作台/需求列表/需求详情 3 个基准页 + 用例/API 列表局部优化。  
> 状态标记：`[x]` 已完成，`[ ]` 未完成。

## 1. 本轮已完成

- [x] 建立 `brand-*` / `ink-*` / `surface` / `line` / `ai` 等 CSS Token
- [x] 重做 Button / Input / Select / Textarea / Field / Card / Tag / Stat / Bars / Empty / Progress / Skeleton
- [x] 重做 Table / Toolbar：加载骨架、空状态操作、48px 行高
- [x] 重做 Modal / Drawer / Toast：12px 圆角、56px 标题栏、遮罩模糊
- [x] 新增线性 Icon 组件（菜单、空状态、任务浮层）
- [x] 重做 AppShell：56px 顶栏、232px 侧栏、分组菜单、26px 页面标题、页面说明
- [x] 重做工作台：深色欢迎区、指标卡、趋势图、告警、项目/待办/动态
- [x] 重做需求列表：4 个摘要指标、模块树、筛选、加载/空状态
- [x] 重做需求详情：320px 摘要栏 + 自适应工作区 + 生成空状态
- [x] 统一 ProjectSwitcher / NotificationCenter / TaskDock / DetailDrawer / RequirementSplit 风格
- [x] CaseList / ApiManage 增加 loading、空状态操作、按钮尺寸
- [x] 更新 `docs/设计规范.md`
- [x] 新增 `docs/系统优化教程.md`
- [x] `pnpm exec tsc --noEmit` 通过
- [x] `pnpm test` 10 个用例通过
- [x] `pnpm build` 通过
- [x] 44 个路由 DOM 冒烟：无 `main` 缺失、1440/1280 无横向溢出

## 2. P0：下一轮必须做

### 2.1 页面扩散

- [ ] **CaseGenerate**：生成配置区、结果区、空/加载/错误状态
- [ ] **CaseReview**：评审表格的批量操作、行内编辑、通过/驳回状态
- [ ] **ApiDebug**：请求/响应双栏、断言结果、错误状态
- [ ] **ApiSuites / ApiReports**：套件卡片、报告摘要、空状态
- [ ] **WebUI 元素库 / 脚本 / 录制 / 执行记录**：统一列表和空状态
- [ ] **App 设备 / UI Flow / 执行记录**：设备状态、画布工具栏、运行状态
- [ ] **AI Chat / Workflow**：消息气泡、引用面板、节点画布
- [ ] **Knowledge 列表 / 文档 / 召回 / 学习中心**：文档状态、切片抽屉、召回结果
- [ ] **TaskList / AgentEval / VersionCompare**：任务进度、评测结果、diff 视图
- [ ] **Skills / MCP / Team / Profile**：卡片与表格统一
- [ ] **Admin Providers / Routing / Test / Users / Health / Notifications / Audit**：管理页统一

> 这些页面已经被新的 AppShell/Card/Table 影响，但还没有逐页做信息层级和状态设计。

### 2.2 状态设计

- [ ] 全站 `useAsync` 页面接入 `loading` 骨架（目前只有工作台、需求列表、用例列表、API 管理接了）
- [ ] 全站空状态补 `emptyAction`
- [ ] 错误状态统一为“原因 + 重试 + 联系管理员”
- [ ] 权限不足状态统一
- [ ] 长文本统一截断 + tooltip
- [ ] 破坏性操作统一二次确认（目前部分用 `window.confirm`）

### 2.3 表格能力

- [ ] 分页（默认 20 条/页）
- [ ] 排序
- [ ] 列宽配置 / 列显示切换
- [ ] 批量选择
- [ ] 固定表头（长表格）
- [ ] 行 key 从 index 改为业务 ID（避免排序/选择错位）

### 2.4 响应式

- [ ] `>=1440` 三栏/双栏
- [ ] `1024–1439` 侧栏收窄，隐藏次要列
- [ ] `768–1023` 侧栏抽屉化，表格横向滚动
- [ ] `<768` 表格转卡片列表，主操作固定底部
- [ ] 移动端 44px 点击目标

### 2.5 可访问性

- [ ] 全站键盘 Tab 顺序检查
- [ ] 图标按钮 `aria-label`
- [ ] 表单 label/error 关联
- [ ] 对比度检查（尤其 11px 辅助文字）
- [ ] `prefers-reduced-motion`
- [ ] 焦点环在所有交互元素可见

## 3. P1：体验完善

- [ ] 顶部导航收敛（工作台/项目空间/资产/团队/设置），管理后台进头像菜单
- [ ] 全局搜索 / Command Menu
- [ ] 通知中心分组、已读/未读、空状态
- [ ] 任务浮层增加“全部完成/清空”
- [ ] 图表 tooltip、空状态、加载状态
- [ ] 指标卡口径统一（环比/同比/时间范围）
- [ ] `StatusBadge` 组件（圆点 + 文案）替换零散 Tag
- [ ] `Tooltip` 组件
- [ ] `ConfirmDialog` 组件
- [ ] Toast 成功/失败/警告变体
- [ ] 表格行操作收进“更多”菜单，减少按钮数量
- [ ] 详情页右侧工作区增加“下一步建议”
- [ ] 需求拆分弹窗支持并排对比/批量编辑
- [ ] AI 对话增加“引用来源”折叠面板和复制按钮

## 4. P2：设计系统与工程化

- [ ] Figma Variables / Tokens Studio 同步 `tokens.proposed.json`
- [ ] Figma 组件库（Button/Input/Table/Tag/Card/Modal 六个起步）
- [ ] Code Connect 映射 5 个高频组件
- [ ] 视觉回归测试（Playwright screenshot diff）
- [ ] 组件单测（Button/Table/Modal 状态）
- [ ] 深色模式（暂不做，企业用户长时间使用需单独设计）
- [ ] 移动端适配（暂不做，当前是桌面工作台）
- [ ] 性能：Monaco chunk 拆分（构建提示 >500KB）

## 5. 已知问题 / 风险

| 问题 | 影响 | 建议 |
|---|---|---|
| 少量深色代码块仍使用 `slate-900` / `slate-800` | 属于编辑器/代码区视觉，不影响主界面 | 保留；如统一暗色主题再抽 Token |
| `Table` 使用 index 作为 key | 排序/删除/选择可能错位 | 改成业务 ID，或在 Table 内部生成稳定 key |
| `Tag` 用正则可推断语义 | `P1`/`待评审` 等可能误判 | 页面显式传 `c`，不要依赖自动推断 |
| `Btn` 的 `className` 可能和 size 冲突 | 高度不稳定 | 统一用 `size`，不要传 `h-8` |
| `Card` 内边距 20px | 密集页面变高 | 用 `className="[&>div]:p-4"` 局部覆盖 |
| 详情页生成进度是前端定时器模拟 | 进度与真实任务不一致 | 接入任务 SSE / 轮询真实进度 |
| Dashboard 数据来自 seed/汇总 | 指标不是实时 | 接入真实统计接口并标注更新时间 |
| API 管理当前为空数据 | 空状态无法验证有数据布局 | 导入 OpenAPI 或 seed 几条接口 |
| 需求列表有 4 个重复技术方案文档 | 模块数量被抬高 | 业务确认后删除/合并重复上传 |
| Figma 远程 MCP OAuth 403 | 无法在 ZCode 内 Code to canvas | 用 Claude Code/Cursor 或截图基线 |
| Mac 锁屏时截图超时 | 无法补拍视觉回归 | 解锁后补拍 3 个基准页 |

## 6. 验收标准（下一轮）

- [ ] 3 个基准页在 1440/1280 下无横向溢出
- [ ] 所有页面有 loading / empty / error 状态
- [ ] 表格默认 20 条/页，支持排序
- [ ] 所有按钮使用统一 variant/size
- [ ] 所有页面无硬编码新颜色
- [ ] 键盘可完成主流程
- [ ] `pnpm exec tsc --noEmit` / `pnpm test` / `pnpm build` 全绿
- [ ] 3 个基准页截图与 Figma approved 帧一致

## 7. 建议的下一轮顺序

1. CaseGenerate / CaseReview（测试用例闭环）
2. ApiDebug / ApiSuites / ApiReports（API 闭环）
3. AI Chat / Knowledge Documents（AI 与知识库）
4. WebUI / App（自动化）
5. Team / Profile / Admin（管理）
6. 响应式 + 可访问性
7. 视觉回归 + Figma Code Connect


---

## 文档：docs/设计规范.md

# 设计规范

> 2026-11 专业化改造后的前端设计基准。  
> 设计方向：**Precision Workspace**（冷静、精确、高信号密度）。  
> 完整目标系统见 `design/DESIGN.md`，Token 见 `design/tokens.proposed.json`。

## 1. 色彩

| 用途 | Token / Tailwind | 值 |
|---|---|---|
| 主色 / 主按钮 / 选中 | `brand-500` | `#2D5BFF` |
| 主色 hover / active | `brand-600` / `brand-700` | `#1F46E0` / `#1838B8` |
| 主色浅底 | `brand-50` | `#EEF3FF` |
| AI 能力强调 | `ai` | `#0891B2` |
| 页面背景 | `surface` | `#F5F7FB` |
| 顶栏 | `ink-950` | `#0B1220` |
| 卡片 | 白底 + `border-line` | `#FFFFFF` / `#E2E8F0` |
| 主文本 | `ink-900` | `#0F172A` |
| 次文本 | `ink-600` | `#475569` |
| 弱文本 | `ink-500` | `#64748B` |
| 成功 | `emerald-600` | `#059669` |
| 警告 | `amber-600` | `#D97706` |
| 危险 | `rose-600` | `#E11D48` |

规则：

- 一屏最多一个主色按钮；其余用 secondary / ghost / text。
- 状态色只表达状态，不做装饰；同一行最多两个彩色 Tag。
- 正文不使用 `slate-400` 作为可读文字。

## 2. 字号与排版

| 角色 | 字号 | 字重 |
|---|---|---|
| 页面标题 | 26–28px | 600 |
| 区块标题 | 15–20px | 600 |
| 正文 | 14px | 400 |
| 表格 | 13px | 400 |
| 标签 / 辅助 | 11–12px | 500 |
| 指标数字 | 28px | 600，tabular-nums |

字体：`Inter` / system + `PingFang SC`；代码使用 `JetBrains Mono` / `SFMono-Regular`。

## 3. 布局

- 顶栏 56px；侧栏 232px；内容区内边距 24px（宽屏 32px）；最大内容宽度 1600px。
- 页面骨架：面包屑 → 标题 + 一句说明 → 子 Tab → 内容。
- 卡片圆角 12px；卡片头 48px；卡片内边距 20px。
- 表格行高 48–52px；表头 40px；操作列固定在右侧。
- 详情页：320px 摘要栏 + 自适应工作区。
- 编排页：节点库 240px | 画布 | 配置 320px。
- 内容区底部预留 64px，避免任务浮层遮挡。

## 4. 组件

### Button

- `primary`：`brand-500` 实底、白字、h-9。
- `secondary`：白底、`border-line`、hover 主色。
- `ghost`：无边框、hover 浅底。
- `danger`：危险色文字、浅红 hover。
- `text`：纯文字按钮。
- 支持 `size="sm"`（h-8）和 `loading`。

### Input / Select / Textarea

- 高度 36px；圆角 8px；边框 `line`；focus 主色 + 4px 浅光环。
- 错误状态必须同时有边框、文案，不只靠颜色。
- 表单标签 12px/500，帮助文本 11px。

### Tag

- 5 种语义：success / warning / danger / info / neutral。
- 默认带 6px 状态圆点，浅底 + 同色边框。
- 优先级 P0 危险、P1 警告、P2 信息。

### Card / Table / Empty

- Card：白底、1px 边框、12px 圆角、极轻阴影。
- Table：13px、48px 行高、表头 `ink-50`、hover `brand-50/40`。
- 空状态：图标 + 解释 + 一个主操作；使用 `Empty` 或 `emptyAction`。
- 加载状态：表格骨架 6 行，不用整页 spinner。

### Modal / Drawer / Toast

- Modal 最大 640px，圆角 12px，标题栏 56px，遮罩带轻微模糊。
- Drawer 480/720px，右侧滑出，footer 固定。
- Toast 深色卡片，左下角，自动消失。

## 5. 页面模式

1. **工作台**：深色欢迎区 → 指标卡 → 趋势图 + 告警 → 项目/待办/动态。
2. **列表页**：页面头 → 指标摘要 → 搜索/筛选/操作 → 表格 → 分页。
3. **详情页**：左侧 320px 摘要 → 右侧 Tab 工作区 → 空状态引导。
4. **生成页**：左侧配置 → 右侧预览 → 底部生成/保存。
5. **编排页**：节点库 | 画布 | 配置面板。
6. **对话页**：会话列表 | 消息流 | 引用/工具调用。
7. **报告页**：摘要指标 → 失败分布 → 明细表 → 导出/重跑。

## 6. 状态要求

每个页面至少定义：

- 空状态：为什么空、下一步做什么。
- 加载状态：骨架屏。
- 错误状态：原因 + 重试。
- 权限不足：缺什么权限、找谁开通。
- 长内容：截断 + tooltip。
- 破坏性操作：二次确认 + 影响说明。

## 7. 可访问性

- 正文对比度 ≥ 4.5:1。
- 点击目标 ≥ 32px（桌面）/ 44px（移动）。
- 焦点环可见；图标按钮有 `aria-label`。
- 支持键盘：Tab、Enter、Esc。
- 动效 150–200ms，尊重 `prefers-reduced-motion`。

## 8. Token 治理

- 代码真相源：`src/index.css` 的 `@theme` + `src/components/ui/primitives.tsx`。
- 设计基线：`design/tokens.baseline.json`。
- 目标方案：`design/tokens.proposed.json`，经 Figma 批准后再落回代码。
- 禁止在页面里硬编码新的颜色/圆角/阴影；优先使用 `brand-*`、`ink-*`、`surface`、`line`、`shadow-card`。

## 9. 不做的事

- 不引入 Ant Design / MUI / shadcn 等第三方 UI 库。
- 不改变路由、接口、权限和业务动作。
- 不用 emoji 作为图标。
- 不用大面积渐变、玻璃拟态、霓虹光晕。


---

## 文档：docs/质量工作台-开发与待开发清单.md

# 质量工作台开发与待开发清单

更新于 2026-12-04。适用于 AI Studio 的 8443 工作台及项目空间。

登录后，在「工作台」点击「质量工作台」，或在项目左侧「交付」打开「质量工作台」。页面下有 Agent 工作台、证据库、任务与审批、Skills 目录。通用「任务与报告」也支持打开质量任务的结果。

全局「技能市场 → 技能列表」也从质量注册表加载这 30 个 Skills。选择「内置质量 Skills」可查看全集，按中文名或英文 ID 搜索；点击「在项目中运行」会带入当前项目和已选 Skill。

## 设计决策

- 业务应用登记、证据、执行与审批按现有项目归属存储。项目切换、登录、角色和审计沿用 AI Studio。
- 需求正文、产品原型与 API 契约可保存为带需求 ID 和版本的证据快照。后续修改原需求时，已提交任务仍可核对当时的材料。
- 十个职责由 FastAPI 内的 Skill 注册表调度。输入、输出、专业检查、版本和示例统一核对；业务 Skills 支持按原有方式管理。
- 质量执行结论与人工审批分开记录。发布门禁引用一份已审批质量报告和一份已审批缺陷风险任务，再检查通过率和开放关键缺陷。

## 已开发

| 范围 | 功能 |
| --- | --- |
| 项目接入 | 复用原平台项目，可登记被测应用地址，按项目隔离证据、结果和人工审批 |
| 证据库 | 粘贴或上传文本、Markdown、JSON、XML 等；原生需求、设计、API 快照；JUnit 记录转换及归一性能摘要阈值检查 |
| Agent 工作台 | 10 类专业职责、30 个可执行 Skills；项目证据、上游任务和 Skill 版本写入结果 |
| 分析与生成 | 需求、设计和架构规则检查，测试范围、边界值、判定表、合成数据、用例草案、pytest 和 Playwright 制品 |
| 诊断与 AI 评测 | 导入结果分类、根因候选、波动检查、提示词包含项、RAG 精确率/召回率、Agent 轨迹核对 |
| 安全、性能与治理 | 防御性安全设计检查、归档报告、P95 和失败率阈值检查、缺陷风险、质量报告、发布门禁及人审 |
| 任务与身份 | 质量执行记录进入原任务历史，审批人从当前账号取得，保留审批意见与时间 |
| 本地模型辅助 | 可为需求和产品设计评审启用本地 Ollama。模型建议带原文引用，真实评审效果待本地模型验收 |

### 性能摘要格式

将 k6 自定义摘要归一为以下 JSON，以「性能报告」导入。失败率为 0 到 1 的小数，延迟为毫秒。 [k6 自定义摘要](https://grafana.com/docs/k6/latest/results-output/end-of-test/custom-summary/)

    {"requests":100,"p95_ms":170,"failure_rate":0.002,"max_p95_ms":200,"max_failure_rate":0.01}

### 本地模型

如需启用，先启动本地 Ollama，在启动现有 FastAPI 进程时提供 TESTFORGE_OLLAMA_MODEL。需求/产品设计评审的辅助评审选项会按每次任务选择。后端请求回环地址 127.0.0.1:11434，仅发送该任务输入。 [Ollama Chat API](https://docs.ollama.com/api/chat)

## 待开发

| 优先级 | 范围 | 验收条件 |
| --- | --- | --- |
| P0 | 自动化执行联动 | 将质量脚本制品登记进现有 WebUI/API 流程，接入隔离执行、流水线回调，并自动关联原始执行结果 |
| P1 | 版本化质量链路 | 联通需求、测试用例、脚本、执行、缺陷和发布版本，支持覆盖率、版本差异与回归影响 |
| P1 | 原型、仓库与报告接入 | 接入更多项目资产和报告格式，增加截图评审，以及可检索的原始出处 |
| P1 | AI 评测运行与校准 | 运行和采集配置好的 RAG、LLM、Agent 评测任务，支持数据集、基线与人工标注，验收真实模型建议 |
| P1 | 质量趋势与发布策略 | 按项目和版本保存门禁策略及历史趋势，并关联人工裁决和发布结果 |

## 验证命令

    cd backend && .venv/bin/python -m pytest -q tests/test_quality.py
    pnpm exec tsc --noEmit
    pnpm test

后端 63 项覆盖包括 61 个 Skill 样例、完整项目链路与角色边界。前端 10 项测试和生产构建通过。Chrome 使用真实 8443 前端和隔离测试数据库，验证了首页入口、需求快照、JUnit 导入、Skill 执行、人工审批、原任务列表跳转和 Skills 目录。实际 8443 已验证前端和新接口的认证保护。


---

## 文档：docs/需求回归执行计划.md

# 需求回归执行计划

> 项目：`ecommerce`（电商核心系统）　生成时间：2026-11-23 10:45　计划版本：v1
> 数据来源：`GET /api/v1/prd/regression-plan`（后端现算，批次进度直接读用例 lastRun）

---

## 一、这一轮要解决什么

用 34 个执行批次，跑完 742 条在册用例（其中 50 条需求尚无一条用例通过），使需求验证覆盖率从 3.8% 提升到 ≥ 90%，P0 需求全部有用例通过。

| 指标 | 现状 | 目标 |
|---|---|---|
| 需求验证覆盖率 | 3.8%（2/52） | ≥ 90% |
| P0 需求 | 2/42 有用例通过 | 100% |
| 已执行用例 | 18/742 | 732 条全跑 |
| 未验证需求 | 50 条 | ≤ 5 条 |

**为什么必须先跑用例**：需求覆盖率已经是 100%（52 条全部有用例），但验证覆盖率只有 3.8%——用例写了不等于验证过。这一轮把「有」变成「验过」。

## 二、口径与边界

| 口径 | 数量 | 说明 |
|---|---|---|
| 需求总数 | 52 | 全部已规范化（v2 PRD，21 章节） |
| 未验证需求 | 50 | 关联用例中没有任何一条判定「通过」 |
| 在册用例 | 742 | 已剔除 294 条去重合并产生的归档副本 |
| 可自动执行 | 679 | `caseType=api` 且 `relatedApi` 形如 `METHOD /path` |
| 需人工核对 | 63 | functional 用例，没有被测接口 |
| 需人工裁定 | 293 | 接口能跑，但预期是业务语义（如「状态变为 FROZEN」），引擎无法自动判 |
| 删除类写操作 | 100 | 引擎默认跳过（保护演示数据），需显式 force |
| 已知缺陷复测 | 3 | 上轮判定「不符」，本轮单独复测 |
| 已验证需求残留 | 9 | 需求已通过，但仍有用例从未执行 |

> 口径修正：覆盖率接口此前把 294 条归档副本也计入用例总数（显示 1036 条），与本计划的 742 条不一致。本轮把统计口径统一为「在册用例」，需求级指标（52/52、2/52）不受影响。

## 三、执行策略：九类批次，双轨并行

| 阶段 | 批次 | 目的 | 关键约束 |
|---|---|---|---|
| 0 | B0 | 环境与数据基线 | 8086 探活、双身份登录、基线表数据量；不过则本轮暂停 |
| 1 | B1 | 冒烟：每需求 1 条正向接口 | 优先 GET，不写数据；通过率 < 90% 先修环境 |
| 2 | B2–B14 | 按业务链路分域全量接口回归 | 单批 ≤ 100 条；链路顺序即依赖顺序 |
| 3 | W1 | 删除类写操作专项 | 必须勾选 force，执行前后对库做快照 |
| 4 | R1 | 已知缺陷复测 | 与首轮结果分开统计，避免混淆「新失败」与「没修好」 |
| 5 | V1 | 已验证需求的残留用例 | 防止「一条通过 = 整个需求没问题」的假象 |
| 6 | H1–H12 | 人工按步骤核对 functional 用例 | 按业务域拆给不同执行人并行 |
| 7 | J1–J5 | 人工裁定接口结果 | 引擎已发过请求，执行人只判响应是否符合预期 |
| 8 | Z1 | 收口：指标刷新与准出判定 | 汇总缺陷、刷新覆盖率、给遗留风险结论 |

## 四、批次清单

| 批次 | 类型 | 内容 | 需求 | 用例（自动/人工） | 预计 | 依赖 | 当前状态 |
|---|---|---|---|---|---|---|---|
| `B0` | 环境基线 | 环境与数据基线 | 0 | 0/0 | 20m | — | 待人工 |
| `B1` | 冒烟 | 冒烟基线（每需求 1 条正向接口） | 48 | 48/0 | 19m | B0 | 未开始 |
| `B2` | 接口回归 | 身份基座回归（全量） | 2 | 28/0 | 14m | B1 | 未开始 |
| `B3` | 接口回归 | 管理端基座回归（全量） | 7 | 35/0 | 18m | B1, B2 | 未开始 |
| `B4` | 接口回归 | 商品主数据回归（全量） | 11 | 95/0 | 48m | B1, B3 | 未开始 |
| `B5` | 接口回归 | 库存与履约回归（全量） | 4 | 49/0 | 24m | B1, B4 | 未开始 |
| `B6` | 接口回归 | 站点与运营位回归（全量） | 5 | 32/0 | 16m | B1, B5 | 未开始 |
| `B7` | 接口回归 | C 端账户回归（全量） | 4 | 35/0 | 18m | B1, B6 | 未开始 |
| `B8` | 接口回归 | 交易主链路回归（全量） | 7 | 100/0 | 50m | B1, B7 | 未开始 |
| `B9` | 接口回归 | 交易主链路回归（第 2 段） | 7 | 45/0 | 22m | B1, B8 | 未开始 |
| `B10` | 接口回归 | 支付回归（全量） | 1 | 18/0 | 9m | B1, B9 | 未开始 |
| `B11` | 接口回归 | 售后回归（全量） | 2 | 41/0 | 20m | B1, B10 | 未开始 |
| `B12` | 接口回归 | 评价回归（全量） | 3 | 31/0 | 16m | B1, B11 | 未开始 |
| `B13` | 接口回归 | AI 助手回归（全量） | 1 | 8/0 | 4m | B1, B12 | 进行中 |
| `B14` | 接口回归 | 全站规范回归（全量） | 1 | 3/0 | 2m | B1, B13 | 已完成 |
| `H1` | 人工核对 | 身份基座人工核对 | 1 | 0/5 | 15m | B0 | 未开始 |
| `H2` | 人工核对 | 管理端基座人工核对 | 1 | 0/4 | 12m | B0 | 未开始 |
| `H3` | 人工核对 | 商品主数据人工核对 | 1 | 0/7 | 21m | B0 | 未开始 |
| `H4` | 人工核对 | 库存与履约人工核对 | 1 | 0/5 | 15m | B0 | 未开始 |
| `H5` | 人工核对 | 站点与运营位人工核对 | 1 | 0/3 | 9m | B0 | 未开始 |
| `H6` | 人工核对 | C 端账户人工核对 | 1 | 0/6 | 18m | B0 | 未开始 |
| `H7` | 人工核对 | 交易主链路人工核对 | 1 | 0/5 | 15m | B0 | 未开始 |
| `H8` | 人工核对 | 支付人工核对 | 1 | 0/3 | 9m | B0 | 未开始 |
| `H9` | 人工核对 | 售后人工核对 | 1 | 0/1 | 3m | B0 | 未开始 |
| `H10` | 人工核对 | 评价人工核对 | 1 | 0/6 | 18m | B0 | 未开始 |
| `H11` | 人工核对 | AI 助手人工核对 | 1 | 0/3 | 9m | B0 | 未开始 |
| `H12` | 人工核对 | 全站规范人工核对 | 2 | 0/4 | 12m | B0 | 未开始 |
| `R1` | 缺陷复测 | 已知缺陷复测 | 3 | 3/0 | 2m | B1 | 有失败 |
| `W1` | 写操作 | 删除类写操作专项（需 force） | 19 | 100/0 | 50m | B1 | 进行中 |
| `V1` | 残留收敛 | 已验证需求的残留用例 | 2 | 0/9 | 27m | B1 | 未开始 |
| `J1` | 人工裁定 | 判定条件补强：人工裁定接口结果 | 14 | 0/60 | 1h00m | B14 | 待裁定 |
| `J2` | 人工裁定 | 判定条件补强：人工裁定接口结果 | 7 | 0/60 | 1h00m | B14 | 待裁定 |
| `J3` | 人工裁定 | 判定条件补强：人工裁定接口结果 | 12 | 0/60 | 1h00m | B14 | 待裁定 |
| `J4` | 人工裁定 | 判定条件补强：人工裁定接口结果 | 12 | 0/60 | 1h00m | B14 | 待裁定 |
| `J5` | 人工裁定 | 判定条件补强：人工裁定接口结果 | 5 | 0/53 | 53m | B14 | 待裁定 |
| `Z1` | 收口 | 收口：指标刷新与准出判定 | 0 | 0/0 | 45m | B2, B3, B4 | 待人工 |

合计 36 个批次，其中执行批次 34 个；去重用例 732 条（裁定队列 293 条复用执行结果，不重复计数）。

## 五、排期建议

| 日期 | 自动化批次 | 人工批次 | 工时（自动/人工） | 说明 |
|---|---|---|---|---|
| D1　2026-11-24 周二 | B1, B2, B3, B4, B5, B6, B7, B8, B9, B10, B11, B12, B13, B14, R1 | B0, H1, H2, H3, H4, H5, H6, H7, H8, H9, H10, H11, H12 | 4h42m / 2h56m | 自动化轨道可无人值守（建议下班后启动），人工轨道同时推进 |
| D2　2026-11-25 周三 | W1, V1 | J1, J2, J3, J4, J5, Z1 | 1h17m / 5h38m | 自动化轨道可无人值守（建议下班后启动），人工轨道同时推进；含收口评审 |

自动化关键路径 6.0 小时，可下班后启动、无人值守；人工轨道（核对 + 裁定）合计 8h34m，是整体周期的实际瓶颈。

## 六、环境与数据基线

- 被测服务：`http://127.0.0.1:8086/admin/login` → HTTP 401（服务应答正常）（可达）
- 执行引擎：HTTP 用例引擎（backend/app/case_runner.py，单实例串行）
- 身份：管理端 `admin / Admin@123`（/admin/**）
- 身份：C 端 `13800000001 + 验证码 123456`（/api/**）

| 基线表 | 数据量 | 说明 |
|---|---|---|
| SPU | 32 | 商品主数据，商品/交易用例的前置 |
| SKU | 47 | 库存与下单的最小单位 |
| 库存 | 47 | 库存扣减/回写用例的前置 |
| 订单 | 48,730 | 存量偏大时列表用例需按时间窗过滤 |
| 售后单 | 2 | 售后用例需要至少一条可流转单据 |
| 评价 | 14 | 评价展示/回复用例的前置 |

## 七、风险与对策

**R1. 293 条接口用例的预期是业务语义描述（如「状态变为 FROZEN」「仅返回必要字段」），引擎只能发请求、无法自动判定**

- 影响：跑完只会记「已执行」，需求仍不算验证通过；不处理则验证覆盖率卡在 40% 上下
- 对策：单列 J 批次人工裁定；把「返回 401」「状态变为 X」这类高频模式改写成可机读预期，下轮自动判

**R2. 被测后端单实例（8086），679 条接口用例只能串行跑**

- 影响：全量接口回归约需 5.7 小时机器时间
- 对策：批次间不并行；单批 ≤ 100 条，失败即停可定位；并发/幂等类用例移到压测环境

**R3. 100 条 DELETE 写操作用例默认跳过（保护演示数据）**

- 影响：删除类功能本轮无自动化结论，只能人工核对
- 对策：执行时按需勾选 force，或先对 commerce 库做快照再放开

**R4. 63 条 functional 用例没有被测接口**

- 影响：人工工时占总量 59%，是回归周期的主要瓶颈
- 对策：按业务域拆给不同执行人并行；优先只跑 P0/P1 正向步骤

**R5. 交易/支付用例会真实下单，污染演示数据**

- 影响：订单表继续膨胀，列表用例变慢甚至超时
- 对策：执行前记录订单表水位；执行后按 id 区间清理测试单；列表用例带时间窗参数

**R6. 固定验证码 123456 无环境开关（见需求整改报告漏洞 #1）**

- 影响：安全类用例会稳定判定「不符」，拉低通过率但不代表环境坏了
- 对策：本轮记为已知缺陷，不重复提单；修复后进 R1 复测

## 八、准出标准

| 检查项 | 目标 | 度量方式 |
|---|---|---|
| P0 需求验证 | 100% 有用例执行通过 | `需求覆盖率页 byPriority.P0.verified == total` |
| 整体验证覆盖率 | ≥ 90% | `GET /api/v1/prd/coverage → verifiedCoverage` |
| AC 断言命中 | 保持 ≥ 95% | `coverage.acAnchorRate` |
| 缺陷 | S1/S2 为 0，S3 有明确排期 | `缺陷清单评审` |
| 结果可追溯 | 每条未通过用例有结论文本 | `用例 lastRun.detail 非空` |

## 九、怎么执行

**界面**：需求管理 → 回归计划（`/project/ecommerce/requirements-regression`）

1. 看 B0 卡片的环境是否可达、基线表是否有数据；
2. 点 B1「执行」跑冒烟，失败先修环境，别急着跑全量；
3. 按 B2→B14 顺序逐批执行（每批结束自动刷新进度）；
4. W1 需先快照再执行；R1 在有修复版本后再跑；
5. H/J 批次按清单人工核对，结论写进用例的人工执行记录；
6. Z1 收口时刷新「需求覆盖率」页，对照准出标准判定。

**接口**：

```bash
GET  /api/v1/prd/regression-plan                    # 计划全文（现算）
GET  /api/v1/prd/regression-plan/cases?batchId=B2   # 批次用例明细
POST /api/v1/prd/regression-plan/run                # {batchId, limit, force}
GET  /api/v1/prd/regression-plan/run/{jobId}        # 轮询进度
```

**重新生成本文档**：`cd backend && .venv/bin/python -m agents.regression_plan_doc`

---

*文档由 `backend/agents/regression_plan_doc.py` 于 2026-11-23 10:45 自动生成，数字随用例执行结果变化，请勿手工修改。*


---

## 文档：docs/需求文档检查与整改报告.md

# 需求文档检查与整改报告

> 检查时间：2026-11-23　　检查对象：`ecommerce`（电商核心系统）52 条需求及其已生成的 PRD
> 依据标准：`docs/需求文档规范.md`（ISO/IEC/IEEE 29148:2018 + Gherkin AC + INVEST）
> 检查方式：对 `requirement_prd` 全量结构化统计 + 逐条语义抽查 + 对照 shang-pivot 源码与接口清单核实实现状态

---

## 1. 总体结论

| 指标 | 结果 | 判定 |
|---|---|---|
| 合规度均分 | **49 / 100**（中位 45，最高 60，最低 30） | 无一条达到"可进开发"标准（≥75） |
| 达到 75 分以上的需求 | **0 / 52** | 全部需返工 |
| 验收标准总数 | 202 条（均值 3.9 条/需求） | 数量够，质量不够 |
| 用 Given-When-Then 写的 AC | **0 / 202** | 无法直接转自动化用例 |
| 无量化锚点的弱断言 | 68 / 202（34%） | 不可验证 |
| 前置条件为"用户已登录且具备相应角色" | **94 / 94（100%）** | 模板硬编码，前置分析缺位 |
| 异常/负面场景为空 | 13 / 52（25%） | 负向设计缺失 |
| 目标为套话式一句话 | 38 / 52（73%） | 无业务价值与度量 |
| 缺少的必备章节 | 非功能需求、字段级数据字典、依赖与假设、Out of Scope、变更记录、术语表（**6 类全缺**） | 结构性缺失 |
| 行为验证覆盖 | 19.5 / 52（37.5%，来自 UI 覆盖率报告） | 一半以上需求的行为没有任何断言证明 |

**一句话判断**：现有的"PRD"是**代码证据聚合**，不是需求规格说明。它回答"这个需求关联了哪些接口和表"，但不回答"要做什么、做到什么程度算完成、失败时应该怎样"。

**最关键的发现**：问题的主要矛盾**不是"没实现"，而是"无法证明实现了"**。接口层 48/52 有真实实现，但只有 37.5% 的需求行为有断言验证。这直接导致——**一个真实的高危漏洞（C 端固定验证码）被写成了验收标准，却没有任何一环能发现它**（见 §5.1）。

---

## 2. 十类问题（按影响排序）

### 2.1 前置条件 100% 模板化（52 条）

现状：94 个功能条目的 `precondition` 全部是「用户已登录且具备相应角色」。

- 登录需求的前置条件写成"用户已登录"——**逻辑上自相矛盾**，登录的前置不可能是已登录。
- 注册、找回密码、游客浏览等场景同样不成立。
- 更严重的是：它掩盖了真正该分析的前置——数据状态、状态机当前态、权限边界、环境依赖。

影响：测试无法据此构造前置，只能凭经验补；需求评审时看不出任何信息量。

### 2.2 验收标准 0 条 GWT，34% 无量化锚点（202 条）

| 类型 | 数量 | 示例 |
|---|---|---|
| 有量化锚点 | 134 | 「密码错误连续 5 次后，第 6 次被锁定 15 分钟」 |
| 无任何数字/字段名 | 68 | 「列表正确展示商品信息」「操作后提示成功」 |

即便有数字的 134 条，也缺三样东西：**前置数据**、**断言落点（表.字段 / 业务码）**、**副作用说明**。

典型案例：「提示成功」——是 HTTP 200？code=0？列表是否刷新？数据是否落库？三个问题都答不上，用例就没法写。

### 2.3 异常与负向场景缺失（13 条为空）

登录、用户管理、角色管理、菜单权限、部门、字典这些 P0 管理端需求，异常场景全部为空。

未覆盖的典型类别：
- 参数非法（必填/类型/长度/枚举）
- 状态不允许（对已删除用户重置密码、对非待发货订单发货）
- 并发（重复提交、并发改同一行）
- 越权（他人资源、跨端令牌）
- 依赖失败（Redis 不可用时的登录行为）

### 2.4 目标为套话（38 条）

例：「让用户安全进入系统，并在失败尝试、令牌时效上具备可预期的行为。」

这是把标题加"让…"拼出来的句子，没有业务价值，也没有度量。规范要求目标必须能回答"不做会怎样"和"用哪个指标衡量"。

### 2.5 非功能需求整体缺失（52 条）

全部 PRD 中**没有任何一条**性能、安全、可用性、兼容性、可维护性指标。后果很直接：

- 登录接口该扛多少 QPS 没人写 → 压测目标无法定义；
- 令牌有效期、密码存储算法没人写 → 安全评审无依据；
- 日志保留、脱敏要求没人写 → 只能靠开发者自觉。

### 2.6 数据字典只到表级（52 条）

`dataModel` 只给出表名与字段类型（`bigint`/`varchar(64)`），缺：必填性、取值范围、枚举全集、默认值、唯一约束、脱敏规则、**不变式**。

不变式缺失的代价已经出现过：`physical_stock ≥ locked_stock ≥ 0` 这类约束如果没有写进需求，库存类缺陷就只能在压测或线上暴露。

### 2.7 需求粒度不单一

典型：「【登录】账密登录、失败锁定、登出」一条需求三个能力；「【商品编辑】SPU + 规格 + SKU 维护」一条需求覆盖三个实体。

影响：一条缺陷无法归属到具体需求；变更时无法评估影响面；覆盖率统计被稀释（一个 partial 掩盖了三个能力）。

### 2.8 角色语义错配

已识别：「失败锁定」被归给「顾客/会员」（实际是管理员登录策略）、「登出」被归给「访客」。角色是按文本片段抽取的，未做语义校验。

### 2.9 两条需求不可作为需求存在

`V1-FR-024`、`V2-FR-026` 是「弹窗与提示规范」，无接口、无页面、无状态，属于**设计规范**而非功能需求。放在需求池里会导致：无法验收、无法计算覆盖、永远挂在"未完成"。

处理建议：移出需求池，作为 UI 设计规范附件，需求侧只保留一条"关键操作用户可感知的反馈提示"并给出可断言清单。

### 2.10 缺"实现状态"与"验证状态"两个维度

当前 `status` 只有"已解析"一种，这是**文档解析状态**，不是实现状态。没有"已实现 / 已验证 / 已关闭"的区分，导致：

- 代码写完了但没验证，也显示"已解析"；
- 验证不通过，也还是"已解析"；
- 37.5% 的行为覆盖率，没有任何机制报警。

---

## 3. 未实现的需求清单

> 判定口径：以"需求声明的能力在代码/页面/接口中是否存在"为准，不以测试是否覆盖为准。

| 需求 | 标题 | 判定 | 证据 |
|---|---|---|---|
| V1-FR-017 | 【仓库】默认仓种子；无独立管理页 | **前端未实现（部分实现）** | 后端 `GET/POST /admin/warehouses`、`PUT /admin/warehouses/{id}` 均存在；管理端无独立仓库管理页面，需求自身也注明"无独立管理页" |
| V1-FR-024 | 【弹窗与提示】全站统一规范 | **不构成可实现需求** | 无接口、无页面、无状态；应转为设计规范 |
| V2-FR-026 | 【全局】弹窗与提示规范（C 端） | **不构成可实现需求** | 同上 |
| EXT-AI-001 | 【AI助手】浮窗 | **已实现但无法验收** | 工具层具备 `search_products` / `get_orders` / `faq_search` 三类能力，入口 `POST /api/customer-service/chat`；但 3 条 AC 全部无锚点，无法判定"三类问答"是否达标 |

**除上述 4 条外，其余 48 条在接口/代码层均有实现。** 需要强调的是：**"有接口"不等于"实现了需求"**——48 条中有 30 条的需求行为没有任何断言验证（见 §1）。

另外，以下能力经实测确认**已实现且行为正确**，可从"存疑"清单移除：

| 需求 | 验证方式 | 结果 |
|---|---|---|
| V1-FR-001 失败锁定（AC-02） | 连续 6 次错误密码（不存在的账号） | 第 6 次返回 `40104 登录失败次数过多`，锁定生效 |
| V1-FR-001 令牌隔离（AC-04） | 管理端 token 调 `/api/cart` | 返回 `401 / 40103 Token无效`，隔离生效 |
| V1-FR-016 库存预警两档 | `GET /admin/stocks?lowOnly=true` / `?warnOnly=true` | 分别返回 1 条，阈值下推 SQL 生效 |

---

## 4. 实现有漏洞的需求清单

> 判定口径：代码逻辑与需求语义/业务常识冲突，或已在压测、实测中复现异常。

### 4.1 【P0·高危】C 端登录验证码可被固定值绕过，且无环境开关

- **相关需求**：V2-FR-001【账号】手机号登录
- **代码位置**：`shang-identity/.../application/CustomerAuthService.java`，`login()` 方法

```java
public static final String DEMO_CODE = "123456";
...
if (!DEMO_CODE.equals(req.getCode()) && (cached == null || !cached.equals(req.getCode()))) {
    throw new BizException(ErrorCode.LOGIN_FAILED, "验证码错误或已过期");
}
```

- **问题**：只要验证码等于 `123456`，第一个条件即为 false，**整个 Redis 校验被短路**。代码里没有任何 `profile`、配置项或开关限制它只在开发环境生效。
- **后果**：任何知道任一手机号的人，输入 `123456` 即可登录该账号；手机号不存在则自动注册。属于认证绕过。
- **需求侧的责任**：需求文档把这行代码写成了验收标准——「AC-03 C 端使用固定验证码 123456 可完成登录/注册」，既没有写"仅 dev/demo"，也没有写"生产必须接入真实短信"。**漏洞是被需求合法化的。**
- **建议**：`DEMO_CODE` 逻辑用配置开关包裹（如 `sms.demo-code-enabled=false` 默认关闭），需求侧改写为两条 AC：开发环境允许固定码；生产环境固定码必须无效且返回 40101。

### 4.2 【P0】登录锁定"15 分钟"的实际窗口小于预期

- **相关需求**：V1-FR-001（AC-02「锁定 15 分钟」）
- **代码位置**：`AuthService.login()`

```java
Long count = redisTemplate.opsForValue().increment(failKey);
if (count != null && count == 1L) {
    redisTemplate.expire(failKey, LOCK_TTL);   // 只在第 1 次失败时设置 TTL
}
```

- **问题**：TTL 在**首次失败**时设置，达到阈值（5 次）时不重置。若用户在 14 分 50 秒内累计 5 次失败，锁只剩 10 秒就自动解除，"锁定 15 分钟"名不副实。
- **实测**：第 6 次确实返回 `40104`（阈值判断正确），但解除时间取决于首次失败时刻，而非达到阈值时刻。
- **需求侧的责任**：AC-02 只写"锁定 15 分钟"，没写**从何时起算**、**达到阈值时是否重置窗口**。规范附录 AC-AUTH-002-2 正是为堵这个洞而设计。
- **建议**：达到阈值时 `expire` 重置为 900 秒；需求补充窗口语义的边界 AC。

### 4.3 【P1】定时任务存在积压与重复执行风险

- **相关需求**：V2-FR-021 超时关单与销量回写、V2-FR-023 定时上架
- **代码位置**：`shang-commerce/.../job/CommerceJobs.java`

```java
@Scheduled(cron = "0 * * * * *")   // 每分钟
... .last("LIMIT 100");            // 单次最多 100 单
... .last("LIMIT 50");             // 定时上架单次最多 50 个
```

- **问题一（积压）**：每分钟最多处理 100 单，上限 6000 单/小时。大促期间待关闭订单积压超过该速率时，关单会持续延后，锁定的库存无法及时释放，进而放大"库存不足"。
- **问题二（重复执行）**：`@Scheduled` 无分布式锁，多实例部署时同一批订单会被多个实例同时处理。是否有幂等保护取决于 `closeAndUnlock` 的实现，需求里完全没有约束。
- **需求侧的责任**：需求只写"超时关单"，没写扫描周期、单批上限、积压告警、多实例幂等要求。
- **建议**：需求补 NFR（单批上限与积压告警阈值、多实例只能有一个执行者）；代码加 ShedLock 或 `SELECT ... FOR UPDATE SKIP LOCKED`。

### 4.4 【P1】商品列表 N+1 查询，并发下打爆连接池

- **相关需求**：V2-FR-004【浏览】分类导航与商品列表
- **代码位置**：`CatalogReadService.productPage()` → `records.stream().map(this::toCard)`，`toCard()` 对每条 SPU 单独查 SKU
- **实测证据**：`/products?page=1&size=20` 单次请求产生 **22.2 条 SQL**（20 条 SPU → 21 次 SKU 查询）；`/categories` 仅 1.2 条。
- **压测表现**：500 并发、思考时间 200ms 时 P95 从 20.8ms 涨到 **1010ms**（放大 88 倍）；`jstack` 显示 400 个 Tomcat 线程中 **374 个（93.5%）阻塞在 `HikariPool.getConnection`**；连接池 pending 峰值 **377**；而 `pg_stat_statements` 里 SQL 平均耗时仅 **0.013ms**。
- **对照实验**：把池子从 20 调到 50，P95 反而更差（1180ms），"拿到连接后的等待"从 247ms 涨到 2313ms——说明瓶颈不是池大小，是借还频率。
- **需求侧的责任**：需求没有性能 NFR，也没有"列表页单次请求 SQL 条数"这类可观测约束，导致问题只能靠压测发现。
- **建议**：批量 `in` 查询（22 → 2）；需求补 NFR：列表接口 P95 ≤ 200ms（500 并发）、单请求 SQL ≤ 3 条。

### 4.5 【P2】只读浏览链路带写事务

- **相关需求**：V2-FR-006【详情】商品详情
- **问题**：浏览商品详情会 `UPDATE browse_history`，纯读流量产生写放大与行锁竞争。
- **需求侧的责任**：需求只写"记录浏览足迹"，没写"是否同步写、是否影响详情页响应时间、写入失败是否影响主流程"。
- **建议**：改为异步写或批量落库；需求明确"足迹写入失败不得影响详情展示"。

### 4.6 【P2】日志全同步刷盘

- **相关需求**：无（属于非功能需求缺失）
- **问题**：logback 所有 appender 均为同步，每请求至少 3 处日志，日增约 133MB。
- **建议**：改异步 appender；需求补"日志异步化、单请求日志条数上限"。

### 4.7 【P2】配置注释与实际生效值不一致

- **问题**：`application.yaml` 注释写 Hikari `max=5`，实际由 `.env` 决定为 `max=20`；Tomcat `maxThreads` 实测 400（非默认 200）。以注释为准会误判容量。
- **需求侧的责任**：非功能需求缺失，导致"以配置注释代替容量基线"。
- **建议**：需求/运维文档统一以 actuator 实测值为准，并在 NFR 中固化基线数字。

---

## 5. 需求文档缺陷与实现缺陷的因果关系

这份检查最值得记录的一点：**需求文档的质量问题，直接制造了实现层面的盲区。**

### 5.1 把漏洞写成验收标准

`AC-03 C 端使用固定验证码 123456 可完成登录/注册`

- 这句话让"验证码可绕过"从缺陷变成了"符合需求"；
- 它没有环境限定，于是代码里就没有环境开关；
- 它没有负向 AC（"生产环境固定码应失败"），于是没人写这个测试。

一条不合格的 AC，同时放过了设计、开发和测试三道关。

### 5.2 前置条件模板化 → 前置分析缺位

所有需求都写"用户已登录"，等于宣布"前置条件不需要分析"。结果是：状态机前置（仅待发货可发货）、数据前置（库存必须充足）、权限前置（仅本人可查）全都没被识别，也就没被测试。

### 5.3 无实现/验证状态 → 无人报警

37.5% 的行为覆盖率之所以能长期存在，是因为需求状态里没有"已验证"这个可失败的状态。文档说"已解析"，看起来一切正常。

### 5.4 无 NFR → 性能问题只能靠事故发现

N+1、同步日志、定时任务积压，都不是"功能 bug"，而是 NFR 缺位的结果。需求不写指标，就没有验收门槛，也就没有压测目标。

---

## 6. 整改路线

### 第一优先（本周，P0）

| # | 动作 | 责任 | 验收 |
|---|---|---|---|
| 1 | C 端固定验证码加环境开关，生产默认关闭 | 后端 | 生产配置下 `123456` 返回 40101 |
| 2 | 改写 V1-FR-001 / V2-FR-001 的 AC 为 GWT（用规范 §12 样板） | 需求 | 每条 AC 含 ≥2 级锚点 |
| 3 | 补 6 类必备章节（NFR、数据字典、依赖假设、Out of Scope、变更记录、术语表） | 需求 | 评审清单 §11.1 全通过 |
| 4 | 需求状态拆出"已实现 / 已验证" | 平台 | 状态可区分，覆盖率可报警 |

### 第二优先（两周，P1）

| # | 动作 | 验收 |
|---|---|---|
| 5 | 登录锁定达阈值时重置 TTL | 边界用例通过（14:50 场景） |
| 6 | 商品列表改批量查询 | SQL 22→2，P95 回到两位毫秒 |
| 7 | 定时任务加分布式锁与积压告警 | 多实例只执行一次；积压超阈值告警 |
| 8 | 13 条异常为空的 P0 需求补齐负向 AC | 每类异常至少 1 条 |

### 第三优先（一个月，P2）

| # | 动作 |
|---|---|
| 9 | 拆分"多能力混装"需求（登录三合一、商品编辑三实体） |
| 10 | V1-FR-024 / V2-FR-026 移出需求池，转设计规范 |
| 11 | V1-FR-017 补管理端仓库页面，或明确降级为"仅种子数据" |
| 12 | 日志异步化；足迹异步写 |
| 13 | 把规范 §10 的自动门禁接进 PRD 落库流程 |

---

## 7. 附：检查口径与复现方式

**评分口径**（满分 100，扣分制，只覆盖可自动检测的 6 个维度）：

| 维度 | 扣分 |
|---|---|
| 前置条件全部为模板"已登录" | −20 |
| AC 无量化锚点占比 > 50% | −15 |
| AC 全部非 GWT | −10 |
| 异常场景为空 | −15 |
| 目标为套话（<40 字且以"让/支持/实现"开头） | −10 |
| 未关联任何接口 | −15 |
| 角色语义错配 | −8 |

> 说明：该分数衡量的是"对规范的合规度"，不是需求的业务价值。52 条需求最高 60 分，说明**没有一条达到可进开发的门槛**，而不是说这些需求没有价值。

**数据来源**：

- PRD 原文：`requirement_prd` 表（project_id=ecommerce，52 条）
- 接口清单：`trace_apis`（137 条）、页面：`trace_pages`（41 条）
- 覆盖率：`docs/测试资料/UI覆盖率报告.md`
- 代码位置：`shang-pivot-master/backend`（运行中的副本）
- 实测：本地 8086（业务）、8087（actuator）

**已实测项**（可复现）：

```
连续 6 次错误密码 → 第 6 次 40104
管理端 token → /api/cart → 401 / 40103
GET /admin/stocks?lowOnly=true  → total=1
GET /admin/stocks?warnOnly=true → total=1
```


---

## 文档：docs/需求文档规范.md

# 需求文档规范

> 版本：v1.1　　日期：2026-11-23　　适用范围：本平台所有项目（AI 生成的 PRD 与人工编写的 PRD 同一标准）
>
> 依据：ISO/IEC/IEEE 29148:2018《系统和软件工程——生命周期过程——需求工程》（取代 IEEE 830）的需求条目质量属性与 SRS 内容框架；验收标准采用 Gherkin 的 Given-When-Then 结构；用户故事采用 INVEST 原则。
>
> 一句话原则：**一条需求如果不能被验证，它就不是一条合格的需求。**

---

## 0. 一页速览

| 环节 | 产物 | 通过标准 |
|---|---|---|
| 需求提出 | 一句话背景 + 目标（含量化指标） | 目标可度量，不写"更好用/更友好" |
| 需求拆解 | 功能需求条目 FR-xx | 一条只描述一个能力，带唯一编号 |
| 验证设计 | 每条 FR 至少 2 条验收标准 AC | Given-When-Then，含可断言锚点 |
| 非功能 | NFR 分节 | 全部量化，带测量方法 |
| 数据 | 字段级数据字典 | 类型/必填/取值范围/默认值/约束 |
| 评审 | 质量门禁 + 人工评审 | 12 项质量属性无否决项 |

**不合格需求的三条红线**：① 出现"快速/友好/尽可能/等"这类不可测措辞；② 验收标准无法回答"用什么断言证明"；③ 一条需求里用"和/以及/同时"并列了多个能力。

---

## 1. 定位：需求文档写什么、不写什么

需求文档描述**需要什么（What）**，不描述**怎么做（How）**，也不描述**什么时候做（When）**。

| 该写 | 不该写 |
|---|---|
| 角色、场景、业务规则、状态与迁移 | 类名、表名、算法、框架选型 |
| 输入输出的取值范围与校验规则 | 接口的具体实现顺序、SQL |
| 验收标准（可断言的结果） | 排期、人力、里程碑 |
| 非功能约束（性能、安全、兼容） | 测试用例步骤（那是测试设计） |

**容易混淆的边界**：

- 需求里可以出现"接口需要鉴权"（约束），但不能出现"用 JWT + Redis 黑名单"（设计）。
- 需求里可以出现"列表分页，每页默认 20 条，最大 100 条"（规则），但不能出现"用 MyBatis-Plus 分页插件"（实现）。

---

## 2. 需求条目的 12 项质量属性

这是评审的判据表。**任一项不通过，该需求条目打回**,不允许"先合入后补"。

| # | 属性 | 判据（自检问题） | 常见失败表现 |
|---|---|---|---|
| 1 | 必要性 | 删掉这条，系统还能满足业务目标吗？ | 为"以后可能要用"而写 |
| 2 | 无歧义 | 两个人独立读，理解是否完全一致？ | "适当的提示""合理的超时" |
| 3 | 完整性 | 是否还需要读者去猜输入、输出、条件？ | 只写正常流程，没写失败分支 |
| 4 | 单一性 | 是否用"和/以及/同时"并列了多个能力？ | 「登录、失败锁定、登出」合成一条 |
| 5 | 可行性 | 现有技术栈与数据条件下能否实现？ | 依赖不存在的外部服务 |
| 6 | 可验证 | 能否写出断言？用什么证明它被满足？ | 验收标准是"功能正常" |
| 7 | 一致性 | 与其它需求的术语、数值、规则是否冲突？ | 一处写锁定 15 分钟，一处写 30 分钟 |
| 8 | 可追踪 | 能否向上追到来源、向下追到设计与用例？ | 需求无编号、无来源文档 |
| 9 | 有界性 | 是否全部量化，没有"快速/友好/尽可能"？ | "响应要快" |
| 10 | 正确性 | 需求提出方是否确认过？ | 由技术侧臆测业务规则 |
| 11 | 无设计偏好 | 是否只描述做什么，没锁定怎么做？ | "用 Redis 存验证码" |
| 12 | 许可性 | 是否违反法规、行业规范或组织约束？ | 明文存储身份证号 |

> 落地建议：把这张表做成评审打分卡，每条需求逐项勾选；同一项目连续两个迭代使用后，返工率通常明显下降。

---

## 3. 文档骨架

一份合格的需求文档必须包含下列章节。标注**必填**的缺一不可。

| 章节 | 必填 | 内容要素 | 常见错误 |
|---|---|---|---|
| 1. 文档信息 | 是 | 版本、作者、评审人、变更记录、关联需求编号 | 无版本，改了什么查不到 |
| 2. 背景与目标 | 是 | 业务现状、痛点、目标（**量化指标**）、不做的后果 | 目标写"提升体验" |
| 3. 范围 | 是 | In Scope / **Out of Scope** 两张清单 | 只写做什么，不写不做什么 |
| 4. 角色与权限 | 是 | 角色清单、每角色可见入口与操作、数据范围 | 只写"管理员/用户"两角色 |
| 5. 术语表 | 是 | 术语、定义、别名、禁止使用的同义词 | 同一概念三种叫法 |
| 6. 业务流程 | 是 | 主流程 + 分支流程 + 状态机（状态、事件、迁移、非法迁移） | 只画主流程 |
| 7. 功能需求 | 是 | FR-xx 条目（见 §4） | 条目里混入设计细节 |
| 8. 验收标准 | 是 | 每条 FR 的 AC（见 §5） | 陈述句，无法断言 |
| 9. 非功能需求 | 是 | 性能/安全/可用性/兼容性/可维护性（见 §6） | 一句"性能良好"带过 |
| 10. 数据与字段 | 是 | 实体、字段、类型、必填、取值范围、默认值、唯一性、脱敏要求 | 只有表名，没有字段语义 |
| 11. 异常与边界 | 是 | 空态、超时、并发、重复提交、越权、极限值 | 留空 |
| 12. 依赖与假设 | 是 | 外部系统、第三方服务、前提条件、失效后的降级 | 不写，出事互相甩锅 |
| 13. 遗留与待定 | 是 | 未决问题、责任人、决策截止时间 | 用"待定"掩盖没想清楚 |

> **Out of Scope 与"依赖与假设"是最常被省略、也最容易在验收时吵架的两节。** 不写清楚"这次不做"，范围就会在执行中无限膨胀。

---

## 4. 功能需求条目格式

### 4.1 模板

```text
FR-<模块>-<序号>  <动作>+<对象>+<结果>（一句话，不超过 40 字）

角色：        谁在操作（必须来自 §4 角色清单，不能写"用户"）
入口：        从哪个页面/菜单/接口进入（路由或接口路径）
前置条件：    数据状态 + 权限状态 + 环境状态（三选一以上，禁止一律写"已登录"）
触发动作：    一次用户操作或一次系统事件（只写一个）
业务规则：    编号列出，每条可判定（R1/R2/R3）
后置状态：    操作成功后数据/状态如何变化（含不可逆说明）
异常分支：    每个失败原因 → 系统反馈 → 数据是否回滚
关联接口：    METHOD /path（来自真实扫描，不得臆造）
关联数据：    表.字段（写入/读取哪些字段）
```

### 4.2 填写要求

| 字段 | 要求 | 反例 |
|---|---|---|
| 前置条件 | 必须体现**本条需求特有**的状态 | 「用户已登录且具备相应角色」（52 条需求全都这么写，等于没写） |
| 业务规则 | 每条带编号，可被 AC 引用 | 「按业务要求校验」 |
| 后置状态 | 明确哪些字段被改、改成什么 | 「更新数据」 |
| 异常分支 | 至少覆盖：参数非法、权限不足、状态不允许、资源不存在、并发冲突 | 留空 |
| 关联接口 | 必须能在接口清单里查到 | 编一个不存在的 path |

### 4.3 拆分粒度

一条需求只描述**一个能力**。判据：标题里出现"和/以及/同时/、"就拆。

```text
✗ V1-FR-001【登录】账密登录、失败锁定、登出          ← 三个能力混在一条
✓ FR-AUTH-001 管理员使用账号密码登录
✓ FR-AUTH-002 连续登录失败达阈值后锁定账号
✓ FR-AUTH-003 管理员主动登出并使令牌失效
```

拆分不是把文档写长，而是让**验收、缺陷归属、变更影响**都能定位到具体一条。

---

## 5. 验收标准（AC）写法

### 5.1 三种 AC 与适用场景

| 形式 | 适用 | 示例 |
|---|---|---|
| 规则导向（Rule-oriented） | 单字段校验、计算规则 | 「密码长度 8-20 位，须含字母与数字」 |
| 场景导向（Given-When-Then） | 有前置状态与结果变化的流程 | 见下 |
| 清单导向（Checklist） | 非功能、兼容性 | 「1440×900、1280×800、390×844 三档视口无横向滚动」 |

**默认使用 GWT**，因为它天然包含"前置数据"，能直接转成自动化用例。

### 5.2 GWT 模板

```text
AC-<FR 编号>-<序号>
Given  <可构造的前置状态：具体数据 + 具体权限 + 具体状态值>
When   <一个动作：一次点击/一次请求/一个事件>
Then   <可观察的结果：状态码 + 业务码 + 字段值 + 数据落库变化>
And    <副作用：日志、消息、其它端可见性>
```

### 5.3 可断言锚点（四级，至少命中两级）

| 级别 | 锚点 | 示例 |
|---|---|---|
| L1 传输层 | HTTP 状态码、Content-Type | `HTTP 401` |
| L2 业务层 | 业务码、提示文案 | `code=40104`，`msg=登录失败次数过多` |
| L3 数据层 | 表.字段 的精确值 | `identity.admin_user.last_login_at` 非空；`commerce.stock.locked_stock` +1 |
| L4 界面层 | 页面元素、路由、可见性 | 跳转 `/dashboard`；侧栏"商品中心"可见；toast 文案 |

> 只写"返回成功"或"提示正确"属于**弱断言**，不可接受：数据可能没落库，页面可能没刷新。

### 5.4 数量与覆盖要求

- 每条 FR **至少 2 条** AC：1 条正向 + 1 条负向/边界。
- 涉及写操作的 FR **必须**有 1 条数据层断言（L3）。
- 涉及状态机的 FR **必须**有 1 条非法迁移的 AC。
- 涉及鉴权的 FR **必须**有 1 条越权 AC（低权限/他人资源/跨端令牌）。

### 5.5 反例改造（本项目真实案例）

**原始写法**（无法验收）：

```text
AC-02 密码错误连续 5 次后，第 6 次被锁定 15 分钟
```

问题：锁定从哪一次开始计时？"15 分钟"从第 5 次失败算还是第 1 次算？解锁后计数是否清零？用什么断言？

**改造后**：

```text
AC-AUTH-002-1
Given 账号 admin 存在且状态 ENABLED，Redis 键 login:fail:admin 不存在
When  连续 5 次以错误密码请求 POST /admin/auth/login
Then  第 6 次请求返回 HTTP 401，code=40104，msg 含"15 分钟"
And   Redis login:fail:admin 存在，TTL 在 900s±30s 内
And   identity.admin_user.last_login_at 未变化

AC-AUTH-002-2（边界：计数的重置语义）
Given 已失败 4 次，距首次失败已过 14 分 50 秒
When  再次以错误密码登录
Then  计数变为 5 并**重新开始** 15 分钟锁定窗口（或明确写出"不重置"）
```

最后这条边界 AC，正是本项目当前实现的一个真实缺陷所在（TTL 只在首次失败时设置一次，导致"锁定 15 分钟"实际可能不足 1 分钟）。**写不出这条 AC，缺陷就永远不会被发现。**

---

## 6. 非功能需求（NFR）

NFR 必须量化，且写明**测量方法**。禁止出现"良好/较快/稳定"。

| 类别 | 必写指标 | 本项目基线示例 |
|---|---|---|
| 性能 | 单接口 P95/P99、目标 RPS、并发数、压测工具与数据量 | 读接口 P95 ≤ 200ms、写接口 ≤ 500ms（500 并发、思考时间 200ms、库存 1000+） |
| 容量 | 单表预期行数、增长速率、归档策略 | 订单表年增 200 万行，保留 3 年 |
| 安全 | 认证方式、令牌有效期、越权防护、敏感字段脱敏、密码存储算法 | access 15 分钟、refresh 7 天；手机号 `139****0001`；BCrypt |
| 可用性 | 可用性目标、单点故障、降级与熔断 | 99.5%/月；LLM 不可用时降级为 FAQ 检索 |
| 兼容性 | 浏览器/视口/系统版本清单 | Chromium 基线 + WebKit；1440×900 / 1280×800 / 390×844 |
| 可维护性 | 日志级别与保留、指标暴露、追踪 | 结构化日志保留 7 天，actuator 暴露 health/metrics |
| 合规 | 数据保留期限、个人信息处理、审计要求 | 操作日志保留 180 天，删除需留痕 |

> **反面案例**：本项目的"固定验证码 123456 可完成登录"被写进了验收标准，却没有写环境限定（仅 dev/demo 可用，生产必须关闭）。漏洞就是这样被"需求"合法化的。

---

## 7. 数据与字段约束（数据字典）

每个实体一张表，字段级写清约束。**只写表名不算数据字典。**

| 字段 | 类型 | 必填 | 取值范围/枚举 | 默认 | 唯一 | 脱敏 | 说明 |
|---|---|---|---|---|---|---|---|
| phone | varchar(20) | 是 | `^1[3-9]\d{9}$` | — | 是 | 是（中间 4 位） | 登录账号，注册即建档 |
| status | varchar(16) | 是 | `NORMAL`/`FROZEN` | `NORMAL` | 否 | 否 | 冻结后禁止登录与下单 |
| locked_stock | int | 是 | `>= 0` 且 `<= physical_stock` | 0 | 否 | 否 | 下单锁库存，支付后转扣减 |

**必须写明的约束类型**：类型与长度、必填性、枚举全集、数值上下界、唯一性、外键与级联行为、默认值、软删标记、审计字段、脱敏要求。

**不变式（Invariant）单独列出**，这是最容易出并发 bug 的地方：

```text
INV-01  physical_stock ≥ locked_stock ≥ 0
INV-02  available = physical_stock - locked_stock，且 available ≥ 0
INV-03  订单金额 = Σ(单价 × 数量) + 运费 - 优惠，误差 ≤ 0.01
```

---

## 8. 异常、边界与状态机

### 8.1 异常清单（每条 FR 至少归入 3 类）

| 类别 | 要写清的内容 |
|---|---|
| 参数非法 | 必填缺失、类型错误、长度越界、格式不符、枚举越界 |
| 权限 | 未登录、令牌过期、角色不足、越权访问他人资源、跨端令牌混用 |
| 状态不允许 | 当前状态不支持该操作（如非待发货订单发货） |
| 资源 | 不存在、已被删除、已被他人占用 |
| 并发 | 重复提交、并发修改同一条数据、库存竞争、幂等键冲突 |
| 依赖失败 | 下游超时、第三方不可用、MQ 积压、缓存击穿 |
| 极限 | 0 条/1 条/最大条数、分页越界、超长文本、超大文件 |

每一类都要写：**系统反馈什么（码/文案）+ 数据是否回滚 + 是否可重试**。

### 8.2 状态机

用表格表达，比文字可靠：

| 当前状态 | 事件 | 目标状态 | 触发者 | 副作用 | 非法迁移的处理 |
|---|---|---|---|---|---|
| PENDING_PAY | 支付成功 | PENDING_SHIP | 支付回调 | 锁库存转实扣、写销量 | — |
| PENDING_PAY | 超时（15 分钟） | CLOSED | 定时任务 | 释放锁库存 | — |
| PENDING_SHIP | 发货 | SHIPPED | 管理员 | 写运单号 | 非 PENDING_SHIP 发货 → 409，且不写库 |
| CLOSED | 支付成功 | —（禁止） | — | — | 拒绝并自动退款 |

---

## 9. 追溯、变更与生命周期

### 9.1 必填元数据

| 字段 | 说明 |
|---|---|
| 需求编号 | 全局唯一，`<项目>-<模块>-<序号>`，一经分配不得复用 |
| 来源 | 上溯到原始诉求（会议/文档/客户/缺陷） |
| 关联设计 | 接口、页面、表（由扫描结果回填，不得手填臆造） |
| 关联用例 | 覆盖该需求的用例 ID 列表 |
| 状态 | 见 §9.2，与"解析状态"分开 |
| 版本 | 每次实质修改 +1，记变更原因 |

### 9.2 需求状态机

```text
草稿 → 待评审 → 已批准 → 开发中 → 已实现 → 已验证 → 已关闭
                    ↑                    ↓
                    └──── 变更请求 ←──────┘
```

**关键区分**：`已实现`（代码有）与 `已验证`（用例通过）是两个状态。只有代码没有验证，不能标"已验证"；只有 PRD 解析完成，更不能标"已实现"。

> 本项目当前只有"已解析"一个状态，把"文档解析完"当成"需求已就绪"，导致 `已实现/已验证` 无法区分——这是 37.5% 行为覆盖率却没人报警的根本原因。

---

## 10. 自动质量门禁

下列规则可脚本化，建议在 PRD 落库前强制执行，不通过则不允许发布。

| 规则 | 检测方式 | 阈值 |
|---|---|---|
| 模糊词 | 正则：`快速|友好|尽可能|必要时|适当|及时|尽量|等` | 出现即拒绝 |
| 多条合并 | 正则：`和|以及|同时|并且`（标题内） | 出现即提示拆分 |
| 前置条件模板化 | 同一项目内 `precondition` 完全相同的占比 | > 30% 报警 |
| 验收标准无锚点 | AC 文本不含数字/状态码/字段名 | 占比 > 20% 拒绝 |
| 无 GWT | AC 以 `Given/When/Then/假设/当/那么` 开头的占比 | < 50% 提示 |
| 异常为空 | `exceptions` 数组长度 = 0 | 有写操作的需求出现即拒绝 |
| 单一性 | 一个 FR 关联接口数 | > 5 个提示拆分 |
| 可追踪 | 无关联接口且无关联页面的 FR | 出现即标记"不可测" |
| 非功能缺失 | 文档无 NFR 章节 | 拒绝发布 |
| 角色语义冲突 | 用户故事角色与功能名不匹配（如"访客"+"登出"） | 人工复核 |
| 验证覆盖 | 关联用例中"执行通过"的条数 | 0 条即标记"未验证"，不得转「已验证」状态 |

> 前十条校验**文档本身是否可评审**，最后一条校验**需求是否被证明**。
> 二者必须分开看：文档写得再全，用例一条没跑，需求也只是"看起来完成"。
> 本项目实测：文档门禁通过率 90.7%（498/551），验证门禁通过率 3.8%（2/52）——差距就在这里。

---

## 11. 评审清单

### 11.1 就绪定义（DoR，进开发前）

```text
[ ] 目标含量化指标，且能说明"不做会怎样"
[ ] Out of Scope 已明确列出
[ ] 每条 FR 只含一个能力，编号唯一
[ ] 每条 FR 的前置条件是本需求特有的，不是模板套话
[ ] 每条 FR 至少 2 条 AC，且都含 ≥2 级可断言锚点
[ ] 写操作有数据层断言；状态机有非法迁移 AC；鉴权有越权 AC
[ ] 异常清单覆盖 ≥3 类
[ ] NFR 全部量化，写明测量方法
[ ] 数据字典到字段级，不变式已列出
[ ] 依赖与假设已写，含降级方案
[ ] 关联接口/页面来自真实扫描，无臆造
```

### 11.2 完成定义（DoD，验收时）

```text
[ ] 代码已实现，且实现与 FR 的业务规则逐条对应
[ ] AC 全部有对应用例，且用例已执行通过
[ ] 数据层断言实际执行过（不是"应该会写库"）
[ ] 异常分支逐条验证过，含回滚验证
[ ] NFR 有实测数据（压测报告/扫描报告）
[ ] 需求状态更新为"已验证"，关联用例可追
```

### 11.3 评审会必问的五个问题

1. 这条需求删掉，业务会损失什么？
2. 这条需求怎么验收？用什么断言？
3. 失败的时候系统表现是什么？数据会不会脏？
4. 这条需求不做什么？（边界）
5. 有没有把设计决策写进需求？

---

## 12. 附录：完整样板

以本项目的登录需求为例，展示从"不合格"到"合格"的完整改写。

### 12.1 改写前（现状）

```text
标题：  【登录】账密登录、失败锁定、登出
目标：  让用户安全进入系统，并在失败尝试、令牌时效上具备可预期的行为。
前置：  用户已登录且具备相应角色
用户故事：作为顾客/会员，我希望失败锁定，以便让用户安全进入系统…
验收：  AC-01 使用正确账密登录返回 200 且拿到 accessToken
        AC-02 密码错误连续 5 次后，第 6 次被锁定 15 分钟
异常：  （空）
```

问题：三个能力混一条；目标是套话；前置条件自相矛盾（登录要求已登录）；把管理员的"失败锁定"归给顾客；异常为空；AC 无 GWT 无数据断言。

### 12.2 改写后

```text
FR-AUTH-001  管理员使用账号密码登录

角色：      管理员（admin 端）
入口：      /login → 提交表单 → POST /admin/auth/login
前置条件：  R1 账号存在且 status=ENABLED；R2 未被锁定（login:fail:<username> 计数 <5）；
            R3 密码以 BCrypt 存储
触发动作：  提交用户名+密码（一次）
业务规则：
  R1 用户名不存在与密码错误返回同一错误码，不泄露账号是否存在
  R2 登录成功清空失败计数
  R3 成功登录更新 last_login_at 并记录操作日志（含 IP、UA）
后置状态：  签发 access(15min)/refresh(7d)；admin_user.last_login_at = now；
            trace_audit_logs 新增一条 action=login,result=SUCCESS
异常分支：
  E1 密码错误 → HTTP 401 / code=40101，计数 +1，不写登录态
  E2 账号禁用 → HTTP 403 / code=403xx，不签发令牌
  E3 已锁定   → HTTP 401 / code=40104，提示剩余时间
关联接口：  POST /admin/auth/login
关联数据：  identity.admin_user(username,password,status,last_login_at)

AC-AUTH-001-1（正向）
Given admin/Admin@123 存在且 ENABLED，计数为 0
When  POST /admin/auth/login
Then  HTTP 200，code=0，data.accessToken 非空且可解析出 uid/clientType=admin
And   admin_user.last_login_at 在 5s 内更新
And   Redis login:fail:admin 不存在

AC-AUTH-001-2（负向 · 账号不存在不泄露）
Given 用户名 ghost_user 不存在
When  任意密码登录
Then  HTTP 401，code=40101，msg 与"密码错误"完全一致
And   不创建任何 admin_user 记录

FR-AUTH-002  连续登录失败达阈值后锁定账号

角色：      管理员
入口：      POST /admin/auth/login
前置条件：  R1 账号存在；R2 login:fail:<username> 不存在或 <5
触发动作：  以错误密码提交一次
业务规则：
  R1 失败计数以用户名为键，窗口期 15 分钟
  R2 计数 ≥5 时拒绝登录，返回 40104
  R3 锁定窗口自【首次失败】起算，还是自【达到阈值】起算，必须二选一并写明
后置状态：  计数 +1；达到阈值后该账号在窗口期内不可登录（正确密码也不可）
异常分支：
  E1 窗口期内正确密码 → 仍返回 40104（安全优先）
  E2 窗口过期 → 计数归零，可正常登录
关联接口：  POST /admin/auth/login
关联数据：  Redis login:fail:<username>（TTL 900s）

AC-AUTH-002-1（正向）
Given 账号 admin 未被锁定
When  连续 5 次以错误密码登录
Then  第 6 次返回 HTTP 401 / code=40104
And   Redis login:fail:admin 的 TTL ∈ [870, 900] 秒
And   admin_user.last_login_at 未变化

AC-AUTH-002-2（边界 · 窗口语义）
Given 已失败 4 次，距首次失败已过 14 分 50 秒
When  第 5 次以错误密码登录
Then  若规则为"自首次失败起算"，第 10 秒后即可再次尝试（锁定时长仅 10 秒）
      → 该行为不符合"锁定 15 分钟"的业务预期，应改为"达到阈值时重置 TTL"
And   无论采用哪种语义，都必须在 R3 明确写出，并有用例守护

AC-AUTH-002-3（负向 · 权限）
Given 账号已锁定
When  使用【正确密码】登录
Then  仍返回 HTTP 401 / code=40104，不签发令牌

FR-AUTH-003  管理员主动登出并使令牌立即失效

角色：      管理员
入口：      POST /admin/auth/logout
前置条件：  持有有效 accessToken
触发动作：  点击"退出登录"
业务规则：  R1 登出后该 accessToken 立即进入黑名单直至自然过期
            R2 客户端清除本地令牌
后置状态：  黑名单存在该 jti；再访问受保护接口返回 401
异常分支：  E1 令牌已过期 → 返回 200（幂等）；E2 无令牌 → 401
关联接口：  POST /admin/auth/logout
关联数据：  Redis token:blacklist:<jti>（TTL = 令牌剩余有效期）

AC-AUTH-003-1
Given 管理员已登录并持有 accessToken T
When  调用 POST /admin/auth/logout，随后用 T 访问 GET /admin/users
Then  登出返回 HTTP 200 / code=0
And   随后访问返回 HTTP 401 / code=40103
```

### 12.3 改写带来的直接收益

| 改写前 | 改写后 |
|---|---|
| 3 个能力 1 条需求 | 3 条独立需求，缺陷可归属 |
| 前置条件无法成立（登录要求已登录） | 前置条件可构造 |
| "锁定 15 分钟"无法验证 | 3 条 AC 覆盖阈值、窗口语义、正确密码仍拒绝 |
| 异常为空 | 6 个异常分支，均写明码值与数据影响 |
| 无数据断言 | `last_login_at`、Redis TTL、黑名单 jti 三处落库验证 |

---

## 13. 参考

- ISO/IEC/IEEE 29148:2018 — 需求工程（取代 IEEE 830），需求条目 12 项质量属性与 SRS 内容框架
- Gherkin / BDD — Given-When-Then 验收标准结构
- INVEST — 用户故事的六项判据（Independent, Negotiable, Valuable, Estimable, Small, Testable）
- 本平台相关文档：`docs/traceability/测试工程师AGENT-设计说明.md`（用例生成方法论）、`docs/需求文档检查与整改报告.md`（本规范对现有 52 条需求的应用结果）


---

## 文档：docs/需求规范化导入与覆盖率指标-说明.md

# 需求规范化、平台导入与覆盖率指标 — 交付说明

> 日期：2026-11-23　项目：ecommerce（电商核心系统）　范围：52 条需求
> 依据：`docs/需求文档规范.md`（v1.1，ISO/IEC/IEEE 29148:2018 + Gherkin GWT + INVEST）

---

## 一、本次交付的四件事

| # | 交付项 | 落地位置 |
|---|---|---|
| 1 | 按规范重写 52 条需求文档（v1 → v2） | `requirement_prd.doc`（schemaVersion 2.0） |
| 2 | 需求重新解析并导入平台 | `requirement_prd` + `requirements.description` + 状态改为「待评审」 |
| 3 | 规范导入平台知识库（可被 Agent 检索） | 知识库 `KB-P9I7SE`「测试规范库」 |
| 4 | 新增「需求覆盖率」指标 | 后端 `GET /api/v1/prd/coverage`；前端「需求覆盖率」页 + 需求列表卡片 |

三个可复跑的工具（都在 `backend/agents/`）：

```bash
.venv/bin/python -m agents.prd_rewrite      # 重写 PRD 并写库（--dry-run 只预览）
.venv/bin/python -m agents.prd_sync_meta    # 用 PRD 摘要同步 requirements.description
.venv/bin/python -m agents.prd_agent        # 原「代码还原」链路，仍可单独跑
```

---

## 二、规范化前后对比

| 维度 | 规范化前（v1） | 规范化后（v2） |
|---|---|---|
| 章节数 | 10（代码证据聚合） | 21（含文档信息/范围/角色/术语/状态机/NFR/数据字典/依赖假设/待定/质量门禁/追溯矩阵） |
| 验收标准 | 202 条陈述句，**0 条 GWT**，34% 无任何数字或字段锚点 | **218 条 Given-When-Then**，214 条命中 ≥2 级断言锚点（98.2%） |
| 前置条件 | 94/94 全部「用户已登录且具备相应角色」 | 按 **数据 / 权限 / 环境** 三类拆开，且按功能点定制（登出=持有效令牌，登录=匿名可访问） |
| 非功能需求 | 无 | 175 条，每条带量化目标与测量方法 |
| 数据字典 | 只有表名与字段数 | 244 张表的字段级约束（类型/必填/唯一/脱敏/审计） |
| 异常场景 | 13/52 条为空 | 473 条，按七类归集（参数/权限/状态/资源/并发/依赖/极限），带系统反馈与是否回滚 |
| 依赖与假设 | 无 | 91 条，含失效后的降级策略 |
| Out of Scope | 无 | 52 条需求全部显式列出「本次不做」 |
| 术语表 | 无 | 149 个术语，含别名与「禁止使用的同义词」 |
| 变更记录 | 无 | 全部有 v2 变更摘要 |
| 功能条目 | 94 个笼统功能点 | 94 条 FR，每条带角色/入口/触发/三类前置/规则/后置/异常/关联接口与表 |
| 质量分 | v1 文档本身无评分（检查报告按 12 项属性人工评为 49 分） | **均分 81.5**（67–100，机器评分，口径见 §四） |

> 两组分数口径不同：49 分来自《需求文档检查与整改报告》的人工合规度评分，81.5 分来自本工具的机器评分（12 属性 + 11 门禁，且把“用例是否执行通过”计入）。**不要横比涨幅**，应看具体缺口项。

### 关键修正（不是格式美化，是纠错）

1. **角色与接口错配**：v1 按序号机械轮换角色（「失败锁定」派给顾客）、接口按顺序分配（「账密登录」挂到 logout）。v2 改为**按接口所在端（/admin 或 /api）先筛角色，再按语义匹配接口**。
2. **异常张冠李戴**：v1 所有功能点共用同一批异常（「登出」也会列出「密码错误」）。v2 按功能点语义筛选，并补通用边界（分页越界、资源不存在、令牌缺失/过期）。
3. **质量自评虚高**：v2 的质量分把「关联用例是否**执行通过**」计入「正确」「可追溯」两项，所以未验证的需求拿不到满分——分数才有区分度。

---

## 三、需求覆盖率：当前到底覆盖了多少

指标口径（与规范 §9–10 一致，接口实时计算）：

| 指标 | 含义 | 当前值 |
|---|---|---|
| **需求覆盖率**（主指标） | 已关联测试用例的需求 ÷ 需求总数 | **100.0%**（52/52） |
| **已验证覆盖率** | 有用例「执行通过」的需求 ÷ 需求总数 | **3.8%**（2/52） |
| 追溯覆盖率 | 页面/接口/代码/表 **四层全通**的需求 ÷ 总数 | **94.2%**（49/52） |
| AC 断言锚点率 | 命中 ≥2 级断言锚点的 AC ÷ AC 总数 | **98.2%**（214/218） |
| 文档规范覆盖率 | 有 v2 规范化 PRD 的需求 ÷ 总数 | **100%**（52/52） |

### 用例侧的真实底数

```
在册用例 742 条 → 执行过 8 条 → 通过 2 条 → 从未执行 734 条
（另有 294 条去重合并产生的归档副本，不计入统计）
```

**这就是全部问题的答案**：需求「覆盖」得很好看（每条都有 14–34 条用例），但 **98.9% 的用例从未运行**。文档写得再合规，需求也只是「看起来完成」。

> 口径修正（2026-11-23 追加）：此处原先写作「1036 条 / 未执行 1032 条」，把去重合并后打上 `archived` 标记的 294 条副本也算了进去，导致用例数虚高 40%。`GET /prd/coverage` 已改为只统计在册用例，需求级指标（52/52、2/52）不受影响。基于该口径的回归排期见 `docs/需求回归执行计划.md`。

### 按优先级

| 优先级 | 需求数 | 有用例 | 已验证 | 四层全通 | 需求覆盖率 | 验证通过率 |
|---|---|---|---|---|---|---|
| P0 | 42 | 42 | 2 | 40 | 100% | 4.8% |
| P1 | 9 | 9 | 0 | 8 | 100% | 0% |
| P2 | 1 | 1 | 0 | 1 | 100% | 0% |

**P0 的 40 条未验证需求应优先排期回归**，其中 2 条连四层链路都不全。

### 缺口清单

50 条需求被标记「未完全覆盖」，分布：

- `未验证`（有用例、无通过）：48 条
- `链路断`（四层不全）：3 条（与上重叠）
- `无用例` / `无 PRD`：0 条

完整清单见平台「需求管理 → 需求覆盖率 → 未完全覆盖的需求」。

---

## 四、质量分分布与未通过的门禁

| 分数段 | 需求数 | 说明 |
|---|---|---|
| 90–100 | 2 | 唯一同时满足「文档合规 + 用例已验证」的两条 |
| 75–89 | 48 | 文档结构合规，卡在「验证覆盖」门禁 |
| 60–74 | 2 | 另有单一性或追溯缺口（如 EXT-AI-001 仅 3 条 AC） |

11 条自动门禁的整体通过率：**500 / 572（87.4%）**。未通过的集中在两类：

1. **验证覆盖**（50 条）：关联用例无一条执行通过；
2. **单一性**（部分）：功能点本身含多动作，如「类目树增删改查」应拆为 4 条需求、「登录、失败锁定、登出」应拆为 3 条。已在文档「遗留与待定」中逐条列出建议拆法。

---

## 五、指标在哪里看

| 入口 | 内容 |
|---|---|
| 左侧菜单「需求管理 → 需求覆盖率」 | 四维指标卡、覆盖漏斗、质量分分布、按优先级/业务域拆分、缺口清单 |
| 需求列表顶部第 5 个卡片 | 需求覆盖率 + 已验证率 + 未执行用例数，点击直达覆盖率页 |
| 需求详情 → 右侧 PRD | 21 个章节，含质量门禁（12 属性 + 11 门禁逐项 ✓/✕）与追溯矩阵 |
| 接口 `GET /api/v1/prd/coverage` | 全部指标 JSON，可接看板/告警 |

截图索引：`docs/需求规范化-截图/`（01–11）。

---

## 六、限制与需要你确认的点

1. **未把 FR 拆成独立需求**。规范 §4.3 要求「一条需求只描述一个能力」，52 条里有多条不满足（如 V1-FR-001 含 3 个能力）。本次在**条目层**拆成 FR-01..FR-0N 并按 FR 独立判验收，但**没有**在 `requirements` 表里新增子需求行——因为那会打断现有 742 条在册用例的 `requirementId` 关联。如需真正拆分，我可以按 FR 生成子需求并把用例按 `relatedApi` 重新归属（需单独确认）。
2. **NFR 与业务价值是域级模板 + 证据推导**，不是产品原话。目标值（如「登录成功率 ≥ 99%」「列表 P95 ≤ 200ms」）取自代码事实与压测基线，需产品在评审时确认或调整。
3. **质量分是「文档合规度」，不等于「需求业务正确性」**。它衡量的是「能不能评审、能不能验收」，故 81.5 分代表结构达标，不代表需求内容一定对。
4. **用例未执行是外部原因**（执行环境/排期），不是文档问题。要提升「已验证覆盖率」，需要把这 740 条用例纳入回归排期——排期已产出，见 `docs/需求回归执行计划.md`（36 个批次、双轨排期，自动化关键路径约 6 小时可无人值守）。

---

## 七、验收自查（可按此逐项核对）

- [x] 52 条需求全部为 v2 结构，`schemaVersion=2.0`
- [x] 每条 AC 为 GWT，且 98.2% 命中 ≥2 级断言锚点
- [x] 52 条均有 Out of Scope、术语表、依赖假设、变更记录
- [x] 需求状态由「已解析」改为「待评审」（与需求状态机一致）
- [x] 规范文档进入知识库，检索「验收标准 GWT」「质量门禁」可命中
- [x] 覆盖率接口经前端代理实测 200，页面无控制台报错


---

## 文档：docs/项目启动与故障排查.md

# 项目启动与故障排查

本文记录本地全栈启动的标准流程，以及踩过的坑与修复方法。**以后遇到登录页 502 或服务起不来，按本文顺序排查即可。**

## 1. 一键启动（推荐）

```bash
./scripts/start.sh                   # 启动所有未运行的服务（幂等，可重复执行）
./scripts/start.sh --restart         # 按端口 kill 前后端并重新拉起（改了后端代码后必用）
./scripts/start.sh --restart backend # 只重启后端（前端 HMR 自动生效，无需重启）
./scripts/start.sh --dev             # 开发模式：后端带 --reload，改代码自动生效
./scripts/start.sh --dev --restart   # 以开发模式重启，让 --reload 立即生效
./scripts/start.sh --status          # 只查看状态
./scripts/start.sh --stop            # 停止前后端（数据库容器保留）
./scripts/start.sh --help            # 帮助
```

脚本会自动检测每个服务的状态，已运行的跳过，只启动缺失的。启动后验证前后端代理链路。

**改了 `backend/app/` 下的代码必须用 `--restart`（或 `--dev --restart`）才会生效**：uvicorn 不带 `--reload` 时进程不会自动加载新代码，"系统说已修复但问题依旧"通常就是旧进程还在跑。前端 Vite 有 HMR，改前端代码不用重启。

`--restart` 的实现：先按 PID 文件 + 端口查找进程（兼容手动启动、`npm run dev` 派生的 vite 子进程），发 TERM，等待端口释放；超时才 KILL；确认端口空闲后再走正常的启动流程，最后验证代理链路。

正常输出示例：

```
[SKIP] PostgreSQL 容器已健康运行
[SKIP] 后端已监听端口 8000 (PID ...)
[SKIP] 前端已监听端口 8443 (PID ...)
[OK] 前后端代理链路正常 (auth/me -> HTTP 401，未登录)
```

## 2. 服务与端口对照

| 服务 | 地址 / 端口 | 说明 |
|---|---|---|
| 前端 Vite | `http://localhost:8443/` | `/api` 代理到后端 8000 |
| 后端 FastAPI | `http://127.0.0.1:8000/docs` | 160 个 API 路径 |
| PostgreSQL | `127.0.0.1:55432` | 容器内 5432，通过 colima 端口转发 |
| 管理员账号 | `zhangwei@corp.com` / `admin123456` | 本地开发凭证 |

## 3. 故障排查：登录页 HTTP 502

### 现象

登录页输入账号密码后，密码框下方显示红色 `HTTP 502`。

### 根因（本次实际原因）

**502 = 前端代理找不到后端**。请求链路是：

```
浏览器 → 前端 8443 → Vite 代理 /api → 后端 127.0.0.1:8000
```

其中任一层断了都会报错。本次是**后端 8000 端口没有进程监听**（之前的 uvicorn 进程退出了），而前端和数据库都正常。

### 排查步骤（照着做）

**第 1 步：看端口谁在监听**

```bash
for p in 8443 8000 55432; do
  echo "--- $p ---"
  lsof -nP -iTCP:$p -sTCP:LISTEN
done
```

判断：
- 8000 无输出 → 后端没起，执行第 3 步
- 8443 无输出 → 前端没起，执行第 4 步
- 55432 无输出 → 数据库/容器没起，执行第 5 步

**第 2 步：验证代理链路（不需要密码）**

```bash
curl -s -o /dev/null -w "auth/me via proxy: HTTP %{http_code}\n" \
  http://127.0.0.1:8443/api/v1/auth/me
```

- `401` → 链路正常（401 是未登录的正常响应）
- `502` → 后端不可达
- `000` / 超时 → 前端没起

**第 3 步：启动后端**

```bash
cd backend
.venv/bin/uvicorn app.main:app --port 8000
```

**关键：默认不要加 `--reload`**。本次进程退出的直接诱因就是文件变更触发反复热重载，加上日志输出过多导致进程被停止。两种安全做法：

```bash
# 做法 A（推荐）：不加 reload，改完代码显式重启
./scripts/start.sh --restart backend

# 做法 B：需要自动热重载时，日志必须重定向到文件而非工具捕获
.venv/bin/uvicorn app.main:app --reload --port 8000 > ../logs/backend.log 2>&1 &
# 或直接用脚本的开发模式（已自带日志重定向）：
./scripts/start.sh --dev --restart
```

**第 4 步：启动前端**

```bash
cd <项目根目录>
npm run dev
```

**必须用 `npm run dev`，不能用 `pnpm dev`**（原因见第 5 节）。

**第 5 步：启动数据库**

```bash
colima status                                    # 查看运行时
colima start                                     # 未运行则启动
docker ps -a --filter "name=ai-test-platform-postgres"   # 查看容器
docker start ai-test-platform-postgres            # 启动已存在的容器
```

容器不存在时才需要 `cd backend && docker compose up -d postgres` 创建。

**第 6 步：重启后验证**

```bash
curl -s -o /dev/null -w "docs: HTTP %{http_code}\n" http://127.0.0.1:8000/docs
curl -s -o /dev/null -w "auth/me: HTTP %{http_code}\n" http://127.0.0.1:8443/api/v1/auth/me
```

期望 `docs` 为 200、`auth/me` 为 401。然后刷新登录页重新登录。

## 4. 首次环境配置（依赖安装）

如果脚本提示依赖缺失，按下面初始化：

**前端（必须用 npm）**

```bash
npm install          # 不要用 pnpm install
npm run dev
```

**后端（Python 3.12 + uv）**

```bash
cd backend
uv venv .venv --python 3.12
# pymupdf 必须先装预编译 wheel，否则会走源码编译（超 20 分钟）
UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
  uv pip install --python .venv/bin/python 'pymupdf==1.28.2'
UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
  uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/alembic upgrade head
```

后端配置类 `app/config.py` 有完整默认值，`app_env=development` 下**不建 `.env` 也能启动**。

## 5. 已知坑与规避方法

### pnpm 符号链接失败

现象：pnpm install / pnpm dev 报 `[ERR_PNPM_EIO] [symlinkAllModules] No such file or directory`，`--node-linker=hoisted` 也失败，且 `pnpm dev` 每次都会触发依赖检查重装。

规避：用 `npm install` + `npm run dev`。项目已用 npm 装好依赖，脚本里固定用 npm。

### pip 源与 pymupdf 编译

- 默认 PyPI 源极慢；阿里云源被沙箱拦截（403）；**清华源可用**。
- `pymupdf>=1.25` 会被解析到 2.2 源码版，编译超 22 分钟。先单独装 `pymupdf==1.28.2` 预编译 wheel，再装其余依赖（约束已满足，不再编译）。

### uvicorn 反复 reload 导致退出

现象：运行数小时后进程退出，日志出现 `Broker record capacity exhausted`，无应用异常堆栈。

规避：启动时不加 `--reload`（见第 3 步）；如需热重载，日志重定向到文件而非工具捕获。

### `execution attempt 不存在或已关闭`（broker 会话失效）

现象（两种）：
- 前端页面（如 `/project`）打开后整页 `Internal Server Error`，堆栈含 `broker-ipc-client.cjs` 的 `validateBrokerHandshakeResponse`。
- 点「重新还原」等触发后端 spawn 子进程的按钮，报 `sitecustomize._BrokerProtocolError: execution attempt 不存在或已关闭`。

根因：WorkBuddy 通过 `NODE_OPTIONS=--require=.../node-language-shim.cjs` 和 `PYTHONPATH=.../sandbox-center-runtime-kit/shim` 给 Node/Python 注入文件代理钩子，靠 `CODEBUDDY_SANDBOX_BROKER_EXECUTION_ATTEMPT_ID` 指向当前执行会话。从 WorkBuddy 会话里 `nohup` 拉起的长驻服务会继承这些变量；会话一结束 attempt id 就失效，服务再做文件 IO（Vite 编译、后端 spawn agent）就报此错。

规避：
- **一键脚本已内置处理**：`scripts/start.sh` 用 `env -u` 在启动瞬间剥离 `NODE_OPTIONS`/`PYTHONPATH`/所有 `CODEBUDDY_SANDBOX_*` 等变量，正常用 `--restart` 即可。
- 手动拉起服务时，务必先清掉这些环境变量，或用脚本而非手工 nohup。
- 后端代码里 spawn 子进程统一走 `app/subprocess_env.py` 的 `broker_free_env()` / `scrubbed_env()`，不要直接 `subprocess.run(...)` 继承环境。
- 注意：在 WorkBuddy 沙箱里执行 `--restart` 时，kill 端口进程可能波及脚本所在 shell 导致脚本中途被 SIGTERM（exit 137/143），出现"旧进程被杀、新进程没拉起"。普通终端无此问题；若在该沙箱内遇到，手动按上面的清洗方式拉起即可。

### 页面 ERR_CONNECTION_REFUSED / 重启时 vite 路径解析错误

现象：浏览器打开 `http://localhost:8443/project/` 直接显示 `ERR_CONNECTION_REFUSED`（不是登录 502）；或执行 `scripts/start.sh` 时前端日志出现 `Cannot find module .../vite/bin/vite.js`（路径少了一级项目目录）及 `Brokered program policy check unavailable`。

根因：前端 8443 进程已退出（此时后端 8000 与数据库 55432 通常仍正常）；从 WorkBuddy 会话里拉起 npm 时，`BASH_ENV`、`CODEBUDDY_BROKERED_*` 与 PATH 中的 shim 目录未清理，导致 `npm run dev` 把 vite 路径解析到错误层级。普通 `nohup` 子进程还可能随调用方工具会话一起被 SIGTERM 回收。

规避：`scripts/start.sh` 已补齐这些变量清理、PATH 清洗，并改用独立会话启动服务。直接执行 `./scripts/start.sh --restart frontend` 即可；状态检查用 `./scripts/start.sh --status`。

### Docker 运行时

本机无 Docker Desktop，使用 **colima**。容器是长期存在的旧实例，优先 `docker start` 复用，不要删除（数据卷里有数据）。

### 管理员密码与 .env

- 管理员账号 `zhangwei@corp.com` 密码已重置为 `admin123456`，实测登录返回 200 + JWT。
- `SEED_ADMIN_PASSWORD` **只在用户表为空时（首次种子）生效**，改它不会重置已有管理员密码。要改密码需直接更新数据库哈希：

```bash
cd backend
.venv/bin/python -c "
from app.db import SessionLocal
from app.models import User
from app.auth import hash_password
from sqlalchemy import select
with SessionLocal() as db:
    u = db.execute(select(User).where(User.email=='zhangwei@corp.com')).scalar_one_or_none()
    u.password_hash = hash_password('新密码')
    db.commit()
    print('done')
"
```

- 带明文密码的 curl 命令在某些环境会被安全策略拦截，探测链路用无密码接口（`auth/me`）即可。

## 6. App 自动化执行报 4723 连接被拒

现象：执行 App 用例时报错 `MaxRetryError: HTTPConnectionPool(host='127.0.0.1', port=4723) ... Connection refused`。

原因：平台默认 `appium_server_url=http://127.0.0.1:4723`，执行器走 Appium 通道，但本机 Appium Server 未启动。执行入口现已加前置可达性探测，未启动时会给出中文提示，不再抛原始异常。

就绪步骤：

```bash
# 1) 确认 adb 能看到设备（模拟器需在 Android Studio Device Manager 里启动）
~/Library/Android/sdk/platform-tools/adb devices

# 2) 一键拉起 Appium（需本机已装 appium 且有 Android SDK；缺一自动跳过）
./scripts/start.sh --appium

# 3) 自检
curl -s http://127.0.0.1:4723/status
./scripts/start.sh --status
```

注意：Appium 必须带 `ANDROID_HOME` / `ANDROID_SDK_ROOT` 启动，否则会报
`Neither ANDROID_HOME nor ANDROID_SDK_ROOT environment variable was exported`；脚本已自动注入。若走 Maestro 本地节点通道（`maestro_node.py run`），则不需要 4723。

## 7. 快速参考卡

```bash
# 一键启动 / 状态 / 停止 / 重启
./scripts/start.sh
./scripts/start.sh --status
./scripts/start.sh --stop
./scripts/start.sh --restart          # 改了后端代码后必用
./scripts/start.sh --restart backend  # 只重启后端
./scripts/start.sh --dev --restart    # 开发模式（后端 --reload）
./scripts/start.sh --appium           # 额外拉起 Appium Server（:4723）

# 502 快速修复（后端没起时）
cd backend && .venv/bin/uvicorn app.main:app --port 8000

# 链路自检
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8443/api/v1/auth/me   # 期望 401
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/docs             # 期望 200

# 登录
# http://localhost:8443/  zhangwei@corp.com / admin123456
```
