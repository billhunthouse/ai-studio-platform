# Tasks

## 1. 协议抽象层

- [x] 1.1 新增 `app/protocols`：`ProtocolAdapter` 接口、懒加载注册表、`run_case` 统一入口；验证：注册表可返回 http/websocket
- [x] 1.2 HTTP 适配器包装 `case_runner.run_case`，补齐统一 envelope；验证：存量 HTTP 用例行为不变
- [x] 1.3 单用例、套件、场景执行改为协议分派（HTTP 保持原路径）；验证：单测覆盖 http 与 websocket 分支

## 2. WebSocket 单请求单响应

- [x] 2.1 实现 WebSocket 适配器：连接、请求头/身份注入、发送一条消息、接收一条消息、超时与关闭；验证：单测覆盖成功、连接失败、超时
- [x] 2.2 调试接口支持 `protocol=websocket`；统一返回消息体与断言结果；验证：真实 ws 服务发送/接收
- [x] 2.3 保存 WebSocket 用例：`protocol` 落库，单用例执行与套件执行可用；验证：保存后运行通过

## 3. 前端

- [x] 3.1 类型与接口：`TestCase.protocol`、`ScenarioStep.protocol`、调试发送协议参数；验证：`pnpm exec tsc --noEmit`
- [x] 3.2 调试面板协议选择与 WebSocket 模式：URL、请求头、消息 JSON、断言、响应展示；验证：发送后展示消息
- [x] 3.3 保存 WebSocket 用例并展示协议标签；验证：用例页可见「WS」标签

## 4. 集成检查

- [x] 4.1 后端协议与 WebSocket 测试通过；验证：pytest 无失败
- [x] 4.2 `pnpm exec tsc --noEmit`、`pnpm build` 通过；验证：退出码 0
- [x] 4.3 真实链路：启动本地 ws 服务 → 调试发送 → 保存用例 → 单用例执行 → 套件执行；验证：执行记录可见

## 5. P1：gRPC unary

- [x] 5.1 gRPC 适配器：target/operation、proto 上传编译、server reflection、动态消息构造、metadata、deadline；验证：单测覆盖 proto 与 reflection
- [x] 5.2 gRPC 状态与断言：`gRPC状态` 断言、状态码/详情映射、失败不伪造通过；验证：OK/UNAVAILABLE 场景
- [x] 5.3 调试接口与前端：协议 gRPC、方法输入、proto 上传、消息 JSON、metadata、响应展示；验证：真实 gRPC 服务调试通过
- [x] 5.4 保存 gRPC 用例：protocol/operation/grpcProto 落库，单用例与套件执行；验证：测试通过
- [x] 5.5 gRPC streaming（server/client/bidi）：按方法流式类型选择 stub，消息列表归一、`消息数量` 断言、`$.messages[n]` JSONPath；验证：三种流式真实调用通过
- [x] 5.6 前端流式支持：gRPC 消息 JSON 支持数组（client/bidi 多条发送）、响应展示消息条数与列表、断言类型增加 `消息数量`；验证：调试面板三种流式调用

## 6. Thrift IDL

- [x] 6.1 Thrift 适配器：thriftpy2 动态加载 IDL、Service.Method、struct/list/map/enum 参数转换、framed/buffered 与 binary/compact；验证：单测覆盖参数转换
- [x] 6.2 前端与调试：协议 Thrift、目标 host:port、方法、IDL 上传、传输/序列化选择、消息 JSON、`Thrift状态` 断言；验证：真实 Thrift 服务调试通过
- [x] 6.3 保存 Thrift 用例：target/operation/thriftIdl 落库，单用例执行；验证：测试通过

## 7. Dubbo sidecar

- [x] 7.1 Dubbo 适配器：sidecar HTTP /invoke 契约、接口/方法/parameterTypes/args、registry/group/version/token、`Dubbo状态` 断言；验证：mock sidecar 单测与调试/用例
- [x] 7.2 Java sidecar：Spring Boot + Dubbo `GenericService.$invoke`，ReferenceConfig 缓存、基础类型参数转换、健康检查与 token；验证：源码与构建脚本
- [x] 7.3 前端：协议 Dubbo、sidecar 地址、接口/方法/参数类型/注册中心/分组/版本/token、参数 JSON、`Dubbo状态` 断言；验证：`tsc` / `build`
- [x] 7.4 真实 Dubbo 直连端到端：Demo Provider（20880）+ sidecar（8090）+ 平台调试；单参数/多参数与类型转换通过
- [ ] 7.5 注册中心（Zookeeper/Nacos）端到端：需要可用注册中心环境
