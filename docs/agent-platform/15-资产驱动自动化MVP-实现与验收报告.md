# 资产驱动自动化 MVP：实现与验收报告

## 0. 文档控制

| 项目 | 内容 |
|---|---|
| 报告编号 | AI-STUDIO-AUTO-MVP-20261212-01 |
| 报告版本 | 1.0 |
| 报告日期 / 执行周期 | 2026-12-12 |
| 密级 / 分发 | 内部；原始证据含隔离合成账户信息，仅限授权开发与评审人员 |
| 平台基线 | `f1b3c3082f766ec216c5d1cff3f94b912b218369` + 当前未提交工作树 |
| 被测应用源码 | 尚品汇 `9d03ee3e95b2f9e2b1fe41cc95792afc0fbe1d50`，隔离副本构建 |
| 规格 | `openspec/changes/asset-backed-automation-mvp/` |
| 编制 | ZCode 开发与测试代理 |
| 技术评审 | JEV 任务级授权代理 APPROVE；不追认早期流程偏差 |
| 产品 / 运维发布审批 | 未申请；本报告不授权生产发布 |
| 参考来源 | `AI_Studio/自动化任务建设.md`、用户补充要求、现有源码、Runtime/JUnit/模型 trace |

修订记录：v1 首次交付限定订单查询/详情工程闭环。原验收契约 v1 的三个传输类型错误被保留为失败；v2 依据执行前 fixture 与固定源码序列化约定修正，未删除断言或降低比较强度。

**发布建议：Conditional Go——仅允许在隔离本地环境受控试用本次订单 MVP；不是全平台或生产就绪结论。**

## 1. 执行摘要

本次不增加专业 Agent 集群，不迁移到 TypeScript Playwright Test，不执行支付、发货、真实通知，不修改原目标源码工作树或原业务数据库。

已形成真实链路：

```text
固定 Git 源码
→ TypeScript AST + Vue 模板结构提取
→ 6 个版本化 PO / API Object / Business Object
→ 明确授权的合成用例与独立 Oracle
→ 自然语言动作的受限模型匹配 / 固定 intent
→ 严格 Test IR
→ 确定性 Python / Pytest 脚本
→ 冻结清单审批
→ 现有 LangGraph / Worker / Docker / Playwright
→ 原始观察与证据采集
→ 进程外确定性 Evaluator
→ PASS / FAIL / BLOCKED / INCONCLUSIVE
```

### 关键结果

- 交付版本真实 Run ID：**`QX-b72902c42d334a1bbd2a6cc315600a74`**。
- 流程 `completed`，独立结果 **PASS**；**13 项必要断言全部执行，13 项通过**。
- 模型生成 IR 的首次真实执行：`QX-80bac3042ab94c1db77740ba6dcb548c`，同样 13/13 PASS。
- 固定 intent 正向：`QX-abf8664f5ee645b19eb7add4f1d06080`，13/13 PASS。
- 环境故障：`QX-de083c78863d491ea1b411e8479da0e6`，真实 Docker 执行后 **BLOCKED**，13 项未执行断言均未算通过。
- 原始证据被删除或篡改：独立复评 **INCONCLUSIVE**。
- 错误类型契约：两个真实 Run 均 **FAIL**，10 项通过、3 项失败，未伪造 PASS。
- 6 个资产只在真实 PASS 后进入 VERIFIED，并绑定运行、源码版本及环境。
- 核验 6 个代表运行、**148 份制品**的 SHA-256，全部匹配。
- 最终后端：**889 passed / 7 skipped / 10 warnings**，107.33 秒。
- 前端：**80 tests passed（6 文件）**；TypeScript 和生产构建通过，保留大 chunk 警告。

通过率 100% 只指最终计划内的这一条合成 E2E 及其 13 项断言，不代表全部订单业务或产品质量 100%。

## 2. 测试目标与范围

### 2.1 In Scope

| 问题 | 首版落实 |
|---|---|
| 自动建立可复用资产 | 从冻结订单/登录 Vue/TS 源码提取页面路由、输入元素、标签、详情链接、GET 接口；组合两个业务对象 |
| 自动维护资产 | 按文件 blob OID、内容 SHA、解析器版本缓存；源码变化传播到依赖资产；旧版本 STALE |
| 已有用例如何匹配 | 对可确认的结构化步骤直接复用；自然语言步骤按动作类型筛选已有资产候选，模型只选择操作引用 |
| 如何生成可执行脚本 | Test IR 通过 Schema、方法、参数、版本、Oracle 和安全检查后生成固定 harness 调用 |
| PASS 如何可信 | 不信 Runner 的自报 actual/outcome；Evaluator 从原始 DOM/API/URL 证据重新提取，并与冻结 Oracle 比较 |
| 真实业务试点 | 登录→订单列表→待发货筛选→指定订单详情→独立 API/UI 核对→匿名 401 |

### 2.2 不在本次范围 / Out of Scope

| 未覆盖内容 | 原因与状态 |
|---|---|
| 全语言、任意项目 PO/BO 自动推理 | 当前 scanner 是明确限定的订单 Vue/TypeScript 适配器；不能宣称通用支持 |
| 普通未审核业务用例自动批准 | 业务预期不能由模型或开发代理自行批准；仍保持 NEEDS_REVIEW |
| 支付、发货、通知、真实订单写入 | 用户范围外；隔离业务网关也拒绝这些路径 |
| 官方 Playwright Test Agents / Healer | 官方文档未声明直接生成 Python/Pytest，且 Healer 可能 skip；首版不作为核心依赖 |
| 原生 App、性能、安全全平台验收 | 非本轮最小业务链范围 |
| 生产部署、多租户容量与高可用 | 仅隔离本地环境；未做发布批准 |
| 全自动修复定位器后重新部署验证 | 已验证源码变更使资产/IR失效；尚未完成修改后的真实页面重新部署与重新 VERIFIED |
| 完整 UI 创建、审批和下载点击验收 | 已目视验证真实报告和角色禁用提交；菜单导航曾异常，完整操作链未全部验收 |
| 外部付费模型与多模型泛化 | 仅本地 `qwen3:1.7b` 一个限定样例，保留两次失败 |

本次正常闭环使用独立的 `authorized_fixture` 验收用例，不把原用例库中的“待评审”记录改成“已审核”。因此它证明平台工程链能真实执行，不证明现有所有业务用例已经自动转化。

## 3. 测试策略与准入准出

### 3.1 准入

1. 任务级技术规格经用户授权的 JEV 独立评审通过；不改变项目工具权限。
2. 源码、资产、IR、Oracle、脚本、Runner、镜像及环境身份可固定。
3. 合成订单预期在执行前写入 fixture，保留来源文件哈希。
4. 原业务项目、数据库和运行服务不被重置或写入。
5. 无 Oracle、缺步骤、资产失效、定位歧义时阻断，不能生成 `pass` 占位。

### 3.2 准出与当前判定

| 条件 | 结果 |
|---|---|
| 一条真实订单 E2E + 13 项独立断言 | 通过 |
| 自然语言动作→模型选择资产→IR→真实执行 | 通过一个限定样例 |
| 错误预期不能 PASS | 通过，保留 FAIL 运行 |
| 环境不可达不能 PASS | 通过，真实 Docker BLOCKED |
| 证据缺失/篡改不能 PASS | 通过，原始文件副本反例 INCONCLUSIVE |
| 单文件增量、依赖失效、旧 prepared 拒绝 | 通过 |
| 相同模型映射缓存复用 | 通过，新增调用 0、Token 0 |
| 后端全量、前端测试、类型、构建 | 通过；7 项明确跳过 |
| 完整界面操作与修改后资产真实重验 | 未完成；不能归档为全部验收通过 |

### 3.3 可信边界

Runner 是平台控制的固定镜像和确定性编译器，不接受任意模型 Python。普通 SHA-256 用于内容完整性，不是恶意 Runner 的远程证明。

独立 Evaluator 检查：项目与 Oracle 身份、完整断言/步骤 ID 集合、重复/未知/漏执行、脚本/镜像/IR/Oracle/资产哈希、证据路径和符号链接、JUnit 真实测试数与隐藏失败、进程退出码、原始证据与批准预期。

四态优先级：完整性异常优先 INCONCLUSIVE；可信业务断言不符为 FAIL；明确环境不可用为 BLOCKED；只有全部必要断言可信执行通过才 PASS。

## 4. 测试环境与架构

### 4.1 拓扑

```text
隔离平台前端 18443 → 隔离 API 18001 → 专用 PostgreSQL 55435
                                         ↓
                               LangGraph + Postgres checkpoint
                                         ↓
                                 独立 Worker 领取运行
                                         ↓
                        Docker internal network + 固定目标代理
                              ↙                       ↘
                  真实业务 API 18086              真实前端 18087
                              ↘                       ↙
                     独立尚品汇应用 + 专用 PG / Redis
```

原平台 8000/8001/8443/8444 未重启。隔离业务环境仅 nginx 接入入口网络，业务应用/PG/Redis 内部隔离。支付、短信发送等路径被拒绝。

### 4.2 版本矩阵

| 项目 | 实测版本/约束 |
|---|---|
| 宿主 | macOS arm64 |
| Python / pytest（平台） | 3.12.14 / 9.1.1 |
| LangGraph | 1.2.25；Postgres checkpoint 3.2.1 |
| Runner | `ai-quality-runner:1`，审批时冻结镜像 ID |
| Runner Playwright / pytest | 1.64.1 / 8.4.2 |
| Runner Chromium | 156.0.8078.4，实际启动验证 |
| 宿主 Playwright | 1.65.2，不作为 Docker 执行版本 |
| TypeScript AST | 5.9.3（现有依赖） |
| DOM 提取 | lxml + cssselect 1.3.0 |
| 本地模型 | Ollama `qwen3:1.7b`；模型 digest 保存于每次 trace |
| 前端 | Vite 8.0.5、Vitest 5.0.5 |
| PostgreSQL | 16；平台验收库 `automation_platform` 与常规 pytest 库分离 |

### 4.3 选型与兼容性

选择 Python + Pytest + Playwright Python，不迁移现有平台。官方 Test Agents 的文档示例面向 Playwright Test，未声称 Python/Pytest 生成支持。MCP/CLI 未成为首版依赖。

现有 tree-sitter 未安装，6 个 Java AST 测试跳过；订单扫描使用实际可用的 TypeScript compiler API 与 Vue 模板结构提取，不把未运行的 Java AST 当作已支持。

Docker 内部网络端口不发布问题通过只让隔离 nginx 加入入口网络解决；原业务服务不变。Runner 固定代理处理浏览器 Origin，限制同源只读访问和必要登录 POST，不发短信或支付。

### 4.4 数据策略

- 固定订单 `91212101 / AUTO-20261212-3101 / 128.50 / PENDING_SHIP`。
- 对照订单 `91212102 / AUTO-20261212-3102 / 39.90 / COMPLETED`。
- 合成账户与 fixture 保存在本任务私有目录；本文不包含密码、JWT 或数据库密钥。
- 预期源：`automation-target/fixture.json`，在执行前创建；ID/分页总数传输类型由固定 `JacksonConfig` 与 `PageResult` 核对。
- 测试数据不自动清空；专用容器和卷保留供复跑。Runtime 临时 runner/proxy/network 已回收，未遗留运行中的 `quality-run` 容器。

## 5. 测试执行统计

### 5.1 交付代表运行

| Run ID | 目的 | 流程/独立结果 | 断言 |
|---|---|---|---|
| `QX-71495fc5d6ef48a098314bf537a5302c` | 初次真实链，登录等待缺陷 | completed / INCONCLUSIVE | 12 计划，0 观察，12 未判定 |
| `QX-b1579885ff5a4d4fa917567f022ad5f7` | 修复登录后，暴露类型契约错误 | completed / FAIL | 13 观察，10 PASS、3 FAIL |
| `QX-59e8f9d2bebf47ba8bb3f7be8482822a` | 同契约重复验证 | completed / FAIL | 13 观察，10 PASS、3 FAIL |
| `QX-abf8664f5ee645b19eb7add4f1d06080` | v2 固定 intent | completed / PASS | 13/13 |
| `QX-80bac3042ab94c1db77740ba6dcb548c` | 真实模型映射后的 IR | completed / PASS | 13/13 |
| `QX-de083c78863d491ea1b411e8479da0e6` | Web 环境不可达 | completed / BLOCKED | 13 必需断言均 BLOCKED |
| `QX-b72902c42d334a1bbd2a6cc315600a74` | 最终镜像身份加固后重验 | completed / PASS | 13/13 |

最终正向计划：1 条 E2E、执行 1、通过 1、失败 0、阻塞 0、未执行 0。内部断言分层：API 10 项、UI 3 项。它们不是 13 条独立业务用例。

### 5.2 代码回归

| 检查 | 实际结果 | 证据 |
|---|---|---|
| 后端全量最终版 | 889 passed、7 skipped、10 warnings，107.33s | `automation-evidence/delivery-final-all-tests.log` |
| 前端 | 6 文件、80 tests passed | `delivery-frontend-tests.log` |
| TypeScript | `tsc --noEmit` exit 0 | 实际命令记录 |
| 生产构建 | 成功，3.01s；有 >500kB chunk 警告 | `delivery-build.log` |
| 最终加固定向 | 17 passed、8 warnings，8.26s | `final-hardening-tests.log` |
| 阶段0基线 | 32 passed、8 warnings，6.75s | `stage0-tests.log` |
| 早期阶段1 | 132 passed、8 warnings，8.63s | `stage1-tests-final.log` |
| 资产/映射阶段 | 148 passed、8 warnings，7.57s | `stage2-tests.log` |

测试组有重叠，**不能相加**。7 个跳过：6 项 tree-sitter 不可用，1 项 learningback 真实仓库夹具缺失。保留 SWIG、datetime.utcnow 和 SQLAlchemy DELETE 计数警告。

### 5.3 复跑命令

从项目根运行，需使用已准备的专用环境和私有配置：

```bash
backend/.venv/bin/python -I scripts/automation_order_target.py all
backend/.venv/bin/python -I scripts/accept-automation-order-mvp.py
backend/.venv/bin/python -I scripts/verify-automation-model-mapping.py
backend/.venv/bin/python -I scripts/run-automation-prepared.py --prepared 0ac0d56234337b0d8b2f426ed50341aa44234d388d8b7f85db1920e5b64d8304
backend/.venv/bin/python -I scripts/verify-automation-counterexamples.py
backend/.venv/bin/python -I scripts/verify-automation-counterexamples.py --environment
```

上述 prepared ID 属于本次本地验收库；其他机器必须先重新创建对应资产/fixture/prepared，不能照抄 ID。脚本固定隔离数据库并在导入平台模块前校验 host/port/database；不会默认连接原开发库。

常规回归：

```bash
cd backend
.venv/bin/python -m pytest -q -rs
```

pytest 会重建专用 `ai_test_platform_test` 表，不能与其他使用该库的 pytest 并行。Runtime 验收使用独立 `automation_platform`。

## 6. 结果分析与 Token 成本

### 6.1 指标与口径

| 指标 | 公式 / 来源 | 目标 | 实测与结论 |
|---|---|---|---|
| 正向通过率 | passed/executed，最终 E2E | 100% | 1/1=100%，仅此合成场景 |
| 断言执行覆盖 | observed/planned | 100% | 13/13=100% |
| 断言通过率 | passed/observed | 100% | 13/13=100% |
| 证据完整性 | 已匹配 SHA 制品/核验制品 | 100% | 148/148，代表运行集合 |
| 资产验证 | 真实 PASS 关联资产/实际引用资产 | 全部 | 6/6 VERIFIED，绑定具体运行和环境 |
| 增量解析 | changed read/parsed + unchanged hits | 只解析变更 | 冷43/43/0；热0/0/43；变更1/1/42 |
| 平均/P95用例时长 | 三个成功运行的 JUnit testcase time | 仅观察 | 平均11.379s，P95 16.589s；样本过少，不作SLA |
| 数据隔离 | 本次业务写入原库次数 | 0 | 0，独立环境和合成数据；未进行生产操作 |
| 清理失败 | Runtime遗留runner/proxy/network | 0 | 观察时无运行中quality-run容器；保留验收环境非清理失败 |
| Flake率 | 同代码同环境非确定失败/重复运行 | 需足够样本 | 未计算：历史失败涉及代码或契约修订，不能当flake |
| 重试率 | 重试次数/尝试数 | 如实披露 | 登录配置、凭据密钥、登录等待和契约类型均有保留失败；版本不同不汇总为同一用例重试成功率 |
| 缺陷密度 | 确认目标产品缺陷/业务用例 | 不外推 | 本范围0/1；0缺陷不等同产品无缺陷 |

### 6.2 模型用量

| 尝试 | 结果 | 输入 | 输出 | 合计 |
|---|---|---:|---:|---:|
| 初版动作参数映射 | NEEDS_REVIEW，步骤缺失 | 756 | 336 | 1092 |
| 操作引用映射 | NEEDS_REVIEW，含缺口且点击被换为导航 | 1134 | 176 | 1310 |
| 每步动作类型+候选枚举约束 | VALIDATED_MAPPING，随后真实13/13 PASS | 1144 | 53 | 1197 |
| 相同输入再次映射 | 缓存命中，0次模型调用 | 0 | 0 | 0 |

三次真实调用合计 **3599 Token**；失败调用没有隐藏。最终有效冷映射为1197 Token，相同输入缓存路径新增0 Token，只能说本样例复用省去了这一次1197 Token调用，不能外推到所有项目的节省率。

扫描、固定intent编译、Docker执行和Evaluator均为确定性路径，本轮应用LLM Token=0。运行报告里的1144/53是上游生成归因，不是每次复跑重新花费这些Token。

模型 trace 含模型名/digest、Prompt/Schema/payload/response hash和实际provider counters。缺usage记unknown；开发助手和JEV审查上下文的总Token未由宿主提供，单独标unknown，不纳入应用模型3599。

### 6.3 JEV的实际作用

- JEV是用户定义的意图识别和技术代审职责，不是已安装的第三方“JEV模型”。
- 当前任务级授权下，独立JEV评审批准技术范围与兼容方案；不批准原待评审业务用例，不修改期望，不决定PASS。
- 产品运行时的LLM只做受限动作选择；参数、资产版本、Oracle和最终判定由确定性模块控制。
- 没有增加大量专业Agent，未接线的judge草稿已删除，避免用类/文件数量冒充能力。

## 7. 缺陷与测试资产问题

### 7.1 平台问题

| ID | 等级 | 问题 | 当前状态 |
|---|---|---|---|
| AUTO-P0-01 | P0 | `/ui/runs`直接制造成功 | 已改为409，真实反例测试通过 |
| AUTO-P0-02 | P0 | 中文预期退化body存在；未知步骤导出pass；失败吞退出码 | 已修复并回归 |
| AUTO-P0-03 | P0 | 新资产用例可退回旧标题PO执行 | 已阻断，新增反例通过 |
| AUTO-P1-01 | P1 | Runner结果镜像ID与自己比较 | 已改为与审批镜像比较，专项测试及最终真实Run通过 |
| AUTO-P1-02 | P1 | 最初登录动作completed但尚未建立token | 已增加登录POST响应/token后置条件，后续真实链通过 |
| AUTO-P2-01 | P2 | IAB项目菜单导航出现回全局/超时 | 尚未定位根因；独立已知报告入口正常，不算整条导航已验收 |

### 7.2 测试资产/环境问题（不计入目标产品缺陷）

| 问题 | 处理与证据 |
|---|---|
| 隔离管理员密码与配置来源不一致 | 仅专用库修复并校验；不改原库；失败HTTP日志保留 |
| 隔离凭据台账密文使用不同APP_SECRET | API/Worker统一私有配置，后续新引用避免覆盖旧证据 |
| v1 ID/total预期类型错误 | 原fixture ID字符串与固定Jackson Long序列化提供独立依据；发布v2新契约，保留两个FAIL |
| 旧recovery测试取整个快照第一条route | 改为沿本候选evidenceRefs+apiId定位，原filePath断言未变；全量通过 |
| 模型前两次不完整/改动作 | NEEDS_REVIEW阻断；按动作类型/枚举约束后通过，失败Token保留 |
| 系统Python缺少项目依赖、shell路径错误 | 改用项目venv和绝对路径；未把命令发起当成功 |

本次未确认新的尚品汇目标产品缺陷，只有限定查询场景的正向和权限检查；不能据此推导其他订单、支付或库存功能没有缺陷。

## 8. 风险与缓解

| 风险 | 概率 / 影响 | 缓解 / 责任 |
|---|---|---|
| 扫描器限定订单结构，非通用框架 | 高 / 中 | 页面结构不符显式NEEDS_REVIEW；后续按实际需求增加adapter，开发负责人 |
| 本地1.7B模型映射不稳定 | 中 / 高 | 每步候选Schema、完整覆盖、确定性参数与冻结断言、缓存仅收已验证结果，开发负责人 |
| DOM独立提取不等于渲染语义 | 中 / 中 | 本例CSS唯一节点已真浏览器验证；Shadow DOM/复杂可见性不宣称支持，测试负责人 |
| UI路径未全面验收 | 中 / 中 | 当前只验证报告读取/角色控制，完整创建审批下载流后续专项，前端负责人 |
| 凭据与原始证据敏感 | 中 / 高 | 环境加密、输入截图mask、trace脱敏、原始目录私有权限，环境负责人 |
| 旧执行入口尚未全平台统一Runtime | 中 / 高 | 本次资产用例禁止回退，其他旧入口另列改造，不外推治理，平台负责人 |
| 运行环境依赖本机配置 | 高 / 中 | 当前可复跑但不是跨机器安装包；后续补干净环境部署验收，平台负责人 |
| 改后定位器自动重验证未完成 | 高 / 中 | 已做到STALE拒绝；修复与重新VERIFIED需独立真实运行，测试负责人 |

## 9. 质量评估与发布建议

**Conditional Go：首个隔离订单只读MVP可受控试用。**

可接受：扫描/资产版本/IR/Oracle/编译/审批/Docker/独立判定已有真实正向与关键反例；模型映射并真实执行通过；可追溯成本和失败记录齐全。

不接受：宣称所有需求/用例自动化、通用业务对象推理、生产可发布、全平台执行治理完成、官方Healer已集成。

### 放行条件与审批

| 条件 | 责任 | 当前状态 |
|---|---|---|
| 只在隔离环境和synthetic数据运行 | 环境负责人 | 已满足 |
| 原业务用例不被自动批准 | 平台负责人 | 已满足 |
| 所有必要断言和证据完整才PASS | 测试负责人 | 已满足 |
| 完整UI创建/审批/下载与导航问题复验 | 前端负责人 | 未完成，生产放行前必须补齐 |
| 修改定位器后部署真实变更页面并重新验证资产 | 测试负责人 | 未完成，不能归档全部验收 |
| 干净环境部署/容量/权限全面验收 | 平台负责人 | 未执行，生产放行前必须完成 |
| OpenSpec官方CLI校验与archive | 开发负责人 | 本机未安装CLI；保留change未归档，不冒称完成 |

JEV技术评审已通过不等于产品/运维发布批准。当前不推送、不部署生产，未产生远端变更。

## 10. 附录：实现、接口、用例执行清单与证据

### 10.1 关键实现文件

| 模块 | 文件 |
|---|---|
| 严格合约 | `backend/app/automation/contracts.py` |
| Git文件缓存/源码提取 | `backend/app/automation/scanner.py`、`scripts/automation_source_scan.cjs` |
| 不可变资产/VERIFIED | `backend/app/automation/assets.py` |
| 原用例映射/覆盖门禁 | `backend/app/automation/mapper.py` |
| 模型候选与缓存 | `backend/app/automation/model_mapper.py`、`mapping_cache.py` |
| 确定性编译 | `backend/app/automation/compiler.py` |
| Oracle/fixture/prepare | `backend/app/automation/service.py`、`routers/automation.py` |
| LangGraph编排 | `backend/app/runtime/automation.py`、`worker.py` |
| Docker/证据采集 | `backend/app/runtime/sandbox.py`、`deploy/runner/automation_harness.py` |
| 独立判定 | `backend/app/automation/evaluator.py` |
| 结果界面 | `src/pages/project/webui/AutomationPanel.tsx`、`automationStatus.ts` |

复用现有 `documents` JSONB 和 `quality_tasks/runs/steps/artifacts/events/environments`，没有新数据库引擎或兼容migration。

资产数据：asset_id/type/source_file/symbol/commit/hash、operations、dependencies、asset_version；验证状态与不可变内容分离。缓存键包含解析器实现版本、helper hash、TypeScript/lxml版本、Git blob OID。

Test IR：用例ID/版本/hash、source_commit、steps、asset_references、test_data、assertions、oracle_references、execution_policy、evidence_requirements。模型不获得写入预期字段的能力。

### 10.2 API

- `GET /api/v1/automation/packages`
- `POST /api/v1/automation/scan`：登记仓库ID/ref；输出资产包、changes、usage。
- `POST /api/v1/automation/fixtures`：不可变合成契约登记；不是批准。
- `POST /api/v1/automation/fixtures/approve`：项目评审者批准对应fixture版本/hash并记录范围。
- `POST /api/v1/automation/fixtures/case`、`/fixtures/register-oracles`：仅在批准后生成独立fixture用例与Oracle。
- `GET/POST /api/v1/automation/oracles`
- `POST /api/v1/automation/prepare`：冻结用例、资产与Oracle；`useModel=true`走受限动作匹配与缓存。
- `GET /api/v1/automation/prepared`
- `POST /api/v1/automation/runs`：提交现有Runtime。
- 审批/详情/下载复用 `/api/v1/runtime/runs/{id}/review`、`/runs/{id}`、`/artifacts/{id}/download`。

### 10.3 13项断言清单

`list-order-id`、`list-order-status`、`list-total`、`list-http-200`、`detail-http-200`、`detail-order-number`、`detail-status`、`detail-amount`、`detail-customer-id`、`ui-order-number`、`ui-order-status`、`ui-order-amount`、`anonymous-list-unauthorized`。

### 10.4 证据入口

- 脱敏汇总：[receipt.json](evidence/automation-mvp-20261212/receipt.json)
- 指标：[metrics.json](evidence/automation-mvp-20261212/metrics.json)
- 真业务截图：[order-detail-pass.png](evidence/automation-mvp-20261212/order-detail-pass.png)
- 平台报告截图：[platform-pass-report.png](evidence/automation-mvp-20261212/platform-pass-report.png)
- 原始Runtime/HTTP/模型trace/测试日志：`.planning/2026-12-12-untitled-31e40306/automation-evidence/`，私有本地证据，不上传。
- 完整性与增量反例：`counterexamples/contracts-24c863318c44/summary.json`。
- 真实环境反例：`counterexamples/environment-7835b386276a/environment-run.json`。
- 契约修订依据：`contract-v2-review.json`。

Allure/Cucumber未接入本链；使用JUnit、Runtime Artifact和独立Evaluator，不将其他报告工具的存在误称为集成。

### 10.5 参考来源

- Playwright Test Agents：https://playwright.dev/docs/test-agents
- Python/Pytest：https://playwright.dev/python/docs/test-runners
- Page Object：https://playwright.dev/docs/pom
- API testing：https://playwright.dev/docs/api-testing
- LangGraph interrupts：https://docs.langchain.com/oss/python/langgraph/interrupts

**本轮成果是可复跑、带失败证据的限定业务闭环，不是一次性完成全部平台能力。**
