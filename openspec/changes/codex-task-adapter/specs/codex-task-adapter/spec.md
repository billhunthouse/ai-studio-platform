# Spec Delta

## ADDED Requirements

### Requirement: 受控 Codex 任务提交

系统 SHALL 通过固定、受信任的 Codex CLI 和参数数组提交非交互任务，不得使用 shell 拼接、桌面页面自动化或由请求方提供任意可执行文件、环境变量与 CLI 参数。工作目录必须位于项目登记仓库或管理员允许根目录；默认采用只读策略，写入模式必须同时满足项目开发权限和独立人工审批。

#### Scenario: 普通用户尝试提升沙箱权限

- **WHEN** 普通用户在任务请求中尝试指定 `danger-full-access`、额外环境变量或自定义 CLI 路径
- **THEN** 系统拒绝请求并记录安全审计，不启动 Codex 进程

#### Scenario: 提交只读任务

- **WHEN** 有权限用户为项目仓库提交只读 Codex 分析任务
- **THEN** 系统创建持久平台任务，使用配置的 Codex CLI 和只读策略异步执行，并立即返回 task ID

### Requirement: JSONL 生命周期与结果校验

适配器 SHALL 流式消费 Codex JSONL，分别记录 thread、turn、工具调用、进程退出和最终消息；成功必须同时满足协议终态存在、最终结果可解析、结果通过冻结的 JSON Schema 且业务状态为 `completed`。退出码 0、任意 agent message 或最终文件存在都不得单独作为成功依据。

#### Scenario: blocked 结果以零退出

- **WHEN** Codex 进程退出码为 0，但最终结构化结果的业务状态为 `blocked`
- **THEN** 平台任务不得标记已完成，而应记录失败终态、`blocked` 原因、退出码和最后协议事件

#### Scenario: 缺少协议终态

- **WHEN** 进程结束但没有收到 `turn.completed`，或最终消息为空、非法 JSON、Schema 不匹配
- **THEN** 平台将任务标记为 `invalid_result`，保存可审计错误摘要且不伪造业务结果

### Requirement: 时限、输出限制与循环熔断

系统 SHALL 配置启动时限、无活动时限、总时限、单行及累计输出上限，并基于规范化操作指纹检测“重复操作且没有新增证据或阶段推进”的循环。超过阈值时必须终止进程组，释放资源并生成明确终止原因；合法分页或读取不同证据不得仅因命令相似被误杀。

#### Scenario: 重复读取无进展

- **WHEN** Codex 在滑动窗口内反复读取相同 Git/OpenSpec 文件且没有新增证据、结果字段或阶段推进，并在警告后继续超过阈值
- **THEN** 适配器终止任务并标记 `loop_detected`，记录重复指纹计数和最后有效进展

#### Scenario: 总时限到达

- **WHEN** Codex 持续产生活动但超过任务最大总时限仍未形成终态
- **THEN** 适配器终止整个进程组，任务标记 `timed_out`，不得因仍有事件输出而无限运行

### Requirement: 协作取消与进程清理

用户取消 SHALL 通过平台任务取消标志传递给执行器。执行器先温和终止，在 grace period 后强制清理进程组、reader 和临时文件；取消结果必须与失败、超时区分，任务不得永久停留在进行中。

#### Scenario: 用户取消正在执行的任务

- **WHEN** 有权限用户取消正在执行的 Codex 任务
- **THEN** 执行器停止 Codex 及其子进程，平台记录 `cancelled`、停止阶段和时间，并且不发送“任务完成”事件

### Requirement: 沙箱失败不得静默降级

只读沙箱应用失败时，系统 SHALL 返回可解释的 blocked 结果，并建议在受控 Runner 中处理；不得自动切换为 `danger-full-access` 或扩大审批策略。沙箱与审批配置必须来自平台治理配置并进入审计。

#### Scenario: 嵌套只读沙箱不可用

- **WHEN** Codex 返回 `sandbox_apply: Operation not permitted`
- **THEN** 平台任务标记 `blocked` 并记录沙箱兼容错误，不以无沙箱模式自动重试

### Requirement: 持久任务与恢复

Codex 执行 SHALL 进入平台统一 Runtime/Runner，持续写入租约、heartbeat、thread ID、阶段和事件计数，不得由 HTTP 请求或 Web 进程中的游离内存线程托管。服务重启或租约失效后，恢复扫描必须把孤儿执行标记为明确失败或按已批准策略重新排队。

#### Scenario: 服务在任务执行中重启

- **WHEN** 平台重启后发现 Codex 任务仍为进行中但执行租约已失效且无法确认原进程
- **THEN** 系统不得继续显示虚假运行状态，而应标记运行时丢失并保留最后 heartbeat 和事件证据

### Requirement: 安全审计和终态通知

平台 SHALL 保存脱敏事件摘要、业务状态、协议状态、退出码/信号、终止原因、耗时和证据指纹。任务中心和 Webhook 可以返回 task ID、Codex thread ID、状态、结果摘要与错误码，但不得泄露完整提示词、凭据、环境变量、模型内部推理或无限原始 JSONL。

#### Scenario: 任务完成通知

- **WHEN** Codex 任务通过协议终态、Schema 和业务状态校验
- **THEN** 平台标记任务完成并发送 `task.completed`，载荷包含安全结果摘要、thread ID、耗时和证据指纹

#### Scenario: 任务失败通知

- **WHEN** 任务被阻断、超时、循环熔断、结果无效或进程失败
- **THEN** 平台发送 `task.failed`，载荷包含稳定错误码和脱敏摘要，不包含完整提示词或原始事件流
