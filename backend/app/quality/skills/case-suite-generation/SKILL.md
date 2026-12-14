---
name: case-suite-generation
version: 2.0.0
description: 将测试范围分析、等价类划分、边界值分析、判定表分析与正反向用例生成合并执行，输出覆盖缺口、规则检查、测试输入和可追溯用例。
---

# 正反向用例设计

按场景选填测试范围、等价类、整数闭区间、布尔判定表、验收标准或异常约束。每个方法独立记录证据；填写业务来源、前置条件、操作和预期后生成用例。范围分析仅核对声明的覆盖差集，不能证明已执行。边界上下限颠倒会阻断；等价类或判定表有矛盾时先修正规则，再使用该方法生成用例。

## 方法与契约

- [测试用例生成](../test-case-generation/SKILL.md)
- [负向用例生成](../negative-test-generation/SKILL.md)
- [测试范围分析](../test-scope-analysis/SKILL.md)
- [等价类划分](../equivalence-partitioning/SKILL.md)
- [边界值分析](../boundary-value-analysis/SKILL.md)
- [判定表分析](../decision-table-analysis/SKILL.md)

[输入 Schema](input.schema.json) · [输出 Schema](../output.schema.json) · [正反例及测试任务](cases.json)
