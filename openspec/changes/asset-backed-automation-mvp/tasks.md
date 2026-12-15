# Tasks — 首个订单 MVP 已交付，规格整体未归档

**JEV 授权技术评审 APPROVE。** 用户已明确授权 JEV 代审本任务技术规格并要求继续；独立评审批准订单只读技术范围。原流程偏差保留，不追认。原待评审业务用例不自动批准；本次使用独立 `authorized_fixture`，Oracle/fixture ID、版本、hash 均冻结。

当前交付证据：`docs/agent-platform/15-资产驱动自动化MVP-实现与验收报告.md`。最终代表真实Run `QX-b72902c42d334a1bbd2a6cc315600a74` PASS 13/13；模型映射Run `QX-80bac3042ab94c1db77740ba6dcb548c` PASS 13/13；环境反例 `QX-de083c78863d491ea1b411e8479da0e6` BLOCKED 13/13；缺失/篡改证据INCONCLUSIVE，旧错误契约FAIL保留。后端889 passed/7 skipped/10 warnings；前端80 tests、tsc/build通过。

## 0. Baseline and compatibility
- [x] 0.1 审查脚本、Playwright、LangGraph、PASS与Token，读取任务文档及真实订单源码
- [x] 0.2 proposal/design/specs/tasks形成，用户授权JEV代审并获独立APPROVE，未修改AGENTS或工具权限
- [x] 0.3 保存旧假绿/导出退出码反例和当前相关测试基线
- [x] 0.4 实测Runner镜像、浏览器、TypeScript/lxml解析器、本地模型；记录兼容方案与真实Token

## 1. Trusted contracts and false-green removal
- [x] 1.1 严格资产/Oracle/TestIR/执行观察合约
- [x] 1.2 独立Evaluator核验断言全集、证据/hash、四态结果
- [x] 1.3 删除模拟成功；未知语义断言不通过；未实现步骤不导出pass；失败非零退出；资产用例禁止退回旧PO执行
- [x] 1.4 执行反例与回归并保存证据

## 2. Assets and mapping
- [x] 2.1 以成熟TypeScript AST/lxml从冻结订单源码创建6项PO/API/BO候选（仅订单适配器）
- [x] 2.2 不可变版本、项目隔离、依赖失效、真实PASS证据绑定VERIFIED
- [x] 2.3 授权合成验收用例冻结与动作映射；普通未审核业务用例保持NEEDS_REVIEW
- [x] 2.4 确定性脚本、文件级增量、受限模型候选选择与缓存；记录3次实际调用和失败
- [x] 2.5 资产/映射/编译契约、数据库持久化和真实Git反例测试

## 3. Runtime and UI
- [x] 3.1 automation任务kind/Graph接现有Worker和Artifact，不建第二调度器
- [x] 3.2 清单冻结IR/Oracle/资产/Runner，审批哈希、镜像身份及原恢复测试通过
- [x] 3.3 Docker真实浏览器与API采集逐断言原始证据，外部Evaluator计算
- [x] 3.4 最小UI显示运行/独立四态/断言/Oracle/证据/Token，已实测读取PASS报告及评审角色不能提交
- [x] 3.5 后端定向与全量、前端80项、类型检查和生产构建
- [ ] 3.6 完整GUI创建→审批→下载点击验收；项目菜单导航异常需独立复验，当前仅直达报告读取实测

## 4. Real acceptance and delivery
- [x] 4.1 隔离真实订单应用和合成数据，保留原业务环境
- [x] 4.2 正常/未登录/状态/环境失败/错误预期/缺证据与篡改实证；定位源码变化→增量→资产STALE→旧prepared拒绝实证
- [ ] 4.2b 部署修改定位器的真实应用副本并重新生成、运行与验证新资产（首版只验证失效阻断，不冒称自动修复已完成）
- [x] 4.3 冷映射1197 Token、缓存0；前两次失败2402 Token均保留；扫描冷43/43/0、热0/0/43、变更1/1/42
- [x] 4.4 最终全量889通过7跳过，原recovery测试改为其候选evidenceRefs定位且保留原断言
- [x] 4.5 交付代码、复跑命令、脱敏回执与148项制品hash核验、测试/成本/范围报告
- [ ] 4.6 官方OpenSpec CLI校验与archive：CLI当前不可用，未完成项仍保留，禁止归档为整套验收完成

结论：Conditional Go，仅首个隔离订单MVP受控试用。未完成项是明确的下一阶段，不在本次回执中伪造完成。

## 5. 代码需求用例主线接线（增量JEV复评APPROVE，2026-12-12）
- [x] 5.1 复评普通用例字段/原预期覆盖、零模型预览与现有页面准备接线的具体规格；首次REQUEST_CHANGES两项已补齐并明确APPROVE
- [x] 5.2 保留单数precondition及需求来源，补expected逐项必要断言覆盖，拒绝丢失或可选降级
- [x] 5.3 项目作用域只读准备预览及冻结脚本读取，预览不写业务数据/不调模型/不执行，仅保留现有请求audits
- [x] 5.4 实现现有脚本页用例/资产/Oracle/参数/映射选择、缺口、IR/脚本预览与冻结/下载；编辑者完整GUI点击另列5.7
- [x] 5.5 门禁/项目隔离/不变性/脚本一致性定向测试及隔离API实测：含已批准但另一用例/版本/原预期的Oracle拒绝，不把fixture批准外推普通业务用例
- [x] 5.6 修复固定需求版本草稿的唯一三元组配对、稳定ID/重复复用、来源项目校验、重试同分发与需求列表接线；不支持的Agent入口拒绝版本字段，新增定向反例
- [ ] 5.7 编辑者GUI完成READY→冻结→脚本下载完整点击；当前仅评审者未审用例缺口路径实测，成功冻结/下载为API实测

本增量验证：相关后端250 passed/8 warnings/22.49s；前端80 tests、tsc/build通过；隔离新prepared b68eb305... 经真实Runtime QX-7f25b9c2734a4517a11a47bcc95b2d6c PASS13/13、0模型调用/0Token，34制品hash核验通过。初次测试审计计数失败及Allure空白保留。scanner尚不产完整业务三元组，不宣称代码→业务语义全自动恢复。

## 6. 单条UI执行过程弹窗（JEV技术复评APPROVE，2026-12-12）
- [x] 6.1 核实截图入口和既有任务/执行器能力，完成当前增量技术评审；门槛包含原子去重、精确key恢复、真实回调、最新task/case合并、不扩业务权限
- [x] 6.2 后台单条执行状态与幂等启动、项目隔离、真实step-start/step-finish/截图回调
- [x] 6.3 提取独立执行弹窗，启动即展示、当前步骤/日志/截图/终态、关闭恢复与观察错误重试
- [x] 6.4 定向测试覆盖准入、重复开始、跨项目、中断状态映射、失败/未执行、回调顺序和前端状态；未做真实API进程强杀实验，不外推为进程故障恢复验收
- [x] 6.5 隔离只读真实用例与GUI点击验收，保留证据/Token，不调用真实支付或修改普通业务预期

执行过程增量验证：后端26 passed/8 warnings/11.03s；前端94 passed，tsc/build通过。真实API UR-Z1STJY观察到逐步回调、3截图/视频、同key复用与跨项目拒绝；真实GUI UR-4ZXMTB运行中关闭/重开保持同一task并继续第2步，最终故意失败处停留且余下not_run。应用LLM=0 calls/0Token。截图在当前planning automation-evidence/gui-ui-progress/。菜单导航工具超时及Allure空白是独立未完成项，不影响本入口验收但未掩盖；整体change不归档。
