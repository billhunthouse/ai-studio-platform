# Proposal

## Why

TestHub 的 MCP 人工审批队列（preview → confirm 两段式 + pending/approved/rejected/consumed 状态机）是企业级 Agent 治理的关键设计：AI 能调写工具，但写之前必须人点头。本平台只有缺陷草稿一处有两阶段确认，其余写操作（AI 助手工具调用、MCP 试调用）缺统一审批闸。

## What Changes

- 通用审批队列：新增 `approvals` 集合与状态机（待审批 → 已通过/已驳回 → 已消费），记录操作类型、目标、参数摘要、发起者（AI/用户）、项目。
- AI 助手写工具接入：scope=write 的工具调用先入审批队列并返回「已提交审批，等待确认」，不直接执行；审批通过后由用户点击「执行」触发真实调用（消费审批）。
- 「任务与报告」新增「待审批」页签：列出待审批项（操作、目标、参数摘要、发起者、时间），支持通过/驳回（驳回需填理由）。
- 不做：审批流多级会签、审批超时自动驳回。

## Capabilities

### Modified Capabilities

- `ai-assistant`: 写操作工具调用改为审批前置。
- `tasks-reports`: 待审批队列页签与消费流程。

## Impact

- 后端：`approvals` 服务与路由；`agent_tools` 写工具在 ReAct 循环前拦截入队。
- 前端：任务与报告新页签；AI 助手回复中展示「已提交审批」提示。
