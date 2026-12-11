# Spec Delta

## Purpose

让 API 测试从 HTTP 专属扩展为可插拔的多协议能力：统一协议适配、执行分派与结果 envelope，并先交付 WebSocket 单请求单响应，为 gRPC / Thrift / Dubbo 提供基础。

## ADDED Requirements

### Requirement: 协议适配与执行分派

系统 SHALL 提供统一协议适配器注册表；用例 SHALL 支持 `protocol` 字段（默认 `http`）。单用例、套件与场景执行 SHALL 按协议分派，非 HTTP 协议不得依赖 HTTP 执行器。

#### Scenario: HTTP 用例保持兼容

- **WHEN** 执行没有 `protocol` 字段的存量 HTTP 用例
- **THEN** 按 HTTP 适配器执行，行为与改造前一致

#### Scenario: 套件按协议分派

- **WHEN** 套件同时包含 HTTP 用例与 WebSocket 用例
- **THEN** 分别由 HTTP 与 WebSocket 适配器执行，并汇总到同一套件报告

#### Scenario: 场景步骤预留协议

- **WHEN** 场景步骤声明 `protocol=websocket`
- **THEN** 场景执行器通过协议适配器执行该步骤，HTTP 步骤仍走原执行器

### Requirement: 统一执行结果

协议适配器 SHALL 返回统一 envelope：`protocol/status/statusText/code/metadata/messages/body/request/response/assertionResults/execLog/elapsedMs`。HTTP 现有字段 SHALL 保持可用。

#### Scenario: WebSocket 结果归一

- **WHEN** WebSocket 收到一条消息
- **THEN** 结果包含 `protocol=websocket`、连接状态、消息列表与耗时，并保留兼容字段

### Requirement: WebSocket 单请求单响应

系统 SHALL 支持 WebSocket 调试与执行：连接 `ws/wss` 地址、发送一条 JSON 消息、等待一条响应消息、超时关闭；支持请求头与身份注入；支持现有 JSONPath/包含/响应时间断言。

#### Scenario: 调试面板发送 WebSocket 消息

- **WHEN** 用户在调试面板选择 WebSocket、填写地址与消息 JSON 并发送
- **THEN** 展示收到的消息、连接耗时与断言结果

#### Scenario: 保存并执行 WebSocket 用例

- **WHEN** 用户把 WebSocket 调试请求保存为用例
- **THEN** 用例记录 `protocol=websocket`，单用例执行与套件执行均能真实连接并校验消息

#### Scenario: 连接或等待超时

- **WHEN** WebSocket 无法连接或等待响应超时
- **THEN** 返回无法执行结论与明确原因，不伪造通过
