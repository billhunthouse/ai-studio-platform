# Tasks

> 当前为待人工评审的实施计划。用户明确批准 proposal、design、specs 和 tasks 前，不得修改 Codex 任务业务实现。

## 1. 契约、配置与安全边界

- [ ] 1.1 定义 Codex 任务请求、事件摘要、运行时和结果类型，区分协议终态、业务终态、进程退出码和终止原因。
- [ ] 1.2 增加固定 CLI 路径、允许仓库根、默认/最大时限、输出上限、循环阈值配置；拒绝任意命令、环境变量和额外参数注入。
- [ ] 1.3 实现 `cwd` realpath 边界、项目权限、默认只读和写入审批校验；补路径穿越、符号链接、跨项目和普通用户提升权限测试。

## 2. JSONL 解析器与终态状态机

- [ ] 2.1 实现流式 JSONL 解析，支持 thread/turn/item/command 事件、未知事件计数、非法 JSON 和单行/总量限制。
- [ ] 2.2 实现最终消息 JSON 解析与受限 JSON Schema 校验，冻结 Schema/提示词/证据摘要指纹。
- [ ] 2.3 实现业务状态映射；验证 `blocked + exit 0` 不会被标记成功，无 `turn.completed`、空结果和 Schema 失败均诚实失败。
- [ ] 2.4 实现日志和事件摘要脱敏，确保 Token、环境变量、完整提示词和模型内部推理不进入普通任务日志或 Webhook。

## 3. 受控进程、时限与熔断

- [ ] 3.1 用参数数组、无 shell 方式启动固定 Codex CLI，管理独立进程组、stdout/stderr reader、临时 Schema/结果文件和资源回收。
- [ ] 3.2 实现启动时限、无活动时限、总时限和输出大小限制；所有终止路径都产生明确 termination reason。
- [ ] 3.3 实现规范化操作指纹和“重复且无新证据”的两阶段循环熔断；补合法分页不误杀、重复 Git/OpenSpec 读取被终止测试。
- [ ] 3.4 接入协作取消：温和终止、grace period、进程组强制清理；验证取消后不残留子进程且任务不滞留进行中。
- [ ] 3.5 对嵌套沙箱失败返回 blocked，不自动降级 `danger-full-access`；补策略边界测试。

## 4. 平台任务、Runtime 与 API 集成

- [ ] 4.1 复用持久 Runtime/Runner 创建 `kind=codex.exec` 执行器，写入租约、heartbeat、thread ID、阶段和事件计数；不在 HTTP 生命周期执行长任务。
- [ ] 4.2 扩展任务终态存储和恢复扫描，服务重启或租约失效时处理孤儿任务，不伪造继续运行。
- [ ] 4.3 实现创建、查询、取消和分页事件 API；执行项目隔离、权限和并发/配额限制。
- [ ] 4.4 将结构化终态接入现有任务完成/失败 Webhook，载荷只包含安全摘要、错误码、thread ID、耗时和证据指纹。
- [ ] 4.5 任务详情展示阶段、心跳、终态、失败原因、结构化结果和取消入口；不展示原始无限 JSONL 或模型内部推理。

## 5. 验证、记录与归档

- [ ] 5.1 使用假 CLI fixture 覆盖 completed、blocked、failed、cancelled、timed_out、idle_timeout、loop_detected、invalid_result 和信号退出。
- [ ] 5.2 运行后端定向测试、项目隔离/权限测试、Webhook 测试、迁移测试（如新增模型）、前端类型检查和生产构建。
- [ ] 5.3 在专用干净测试仓库执行真实 Codex 只读验收，核对 JSONL、最终 Schema、退出码差异、超时/取消和工作树前后不变；不得用当前用户脏工作树做写入验收。
- [ ] 5.4 编写 `docs/agent-platform/Codex任务适配器-实现与验收记录.md`，记录真实命令、结果、失败实验、安全边界和未验证项。
- [ ] 5.5 用户确认验收证据后归档 change，并将规格合入 `openspec/specs/`。
