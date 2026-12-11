# Tasks

## 1. 协议抽象层

- [ ] 1.1 新增 `app/protocols`：`ProtocolAdapter` 接口、懒加载注册表、`run_case` 统一入口；验证：注册表可返回 http/websocket
- [ ] 1.2 HTTP 适配器包装 `case_runner.run_case`，补齐统一 envelope；验证：存量 HTTP 用例行为不变
- [ ] 1.3 单用例、套件、场景执行改为协议分派（HTTP 保持原路径）；验证：单测覆盖 http 与 websocket 分支

## 2. WebSocket 单请求单响应

- [ ] 2.1 实现 WebSocket 适配器：连接、请求头/身份注入、发送一条消息、接收一条消息、超时与关闭；验证：单测覆盖成功、连接失败、超时
- [ ] 2.2 调试接口支持 `protocol=websocket`；统一返回消息体与断言结果；验证：真实 ws 服务发送/接收
- [ ] 2.3 保存 WebSocket 用例：`protocol` 落库，单用例执行与套件执行可用；验证：保存后运行通过

## 3. 前端

- [ ] 3.1 类型与接口：`TestCase.protocol`、`ScenarioStep.protocol`、调试发送协议参数；验证：`pnpm exec tsc --noEmit`
- [ ] 3.2 调试面板协议选择与 WebSocket 模式：URL、请求头、消息 JSON、断言、响应展示；验证：发送后展示消息
- [ ] 3.3 保存 WebSocket 用例并展示协议标签；验证：用例页可见「WS」标签

## 4. 集成检查

- [ ] 4.1 后端协议与 WebSocket 测试通过；验证：pytest 无失败
- [ ] 4.2 `pnpm exec tsc --noEmit`、`pnpm build` 通过；验证：退出码 0
- [ ] 4.3 真实链路：启动本地 ws 服务 → 调试发送 → 保存用例 → 单用例执行 → 套件执行；验证：执行记录可见

## 5. 后续（不在本变更实现）

- [ ] 5.1 gRPC unary + streaming
- [ ] 5.2 Thrift IDL 适配
- [ ] 5.3 Dubbo sidecar 泛化调用
