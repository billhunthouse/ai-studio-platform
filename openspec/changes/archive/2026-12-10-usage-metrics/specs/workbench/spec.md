# Spec Delta

## MODIFIED Requirements

### Requirement: Token 消耗趋势

工作台 SHALL 展示「Token 与算力消耗趋势」图表卡片，含「近 7 天 / 近 30 天」切换、本周累计消耗量与环比变化，以及按周一到周日分布的柱状图。数据 SHALL 来自真实 LLM 用量记录；无任何调用记录时 SHALL 展示空态说明（如「暂无调用记录」），SHALL NOT 展示示例基线数值。

#### Scenario: 切换统计周期

- **WHEN** 用户将趋势卡右上角下拉从「近 7 天」切换为「近 30 天」
- **THEN** 图表按所选周期展示（当前选项仅展示 7 天柱状数据）

#### Scenario: 无调用记录

- **WHEN** 时间范围内没有任何 LLM 调用
- **THEN** 趋势区域展示「暂无调用记录」，不显示虚构曲线
