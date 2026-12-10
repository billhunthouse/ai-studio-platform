# Tasks

## 1. 准备与工具函数

- [x] 1.1 检查 `src/lib/` 下是否已有时间格式化工具（如 `formatDateTime`），没有则新增一个 `MM-DD HH:mm` 格式化函数（解析失败回退原字符串截断）；验证：在浏览器中确认评估时间不再含 `T`、`+08:00` 等 ISO 字符
- [x] 1.2 确认 `src/components/ui` 的 `Icon` 组件支持的图标名集合中是否有 `info`（无则记录采用文本 `?` 圆钮的降级方案）；验证：`pnpm exec tsc --noEmit` 通过，且说明图标在维度区正常渲染

## 2. 结论区组件（ReviewVerdictHeader）

- [x] 2.1 新建 `src/pages/project/requirement/ReviewVerdictHeader.tsx`：综合分块、等级 `Tag`、结论文案、友好格式评估时间；实现 verdict 静态映射（仅"通过"为正面，其余展示「一键补全需求」主按钮，未知值兜底为展示）并在映射处加注释；验证：传入 score=39/verdict=不通过 的 props 时展示红色分数与补全主按钮，verdict=通过 时不展示该按钮
- [x] 2.2 在结论区实现严重度计数 chip（阻断/中危/低危/建议），点击触发 `onOpenIssues(severity)` 回调；「重新评估」降级为幽灵小按钮并保留 loading 与防重复点击；验证：点击"阻断 9"chip 时回调收到 `"blocker"` 参数

## 3. 维度区组件（ReviewDimensionBars）

- [x] 3.1 新建 `src/pages/project/requirement/ReviewDimensionBars.tsx`：维度名 + 得分 + 语义色进度条，低于 60 分的维度在得分旁常显"未达标"小标签（`Tag` 语义色）；移除"竖线为 60 分合格线"脚注；验证：score<60 的维度行直接可见"未达标"标识，无需任何悬停
- [x] 3.2 实现维度说明：维度名旁说明图标（按 1.2 结论用 `Icon info` 或文本 `?` 圆钮），点击在该维度行下方展开/收起 `dim.summary`；验证：点击图标后 summary 文本可见，再次点击收起，触屏可点（非 hover title）

## 4. 问题区组件（ReviewIssuePreview）

- [x] 4.1 新建 `src/pages/project/requirement/ReviewIssuePreview.tsx`：按严重度排序的 Top 2 问题预览（严重度 `Tag` + 标题 + 摘要），以及唯一入口「查看全部 N 项问题 →」按钮；移除"还有 N 项"次级入口；验证：29 项问题时仅展示 2 条预览与一个查看全部按钮，页面无其他跳转同一弹窗的重复入口

## 5. 容器重构（ReviewCard）

- [x] 5.1 重构 `ReviewCard.tsx` 为容器：保留 `useAsync` 数据加载与 `runReview`/`enrich` 动作，组合 2.x/3.x/4.x 三个子组件；管理弹窗打开状态与 `initialSeverity`（弹窗关闭后重置）；全文最小正文字号 ≥11px，清除 9px 极小号文字；验证：`pnpm exec tsc --noEmit` 通过，`ReviewCard.tsx` 及每个新子组件文件均 ≤300 行
- [x] 5.2 重构未评估空状态：居中的「开始评估」主按钮 + 一句简短说明，点击即触发评估；验证：打开从未评估的需求详情页，卡片中央展示主按钮，点击后进入评估 loading 状态

## 6. 问题清单弹窗（ReviewIssuesModal）

- [x] 6.1 为 `ReviewIssuesModal` 新增 `initialSeverity?: string` prop 作为筛选 state 初值；页脚补全按钮文案改为「一键补全需求」与卡片保持一致；验证：以 `initialSeverity="blocker"` 打开时列表仅含阻断项且"阻断"筛选高亮，切换"全部"后展示全部分组
- [x] 6.2 端到端走查：在需求详情页对一条已评估需求完成"看结论 → 点严重度 chip → 弹窗筛选正确 → 一键补全 → toast 提示 → 重新评估"完整链路；验证：链路每步无报错，补全完成后 toast 提示与现有行为一致

## 7. 回归检查

- [x] 7.1 运行 `pnpm exec tsc --noEmit` 确认无类型错误；运行前端构建（`pnpm build`）确认无编译告警阻断；验证：两条命令均成功退出
- [x] 7.2 视觉走查确认符合 AGENTS.md 约束：仅复用现有基础组件、无 emoji 图标、状态色为语义色、文案中文；验证：对照需求详情页截图逐区检查
