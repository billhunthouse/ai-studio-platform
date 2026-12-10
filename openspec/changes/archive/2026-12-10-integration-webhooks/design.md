
## 验收发现（已修复）

**HTTP 头不能放中文**：初版把中文事件名（「任务失败」）直接作为 `X-Hub-Event` 头值，httpx 无法用 ASCII 编码头值，真实投递全部失败（单元测试因伪客户端不校验编码未发现）。修复：头里改用 ASCII 事件码（`task.completed`/`task.failed`/`defect.created`），中文事件名保留在载荷 `event` 字段；补回归测试断言所有头值可 ASCII 编码。
