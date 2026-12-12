# feat: 文炫 24 项功能（含 4 项补壳 + main 合并 + 13 个缺陷修复）

## 背景

Excel `平台功能开发明细.xlsx` → sheet `功能明细`：

- **F 列 = 文炫** 的 17 项（row05 / row06 / row27-41）
- 后追加的 **7 项空白**（row42-48），用户明确「没填的空白的都交给文炫来做」

合计 **24 项**。基线 `main` @ `1f2b7b9`，本分支已合并 `main` @ `f1b3c30`。

> ⚠ 源表表头与数据错位：表头 `C1` 写「平台入口/页面」但 C 列实际是功能说明；`D1` 写「核实说明」但 D 列实际是平台入口。本 PR 按数据真实语义处理。

## 改动范围

### 一、15 项真实实现

| Excel 行 | 功能 | 改动 |
|---|---|---|
| row05 | 多模型配置 | 内置供应商幂等补齐通义千问/硅基流动；连接测试走真实 `GET {baseUrl}/models`；合并 main 后改用 `provider_health.probe`（credentials 加密 + apiKey 脱敏 + httpStatus/lastError） |
| row06 | WeKnora 结合 | 新增 `weknora.py` + 4 端点（status / knowledge-bases / search / sync）；前端 `/weknora` 页 |
| row32 | 数据看板 | `core.py::dashboard` 从 store + 关系库实时聚合，去掉 486 / 92.4% / 12.8M 假数 |
| row33 | **Allure 报告** | 新增 `allure_report.py`：产出 Allure 标准结果目录（result.json / container / environment.properties / categories.json）+ `allure generate` 静态站点 + zip；4 个端点；`test_runner` 加 `--alluredir` |
| row35 | **压测节点** | 新增 `perf/nodes.py`：接入码一次性 + 令牌 SHA-256 + 心跳 45s TTL + 按 maxVus 加权分片 + 按样本数加权合并分位数；10 个端点 + 前端 PerfNodes 页 |
| row37 | **请求性能监控** | 新增 `request_metrics.py`：ASGI 中间件按路由模板采集 /api 请求，滚动 2000 条，按窗口现算 P50/P95/P99/错误率/慢请求；4 个端点 + 前端 RequestMonitor 页 |
| row39 | **消息模板** | `webhooks.py` 加 TEMPLATES 集合 + 9 个内置模板（6 事件 × 4 渠道）+ `safe_substitute` 渲染；6 个 CRUD/预览/重置端点 + 前端 MessageTemplates 页 |
| row41 | 内网文件传输 | 新增 `fileshare.py` + 4 端点（上传/列表/下载/删除）；前端 `/fileshare` 页 |
| row42 | 知识库管理 | 新增 `kb.py` + `routers/ai.py` 知识库端点；合并 main 后接入 `knowledge_search`（Qdrant 向量 + RRF 融合 + rerank）与 `knowledge_indexing`（租约任务 + 原子发布） |
| row43 | 代码仓库 | 新增 `repos.py` + 8 端点（CRUD / clone / sync / onboard / import-runs） |
| row44 | 代码图谱 | `callgraph.py` 语言判定改为按主源码量 + 排除临时目录；新增 `trace_models.py` / `trace_search.py` |
| row45 | MCP 与 Skills | `skillmd.py` / `skill_executor.py` / `mcp_config.py` + skill_hub 14 端点 + mcp_market 12 端点；合并 main 后接入 `skills/registry.py`（34 个 Skill） |
| row46 | 缺陷看板 | `zentao.py` 双通道（REST + SSH→MySQL），SQL 用 base64 传输绕引号嵌套；`defects.py` 聚合端点 |
| row47 | 缺陷管理 | `defect_service.py` 状态机 + SLA + 两阶段草稿；`defects.py` 全套端点 |
| row48 | 质量数字人 | `agent_registry.py` + `agent_registry_data.py`（10 个 Agent / 30 个 Skill）+ `agent_tools.py`；合并 main 后接入 `quality/`（33 技能 + engine）与 `runtime/`（20 文件） |

### 二、9 项平台已有（本轮核对 + 出证据，未改代码）

row27/28/29/30/31/34/36/38/40 —— 逐项核实实现位置并写入证据表。

其中 3 项存在**形态差异**（已在证据表标注）：

- row34 性能脚本引擎是 k6，非 JMeter `.jmx`
- row36 实时性能指标存平台自有 store，未接 InfluxDB
- row30 测试计划形态是「需求回归计划」，无独立计划实体

### 三、合并 main（commit `265ccf7`）

并入 main 的 73 个新模块，补齐 row42/45/48 的后端能力：

| 模块 | 内容 |
|---|---|
| `knowledge_search.py` | Qdrant 向量 + 词面 RRF 融合 + 模型 rerank + sha256 防陈旧 |
| `knowledge_indexing.py` / `knowledge_jobs.py` | 租约式索引任务 + 源哈希校验 + 原子发布 + 失败清理 |
| `quality/` | 33 个质量技能（SKILL.md + cases.json + schema）+ engine.py 规则引擎 + 10 个评审角色 |
| `runtime/` | 20 文件 Agent 运行时：沙箱 / 工具 / 评测 / 恢复 / 任务投影 / model_gateway |
| `testcase_design/` / `skills/registry.py` / `workflow_engine.py` | 用例设计流水线 + 34 个 Skill 注册表 + 工作流引擎 |

**冲突处理**（6 个文件，全部取并集）：

| 文件 | 处理 |
|---|---|
| `config.py` | 保留 WeKnora + 禅道 19 项，追加 `quality_*` 5 项 |
| `routers/admin.py` | 采用 main 的 `provider_health.probe`/`public_provider`，保留 `_ensure_builtin_providers`，删除被取代的死代码，补回 row39 模板 5 端点 |
| `routers/ai.py` | WeKnora 4 端点 + 知识库索引端点并存 |
| `routers/core.py` | 保留真实统计口径，追加 `canReadCodexQuota` |
| `config/menu.ts` | 禅道缺陷看板 + 质量工作台 9 tab |
| `pages/admin/ConnectionTest.tsx` | 采用 main 的 `httpStatus` + `lastError` 展示 |

### 四、13 个真实缺陷修复

| # | 文件 | 缺陷 | 后果 |
|---|---|---|---|
| 1 | `routers/admin.py` | 丢失 `import random` | `/admin/health/check` 500 |
| 2 | `fileshare.py` | 相对导入越界 `from ..config` | `/api/v1/fileshare` 线上 500 |
| 3 | `routers/admin.py` | 种子供应商显示假的「正常 320/410/280ms」 | 「支持连接测试」验收为假 |
| 4 | `auth.py` + `store/auth.tsx` | StrictMode 双跑 → 并发 refresh 抢 token | 整页刷新后 admin 页被重定向 |
| 5 | `vite.config.ts` | watch 监听 `backend/`，EBUSY | vite 进程崩溃 |
| 6 | `routers/core.py` + `Dashboard.tsx` | 统计卡硬编码假环比 +18% / -24% | 与真实口径矛盾 |
| 7 | `fix_trace_tables.py` + `callgraph.py` | 生产库缺 10 张 `trace_*` 表；语言误判 | 图谱扫描报 `relation "trace_apis" does not exist`，2465 方法缩水成 19 |
| 8 | 禅道容器 | 22.3→22.6 后登录完全不可用 | `zt_group` 缺 `devopsSpace` 列 → `authorize()` 抛 SQLSTATE[42S22]；缺 55 张 `ops_*` 表 → 缺陷详情页 200 但 body 空；zin 把 `common.ui.js` 包进 IIFE → `safeSubmit` 抛 ReferenceError |
| 9 | `allure_report.py`（新增） | row33 原为空壳 | 全后端搜 `allure` 零命中 |
| 10 | `perf/nodes.py`（新增） | row35 原为空壳 | `app_nodes` 是 App 设备节点，压测只在本机单进程跑 |
| 11 | `request_metrics.py`（新增） | row37 原为空壳 | 平台自身无耗时采集中间件 |
| 12 | `webhooks.py`（改造） | row39 原为空壳 | 文案硬编码，无模板实体 |
| 13 | 合并 main（`265ccf7`） | row42 只有 bigram 词面匹配 | 无向量、无 rerank、Skills 仅 10 个 |

## 测试

### 后端 pytest

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

- 全量：**907 passed / 50 failed**
- 我方 feature 测试文件：**321 passed**（新增 JMeter 27 + Influx 25 + 测试计划 28）
- 50 项失败与 main 单分支逐项对照后**新增 0 / 修复 0**，全部是 main 自带的 Windows 环境问题（`/opt/app` Linux 路径、`WinError 10038` 套接字、LFS 证据文件缺失）

### 前端 vitest + tsc

```powershell
node_modules\vitest\vitest.mjs run    # 214 passed / 21 文件
node_modules\typescript\bin\tsc --noEmit   # exit 0
```

### 线上验收

- 路由数 417 → **489**
- Allure：320 条用例 → 3.15MB 站点 / 1194KB zip
- 压测节点：全链路（接入码 → 心跳 600→800 → 1200VU 封顶 800 → 命令回传 → 合并 P95=180ms）
- 请求性能：采集 43 条 22 路由，400 请求记 100% 错误率，同接口不同 ID 合并为模板路由
- 消息模板：9 模板 / 6 事件 / 4 渠道，企微走 markdown、邮件独立主题
- 质量中枢：34 个 Skill ready、33 个质量技能可用、10 个评审角色
- 禅道：22.6 登录可用，8 条真实缺陷

## 交付物

- 报告：http://118.25.47.133/wenxuan/
- 证据表：`文炫24项验收证据表.xlsx`（24 行 + 13 条记录）
- 交付包：`文炫24项交付包.zip`（5.81MB / 33 文件）

## 合并提示

本分支 ahead 8 / behind 0（main 已完全并入）。冲突已在分支内解决，可 fast-forward 或 squash 合入。

## 三项口径差异已补齐

| 行 | 原差异 | 补齐方案 | 验证 |
|---|---|---|---|
| row34 | 只有 k6 | 新增 JMeter 5.6.3 .jmx 生成 + 2 个导出端点（k6 保留） | 真实 jmeter -n -t 跑通 14 采样全成功、P50=5ms |
| row36 | 只存自有 store | 新增 InfluxDB 2.x 集成 + 5 端点 + runner 每 2 秒写快照（自有 store 保留） | 实测 P50=4ms/P95=185ms/错误率 16.7% |
| row30 | 只有需求回归计划 | 新增独立测试计划实体（CRUD/状态机/进度/版本聚合，8 端点） | 实测进度 75%、通过率 66.7% |

**当前 24 项全部有真实后端实现与证据，无遗留空壳或口径差异。**