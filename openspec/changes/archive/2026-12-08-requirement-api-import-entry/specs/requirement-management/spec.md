# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: AI 设计生成产物只读展示`
  TO: `### Requirement: AI 设计生成产物展示与联动入口`

## MODIFIED Requirements

### Requirement: AI 设计生成产物展示与联动入口

需求详情页 SHALL 在存在产物时展示 AI 设计生成结果：有原型数据时展示「原型图」区块（标注页面数量，结构化渲染原型页面），区块 SHALL 提供「作为用例输入」按钮；有接口设计内容时展示「接口设计（OpenAPI）」区块，以只读编辑器展示 OpenAPI YAML 并标注「只读 · 自动生成」，区块 SHALL 提供「导入到 API 测试」按钮；无对应产物时对应区块不展示。

#### Scenario: 查看接口设计

- **WHEN** 需求存在接口设计内容
- **THEN** 页面展示「接口设计（OpenAPI）」卡片，YAML 内容只读、不可编辑，无任何编辑或保存按钮

#### Scenario: 无原型数据时

- **WHEN** 需求没有原型数据
- **THEN** 页面不渲染「原型图」区块

#### Scenario: 导入到 API 测试

- **WHEN** 用户在需求详情「接口设计」区块点击「导入到 API 测试」
- **THEN** 跳转 API 接口管理页并携带该需求的接口设计导入参数，接口管理页完成幂等导入（同方法同路径跳过）并展示导入结果提示

#### Scenario: 原型作为用例输入

- **WHEN** 用户在需求详情「原型图」区块点击「作为用例输入」
- **THEN** 跳转 AI 生成用例页，自动预选该需求为关联需求并预选输入来源
