# Design: Python 资产驱动自动化 MVP

## Review boundary — JEV 授权技术评审通过

用户明确授权 JEV 代审本任务技术规格并要求继续开发；独立 JEV 已对本版实际规格包给出 APPROVE，可继续 apply。此前提前实施仍保留为流程偏差，不追溯变更其授权状态。评审仅覆盖订单只读技术范围，业务/外部高风险权限不扩展。

JEV 准入：原待评审用例保持不变；本任务合成验收使用 status=authorized_fixture、source=authorized-acceptance-fixture，Oracle类型必须authorized_fixture且fixture ID/版本/hash一致。补文件级解析缓存与依赖失效；未完成真实证据门禁不得归档。

首版订单查询/详情；仅隔离真实应用、专用合成数据和限定本地模型分析。技术兼容方案可以自行分析评审，但这不替代业务规格的人工门禁。已查询到的现有订单用例为待评审，不得擅自改成 approved；验收前须确定可批准的原用例/Oracle，或由用户明确授权合成验收契约。

### 当前首版未验收边界

- 现有 scanner 为订单试点适配器，不能宣称通用 PO/BO 推理；其更换 commit 时仍读取并解析限定源码集合，真正按变更文件复用解析缓存尚待完善。
- Mapper 当前要求明确 intent；模型辅助路由已写入但尚未实际调用，不能宣称已完成自动语义匹配或 Token 节省验证。
- 独立 Evaluator 局部测试通过，不等于平台 Runtime 的真实订单全链验收通过。
- 隔离目标环境就绪及浏览器 smoke 仅证明目标可测，不替代平台新链路验收。

## Current / Target

现有：手写PoStep/flow_* → 标题/页面绑定 → StepIR → 宿主浏览器；另一套Runtime有审批/Docker/独立case结果检查，尚未消费资产IR。
目标：固定源码+审核用例+Oracle → 资产候选/验证 → 版本化PO/API/BO → 映射 → TestIR → 确定性Python → 冻结清单审批 → 现有Worker/Docker → 观察证据 → 独立Evaluator。

复用点：scanners Java/Vue scan_changed、ui_bindings页面线索、runtime.service的幂等/Artifact不可覆盖、execution_manifest的镜像脚本冻结、sandbox执行边界、Worker租约与取消、usage/model_gateway。

## A/B compatibility decision

选择A：Python/FastAPI/Pytest/Playwright Python/LangGraph。现有Runner镜像1.64.1先探测不盲升。方案B需要Node Playwright Test、fixtures和另一套报告适配，官方Agents未声明生成Python/Pytest；当前收益不足以替换已有执行底座。官方Healer可能skip，不得接入最终PASS门禁。MCP/CLI首版可选且不作为依赖。

Vue/TS解析复用已安装成熟库；仅在必要时增加受控JSON输出的静态解析辅助程序，绝不执行目标项目配置或插件。兼容失败记录版本/错误/替代方案与契约测试，不用断言降级掩盖。

官方依据：playwright.dev/docs/test-agents、playwright.dev/python/docs/test-runners、playwright.dev/docs/pom、playwright.dev/docs/test-assertions、playwright.dev/docs/api-testing、docs.langchain.com/oss/python/langgraph/interrupts。

## Contracts

- Asset：asset_id/name/type、project、source_file/method/commit/hash、business_domain、locator、method_signature、dependency、asset_version、verification_status、last_verified_at、verification evidence/environment。
- Asset types：page/api/business；状态DRAFT/VERIFIED/STALE/BLOCKED。PO只操作不定义业务预期；BO组合引用版本化PO/API。
- Oracle：来源类型、来源ID/版本/hash、审核或授权依据、assertion ID、expected/operator、只读证据提取规则。拒绝代码/观察值反写Expected。
- TestIR：test_id、case_version/hash、source_commit、preconditions、business_domain、steps、asset_references、test_data、assertions、oracle_references、execution_policy、evidence_requirements、ir_version/hash；extra=forbid，有限动作。
- Execution：execution_id、test_id、script_hash、code_commit、asset版本、环境、进程exit、逐断言结果、证据hash、日志、最终状态。

## Storage and update

复用documents存资产不可变版本、资产当前状态、IR、Oracle、usage记录；复用quality_*存运行/步骤/Artifact/Event。所有读写项目隔离。版本内容不能upsert覆盖；同内容复用，不同内容新版本。状态与版本内容分离。Git变更/删除通过依赖图使相关资产和IR stale；未变化资产不重建。真实验证才可VERIFIED，绑定源码/资产/环境与run，不接受模型自报。

## Matching and generation

优先确认关联/精确资产，再符号结构和限定候选；歧义可一次受控模型选择，输出仅允许已知资产引用，不能生成任意代码。未匹配保留缺口NEEDS_REVIEW。业务预期来自审核用例或批准合成数据清单，不从实现或响应推导。

编译检查动作/方法、参数、资产版本、Oracle、定位唯一性、安全和Python语法；不生成pass占位。旧compile_case不得以PO匹配替换原测试目标；旧运行入口不再制造结果。

## Runtime and result trust

增加automation-engine任务kind、小型Graph，复用现有Worker与服务。清单覆盖IR/Oracle/资产包/编译器/Runner/脚本/环境/镜像。审批后变化拒绝；未批准不执行。LangGraph恢复可重跑节点，沿用失租终止而非自动重放副作用；不承诺exactly-once。

Runner仅运行平台确定性编译资产调用，收集URL、DOM、截图、trace、网络/API响应、JUnit、exit、逐断言actual。敏感字段脱敏，凭据只引用。Evaluator在测试进程外读取批准Oracle，核对断言全集、证据路径/hash、manifest身份，重新计算而非信outcome字符串。

- PASS：全部必要断言实际执行通过、证据完整、运行可信。
- FAIL：可信观察下必要业务断言失败。
- BLOCKED：明确环境/依赖/准入条件阻断。
- INCONCLUSIVE：证据缺失/损坏、完整性不成立或无法判断。

所有混合问题保留原因，绝不PASS。普通文件hash不等于对恶意Runner远程证明；MVP信任平台冻结镜像及受控编译器。

## Allure 3 report delivery — 用户最新明确要求

测试报告交付改为平台内 Allure 3，不再生成 Markdown/PDF 正式报告。锁定独立工具依赖 allure@3.34.1（Node>=22.18），Runner显式加载allure-pytest2.16.2并保留allure-raw。独立Evaluator最终状态生成派生Allure results及断言步骤，原始pytest通过不等于业务PASS。Graph在独立判定后生成单文件报告、注册不可变Artifact；生成失败只记录报告错误，不改业务结果。项目鉴权下载HTML并在sandbox iframe展示，防止测试附件或HTML获得平台同源权限；无外网资源。历史报告可补生成，但明确无原始Pytest采集。

## Pilot and evidence

真实订单链：登录→状态筛选→指定订单详情；独立API核对固定合成订单号/金额/状态。使用隔离真实应用和专用数据，不使用业务mock，不修改原目标库。正向、未登录、业务状态、定位变化、环境异常、错误预期/缺证据均需证据。定位变化只改隔离副本。

每阶段保存命令、exit、测试数、run/hash、日志、证据路径、token用量和未验证边界。Token仅记录真实provider usage；确定性阶段0，缺失unknown；开发助手总量宿主不可得另列。冷启动/复用/增量同用例实测后才计算节省。

## Existing-case preparation increment — JEV技术复评APPROVE（2026-12-12）

复用现有TestCase、automation assets/Oracle、mapper/compiler/PREPARED，不新建存储或调度器。普通用例单数precondition和现有复数preconditions均为实际来源字段，去重保留；expected为非空字符串时作为单项，为列表时逐项保留。若字段非空但类型不支持，返回具体缺口而不是忽略。coverage.expected必须精确覆盖所有原预期位置，目标必须是已存在required=true的断言；已有coverage.assertions/steps门禁继续执行。来源保留在不可变caseSnapshot和预览的source字段，未验证的来源标签不冒称已验证业务事实。

GET/POST准备边界：新增POST `/automation/preview` 接受caseId、packageId、oracleIds（允许空以展示缺口）、testData、credentialRef和显式intent；此接口仅项目读权限，不能调用model mapping，不能修改case/需求版本/Oracle/资产/PREPARED/Task/Run/模型usage；保留现有请求审计日志，只允许新增audits，其他文档和既有审计内容均不变（JEV技术澄清APPROVE，2026-12-12）。返回READY/NEEDS_REVIEW、结构化gaps、来源/原步骤/预期、usage零；仅READY返回IR/script及hash。POST `/automation/prepare` 保持编辑权限和现有受限模型选项，使用与preview相同的确定性门禁后冻结。GET `/automation/prepared/{id}/script` 使用checked_prepared重新核验后确定性编译，校验scriptHash，返回source/sha256；不覆盖历史产物。

前端新增独立AutomationPreparePanel复用Card/Field/Select/Textarea/Btn/Tag，放在现有UiScripts页，保持单文件300行以内。使用现有项目testcases、packages、oracles列表，显示来源用例及版本、源码commit、Oracle来源；原用例/Oracle不在此页面编辑或批准。用户可提交显式动作/断言/coverage映射与非秘密参数；缺失语义时只列NEEDS_REVIEW，不回退标题匹配。预览可读、冻结需编辑权限，脚本下载与运行提交分开。此次不把通用自然语言预期自动转为Oracle，不扩展模型权限。

普通case.expected的可验证对应首版只支持原值精确匹配：每个coverage.expected目标必须required=true，引用已登记且完整性通过的approved_case Oracle；Oracle source_id/version/hash必须等于当前原用例ID/版本/hash，Oracle.expected的规范化JSON hash必须等于该原expected项。不同用例/版本/内容、同用例但另一预期值、只有覆盖声明而无精确对应均NEEDS_REVIEW。不猜测语义同义，不把复杂文字拆成另一个业务值；复杂预期需另行显式评审绑定，本增量不提供。confirmed_rule当前未接入，不能绕过；授权fixture保持既有不可变fixture ID/version/hash/预期校验，不冒充普通用例批准。

验收：普通expected遗漏/未知ID/optional-only/缺审核/跨项目必须拒绝；precondition和来源字段保留；预览前后数据库无准备/运行新记录、模型calls=0；相同输入preview与prepare的hash一致；冻结后原用例或Oracle变更则脚本读取拒绝。隔离实例可复用授权fixture展示合法脚本，但普通未审核用例仅展示待审缺口。

### 上游固定版本草稿的最小修正

只修改现有requirementVersionId确定性生成分支，不扩展候选需求自动审批、不重建PRD。当前scanner/requirement_recovery只生成title/interfaces/actor/businessValue/nfr，尚不产behavior/trigger/expected；其已发布版本本次应返回missingInputs/零用例，不能从源码、PRD模板或响应推导缺失业务事实。由于现有claim没有明确测试点分组，只有唯一behavior/trigger/expected三元组可生成；角色使用精确fieldPath映射，不做子串包含匹配；多个候选一律返回歧义缺口，不按列表顺序或首项配对。rule和expected不能兼任behavior。trigger必须包含显式操作，只有前置状态没有操作则列缺口，不复制为step。用例稳定ID由项目+不可变版本ID+测试点内容hash确定，重复调用读回既有记录，不覆盖人工修改/评审；跨项目/来源碰撞拒绝。来源需求必须与发布版本、项目相符。

首次和重试共享一个分发函数，存在requirementVersionId时只能进入可信分支；Agent/preview若不支持该输入就明确拒绝，不能忽略字段后调用旧链。版本来源用例按sourceRequirementId纳入现有需求过滤，保留原未版本化用例自身的关联字段语义。返回created/reused/skipped和missingInputs，任务记录只描述真实生成阶段，不把草稿当脚本可执行或业务PASS。相关验证仅数据库/API定向测试，不调用目标业务或外部模型。

## Single UI execution process dialog — JEV技术复评APPROVE（2026-12-12）

用户截图对应CaseList.UiRunModal及POST /ui/run-one。现有详情页、WebCases、UiScripts仍调用同步单条执行；同步接口不是fallback，保留其现有直接结果语义，并与后台模式共享同一编译/执行/落库实现，禁止两套行为漂移。新后台模式只用于本次执行过程弹窗。

复用task_runner.dispatch的现有全局2槽位、任务文档、进程内线程和启动mark_interrupted，不新建调度器/存储表。新增ui_single_run kind和POST `/ui/run-one/start`（caseId/delayMs/force/idempotencyKey），GET `/ui/run-one/status/{jobId}`，GET `/ui/run-one/latest/{caseId}`。启动需要项目编辑权限，GET项目读权限；job kind与project校验，其他kind不能被读取为UI执行。编译、writeFlow确认、governed资产用例拒绝均复用已有门禁。数据库项目/用例级锁串行化准入：相同幂等键+输入复用、同键不同输入409，同一用例已有活动任务复用而不重复派发。没有收到启动响应时前端保留key，只读latest/status确认，不自动再执行；snapshot含idempotencyKey，latest支持按该key精确查询，避免错把旧completed当本次终态。前端sessionStorage按项目/用例保留未确认key，关闭重开仍可核对；若无匹配记录仍标启动未确认，只有用户显式同key重试才再POST，不生成新key。终态后用户明确重新执行才新key。

单条执行核心提到独立模块，池在后台线程内创建/关闭，run_compiled新增on_progress回调，产生browser_start、step_start、step_finish、finalizing消息。step_start发生在执行前；step_finish发生在截图完成后，含index/raw/keyword/status/detail/durationMs/shot。回调数据每步持久化，截图URL仅在文件存在后由现有ui_media签名函数生成；录屏context关闭后才出现。日志与步骤只展示实际采集，不输出fill明文参数、原始凭据或宿主路径，不将整个源用例/脚本payload直接暴露。收尾重新读取最新用例只合并lastRun，避免后台用旧快照覆盖用户编辑。

任务投影提供jobId/runId/caseId/caseTitle/status/stage/total/completed/currentStep/steps/stepShots/logs/error/startedAt/finishedAt/result。queued、running、completed、failed、cancelled区分生命周期；completed可能业务失败，verdict只取真实report。执行中step集合补pending，终态后从未执行的补not_run；不能伪造passed。report回调协作取消沿用现有任务暂停，关闭弹窗不取消；回调异常不能被run_compiled吞掉变成功。任务被清理/服务重启停止观测并标为中断，不自动重放。

前端提取独立UiRunModal（少于300行），组件按pid/caseId重挂载，清空旧report和force确认。点击立即扩展过程视图（max-w-4xl），左侧步骤状态和耗时/失败详情，右侧最近真实截图与最终视频，底部时间序列日志；复用现有Modal、Tag、Btn、StepShotsGallery。约1秒无重叠轮询，卸载停止轮询但不取消后台任务；重开通过latest恢复。轮询失败保留最后快照并标“状态未更新”，提供只读刷新；活动或启动不确定时禁再次执行。用户没有执行权限时开始按钮禁用，仍可读运行过程。网络错误/准入错误在弹窗内展示，不只toast。

验收：开始立即显示启动态，真实回调逐步可见；重复点击/同键重试仅一后台任务；写操作未确认不启动；跨项目/kind查询拒绝；关闭重开恢复；失败后余下步骤not_run；浏览器启动失败/中断/轮询错误不假绿；逐步图片与录屏来自真实媒体。先做定向契约/前端状态测试，再使用隔离只读合成页面/用例验证，不操作原目标业务库或原服务，不发支付/通知。
