# Spec Delta

## ADDED Requirements

### Requirement: 回复产物下载导出

助手回复中的结构化产物 SHALL 提供下载：Markdown 表格提供「导出 CSV」，代码块提供「下载文件」（按代码块语言确定扩展名）。下载文件名 SHALL 含时间戳，内容为当前消息中的对应产物原文。

#### Scenario: 导出表格

- **WHEN** 助手回复包含 Markdown 表格，用户点击表格的「导出 CSV」
- **THEN** 下载该表格的 CSV 文件，内容与表格一致

#### Scenario: 下载代码块

- **WHEN** 助手回复包含代码块，用户点击「下载」
- **THEN** 下载代码内容为文件（扩展名按语言，如 .py/.ts/.yaml）
