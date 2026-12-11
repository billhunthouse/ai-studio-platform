# Design

## Context

- 现有 API 测试已有单接口用例、套件、执行记录，以及 `POST /api-scenarios/from-cases` 生成的最小场景草稿（仅把用例转成步骤，无编辑/运行）。
- 功能用例存储在 `testCases`，步骤为自然语言；`case_origin.derive_request_from_steps` 已能从步骤识别接口、查询串与 JSON 请求体。
- 接口身份统一为 `METHOD path`，执行引擎 `case_runner.run_case` 支持请求参数、断言、DB/中间件校验。

## Goals / Non-Goals

**Goals:**
- 场景可创建、编辑、排序、保存、运行。
- 功能用例与接口用例都能成为场景来源，来源可追溯。
- 无法映射的功能用例步骤显式告警，不静默丢弃。

**Non-Goals（设计层）:**
- 不做需求驱动生成（P1）与混合来源同步（P2）。
- 不做自由画布；步骤列表 + 原生拖拽排序。
- 不引入第三方拖拽/流程图库。

## Decisions

### D1 场景与来源分离
`ApiScenario.sourceRefs[]` 记录来源类型、引用 ID、标签与版本；来源只是证据，不决定场景归属。一个场景可来自多个功能用例或接口用例。

### D2 功能用例映射规则
1. `relatedApi` 存在 → 直接使用。
2. 步骤文本匹配 `(GET|POST|PUT|DELETE|PATCH)\s+(/\S+)` → 使用该接口。
3. 都取不到 → 生成一个 `unmapped: true` 的步骤，保留原步骤文本，返回 `warnings`，不阻止场景生成。
4. 请求参数使用 `derive_request_from_steps` 从步骤提取；页面不展示自然语言。

### D3 接口用例编排
按勾选顺序生成步骤；每条用例的 `relatedApi`、`requestQuery`、`requestHeaders`、`requestBody`、`assertions`、`extractions` 带入步骤。连续重复接口去重。

### D4 指纹去重
`sha1(有序 endpointKey 列表 + 变量名集合)`。同一来源重复生成时返回已存在场景，不重复创建。

### D5 场景执行
- 顺序执行；每步将 `${变量}` 替换到 query/body/assertions。
- `extractions` 用 JSONPath 从响应提取，写回变量表供后续步骤使用。
- 断言失败默认停止后续步骤，剩余步骤标记「跳过」；步骤可配置 `continueOnFailure`。
- 复用 `case_runner.run_case`，产出 `executionType=场景` 的执行记录，details 保留每步请求/响应/断言。

### D6 页面结构
- 菜单新增「场景用例」页签（`api/scenarios`）。
- 左侧场景列表 + 搜索；右上「新建场景」下拉：从功能用例、从接口用例、手动新建。
- 右侧：场景名称/描述、来源徽标、变量表、步骤列表（拖拽手柄）、步骤编辑弹窗、运行按钮。
- 步骤编辑弹窗：请求参数、变量提取、断言；不展示自然语言步骤。
- 运行结果：按步骤展示结论、HTTP、耗时、断言与响应；失败步骤可展开请求/响应。

### D7 持久化
新增 `apiScenarios` store 集合，结构：
```json
{
  "id": "SC-...",
  "projectId": "...",
  "name": "...",
  "description": "",
  "status": "草稿",
  "sourceType": "functional_case | api_case | manual",
  "sourceRefs": [{ "type": "functional_case", "refId": "TC-1", "label": "...", "version": "..." }],
  "variables": [{ "name": "token", "value": "", "expression": "$.data.accessToken" }],
  "steps": [{ "id", "order", "name", "endpoint", "requestQuery", "requestHeaders", "requestBody", "extractions", "assertions", "continueOnFailure", "unmapped", "sourceStep" }],
  "fingerprint": "...",
  "createdAt": "...",
  "updatedAt": "..."
}
```

## Risks / Trade-offs

- **[功能用例步骤无法映射]** → 生成未映射步骤并返回 warnings，用户手工选择接口；不猜测接口。
- **[变量提取依赖响应路径]** → 提取失败时该步骤标记失败，后续引用 `${var}` 的步骤跳过并说明。
- **[场景执行耗时长]** → 走任务悬浮窗后台执行；页面轮询任务或刷新执行记录。
- **[列表排序依赖用户]** → 拖拽排序 + 上移/下移按钮兜底，避免触屏/键盘不可用。

## Migration Plan

- 新增集合与页面，不改既有用例/套件数据；既有 `/api-scenarios/from-cases` 返回结构保持兼容。
- 回滚：移除菜单页签与路由，保留 `apiScenarios` 数据不影响其他模块。

## Open Questions

（无 — 功能用例未映射步骤保留并告警、需求/UI 步骤仅生成 API 步骤，已按推荐方案确认。）
