# Tasks

## 1. 后端：登录态存储与匹配

- [x] 1.1 新增 `backend/app/webui_auth.py`：`webuiAuthStates` 集合、上传校验（JSON 结构 + cookies/origins + 1MB 上限）、摘要生成、按 origin 匹配「最新有效」、标记过期/有效、重命名、删除；验证：单测覆盖四类校验与匹配优先级
- [x] 1.2 新增 `backend/app/routers/webui_auth.py` 并注册：`GET /webui/auth-states`（仅摘要）、`POST`（上传）、`PATCH /{id}`（重命名/标记状态）、`DELETE /{id}`；验证：`/docs` 可见，权限用 `project_editor_scope`
- [x] 1.3 后端测试 `backend/tests/test_webui_auth.py`：非法 JSON、缺字段、超限、同站点两条取最新、过期标记后不再注入；验证：`pytest backend/tests/test_webui_auth.py` 全绿

## 2. 后端：执行注入与过期识别

- [x] 2.1 `BrowserPool.acquire` 增加 `storage_state: str | None` 参数并透传 `new_context(storage_state=...)`；验证：不传时行为与现状一致（既有 UI 测试不受影响）
- [x] 2.2 `run_compiled` 在 `project_id` 存在时按用例 `baseUrl` 的 origin 匹配登录态，写 0600 临时文件注入，`finally` 删除；结果中回写 `authState: {id, site}`；验证：单测用假池断言 acquire 收到 storage_state
- [x] 2.3 首个导航后做过期识别（URL 登录路径或可见密码框），命中则标记 expired 并在结果 `authState.expired=true`；验证：单测覆盖命中与不命中

## 3. 前端：登录态管理页

- [x] 3.1 `src/api/webui.ts` 增加登录态接口与类型（列表/上传/重命名/标记/删除）；验证：`tsc --noEmit` 通过
- [x] 3.2 新增 `src/pages/project/webui/AuthStates.tsx`（≤300 行）：列表（站点/Cookie 数/保存时间/状态）+ 上传弹窗（选择文件后读取文本）+ 重命名 + 标记有效/过期 + 删除确认；验证：各操作有明确提示
- [x] 3.3 在 `src/config/menu.ts` 的 `webui` 页签与 `src/router.tsx` 注册 `webui/auth-states`；验证：侧栏可见、面包屑正确

## 4. 回归检查

- [x] 4.1 `pnpm exec tsc --noEmit` 与 `pnpm build` 通过；后端全量 `pytest` 通过
- [x] 4.2 规范走查：复用既有基础组件、无 emoji、文案中文、单文件 ≤300 行
- [ ] 4.3 端到端：上传一份 storage_state → 列表显示摘要 → 执行该站点 UI 用例时结果标注「已使用登录态」→ 手动标记过期后再次执行不再注入
