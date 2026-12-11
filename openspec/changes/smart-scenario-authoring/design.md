## Context

- 接口资产已统一到 `trace_apis`（方法、路径、摘要、请求/响应契约），场景存储为 `apiScenarios`。
- 已有能力：来源生成、`auto_link_variables` 变量关联、`schema_lookup` 契约造数、`debug_steps` 单步调试、`响应包含` 断言。
- 约束：AGENTS.md 要求复用 `src/components/ui`，页面文件 ≤300 行，类型集中在 `src/api/types.ts`。

## Goals / Non-Goals

**Goals**
- 选资源或一句目标即可生成可运行场景草稿，人工只需确认。
- 用手点选模板代替手写 JSONPath。
- 常见失败可以一键修复并重跑。
- 清理步骤可自动添加，且失败时仍执行。

**Non-Goals**
- 不做大模型自由生成接口（P1 的对话式编辑才引入，且限定在已索引接口内）。
- 不自动修改断言判定以「让用例通过」。
- 不做跨资源复杂业务链（P0 聚焦单资源 CRUD 链）。

## Decisions

### 1. 资源链识别（规则）

按路径前缀分组：去掉路径参数段后取最后一级资源段作为分组键，例如 `/admin/warehouses/{id}` → `/admin/warehouses`。

- `POST /prefix`：创建
- `GET /prefix`：列表
- `GET /prefix/{id}`：详情
- `PUT|PATCH /prefix/{id}`：更新
- `DELETE /prefix/{id}`：删除/清理

生成顺序：创建 → 更新 → 详情 → 列表 → 清理（可选）。缺少创建时退化为列表/详情。按方法去重，保留摘要作为步骤名。

### 2. 目标匹配

对目标文本与接口 `summary + path + service` 做字符级匹配评分：中文按 2-gram、英文按词切分。取最高分资源；无命中时返回候选资源列表让用户选择。该方案不依赖模型，结果可解释。

### 3. 参数与变量

- 请求体默认留空：执行时由 `schema_lookup` 按契约构造，保证每次运行生成唯一测试数据。
- 创建步骤提取 `<resource>Id`：`$.data.id|$.id|$.data`。
- 断言引用步骤入参：执行器已登记 `stepN.requestBody.*`，因此列表/详情断言可用 `${step1.requestBody.name}`。
- 清理步骤使用 `${<resource>Id}` 作为路径参数，`continueOnFailure=true`，并标记 `teardown=true`。

### 4. 自动断言

- 创建：状态码 200、`$.code=0`、`$.data` 非空。
- 更新：状态码 200、`$.code=0`。
- 详情：状态码 200、`$.code=0`，若前面有更新步骤，增加 `JSONPath $.data.name` 期望 `${stepN.requestBody.name}`。
- 列表：状态码 200、`$.code=0`；若前面有创建步骤，增加 `响应包含 $.data[*].id` 期望 `${<resource>Id}` 与 `响应包含 $.data[*].name` 期望 `${step1.requestBody.name}`（模板字段不存在时省略）。

### 5. 断言模板（前端）

步骤弹窗提供模板按钮，根据前序步骤上下文生成断言：

- 基础成功：状态码 + 业务码
- 列表包含新建数据：使用最早的提取变量与创建步骤的 name
- 字段已更新：使用最近一次写步骤的 `requestBody.name`，表达式 `$.data.name`
- 响应非空：`响应字段存在 $.data 非空`

后端继续使用现有断言类型，无新增执行逻辑。

### 6. 一键修复（规则）

输入当前步骤、全部步骤、变量与调试结果，按优先级返回修复动作：

1. `missing_variable`：变量在前序步骤已有提取器 → 直接改为 `${var}`；若缺少创建步骤，则从接口资产找到同资源 POST 并插入到当前步骤前。
2. `empty_body`：POST/PUT/PATCH 请求体为空且契约有必填字段 → 调用契约造数写入步骤（仅修复用户显式配置的空体）。
3. `hardcoded_id`：路径含具体数字且前序存在同资源创建提取 → 改为 `${var}`。
4. `missing_teardown`：存在创建步骤但无删除步骤，且资产有 DELETE → 追加清理步骤。

返回 `steps/variables/actions`，前端应用后标记未保存并可直接重跑。修复动作不包含「放宽/删除断言」。

### 7. teardown 执行语义

- 正常步骤失败导致停止时，后续普通步骤跳过，但 `teardown` 步骤仍执行。
- 清理失败计入失败数并写入执行明细，但不改变「停止原因」的说明。

## Risks / Trade-offs

- 列表分页可能导致「列表包含新建数据」断言失败：P0 生成时优先使用详情接口验证；列表断言作为补充，并在预览中提示分页风险。
- 契约缺失时无法造数：预览给出警告，保留手工补充入口。
- 自动修复可能改变步骤参数：全部动作先展示说明，用户确认后应用；断言修复只给建议。
