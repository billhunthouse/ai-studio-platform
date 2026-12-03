# MCP 服务市场设计文档

> 对应任务组 2。覆盖：MCP 资源元模型、生命周期、注册卡点、健康巡检、调用网关。
> 与 Skill 的定位差异：**Skill 是可打包下载/执行的单元；MCP 是远程可调用服务**，平台不托管其代码，只托管接入信息与治理策略。

---

## 一、MCP 服务资源元模型

### 1.1 与 Skill 的差异化对比

| 维度 | Skill | MCP 服务 |
| --- | --- | --- |
| 形态 | 包（zip/镜像），平台托管产物 | 远程 endpoint，平台只存接入信息 |
| 交付物 | 可下载/引用执行 | 不可下载，只能订阅绑定后经网关调用 |
| 风险来源 | 代码本身（恶意代码/依赖漏洞） | 接口面（注入/越权/数据泄露/证书） |
| 扫描方式 | 静态+依赖扫描包内容 | 远程主动扫描 + 连通性拨测 |
| 生命周期 | 上传→版本→上架→下架 | 注册→自检→扫描→上架→下线 |

### 1.2 元模型（TypeScript）

```typescript
interface McpServiceMeta {
  id: string;
  name: string;
  description: string;
  endpoint: string;              // 服务地址（https://...）
  protocol: 'mcp-sse' | 'mcp-http' | 'openapi' | 'grpc';
  capabilities: McpCapability[]; // 能力声明（工具列表）
  inputSchema: JSONSchema;       // 入参 schema（汇总）
  dependencies: string[];        // 依赖的其他服务/组件
  sla: {                         // SLA 声明
    availability: number;        // 如 99.9
    maxLatencyMs: number;
  };
  riskTags: string[];            // 风险标签：含支付/含个人信息/外网调用...
  authType: 'none' | 'apikey' | 'oauth2' | 'mtls';
  credentialRef?: string;        // 凭证密管引用（不存明文）
  ownerTeamId: string;
  visibility: 'private' | 'team' | 'public';
  healthStatus: 'healthy' | 'degraded' | 'down' | 'unknown';
  scanStatus: 'pending' | 'passed' | 'failed' | 'exempted';
  onlineStatus: 'online' | 'soft_offline' | 'hard_offline';
  rating: number;
  createdAt: string; updatedAt: string;
}

interface McpCapability {
  name: string;                  // 工具名，如 search_flights
  description: string;
  inputSchema: JSONSchema;
  riskLevel: 'high' | 'medium' | 'low' | 'info';
}
```

---

## 二、生命周期

```
注册接入 → 连通性自检(卡点1) → 远程安全扫描(卡点2) → 上架 → 订阅绑定
                                              │
            健康巡检(定时拨测) ←───────────────┘
                  │ 异常→告警→(连续失败)自动降级标记 degraded
            下线/下架：软下架(存量绑定继续) / 硬下架(网关拒绝+存量解绑)
```

| 状态 | 可新订阅 | 存量绑定可调 | 说明 |
| --- | --- | --- | --- |
| online | ✅ | ✅ | 正常 |
| soft_offline | ❌ | ✅ | 存量任务继续跑 |
| hard_offline | ❌ | ❌ | 网关 410，触发存量任务解绑策略 |

### 关键接口草案

```
POST /api/v1/mcp/services                    注册（含接入凭证）
POST /api/v1/mcp/services/{id}/health-check  手动触发连通性自检
POST /api/v1/mcp/services/{id}/scan          手动触发安全扫描（注册时自动）
POST /api/v1/mcp/services/{id}/online        上架（扫描通过后才允许）
POST /api/v1/mcp/services/{id}/offline       {mode: soft|hard}
POST /api/v1/mcp/services/{id}/subscribe     订阅绑定（生成调用凭证）
GET  /api/v1/mcp/services                    市场检索
GET  /api/v1/mcp/services/{id}/health        健康历史与拨测记录
```

---

## 三、注册链路强制卡点

**卡点 1：连通性自检**
- 校验 endpoint 可达、协议握手成功、能力声明与实际暴露工具列表一致
- 校验凭证有效性（用凭证真实调一次 list_tools）
- 不通过则注册失败，给出具体失败阶段

**卡点 2：AI 远程安全扫描（强制，不通过禁止上架）**
检查项（详见《统一安全扫描能力设计.md》第 2 节）：
- 接口注入（参数 fuzz）
- 越权（缺失鉴权 / 水平越权探测）
- 敏感信息泄露（返回体扫描：密钥、身份证、手机号、内部地址）
- 依赖漏洞（服务声明的依赖 CVE 匹配）
- 证书风险（过期/弱套件/自签）

准入策略与 Skill 一致：高危阻断；中低危可走风险确认豁免审批。

---

## 四、健康巡检与下架策略

1. **定时拨测**：上架后按 SLA 档位拨测（默认 5min；高 SLA 服务 1min），拨测内容 = 握手 + 一个只读探针工具调用
2. **异常告警**：单次失败 → 重试 3 次；连续失败 → `degraded` 并告警（通知中心 + 任务悬浮窗）；恢复自动回 `healthy`
3. **自动摘牌阈值**：连续 degraded 超过 24h，自动转软下架并通知 owner
4. **存量任务解绑策略**（硬下架时）：
   - 引用该服务的编排流程：节点标记失效，流程实例进入"待人工处理"
   - L3 自主流程：自动降级到 L2（见联动文档第 3 节）
   - 生成受影响清单（任务/流程/订阅方），推送 owner 与管理员

---

## 五、MCP 调用网关层

### 5.1 架构定位

```
流程/任务/AI助手 ──► MCP 网关(平台内) ──► 远端 MCP 服务
                      │
                      ├─ 统一代理（凭证注入，调用方不持有真实凭证）
                      ├─ 流量观测（QPS/时延/错误率，Prometheus 指标）
                      ├─ 调用审计（每次调用落 mcp_invoke_log）
                      └─ 熔断限流（按服务+订阅方双维度）
```

### 5.2 核心能力

| 能力 | 策略 |
| --- | --- |
| 统一代理 | 所有调用必须经网关；凭证由网关从密管注入，前端/流程永不见明文 |
| 限流 | 订阅维度 QPS/日配额（与订阅时配置一致），超限 429 |
| 熔断 | 错误率 >50%（1min 窗口）或 p99 超 SLA 3 倍 → 熔断 30s 半开探测 |
| 审计 | 记录 `service_id, caller, flow_run_id, capability, latency, status, 请求/响应摘要（脱敏）` |
| 链路追溯 | 每次调用生成 `trace_id`，串联「测试任务 → 流程节点 → MCP 调用」完整链路 |

### 5.3 数据表草案

```sql
mcp_service(id, name, endpoint, protocol, capabilities jsonb,
            input_schema jsonb, dependencies jsonb, sla jsonb,
            risk_tags jsonb, auth_type, credential_ref,
            owner_team_id, visibility, health_status, scan_status,
            online_status, rating, created_at, updated_at)
mcp_subscription(id, service_id, subscriber_id, token, quota jsonb, created_at)
mcp_health_log(id, service_id, probe_result, latency_ms, created_at)
mcp_invoke_log(id, service_id, capability, caller_type, caller_id,
               flow_run_id, trace_id, latency_ms, status, created_at)
```

### 5.4 前端页面映射

- 全局层新增「MCP 市场」（或并入技能市场二级 Tab）：服务卡片列表（健康状态 `Tag`、风险标签、评分）→ 详情（能力列表、SLA、健康曲线、扫描结论）→ 订阅绑定弹窗
- 注册向导：接入信息 → 凭证 → 自检进度 → 扫描进度 → 上架结果
- 管理端：网关流量观测面板（QPS/错误率/熔断事件）

---

## 六、外部市场接入与内置目录

### 6.1 注册中心与内置资源
- 默认注册中心 `mcpserverhub.com`（`https://mcpserverhub.com/api/servers`）；可新增自定义目录地址、启停、同步，同步失败自动回退平台离线精选目录并留同步日志
- 默认内置 6 个最流行 MCP 服务（启动时幂等 seed，已扫描通过并上架）：`GitHub MCP`、`Sequential Thinking`、`Brave Search`、`Fetch`、`Postgres`、`Filesystem`
- 内置资源由「平台内置」持有、`public` 可见，健康状态初始为 `unknown`（等待首次拨测），详情页可查看能力声明、SLA、拨测记录与扫描报告

### 6.2 stdio 服务的扫描适配
外部目录中大量官方实现为本地 stdio 服务（`npx://`、`uvx://`），不存在可探测的 HTTP 端点。扫描器对这类协议走**依赖供应链静态检查**：记录 info 级「跳过远程探测」，依赖未固定版本时输出 minor 级提示，不再误报「非法 HTTP 地址」中危项；HTTPS 服务仍执行原有的接口鉴权、敏感返回与 TLS 证书检查。

### 6.3 一键导入链路
外部目录项 → 按 `externalId` 判重 → 调用 Scanner Agent 做远程/供应链安全扫描 → 高危阻断 → 通过后写入 `mcpServices`、上架并绑定扫描报告资产；stdio 服务标记 `health=unknown`，跳过拨测，后续由健康巡检任务接管。
导入产物与手工注册共用同一套自检、拨测、软/硬下架、网关代理与链路追溯能力。

### 6.4 接口与前端
- `GET /mcp/market/external/catalog?keyword=`、`POST /mcp/market/external/import/{externalId}`
- 注册中心统一走 `/market/registries*`（与 Skill 市场共用一套注册中心与同步日志）
- 前端：`McpMarket` 页「接入外部市场」→ 共享组件 `ExternalMarketPanel`；服务卡片以「平台内置」「外部导入」Tag 区分来源
