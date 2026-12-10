# 测试用例生成 Skill 集成到需求管理模块 · 实现方案

> 版本：v1.0 ｜ 日期：2026-12-09
> 目标：把 `test-case-designer` Skill 的生成能力接入需求详情的「关联测试用例」卡片，复用现有页面交互、去重预览与人工评审流程。
> 结论先行：**页面与流程已存在，集成工作集中在后端生成引擎适配与少量前端状态展示扩展。**

---

## 1. 现状盘点（代码核实）

### 1.1 已有页面与交互

| 位置 | 文件 | 现状 |
|---|---|---|
| 需求列表 | `src/pages/project/RequirementList.tsx` | 已有需求列表、筛选、状态展示 |
| 需求详情路由 | `src/router.tsx:137-138` | `requirements/:rid` → `RequirementDetail` |
| 关联用例卡片 | `src/pages/project/requirement/RelatedCasesCard.tsx` | **已实现**关联用例列表、无/有用例两种文案、生成/补充生成按钮、去重预览弹层、确认生成 |
| 详情集成点 | `src/pages/project/RequirementDetail.tsx:77` | `<RelatedCasesCard requirementId={req.id} cases={relatedCases} onGenerated={reloadCases} />` |

即用户截图中的「关联测试用例 + 补充生成」不是待开发 UI，而是当前代码已实现的功能。

### 1.2 已有 API

| 前端 API | 后端路由 | 作用 |
|---|---|---|
| `testcasesApi.list(requirementId, section)` | `GET /testcases` | 按需求/章节查关联用例 |
| `testcasesApi.agentPreview(requirementId)` | `POST /testcases/agent/preview` | dry-run 去重预览，不落库 |
| `testcasesApi.agentGenerate({requirementId, includeTitles})` | `POST /testcases/agent/generate` | 生成用例草稿（状态=待评审） |
| `testcasesApi.reviewQueue()` / `submitReview()` / `transition()` | `/testcases/reviews*` | 人工评审后入库 |

### 1.3 现有生成链路

```
RelatedCasesCard 点击按钮
  → POST /testcases/agent/preview
      → agents.case_agent.generate_for_requirement(dry_run=True)
      → classify_duplicates()
      → 返回 candidate/new/exactSkipped/suspects
  → 用户勾选疑似重复 → POST /testcases/agent/generate
      → task_service.record(...)
      → _agent_generate_impl() → subprocess: python -m agents.case_agent --project ... --only ...
      → CLI 生成并写入 store("testCases")，status=待评审
  → 前端 onGenerated() → reloadCases() → toast
```

关键文件：
- `backend/app/routers/testing.py:1317-1390`（preview / generate / `_agent_generate_impl`）
- `backend/app/schemas.py:84`（`AgentCaseGenerateRequest`）
- `backend/agents/case_agent.py`（`SeniorTestEngineerAgent`、生成与去重逻辑）
- `src/api/testcases.ts:13-69`（预览与生成请求/响应类型）

---

## 2. 集成目标与边界

### 2.1 目标

1. 在需求详情中，把生成引擎从单一 `case_agent` 扩展为可插拔：`agent`（现有）/ `skill`（本次新增）。
2. 复用现有按钮、去重预览、人工评审、任务记录，**不另起一套页面**。
3. 生成结果带 Skill 元信息：来源等级、质量自检分数、自动化等级、待确认问题。
4. 保持向后兼容：不传 `engine` 时仍走现有 agent 引擎。

### 2.2 非目标

- 不把生成结果直接标记为“已通过/已入库”；所有结果仍为草稿，必须评审。
- 不在本次改动中实现批量生成、工作流编排或用例自动执行。
- 不修改需求列表页的结构，仅在详情页复用现有卡片。

---

## 3. 总体架构

```mermaid
flowchart TD
    A[需求详情 RequirementDetail] --> B[RelatedCasesCard]
    B -->|无用例| C[生成测试用例]
    B -->|有用例| D[补充生成]
    C --> E[POST /testcases/agent/preview]
    D --> E
    E --> F[GenerationEngine.preview]
    F -->|engine=agent| G[case_agent dry-run]
    F -->|engine=skill| H[TestCaseDesignerSkill.preview]
    H --> I[构建输入: PRD + 接口契约 + 已有用例]
    I --> J[Skill 规则/模型生成 + validate]
    J --> K[去重分类 new/exact/suspects]
    K --> L[弹层展示预览]
    L --> M[POST /testcases/agent/generate]
    M --> N[GenerationEngine.generate]
    N -->|engine=skill| O[Skill 生成 → 映射 TestCase 草稿]
    O --> P[store: testCases, status=待评审]
    P --> Q[reloadCases + toast]
    Q --> R[用例评审 → 入库]
```

### 3.1 推荐落地方式

`test-case-designer` 是 WorkBuddy 本地 Skill（SKILL.md + references + scripts），**不建议后端直接调用 WorkBuddy 桌面端/CLI**——不稳定、不可部署、无服务化契约。

推荐做法：

- 在后端新增 `backend/app/runtime/testcase_skill.py`，把 Skill 的确定性规则与校验脚本移植为 Python 模块；
- 把 SKILL.md / references 作为生成 Prompt 资产放入 `backend/app/runtime/skill_assets/testcase-designer/`；
- 复用平台现有 `model_gateway` 做模型调用（可选），无模型时退化为规则模板生成并明确标注；
- 保留原 `case_agent` 引擎作为对照与回退。

---

## 4. 页面交互设计

### 4.1 需求列表页

- 不新增按钮。需求列表继续展示需求名称、版本、状态、负责人、操作。
- 若后续要显示“用例数/覆盖率”，使用已有 `CoverageSummaryCard` 数据源，不在列表页额外生成。

### 4.2 需求详情页 — 关联测试用例卡片

状态与行为：

| 状态 | 展示 | 按钮 |
|---|---|---|
| `cases.length === 0` | 琥珀色提示「暂无用例。可点击下方按钮生成用例草稿，评审确认后入库。」 | **生成测试用例** |
| `cases.length > 0` | 列表展示 id / 标题 / 类型，点击跳转用例详情 | **补充生成** |
| 预览中 | Modal 文案「正在基于 PRD、接口契约与已有用例做去重预览…」 | 确认生成禁用 |
| 预览成功且全为重复 | 显示候选/新增/标题重复/疑似重复统计 | 确认生成禁用，提示无可新增 |
| 预览成功有疑似重复 | 勾选项，默认不生成 | 确认生成可用 |
| 生成中 | 按钮 loading，Modal 不可关闭（或允许关闭但任务中心可查） | 显示进度 |
| 生成成功 | 关闭 Modal，`onGenerated()` 刷新列表，toast 显示新增条数 | 回到正常态 |
| 生成失败 | Modal 保留，toast 显示错误；不刷新或刷新后仍显示旧数据 | 可重试 |

### 4.3 预览弹层新增展示（可选 P1）

若采用 Skill 引擎，在现有四项统计下方增加一行轻量信息：

```
来源等级 L0 ｜ 质量自检 96/100 ｜ A 12 / B 5 / C 3 ｜ 待确认 2 项
```

点击「待确认 2 项」展开列表。该信息同样写入用例扩展字段，供评审时查看。

### 4.4 前端职责

- 调用 preview/generate 时传 `engine: "skill"`（默认可由后端配置决定，前端可不暴露选择器）。
- 维护 `running` / `previewLoading` / `includeTitles` / `preview` 状态（现有代码已有）。
- 生成成功后调用 `onGenerated()`（现有 `reloadCases`）刷新关联用例。
- 失败时用 `toast()` 展示后端返回的具体的错误，不再吞异常。
- 若生成改为异步任务，新增轮询 `taskId` 状态并在任务完成后刷新。

---

## 5. 后端职责与接口设计

### 5.1 请求模型扩展（`backend/app/schemas.py`）

```python
class AgentCaseGenerateRequest(BaseModel):
    requirementId: str | None = None
    dryRun: bool = False
    overwrite: bool = False
    includeTitles: list[str] = Field(default_factory=list)
    # 新增
    engine: Literal["agent", "skill"] = "agent"   # 默认保持兼容
    skillId: str = "test-case-designer"
    includeAutomationAssessment: bool = True
```

### 5.2 生成引擎抽象

```python
# backend/app/runtime/testcase_generation.py
class GenerationEngine(Protocol):
    def preview(self, requirement: dict, existing: list[dict], opts) -> SkillPreview: ...
    def generate(self, requirement: dict, existing: list[dict], opts) -> list[dict]: ...
```

实现两个引擎：

- `CaseAgentEngine`：包装现有 `agents.case_agent`
- `TestCaseDesignerSkillEngine`：包装新 Skill 适配层

路由层根据 `body.engine` 选择；未知 engine 返回 400。

### 5.3 Skill 适配层输入

```python
skill_input = {
    "feature": requirement["title"],
    "requirement": {
        "id": requirement["id"],
        "title": requirement["title"],
        "description": requirement["description"],
        "businessRules": requirement.get("businessRules", []),
        "acceptance": requirement.get("acceptance", []),
        "nonFunctional": requirement.get("nfr", []),
        "exceptions": requirement.get("exceptions", []),
    },
    "apis": [{"method": a["method"], "path": a["path"], "summary": a["summary"],
              "requestSchema": ..., "responseSchema": ..., "errorCodes": ...}],
    "existingCases": [{"id": c["id"], "title": c["title"]} for c in existing],
    "projectId": pid,
}
```

来源：复用 `prd_agent.load_requirements()` 与 `case_agent` 中的接口契约采集逻辑，避免重复实现。

### 5.4 Skill 输出 → TestCase 映射

| Skill 字段 | TestCase 字段 | 转换规则 |
|---|---|---|
| `scenario` | `title` | 原样；用于去重主键 |
| `type` | `type` | `normal→正向`、`abnormal→异常`、`boundary→边界`、`permission→权限`、`security→安全`、`state→状态`、`concurrency→并发`、`regression→回归` |
| `priority` | `priority` | P0/P1/P2 原样 |
| `precondition` | `precondition` | 原样 |
| `data` | `testData` | JSON 序列化为字符串 |
| `steps` | `steps` | 数组原样 |
| `assertions` | `expected` | 用「；」拼接 |
| `trace` | `verify` / `source` | `verify` 写追溯串，`source` 写 `test-case-designer` |
| `automation` | 扩展 `automationLevel` | A/B/C/D |
| `needs` | 扩展 `needsInfo` | 需补信息列表 |
| `id` | 不直接采用 | 由 `store` 分配平台用例 ID |
| — | `requirementId` | 当前需求 ID |
| — | `status` | **待评审** |
| — | `version` | `v1` |
| — | `skillVersion` | Skill 版本，如 `1.0.0` |
| — | `sourceLevel` | L0/L1/L2 |
| — | `qualityScore` | 自检分数 |
| — | `designMethod` | `test-case-designer Skill` |

### 5.5 去重策略（沿用现有）

`POST /testcases/agent/preview` 的返回结构不变，新增扩展字段：

```typescript
interface AgentCasePreview {
  requirementId: string;
  candidateCount: number;
  newCount: number;
  exactSkipped: string[];
  suspects: Array<{ title: string; existingTitle: string; score: number }>;
  suspectCount: number;
  bySection: Record<string, number>;
  // 新增
  engine: "agent" | "skill";
  skillVersion?: string;
  sourceLevel?: "L0" | "L1" | "L2";
  qualityScore?: number;
  automationSummary?: { A: number; B: number; C: number; D: number };
  pendingQuestions?: string[];
}
```

去重规则保持：标题完全一致自动跳过；疑似重复默认跳过，`includeTitles` 人工勾选后放行。

### 5.6 生成响应扩展

```typescript
{
  message: string;
  output: string;
  totalCases: number;
  preview?: object;
  // 新增
  taskId?: string;
  draftIds?: string[];
  qualityReport?: { score: number; errors: number; warnings: number };
  skillRunId?: string;
}
```

### 5.7 落库与任务记录

- 继续用 `task_service.record(pid, "AI 生成用例 · test-case-designer", "生成", user.name, ...)`。
- 用例写入 `store("testCases", pid)`，`status="待评审"`。
- 不自动入库、不自动通过评审。
- 每次生成记录 `skillRunId`、`skillVersion`、输入需求版本，便于回溯。

---

## 6. 状态与异常处理

| 场景 | 处理 | 用户可见 |
|---|---|---|
| 需求不存在 | preview/generate 返回 404 | toast「需求不存在」 |
| 无项目编辑权限 | `project_editor_scope` 返回 403 | toast「无权限生成用例」 |
| 输入不足（L2） | 返回 400 + `pendingQuestions` | Modal 展示问题清单，要求补材料，不生成 |
| Skill 运行超时 | 500/504，保留 taskId | toast「生成超时，可在任务中心查看」 |
| Skill 输出解析失败 | 500 + 原始输出摘要 | toast「生成结果格式异常」，不落库 |
| 质量自检未通过 | 仍生成草稿但标记 `qualityScore<90` | Modal 提示「自检未通过，请人工复核」 |
| 全部标题重复 | preview 返回 `newCount=0` | 确认按钮禁用，提示无可新增 |
| 部分失败 | 已成功的草稿保留，失败项列在 `message` | toast 显示成功/失败条数 |
| 并发重复点击生成 | 前端 `running` 禁用 + 后端幂等键 `requirementId + skillVersion + 输入指纹` | 只生成一次 |
| 生成中需求被删除 | 生成任务失败并记录原因 | 任务状态=failed |
| 模型不可用 | 降级为规则模板生成，标注 `sourceLevel=L1` | toast 提示降级 |

---

## 7. 集成前提（需要确认）

| # | 前提 | 为什么必须确认 | 建议 |
|---|---|---|---|
| 1 | “现有 skills” 具体指哪个 | 平台质量 Skill `test-case-generation` 与 WorkBuddy Skill `test-case-designer` 是两套 | 本方案按后者；若指前者，适配层改为调用质量引擎即可 |
| 2 | Skill 运行形态 | WorkBuddy Skill 不能被后端稳定调用 | 移植规则到后端模块，Prompt 资产化；不依赖桌面端 |
| 3 | 是否允许扩展 TestCase 字段 | 需要存 `automationLevel / needsInfo / qualityScore / skillVersion` | 确认 store 支持任意字段（现有为 dict 存储，应该可行） |
| 4 | 生成同步还是异步 | Skill 生成可能 >30s | 建议异步任务 + taskId，前端轮询；先保留同步兼容 |
| 5 | 去重阈值 | 疑似重复相似度阈值未在接口暴露 | 沿用现有 `classify_duplicates` 阈值，不新增配置 |
| 6 | 是否调用外部模型 | 影响成本、隐私、稳定性 | 优先用 `model_gateway`，无配置则规则降级并标注 |
| 7 | PRD/接口材料是否完整 | 决定 L0/L1/L2 | ecommerce 项目当前已有 PRD 与接口资产，需实测 |
| 8 | 结果是否可自动入库 | 影响质量门禁 | 必须人工评审后入库，不自动发布 |
| 9 | Skill 版本管理 | 生成结果需可复现 | `skillVersion` 写入用例与任务记录 |

---

## 8. 分阶段实施

### P0（最小可用）

1. 新增 `engine` 字段，默认 `agent`，不影响现有行为。
2. 新增 `TestCaseDesignerSkillEngine`：读需求 + 接口 + 已有用例 → 生成 Skill JSON → 映射 TestCase 草稿。
3. preview 与 generate 路由按 engine 分派；去重、评审、入库流程不变。
4. 前端只需在请求中带 `engine: "skill"`，其余 UI 不改。

验收：需求详情点「生成测试用例」→ 预览 → 确认 → 关联用例列表出现草稿，状态待评审。

### P1（体验增强）

1. 前端 Modal 展示质量分数、自动化等级分布、待确认问题。
2. 用例详情展示 Skill 元信息与追溯链。
3. 任务中心显示 Skill 运行日志与 `skillRunId`。

### P2（扩展）

1. 需求列表页支持批量生成无用例需求。
2. Skill 版本选择器与 A/B 对照。
3. 用户评审反馈回流到 Skill 规则（漏项沉淀）。

---

## 9. 测试要点

| 层级 | 用例 |
|---|---|
| 单元 | Skill 输出 → TestCase 映射；类型映射；qualityScore 计算；去重分类 |
| 集成 | preview 不落库；generate 落库为待评审；engine=agent 回归；权限 403；需求 404 |
| 前端 | 无用例/有用例两种按钮；预览勾选；生成中禁用；成功刷新；失败 toast |
| E2E | ecommerce 项目 → 需求详情 → 生成 → 评审入库 → 覆盖率更新 |
| 负向 | L2 输入、超时、解析失败、全重复、并发点击 |

---

## 10. 验收标准

1. 需求详情中，无用例显示「生成测试用例」，有用例显示「补充生成」，点击后进入去重预览。
2. 选择 Skill 引擎后生成的用例进入待评审，带 `requirementId`、`source=test-case-designer`、`skillVersion`、`qualityScore`、`automationLevel`。
3. 标题完全重复的用例不会重复生成；疑似重复需人工勾选。
4. 生成结果刷新到「关联测试用例」卡片，点击可跳转用例详情。
5. 不传 `engine` 时，原 `case_agent` 流程完全不受影响。
6. 异常场景均有明确提示，不出现“静默成功”或“假通过”。

---

## 11. 关键提醒

- 截图中的 UI 已经实现，本方案不是“从零做按钮”，而是**把新引擎接到已有按钮后面**。
- 生成 ≠ 验证：Skill 产出的是测试设计草稿，是否通过仍需真实执行与人工评审。
- 不要直接调用 WorkBuddy Skill 文件/桌面端作为生产服务；应移植为平台内的 Python 模块 + Prompt 资产。
