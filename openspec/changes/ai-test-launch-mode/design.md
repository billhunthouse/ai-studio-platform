# Design

## Context

对话页 `src/pages/project/Chat.tsx`（249 行）已有快捷指令胶囊与空态引导（批次 1）。消息发送走既有 `POST /ai/conversations/{id}/messages`。见 proposal.md - Why。

## Goals / Non-Goals

**Goals:**
- 「发起测试」是一个模式开关，不是新页面——用户随时可以退回普通对话
- 模板文案显式声明确认门（哪一步会停下来等人），对齐「AI 能力必须显式声明流程与确认门」的长期约束
- 产出沉淀引导是通用渲染规则：按回复中的产物类型给跳转出口

**Non-Goals:**
- 不改后端 agent 编排；模板是前端预置文案，不引入服务端模板管理
- 不做角色化专家（Web/App/接口/代码四专家是 P2 独立 change）
- 结构化确认卡的渲染协议在 `structured-confirm-card` change 中定义，本 change 只标注确认门

## Decisions

1. **模式入口复用快捷指令区位**：在输入区上方与快捷指令并列放「发起测试」开关，展开模板卡组。备选「独立页面」会破坏对话上下文的连续性，且与现有 Chat 页路由冲突。
2. **模板产物映射表前端维护**：模板 → 产物类型 → 跳转目标 的映射写在前端常量；助手回复的产物出口按回复内容中的工具调用记录（toolCalls）判定产物类型，不依赖后端新增字段。若 toolCalls 不足以判定，降级为按关键词匹配并在 design 记录该局限。
3. **组件拆分**：模板卡组拆为 `src/components/business/TestLaunchTemplates.tsx`，避免 Chat.tsx 超 300 行红线。

## Risks / Trade-offs

- [产物类型判定不准（误展示或漏展示出口）] → 宁可漏不可错：只在工具调用记录明确涉及生成类工具时展示；误判场景在验收任务中覆盖
- [模板文案与后端能力脱节] → 模板描述只承诺现有能力（用例生成/接口管理/自动化/报告均有真实模块）

## Open Questions

- 无（确认卡协议见 structured-confirm-card）
