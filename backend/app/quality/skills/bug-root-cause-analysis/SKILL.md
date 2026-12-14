---
name: bug-root-cause-analysis
description: 对比同一观测点的基线和故障，保留根因未确认状态，给出下一条证据。
version: 1.0.0
---

# 缺陷根因分析

归属 Agent 为 execution，调用 Tool 为 bug-root-cause-analysis。

## 专业规则

对比同一观测点的基线和故障，保留根因未确认状态，给出下一条证据。


## 输入与输出

[输入 Schema](input.schema.json) 定义字段与边界，[输出 Schema](../output.schema.json) 定义通过、待检查、阻断以及发现和制品。

## 示例任务与质量检查

使用正例中的证据完成「缺陷根因分析」，再用反例核对输出是否明确说明证据缺口、风险或参数错误。

- 正例预期为 review。
- 反例预期为 block。
- 结果必须通过输出契约校验，发现包含证据和建议。制品使用受支持的媒体类型。
- 完整输入、断言和边界样例收录在 [cases.json](cases.json)。
