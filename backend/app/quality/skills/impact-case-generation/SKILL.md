---
name: impact-case-generation
description: 从影响范围生成功能、流程和 API 用例，复用范围、等价类、边界值、判定表和正反向方法。
version: 1.1.0
---
# 影响范围用例生成

把 `/trace/impact/analyze` 识别的变更域映射为测试来源，再输入功能、跨步骤流程、API 契约和可选的多方法分析。所有结果均为 `pending` 评审、`not_run` 执行状态。

## 输入

- `changes`：功能影响，含 `id`、`precondition`、`action`、`expected`。
- `flows`：流程影响，含 `id`、`precondition`、有序 `steps`、`expected`。
- `apis`：接口影响，含 `id`、`precondition`、`method`、`path`、`expectedStatus`、`expected`。
- `analysis`：可选，结构复用 `case-suite-generation`，可提供 `criteria`、`constraints`、`partitions`、`interval`、`decision`、`scope`。

## 生成

- 有 `analysis` 时，把影响来源映射为 criteria/constraints，并调用平台已有的多方法组合生成，产出功能、流程、API 和分析用例。
- 没有 `analysis` 时，退回为一一映射，并明确提示“分析方法不足”，不允许冒充完整用例集。
- 每条用例保留 `source`、`method`、`kind`、`expected`、`execution`，供覆盖矩阵和页面核对。

## 输出

- `影响范围用例.json`：待评审用例，区分功能/流程/API/分析。
- `覆盖矩阵.json`：来源覆盖情况、所用方法和数量分布。

生成和评审不等于真实执行。
