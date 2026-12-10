# Proposal

## Why

真实使用暴露（批次 2 验收走查）：对话工具缺省 repoId 靠模型猜（猜了 "backend"），报错「仓库不存在: backend」，连续多次失败重试浪费 token 且用户体验差。工具缺省仓库时应先列可用仓库再选，猜不到就如实回答项目下有哪些仓库。

## What Changes

- `code_tools._resolve_repo`：repoId 未找到时不再裸报 404，错误信息列出当前项目可用仓库（id、名称、角色），引导模型用正确 repoId 重试或如实告知用户。
- 工具 schema 的 repoId 描述修正：明确"省略时默认第一个已就绪后端仓库；不确定时先不填"。

## Capabilities

### Modified Capabilities

- `ai-assistant`: 代码工具的仓库解析行为（缺省与错误处理）。

## Impact

- 后端：`backend/app/code_tools.py`（_resolve_repo 错误信息与 REPO_PARAM 描述）。
- 无前端改动。
