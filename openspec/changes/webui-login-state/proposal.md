# Proposal

## Why

UI 自动化每次执行都要重新走登录：脚本里塞登录步骤既拖慢执行、又把账号密码散落在用例里；登录一改，全量脚本都要跟着改。Playwright 的 `storage_state`（cookies + localStorage）能把这个成本降到零——但平台目前没有任何登录态能力，`new_context` 每次都是干净会话。

## What Changes

- **登录态管理**：新增「登录态」页签，登记被测站点的 Playwright storage_state（上传 JSON），列表展示站点、保存时间、Cookie 数与状态；支持删除与重命名。
- **自动注入**：UI 执行时按目标站点自动匹配最近一次保存且未过期的登录态，注入浏览器上下文；匹配不到就按原样执行，不报错。
- **过期检测**：注入后首个导航若落到登录页（URL 含 login，或页面出现密码输入框），SHALL 把该登录态标记为「已过期」并在执行结果中说明，提示重新采集。
- **安全边界**：登录态内容只在执行时内部读取，列表接口只返回摘要；按项目隔离；不保存账号密码明文（storage_state 本身只含会话凭据）。

## Capabilities

### New Capabilities

- `webui-login-state`: 登录态——storage_state 的登记与摘要展示、按站点自动注入执行上下文、过期识别与标记

### Modified Capabilities

（无 — 注入与过期识别都归入新能力，避免与 `webui-automation` 的既有需求重复描述）

## Impact

- 后端：新增 `backend/app/webui_auth.py`（存储、校验、按站点匹配、过期标记）与路由；`app/ui_executor.py` 的 `BrowserPool.acquire` 与 `run_compiled` 增加 `storage_state` 参数并回写执行说明
- 前端：WebUI 自动化菜单新增「登录态」页签与页面；`src/api/webui.ts` 增加对应接口
- 不涉及：演示用录制器（当前是模拟实现，真录制另行规划）、App 自动化

## Non-Goals（本次不做）

- 不做账号密码代填或自动走登录流程（只复用已有会话）
- 不做跨项目共享登录态
- 不改录制器（真录制需接入 Playwright codegen，另开 change）
- 不做登录态内容的加密密钥轮换（沿用平台现有的静态存储保护）
