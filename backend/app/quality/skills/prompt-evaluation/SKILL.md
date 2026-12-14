---
name: prompt-evaluation
description: 以参考答案包含项为判据，对已采集输出进行规范化子串匹配。
version: 1.0.0
---

# 提示词评测

归属 Agent 为 evaluation，调用 Tool 为 prompt-evaluation。

## 专业规则

以参考答案包含项为判据，对已采集输出进行规范化子串匹配。


## 输入与输出

[输入 Schema](input.schema.json) 定义字段与边界，[输出 Schema](../output.schema.json) 定义通过、待检查、阻断以及发现和制品。

## 示例任务与质量检查

使用正例中的证据完成「提示词评测」，再用反例核对输出是否明确说明证据缺口、风险或参数错误。

- 正例预期为 pass。
- 反例预期为 review。
- 结果必须通过输出契约校验，发现包含证据和建议。制品使用受支持的媒体类型。
- 完整输入、断言和边界样例收录在 [cases.json](cases.json)。
