# Design

## Context

质量评估模块现状集中在两个文件：`ReviewCard.tsx`（需求详情页右侧栏卡片，约 230 行）与 `ReviewIssuesModal.tsx`（问题清单宽屏弹窗，约 220 行）。数据源为 `requirementsApi.reviewDetail()` 返回的 `RequirementReview`，类型与后端接口不变。约束来自 AGENTS.md：只能复用现有基础组件（`Card`、`Btn`、`Tag`、`Modal`、`Select`、`Empty`），单文件不超过 300 行，状态色用语义色，文案中文，不使用 emoji。

## Goals / Non-Goals

**Goals:**
- 卡片信息分层清晰，用户 3 秒内看懂"多少分、过没过、下一步点哪里"
- 主动作唯一且位置固定；严重度 chip 点击行为与视觉暗示一致
- `ReviewCard.tsx` 拆分后每个文件 ≤300 行，符合项目编码规则

**Non-Goals:**
- 不改评估算法、维度定义、严重度枚举与后端接口
- 不改项目级 `ReviewOverviewModal`（需求列表页的概览弹窗）
- 不引入图表库、Tooltip 组件等新依赖
- 不改补全（enrich）流程本身的逻辑，只改其入口位置与状态反馈

## Decisions

### 1. 拆分为四个小组件，而非继续堆在 ReviewCard 单文件

`ReviewCard` 重构后拆为同目录下的子组件：
- `ReviewCard.tsx`：容器，负责数据加载、评估/补全动作、弹窗状态，组合以下三块
- `ReviewVerdictHeader.tsx`：结论区（综合分、等级、结论、评估时间、严重度计数 chip、下一步主按钮）
- `ReviewDimensionBars.tsx`：维度区（维度名 + 得分 + 进度条 + 未达标标注 + 说明图标）
- `ReviewIssuePreview.tsx`：问题区（Top 2 预览 + 单一"查看全部"入口）

理由：现状单文件已 230 行，叠加"主行动线"逻辑后必然突破 300 行硬约束；拆开后每块职责单一、可独立阅读。备选方案"保持单文件精简"会迫使压缩分区逻辑，可读性反而下降。

### 2. 判定结论 → 主动作的映射在前端静态定义

`verdict` 为后端返回的中文字符串（"通过" / "有条件通过" / "不通过"）。映射规则：仅"通过"视为正面状态；其余（含"有条件通过"、"不通过"及未知值）均展示「一键补全需求」主按钮。理由：宁可多给补全入口也不漏给；后端 verdict 取值集合稳定（`VERDICT_ORDER` 已在 `ReviewOverviewModal` 中出现），前端映射成本低。备选方案"后端返回 action 字段"需要改接口，超出本次范围。

### 3. 弹窗初始筛选通过新增可选 prop 传入

`ReviewIssuesModal` 新增 `initialSeverity?: string`，打开时作为 `severity` state 初值；弹窗关闭后父组件重置为 `undefined`，保证下次从不同 chip 进入时筛选正确。筛选在弹窗内仍可自由切换，初始值只影响打开瞬间。备选方案"URL query 传筛选"对弹窗而言过重。

### 4. 评估时间用轻量格式化函数，不引入日期库

在 `src/lib/` 下复用或新增 `formatDateTime`（`MM-DD HH:mm`），优先检查 `src/lib/` 是否已有可复用的时间格式化工具。ISO 字符串直接 `new Date()` 解析后格式化；解析失败回退为原字符串截断，不阻塞渲染。备选方案 dayjs/date-fns 违反"不引入新依赖"约束。

### 5. 维度说明用可点图标 + 行内展开简注

维度名旁放一个小号说明图标（复用 `Icon` 的 `info`，若不存在则用文本 `?` 圆钮），点击在该维度行下方展开 `dim.summary` 文本，再点收起。低于 60 分的维度在得分旁常显"未达标"小标签（`Tag` amber/red 语义色）。理由：不依赖 hover title（触屏不可达），也不新增 Tooltip 组件；备选"常显全部 summary"会让维度区变成大段文字，违背简洁目标。

### 6. 补全动作的状态反馈

卡片主按钮与弹窗次按钮触发同一 `enrich()`：执行中按钮 loading；完成后沿用现有 toast 提示，并保留现有的 `window.confirm` 确认（该操作会修改需求文档，属破坏性动作，需要确认门槛）。重新评估按钮在评估进行中 loading 并禁用重复点击。

## Risks / Trade-offs

- [拆分后 props 传递层级变深] → 子组件均为纯展示，props 扁平（review 派生数据 + 回调），不引入 context
- [verdict 中文串匹配脆弱，后端改文案会失效] → 未知值兜底为"展示补全按钮"，偏差方向安全；同时在映射处加注释标明取值来源
- [维度说明图标依赖 `Icon` 有 `info` 图标] → 实现时先确认 `Icon` 支持的 name 集合，缺失时用样式化文本按钮替代，不加新 SVG
- [卡片主按钮与弹窗按钮并存可能造成两个入口困惑] → 弹窗按钮保留是考虑用户读完问题后顺势操作的自然路径，文案改为与卡片一致的「一键补全需求」保持认知统一
