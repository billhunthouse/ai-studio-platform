# Proposal

## Why

平台已有持久任务记录、协作式取消和任务完成/失败 Webhook，也能从本机 Codex App Server 读取订阅额度，但尚不能把结构化开发任务提交给 Codex、消费 JSONL 生命周期事件并把真实终态回写任务中心。

2026-12-11 的只读验证证明 ChatGPT.app 内置 Codex CLI 可以通过 `codex exec --json` 返回线程、回合、工具调用和最终消息事件，但同时暴露了四个不能由调用方忽略的问题：业务结果为 `blocked` 时进程仍可能以 0 退出；非交互审批会直接拒绝；嵌套只读沙箱可能失败；取消内层沙箱后模型可能重复读取并长期不产生 `turn.completed`。仅凭进程启动、退出码或页面回复都不能形成可靠任务闭环。

## What Changes

- 新增 Codex task adapter，把平台任务规范化为工作目录、只读/写入策略、提示词、输出 Schema、时限和调用者身份。
- 通过参数数组启动受信任的 Codex CLI，不经过 shell 拼接；消费 JSONL stdout 并保留受限大小的结构化事件摘要。
- 以协议事件、最终结构化结果和 Schema 校验共同决定业务终态，不把退出码 0 单独解释为成功。
- 增加启动超时、无活动超时、总时限、重复操作循环熔断和输出大小限制；终止时清理子进程并记录原因。
- 将 `completed`、`blocked`、`failed`、`cancelled`、`timed_out`、`invalid_result` 映射到平台任务的真实状态和运行时字段。
- 接入现有任务中心、协作式取消与 Webhook；完成/失败回调携带 task ID、Codex thread ID、终态、结果摘要和审计指纹，不泄露完整提示词、凭据或无限事件流。
- 先提供后端 API 与任务详情证据；不在本 change 中实现桌面页面自动化或长生命周期 App Server 会话复用。

## Capabilities

### New Capabilities

- `codex-task-adapter`: 正式提交 Codex 非交互任务，消费结构化事件，进行终态判定、超时/循环熔断、取消、结果校验和平台通知。

### Modified Capabilities

- `task-center`: 任务中心展示 Codex 线程、阶段、心跳、结构化终态和失败原因，并复用现有项目隔离与取消语义。
- `notifications`: 任务终态通知可携带 Codex 适配器的结构化摘要，但不得包含敏感提示词或原始环境信息。

## Impact

- 后端：新增 Codex 任务请求/结果模型、CLI 进程适配器、JSONL 事件解析器、终态状态机、API 和定向测试；扩展任务运行时与取消处理。
- 配置：显式配置 Codex CLI 路径、允许的仓库根目录、默认/最大时限、事件和结果大小上限；不得自动发现任意可执行文件。
- 安全：工作目录必须位于允许根目录；只读是默认策略；写入任务需要更高权限和独立人工确认；命令参数禁止 shell 注入。
- 运维：任务执行进入现有持久 Runtime/任务中心，不由 HTTP 请求生命周期托管，不依赖桌面页面、DOM、截图或页面轮询。

## Non-Goals

- 不通过 Playwright、CDP、AppleScript 或截图控制 ChatGPT/Codex 桌面页面；
- 不把 Codex CLI 存在、进程退出码 0 或收到任意 agent message 当作任务成功；
- 不在本 change 中实现多轮会话队列、`resume`/`fork`、远程 App Server 或跨机器调度；
- 不允许普通用户请求 `danger-full-access`；嵌套沙箱不兼容时不得静默降级；
- 不将完整提示词、凭据、环境变量、原始无限 JSONL 或模型内部推理写入任务日志/Webhook；
- 不在本 change 中修改版本感知回归或用例评审反馈闭环业务实现。
