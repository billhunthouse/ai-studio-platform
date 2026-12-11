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

### Requirement: gRPC streaming 调用

系统 SHALL 支持 gRPC server streaming、client streaming 与 bidi streaming：client/bidi SHALL 支持发送多条 JSON 消息，server/bidi SHALL 汇总收到的消息列表；系统 SHALL 提供 `消息数量` 断言，并允许通过 `$.messages[n].field` 对消息列表使用 JSONPath。

#### Scenario: server streaming

- **WHEN** 调用返回流的 gRPC 方法并只发送一条请求
- **THEN** 结果包含按顺序收集的全部响应消息，`消息数量` 与 `$.messages[n]` 断言可判定

#### Scenario: client streaming

- **WHEN** 方法接受请求流，用户配置多条请求消息
- **THEN** 系统逐条发送并返回单条响应，JSONPath 断言作用于该响应

#### Scenario: bidi streaming

- **WHEN** 方法为双向流，用户配置多条请求消息
- **THEN** 系统发送全部请求并收集全部响应，消息列表保留顺序

### Requirement: Thrift IDL 调用

系统 SHALL 支持上传 `.thrift` IDL、填写目标 `host:port` 与 `Service.Method` 执行 Thrift 调用；SHALL 支持 struct/list/map/enum 参数转换、`framed`/`buffered` 传输与 `binary`/`compact` 序列化；SHALL 提供 `Thrift状态` 断言与异常详情。

#### Scenario: 单参数结构体调用

- **WHEN** 用户上传 IDL、填写单个结构体参数的 JSON 并发送
- **THEN** 系统动态加载 IDL、构造参数并返回响应 JSON 与 `Thrift状态=OK`

#### Scenario: 多参数按名称提供

- **WHEN** 方法包含多个参数
- **THEN** 用户按参数名提供 JSON，系统逐参数按 IDL 类型转换后调用

#### Scenario: Thrift 异常

- **WHEN** 服务端抛出 Thrift 异常或连接失败
- **THEN** 返回 `ERROR` 状态与异常详情，`Thrift状态` 断言按期望判定，不伪造通过

### Requirement: Dubbo sidecar 泛化调用

系统 SHALL 通过 Java sidecar 执行 Dubbo 泛化调用：平台向 sidecar `POST /invoke` 发送 interface/method/parameterTypes/args/registry/group/version/timeout，sidecar SHALL 使用 `GenericService.$invoke` 调用目标服务。系统 SHALL 提供 `Dubbo状态` 断言与 sidecar token。

#### Scenario: 调试 Dubbo 接口

- **WHEN** 用户选择 Dubbo、填写 sidecar 地址、接口、方法、参数类型与参数数组
- **THEN** 平台调用 sidecar 并展示返回数据、耗时与断言结果

#### Scenario: sidecar 返回业务异常

- **WHEN** sidecar 返回非 0 code 或 HTTP 错误
- **THEN** 平台标记 ERROR 并展示错误信息，`Dubbo状态=ERROR` 断言可判定

#### Scenario: 保存 Dubbo 用例

- **WHEN** 用户保存 Dubbo 调试请求为用例
- **THEN** 用例记录 protocol/target/interface/method/parameterTypes 等配置，单用例与套件可执行

#### Scenario: 直连 Dubbo 服务

- **WHEN** registry 字段传入 `dubbo://host:port`
- **THEN** sidecar 跳过注册中心直接连接目标服务完成泛化调用，用于本地/联调验证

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

### Requirement: gRPC unary 调用

系统 SHALL 支持 gRPC unary：目标 `host:port`、方法 `package.Service/Method`；契约来源 SHALL 支持上传 `.proto` 编译或 server reflection；SHALL 支持 metadata、deadline、`gRPC状态` 断言与成功/失败状态映射。

#### Scenario: 通过 proto 调用

- **WHEN** 用户上传 proto、填写目标与方法、消息 JSON 并发送
- **THEN** 系统动态构造请求消息并返回响应 JSON、gRPC 状态与断言结果

#### Scenario: 通过 reflection 调用

- **WHEN** 目标服务开启 server reflection 且用户未上传 proto
- **THEN** 系统通过反射获取服务描述并完成调用

#### Scenario: gRPC 错误状态

- **WHEN** 服务返回非 OK 状态或不可达
- **THEN** 结果包含 gRPC 状态码与详情，`gRPC状态` 断言按期望判定，不伪造通过返回
