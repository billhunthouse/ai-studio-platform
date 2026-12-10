# Design

## Context

- 平台后端为 FastAPI + Python，已有统一任务通道 `task_runner`（异步任务必须进任务悬浮窗）。
- `docs/技术方案.md:31` 已把「Prometheus + Grafana」规划为监控方案；`agent_registry_data.py:212` 的内置 Agent 已引用工具名 `k6_bench`，本次落地即为兑现该命名。
- 现有接口测试能发真实请求并有鉴权/断言逻辑，但只能单条调试，无并发与指标。
- 无任何 JMeter / InfluxDB 依赖，也**不引入 Kubernetes**。

## 可行性分析：k6 / Locust / JMeter

| 维度 | **k6（选定）** | Locust | JMeter |
|---|---|---|---|
| 运行时 | Go 单二进制，无依赖 | Python 进程（gevent） | JVM |
| 脚本形态 | JavaScript，**需由可视化配置生成 JS** | Python，可生成 | XML（JMX） |
| 单机并发能力 | **最强**，单进程吃满多核，轻松上万 VU | 受 GIL 限制，需多进程 | 强但内存开销大 |
| 分布式 | 无内建；但支持 `--execution-segment` 切分 VU 区间，**可自行跨机分片且无需 K8s** | 原生 master/worker | 原生 master/slave |
| 指标出口 | **原生 `--out experimental-prometheus-rw`**、`--summary-export`、REST API 实时流 | Web/JSON stats、事件钩子 | Backend Listener → InfluxDB |
| 部署体积 | 最轻（单二进制） | 需 Python 环境 | 需 JDK |
| 扩展方式 | xk6 需重编译 | Python 包 | JAR 插件 |
| 与本平台栈契合 | 中：需维护 JS 生成器；指标链路最顺 | 高：同语言 | 低 |

**结论：按用户决策采用 k6，不引入 K8s。**

需要正视的代价：本平台后端是 Python，而 k6 脚本是 JavaScript，因此必须维护一个**配置 → JS 脚本生成器**。这是选择 k6 相对 Locust 的主要成本，换来的是单机吞吐与「单二进制零依赖」的部署便利。收益与代价在实施时必须一起评估：生成器一旦膨胀，应优先收敛能力而不是让模板逻辑散落。

**为什么 k6 不依赖 K8s 也能做分布式**：k6 提供 `--execution-segment <start>:<length>`，可把一次压测的 VU 区间切给多个 k6 实例。二期跨机时，由平台向各施压机下发同脚本 + 不同 segment + `--summary-export` 路径，平台侧合并结果，与 TestHub 的拉模式 Agent 思路一致，全程不需要 Kubernetes。

**未选 Locust 的原因**：分发与扩展依赖 Python 环境，跨机 Agent 需额外维护虚拟环境；且单机吞吐明显低于 k6。

**未选 JMeter 的原因**：需要 JVM 与 XML 往返，部署与脚本生成都更重。

## Prometheus 与 Grafana 的定位

**Prometheus：采用，作为指标存储与历史查询。**

- k6 原生支持 remote-write：`--out experimental-prometheus-rw`。Prometheus 需以 `--web.enable-remote-write-receiver` 启动。
- 相比 Locust 的「平台暴露端点被拉取」，remote-write 是**推模式**，数据落入更及时（秒级），对短时压测更友好。
- 历史指标通过 PromQL `query_range` 查询，前端自绘图表。

**Grafana：采用，但仅作外链看板，不内嵌。**

- 内嵌 iframe 需要开启匿名访问或代理鉴权，等于在平台外再开一个鉴权面；且 Grafana UI 与平台自有设计系统割裂。
- 执行详情提供「在 Grafana 中查看」外链，dashboard 地址可配置；平台内图表自绘（项目无图表库，用 SVG，与现有 `Bars`/`Progress` 同一视觉语言）。

**双通道指标（关键决策）**

- **实时**：平台按秒增量读取 k6 的 `--out json` 指标流，聚合后由 `executions/{id}/metrics` 秒级返回。这条通道不依赖 Prometheus。
- **历史**：执行结束时把聚合序列按步长降采样（最多 300 点）与终态汇总一起落库，历史回看直接读平台存储，**不依赖 Prometheus 是否部署**。
- **Prometheus 的角色**：仅在配置了 `PERF_PROMETHEUS_URL` 时额外启用 `--out experimental-prometheus-rw`，把原始采样推给 Prometheus，供长期留存与跨执行分析/外部看板使用；本期不实现 PromQL 查询。
- **未部署 Prometheus 时**：实时与历史都照常可用，页面明示「长期留存与跨执行对比需接入 Prometheus」。

## Goals / Non-Goals

**Goals**

- 一期以最小基础设施（k6 二进制 + 可选 Prometheus）跑通「配置 → 执行 → 实时看 → 报告 → SLA」闭环。
- 引擎可替换：k6 只是 `PerfEngine` 的第一个实现。

**Non-Goals（设计层）**

- 不做跨机分布式（二期），不引入 Kubernetes。
- 不把 Grafana 作为必要条件，无 Grafana 时功能完整（仅少一个外链）。

## Decisions

### D1 场景配置 → 生成 k6 JS 脚本，而不是让用户写 JS

**选择**：场景以 JSON 配置存储（线程模型 + 有序步骤 + 提取器 + 断言 + 数据集），执行时生成临时 `script.js` 到执行目录，再以子进程启动。

**生成映射**：

| 场景配置 | k6 脚本元素 |
|---|---|
| 并发/时长/ramp-up | `options.scenarios[].executor` = `constant-vus` 或 `ramping-vus` |
| 有序步骤 | `default` 函数内顺序调用，`http.get/post/...` |
| 变量提取 | `res.json()/res.headers` + 正则，存入 VU 级上下文对象 |
| 断言 | `check(res, { ... })`，失败自动计入 `checks` 指标 |
| 思考时间 | `sleep(n)` |
| SLA | `options.thresholds`（原生支持，如 `p(95)<500`） |
| CSV 数据集 | 执行目录内的 CSV + `SharedArray` + 内联轻量 CSV 解析函数 |

**理由**：用户不写代码，但产物仍是标准 k6 脚本，排障时可直接查看与 `k6 run` 本地复现。`${var}` 在生成期转为 VU 上下文查表，不做字符串拼接求值，避免注入。

**备选**：让用户直接写 JS → 否决，违背「配置化」定位，也失去统一断言/提取能力。

### D2 执行：k6 子进程 + 增量读取指标流 + summary 兜底

**选择**：每次执行以 `k6 run script.js --address 127.0.0.1:<port> --summary-export summary.json --out json=metrics.jsonl` 启动；后端按秒增量读取 `metrics.jsonl`（每行一个采样点）聚合成实时指标；结束后读取 `summary.json` 落库；到时长或用户停止时发 SIGINT 让 k6 正常收尾，超时才 SIGKILL。

**理由**：k6 的 `--out json` 产物格式跨版本稳定、可增量读取，且无需额外查询协议；`--summary-export` 提供确定性终态数据，不依赖 Prometheus 是否可用。`--address` 保留用于进程存活探测。

**备选**：轮询 k6 REST 接口 `/v1/metrics` → 否决，该接口的返回结构在版本间有差异，且没有比读流更省的成本。

### D3 指标双通道

见上文。实时看 k6 指标流的内存聚合，历史看 Prometheus；无 Prometheus 时明确降级。

### D4 SLA：k6 threshold 与后端判定双写，以后端为准

**选择**：生成的脚本把 SLA 写成 `options.thresholds`，让 k6 在运行结束时就给出原生通过/失败；平台再用同一套阈值在后端独立计算三档结论（达标/有风险/不达标），两者不一致时以后端为准并记录差异。

**理由**：k6 threshold 是压测从业者熟悉的标准语义，写进脚本便于本地复现；后端独立计算保证平台结论不受脚本被手改影响，也与平台其他模块「判定归代码」的原则一致。

### D5 就绪检查前置拦截

**选择**：启动前检查 k6 可用（版本可读）、目标可达且非回环、并发与持续时长在约束内、ramp-up ≤ 持续时长；不通过即拒绝启动并给出可操作提示。

**理由**：压测误伤是真实风险（目标写成 `localhost` 时压的其实是平台自己）。拦截比事后告警有效。

### D6 CSV 数据集随执行目录下发

**选择**：执行前把场景绑定的 CSV 复制到执行目录，脚本用 `SharedArray` 读取，CSV 解析以内联的轻量函数实现（不依赖外网 jslib），按 VU 迭代取行。

**理由**：k6 无内置 CSV 解析；依赖 `https://jslib.k6.io/...` 会让执行依赖外网，不可接受。

## Risks / Trade-offs

- **[JS 生成器是新增维护面，逻辑易膨胀]** → 生成器只覆盖配置能表达的能力；超出范围的能力不硬塞模板，而是先在配置模型里补字段；生成结果固定格式，配单元测试对同一配置的生成产物做快照断言。
- **[k6 版本升级导致脚本或汇总格式变化]** → 生成器只用稳定的 `k6/http`、`k6`、`k6/execution` 核心 API；`--summary-export` 的结构在 0.x（值嵌在 `values`）与 1.x（值平铺）之间确有差异，取值统一走 `sla._metric_values` 兼容两种格式，并有对应单测。
- **[Prometheus remote-write 需要额外开启参数，部署容易漏]** → 就绪检查中包含 Prometheus 可达性探测，未配置时在页面明示「历史指标不可用」而非静默失败。
- **[k6 子进程僵尸/端口泄漏]** → 每次执行独立端口与工作目录，进程守卫按执行 ID 回收，结束即清理临时脚本与 CSV。
- **[压测把测试环境打挂]** → 就绪检查 + 授权确认 + 并发上限 + 单次时长上限。

## Migration Plan

- 新增运行依赖：k6 二进制（宿主机或容器内），版本写入部署文档与就绪检查。Prometheus / Grafana 为可选部署件，缺失时功能自动降级。
- 新菜单与路由为纯增量；接口管理新增的「导入到性能测试」入口不影响既有接口操作。
- 回滚：移除新菜单与路由即可，压测数据表独立。

## Open Questions

- k6 版本的固定区间与升级策略：实施时选定并写入部署文档（暂定 0.5x 稳定线）。
- Grafana dashboard 的预置 JSON 是否随仓库提供：可延后到二期，不影响一期功能。
