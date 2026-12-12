---
name: security-design-review
description: 审视授权、审计及敏感数据的防护设计
version: 1.0.0
---

# 安全设计评审

归属 Agent 为 security-performance，调用 Tool 为 text_review。

## 专业规则

审视授权、审计及敏感数据的防护设计
- 授权。明确资源归属与权限判定
- 审计。记录审计事件和留存方式
- 数据保护。标记敏感数据流和保护要求

## 输入与输出

[输入 Schema](input.schema.json) 定义字段与边界，[输出 Schema](../output.schema.json) 定义通过、待检查、阻断以及发现和制品。

## 示例任务与质量检查

使用正例中的证据完成「安全设计评审」，再用反例核对输出是否明确说明证据缺口、风险或参数错误。

- 正例预期为 pass。
- 反例预期为 review。
- 结果必须通过输出契约校验，发现包含证据和建议。制品使用受支持的媒体类型。
- 完整输入、断言和边界样例收录在 [cases.json](cases.json)。
