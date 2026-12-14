# Spec Delta

## ADDED Requirements

### Requirement: MySQL 数据库校验方言

当项目环境的数据库连接使用 MySQL 时，系统 SHALL 使用 MySQL 驱动执行只读数据库校验，并使用当前数据库的 `information_schema` 读取列、使用 `LIKE` 进行模糊匹配、使用 MySQL 兼容的只读事务与超时语法。PostgreSQL 环境 SHALL 保持现有 `psycopg` 行为不变；不支持的数据库协议 SHALL 返回明确错误，不得静默跳过校验。

#### Scenario: MySQL 列表分页校验

- **WHEN** 环境数据库为 MySQL，一条列表接口用例使用 `{{soft_delete}}`、`{{order_by}}`、`{{query_filters}}` 与分页占位符执行数据库校验
- **THEN** 系统用 MySQL 方言解析占位符并执行只读查询，返回列、行数与一致性断言结果

#### Scenario: MySQL 模糊过滤

- **WHEN** 环境数据库为 MySQL，列表请求带有名称关键字，数据库校验生成 `{{query_filters}}`
- **THEN** 系统使用 `LIKE` 生成名称过滤条件，查询成功并参与数量/逐行一致性判断

#### Scenario: PostgreSQL 校验保持不变

- **WHEN** 环境数据库为 PostgreSQL，既有用例执行数据库校验
- **THEN** 系统继续使用原有 `psycopg` 连接、`ILIKE` 与 PostgreSQL 只读事务行为，结果口径不变

#### Scenario: 不支持的数据库协议

- **WHEN** 数据库连接使用既不是 PostgreSQL 也不是 MySQL 的协议
- **THEN** 系统返回“不支持的数据库协议”及连接协议类型，不把校验当作通过
