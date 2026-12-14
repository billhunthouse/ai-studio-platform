## Context

- 接口台账存于 `apiDefs` JSONB，已有 `module`、`service`、`sources`、`fieldSources`。
- exact 去重由 `api_assets.endpoint_key` 完成；合并使用字段优先级与 `lockedFields`。
- 代码扫描同步会把 `module` 按 `CODE_SCAN` 优先级写回，因此不能直接用 `module` 作为人工目录。

## Decisions

### 1. 目录模型

- 新增 `catalogPath`，格式 `业务域/模块`，默认回填为 `module`。
- 目录树读取 `catalogPath`；`service` 仅作为筛选和来源徽标。
- 目录重命名为人工操作，更新匹配前缀的所有接口，并写 `fieldSources.catalogPath = HUMAN`。
- 目标目录已存在时默认合并，返回更新数量。

### 2. 目录展示

- 左侧树：最多两级（业务域 → 模块）；单段目录按一级展示。
- 右侧列表默认按路径资源分组、方法顺序（GET/POST/PUT/PATCH/DELETE）排序；顶部保留服务筛选与来源筛选。
- 目录项显示接口数；选中父目录包含子目录接口。

### 3. 疑似重复识别

不改变 exact 自动合并，只生成候选：

- 方法相同；
- 路径归一后比较：
  - 具体数字段视为参数段；
  - 去掉常见前缀 `api`、`gateway`、`v1/v2/...` 后比较；
  - 比较结果相同或相似度达到阈值。
- 返回分组，包含接口 id、路径、摘要、来源；前端人工确认后合并。

### 4. 合并重复

- 目标接口保留；来源证据合并到目标；
- 被合并接口路径写入目标 `aliases`；
- 被合并接口标记 `mergedInto` 并从接口列表隐藏；
- 不删除原始记录，保留审计与来源。

## Risks

- 前缀/数字归一可能产生疑似重复误报：只作为候选，必须人工确认。
- 目录重命名是批量操作：接口量大时需要事务/幂等，当前 JSONB store 逐条写回。
- 历史接口没有 `catalogPath`：读取时自动回填并持久化。
