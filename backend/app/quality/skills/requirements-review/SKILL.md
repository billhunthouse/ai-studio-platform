---
name: requirements-review
description: 一次提交需求文本，逐项检查完整性、歧义、业务规则和验收判据，输出带来源的评审清单。
version: 1.0.0
---

# 需求与验收评审

一次提交需求文本，逐项检查完整性、歧义、业务规则和验收判据，输出带来源的评审清单。

## 专业规则和工具

- [需求完整性](../requirement-completeness/SKILL.md)
- [需求歧义](../requirement-ambiguity/SKILL.md)
- [业务规则分析](../business-rule-analysis/SKILL.md)
- [验收标准检查](../acceptance-criteria-check/SKILL.md)

输入遵循 [输入契约](input.schema.json)，制品遵循 [输出契约](../output.schema.json)。逐项执行适用规则，保留检查来源。存在发现时需要复核。

## 示例任务与测试

使用 [cases.json](cases.json) 中的完整输入和缺失条件样例核对结果。规则通过后仍需按业务场景复核。
