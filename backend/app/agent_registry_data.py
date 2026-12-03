"""内置十大专业 Agent 与 30 个专业 Skills 的种子数据。

对齐《FDE 实战训练营》推进清单 §四.2 / §四.3：
- 十大专业 Agent：RequirementReview / ProductDesignReview / ArchitectureReview /
  TestAnalysis / TestCaseGeneration / AutomationScript / ExecutionDiagnosis /
  AIEvaluation / SecurityPerformance / QualityGovernance
- 30 个专业 Skills：按 9 类组织（需求分析 / 产品设计 / 架构设计 / 测试分析 /
  用例生成 / 自动化 / 执行诊断 / AI 评测 / 质量治理），不含安全性能类
  （SecurityPerformance Agent 只绑定工具）。

本模块只提供静态定义；落库与 id 生成见 agent_registry.py。
"""
from __future__ import annotations

from typing import Any

# --------------------------------------------------------------------------
# 十大专业 Agent 定义
# --------------------------------------------------------------------------

AGENTS: list[dict[str, Any]] = [
    {
        "code": "RequirementReview",
        "name": "需求评审 Agent",
        "category": "requirement",
        "description": "评审需求文档的完整性、歧义、冲突与可测试性，输出结构化判定与整改建议。",
        "responsibilities": [
            "检查需求是否覆盖业务目标、角色权限、边界条件与异常场景",
            "识别需求表述中的歧义、二义性与相互冲突",
            "校验业务规则的可执行性与验收标准的可测试性",
            "输出分级评审结论（阻断/中危/低危/建议）与整改建议",
        ],
        "skills": [
            "requirement-completeness",
            "requirement-ambiguity",
            "business-rule-analysis",
            "acceptance-criteria-check",
        ],
        "tools": ["doc_parse", "rule_check"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.2},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "ProductDesignReview",
        "name": "产品设计评审 Agent",
        "category": "design",
        "description": "评审页面结构、交互流程、UI 一致性与可访问性，定位原型设计缺陷。",
        "responsibilities": [
            "检查页面结构是否完整覆盖功能点与导航层级",
            "评审交互流程的连贯性与异常状态处理",
            "校验 UI 规范一致性（文案、状态色、组件复用）",
        ],
        "skills": [
            "page-structure-review",
            "interaction-flow-review",
            "ui-consistency-check",
        ],
        "tools": ["prototype_parse", "screenshot_analysis"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.2},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "ArchitectureReview",
        "name": "架构评审 Agent",
        "category": "architecture",
        "description": "评审软件架构、数据库设计、API 契约与安全设计的合理性与规范性。",
        "responsibilities": [
            "评审分层架构、模块边界与依赖方向的合理性",
            "检查数据库范式、索引、事务与数据一致性设计",
            "校验 REST API 契约的规范性与兼容性",
            "评估安全设计（认证、授权、数据保护）与扩展性",
        ],
        "skills": [
            "architecture-review",
            "database-design-review",
            "api-contract-review",
            "security-design-review",
        ],
        "tools": ["repo_scan", "api_schema_parse"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.2},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "TestAnalysis",
        "name": "测试分析 Agent",
        "category": "test-analysis",
        "description": "划定测试范围、识别测试风险、生成测试场景与覆盖策略。",
        "responsibilities": [
            "基于需求划定测试范围与优先级",
            "识别功能、边界、异常与安全测试风险点",
            "运用等价类、边界值、判定表等方法展开测试场景",
            "产出测试场景清单与需求追踪关系",
        ],
        "skills": [
            "test-scope-analysis",
            "equivalence-partitioning",
            "boundary-value-analysis",
            "decision-table-analysis",
        ],
        "tools": ["req_parse", "kb_search"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.3},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "TestCaseGeneration",
        "name": "用例生成 Agent",
        "category": "case-gen",
        "description": "从需求与测试场景生成可执行测试用例、负向用例与测试数据。",
        "responsibilities": [
            "基于需求功能点与验收标准生成正向用例",
            "补充负向、异常与边界用例",
            "生成参数化测试数据与数据准备说明",
            "标注优先级、前置条件与预期结果",
        ],
        "skills": [
            "test-case-generation",
            "negative-test-generation",
            "test-data-generation",
        ],
        "tools": ["case_manage", "template_render"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.4},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "AutomationScript",
        "name": "自动化脚本 Agent",
        "category": "automation",
        "description": "生成 API 与 Playwright 自动化脚本，并对脚本进行规范评审。",
        "responsibilities": [
            "根据接口契约生成 API 自动化脚本与断言",
            "根据页面元素与交互生成 Playwright 脚本",
            "评审脚本的稳定性、可维护性与选择器质量",
            "输出可运行脚本与自检结论",
        ],
        "skills": [
            "api-test-generation",
            "playwright-script-generation",
            "automation-code-review",
        ],
        "tools": ["playwright_gen", "pytest_gen"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.3},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "ExecutionDiagnosis",
        "name": "执行诊断 Agent",
        "category": "diagnosis",
        "description": "分析测试执行失败，进行失败分类、根因定位与 flaky 识别。",
        "responsibilities": [
            "归类失败（脚本缺陷/环境问题/产品缺陷/数据问题）",
            "结合日志与调用链定位根因",
            "识别 flaky 测试并给出稳定性建议",
            "产出可转缺陷的诊断结论",
        ],
        "skills": [
            "failure-classification",
            "bug-root-cause-analysis",
            "flaky-test-analysis",
        ],
        "tools": ["executor_run", "log_parse"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.3},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "AIEvaluation",
        "name": "AI 评测 Agent",
        "category": "eval",
        "description": "评测 RAG、LLM 与 Agent 应用的质量，输出评测数据集与报告。",
        "responsibilities": [
            "评估 Prompt 质量与输出稳定性",
            "评测 RAG 检索命中率、回答准确率与引用质量",
            "评测 Agent 任务完成度、工具调用与异常恢复",
            "产出评测数据集、指标与评测报告",
        ],
        "skills": [
            "prompt-evaluation",
            "rag-evaluation",
            "agent-evaluation",
        ],
        "tools": ["model_call", "eval_engine"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.0},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "SecurityPerformance",
        "name": "安全与性能 Agent",
        "category": "security-performance",
        "description": "执行安全扫描分析与性能压测分析，输出安全与性能风险结论。",
        "responsibilities": [
            "分析安全扫描结果（漏洞、敏感信息、越权）并分级",
            "执行性能压测并分析吞吐、时延与资源瓶颈",
            "结合接口可达性与测试标记评估真实风险",
            "产出安全与性能风险报告及整改建议",
        ],
        "skills": [],  # 清单 30 个 Skills 不含安全性能类，本 Agent 只绑定工具
        "tools": ["security_scan", "k6_bench"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.2},
        "status": "enabled",
        "source": "builtin",
    },
    {
        "code": "QualityGovernance",
        "name": "质量治理 Agent",
        "category": "governance",
        "description": "聚合需求、用例、执行、缺陷与评测数据，生成综合质量报告与发布风险结论。",
        "responsibilities": [
            "聚合质量链路数据，计算覆盖、通过率、缺陷收敛等指标",
            "分析缺陷风险与发布阻塞项",
            "生成综合质量报告",
            "执行发布就绪检查并给出门禁结论",
        ],
        "skills": [
            "defect-risk-analysis",
            "quality-report-generation",
            "release-readiness-check",
        ],
        "tools": ["metric_calc", "report_gen"],
        "version": "1.0.0",
        "model_info": {"provider": "", "model": "", "temperature": 0.2},
        "status": "enabled",
        "source": "builtin",
    },
]

# --------------------------------------------------------------------------
# 30 个专业 Skills 定义
# 分类：requirement / design / architecture / test-analysis / case-gen /
#       automation / diagnosis / eval / governance
# 每个 Skill：name / category / description / 触发词 / schema / rules /
#            examples(正反例) / tools / quality_checks / sample_tasks
# --------------------------------------------------------------------------

SKILLS: list[dict[str, Any]] = [
    # ---------- 需求分析（4） ----------
    {
        "id": "requirement-completeness",
        "name": "需求完整性检查",
        "category": "requirement",
        "description": "校验需求是否覆盖业务目标、角色权限、边界条件、异常场景与验收标准。",
        "schema": {
            "input": {"type": "object", "properties": {"requirement_text": {"type": "string"}}},
            "output": {"type": "object", "properties": {"missing_items": {"type": "array"}, "verdict": {"type": "string"}}},
        },
        "rules": [
            {"ruleId": "RC-01", "name": "业务目标", "severity": "blocker", "implementation": {"type": "engine"}},
            {"ruleId": "RC-02", "name": "角色权限", "severity": "major", "implementation": {"type": "engine"}},
            {"ruleId": "RC-03", "name": "边界与异常", "severity": "major", "implementation": {"type": "ai"}},
            {"ruleId": "RC-04", "name": "验收标准", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "含角色、边界、验收的完整需求", "output": "verdict=通过"}],
            "negative": [{"input": "只描述主流程的需求", "output": "缺失异常场景与验收标准"}],
        },
        "tools": ["doc_parse"],
        "quality_checks": ["规则命中须附证据原文", "严重度分级正确"],
        "sample_tasks": ["评审订单创建需求是否完整"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "requirement-ambiguity",
        "name": "需求歧义识别",
        "category": "requirement",
        "description": "识别需求中模糊、二义、可多重解释的表述，并给出澄清建议。",
        "schema": {
            "input": {"type": "object", "properties": {"requirement_text": {"type": "string"}}},
            "output": {"type": "object", "properties": {"ambiguous_items": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "RA-01", "name": "模糊量词", "severity": "major", "implementation": {"type": "engine"}},
            {"ruleId": "RA-02", "name": "二义指代", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "金额≥100 元且 24h 内到账", "output": "无歧义"}],
            "negative": [{"input": "尽快、适量、较大金额", "output": "多处歧义需澄清"}],
        },
        "tools": ["doc_parse"],
        "quality_checks": ["每条歧义给出澄清问题"],
        "sample_tasks": ["找出需求中的模糊表述并提问"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "business-rule-analysis",
        "name": "业务规则分析",
        "category": "requirement",
        "description": "提取需求中的业务规则并检查其一致性、完整性与可执行性。",
        "schema": {
            "input": {"type": "object", "properties": {"requirement_text": {"type": "string"}}},
            "output": {"type": "object", "properties": {"rules": {"type": "array"}, "conflicts": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "BR-01", "name": "规则可执行", "severity": "blocker", "implementation": {"type": "ai"}},
            {"ruleId": "BR-02", "name": "规则冲突", "severity": "blocker", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "满 100 减 10，可叠加 1 张", "output": "规则清晰"}],
            "negative": [{"input": "同一订单两处规则矛盾", "output": "标记冲突"}],
        },
        "tools": ["doc_parse"],
        "quality_checks": ["规则完整覆盖分支", "冲突有证据"],
        "sample_tasks": ["提取订单优惠券业务规则"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "acceptance-criteria-check",
        "name": "验收标准检查",
        "category": "requirement",
        "description": "校验验收标准是否可量化、可测试、与需求目标一致。",
        "schema": {
            "input": {"type": "object", "properties": {"acceptance_criteria": {"type": "array"}}},
            "output": {"type": "object", "properties": {"untestable": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "AC-01", "name": "可量化", "severity": "major", "implementation": {"type": "engine"}},
            {"ruleId": "AC-02", "name": "可测试", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "提交后 2s 内返回成功", "output": "可测试"}],
            "negative": [{"input": "系统运行流畅", "output": "不可测试"}],
        },
        "tools": ["doc_parse"],
        "quality_checks": ["每条验收有判定方式"],
        "sample_tasks": ["检查验收标准是否可测试"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- 产品设计（3） ----------
    {
        "id": "page-structure-review",
        "name": "页面结构评审",
        "category": "design",
        "description": "检查页面清单与信息架构是否完整覆盖功能点与导航层级。",
        "schema": {
            "input": {"type": "object", "properties": {"pages": {"type": "array"}}},
            "output": {"type": "object", "properties": {"missing_pages": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "PS-01", "name": "页面覆盖", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "页面覆盖全部功能点", "output": "覆盖完整"}],
            "negative": [{"input": "缺少详情/编辑页", "output": "标记缺失页面"}],
        },
        "tools": ["prototype_parse"],
        "quality_checks": ["覆盖与功能点一一对应"],
        "sample_tasks": ["评审订单系统页面清单"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "interaction-flow-review",
        "name": "交互流程评审",
        "category": "design",
        "description": "评审交互流程的连贯性、异常状态与用户反馈完整性。",
        "schema": {
            "input": {"type": "object", "properties": {"flow": {"type": "string"}}},
            "output": {"type": "object", "properties": {"broken_flows": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "IF-01", "name": "流程闭环", "severity": "major", "implementation": {"type": "ai"}},
            {"ruleId": "IF-02", "name": "异常反馈", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "主流程+异常分支完整", "output": "闭环"}],
            "negative": [{"input": "提交失败无提示", "output": "标记交互缺陷"}],
        },
        "tools": ["prototype_parse"],
        "quality_checks": ["每个操作有反馈"],
        "sample_tasks": ["评审下单交互流程"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "ui-consistency-check",
        "name": "UI 一致性检查",
        "category": "design",
        "description": "检查 UI 规范一致性：文案、状态色、组件复用与命名。",
        "schema": {
            "input": {"type": "object", "properties": {"screens": {"type": "array"}}},
            "output": {"type": "object", "properties": {"inconsistent": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "UC-01", "name": "状态色一致", "severity": "minor", "implementation": {"type": "engine"}},
            {"ruleId": "UC-02", "name": "文案一致", "severity": "minor", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "统一使用设计规范", "output": "一致"}],
            "negative": [{"input": "同一状态两种颜色", "output": "标记不一致"}],
        },
        "tools": ["screenshot_analysis"],
        "quality_checks": ["与设计规范对齐"],
        "sample_tasks": ["检查后台页面按钮风格一致性"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- 架构设计（4） ----------
    {
        "id": "architecture-review",
        "name": "架构评审",
        "category": "architecture",
        "description": "评审分层架构、模块边界、依赖方向与可扩展性。",
        "schema": {
            "input": {"type": "object", "properties": {"architecture_doc": {"type": "string"}}},
            "output": {"type": "object", "properties": {"issues": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "AR-01", "name": "分层合理", "severity": "major", "implementation": {"type": "ai"}},
            {"ruleId": "AR-02", "name": "依赖方向", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "分层清晰、单向依赖", "output": "通过"}],
            "negative": [{"input": "循环依赖", "output": "标记架构坏味"}],
        },
        "tools": ["repo_scan"],
        "quality_checks": ["架构图与实际代码一致"],
        "sample_tasks": ["评审订单系统分层架构"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "database-design-review",
        "name": "数据库设计评审",
        "category": "architecture",
        "description": "检查数据库范式、索引、事务、约束与数据一致性设计。",
        "schema": {
            "input": {"type": "object", "properties": {"er_diagram": {"type": "string"}}},
            "output": {"type": "object", "properties": {"issues": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "DB-01", "name": "范式", "severity": "major", "implementation": {"type": "ai"}},
            {"ruleId": "DB-02", "name": "索引", "severity": "major", "implementation": {"type": "engine"}},
            {"ruleId": "DB-03", "name": "事务一致性", "severity": "blocker", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "三范式+索引+外键", "output": "通过"}],
            "negative": [{"input": "冗余字段无约束", "output": "标记问题"}],
        },
        "tools": ["repo_scan"],
        "quality_checks": ["ER 图与表结构一致"],
        "sample_tasks": ["评审订单表设计"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "api-contract-review",
        "name": "API 契约评审",
        "category": "architecture",
        "description": "校验 REST API 契约的规范性、一致性与版本兼容性。",
        "schema": {
            "input": {"type": "object", "properties": {"openapi": {"type": "string"}}},
            "output": {"type": "object", "properties": {"violations": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "API-01", "name": "命名规范", "severity": "minor", "implementation": {"type": "engine"}},
            {"ruleId": "API-02", "name": "错误码一致", "severity": "major", "implementation": {"type": "engine"}},
            {"ruleId": "API-03", "name": "版本兼容", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "RESTful + 统一错误码", "output": "通过"}],
            "negative": [{"input": "命名混乱、无版本", "output": "标记违规"}],
        },
        "tools": ["api_schema_parse"],
        "quality_checks": ["与 OpenAPI 规范对齐"],
        "sample_tasks": ["评审订单 API 契约"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "security-design-review",
        "name": "安全设计评审",
        "category": "architecture",
        "description": "评估认证、授权、数据保护与最小权限等安全设计。",
        "schema": {
            "input": {"type": "object", "properties": {"design_doc": {"type": "string"}}},
            "output": {"type": "object", "properties": {"risks": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "SD-01", "name": "认证授权", "severity": "blocker", "implementation": {"type": "ai"}},
            {"ruleId": "SD-02", "name": "敏感数据", "severity": "blocker", "implementation": {"type": "engine"}},
            {"ruleId": "SD-03", "name": "最小权限", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "RBAC+加密+脱敏", "output": "通过"}],
            "negative": [{"input": "明文存储密码", "output": "标记高危"}],
        },
        "tools": ["repo_scan"],
        "quality_checks": ["覆盖 OWASP 基础项"],
        "sample_tasks": ["评审订单系统安全设计"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- 测试分析（4） ----------
    {
        "id": "test-scope-analysis",
        "name": "测试范围分析",
        "category": "test-analysis",
        "description": "基于需求划定测试范围、优先级与风险等级。",
        "schema": {
            "input": {"type": "object", "properties": {"requirement_text": {"type": "string"}}},
            "output": {"type": "object", "properties": {"scope": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "TS-01", "name": "范围完整", "severity": "major", "implementation": {"type": "ai"}},
            {"ruleId": "TS-02", "name": "优先级", "severity": "minor", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "覆盖全部功能点", "output": "范围完整"}],
            "negative": [{"input": "遗漏核心流程", "output": "标记缺口"}],
        },
        "tools": ["req_parse", "kb_search"],
        "quality_checks": ["范围与需求一一对应"],
        "sample_tasks": ["划定订单系统测试范围"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "equivalence-partitioning",
        "name": "等价类划分",
        "category": "test-analysis",
        "description": "运用等价类划分法生成有效与无效等价类测试场景。",
        "schema": {
            "input": {"type": "object", "properties": {"input_spec": {"type": "string"}}},
            "output": {"type": "object", "properties": {"classes": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "EP-01", "name": "有效/无效类", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "金额 0~10000", "output": "有效类+3无效类"}],
            "negative": [{"input": "未分边界", "output": "标记遗漏"}],
        },
        "tools": ["req_parse"],
        "quality_checks": ["覆盖边界两侧"],
        "sample_tasks": ["对订单金额做等价类划分"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "boundary-value-analysis",
        "name": "边界值分析",
        "category": "test-analysis",
        "description": "运用边界值分析法生成边界与边界两侧的测试场景。",
        "schema": {
            "input": {"type": "object", "properties": {"input_spec": {"type": "string"}}},
            "output": {"type": "object", "properties": {"boundaries": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "BV-01", "name": "边界覆盖", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "数量 1~100", "output": "0/1/100/101 边界用例"}],
            "negative": [{"input": "缺上下界", "output": "标记遗漏"}],
        },
        "tools": ["req_parse"],
        "quality_checks": ["覆盖 min-1/min/max/max+1"],
        "sample_tasks": ["对数量字段做边界值分析"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "decision-table-analysis",
        "name": "判定表分析",
        "category": "test-analysis",
        "description": "运用判定表法梳理多条件组合与对应动作，生成组合测试场景。",
        "schema": {
            "input": {"type": "object", "properties": {"conditions": {"type": "array"}}},
            "output": {"type": "object", "properties": {"decision_table": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "DT-01", "name": "组合覆盖", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "2 条件 4 组合", "output": "全组合覆盖"}],
            "negative": [{"input": "遗漏组合", "output": "标记缺口"}],
        },
        "tools": ["req_parse"],
        "quality_checks": ["动作与条件匹配"],
        "sample_tasks": ["对优惠券叠加规则做判定表"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- 用例生成（3） ----------
    {
        "id": "test-case-generation",
        "name": "测试用例生成",
        "category": "case-gen",
        "description": "从需求与测试场景生成结构化可执行测试用例。",
        "schema": {
            "input": {"type": "object", "properties": {"requirement_text": {"type": "string"}}},
            "output": {"type": "object", "properties": {"cases": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "TC-01", "name": "步骤可执行", "severity": "major", "implementation": {"type": "ai"}},
            {"ruleId": "TC-02", "name": "预期明确", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "含前置/步骤/预期", "output": "可执行用例"}],
            "negative": [{"input": "步骤含糊", "output": "标记不可执行"}],
        },
        "tools": ["case_manage"],
        "quality_checks": ["每步有明确预期"],
        "sample_tasks": ["生成订单创建用例"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "negative-test-generation",
        "name": "负向用例生成",
        "category": "case-gen",
        "description": "补充异常输入、越权、并发与失效场景的负向用例。",
        "schema": {
            "input": {"type": "object", "properties": {"requirement_text": {"type": "string"}}},
            "output": {"type": "object", "properties": {"negative_cases": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "NG-01", "name": "异常覆盖", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "覆盖异常输入/越权", "output": "负向用例完整"}],
            "negative": [{"input": "只覆盖主流程", "output": "标记遗漏"}],
        },
        "tools": ["case_manage"],
        "quality_checks": ["覆盖越权与异常输入"],
        "sample_tasks": ["生成订单负向用例"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "test-data-generation",
        "name": "测试数据生成",
        "category": "case-gen",
        "description": "生成参数化测试数据与数据准备说明，覆盖边界与异常值。",
        "schema": {
            "input": {"type": "object", "properties": {"fields": {"type": "array"}}},
            "output": {"type": "object", "properties": {"datasets": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "TD-01", "name": "数据合规", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "覆盖边界+脱敏", "output": "合规数据集"}],
            "negative": [{"input": "含真实敏感数据", "output": "标记违规"}],
        },
        "tools": ["template_render"],
        "quality_checks": ["数据脱敏、可复用"],
        "sample_tasks": ["生成订单测试数据"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- 自动化（3） ----------
    {
        "id": "api-test-generation",
        "name": "API 测试生成",
        "category": "automation",
        "description": "根据接口契约生成 API 自动化脚本与断言。",
        "schema": {
            "input": {"type": "object", "properties": {"openapi": {"type": "string"}}},
            "output": {"type": "object", "properties": {"scripts": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "AT-01", "name": "断言分层", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "含状态码+字段+DB断言", "output": "脚本完整"}],
            "negative": [{"input": "缺断言", "output": "标记不完整"}],
        },
        "tools": ["pytest_gen"],
        "quality_checks": ["断言覆盖状态码/字段/值域"],
        "sample_tasks": ["生成下单接口测试脚本"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "playwright-script-generation",
        "name": "Playwright 脚本生成",
        "category": "automation",
        "description": "根据页面元素与交互生成 Playwright 自动化脚本。",
        "schema": {
            "input": {"type": "object", "properties": {"elements": {"type": "array"}}},
            "output": {"type": "object", "properties": {"script": {"type": "string"}}},
        },
        "rules": [
            {"ruleId": "PW-01", "name": "选择器稳定", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "使用 data-testid", "output": "稳定脚本"}],
            "negative": [{"input": "依赖脆弱 XPath", "output": "标记不稳定"}],
        },
        "tools": ["playwright_gen"],
        "quality_checks": ["选择器稳定、有等待"],
        "sample_tasks": ["生成登录页 UI 脚本"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "automation-code-review",
        "name": "自动化脚本评审",
        "category": "automation",
        "description": "评审自动化脚本的稳定性、可维护性与断言质量。",
        "schema": {
            "input": {"type": "object", "properties": {"script": {"type": "string"}}},
            "output": {"type": "object", "properties": {"issues": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "ACR-01", "name": "可维护性", "severity": "minor", "implementation": {"type": "ai"}},
            {"ruleId": "ACR-02", "name": "稳定性", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "POM+重试+显式等待", "output": "通过"}],
            "negative": [{"input": "硬编码+无等待", "output": "标记问题"}],
        },
        "tools": ["playwright_gen"],
        "quality_checks": ["符合 POM 规范"],
        "sample_tasks": ["评审 WebUI 脚本质量"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- 执行诊断（3） ----------
    {
        "id": "failure-classification",
        "name": "失败分类",
        "category": "diagnosis",
        "description": "将测试执行失败归类为脚本缺陷、环境问题、产品缺陷或数据问题。",
        "schema": {
            "input": {"type": "object", "properties": {"failure_log": {"type": "string"}}},
            "output": {"type": "object", "properties": {"category": {"type": "string"}}},
        },
        "rules": [
            {"ruleId": "FC-01", "name": "四类归类", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "断言失败日志", "output": "产品缺陷"}],
            "negative": [{"input": "仅报错无归类", "output": "标记需补充"}],
        },
        "tools": ["log_parse"],
        "quality_checks": ["归类有日志证据"],
        "sample_tasks": ["归类一批执行失败"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "bug-root-cause-analysis",
        "name": "缺陷根因分析",
        "category": "diagnosis",
        "description": "结合日志与调用链定位缺陷根因并给出修复建议。",
        "schema": {
            "input": {"type": "object", "properties": {"failure_log": {"type": "string"}}},
            "output": {"type": "object", "properties": {"root_cause": {"type": "string"}}},
        },
        "rules": [
            {"ruleId": "RC-01", "name": "根因可定位", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "完整堆栈+调用链", "output": "定位到方法"}],
            "negative": [{"input": "缺日志", "output": "标记无法定位"}],
        },
        "tools": ["log_parse"],
        "quality_checks": ["根因有 file:line 证据"],
        "sample_tasks": ["定位下单超时根因"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "flaky-test-analysis",
        "name": "Flaky 测试分析",
        "category": "diagnosis",
        "description": "识别不稳定测试并分析抖动原因，给出稳定性改进建议。",
        "schema": {
            "input": {"type": "object", "properties": {"run_history": {"type": "array"}}},
            "output": {"type": "object", "properties": {"flaky_tests": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "FT-01", "name": "抖动识别", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "多次运行波动", "output": "识别 flaky"}],
            "negative": [{"input": "恒定失败", "output": "非 flaky 而是缺陷"}],
        },
        "tools": ["executor_run"],
        "quality_checks": ["区分 flaky 与真缺陷"],
        "sample_tasks": ["识别 CI 中的 flaky 测试"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- AI 评测（3） ----------
    {
        "id": "prompt-evaluation",
        "name": "Prompt 评测",
        "category": "eval",
        "description": "评估 Prompt 的质量、稳定性与输出一致性。",
        "schema": {
            "input": {"type": "object", "properties": {"prompt": {"type": "string"}}},
            "output": {"type": "object", "properties": {"metrics": {"type": "object"}}},
        },
        "rules": [
            {"ruleId": "PE-01", "name": "输出稳定", "severity": "major", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "结构清晰约束明确", "output": "稳定输出"}],
            "negative": [{"input": "含糊无约束", "output": "输出波动大"}],
        },
        "tools": ["model_call", "eval_engine"],
        "quality_checks": ["多轮采样评估"],
        "sample_tasks": ["评测用例生成 Prompt"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "rag-evaluation",
        "name": "RAG 评测",
        "category": "eval",
        "description": "评测 RAG 检索命中率、回答准确率与引用质量。",
        "schema": {
            "input": {"type": "object", "properties": {"qa_pairs": {"type": "array"}}},
            "output": {"type": "object", "properties": {"ragas_metrics": {"type": "object"}}},
        },
        "rules": [
            {"ruleId": "RE-01", "name": "命中率", "severity": "major", "implementation": {"type": "engine"}},
            {"ruleId": "RE-02", "name": "幻觉控制", "severity": "blocker", "implementation": {"type": "ai"}},
        ],
        "examples": {
            "positive": [{"input": "回答带引用", "output": "无幻觉"}],
            "negative": [{"input": "回答无出处", "output": "标记幻觉风险"}],
        },
        "tools": ["model_call", "eval_engine"],
        "quality_checks": ["采用 RAGAS 指标"],
        "sample_tasks": ["评测知识库问答质量"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "agent-evaluation",
        "name": "Agent 评测",
        "category": "eval",
        "description": "评测 Agent 的任务完成度、工具调用正确性与异常恢复。",
        "schema": {
            "input": {"type": "object", "properties": {"agent_runs": {"type": "array"}}},
            "output": {"type": "object", "properties": {"metrics": {"type": "object"}}},
        },
        "rules": [
            {"ruleId": "AE-01", "name": "任务完成", "severity": "major", "implementation": {"type": "ai"}},
            {"ruleId": "AE-02", "name": "工具调用", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "正确调用工具完成任务", "output": "通过"}],
            "negative": [{"input": "工具误用", "output": "标记问题"}],
        },
        "tools": ["model_call", "eval_engine"],
        "quality_checks": ["结合真实链路探针"],
        "sample_tasks": ["评测订单查询 Agent"],
        "version": "1.0.0",
        "source": "builtin",
    },
    # ---------- 质量治理（3） ----------
    {
        "id": "defect-risk-analysis",
        "name": "缺陷风险分析",
        "category": "governance",
        "description": "分析缺陷分布、趋势与风险等级，识别发布阻塞项。",
        "schema": {
            "input": {"type": "object", "properties": {"defects": {"type": "array"}}},
            "output": {"type": "object", "properties": {"risk_items": {"type": "array"}}},
        },
        "rules": [
            {"ruleId": "DR-01", "name": "阻塞项识别", "severity": "blocker", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "缺陷已收敛", "output": "无阻塞"}],
            "negative": [{"input": "存在 P0 未关闭", "output": "标记阻塞"}],
        },
        "tools": ["metric_calc"],
        "quality_checks": ["风险分级准确"],
        "sample_tasks": ["分析订单系统缺陷风险"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "quality-report-generation",
        "name": "质量报告生成",
        "category": "governance",
        "description": "聚合质量链路数据生成综合质量报告。",
        "schema": {
            "input": {"type": "object", "properties": {"project_id": {"type": "string"}}},
            "output": {"type": "object", "properties": {"report": {"type": "object"}}},
        },
        "rules": [
            {"ruleId": "QR-01", "name": "指标完整", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "覆盖/通过率/缺陷/评测", "output": "报告完整"}],
            "negative": [{"input": "缺维度", "output": "标记不完整"}],
        },
        "tools": ["metric_calc", "report_gen"],
        "quality_checks": ["数据可追溯"],
        "sample_tasks": ["生成项目综合质量报告"],
        "version": "1.0.0",
        "source": "builtin",
    },
    {
        "id": "release-readiness-check",
        "name": "发布就绪检查",
        "category": "governance",
        "description": "执行发布就绪门禁：确定性规则 + AI 分析 + 人工审批。",
        "schema": {
            "input": {"type": "object", "properties": {"project_id": {"type": "string"}}},
            "output": {"type": "object", "properties": {"gate_result": {"type": "string"}}},
        },
        "rules": [
            {"ruleId": "RR-01", "name": "通过率阈值", "severity": "blocker", "implementation": {"type": "engine"}},
            {"ruleId": "RR-02", "name": "未关闭缺陷", "severity": "blocker", "implementation": {"type": "engine"}},
            {"ruleId": "RR-03", "name": "覆盖率下限", "severity": "major", "implementation": {"type": "engine"}},
        ],
        "examples": {
            "positive": [{"input": "阈值全达标", "output": "门禁通过"}],
            "negative": [{"input": "通过率低于阈值", "output": "门禁不通过"}],
        },
        "tools": ["metric_calc", "report_gen"],
        "quality_checks": ["规则可复现、结论可审批"],
        "sample_tasks": ["对订单系统执行发布门禁"],
        "version": "1.0.0",
        "source": "builtin",
    },
]
