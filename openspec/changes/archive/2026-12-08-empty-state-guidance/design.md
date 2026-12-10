# Design

## Context

现状：`src/components/ui/primitives.tsx` 已有 `Empty` 组件（纯文案 + 可选 action），`Table` 通过 `empty`/`emptyAction` 透传；各页面空态文案各自硬编码（「暂无数据」「暂无记录」等），无引导、无跳转。见 proposal.md - Why。

## Goals / Non-Goals

**Goals:**
- `Empty` 升级为支持结构化引导（标题/引导文案/主操作/次操作链接），纯文本用法零变化
- 首批 10 个高频页面接入，每页空态给出「这个页面是干什么的 + 第一步去哪做」
- 引导文案与跳转目标集中管理，便于后续批次复用（新手清单、「看示例」会引用同一批入口）

**Non-Goals:**
- 不做新手清单、引导弹窗、「看示例」靶场（后续 change）
- 不改任何有数据时的展示；不改后端；不追求一次性替换全站所有「暂无」文本（如表格内的行级「暂无记录」保持现状）

## Decisions

1. **升级现有 `Empty` 而非新建组件**：`Empty` 已在 Table 与部分页面使用，新增可选 props（`title`/`description`/`actionText`/`onAction` 或 `actionTo`/`link`），不传时渲染与现状一致。备选方案「新建 EmptyGuide 组件」会造成两个空态组件并存，违背演进纪律。
2. **引导内容用页面级配置而非全局注册表**：每个页面在自己的文件里写引导文案与跳转（类型在 `src/api/types.ts` 或组件文件中定义），不建全局 copy registry。理由：文案与页面强耦合，集中注册表增加跳转维护成本；后续如需统一审计可再收敛。
3. **跳转用站内路由 + 必要 query 参数**：如「API 接口管理」空态的「从需求导入」跳到需求管理对应页；不引入新路由。

## Risks / Trade-offs

- [逐页接入漏改或文案风格不一] → tasks.md 列出逐页清单作为验收项；文案遵循统一句式「这里是……，第一步……」
- [Empty props 膨胀影响既有调用方] → 新 props 全部可选；`pnpm exec tsc --noEmit` 保证兼容

## Migration Plan

纯前端增量：先改组件（向后兼容），再逐页接入，任何一步回滚不影响功能。
