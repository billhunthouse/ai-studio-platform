# Tasks: 删除学习中心相关入口

> 阶段：**applied / verified**，待归档。用户于 2026-12-14 明确批准：一并删除 + 旧路由重定向到知识库列表。

## 1. 前置确认与保护

- [x] 1.1 用户已明确批准删除范围（一并删除）与旧路由处理方式（重定向到知识库列表）；分支 `ls_optimize`，HEAD `4e70f91`
- [x] 1.2 已记录 `src/config/menu.ts`、`src/router.tsx` 中在途的代码覆盖率未提交改动，删除只针对学习中心相关行，未使用 checkout/reset

## 2. 移除入口

- [x] 2.1 `src/config/menu.ts` knowledge tabs 删除「学习中心」页签，保留其余四个页签与在途改动
- [x] 2.2 `src/pages/project/KnowledgeList.tsx` 删除「LLM-wiki 学习中心」横幅与跳转；`navigate` 在其他按钮仍使用故保留
- [x] 2.3 `src/router.tsx` 删除 `LearningCenter` lazy 定义；`knowledge/learning` 路由改为 `<Navigate to="../knowledge" replace />` 重定向到知识库列表

## 3. 删除承载文件

- [x] 3.1 删除 `src/pages/project/LearningCenter.tsx`
- [x] 3.2 删除 `src/content/llm-wiki-course.json`
- [x] 3.3 删除 `scripts/sync_llm_wiki_course.py` 与 `scripts/upload_llm_wiki_course.py`

## 4. 验证

- [x] 4.1 全仓搜索：源码仅剩批准的兜底重定向路由 `knowledge/learning`，无 `LearningCenter`/`llm-wiki-course`/「学习中心」文案残留
- [x] 4.2 `tsc --noEmit` 通过，零类型错误、无悬空导入
- [x] 4.3 `npm test -- --run`：5 个测试文件、45 项通过
- [x] 4.4 `npm run build` 成功（4.06s，仅既有 chunk 体积提示）
- [x] 4.5 已打开 `http://localhost:8443/project/ecommerce/knowledge`，Vite 编译产物无学习中心内容；后端 200、前端 200

## 5. 归档

- [x] 5.1 规格增量合入 `openspec/specs/knowledge-base/spec.md`，change 移入 `openspec/changes/archive/`
- [x] 5.2 工作日志追加本次删除范围与验证结论
