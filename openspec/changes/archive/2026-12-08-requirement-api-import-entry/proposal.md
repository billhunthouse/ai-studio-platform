# Proposal

## Why

AGENTS.md §5 规定的跨模块联动第 1、2 条目前是断的：需求详情的接口设计是只读展示，没有「导入到 API 测试」入口（api-testing spec 中如实标注"入口未接通"）；原型图「作为用例输入」跳转是半成品。联动链路是平台资产流转的主干，批次 1 将其补齐。

## What Changes

- 需求详情「接口设计（OpenAPI）」区块新增「导入到 API 测试」按钮：跳转 API 接口管理并携带导入参数，接口管理页完成幂等导入并展示结果提示条。
- 需求详情「原型图」区块新增「作为用例输入」按钮：跳转 AI 生成用例页并自动预选该需求与输入来源（test-cases spec 已有自动预选要求，本 change 补齐入口）。
- 导入结果提示条文案与 api-testing spec 中既有描述保持一致。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `requirement-management`: 需求详情的接口设计/原型图区块从「只读展示」改为「只读展示 + 联动入口」。
- `api-testing`: 「从接口设计导入（入口未接通）」场景更新为已接通状态。

## Impact

- 代码：需求详情页（两个区块加入口按钮）、接口管理页（确认携带参数的导入流程已就绪，缺则补）。test-cases 生成页自动预选已实现，仅验证。
- 无后端改动（导入接口已存在）；无视觉体系变化（按钮复用 Btn）。
