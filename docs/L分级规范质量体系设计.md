# L1/L2/L3 分级规范质量体系设计文档

> 对应任务组 3，对齐自动驾驶 L1/L2/L3 语义与 360 L3 流程体系落地思路。
> 核心目标：把需求、开发、测试、验收全环节的标准规范封装为**规范类 Skill**，让平台按约定规范自动处理链路。

---

## 一、L 分级判定标准

| 等级 | 语义 | AI 角色 | 人的角色 | 准入条件 | 人工介入触发条件 |
| --- | --- | --- | --- | --- | --- |
| **L1 辅助级** | 规范作为**静态校验规则库** | 只做检查、提示、告警 | 流程流转、决策、验收全部由人完成，人工兜底 | 无门槛，默认可用 | 全部节点 |
| **L2 增强辅助** | AI 自动执行大部分校验、内容补全、格式标准化、初步评审 | 执行者 + 初步评审 | 关键节点、风险项**必须人工复核确认**后流程才推进 | ① 流程已配置规范类 Skill<br>② 关键复核人已在团队管理中指定 | ① 存在 major 及以上规则命中<br>② 节点被标记为"强制复核"<br>③ AI 置信度低于阈值 |
| **L3 条件自主** | 系统基于规范类 Skill **自主闭环**：需求解析→拆分→任务分发→执行→结果判定→验收结论输出 | 全流程主导 | 仅异常时接管 | ① 引用的规范类 Skill 全部为 stable 版且扫描通过<br>② 流程模板已通过 L2 模式试运行 ≥N 次（默认 5）且人工复核通过率 ≥95%<br>③ 流程风险等级评估为中低<br>④ 已配置异常通知人 | ① 规范校验出现 blocker 级命中<br>② 执行节点失败/超时<br>③ 依赖的 Skill/MCP 被下架或出现新高危漏洞<br>④ 输入超出规则覆盖范围（无规则可判） |

分级本质：**L1 = 人跑流程，AI 提示；L2 = AI 跑流程，人卡关键节点；L3 = AI 闭环跑流程，人只接异常。**

---

## 二、规范类 Skill 标准化描述框架

### 2.1 规范录入/导入 → 机器可识别规则 的转换链路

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

### 2.2 RuleDefinition 模型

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

---

## 三、流程编排能力

### 3.1 流水线类型（预置四类模板）

| 流水线 | 典型节点序列 |
| --- | --- |
| 需求评审流 | 需求规范性校验(规范Skill) → AI 初审 → [L2:人工复核] → 评审结论 |
| 开发自检流 | 编码规范校验 → 安全扫描 → 接口契约校验 → [L2:人工确认] → 准入测试 |
| 测试执行流 | 用例规范校验 → 用例生成/补全 → 自动化执行 → 结果判定(断言Skill) → 报告 |
| 上线验收流 | 验收标准校验(规范Skill) → 回归套件执行 → 覆盖率断言 → 验收结论输出 |

### 3.2 编排模型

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
}

interface FlowNode {
  nodeId: string;
  kind: 'spec_skill' | 'skill' | 'mcp' | 'human_review' | 'condition' | 'notification';
  refId?: string;                // 引用的 Skill/MCP ID（市场内引用，见联动文档）
  refVersion?: string;           // pin 版本
  config: Record<string, unknown>;
  forceHumanReview?: boolean;    // L2/L3 下强制人工复核点
  onBlocker: 'pause' | 'fail' | 'degrade';  // blocker 命中时的策略
}
```

### 3.3 L3 自主闭环执行语义

```
需求输入 → 需求解析(LLM) → 任务拆分 → 分发到执行节点(Skill/MCP)
  → 每节点产出经规范类Skill判定 → 全部通过 → 验收结论输出(报告)
  → 任一阻断条件命中 → 流程暂停 + 转人工(通知 + 任务悬浮窗) 
  → 人工处理后可「继续自主」或「降为L2逐步确认」
```

---

## 四、分级切换机制

1. **同流程可配置 L1/L2/L3**：`FlowTemplate.lLevel` 一键切换；切到 L3 前系统自动校验第 1 节的准入条件，不满足则列出缺失项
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
  startedAt: string; endedAt?: string;
}
```

---

## 五、体系看板

### 5.1 指标定义

| 指标 | 口径 | 用途 |
| --- | --- | --- |
| L 级别使用占比 | 统计周期内各等级 flow_run 数占比 | 观察自主化推进程度 |
| 自动通过率 | L3 运行中无人工介入即通过的比例 | L3 准入阈值调优依据 |
| 人工介入率 | 含 ≥1 次干预的运行占比（按等级分组） | 识别规范/流程薄弱点 |
| 规范命中违规 TOP | 按 ruleId 聚合命中次数与严重度分布 | 反哺规则库迭代 |
| 干预原因分布 | 按干预 reason 聚合 | 区分"规范太严"vs"产物质量差" |
| 平均干预处理时长 | interventions.durationSec 均值 | 评估人机协作效率 |

### 5.2 迭代闭环

```
看板发现某规则命中率高但人工都放行 → 规则过严 → 调低 severity 或下线
看板发现某类产物反复被人工打回 → 规则缺失 → 新增规则/规范 Skill
L2 流程人工复核通过率稳定 ≥95% → 提示可升级 L3
```

### 5.3 前端页面映射

- 项目层新增「流程规范」模块（或并入 AI 助手/工作流）：
  - 流程模板列表（L 等级 `Tag` 展示）→ 编排画布（节点引用市场 Skill/MCP）→ 运行详情（规则命中明细 + 干预时间线）
  - 「体系看板」页：`Stat` 指标卡 + `Bars` 分布图（L 占比、介入率、违规 TOP）
- 规范库页：规范类 Skill 的规则列表管理（启用/禁用、severity 调整、AI 解析导入入口）

### 5.4 数据表草案

```sql
flow_template(id, name, pipeline_type, l_level, nodes jsonb, edges jsonb,
              l3_eligibility jsonb, owner_team_id, created_at, updated_at)
flow_run(id, template_id, l_level, status, spec_snapshot jsonb,
         rule_hits jsonb, interventions jsonb, conclusion,
         started_at, ended_at)
flow_level_change(id, template_id, from_level, to_level,
                  operator_id, reason, created_at)
```
