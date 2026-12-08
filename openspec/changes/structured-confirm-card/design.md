# Design

## Context

消息协议：`ChatMessage = { id, role, content, citations?, toolCalls?, usage? }`，发送走 `POST /ai/conversations/{id}/messages`（返回助手消息）。任务悬浮窗 TaskDock 由全局任务 store 驱动（真实任务记录）。见 proposal.md - Why。

## Goals / Non-Goals

**Goals:**
- 确认卡是**消息协议的一等类型**，不是文本hack：结构随消息持久化，刷新后可恢复
- 提交结果回传为普通用户消息，后端 agent 无需理解新协议即可继续对话
- 转后台复用任务悬浮窗，不引入新的全局通知体系

**Non-Goals:**
- 不做确认卡的服务端状态机（提交态以消息为准）；不做连环确认编排；不做确认卡模板的后台管理

## Decisions

1. **协议扩展方式**：`ChatMessage` 增加可选 `confirm?: ConfirmCard` 字段（`{ id, title, description, items: {key,label}[], nextOptions: string[], freeTextPlaceholder?, status: "pending"|"submitted"|"skipped", parked?: boolean }`）。备选「在 content 里嵌 JSON 标记」被否：破坏消息纯文本语义，历史消息渲染要兼容解析。
2. **提交回传**：前端把结构化结果格式化为文本摘要作为用户消息发送（既有的消息接口不变），同时本地把卡标记为已提交。后端如需结构化数据，后续可在消息体加 metadata 字段——本期不做。
3. **转后台的实现**：前端创建一条任务记录（类型「待人工确认」，关联会话 id 与卡片 id），TaskDock 现有轮询自然展示；点击条目跳 `/project/:pid/ai/chat?conversation=<id>&card=<cardId>`，Chat 页滚动定位。任务完成态在卡片提交/跳过后更新。
4. **首个生产者**：对话中「生成用例」类工具调用完成后，后端在助手消息上附 confirm 载荷（用例草稿清单）。后端改动点收敛在消息组装处。

## Risks / Trade-offs

- [后端组装确认卡需要 agent 流程配合，首个生产者范围易膨胀] → 本 change 只接「生成用例完成」一个触发点，其余触发点后续 change 补
- [转后台条目与会话状态不一致（会话已删）] → 点击条目时会话不存在则提示「会话已删除」并允许移除条目
- [消息体积增长] → confirm 载荷仅含结构化字段，体积远小于 content

## Open Questions

- 后端在哪个环节组装用例确认卡（生成工具返回处 vs 消息组装处）——apply 时读 `backend/app/routers/ai.py` 消息发送链路后确定，以改动最小为准。
