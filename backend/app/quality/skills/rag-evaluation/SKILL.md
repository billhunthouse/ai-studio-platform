---
name: rag-evaluation
description: 按人工标注来源计算 Recall@K 和 Precision@K；同一相关片段只计一次命中。
version: 1.0.0
---

# RAG 评测

归属 Agent 为 evaluation，调用 Tool 为 rag-evaluation。

## 专业规则

按人工标注来源计算 Recall@K 和 Precision@K；同一相关片段只计一次命中。


## 输入与输出

[输入 Schema](input.schema.json) 定义字段与边界，[输出 Schema](../output.schema.json) 定义通过、待检查、阻断以及发现和制品。

## 示例任务与质量检查

使用正例中的证据完成「RAG 评测」，再用反例核对输出是否明确说明证据缺口、风险或参数错误。

- 正例预期为 pass。
- 反例预期为 review。
- 结果必须通过输出契约校验，发现包含证据和建议。制品使用受支持的媒体类型。
- 完整输入、断言和边界样例收录在 [cases.json](cases.json)。
