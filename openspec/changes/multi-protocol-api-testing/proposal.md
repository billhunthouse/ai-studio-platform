## Why

当前 API 测试链路从接口资产、用例模型、执行器到调试面板都默认 HTTP：接口身份是 `METHOD /path`，执行结果依赖 HTTP 状态码与响应头。要支持 WebSocket、gRPC、Thrift、Dubbo 等协议，如果继续在 HTTP 执行器里加分支，用例、场景、断言和报告都会被协议差异污染，后续每加一个协议都要改一遍主流程。

本变更先建立协议抽象层，并交付 WebSocket 单请求单响应的端到端能力，作为后续 gRPC / Thrift / Dubbo 的公共基础。

## What Changes

- 新增 `ProtocolAdapter` 协议适配层与注册表；HTTP 迁移到适配器，现有行为不变。
- 用例增加 `protocol` 字段，默认 `http`；接口身份支持 `protocol + target + operation`。
- 统一执行结果 envelope：`status / statusText / code / metadata / messages / body / elapsedMs / raw`。
- 单用例、套件、场景执行统一按协议分派，不再直接耦合 `case_runner`。
- 新增 WebSocket 单请求单响应适配器：连接、发送一条消息、接收一条消息、超时、关闭。
- 调试面板新增协议选择；WebSocket 模式支持 URL、请求头、消息 JSON、断言与响应展示。
- 保存 WebSocket 用例并可在套件中执行；场景步骤预留 `protocol` 字段。
- gRPC、Thrift、Dubbo 不在本变更实现，按后续变更逐协议接入。

## Impact

- 后端：新增 `app/protocols/`；单用例/套件/场景执行改为协议分派。
- 前端：调试面板协议选择、WebSocket 请求/响应展示；用例类型增加 `protocol`。
- 兼容：现有 HTTP 用例、场景、套件不迁移；`protocol` 缺省为 `http`。
- 依赖：WebSocket 客户端使用后端已安装的 `websockets`。
