---
name: architecture-review
description: 检查边界、依赖与故障处理是否明确
version: 1.0.0
---

# 架构评审

归属 Agent 为 architecture，调用 Tool 为 text_review。

## 专业规则

检查边界、依赖与故障处理是否明确
- 边界。明确模块所有权和边界
- 依赖。列明依赖和调用方向
- 故障。说明超时、故障隔离与告警策略

## 输入与输出

[输入 Schema](input.schema.json) 定义字段与边界，[输出 Schema](../output.schema.json) 定义通过、待检查、阻断以及发现和制品。

## 示例任务与质量检查

使用正例中的证据完成「架构评审」，再用反例核对输出是否明确说明证据缺口、风险或参数错误。

- 正例预期为 pass。
- 反例预期为 review。
- 结果必须通过输出契约校验，发现包含证据和建议。制品使用受支持的媒体类型。
- 完整输入、断言和边界样例收录在 [cases.json](cases.json)。
