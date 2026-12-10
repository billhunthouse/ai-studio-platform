# Spec Delta

## ADDED Requirements

### Requirement: API Key 只读鉴权

系统 SHALL 支持在请求头 `X-Api-Key` 携带个人中心签发的 API Key 访问只读接口。启用状态的 Key SHALL 通过鉴权并按签发用户身份生效；不存在或已停用的 Key SHALL 返回 401「API Key 无效或已停用」。使用 API Key 的请求 SHALL NOT 执行任何写操作（非 GET 一律返回 403「API Key 仅支持只读访问」）。每次使用 SHALL 更新 Key 的「最近使用」时间。

#### Scenario: Key 通过鉴权

- **WHEN** 请求头携带启用状态的 API Key 访问只读门禁接口
- **THEN** 正常返回数据，该 Key 的最近使用时间更新

#### Scenario: 停用或伪造 Key

- **WHEN** 请求头携带已停用或不存在的 API Key
- **THEN** 返回 401「API Key 无效或已停用」

#### Scenario: Key 不允许写操作

- **WHEN** 使用 API Key 发起 POST/PUT/DELETE 请求
- **THEN** 返回 403「API Key 仅支持只读访问」
