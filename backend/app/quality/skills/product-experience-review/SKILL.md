---
name: product-experience-review
description: 依据页面设计说明检查页面状态、交互路径与组件一致性，输出缺口与修改建议。
version: 1.0.0
---

# 页面与交互评审

依据页面设计说明检查页面状态、交互路径与组件一致性，输出缺口与修改建议。

## 专业规则和工具

- [页面结构评审](../page-structure-review/SKILL.md)
- [交互流程评审](../interaction-flow-review/SKILL.md)
- [界面一致性检查](../ui-consistency-check/SKILL.md)

输入遵循 [输入契约](input.schema.json)，制品遵循 [输出契约](../output.schema.json)。逐项执行适用规则，保留检查来源。存在发现时需要复核。

## 示例任务与测试

使用 [cases.json](cases.json) 中的完整输入和缺失条件样例核对结果。规则通过后仍需按业务场景复核。
