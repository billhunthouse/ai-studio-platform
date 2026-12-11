## Context

- 执行器已有 `ExecutorPlugin` SPI（`app/executors`），套件通过注册表选择插件；单用例与场景仍直接调用 `case_runner`。
- 用例、场景、报告存储在 JSONB store，可平滑增加 `protocol` 字段。
- 后端已安装 `websockets`，可直接实现 WS 客户端。
- HTTP 契约与 DB/中间件校验、变量提取、报告展示均可复用。

## Goals / Non-Goals

**Goals**
- 协议适配层可插拔，新增协议不改主流程。
- HTTP 行为完全兼容。
- WebSocket 单请求单响应端到端可用：调试、保存用例、单用例执行、套件执行。
- 统一结果 envelope，断言与报告可跨协议复用。

**Non-Goals**
- 不直接在 Python 内实现 Dubbo/Hessian 协议；Dubbo 统一走 Java sidecar。
- WebSocket 多消息、订阅、二进制/Protobuf 帧不实现。
- 场景编排的 WebSocket / gRPC UI 暂不实现，仅预留 `protocol` 字段与分派。

## Decisions

### 1. ProtocolAdapter

```python
class ProtocolAdapter(Protocol):
    key: str
    label: str
    available: () -> bool
    supports: (case) -> bool
    invoke: (case, **ctx) -> dict
```

注册表懒加载内置适配器：

- `http`：包装现有 `case_runner.run_case`
- `websocket`：单请求单响应

未来新增 `grpc` / `thrift` / `dubbo` 只需新增模块并注册。

### 2. 用例模型

- `case.protocol` 缺省 `http`
- HTTP 继续使用 `relatedApi = "METHOD /path"`
- WebSocket 使用 `relatedApi = "WS <url>"`，请求消息放在 `requestBody`，也可使用 `target/operation`
- 断言沿用现有类型；WebSocket 建议使用 `JSONPath` / `响应包含` / `响应字段存在` / `响应时间`

### 3. 统一结果 envelope

适配器返回时补齐：

```json
{
  "protocol": "http | websocket",
  "status": 200,
  "statusText": "OK",
  "code": 0,
  "metadata": {},
  "messages": [],
  "body": {},
  "request": {},
  "response": {},
  "assertionResults": [],
  "execLog": []
}
```

HTTP 适配器只补充字段，不改变既有 `actual/http/response` 结构；前端可逐步使用新字段。

### 4. 执行分派

- 单用例：`protocol != http` 时走协议适配器；`http` 保持现有 `ExecutorPlugin` 路径。
- 套件：每条用例先判断 `protocol`，非 HTTP 走协议适配器，HTTP 仍走现有插件。
- 场景：`_run_step` 组装 `case.protocol`，非 HTTP 走协议适配器；HTTP 仍走 `case_runner`。
- WebSocket 不走 `schema_lookup` 与 DB 校验。

### 5. WebSocket 适配器

- 连接：`websockets.connect(url, additional_headers=headers, open_timeout=timeout)`
- 发送一条 JSON 文本消息（`requestBody`）
- 等待一条消息，JSON 解析成功则作为响应体，否则保留文本
- 关闭连接；记录连接耗时、消息耗时、close code
- 断言上下文：`status=101`、`headers=握手响应头`、`resp=消息体`
- 结果：`http=101`（兼容旧展示）、`protocol=websocket`、`messages=[...]`

### 6. gRPC 适配器

- 契约来源：上传 `.proto`（grpc_tools 编译 descriptor）或 server reflection（v1alpha）。
- 动态消息：`message_factory` + `json_format.ParseDict`；响应 `MessageToDict`。
- unary：`unary_unary.with_call`。
- server streaming：`unary_stream`，收集全部消息。
- client streaming：`stream_unary`，请求消息数组。
- bidi：`stream_stream`，请求消息数组并收集响应。
- 断言：`gRPC状态` 匹配状态名；`消息数量` 比较消息条数；流式消息可通过 `$.messages[n].field` 使用 JSONPath。
- 状态：成功 `status=0 / statusText=OK`；错误返回 gRPC code 名称与详情。

### 7. Thrift 适配器

- `thriftpy2.load` 动态加载上传的 `.thrift` IDL，按内容哈希缓存。
- operation 为 `Service.Method`；通过 service 的 `thrift_spec` 递归转换 struct/list/map/enum。
- 传输支持 `framed` / `buffered`，序列化支持 `binary` / `compact`。
- 参数支持两种写法：多参数按参数名包裹；单参数允许直接写结构体字段。
- 断言：`Thrift状态` 期望 `OK`；响应字段用 JSONPath；异常返回 `ERROR` 与异常详情。

### 8. Dubbo sidecar

- 平台不重写 Dubbo 协议，调用 sidecar `POST /invoke`。
- sidecar 请求：registry / interface / method / parameterTypes / args / group / version / timeoutMs。
- sidecar 使用 Apache Dubbo `ReferenceConfig<GenericService>` + `$invoke`；按接口/分组/版本缓存引用。
- sidecar 对 JSON 数字按 parameterTypes 转 Long/Integer/Double/Boolean/BigDecimal。
- 平台断言 `Dubbo状态=OK` 或 `ERROR`，响应字段用 JSONPath。
- sidecar 支持可选 `X-Sidecar-Token`。
- 无注册中心时 `registry` 可传 `dubbo://host:port` 直连，联调用 Demo Provider 验证。

### 9. 前端

- 调试面板请求行新增协议选择 `HTTP / WebSocket`
- WebSocket 模式：
  - URL 接受 `ws://` / `wss://`
  - Body 复用 JSON 编辑，作为发送消息
  - 断言默认不注入状态码断言
  - 响应展示消息体、连接耗时、close code
- 保存 WebSocket 用例时写入 `protocol=websocket` 与请求消息

## Risks / Trade-offs

- WebSocket 断言完整性有限：本阶段仅单消息；多消息/订阅需要后续消息时间线模型。
- 部分服务要求 ping/pong、子协议或证书：本阶段只支持标准握手与请求头，复杂场景后置。
- 非 HTTP 协议暂无接口资产扫描：WebSocket 先贴 URL 使用，后续再补资产台账。
- HTTP 适配器初期只做字段补齐，避免一次性改动过大。
