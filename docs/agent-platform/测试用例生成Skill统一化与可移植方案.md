# 测试用例生成 Skill 统一化与可移植方案

> 版本：v2.0 ｜ 日期：2026-12-09
> 替代：`docs/agent-platform/测试用例生成Skill集成方案.md`（v1 的 `engine` 分派设计作废）
> 适用范围：AI Studio 平台需求管理模块及所有项目的测试用例生成能力

---

## 1. 问题与结论

### 1.1 v1 设计的问题

v1 提出在路由层按 `engine` 分派到 `CaseAgentEngine` 或 `TestCaseDesignerSkillEngine`。该设计有三个硬伤：

1. **双引擎口径不一致**：两套生成逻辑、两套覆盖规则、两套质量判断，无法保证用例的完整性与准确性一致。
2. **选择成本转嫁给用户**：用户不知道该选哪个，平台也无法对结果负责。
3. **WorkBuddy Skill 不可移植**：`test-case-designer` 目前装在 `~/.workbuddy/skills/`，是用户级本地目录，**不会随仓库 clone**。他人拿到代码后平台缺件，能力不可用。

### 1.2 新结论

1. **统一生成入口**：需求详情的「生成测试用例 / 补充生成」只调用一个平台内 Skill —— `test-case-designer`。不提供引擎选择，不再分派到 `case_agent`。
2. **Skill 资产随仓库分发**：在平台仓库内建立 `backend/skills/test-case-designer/`，把 Skill 的清单、规则、参考文档、校验脚本、测试全部纳入 Git。任何项目 clone 后都自动具备该能力。
3. **平台级注册、项目级复用**：Skill 属于平台层（`scope=platform`），项目只提供输入数据（需求、接口、已有用例），不持有 Skill 副本，不绑定具体项目。
4. **强校验 + 明确兜底**：Skill 缺失/损坏时构建和启动阶段即暴露，不静默退化；模型不可用时退化为规则模式并显式标注；输出必须通过 Schema + 质量门禁才进入待评审。

---

## 2. 模块边界调整

### 2.1 边界总览

```mermaid
flowchart LR
    subgraph FE[前端 - 不变为主]
      A[RequirementDetail] --> B[RelatedCasesCard]
    end
    subgraph API[路由层 - 变薄]
      C[testing.py preview/generate]
    end
    subgraph APP[平台能力层 - 新增]
      D[testcase_design service]
      E[SkillRegistry]
      F[TestCaseDesignerSkill]
      G[InputBuilder]
      H[QualityGate]
      I[TestCaseMapper]
    end
    subgraph ASSET[仓库内 Skill 资产 - 新增]
      J[backend/skills/test-case-designer/]
    end
    subgraph LEGACY[历史能力 - 降级]
      K[agents/case_agent.py]
    end

    B --> C
    C --> D
    D --> E
    E --> J
    D --> G --> F --> H --> I
    I --> C
    K -.仅历史回填/CLI，不再被路由调用.-> C
```

### 2.2 各模块职责

| 模块 | 现在 | 调整后 |
|---|---|---|
| `RelatedCasesCard.tsx` | 调 preview/generate，带 `requirementId/includeTitles` | **基本不变**；去掉 `engine` 概念；增加 Skill 元信息展示 |
| `src/api/testcases.ts` | `agentPreview/agentGenerate` | 改名或保留路径别名；请求体去掉 `engine/skillId`；响应增加 `skillVersion/qualityScore/automationSummary` |
| `backend/app/routers/testing.py` | `agent_preview_cases` / `_agent_generate_impl` 直接调 `case_agent` | 变薄：只做权限、参数校验、任务记录、调用 `testcase_design` 服务、落库 |
| `backend/agents/case_agent.py` | 主生成引擎 | **降级为 legacy**：仅供历史数据回填/离线 CLI；不得被需求详情路由调用 |
| `backend/app/skills/registry.py`（新增） | 无 | 平台统一 Skill 注册/加载/校验/摘要；命名空间隔离 quality 与 generation |
| `backend/app/testcase_design/`（新增） | 无 | 统一生成服务：输入构建、Skill 调用、质量门禁、字段映射、兜底 |
| `backend/skills/test-case-designer/`（新增） | 无 | Skill 资产随仓库分发，版本化、可校验、可移植 |
| `backend/app/store.py` / TestCase schema | 无扩展字段 | 增加可选字段：`automationLevel/needsInfo/skillVersion/skillSha256/sourceLevel/qualityScore` |
| `backend/tests/test_skill_registry.py`（新增） | 无 | 校验 clone 后核心 Skill 存在且合法，CI 必跑 |

### 2.3 与现有质量 Skill 的关系

平台已有 33 个质量 Skill（`backend/app/quality/skills/*/skill.json`，`quality.engine.CATALOG`）。本次不重写它们，但**收敛为同一注册机制**：

- `SkillRegistry` 扫描两个命名空间：
  - `quality.*` ← `backend/app/quality/skills/*`
  - `platform.*` ← `backend/skills/*`
- `test-case-designer` 注册为 `platform.test-case-designer`。
- 质量工作台仍可展示/复用该 Skill，但用例生成路由只认 `platform.test-case-designer`，不再走 `quality.engine.execute()`。
- 避免两套清单、两套版本号、两套哈希逻辑。

---

## 3. 路由与调用流程（统一，不分派）

### 3.1 请求模型调整

```python
# backend/app/schemas.py
class AgentCaseGenerateRequest(BaseModel):
    requirementId: str | None = None
    dryRun: bool = False
    overwrite: bool = False
    includeTitles: list[str] = Field(default_factory=list)
    # 删除 engine / skillId 字段；保留未知字段忽略以兼容旧前端
```

旧前端若仍传 `engine`，Pydantic 默认忽略；服务端一律走 `test-case-designer`。前端后续清理该字段即可。

### 3.2 调用链

```mermaid
sequenceDiagram
    participant U as 用户
    participant FE as RelatedCasesCard
    participant API as testing.py
    participant SVC as testcase_design service
    participant REG as SkillRegistry
    participant SK as test-case-designer
    participant QG as QualityGate
    participant ST as store/testCases

    U->>FE: 点击生成/补充生成
    FE->>API: POST /testcases/agent/preview {requirementId,...}
    API->>SVC: preview(pid, req, existing)
    SVC->>REG: get("platform.test-case-designer")
    REG-->>SVC: skill(manifest, sha256, assets) 或抛 SkillUnavailable
    SVC->>SK: build_input(requirement, apis, existing)
    SK->>SK: 生成候选用例（规则+可选模型）
    SK->>QG: validate(cases)
    QG-->>SK: score / errors / warnings / gaps
    SK-->>SVC: candidates + qualityReport
    SVC->>SVC: classify_duplicates()
    SVC-->>API: preview DTO
    API-->>FE: 统计 + 疑似重复列表

    U->>FE: 勾选疑似重复，确认生成
    FE->>API: POST /testcases/agent/generate
    API->>SVC: task_service.record(... generate_drafts ...)
    SVC->>REG: get(skill)
    SVC->>SK: generate(...)（同一 Skill，同一校验）
    SK->>QG: validate(...)
    QG-->>SK: 通过/带警告
    SK-->>SVC: SkillCase[]
    SVC->>SVC: map → TestCase 草稿（status=待评审）
    SVC->>ST: put testCases
    SVC-->>API: draftIds + qualityReport + skillVersion
    API-->>FE: message / totalCases
    FE->>FE: onGenerated() → reloadCases()
```

### 3.3 关键不变量

1. preview 与 generate **调用同一个 Skill、同一套输入构建、同一套质量门禁**；不得出现「预览 A 生成 B」。
2. 生成结果永远是 `待评审` 草稿；评审入库由现有流程负责。
3. 路由层不包含任何生成规则、Prompt、类型映射逻辑。
4. 历史 `case_agent` 不在该链路中。

---

## 4. Skill 注册 / 加载 / 校验机制

### 4.1 仓库内资产结构

```
backend/skills/test-case-designer/
├── skill.json                    # 平台 Skill 清单（必需）
├── SKILL.md                      # 生成规范/工作流（必需）
├── input.schema.json             # 输入契约
├── output.schema.json            # 输出契约（SkillCase[]）
├── cases.schema.json             # 单条用例结构（复用/引用）
├── examples/
│   └── cart-cases.md             # 校准样例
├── references/
│   ├── coverage-dimensions.md
│   ├── quality-rubric.md
│   └── automation-guide.md
├── scripts/
│   ├── validate_cases.py         # 质量门禁脚本（平台内 Python 实现）
│   └── build_input.py            # 输入规范化辅助
├── tests/
│   └── test_skill_contract.py    # 资产自检
└── CHANGELOG.md
```

> 这些文件全部进 Git；禁止依赖 `~/.workbuddy/skills/`。WorkBuddy 本地 Skill 只作为**创作源**，定稿后复制进平台仓库并纳入版本管理。

### 4.2 manifest（`skill.json`）

```json
{
  "id": "platform.test-case-designer",
  "name": "测试用例设计器",
  "version": "1.0.0",
  "scope": "platform",
  "kind": "generation",
  "entrypoint": "app.testcase_design.skill:TestCaseDesignerSkill",
  "inputSchema": "input.schema.json",
  "outputSchema": "output.schema.json",
  "qualityGate": "scripts/validate_cases.py",
  "requiredFiles": [
    "SKILL.md", "input.schema.json", "output.schema.json",
    "references/coverage-dimensions.md", "references/quality-rubric.md",
    "references/automation-guide.md", "scripts/validate_cases.py"
  ],
  "minPlatformVersion": "1.0.0",
  "status": "active",
  "fallback": "degraded-rules",
  "description": "根据需求、接口契约与已有用例生成结构化、可追溯、可评估自动化潜力的测试用例"
}
```

### 4.3 加载流程

`backend/app/skills/registry.py` 在应用启动时执行：

1. 以 `backend/` 为根，扫描固定路径：
   - `skills/*/skill.json` → `platform.*`
   - `app/quality/skills/*/skill.json` → `quality.*`
2. 读取 manifest，校验必填字段、semver、`scope/kind` 枚举、唯一 id。
3. 校验 `requiredFiles` 全部存在且非空。
4. 用 `jsonschema.Draft202012Validator.check_schema()` 校验输入/输出 Schema。
5. 用 `examples/` 中的样例做 Schema 正向校验。
6. 逐文件计算 SHA-256，生成 `contentSha256`：包含 manifest、SKILL.md、references、scripts、schemas。
7. 尝试导入 `entrypoint`，确认类可实例化且实现 `preview/generate` 接口。
8. 任一核心 Skill（`scope=platform`，`status=active`）失败 → **启动失败并打印明确错误**，不静默降级。
9. 非核心 Skill 失败 → 标记 `status=invalid`，从可用清单移除，记录错误，不影响平台启动。

### 4.4 运行时接口

```python
class SkillRegistry:
    def get(self, skill_id: str, status: str = "active") -> LoadedSkill: ...
    def list(self, scope: str | None = None) -> list[SkillDescriptor]: ...
    def health(self) -> dict[str, Any]: ...   # id/version/sha/status/error

registry = SkillRegistry()  # 应用启动时加载
```

提供只读接口 `GET /skills/registry`，管理员可查看已加载 Skill、版本、哈希、状态与错误。

### 4.5 版本锁定与可复现

每次生成任务记录：

```json
{
  "skillId": "platform.test-case-designer",
  "skillVersion": "1.0.0",
  "skillSha256": "...",
  "inputSha256": "...",
  "input": {"requirementId": "...", "apiCount": 12, "existingCaseCount": 5}
}
```

写入任务记录与每条用例扩展字段，满足「历史用例可复现当时生成逻辑」的要求，与现有 Q-22 Skill 版本锁定思路一致。

### 4.6 CI 校验

新增 `backend/tests/test_skill_registry.py`：

- clone 后必须能加载 `platform.test-case-designer`
- manifest / schema / requiredFiles 全部合法
- `scripts/validate_cases.py` 对 `examples/` 样例输出通过
- Skill 内容哈希与 `manifest` 中记录的基线一致（若记录）

**CI 失败即阻断合并**，从机制上保证他人 clone 后平台完整。

---

## 5. 缺失与异常兜底策略

| 场景 | 兜底 | 用户可见 | 是否可生成 |
|---|---|---|---|
| Skill 资产缺失 / manifest 非法 | 启动失败；CI 阻断 | 部署阶段报错，列出缺失文件 | 否 |
| Skill 运行时不可用（entrypoint 导入失败） | 标记 invalid，接口返回 503 | toast「用例生成 Skill 不可用，请联系管理员」 | 否 |
| 项目级覆盖 Skill 缺失 | 自动回退到平台核心 Skill | 无感，任务记录标注 `fallback=platform-core` | 是 |
| 模型不可用 / 无 API Key | 退化为确定性规则模式 | 横幅「模型不可用，已用规则模式生成，来源等级 L1」 | 是（降级） |
| 输入不足 L2 | 返回 400 + 问题清单 | Modal 展示需补材料，不生成 | 否 |
| 输出不符合 Schema | 丢弃非法用例，保留合法部分；全部非法返回 500 | toast 显示跳过条数与原因 | 部分 |
| 质量自检 < 90 | 仍生成草稿，标记 `qualityScore` 与 `needsManualReview=true` | Modal 提示自检未过，需人工复核 | 是（带标记） |
| 生成超时 | 任务状态 failed，保留 taskId | toast「生成超时，可在任务中心查看」 | 否 |
| 并发重复提交 | 幂等键 `requirementId + skillSha256 + inputSha256` | 第二次请求返回同一任务结果 | 是（一次） |
| 需求被删除/权限不足 | 404 / 403 | 明确 toast | 否 |

**红线**：Skill 缺失时不得偷偷回退到 `case_agent`。那会造成「平台看起来能用但结果口径不一致」，正是本次要消除的问题。

---

## 6. 完整性与准确性的保证机制

### 6.1 完整性

Skill 输出必须包含覆盖矩阵，至少覆盖：

- 正常流程
- 参数异常
- 业务异常
- 边界
- 权限
- 状态/并发（按需求适用性）

不能填满的维度必须写入 `gaps` 并说明「不适用 / 信息不足」，不得静默省略。

### 6.2 准确性

- 输入只能来自平台内已登记的需求、接口契约、已有用例；不允许凭空编造字段或错误码。
- 推断内容必须标 `[待确认]` 并进入 `needsInfo`。
- 每条用例必须有 `trace`（需求条目 / 接口路径 / 源文件位置）。
- 断言必须可机器判定，禁止「检查是否正常」。

### 6.3 质量门禁（确定性，不依赖模型）

`scripts/validate_cases.py` 平台化实现检查：

1. Schema 合规
2. 必填字段完整
3. ID 唯一、无重复指纹
4. 断言 ≤5 条且具体
5. trace 非空
6. 自动化等级 ∈ A/B/C/D
7. 覆盖度评分：正常/异常/边界/权限齐全
8. 冗余率 ≤10%

未通过的质量报告随草稿一起保存，评审时可见。

---

## 7. 关键风险与边界情况

| 风险 | 影响 | 缓解 |
|---|---|---|
| 双轨并存（`case_agent` 仍在其它入口被调用） | 结果口径不一致 | 标记 legacy；新增调用点禁止引入；补充回归测试断言路由不再调用它 |
| Skill 资产漂移（本地改了没同步仓库） | clone 后行为不一致 | 以仓库资产为唯一来源；本地 WorkBuddy Skill 只作创作源；哈希校验 |
| 模型输出含 Prompt 注入 | 生成错误用例或泄露信息 | 输入长度限制、只读上下文、输出 Schema 强校验、不执行用例文本 |
| 生成用例污染 store | 错误用例进入评审/执行 | 只写待评审草稿；Schema + 质量门禁；不清空已有用例 |
| 项目间复用导致“串项目” | 用例关联错需求 | Skill 为 platform scope；输入按 pid 强制隔离；requirementId 必填 |
| 大需求生成耗时 | 请求超时 | 异步任务 + taskId 轮询；限制候选数量与输入长度 |
| 历史用例字段缺失 | 新扩展字段可选，兼容旧数据 | 所有扩展字段 optional，前端做空值兜底 |
| Skill 升级导致历史不可复现 | 审计争议 | 记录 version + sha256；历史用例保留当时元信息 |
| 平台未 clone 完整（浅拷贝/稀疏检出） | 缺 Skill 资产 | CI/启动双重校验，报错明确列出缺失路径 |

---

## 8. 迁移与实施步骤

| 阶段 | 动作 | 完成标准 |
|---|---|---|
| 1. 资产入库 | 把 `test-case-designer` 定稿文件复制到 `backend/skills/test-case-designer/` | Git 可追踪，`git ls-files` 含全部文件 |
| 2. 注册机制 | 实现 `SkillRegistry` + manifest/schema 校验 + `/skills/registry` | 启动日志显示 Skill 已加载，哈希稳定 |
| 3. CI 门禁 | 新增 `test_skill_registry.py` | 删掉任一必需文件 CI 即失败 |
| 4. 统一服务 | 实现 `backend/app/testcase_design/`（输入构建、Skill 调用、质量门禁、映射） | preview/generate 产出一致候选 |
| 5. 路由改造 | `testing.py` 去掉 engine 分派，直接调统一服务 | 旧参数被忽略，不再调用 case_agent |
| 6. 前端清理 | 去掉 engine 传参；展示 skillVersion/qualityScore | 需求详情两种按钮行为不变 |
| 7. legacy 标记 | `case_agent.py` 标注仅用于回填/CLI | 全仓无新路由调用它 |
| 8. 回归 | 后端/前端测试 + ecommerce 项目 E2E | 生成→预览→评审→入库链路通过 |

---

## 9. 验收标准

1. 仓库 clone 后无需任何本地 WorkBuddy Skill，平台即可生成测试用例。
2. 删除 `backend/skills/test-case-designer/` 任一必需文件，CI 与启动均失败并给出明确路径。
3. 需求详情只有「生成测试用例 / 补充生成」两个入口，没有引擎选择。
4. preview 与 generate 使用同一 Skill、同一输入、同一质量门禁，结果口径一致。
5. 生成用例带 `skillVersion/skillSha256/sourceLevel/qualityScore/automationLevel`，状态为待评审。
6. Skill 缺失时返回 503，不回退到 `case_agent`；模型不可用时降级规则模式并显式标注。
7. 所有项目共享同一平台 Skill，项目只提供输入数据，不持有 Skill 副本。
8. 历史 `case_agent` 生成的数据仍可查看，但新生成链路不再依赖它。

---

## 10. 一句话总结

**把 `test-case-designer` 从「用户本地 Skill」升级为「平台仓库内的一等公民资产」，由平台统一注册、校验、调用和版本锁定；需求详情只保留一个生成入口，所有项目复用同一套能力，缺件即构建失败，绝不静默降级到另一套引擎。**
