from __future__ import annotations

from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class RequirementCreate(BaseModel):
    title: str = Field(min_length=1)
    priority: Literal["P0", "P1", "P2"] = "P1"
    description: str = ""
    owner: str = "张伟"
    docName: str | None = None


class GenerateRequest(BaseModel):
    kind: Literal["prototype", "api"]


class YamlSave(BaseModel):
    yaml: str


class TestCaseCreate(BaseModel):
    title: str = Field(min_length=1)
    module: str = "会员"
    type: str = "正向"
    priority: Literal["P0", "P1", "P2"] = "P1"
    precondition: str = ""
    steps: list[str] = Field(default_factory=list)
    expected: str = ""
    source: str = "手工"
    owner: str = "张伟"
    # 测试类型：api=API 测试用例（可自动运行）；functional=功能测试用例（人工执行）
    caseType: Literal["api", "functional"] | None = None
    protocol: str | None = None
    target: str | None = None
    operation: str | None = None
    grpcProto: str | None = None
    thriftIdl: str | None = None
    thriftTransport: str | None = None
    thriftProtocol: str | None = None
    dubboInterface: str | None = None
    dubboMethod: str | None = None
    dubboParameterTypes: list[str] | None = None
    dubboRegistry: str | None = None
    dubboGroup: str | None = None
    dubboVersion: str | None = None
    dubboToken: str | None = None
    designMethod: str | None = None
    relatedApi: str | None = None
    testData: str | None = None
    dbCheck: str | None = None
    # BDD 组织：未填写时由模块/接口/标题派生
    feature: str | None = None
    story: str | None = None
    tags: list[str] | None = None
    # 来源章节：需求详情按验收标准/非功能需求/异常与边界精准跳转用例列表
    sourceSection: Literal["acceptance", "nfr", "exception"] | None = None
    assertions: list[dict[str, Any]] = Field(default_factory=list)
    extractions: list[dict[str, Any]] = Field(default_factory=list)
    middlewareChecks: list[dict[str, Any]] = Field(default_factory=list)
    requestBody: dict[str, Any] | None = None
    requestMessages: list[dict[str, Any]] | None = None
    requestHeaders: dict[str, str] | None = None
    requestQuery: str | None = None


class TestCaseUpdate(BaseModel):
    title: str | None = None
    module: str | None = None
    type: str | None = None
    priority: Literal["P0", "P1", "P2"] | None = None
    status: str | None = None
    version: str | None = None
    precondition: str | None = None
    steps: list[str] | None = None
    expected: str | None = None
    source: str | None = None
    owner: str | None = None
    caseType: Literal["api", "functional"] | None = None
    protocol: str | None = None
    target: str | None = None
    operation: str | None = None
    grpcProto: str | None = None
    thriftIdl: str | None = None
    thriftTransport: str | None = None
    thriftProtocol: str | None = None
    dubboInterface: str | None = None
    dubboMethod: str | None = None
    dubboParameterTypes: list[str] | None = None
    dubboRegistry: str | None = None
    dubboGroup: str | None = None
    dubboVersion: str | None = None
    dubboToken: str | None = None
    designMethod: str | None = None
    relatedApi: str | None = None
    testData: str | None = None
    dbCheck: str | None = None
    feature: str | None = None
    story: str | None = None
    tags: list[str] | None = None
    sourceSection: Literal["acceptance", "nfr", "exception"] | None = None
    assertions: list[dict[str, Any]] | None = None
    extractions: list[dict[str, Any]] | None = None
    middlewareChecks: list[dict[str, Any]] | None = None
    requestBody: dict[str, Any] | None = None
    requestMessages: list[dict[str, Any]] | None = None
    requestHeaders: dict[str, str] | None = None
    requestQuery: str | None = None


class ApiBatchFilters(BaseModel):
    module: str | None = None
    priority: Literal["P0", "P1", "P2"] | None = None
    type: str | None = None
    lastVerdict: str | None = None
    keyword: str | None = None
    relatedApi: str | None = None
    requirementId: str | None = None
    caseIds: list[str] | None = None


class ApiBatchOptions(BaseModel):
    retries: int = Field(default=0, ge=0, le=1)
    stopOnFail: bool = False


class ApiBatchRunRequest(BaseModel):
    filters: ApiBatchFilters = Field(default_factory=ApiBatchFilters)
    options: ApiBatchOptions = Field(default_factory=ApiBatchOptions)
    trigger: Literal["batch", "api"] = "batch"


class PocMinimalRequest(BaseModel):
    """最小 POC：一条需求 + 一个已登记接口，自动生成用例/脚本并执行一轮。"""
    requirementTitle: str = Field(min_length=1)
    requirementDescription: str = ""
    priority: Literal["P0", "P1", "P2"] = "P1"
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(min_length=1)
    requestQuery: str = ""
    requestBody: dict[str, Any] | None = None
    assertions: list[dict[str, Any]] | None = None


class CaseRunRequest(BaseModel):
    """用例运行请求：force 用于放行删除类写操作；envId 指定环境台账。"""
    force: bool = False
    envId: str = ""
    # 人工执行结果（功能测试用例）：verdict ∈ 通过/失败/阻塞
    manualVerdict: Literal["通过", "失败", "阻塞"] | None = None
    manualNote: str | None = None


class GenerateCasesRequest(BaseModel):
    source: str = "需求文档"
    requirementId: str | None = None
    # 双引擎：external=外部 AI API；internal=系统内部逻辑（基于 PRD+追溯链）
    engine: Literal["external", "internal"] = "external"
    strategies: list[str] = Field(default_factory=lambda: ["正向流程", "边界值", "异常场景"])
    rag: bool = True
    model: str | None = None
    # 关联的其他需求 ID（生成用例时一并绑定，便于跨需求追溯）
    relatedRequirementIds: list[str] = Field(default_factory=list)
    # 追溯图谱增强（P2 检索出口）：把命中的接口契约/读写表/代码位置注入上下文，防臆造
    trace: bool = True
    traceTokens: int = Field(default=2000, ge=256, le=8000)
    # 固定不可变需求版本；为空时保留未版本化普通草稿兼容路径
    requirementVersionId: str | None = None
    requirementScope: Literal["current", "descendants"] = "current"


class AgentCaseGenerateRequest(BaseModel):
    """测试工程师 AGENT 生成请求：requirementId 为空时为全量（补无用例的需求）。"""
    requirementId: str | None = None
    dryRun: bool = False
    overwrite: bool = False
    # 从 dry-run 预览里人工确认放行的「疑似重复」标题；默认仍按标题精确去重
    includeTitles: list[str] = Field(default_factory=list)
    requirementVersionId: str | None = None
    requirementScope: Literal["current", "descendants"] = "current"


class ReviewSubmit(BaseModel):
    cases: list[dict[str, Any]] = Field(default_factory=list)


class ReviewDecision(BaseModel):
    action: Literal["通过", "驳回"]
    comment: str = ""


class ApiDefCreate(BaseModel):
    method: Literal["GET", "POST", "PUT", "DELETE", "PATCH"] = "GET"
    path: str = Field(min_length=1)
    name: str = Field(min_length=1)
    module: str = "用户"


class ImportYaml(BaseModel):
    yaml: str = Field(min_length=1)
    module: str = "导入"


class ApiSend(BaseModel):
    protocol: str = "http"
    method: str = "POST"
    url: str = ""
    body: str = ""
    operation: str = ""
    proto: str = ""
    transport: str = ""
    serialization: str = ""
    dubboInterface: str = ""
    dubboMethod: str = ""
    dubboParameterTypes: list[str] = Field(default_factory=list)
    dubboRegistry: str = ""
    dubboGroup: str = ""
    dubboVersion: str = ""
    dubboToken: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    # 鉴权注入：admin=管理端身份 / customer=C 端会员 / none=不注入（由 headers 自带）
    auth: Literal["admin", "customer", "none"] = "none"
    assertions: list[dict[str, Any]] | int = 0


class ApiSampleRequest(BaseModel):
    method: str = "GET"
    path: str = Field(min_length=1)


class SuiteCreate(BaseModel):
    name: str = Field(min_length=1)
    cron: str = "0 2 * * *"
    count: int = 10
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    status: str = "启用"
    caseIds: list[str] = Field(default_factory=list)


class SuiteUpdate(BaseModel):
    name: str | None = None
    cron: str | None = None
    count: int | None = None
    description: str | None = None
    tags: list[str] | None = None
    status: str | None = None
    caseIds: list[str] | None = None


class ElementCreate(BaseModel):
    pageId: str
    name: str
    selectorType: Literal["CSS", "XPath", "Text"] = "CSS"
    selectorValue: str


class ScriptCreate(BaseModel):
    name: str
    content: str
    framework: str = "Playwright + POM"


class ScriptUpdate(BaseModel):
    content: str


class RunRequest(BaseModel):
    scriptId: str
    browser: str = "Chromium"


class RecorderStepIn(BaseModel):
    action: str
    target: str
    value: str = ""


class FlowSave(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)


class AppRunRequest(BaseModel):
    flow: str
    device: str = "Pixel 7"


class UiCompileRequest(BaseModel):
    """批量编译功能测试用例为 UI 自动化脚本 IR。"""
    caseIds: list[str] = Field(default_factory=list)  # 空=全部功能测试用例
    overwrite: bool = False


class UiRunRequest(BaseModel):
    """执行已编译的 UI 自动化用例。"""
    caseIds: list[str] = Field(default_factory=list)
    delayMs: int | None = None  # 步骤间延时，默认 300ms


class UiRunOneRequest(BaseModel):
    """单条用例真实执行（页面上选一条 → 逐步跑一遍）。

    与批量不同：这里只需要一条用例的完整回放证据（每步状态、断言、截图），
    写操作用例必须 force=True 显式确认，避免页面误点产生真实订单。
    """
    caseId: str
    delayMs: int | None = None
    force: bool = False


class UiRunStartRequest(BaseModel):
    model_config = {"extra": "forbid"}
    caseId: str = Field(min_length=1)
    delayMs: int = Field(default=300, ge=0, le=2000)
    force: bool = False
    idempotencyKey: str = Field(min_length=8, max_length=120)


class UiBatchRequest(BaseModel):
    """批量真实执行（100+ 条场景）：后台任务 + 轮询进度。"""
    limit: int = Field(default=20, ge=1, le=500)
    maxWrite: int = Field(default=3, ge=0, le=50)   # 下单/支付类写操作配额
    delayMs: int | None = None
    caseIds: list[str] = Field(default_factory=list)
    # 只跑"页面已人工确认绑定"的用例：把质量指标落到执行策略上
    onlyConfirmed: bool = False


class ToolRun(BaseModel):
    params: dict[str, str] = Field(default_factory=dict)


class KbCreate(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""
    embedding: str = "bge-m3"


class RecallRequest(BaseModel):
    mode: Literal["keyword", "hybrid"] = "keyword"
    rerank: bool = False
    query: str
    topK: int = 5
    kbId: str | None = None


class ConversationCreate(BaseModel):
    title: str = "新会话"


class RenameRequest(BaseModel):
    title: str


class ChatConfigModel(BaseModel):
    retrievalMode: Literal["keyword", "hybrid"] = "keyword"
    rerank: bool = False
    model: str = "GPT-4o"
    kbIds: list[str] = Field(default_factory=list)
    systemPrompt: str = ""


class UserLLMConfigUpdate(BaseModel):
    """用户级 LLM 配置更新。apiKey 传空串表示清除，不传表示保持原值。"""

    model: str | None = None
    apiKey: str | None = None
    baseUrl: str | None = None


class ChatSend(BaseModel):
    text: str = Field(min_length=1)


class WorkflowSave(BaseModel):
    name: str = Field(min_length=1)
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    description: str = ""


class WorkflowRunRequest(BaseModel):
    name: str = "未命名工作流"
    nodes: list[dict[str, Any]] = Field(default_factory=list)


class InviteMember(BaseModel):
    name: str = Field(min_length=1)
    email: str = Field(min_length=1)
    dept: str = ""
    role: Literal["管理员", "开发者", "评审者", "只读"] = "开发者"


class RoleUpdate(BaseModel):
    role: Literal["管理员", "开发者", "评审者", "只读"]


class PermissionsUpdate(BaseModel):
    permissions: list[str] = Field(default_factory=list)


class ProfileUpdate(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    title: str | None = None
    dept: str | None = None
    role: str | None = None
    bio: str | None = None


class PasswordChange(BaseModel):
    oldPassword: str
    newPassword: str


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1)


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1)
    models: str = ""
    apiKey: str = ""
    baseUrl: str = ""


class ProviderUpdate(BaseModel):
    name: str | None = None
    models: str | None = None
    apiKey: str | None = None
    baseUrl: str | None = None


class RoutingSave(BaseModel):
    rules: list[dict[str, Any]] = Field(default_factory=list)


class UserCreate(BaseModel):
    email: str = Field(min_length=1)
    role: Literal["管理员", "开发者", "评审者", "只读"] = "开发者"
    dept: str = ""


class ChannelCreate(BaseModel):
    name: str = Field(min_length=1)
    type: str = "飞书 Webhook"
    event: str = "任务失败"
    target: str = ""


class NotificationSettings(BaseModel):
    enabled: bool = True


class TemplateSave(BaseModel):
    """消息模板保存。event='*' 表示通配事件，channelType='*' 表示通配渠道。"""

    event: str = "*"
    channelType: str = "*"
    titleTpl: str = ""
    bodyTpl: str = ""
    enabled: bool = True
    context: dict[str, Any] = Field(default_factory=dict)


class TemplatePreview(BaseModel):
    context: dict[str, Any] = Field(default_factory=dict)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1)
    password: str = Field(min_length=1)


class InviteCreate(BaseModel):
    email: str = Field(min_length=1)
    role: Literal["管理员", "开发者", "评审者", "只读"] = "开发者"


class InviteAccept(BaseModel):
    token: str = Field(min_length=1)
    name: str = Field(min_length=1)
    password: str = Field(min_length=8)


class RepoSpec(BaseModel):
    """项目创建时随附的代码仓库（一个项目可关联多个工程）。"""
    name: str = Field(min_length=1)
    url: str = Field(min_length=1)
    branch: str = "main"
    # backend 后端服务 / frontend 前端工程 / other
    role: Literal["backend", "frontend", "other"] = "backend"
    system: str = ""


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""
    # git 地址（http(s)/ssh）或本地绝对路径，可选（兼容单仓库）
    repoUrl: str = ""
    repoPath: str = ""
    # 多仓库：微服务上下游 / 前后端分离
    repos: list[RepoSpec] = []


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    repoUrl: str | None = None
    repoPath: str | None = None
    status: Literal["正常", "已归档"] | None = None


class ProjectMemberAssign(BaseModel):
    userId: str
    role: Literal["管理员", "开发者", "评审者", "只读"] = "开发者"


class SplitChild(BaseModel):
    title: str = Field(min_length=1)
    description: str = ""
    priority: Literal["P0", "P1", "P2"] = "P1"
    points: list[str] = Field(default_factory=list)


class SplitConfirm(BaseModel):
    children: list[SplitChild] = Field(default_factory=list)


class SkillUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    prompt: str | None = None
    params: list[dict[str, Any]] | None = None


class McpServerCreate(BaseModel):
    name: str = Field(min_length=1)
    command: str = Field(min_length=1)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    description: str = ""


class McpServerUpdate(BaseModel):
    name: str | None = None
    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    description: str | None = None


class RequirementUpdate(BaseModel):
    title: str | None = None
    priority: Literal["P0", "P1", "P2"] | None = None
    status: str | None = None
    owner: str | None = None
    description: str | None = None


class AgentChatRequest(BaseModel):
    model_config = {"extra": "forbid"}
    message: str = Field(min_length=1, max_length=2000)
    request_id: UUID = Field(default_factory=uuid4)
    conversation_id: str | None = Field(default=None, max_length=100)
    conversation_key: str | None = Field(default=None, max_length=100)
    agent_type: Literal["auto", "product", "knowledge", "order", "supervisor"] = "auto"
    authorization: str | None = Field(default=None, max_length=4096, pattern=r"(?i)^Bearer [^\s]+$")
