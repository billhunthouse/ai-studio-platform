# Tasks

## 1. 阶段声明

- [x] 1.1 `TestLaunchTemplates` 模板增加 `stages` 字段（阶段序列 + 确认门位置），卡片展示阶段链

## 2. 进度推导与渲染

- [x] 2.1 新建 `src/components/business/StageProgress.tsx`：阶段条（已完成 ✓/当前 →/待办/确认门高亮）
- [x] 2.2 阶段推导规则：toolCalls 工具名 → 阶段映射常量（检索类=找依据、编排类=设计、写入类=生成/入库），推导不出返回 null
- [x] 2.3 Chat 页接入：助手消息含任务执行痕迹时渲染阶段条

## 3. 验收

- [x] 3.1 四模板卡均展示阶段链与确认门；执行任务时阶段条随工具调用推进
- [x] 3.2 普通问答不展示阶段条；`pnpm exec tsc --noEmit` 通过
