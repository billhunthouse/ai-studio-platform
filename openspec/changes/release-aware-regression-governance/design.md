# Design

## Context

现状审计确认：

- `impact.py` 可对任意 Git ref 做 diff，并映射接口和推荐用例；
- `TraceRelease` 只冻结需求与确认关系，没有绑定 Git SHA 或测试资产；
- `TraceRelation.valid_from_release/valid_to_release` 使用字符串，查询只看到起始边界过滤，不能作为完整版本区间模型；
- `TestCase.version` 是展示字段，不是可审计的修订或适用性边界；
- Runtime 已有环境与执行能力，但版本回归没有环境矩阵；
- `regression_plan.py` 使用固定经验系数且绑定历史场景，不能代表通用预测模型。

## Decisions

### D1 三层版本身份

新增发布实体时保存：平台不可变 `releaseId`、用户展示 `version/name`、每个仓库解析后的 `commitSha`，同时记录来源 `tag` 或 `branch`。创建快照时解析并冻结 SHA；后续 branch 移动不改变既有 release。

版本区间使用项目内单调 `releaseSequence` 或 release 图可达关系判断。展示版本号不参与排序。对多仓库系统，release manifest 保存每个仓库的 SHA，差异按 manifest 比较。

### D2 用例修订与适用性分离

用例稳定 ID 表示业务场景，修订记录保存内容快照、自动化资产哈希和来源；适用性记录引用 `validFromReleaseId` 与可空 `validUntilReleaseId`，区间采用 `[from, until)`。失效不会删除用例，历史 release 仍解析到当时修订。

分支仅可作为临时选择过滤器或运行上下文，不能写入永久有效期。紧急补丁分支应先形成 release snapshot 或显式 ad-hoc snapshot 后执行。

### D3 发布快照不可变

发布快照冻结：仓库 manifest、需求/追踪关系摘要、适用用例及修订、自动化脚本哈希、环境要求、执行器/策略版本、知识索引指纹。已发布快照不可原位修改；发现错误时创建新 release 或 superseding snapshot，并保留原因。

### D4 差异按稳定 ID 与内容指纹计算

从 release A 到 B：

- `added`：B 适用、A 不适用；
- `modified`：两边都适用但修订或自动化资产指纹变化；
- `retired`：A 适用、B 不适用；
- `unchanged`：两边适用且指纹相同。

统计必须可展开到用例和变更原因；不能只给总数。

### D5 规则决定范围，AI 墠强解释

结构化规则先根据 Git diff、追踪图、用例适用性和环境能力形成确定性候选。AI 只可：解释风险、基于知识库/缺陷补充候选、标记疑似遗漏；每条 AI 候选必须带引用、模型/提示策略版本和置信度，并默认待人工确认。知识库不可用时标记降级，不影响确定性结果生成。

### D6 回归选择产生不可变计划

用户选择 release、目标环境和自动化范围后生成计划快照，逐条记录入选/排除原因。开始执行前再次验证 release、用例修订、脚本哈希、环境和执行器能力；发生漂移则阻断并要求重新生成计划。执行进入统一任务/Runtime，不在 Web 进程自建内存任务。

### D7 环境矩阵是能力匹配，不是简单复制

环境矩阵由用例要求与环境能力标签匹配，状态为 `ready`、`missing_config`、`incompatible`、`approval_required`。只有 `ready` 或完成审批后的单元格可执行。凭据只引用环境登记，不进入 release snapshot、日志或 AI 上下文。

### D8 耗时预测分层回退

优先使用相同用例修订+环境+执行器的历史耗时；样本不足时逐级回退到同类型/同环境、同类型/全项目、经验默认值。输出 P50、P95、样本数、估算来源、计划并发度和串行瓶颈。执行完成后保存实际耗时与误差，用于后续校准。

## Data Model

建议新增或扩展：

- `ReleaseSnapshot`：项目、序列、展示版本、状态、manifest、知识指纹、创建者；
- `ReleaseRepositoryRef`：仓库、来源 ref、冻结 SHA；
- `TestCaseRevision`：稳定用例 ID、内容/脚本指纹、来源与创建信息；
- `TestCaseApplicability`：用例、起始/结束 release、原因与审核信息；
- `ReleaseTestAsset`：release 到用例修订的不可变映射；
- `RegressionSelectionPlan`：release、环境集合、规则/AI 版本、计划指纹与逐条原因；
- `RegressionDurationStat`：环境、执行器、用例/类型维度的聚合样本。

字段名可在 apply 前按现有命名规范细化，但上述语义不可降级为单个字符串标签。

## Migration

1. 新表增量迁移，不立即改变旧 `TraceRelease` 和 `TestCase.version` 行为；
2. 提供显式“从现有版本创建首个 release snapshot”动作，必须选择仓库并成功解析 SHA；
3. 旧用例默认不自动声称全版本有效，迁移为 `unscoped`，由用户批量确认起始 release；
4. 新页面先读新模型；旧版本治理页保留只读兼容入口，完成数据迁移后再通过后续 change 清理；
5. upgrade/downgrade 与混合数据状态必须有测试。

## Risks

- 历史 release 缺 SHA：不得猜测，标为不可用于可审计回归；
- 多仓库 release 部分缺 ref：阻断发布快照完成，允许保存草稿；
- 用例有效期重叠或倒置：数据库/服务双重校验并拒绝；
- AI 引用源变化：计划冻结索引指纹，变化后要求重新分析；
- 样本少导致估时不准：显示 P50/P95、样本数和回退来源，不输出虚假精度。

## Rollout

分三阶段 apply：

1. 发布身份、用例修订/适用性、资产快照与差异；
2. 版本感知选择、环境矩阵与不可变执行计划；
3. AI/知识库增强、历史耗时预测、端到端验收与文档。

每阶段都需独立迁移测试、后端测试、类型检查与真实场景验证；前一阶段未通过不得进入下一阶段。
