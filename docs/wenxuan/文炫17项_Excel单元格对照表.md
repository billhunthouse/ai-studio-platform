# 文炫 17 项 · Excel 单元格对照表

源文件：`C:\Users\Administrator\Downloads\平台功能开发明细.xlsx` → sheet `功能明细`

## ⚠ 先看这个：表头与数据错位

| 列 | 表头原文 | 数据实际语义 |
|---|---|---|
| C | 平台入口/页面 | **错位**——实际是「功能说明」。例 `C5` = 支持 DeepSeek、通义千问、硅基流动及其他模型配置 |
| D | 核实说明 | **错位**——实际是「平台入口/页面」。例 `D5` = 配置中心、`D41` = 内网文件传输 |
| F | 开发人 | 有合并单元格，必须展开后判归属（见下表） |

下表按数据真实语义标注，单元格地址可直接在 Excel 里定位。

## 17 项逐条对照

### row5 · 多模型配置

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A5` | AI 智能能力 |
| B 功能明细 | `B5` | 多模型配置 |
| C 功能说明 | `C5` | 支持 DeepSeek、通义千问、硅基流动及其他模型配置 |
| D 平台入口/页面 | `D5` | 配置中心 |
| E 验收标准 | `E5` | 支持连接测试 |
| F 开发人 | `F5` | **文炫** |
| G 日期 | `G5` | 0.5天 |

**状态**：本次真实化

**本轮实现位置**：
```
backend/app/routers/admin.py:58-160（BUILTIN_PROVIDERS / _probe_provider / test_provider / _normalize_untested）
src/pages/admin/Providers.tsx（模型供应商页）
src/pages/admin/ConnectionTest.tsx（连接测试页）
```
**测试证据**：backend/tests/test_feature_model_providers.py 13 项 / src/pages/admin/ConnectionTest.test.tsx 7 项

**对应截图**：`02_全局模型配置_模型供应商.png`、`03_全局模型配置_连接测试.png`

### row6 · AI 智能浏览器模式

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A6` | AI 智能能力 |
| B 功能明细 | `B6` | AI 智能浏览器模式 |
| C 功能说明 | `C6` | AI 理解页面结构，自动规划并完成浏览器测试任务 |
| D 平台入口/页面 | `D6` | 仍然基于PO模式生成测试用例，或者让AI |
| E 验收标准 | `E6` | 基于 Browser-use |
| F 开发人 | `F6` | **文炫** |
| G 日期 | `G6` | 1天- 将weknora结合到现在的项目中 |

**状态**：本次新增

**本轮实现位置**：
```
backend/app/weknora.py（整文件）
backend/app/routers/ai.py:184-216（4 个端点）
backend/app/config.py:38-41（WEKNORA_* 配置）
src/pages/global/WeKnora.tsx
src/api/knowledge.ts:45-58
```
**测试证据**：backend/tests/test_feature_weknora.py 15 项 / src/api/weknora.test.ts 7 项 / src/pages/global/WeKnora.test.tsx 14 项

**对应截图**：`04_WeKnora知识源.png`

> 备注：D6 不是平台入口，而是需求补充说明「仍然基于PO模式生成测试用例，或者让AI」；真正的落地依据是 G6「将weknora结合到现在的项目中」与 E6「基于 Browser-use」。本轮按 G6 口径接入 WeKnora 知识源。

### row27 · Android 设备管理

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A27` | APP 自动化测试 |
| B 功能明细 | `B27` | Android 设备管理 |
| C 功能说明 | `C27` | （空） |
| D 平台入口/页面 | `D27` | APP 设备管理 |
| E 验收标准 | `E27` | （空） |
| F 开发人 | `F27` | **文炫** |
| G 日期 | `G27` | 2-3天，2026/12/10 -2026/12/14 |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/app_devices.py（ensure_device_catalog / _defaults）
backend/app/routers/testing.py:3524（GET /app/devices）
```
**测试证据**：backend/tests/test_app_devices_sync.py（既有）

**对应截图**：`06_Android设备管理.png`

### row28 · ADB 集成

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A28` | APP 自动化测试 |
| B 功能明细 | `B28` | ADB 集成 |
| C 功能说明 | `C28` | 自动发现设备、连接远程设备并查询设备信息 |
| D 平台入口/页面 | `D28` | 设备管理 |
| E 验收标准 | `E28` | 支持 ADB |
| F 开发人 | `F28` | **文炫** |
| G 日期 | `G28` | 2-3天，2026/12/10 -2026/12/14 |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/app_devices.py:_adb_binary()（adb 发现 + Android SDK 回退）
backend/app/routers/testing.py（设备 toggle / release）
```
**测试证据**：backend/tests/test_app_devices_sync.py::test_adb_binary_falls_back_to_android_sdk（既有）

**对应截图**：`06_Android设备管理.png`

### row29 · APP 测试报告

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A29` | APP 自动化测试 |
| B 功能明细 | `B29` | APP 测试报告 |
| C 功能说明 | `C29` | 异步执行测试并生成进度、通过率和 Allure 报告 |
| D 平台入口/页面 | `D29` | 执行记录/报告管理 |
| E 验收标准 | `E29` | （空） |
| F 开发人 | `F29` | **文炫** |
| G 日期 | `G29` | 2-3天，2026/12/10 -2026/12/14 |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/routers/app_runner.py（/runs/start、/runs/{run_id}/events、/media/{run_id}/{name}）
backend/app/app_executor.py、app_media.py
```
**测试证据**：backend/tests/test_app_executor.py、test_app_duplicate_run.py（既有）

**对应截图**：`07_APP自动化用例.png`

### row30 · 测试计划

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A30` | 测试执行与报告 |
| B 功能明细 | `B30` | 测试计划 |
| C 功能说明 | `C30` | 创建测试计划并关联项目、版本和测试用例 |
| D 平台入口/页面 | `D30` | 测试计划 |
| E 验收标准 | `E30` | 支持计划管理 |
| F 开发人 | `F30` | **文炫** |
| G 日期 | `G30` | 2-3天，2026/12/10 -2026/12/12 |

**状态**：平台已有（形态差异）

**本轮实现位置**：
```
backend/app/regression_plan.py（build_plan / batch_case_preview / start_batch）
backend/app/routers/prd.py
src/pages/project/RequirementRegressionPlan.tsx
```
**测试证据**：后端既有回归计划测试；本轮代码核对

**对应截图**：`08_测试用例列表.png`

### row31 · 手动与自动执行

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A31` | 测试执行与报告 |
| B 功能明细 | `B31` | 手动与自动执行 |
| C 功能说明 | `C31` | 执行手动测试和自动化测试并记录结果 |
| D 平台入口/页面 | `D31` | 执行管理 |
| E 验收标准 | `E31` | 支持实时记录 |
| F 开发人 | `F31` | **文炫** |
| G 日期 | `G31` | 2-3天，2026/12/10 -2026/12/12 |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/case_runner.py
backend/app/routers/test_runs.py（/run、/runs、/runs/{run_id}）
src/pages/project/CaseList.tsx
```
**测试证据**：backend/tests/test_test_runner.py、test_case_runner_review.py（既有）

**对应截图**：`08_测试用例列表.png`

### row32 · 数据看板

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A32` | 测试执行与报告 |
| B 功能明细 | `B32` | 数据看板 |
| C 功能说明 | `C32` | 展示测试执行、通过率和统计数据 |
| D 平台入口/页面 | `D32` | 数据看板 |
| E 验收标准 | `E32` | 支持 ECharts 可视化 |
| F 开发人 | `F32` | **文炫** |
| G 日期 | `G32` | 2-3天，2026/12/10 -2026/12/12 |

**状态**：本次真实化

**本轮实现位置**：
```
backend/app/routers/core.py:75-129（dashboard 现算）
src/pages/global/Dashboard.tsx（STAT_TIPS 口径）
```
**测试证据**：backend/tests/test_feature_dashboard_real.py 13 项 / src/pages/global/Dashboard.test.tsx 10 项

**对应截图**：`01_工作台_数据看板.png`

### row33 · Allure 报告

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A33` | 测试执行与报告 |
| B 功能明细 | `B33` | Allure 报告 |
| C 功能说明 | `C33` | 生成专业的 Allure 测试报告 |
| D 平台入口/页面 | `D33` | 报告管理 |
| E 验收标准 | `E33` | 支持报告查看 |
| F 开发人 | `F33` | **文炫** |
| G 日期 | `G33` | 2-3天，2026/12/10 -2026/12/12 |

**状态**：平台已有（形态差异）

**本轮实现位置**：
```
backend/app/routers/testing.py:/api-reports、/api-reports/{id}/ai-analysis
src/pages/project/ApiReports.tsx
```
**测试证据**：backend/tests/test_failure_cluster.py、test_api.py（既有）

**对应截图**：`10_接口执行报告.png`

### row34 · 性能脚本编排

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A34` | 性能测试与监控 |
| B 功能明细 | `B34` | 性能脚本编排 |
| C 功能说明 | `C34` | 创建和编排 JMeter 性能测试脚本 |
| D 平台入口/页面 | `D34` | 性能测试 |
| E 验收标准 | `E34` | 支持脚本构建 |
| F 开发人 | `F34` | **文炫** |
| G 日期 | `G34` | （空） |

**状态**：平台已有（形态差异）

**本轮实现位置**：
```
backend/app/perf/k6_script.py（脚本生成）
backend/app/perf/models.py（SCENARIOS/DEFAULT_THREAD/DEFAULT_SLA）
backend/app/routers/performance.py:/scenarios CRUD + /duplicate + /import-apis
```
**测试证据**：backend/tests/test_perf_engine.py、test_perf_api.py（既有）

**对应截图**：`09_性能测试概览.png`

### row35 · 压测节点

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A35` | 性能测试与监控 |
| B 功能明细 | `B35` | 压测节点 |
| C 功能说明 | `C35` | 管理执行性能测试的节点资源 |
| D 平台入口/页面 | `D35` | 压测节点 |
| E 验收标准 | `E35` | 支持节点管理 |
| F 开发人 | `F35` | **文炫** |
| G 日期 | `G35` | （空） |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/routers/app_nodes.py（/nodes、/nodes/pair-codes、/nodes/pair、heartbeat、commands）
backend/app/app_nodes.py
```
**测试证据**：backend/tests/test_execution_nodes.py（既有）

**对应截图**：`09_性能测试概览.png`

### row36 · 实时性能报告

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A36` | 性能测试与监控 |
| B 功能明细 | `B36` | 实时性能报告 |
| C 功能说明 | `C36` | 查看性能测试实时报告和执行结果 |
| D 平台入口/页面 | `D36` | 实时报告 |
| E 验收标准 | `E36` | 与 InfluxDB 集成 |
| F 开发人 | `F36` | **文炫** |
| G 日期 | `G36` | （空） |

**状态**：平台已有（形态差异）

**本轮实现位置**：
```
backend/app/perf/runner.py:live_metrics（运行中内存聚合 / 结束降采样）
backend/app/routers/performance.py:/executions/{id}/metrics
src/pages/project/performance/ExecutionReport.tsx
```
**测试证据**：backend/tests/test_perf_runner.py（既有，4 项在 Windows 下与原版同样失败）

**对应截图**：`09_性能测试概览.png`

### row37 · 请求性能监控

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A37` | 性能测试与监控 |
| B 功能明细 | `B37` | 请求性能监控 |
| C 功能说明 | `C37` | 记录响应时间、状态码、慢请求和错误率 |
| D 平台入口/页面 | `D37` | 监控中心/性能统计 |
| E 验收标准 | `E37` | 支持性能聚合 |
| F 开发人 | `F37` | **文炫** |
| G 日期 | `G37` | （空） |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/routers/testing.py（接口执行 elapsedMs/status 记录）
backend/app/perf/metrics.py（p95 / 错误率 / TPS 聚合）
```
**测试证据**：backend/tests/test_perf_engine.py、test_api.py（既有）

**对应截图**：`09_性能测试概览.png`

### row38 · 多平台通知

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A38` | 通知与运维工具 |
| B 功能明细 | `B38` | 多平台通知 |
| C 功能说明 | `C38` | 支持飞书、企业微信、钉钉和通用 Webhook |
| D 平台入口/页面 | `D38` | 通知配置 |
| E 验收标准 | `E38` | 支持多机器人 |
| F 开发人 | `F38` | **文炫** |
| G 日期 | `G38` | （空） |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/webhooks.py（CHANNEL_TYPES 4 类 / EVENTS 6 类 / send / dispatch / retry）
backend/app/routers/admin.py:220-295（channels CRUD + test + toggle + deliveries）
```
**测试证据**：backend/tests/test_unified_notifications.py 5 项（本轮复跑全绿）

**对应截图**：`11_通知配置.png`

### row39 · 消息模板

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A39` | 通知与运维工具 |
| B 功能明细 | `B39` | 消息模板 |
| C 功能说明 | `C39` | 支持 Markdown、HTML、纯文本模板和变量替换 |
| D 平台入口/页面 | `D39` | 通知配置 |
| E 验收标准 | `E39` | 支持业务类型关联 |
| F 开发人 | `F39` | **文炫** |
| G 日期 | `G39` | （空） |

**状态**：平台已有（形态差异）

**本轮实现位置**：
```
backend/app/webhooks.py:_message（按事件/渠道拼装）、_deliver
```
**测试证据**：backend/tests/test_unified_notifications.py（断言 msg_type 与正文）

**对应截图**：`11_通知配置.png`

### row40 · 日志查询

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A40` | 通知与运维工具 |
| B 功能明细 | `B40` | 日志查询 |
| C 功能说明 | `C40` | 查询平台运行日志和运维信息 |
| D 平台入口/页面 | `D40` | 日志查询 |
| E 验收标准 | `E40` | 运维工具 |
| F 开发人 | `F40` | **文炫** |
| G 日期 | `G40` | （空） |

**状态**：平台已有

**本轮实现位置**：
```
backend/app/routers/testing.py:2024（/api-defs/logs/tail）
backend/app/audit.py（审计中间件）
backend/app/routers/admin.py:297-305（/admin/audits）
src/pages/admin/AuditLog.tsx
```
**测试证据**：backend/tests/test_security.py（审计相关，既有）

**对应截图**：`12_审计日志.png`

### row41 · 内网文件传输

| 列 | 单元格 | 内容 |
|---|---|---|
| A 功能模块 | `A41` | 通知与运维工具 |
| B 功能明细 | `B41` | 内网文件传输 |
| C 功能说明 | `C41` | 在平台中进行短期文件共享和传输 |
| D 平台入口/页面 | `D41` | 内网文件传输 |
| E 验收标准 | `E41` | 运行目录已持久化 |
| F 开发人 | `F41` | **文炫** |
| G 日期 | `G41` | （空） |

**状态**：本次新增

**本轮实现位置**：
```
backend/app/fileshare.py（整文件）
backend/app/routers/core.py:132-177（4 个端点）
src/pages/global/FileShare.tsx
src/api/fileshare.ts
```
**测试证据**：backend/tests/test_feature_fileshare.py 19 项 / src/api/fileshare.test.ts 8 项 / src/pages/global/FileShare.test.tsx 12 项

**对应截图**：`05_内网文件传输.png`

## 合并单元格清单（F 列归属依据）

| 区域 | 值 | 说明 |
|---|---|---|
| `F10:F14` | 文瑞 | 其他开发人 |
| `F15:F20` | 刘同学 | 其他开发人 |
| `F21:F26` | 刘同学 | 其他开发人 |
| `F27:F29` | 文炫 | **本次范围** |
| `F30:F33` | 文炫 | **本次范围** |
| `F34:F37` | 文炫 | **本次范围** |
| `F38:F41` | 文炫 | **本次范围** |
| `F42:F45` |  | 其他开发人 |
| `G2:G3` | 2-3天，2026/12/10 -2026/12/12 |  |
| `G10:G14` | 2-3天，2026/12/12 -2026/12/15 |  |
| `G15:G20` | 2-3天，2026/12/12 -2026/12/15 |  |
| `G21:G26` | 2-3天，2026/12/12 -2026/12/15 |  |
| `G27:G29` | 2-3天，2026/12/10 -2026/12/14 |  |
| `G30:G33` | 2-3天，2026/12/10 -2026/12/12 |  |
| `G46:G48` | 在测试平台中， 增加和禅道的关联， 缺陷管理模块， 只展示概览信息， 点击bug详情， 跳转到禅道系统中 |  |