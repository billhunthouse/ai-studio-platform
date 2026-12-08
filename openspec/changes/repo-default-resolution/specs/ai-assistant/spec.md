# Spec Delta

## ADDED Requirements

### Requirement: 工具仓库解析容错

代码类工具（search_symbol/explain_method/find_api/list_untested_functions/search_source/security_findings 等）的 repoId 参数 SHALL 遵循：省略时使用项目内第一个已就绪的非前端仓库；填写的 repoId 不存在时，SHALL 返回当前项目可用仓库清单（id、名称、角色）并引导使用该清单中的 id 重试，SHALL NOT 仅报「仓库不存在」；项目无已就绪仓库时 SHALL 如实说明并引导到「仓库接入」。

#### Scenario: 猜错仓库名给出可用清单

- **WHEN** 助手调用 search_symbol 时填了不存在的 repoId「backend」
- **THEN** 工具返回当前项目可用仓库清单与重试引导，而非仅「仓库不存在: backend」

#### Scenario: 无可用仓库如实说明

- **WHEN** 项目没有任何已就绪仓库，助手调用代码类工具
- **THEN** 工具返回「项目内没有已就绪仓库」并引导先到「仓库接入」完成克隆
