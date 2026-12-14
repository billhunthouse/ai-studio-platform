# Design

## Context

现有 `backend/app/tasks.py` 提供项目隔离任务记录、日志、运行时字段、完成/失败 Webhook 和协作式暂停；`backend/app/webhooks.py` 提供签名事件投递；`backend/app/codex_quota.py` 只读取额度，不承担任务执行。

真实验证得到三类结果：

1. Codex 能输出 `thread.started`、`turn.started`、`item.started`、`item.completed`、`turn.completed` JSONL，并生成最终消息文件；
2. 协议结果可以是 `blocked`，但 CLI 退出码仍为 0；
3. 解除嵌套沙箱后任务可以读取仓库，但可能重复执行相同读取超过 20 分钟且没有终态。

因此适配器必须是受控进程状态机，而不是一个 `subprocess.run(...).returncode == 0` 包装器。

## Decisions

### D1 任务契约与权限边界

请求包含 `projectId`、`cwd`、`prompt`、`mode`、`outputSchema`、可选时限。`cwd` 必须解析为真实路径并位于项目登记仓库或管理员配置的允许根目录内。默认 `mode=read_only`；写入模式只允许具备项目开发权限的用户，并要求独立 `approvalId`。API 不接受任意 CLI 路径、任意环境变量、额外命令参数或 shell 文本。

适配器从平台配置读取固定 CLI 路径与允许参数，使用参数数组创建子进程，关闭 shell。提示词通过 stdin 或单个参数安全传递；日志只保存摘要与哈希。

### D2 执行脱离 HTTP 生命周期

API 创建平台任务和持久执行记录后交给现有 Runtime/Runner；HTTP 返回 task ID，不等待 Codex 完成。执行器周期写入 heartbeat、lastEventAt、threadId、turnState、eventCount、toolCallCount 和阶段摘要。服务重启后，失去进程租约的任务标记为 `failed` 或按明确策略重新排队，不假装仍在运行。

### D3 JSONL 事件解析与受限证据

逐行解析 stdout：未知事件保留类型计数但不导致崩溃；非法 JSON、单行过大、累计输出超限触发 `invalid_result`。保存事件序号、时间、类型、工具状态、经过脱敏和截断的摘要；原始事件证据写入受限审计存储并设置上限，不进入普通 Webhook。

`thread.started` 提取 thread ID；`turn.completed` 仅表示协议回合结束，不自动代表业务成功；最终消息必须存在、能解析为 JSON 且通过提交时冻结的 JSON Schema。

### D4 终态由状态机决定

成功必须同时满足：进程正常收尾、收到协议终态、最终结果存在且 Schema 有效、结果业务 `status=completed`。其他结果映射：

- 结果 `blocked` → 平台失败态，runtime.reason=`blocked`；
- 结果 `failed` 或非零退出 → 平台失败态；
- 用户取消 → 平台暂停态，reason=`cancelled`；
- 超时/无活动/循环 → 平台失败态并分别记录 `timed_out`、`idle_timeout`、`loop_detected`；
- 无终态、空结果、非法 JSON 或 Schema 不通过 → `invalid_result`。

退出码、信号、最后协议事件和业务状态分别保存，禁止相互覆盖。

### D5 三层时限和循环熔断

执行器实施：

- 启动时限：在期限内必须出现首个协议事件；
- 无活动时限：没有新事件或心跳超过阈值；
- 总时限：任务绝对最长运行时间。

循环检测对规范化操作指纹做滑动窗口统计。相同命令/工具读取在窗口内超过阈值且没有新增证据路径、结果字段或阶段推进时，先记录警告；再次超过阈值终止任务为 `loop_detected`。不能只按相同文本计数，避免误杀合法分页读取。

### D6 取消和子进程清理

平台取消标志由执行器在事件循环检查。取消或熔断时先发送温和终止，等待配置的 grace period，再强制终止整个进程组；回收 stdout/stderr reader 和临时结果文件。清理失败写入审计，但任务不能永久停留“进行中”。

### D7 沙箱策略不静默降级

只读模式使用 Codex `read-only`。若返回已知 `sandbox_apply` 不兼容，任务终态为 `blocked` 并建议管理员配置受控 Runner；不得自动切换 `danger-full-access`。管理员可在受隔离 Runner 中配置 `workspace_write`，但配置变化必须审计。普通请求无法覆盖沙箱和审批策略。

### D8 通知和敏感信息

任务中心可查看结构化结果、错误原因、事件摘要和审计 ID。Webhook 仅发送 task ID、项目、终态、Codex thread ID、耗时、结果摘要、错误码和证据指纹；提示词只保存 SHA-256 与可选人工标题。对路径、环境变量、Token、Authorization、Cookie 和模型内部推理做脱敏。

## API Sketch

- `POST /projects/{pid}/codex-tasks`：校验权限和契约，创建异步任务；
- `GET /projects/{pid}/codex-tasks/{taskId}`：返回任务、运行时和结构化结果；
- `POST /projects/{pid}/codex-tasks/{taskId}/cancel`：协作取消；
- `GET /projects/{pid}/codex-tasks/{taskId}/events`：分页返回脱敏事件摘要。

请求不直接暴露 shell、环境变量或任意 CLI 参数。

## Data Model

优先复用 `tasks` 集合并增加：

- `kind=codex.exec`；
- `runtime.threadId/turnState/heartbeatAt/lastEventAt/eventCount/toolCallCount/terminationReason`；
- `codexResult.status/schemaValid/exitCode/signal/summary/evidenceDigest`；
- 独立受限 `codexTaskEvents` 集合保存分页事件摘要；
- Runner 租约沿用现有持久 Runtime 的 lease/heartbeat 模型。

若当前文档存储无法满足事件容量和并发更新，再在 apply 阶段补增量模型；不得为了适配器复制第二套任务中心。

## Rollout

1. 纯解析器和状态机：fixture 覆盖完成、blocked、0 退出失败、非法 JSON、无终态和循环；
2. 受控假 CLI 端到端：验证超时、取消、进程组清理、项目隔离和 Webhook；
3. 本机真实 Codex 只读验收：在专用测试仓库运行有限任务，保存事件证据，不对当前脏工作树执行写入；
4. UI 只展示任务详情和取消入口；长会话、排队和远程执行由后续 change 处理。

## Risks

- CLI 事件格式变化：解析器容忍未知事件并按版本记录；关键事件缺失则诚实失败；
- 模型进入高成本循环：总时限、无活动时限、循环指纹和输出上限共同熔断；
- 平台重启留下孤儿进程：进程组、租约和恢复扫描必须覆盖；
- 结果 Schema 被恶意扩大：限制 Schema 大小/深度和支持关键字，冻结摘要哈希；
- 写入模式越权：默认只读、权限检查、审批 ID、允许根目录和审计缺一不可。
