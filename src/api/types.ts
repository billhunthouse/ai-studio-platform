/* ============ 通用 ============ */
export type Layer = "global" | "project" | "admin";
export type TaskStatus = "进行中" | "已完成" | "失败" | "已暂停";
export type CasePriority = "P0" | "P1" | "P2";
export type HttpMethod = "GET" | "POST" | "PUT" | "DELETE" | "PATCH";
export type RoleName = "管理员" | "开发者" | "评审者" | "只读";

/* ============ 代码逆向需求恢复 ============ */
export type RequirementSourceKind =
  | "CODE_OBSERVED" | "RUNTIME_OBSERVED" | "DOC_OBSERVED" | "HUMAN_ASSERTED"
  | "RULE_DERIVED" | "MODEL_INFERRED" | "TEMPLATE_DEFAULT" | "UNKNOWN";
export type RequirementSemanticStatus = "observed" | "inferred" | "unknown" | "conflict";
export type RequirementReviewStatus = "pending" | "approved" | "rejected" | "needs_changes";
export type RequirementLifecycleStatus = "active" | "unchanged" | "added" | "modified" | "removed" | "stale";

export interface RequirementSnapshotSummary {
  id: string; repository: string; commit: string; scanRunId: string | null;
  protocolVersion: string; status: string; manifest: Record<string, number>;
  capabilities: Record<string, unknown>; createdAt: string;
}

export interface CandidateRequirement {
  id: string; snapshotId: string; stableKey: string; title: string; kind: string;
  semanticStatus: RequirementSemanticStatus; reviewStatus: RequirementReviewStatus;
  lifecycleStatus: RequirementLifecycleStatus; summary: string;
  attributes: Record<string, unknown>;
}

export interface CandidateClaim {
  id: string; candidateId: string; fieldPath: string; value: unknown;
  sourceKind: RequirementSourceKind; semanticStatus: RequirementSemanticStatus;
  reviewStatus: RequirementReviewStatus; lifecycleStatus: RequirementLifecycleStatus;
  confidence: number; inferenceMethod: string; evidenceRefs: string[];
}

export interface RequirementEvidence {
  id: string; snapshotId: string; evidenceType: string; sourceKind: RequirementSourceKind;
  observation: string; repository: string; commit: string; filePath: string; symbol: string;
  startLine: number; endLine: number; payload: Record<string, unknown>;
}

export interface RequirementSnapshotDocument {
  protocolVersion: string;
  snapshot: Pick<RequirementSnapshotSummary, "id" | "repository" | "commit" | "scanRunId" | "createdAt">;
  candidates: CandidateRequirement[]; claims: CandidateClaim[]; evidence: RequirementEvidence[];
  capabilities: Record<string, unknown>;
}

export interface RequirementVersion {
  id: string; candidateId: string; requirementId: string | null; version: number;
  document: Record<string, unknown>; approvedClaims: Array<Record<string, unknown>>; createdAt: string;
}

export interface RequirementDrift {
  id: string; fromSnapshotId: string; toSnapshotId: string; stableKey: string; fieldPath: string;
  driftStatus: "added" | "modified" | "removed" | "conflict" | "insufficient_evidence";
  beforeValue: unknown; afterValue: unknown; resolutionStatus: string; resolution: Record<string, unknown> | null;
}

export interface PageResult<T> {
  total: number;
  items: T[];
}

/* ============ 项目 / 团队 ============ */
export interface Project {
  id: string;
  name: string;
  description: string;
  /** 代码仓库地址（git URL 或本地绝对路径），项目空间创建时可填 */
  repoUrl: string;
  /** 本地仓库路径：仓库接入克隆后自动绑定，变更影响页自动带出 */
  repoPath: string;
  status: string;
  requirementCount: number;
  caseCount: number;
  apiCount: number;
  taskCount: number;
  passRate: number;
  members: { userId: string; name: string; role: RoleName }[];
}

export interface Member {
  id: string;
  name: string;
  email: string;
  role: RoleName;
  dept: string;
  projectCount: number;
  status: string;
  lastLogin: string;
}

export interface Role {
  name: RoleName;
  description: string;
  memberCount: number;
  permissions: string[];
}

/* ============ 需求 / 生成 ============ */
export interface Requirement {
  id: string;
  projectId?: string;
  parentId?: string | null;
  kind?: "main" | "sub";
  title: string;
  priority: CasePriority;
  status: string;
  owner: string;
  version: string;
  description: string;
  docName?: string;
  /** 业务域（业务模块四级树第 1 层），缺失归入「未分组」 */
  domain?: string;
  /** 所属系统（业务模块四级树第 2 层），缺失归入「未分组」 */
  system?: string;
  /** 来源徽标（后端聚合）：仅文档 / 仅代码 / 文档+代码 / 未标注 */
  sourceBadge?: string;
  /** 实现状态（后端聚合，子需求级）：已实现 / 未实现 / 文档未覆盖 */
  implState?: string;
  points: string[];
  createdAt: string;
  updatedAt: string;
  prototype?: Prototype;
  apiYaml?: string;
  generations: GenerationResult[];
  splitStatus?: string;
  splitProposal?: { children: SplitChild[]; mode?: "ai" | "local" } | null;
  files?: RequirementFile[];
}

export interface RequirementFile {
  id: string;
  filename: string;
  size: number;
  parseStatus: string;
  createdAt: string;
}

export type RequirementApprovalStatus = "未提交" | "待评审" | "通过" | "驳回";

export interface RequirementApprovalEvent {
  id: string;
  round: number;
  action: "提交评审" | "重新提交" | "评审意见" | "通过" | "驳回";
  fromStatus: RequirementApprovalStatus;
  toStatus: RequirementApprovalStatus;
  content: string;
  actor: string;
  createdAt: string;
}

/** 人工需求评审；与 AI 自动质量评估 RequirementReview 独立。 */
export interface RequirementApproval {
  id: string | null;
  requirementId: string;
  status: RequirementApprovalStatus;
  round: number;
  submittedBy: string;
  submittedAt: string;
  decidedBy: string;
  decidedAt: string;
  decisionComment: string;
  events: RequirementApprovalEvent[];
}

/** 需求质量评估结果（对应后端 requirement_reviews 记录） */
export interface RequirementReview {
  id: string;
  requirementId: string;
  title: string;
  /** 0~100 综合分 */
  score: number;
  grade: string;
  verdict: string;
  reviewedAt: string;
  /** 摘要视图（reviewResults 列表）的统计 */
  stats?: ReviewStats;
  /** 完整评估结果（reviewDetail 详情才有） */
  result?: {
    score: number;
    grade: string;
    verdict: string;
    stats: ReviewStats;
    dimensions: ReviewDimension[];
    issues: ReviewIssue[];
  };
}

export interface ReviewStats {
  total: number;
  blocker: number;
  major: number;
  minor: number;
  suggestion: number;
  failedDimensions: string[];
}

export interface ReviewDimension {
  key: string;
  skillId: string;
  name: string;
  weight: number;
  score: number | null;
  summary: string;
  status: string;
  issues?: ReviewIssue[];
}

export interface ReviewIssue {
  severity: string;
  title: string;
  detail: string;
  suggestion: string;
  dimension?: string;
}

/** 项目级质量评估概览（对应后端 /requirements/review/overview） */
export interface ReviewOverview {
  /** 已评估需求数（每条需求取最新一次） */
  evaluatedCount: number;
  /** 综合平均分（可能为 null，尚无评估时） */
  avgScore: number | null;
  /** 等级分布 {"优秀":n,"良好":n,...} */
  gradeDistribution: Record<string, number>;
  /** 判定分布 {"通过":n,"有条件通过":n,"不通过":n} */
  verdictDistribution: Record<string, number>;
  /** 四维度平均分 */
  dimensionAvg: Array<{ name: string; avgScore: number | null; count: number }>;
  /** 问题严重度分布 {blocker,major,minor,suggestion} */
  issueDistribution: Record<string, number>;
  /** 待整改清单（score<60） */
  needsFix: Array<{ requirementId: string; title: string; score: number; grade: string; verdict: string; reviewedAt: string }>;
  /** 高频问题 top N */
  topIssues: Array<{ title: string; count: number }>;
}

export interface SplitChild {
  title: string;
  description: string;
  priority: CasePriority;
  points: string[];
}

export interface PrototypeSection {
  name: string;
  items: string[];
}

export interface PrototypePage {
  name: string;
  sections: PrototypeSection[];
}

export interface Prototype {
  flow: string;
  pages: PrototypePage[];
}

export type ApiSourceType = "SPEC" | "CODE_SCAN" | "DOC_PARSE" | "HUMAN" | "AI_INFER" | "OTEL_RUNTIME";

export interface ApiSourceRef {
  type: ApiSourceType;
  refId: string;
  label: string;
  version?: string;
  at?: string;
  status?: "active" | "stale";
}

export interface ApiContractSchema {
  params?: Array<{ in: string; name: string; type?: string; required?: boolean; description?: string; example?: string }>;
  bodyFields?: Array<{ name: string; type?: string; required?: boolean; description?: string; example?: string }>;
  bodyType?: string;
  wrapper?: string;
  shape?: string;
  fields?: Array<{ name: string; type?: string; required?: boolean; description?: string }>;
}

export interface ApiEndpoint {
  id: string;
  method: HttpMethod;
  path: string;
  summary: string;
  status: string;
  source: string;
  module: string;
  creator: string;
  /** 关联的扫描资产 id（trace_apis），同步扫描接口时写入 */
  traceId?: string;
  service?: string;
  services?: string[];
  requestSchema?: ApiContractSchema;
  responseSchema?: ApiContractSchema;
  authRequirement?: string;
  sources?: ApiSourceRef[];
  primarySource?: ApiSourceType;
  contractSource?: ApiSourceType;
  contractUpdatedAt?: string;
  firstSeenAt?: string;
  lastSeenAt?: string;
  stale?: boolean;
  lockedFields?: string[];
  specIds?: string[];
  /** 人工维护的业务目录：业务域/模块 */
  catalogPath?: string;
  /** 合并后保留的旧路径别名 */
  aliases?: string[];
  /** 已合并到主接口时记录目标 id */
  mergedInto?: string;
  /** 手工新建命中已有接口时返回合并结果 */
  merged?: boolean;
}

export interface ApiDuplicateItem {
  id: string;
  method: string;
  path: string;
  summary: string;
  catalogPath?: string;
  service?: string;
  sources?: ApiSourceRef[];
}

export interface ApiDuplicateGroup {
  method: string;
  signature: string;
  items: ApiDuplicateItem[];
}

export interface ApiDuplicateResult {
  total: number;
  groups: ApiDuplicateGroup[];
}

export interface ApiCatalog {
  id: string;
  path: string;
  order?: number;
  createdAt?: string;
}

export interface ApiCatalogAutoItem {
  id: string;
  method: string;
  path: string;
  summary: string;
  from: string;
  to: string;
}

export interface ApiCatalogAutoPreview {
  total: number;
  items: ApiCatalogAutoItem[];
}

export type ApiSpecStatus = "待处理" | "处理中" | "处理完成" | "处理失败";

export interface ApiSpecEndpoint {
  method: string;
  path: string;
  summary: string;
  description?: string;
  operationId?: string;
  tags?: string[];
  requestSchema?: ApiContractSchema;
  responseSchema?: ApiContractSchema;
  authRequirement?: string;
}

export interface ApiSpec {
  id: string;
  projectId?: string;
  name: string;
  description: string;
  type: string;
  fileName: string;
  size: number;
  status: ApiSpecStatus;
  error: string;
  endpointCount: number;
  endpoints: ApiSpecEndpoint[];
  version: number;
  createdAt: string;
  parsedAt: string;
  taskId?: string;
  createdCount?: number;
  mergedCount?: number;
}

export interface ApiSyncPreviewItem {
  key: string;
  status: "created" | "updated" | "stale" | "conflict" | "unchanged";
  changes: Array<{ field: string; from: unknown; to: unknown; source?: string }>;
  existingId: string | null;
  summary: string;
  service: string;
  method: string;
  path: string;
}

export interface ApiSyncPreview {
  counts: Record<string, number>;
  total: number;
  items: ApiSyncPreviewItem[];
}

export interface ApiSyncApplyResult {
  created: number;
  updated: number;
  stale: number;
  conflict: number;
  unchanged: number;
  skipped: number;
  total: number;
  items: Array<{ key: string; status: string; id?: string }>;
}

export interface CheckItem {
  label: string;
  status: "通过" | "警告" | "失败";
}

export interface GenerationResult {
  id: string;
  kind: "prototype" | "api";
  version: string;
  createdAt: string;
  prototype?: Prototype;
  yaml?: string;
  endpoints?: ApiEndpoint[];
  checks: CheckItem[];
}

/* ============ 测试用例 ============ */
export type CaseOrigin =
  | "endpoint_contract" | "requirement_code" | "mined_requirement"
  | "functional_case" | "api_spec" | "manual" | "debug";

export type CaseBasis = "requirement" | "code_contract" | "api_spec" | "functional_case" | "mined_requirement";

export type CaseSyncState = "synced" | "outdated" | "conflict" | "orphaned";

export type MiddlewareCheckType = "redis" | "mq";

export interface MiddlewareCheck {
  id: string;
  type: MiddlewareCheckType;
  /** Redis Key 表达式 / MQ Topic 或 Queue */
  target: string;
  /** Redis: GET / HGET / TTL / EXISTS；MQ: 消费一条 / 断言存在 */
  command: string;
  /** Redis HGET 的 field */
  field?: string;
  /** 期望值，如 "login:fail:13800000001=1"、"order.created 事件存在" */
  expectation: string;
  enabled: boolean;
  /** 必检：环境未接入时把执行结论降级为无法执行 */
  required?: boolean;
  note?: string;
}

export interface MiddlewareResult {
  type: MiddlewareCheckType;
  target: string;
  command: string;
  expected: string;
  actual: string;
  status: "通过" | "失败" | "未执行" | "错误";
  note?: string;
  required?: boolean;
}

export interface CaseSourceRef {
  type: "endpoint" | "requirement" | "api_spec" | "functional_case" | "mined_feature" | "manual";
  refId: string;
  label: string;
  version?: string;
  at?: string;
}

export interface CaseSyncInfo {
  state: CaseSyncState;
  changedLayers?: CaseBasis[];
  sourceVersion?: string;
  syncedAt?: string;
}

export interface TestCase {
  id: string;
  projectId?: string;
  title: string;
  module: string;
  type: string;
  priority: CasePriority;
  status: string;
  version: string;
  precondition: string;
  steps: string[];
  expected: string;
  source: string;
  owner: string;
  updatedAt: string;
  requirementId?: string;
  relatedRequirementIds?: string[];
  relatedRequirementTitles?: string[];
  sourceRequirementId?: string;
  sourceRequirementVersionId?: string;
  sourceRequirementVersion?: number;
  sourceClaimRefs?: string[];
  sourceEvidenceRefs?: string[];
  sourceTestPointId?: string;
  sourceTestPoint?: { behavior?: unknown; trigger?: unknown; expected?: unknown };
  sourceTrust?: "approved_version" | "unversioned" | string;
  generationId?: string;
  automationFeasibility?: "feasible" | "infeasible" | "needs_assessment" | string;
  automationImplementation?: "not_started" | "skeleton" | "implemented_unverified" | "executable" | string;
  automationVerification?: "never_run" | "passed" | "failed" | "blocked" | "stale" | string;
  automationScriptId?: string;
  automationBlockers?: string[];
  automationCompileSummary?: {
    total: number; executable: number; designChecks: number; unknown: number;
    ready: boolean; uiRunnable: boolean; pageObject: string;
    binding?: Record<string, unknown>; compiledAt: string;
  };
  testDataPlan?: Array<Record<string, unknown>>;
  missingInputs?: string[];
  /** 测试工程师 AGENT 扩展字段 */
  designMethod?: string;
  relatedApi?: string;
  /** 协议：http（默认）/ websocket / grpc；后续扩展 thrift / dubbo */
  protocol?: string;
  /** 非 HTTP 协议目标（gRPC host:port / WebSocket url） */
  target?: string;
  /** gRPC 方法：package.Service/Method */
  operation?: string;
  /** gRPC proto 契约（服务未开 reflection 时使用） */
  grpcProto?: string;
  /** Thrift IDL 与传输/序列化配置 */
  thriftIdl?: string;
  thriftTransport?: string;
  thriftProtocol?: string;
  /** Dubbo sidecar 通用调用配置 */
  dubboInterface?: string;
  dubboMethod?: string;
  dubboParameterTypes?: string[];
  dubboRegistry?: string;
  dubboGroup?: string;
  dubboVersion?: string;
  dubboToken?: string;
  testData?: string;
  dbCheck?: string;
  /** DB 校验模式（landing / no_side_effect / consistency 等，由契约生成时写入） */
  verifyDb?: { mode?: string; fields?: string[]; respPath?: string; [key: string]: unknown };
  /** BDD 展示字段（可选；缺失时按 module / relatedApi / title 回退） */
  feature?: string;
  story?: string;
  /** 判定依据（规范：每条断言必须能指回来源） */
  verify?: string;
  /** 测试类型：api=API 测试用例（可自动运行）；functional=功能测试用例（人工执行） */
  caseType?: "api" | "functional" | "unit" | "pytest" | "mp" | "app";
  /** 来源章节：需求详情按验收标准/非功能需求/异常与边界精准筛选 */
  sourceSection?: "acceptance" | "nfr" | "exception";
  /** 自动评审说明（门禁结论） */
  reviewNote?: string;
  autoReviewed?: boolean;
  /** 单元用例关联的代码方法 */
  methodId?: string;
  /** 独立可运行的 pytest 脚本（API/单元用例生成时产出，执行不依赖平台） */
  script?: string;
  /** 生成来源与证据（阶段一） */
  origin?: CaseOrigin;
  basis?: CaseBasis[];
  sourceRefs?: CaseSourceRef[];
  evidence?: "triangulated" | "dual" | "single";
  fingerprint?: string;
  sync?: CaseSyncInfo;
  manualEdited?: boolean;
  lockedFields?: string[];
  revisionOf?: string;
  assertions?: Assertion[];
  extractions?: Array<{ name: string; expression: string }>;
  /** Redis / MQ 中间件校验点（DB 用 dbCheck/verifyDb） */
  middlewareChecks?: MiddlewareCheck[];
  requestBody?: Record<string, unknown> | null;
  /** gRPC client/bidi streaming 的多条请求消息 */
  requestMessages?: Array<Record<string, unknown>> | null;
  requestHeaders?: Record<string, string> | null;
  requestQuery?: string;
  /** 最近一次运行/执行结果 */
  lastRun?: { at: string; mode: string; verdict: string; detail?: string; http?: number; note?: string; executor?: string;
    /** 逐项校验点结果（断言分层） */
    assertions?: AssertionResult[];
    /** 执行过程日志（脱敏） */
    execLog?: string[];
    traceId?: string; elapsedMs?: number;
    /** 请求快照（方法/路径/入参，已脱敏） */
    request?: { method: string; path: string; query?: string; body?: unknown; headers?: Record<string, string> } | null;
    /** 响应快照（HTTP/业务码/响应体，已脱敏） */
    response?: { http: number; code?: number | null; msg?: string; body?: string } | null;
    /** DB 校验：SQL 与实际返回行列 */
    dbResult?: DbCheckResult | null;
    /** Redis / MQ 真实校验结果 */
    middlewareResults?: MiddlewareResult[];
    /** 运行结论评审：协议层 + 落库校验综合结论（防假通过） */
    review?: RunReview;
    /** Web 执行证据（mode=ui） */
    pageObject?: string; finalUrl?: string; durationMs?: number; screenshot?: string; videoUrl?: string; runId?: string;
    assertionsPassed?: number;
    uiAssertionCount?: number;
    stepShots?: Array<{ index?: number; name: string; url: string }>;
    steps?: Array<{ index?: number; raw: string; keyword?: string; status?: string; detail?: string; screenshot?: string }>;
  };
}

/** 运行结论评审：综合协议断言与落库校验，杜绝「HTTP 200 但没查库」的假通过 */
export interface RunReview {
  verdict: string;
  detail: string;
  checkpoints: Array<{ layer: string; status: string; note: string }>;
  needsAttention: boolean;
  reviewer: string;
}

/** 落库校验结果（只读 SQL + 实际返回） */
export interface DbCheckResult {
  sql: string; ok: boolean; error?: string;
  columns: string[]; rows: string[][]; rowCount: number;
  assertion?: AssertionResult;
  /** 按创建接口返回的 id 回查该行（证明本次写入落库） */
  lookup?: { sql: string; ok: boolean; error?: string; columns: string[]; rows: string[][] } | null;
}

/** 逐项校验点结果（接口用例断言分层） */
export interface AssertionResult {
  type: string;
  expression: string;
  expected: string;
  actual: string;
  pass: boolean;
}

export interface CaseRunReport {
  mode: "api" | "manual";
  /** 单次执行写入的持久化报告 ID。 */
  reportId?: string;
  verdict?: string;
  detail?: string;
  request?: { method: string; path: string; body?: unknown };
  actual?: { http: number; code?: number; msg?: string; dataPreview?: string };
  expectation?: Record<string, unknown>;
  /** 逐项校验点结果（断言分层） */
  assertionResults?: AssertionResult[];
  /** Redis / MQ 真实校验结果 */
  middlewareResults?: MiddlewareResult[];
  /** 执行过程日志（脱敏） */
  execLog?: string[];
  traceId?: string;
  elapsedMs?: number;
  response?: { http: number; code?: number | null; msg?: string; body?: string } | null;
  dbResult?: DbCheckResult | null;
  /** 运行结论评审 */
  review?: RunReview;
  lastRun?: TestCase["lastRun"];
  message?: string;
  case?: TestCase;
}

export interface CaseComment {
  id: string;
  author: string;
  content: string;
  time: string;
  action: "提交评审" | "通过" | "驳回" | "意见";
}

export interface CaseReviewItem {
  caseId: string;
  title: string;
  status: string;
  comments: CaseComment[];
}

/* ============ API 测试 ============ */
export interface Assertion {
  type: string;
  expression: string;
  expected: string;
}

export interface ApiSuite {
  id: string;
  name: string;
  count: number;
  cron: string;
  lastResult: string;
  status: string;
  description?: string;
  tags?: string[];
  caseIds?: string[];
  createdAt?: string;
  updatedAt?: string;
  lastRunAt?: string;
}

export interface ScenarioVariable {
  name: string;
  value: string;
  expression?: string;
}

export interface ScenarioStep {
  id: string;
  order: number;
  name: string;
  endpoint: string;
  protocol?: string;
  target?: string;
  requestQuery?: string;
  requestHeaders?: Record<string, string>;
  requestBody?: Record<string, unknown> | null;
  extractions?: Array<{ name: string; expression: string }>;
  assertions?: Assertion[];
  continueOnFailure?: boolean;
  sourceStep?: string;
  unmapped?: boolean;
  /** 清理步骤：前序失败时仍执行 */
  teardown?: boolean;
}

export interface ScenarioSourceRef {
  type: "functional_case" | "api_case" | "manual" | "smart";
  refId: string;
  label: string;
  version?: string;
}

export interface ApiScenario {
  id: string;
  projectId?: string;
  name: string;
  description: string;
  status: string;
  sourceType: "functional_case" | "api_case" | "manual" | "mixed" | "smart";
  sourceRefs: ScenarioSourceRef[];
  variables: ScenarioVariable[];
  steps: ScenarioStep[];
  fingerprint?: string;
  createdAt?: string;
  updatedAt?: string;
  lastRun?: { at: string; status: string; reportId: string };
}

export interface ScenarioResourceCandidate {
  path: string;
  label: string;
  count: number;
  methods: Record<string, string>;
}

export interface SmartScenarioDraft {
  resource: ScenarioResourceCandidate | null;
  candidates: ScenarioResourceCandidate[];
  label: string;
  goal?: string;
  steps: ScenarioStep[];
  variables: ScenarioVariable[];
  warnings: string[];
  summary: string;
}

export interface ScenarioRepairAction {
  kind: string;
  description: string;
  stepId?: string;
}

export interface ScenarioRepairResult {
  steps: ScenarioStep[];
  variables: ScenarioVariable[];
  actions: ScenarioRepairAction[];
}

export interface ScenarioLinkResult {
  steps: ScenarioStep[];
  variables: ScenarioVariable[];
  changes: string[];
}

export interface ScenarioGenerationResult {
  scenario: ApiScenario | null;
  id: string;
  name: string;
  steps: ScenarioStep[];
  sourceRefs: ScenarioSourceRef[];
  warnings: string[];
  fingerprint: string;
  existingId: string;
}

export interface ApiReportDetail {
  caseId: string;
  title: string;
  /** 场景步骤字段 */
  stepId?: string;
  name?: string;
  endpoint?: string;
  protocol?: string;
  scenarioId?: string;
  /** 套件中的场景用例：逐步结果 */
  stepResults?: ApiReportDetail[];
  verdict: string;
  detail?: string;
  http?: number | null;
  code?: number | null;
  /** 失败聚类（地基一 W3 规则引擎）：鉴权/路由/请求参数/服务端/网络/断言 */
  category?: string;
  /** 单条执行耗时（旧报告可能缺失） */
  durationMs?: number;
  /** BDD 展示字段（旧报告缺失，前端按标题/接口回退） */
  feature?: string;
  story?: string;
  scenario?: string;
  /** 分类原因提示 */
  categoryHint?: string;
  /** 业务归因（三分法） */
  triage?: string;
  request?: { method: string; path: string; query?: string; body?: unknown; headers?: Record<string, string> } | null;
  response?: { http: number; code?: number | null; msg?: string; body?: string } | null;
  assertions?: AssertionResult[];
  execLog?: string[];
  elapsedMs?: number;
  attempts?: number;
  review?: RunReview;
  middlewareResults?: MiddlewareResult[];
  dbResult?: DbCheckResult | null;
  /** 场景步骤的变量提取结果 */
  extractions?: StepExtractionResult[];
}

export interface StepExtractionResult {
  name: string;
  expression: string;
  value: unknown;
  ok: boolean;
}

/** 场景单步调试结果：不写执行记录 */
export interface ScenarioDebugResult {
  steps: ApiReportDetail[];
  variables: Record<string, unknown>;
  targetIndex: number;
  startIndex: number;
  through: boolean;
}

/** 单条执行证据（报告详情 results 行；列表接口不返回） */
export interface ApiRunResult {
  caseId: string;
  title: string;
  feature?: string;
  story?: string;
  scenario?: string;
  priority?: string;
  type?: string;
  module?: string;
  relatedApi?: string;
  requirementId?: string;
  verdict: string;
  detail?: string;
  durationMs?: number;
  attempts?: number;
  request?: ApiRunRequest | null;
  response?: ApiRunResponse | null;
  assertions?: AssertionResult[];
  execLog?: string[];
  traceId?: string;
  evidenceLevel?: string;
}

export interface ApiRunRequest {
  method: string;
  path: string;
  query?: string;
  body?: unknown;
  headers?: Record<string, string>;
}

export interface ApiRunResponse {
  http: number;
  code?: number | null;
  msg?: string;
  body?: string;
}

export type ApiReportTrigger = "case" | "api" | "batch" | "suite" | "schedule";

/** 批量/单接口执行筛选条件（POST /api-cases/run-batch） */
export interface ApiBatchFilters {
  module?: string;
  priority?: "P0" | "P1" | "P2";
  type?: string;
  lastVerdict?: string;
  keyword?: string;
  relatedApi?: string;
  requirementId?: string;
  caseIds?: string[];
}

export interface ApiBatchOptions {
  retries?: 0 | 1;
  stopOnFail?: boolean;
}

export interface ApiRunBatchBody {
  filters: ApiBatchFilters;
  options?: ApiBatchOptions;
  trigger?: "batch" | "api";
}

/** 框架能力自检（GET /api-automation/capabilities） */
export interface ApiCapabilityItem {
  key: string;
  label: string;
  ok: boolean;
  detail: string;
}

export interface ApiCapability {
  items: ApiCapabilityItem[];
  ready: boolean;
  note?: string;
}

/** AI 失败归因（地基一 W4 可选增强）：规则聚类之上的模型解释层 */
export interface AiAnalysis {
  status: "ok" | "skipped" | "unavailable";
  reason?: string;
  generatedAt?: string;
  summary?: string;
  categories?: { category: string; explanation: string; suggestions: string[] }[];
  /** 白名单清洗冲突（越界字段剔除/未覆盖类别等），随报告落库 */
  conflicts?: string[];
}

export interface ApiReportComparison {
  previousId?: string;
  newFailures: Array<{ caseId: string; title: string }>;
  fixed: Array<{ caseId: string; title: string }>;
}

export interface ApiReportFlaky {
  caseId: string;
  title: string;
  verdicts: string[];
}

export interface ApiReport {
  id: string;
  name: string;
  passed: number;
  total: number;
  duration: string;
  time: string;
  result: string;
  failures: { case: string; error: string; category?: string; triage?: string; triageBy?: string; caseId?: string }[];
  suiteId?: string;
  scenarioId?: string;
  createdAt?: string;
  skipped?: number;
  /** 失败聚类计数（随报告落库的确定性规则判定） */
  clusters?: Record<string, number>;
  /** 逐条用例执行明细（下钻） */
  details?: ApiReportDetail[];
  /** AI 归因结果（缓存于报告上） */
  aiAnalysis?: AiAnalysis;
  /** row33 Allure 产物（生成后回写） */
  allure?: {
    resultsDir?: string;
    reportDir?: string;
    ok?: boolean;
    cliMissing?: boolean;
    zipPath?: string;
    generatedAt?: string;
  };
  /** 执行记录扩展（阶段一） */
  executionType?: "单用例" | "场景" | "套件";
  coverageRunId?: string;
  coverageScope?: "全量" | "部分";
  coverage?: CoverageReportSummary;
  trigger?: string;
  reportTrigger?: ApiReportTrigger;
  status?: "待执行" | "执行中" | "通过" | "失败" | "错误" | "已停止";
  targetName?: string;
  startedAt?: string;
  durationMs?: number;

  /* ---------- 专业报告扩展字段（旧报告可能全部缺失） ---------- */
  schemaVersion?: number;
  kind?: string;
  operator?: string;
  environment?: { name?: string; baseUrl?: string };
  filter?: Record<string, unknown>;
  failed?: number;
  assertions?: { total: number; passed: number; failed: number };
  latency?: { p50Ms: number | null; p95Ms: number | null };
  flaky?: ApiReportFlaky[];
  comparison?: ApiReportComparison;
  hasEvidence?: boolean;
  /** 详情接口返回的逐条执行证据；列表接口省略 */
  results?: ApiRunResult[];
}

export type ApiExecution = ApiReport;

export interface ApiExecutionBatchDelete {
  deleted: number;
}

export interface CaseSyncPreviewItem {
  caseId: string;
  title: string;
  status: CaseSyncState;
  approved: boolean;
  manual: boolean;
  currentVersion: string;
  knownVersion: string;
  added: Assertion[];
  removed: Assertion[];
}

export interface CaseSyncPreview {
  counts: Record<string, number>;
  total: number;
  items: CaseSyncPreviewItem[];
}

export interface CaseSyncApplyResult {
  synced: number;
  outdated: number;
  conflict: number;
  orphaned: number;
  skipped: number;
  revisions: number;
  checked: number;
}

export interface SpecGenerationResult {
  created: TestCase[];
  planned: Array<{ title: string; relatedApi: string; evidence: "triangulated" | "dual" | "single"; module: string }>;
  createdCount: number;
  plannedCount: number;
  skipped: Array<{ title: string; existingId: string; fingerprint: string }>;
  skippedCount: number;
  suspects: Array<{ title: string; existingId: string; existingTitle: string }>;
  suspectCount: number;
  evidenceCounts: Record<string, number>;
  message: string;
}

export interface ApiResponse {
  status: number;
  statusText: string;
  timeMs: number;
  sizeKb: number;
  body: string;
  assertionsPassed: number;
  assertionsTotal: number;
  protocol?: string;
  messages?: Array<{ direction: string; data: string; atMs?: number }>;
  verdict?: string;
  detail?: string;
}

export interface ApiDefinitionInput {
  method: HttpMethod;
  path: string;
  name: string;
  module: string;
}

/* ============ WebUI ============ */
export interface UiElement {
  id: string;
  pageId: string;
  pageName: string;
  name: string;
  selectorType: "CSS" | "XPath" | "Text";
  selectorValue: string;
}

export interface UiPage {
  id: string;
  name: string;
  url: string;
}

export interface UiScript {
  id: string;
  name: string;
  framework: string;
  content: string;
  updatedAt: string;
  status: string;
  /** UI 自动化：关联的测试用例与编译后的关键字 IR */
  caseId?: string;
  caseTitle?: string;
  ir?: Record<string, unknown>;
}

export interface RecorderStep {
  id: number;
  action: string;
  target: string;
  value: string;
}

export interface UiRunProcessStep {
  index: number; raw: string; keyword: string;
  status: "pending" | "running" | "passed" | "failed" | "blocked" | "not_run";
  detail: string; durationMs?: number; shot?: string;
}

export interface UiRunProcess {
  jobId: string; runId: string; projectId: string; caseId: string; caseTitle: string;
  idempotencyKey: string; lookupIdempotencyKey?: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  stage: string; total: number; completed: number; currentStep: number;
  steps: UiRunProcessStep[];
  stepShots: { index: number; name: string; url: string }[];
  logs: string[]; error: string; startedAt: string; finishedAt?: string;
  result: import("./webui").UiRunOneResult | null;
}

export interface UiRun {
  id: string;
  script: string;
  browser: string;
  result: string;
  shots: number;
  video: boolean;
  time: string;
  duration: string;
}

/* ============ App 自动化（定义见 app-types.ts，此处保留兼容导出） ============ */
export type {
  Device, FlowNode, FlowLocatorStrategy, FlowAssertLayer,
  AppRun, AppRunStep, AppRunEvidence, AppCompatSnapshot,
  AppIrKeyword, AppIrConfidence, AppIrStep, AppGeneratePreview,
  AppScanFinding, AppScanReport, AppCompileResult, AppCase,
  AppRunEvent, AppStartResult,
  AppCompatCell, AppFailureStat, AppFlakyItem, AppBaseline, AppHealSuggestion, AppGovernance,
} from "./app-types";

/* ============ 技能 ============ */
export interface Skill {
  id: string;
  name: string;
  description: string;
  category: string;
  kind: "Skill" | "MCP";
  calls: number | null;
  version: string;
  contract?: { tool: string; input: Record<string, unknown>; output: Record<string, unknown>; examples: unknown[] };
  prompt?: string;
  source?: string;
  params: { name: string; type: string; required: boolean; desc: string }[];
}

export interface AgentRegistry {
  id: string;
  code: string;
  name: string;
  category: string;
  description: string;
  responsibilities: string[];
  skills: string[];
  tools: string[];
  version: string;
  model_info?: { provider?: string; model?: string; temperature?: number };
  status?: string;
  source?: string;
  skill_count?: number;
  tool_count?: number;
}

export interface BuiltinSkill {
  id: string;
  name: string;
  category: string;
  description: string;
  skill_md?: string;
  schema?: { input?: unknown; output?: unknown };
  rules?: { ruleId?: string; name?: string; severity?: string; implementation?: { type?: string } }[];
  examples?: { positive?: unknown[]; negative?: unknown[] };
  tools?: string[];
  quality_checks?: string[];
  sample_tasks?: string[];
  version?: string;
  source?: string;
}

export interface AgentRun {
  id: string;
  agentId: string;
  skillId?: string | null;
  toolIds?: string[];
  modelInfo?: Record<string, unknown>;
  inputSummary?: string;
  resultSummary?: string;
  status?: string;
  humanReviewStatus?: string;
  startedAt?: string;
  finishedAt?: string;
}

export interface OrchestratePlanItem {
  skillId: string;
  skillName: string;
  agentId?: string | null;
}

export interface OrchestrateResult {
  routeWay: string;
  selectedSkills: string[];
  plan: OrchestratePlanItem[];
  executionBriefs: { id: string; name: string; category: string; skill_md?: string; rules?: unknown[] }[];
  agentRunId: string;
}

export interface McpServer {
  id: string;
  name: string;
  command: string;
  args: string[];
  description: string;
  envKeys: string[];
  status: string;
  tools: { name: string; description: string; inputSchema?: Record<string, unknown> }[];
  lastTestedAt?: string | null;
  lastError?: string;
}


/* ============ 知识库 ============ */
export interface KnowledgeBase {
  vectorStatus?: string;
  embeddingModel?: string;
  indexedChunks?: number;
  id: string;
  name: string;
  description: string;
  docs: number;
  chunks: number;
  embedding: string;
  status: string;
  updatedAt: string;
}

export interface KbDocument {
  id: string;
  kbId: string;
  filename: string;
  size: string | number;
  parseStatus: string;
  chunks: number;
  uploadedAt: string;
}

export interface RecallHit {
  id: string;
  docId: string;
  retrievalMode?: string;
  scoreType?: string;
  sourceSha256?: string;
  reranker?: string;
  doc: string;
  chunkIndex: number;
  content: string;
  score: number;
}

/* ============ AI 助手 ============ */
export interface Citation {
  doc: string;
  chunk: string;
  score: number;
}

export interface ToolCall {
  name: string;
  args: string;
  result: string;
}

/** 结构化确认卡（助手消息可携带）：勾选/下拉/文本域表单，支持转后台等待 */
export interface ConfirmCard {
  id: string;
  kind: string;
  title: string;
  description: string;
  items: { key: string; label: string }[];
  nextOptions: string[];
  freeTextPlaceholder?: string;
  status: "pending" | "submitted" | "skipped";
  parked?: boolean;
  agentRunId?: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations?: Citation[];
  toolCalls?: ToolCall[];
  confirm?: ConfirmCard;
  usage?: { prompt: number; completion: number };
}

export interface Conversation {
  id: string;
  title: string;
  updatedAt: string;
  messages: ChatMessage[];
}

export interface ChatConfig {
  retrievalMode?: "keyword" | "hybrid";
  rerank?: boolean;
  model: string;
  kbIds: string[];
  systemPrompt: string;
}

/* ============ 工作流 ============ */
export interface WorkflowNode {
  id: number;
  type: string;
  label: string;
  x: number;
  y: number;
  config: Record<string, string>;
}

export interface WorkflowDef {
  id: string;
  name: string;
  description: string;
  nodes: WorkflowNode[];
  updatedAt: string;
}

export interface WorkflowRun {
  id: string;
  workflow: string;
  status: string;
  startedAt: string;
  nodeStates: Record<string, "pending" | "running" | "success" | "failed">;
  logs: string[];
}

/* ============ 任务与报告 ============ */
export interface Task {
  projectId?: string;
  kind?: string;
  runtime?: { runId?: string; status?: string; statusLabel?: string; verdict?: string; stage?: string; kbId?: string; processed?: number; total?: number; sourceHash?: string; model?: string };
  id: string;
  name: string;
  type: string;
  progress: number;
  status: TaskStatus;
  trigger: string;
  startedAt: string;
  finishedAt?: string;
  logs: string[];
  result?: string;
  /** 附加载荷：如「待人工确认」任务的站内跳转链接 */
  payload?: { link?: string };
}

export interface VersionSnapshot {
  id: string;
  name: string;
  kind: string;
  version: string;
  content: string;
  createdAt: string;
}

/* ============ 管理员 ============ */
export interface ModelProvider {
  hasApiKey?: boolean;
  httpStatus?: number | null;
  checkedAt?: string | null;
  lastError?: string;
  id: string;
  name: string;
  models: string;
  apiKey: string;
  baseUrl: string;
  status: string;
  latencyMs: number;
}

export interface RoutingRule {
  id: string;
  taskType: string;
  primary: string;
  fallback: string;
  enabled: boolean;
}

export interface PlatformUser {
  id: string;
  name: string;
  dept: string;
  role: string;
  lastLogin: string;
  status: string;
}

export interface HealthService {
  name: string;
  status: string;
  metric: string;
  detail: string;
}

export interface NotificationChannel {
  id: string;
  name: string;
  type: string;
  event: string;
  target: string;
  status: string;
  /** channel=平台渠道，hook=项目事件回调；统一走同一套发送与投递记录 */
  source?: "channel" | "hook";
  projectId?: string;
  secret?: string;
}

export interface NotificationDelivery {
  id: string;
  channelId: string;
  channelName: string;
  channelType: string;
  source?: string;
  event: string;
  ok: boolean;
  statusCode: number;
  durationMs: number;
  error?: string;
  at: string;
  test?: boolean;
  retryOf?: string;
}

/** 消息模板：event / channelType 为 "*" 表示通配。 */
export interface MessageTemplate {
  id: string;
  event: string;
  channelType: string;
  titleTpl: string;
  bodyTpl: string;
  enabled: boolean;
  builtin: boolean;
  updatedAt?: string;
}

export interface TemplateMeta {
  events: string[];
  channelTypes: string[];
  vars: string[];
}

export interface TemplateList {
  templates: MessageTemplate[];
  meta: TemplateMeta;
}

export interface AuditLog {
  id: string;
  time: string;
  operator: string;
  action: string;
  target: string;
  tokens: string;
  ip: string;
  detail: Record<string, string>;
}

/* ============ 个人中心 ============ */
export interface UserProfile {
  id: string;
  name: string;
  email: string;
  phone: string;
  title: string;
  dept: string;
  role: RoleName;
  bio: string;
}

export interface Asset {
  id: string;
  name: string;
  type: string;
  project: string;
  size: string;
  createdAt: string;
  /** 对话产物来源坐标（内容不重复存储，下载时从会话重新提取） */
  source?: { conversationId?: string | null; messageId?: string | null; block?: string | null };
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  createdAt: string;
  lastUsed: string;
  status: string;
}

export interface UserLLMConfig {
  configured: boolean;
  model: string;
  baseUrl: string;
  apiKeyMasked: string;
  hasApiKey: boolean;
  hasGlobalFallback?: boolean;
}

/* ============ 工作台 ============ */
export interface CodexQuota {
  plan: string | null;
  checkedAt: string;
  windows: {
    bucket: string;
    slot: "primary" | "secondary";
    remaining: number;
    used: number;
    minutes: number | null;
    resetsAt: number | null;
  }[];
}

export interface DashboardData {
  canReadCodexQuota: boolean;
  projects: Project[];
  todos: string[];
  activities: { user: string; action: string; time: string }[];
  alerts: { level: string; text: string }[];
  tokenTrend: number[];
  stats: { label: string; value: string | number; delta?: string; up?: boolean }[];
}

/* ============ Agent 独立评测 ============ */
export type AgentCheckStatus = "pass" | "fail" | "inconclusive" | "blocked" | "not_applicable" | "not_evaluated";
export interface AgentTraceEvent {
  event: string;
  timestamp?: string;
  sequence?: number;
  metadata: Record<string, unknown>;
  [key: string]: unknown;
}
export interface AgentEvalTrace { trace_id: string; events: AgentTraceEvent[] }
export interface AgentHealth {
  status: string;
  ready: boolean;
  llm: { configured: boolean; model: string | null };
  rag: { backend: string; ready: boolean };
  trace: { backend: string; delivery?: Record<string, unknown> };
  knowledge?: { docs: number; chunks: number; backend: string };
}
export interface AgentTarget {
  id: string; name: string; revision: number; agentUrl: string; commerceUrl: string;
  environment: "test" | "production"; credentialConfigured: boolean; createdAt?: string;
}
export interface AgentTargetInput {
  id?: string; expectedRevision?: number; name: string; agentUrl: string; commerceUrl: string;
  environment: "test" | "production";
  credential?: { authorization: string; customerId?: string; orderId?: string };
}
export interface AgentChatInput {
  targetId: string;
  sessionId?: string;
  message: string;
  request_id?: string;
  agent_type?: "auto" | "product" | "knowledge" | "order" | "supervisor";
}
export interface AgentChatResponse {
  conversation_id: string;
  conversation_key?: string;
  run_id: string;
  trace_id: string;
  agent_type: string;
  status: string;
  answer: string;
  data: Record<string, unknown> | null;
  tools: Array<{ name: string; status: string; tool_call_id?: string; input?: Record<string, unknown>; error_code?: string | null }>;
  clarification?: { kind: string; fields: string[]; candidates: Record<string, unknown>[] } | null;
  action?: { action_id: string; summary: string; status: string; requires_confirmation: boolean } | null;
}
export interface AgentChatResult { sessionId: string; response: AgentChatResponse; trace: AgentEvalTrace; latencyMs: number }
export interface AgentEvalDataset {
  id: string;
  title: string;
  version: string;
  sha256: string;
  levels: string[];
  caseCount: number;
  split?: string;
  status?: string;
  familyCount?: number;
}
export interface AgentMetric {
  value: number | null; eligible: number; measured: number; missing: number; coverage: number | null;
  numerator?: number; denominator: number; definition: string; exclusions: unknown[];
}
export interface AgentReview {
  id: string; revision: number; caseId: string; checkName: string;
  decision: "pass" | "fail" | "inconclusive"; reason: string; evidenceSha256: string; actorId: string; createdAt: string;
}
export interface AgentEffectiveReview {
  verdict: AgentCheckStatus; pending: number;
  checks: Array<{ caseId: string; checkName: string; decision: string; reviewId: string }>;
}
export interface AgentReviewState { reviews: AgentReview[]; revision: number; effectiveReview: AgentEffectiveReview }
export interface AgentReviewInput {
  caseId: string; checkName: string; decision: "pass" | "fail" | "inconclusive";
  reason: string; evidenceSha256: string; expectedRevision: number;
}
export interface AgentEvalCheck {
  name: string;
  status: AgentCheckStatus;
  detail?: string;
  method?: "rule" | "model" | "human";
}
export interface AgentEvalCase {
  id: string;
  title: string;
  level: string;
  status: AgentCheckStatus;
  checks: AgentEvalCheck[];
  metrics: Record<string, number | null | AgentMetric>;
  response?: AgentChatResponse | null;
  trace?: AgentEvalTrace | null;
  durationMs: number;
  attempted?: boolean;
}
export interface AgentEvalReport {
  kind: string;
  verdict: AgentCheckStatus;
  datasetId: string;
  datasetVersion: string;
  datasetSha256: string;
  planned: number;
  executed: number;
  results: AgentEvalCase[];
  metrics: Record<string, number | null | AgentMetric>;
  limitations: string[];
  snapshot?: Record<string, unknown>;
  rootCauses?: unknown;
  evidenceLevels?: unknown;
  repetitionStats?: unknown;
}
export interface AgentEvalRun {
  id: string;
  taskId: string;
  projectId: string;
  status: string;
  stage: string;
  output: Partial<AgentEvalReport>;
  error?: string | null;
  createdAt?: string;
  finishedAt?: string | null;
  artifacts?: Array<{ id: string; name: string; kind: string; sha256: string; content: Record<string, unknown> }>;
  events?: Array<{ id: number; kind: string; detail: Record<string, unknown>; createdAt: string }>;
  reviews?: AgentReview[];
  revision?: number;
  effectiveReview?: AgentEffectiveReview;
}

/* ============ 缺陷管理（地基二） ============ */
export interface DefectComment {
  author: string;
  text: string;
  at: string;
  kind: "comment" | "transition";
}

export interface Defect {
  id: string;
  projectId: string;
  title: string;
  severity: "P0" | "P1" | "P2" | "P3" | "P4";
  status: "新建" | "已确认" | "修复中" | "待回归" | "已关闭" | "已拒绝";
  source: string;
  /** 口径锁死：测试发现 / 线上逃逸（逃逸率分母来源） */
  origin: string;
  caseId: string;
  runId: string;
  requirementId: string;
  environment: string;
  /** 失败聚类类别（规则引擎判定） */
  category: string;
  detail: string;
  assignee: string;
  reporter: string;
  slaDueAt: string;
  /** 外部缺陷系统推送结果（批次 4，确认转正时单向推送） */
  externalPush?: { system: string; ok: boolean; statusCode?: number; error?: string; at: string }[];
  reopenCount: number;
  comments: DefectComment[];
  draftId: string;
  createdAt: string;
  updatedAt: string;
  closedAt: string;
}

export interface DefectDraft {
  id: string;
  projectId: string;
  title: string;
  source: string;
  trigger: string;
  status: "待确认" | "已转正" | "已取消";
  caseId: string;
  runId: string;
  requirementId: string;
  environment: string;
  category: string;
  detail: string;
  evidence: Record<string, unknown>;
  defectId?: string;
  createdAt: string;
  resolvedAt?: string;
}

export interface DefectStats {
  total: number;
  open: number;
  byStatus: Record<string, number>;
  bySeverity: Record<string, number>;
  overdue: number;
  reopened: number;
  draftsPending: number;
}

/* ============ 数据工厂（地基三） ============ */
export interface DataField {
  name: string;
  type: "name" | "phone" | "email" | "seq" | "uuid" | "template" | "const";
  value?: string;
  prefix?: string;
}

export interface DataStep {
  name: string;
  method: "GET" | "POST" | "PUT" | "PATCH";
  path: string;
  body?: Record<string, unknown> | null;
  extract?: { name: string; path: string }[];
  save?: { path: string; deletePath?: string }[];
}

export interface DataTemplate {
  id: string;
  projectId: string;
  name: string;
  description: string;
  kind: "dataset" | "env-instance";
  grade: "factory" | "masked" | "baseline";
  envId: string;
  count: number;
  ttlHours: number;
  fields: DataField[];
  /** JSON Schema 造数（与 fields 二选一；根节点 type=object） */
  jsonSchema?: Record<string, unknown>;
  schemaColumns?: string[];
  steps: DataStep[];
  createdAt: string;
  updatedAt: string;
}

export interface DataSet {
  id: string;
  projectId: string;
  kind: "dataset" | "env-instance";
  name: string;
  grade: string;
  templateId: string;
  runId: string;
  taskId: string;
  rowCount: number;
  columns: string[];
  rows: Record<string, unknown>[];
  manifest?: { round: number; step: string; method: string; path: string; resourceId: string; deletePath: string }[];
  residual?: { resourceId: string; reason: string }[];
  reclaimed?: boolean;
  reclaimedCount?: number;
  createdAt: string;
  ttlAt: string;
}

export interface LedgerEnv {
  id: string;
  projectId: string;
  name: string;
  baseUrl: string;
  purpose: string;
  owner: string;
  baselineVersion: string;
  hasCredentials: boolean;
  hasRedis?: boolean;
  hasMq?: boolean;
  mqType?: string;
}

/* ============ 变更影响（地基四 P0） ============ */
export interface ImpactSnapshot {
  id: string;
  label: string;
  repo: string;
  fileCount: number;
  truncated: boolean;
  createdAt: string;
}

export interface ImpactApiItem {
  apiId: string;
  method: string;
  path: string;
  summary: string;
  service: string;
  entryPoint: string;
  files: string[];
  caseCount?: number;
  /** 方法级命中：变更方法经调用链反查到本接口 */
  methods?: ImpactMethodHit[];
}

export interface ImpactCase {
  caseId: string;
  title: string;
  relatedApi: string;
  apis: string[];
  files: string[];
  reason: string;
}

export interface ImpactResult {
  runId: string;
  mode: "git" | "snapshot";
  label: string;
  repo: string;
  generatedAt: string;
  changedTotal: number;
  changed: { path: string; status: string }[];
  matchedFiles: string[];
  unmatchedFiles: string[];
  affectedApis: ImpactApiItem[];
  uncoveredApis: ImpactApiItem[];
  recommendedCases: ImpactCase[];
  risk: { level: "none" | "low" | "medium" | "high"; reasons: string[] };
  boundaries: string[];
  /** 方法级（git 模式且已生成调用图） */
  methodLevel?: boolean;
  changedMethods?: ChangedMethod[];
  methodLevelNote?: string;
  /** 跨仓库联动：其他后端服务对受影响接口的调用 */
  crossSystemCallers?: LinkageLink[];
  /** 调用受影响接口的前端文件 */
  frontendImpacts?: LinkageLink[];
  /** 若分析的是前端仓库：它调用的后端接口（需回归） */
  calledApis?: LinkageLink[];
  /** 受影响但没有测试保护的方法（静态估算） */
  untestedAffectedMethods?: { method: string; file: string; line: number }[];
  /** 用例↔代码关联命中的平台用例 */
  codeLinkedCases?: { caseId: string; title: string; methodId: string; file: string }[];
  analyzedRepo?: { id: string; name: string; system: string; role: RepoRole } | null;
  /** 系统拓扑联动：受影响服务的上下游系统（confirmed 拓扑边） */
  topologyImpacts?: Array<{
    systemId: string; name: string; kind: string; owner: string;
    linkType: string; contract: string; direction: "upstream" | "downstream";
  }>;
  /** 雷达报告（POST /trace/impact/radar 或全量 run 回看时存在） */
  radar?: RadarReport;
  /** 代码 diff 展示（git 模式含 hunks；快照模式仅文件清单） */
  codeDiff?: CodeDiffPayload;
  /** AI 影响解读（按需生成） */
  aiSummary?: ImpactAiSummary;
}

export interface CodeDiffLine {
  type: "add" | "del" | "ctx";
  oldNo?: number;
  newNo?: number;
  text: string;
}

export interface CodeDiffHunk {
  header: string;
  oldStart: number;
  oldLines: number;
  newStart: number;
  newLines: number;
  section?: string;
  lines: CodeDiffLine[];
}

export interface CodeDiffFile {
  path: string;
  status: string;
  additions: number;
  deletions: number;
  hunks: CodeDiffHunk[];
  binary?: boolean;
  truncated?: boolean;
  note?: string;
}

export interface CodeDiffPayload {
  mode: "git" | "snapshot";
  refs?: { base: string; head: string };
  files: CodeDiffFile[];
  summary: {
    files: number;
    shownFiles: number;
    additions: number;
    deletions: number;
    truncated: boolean;
  };
  truncated: boolean;
  note?: string;
}

export interface ImpactAiSummary {
  status: "ok" | "fallback";
  engine: "ai" | "rule";
  generatedAt: string;
  reason?: string;
  summary: string;
  points: Array<{ text: string; evidence?: string[] }>;
  testFocus: string[];
  riskExplanation: string[];
}

/** 变更影响雷达报告：受影响功能点 / 技术变更分类 / 回归分层建议 / 通知清单 */
export interface RadarReport {
  affectedFeatures: {
    requirements: Array<{
      id: string; title: string; owner: string; priority: string; status: string;
      apiIds: string[]; features: Array<{ id: string; name: string }>;
    }>;
    pages: Array<{ id: string; name: string; owner: string; apiIds: string[] }>;
  };
  changeGroups: Array<{
    kind: "apiContract" | "ddl" | "code" | "config" | "frontend" | "unmatched";
    label: string;
    files: Array<{ path: string; status: string; matched: boolean }>;
  }>;
  regression: {
    tiers: Array<{ tier: string; cases: Array<{ caseId: string; title: string; priority: string; reason: string }> }>;
    gaps: Array<{ apiId: string; api: string; summary: string; suggestion: string }>;
    planHint: string;
  };
  notifications: Array<{ target: string; role: string; matter: string; reason: string }>;
  /** 近期需求变更（E3 轻量留痕，只读上下文） */
  requirementChanges?: Array<{
    id: string; requirementId: string; at: string; by: string;
    fields: Record<string, { before: string; after: string }>;
  }>;
}

/** 跨仓库联动的单条边（后端→后端 或 前端→后端） */
export interface LinkageLink {
  kind: "backend" | "frontend";
  fromRepoId: string;
  fromRepo: string;
  fromSystem: string;
  fromRole: RepoRole;
  fromFile: string;
  literal: string;
  toRepo: string;
  apiId: string;
  method: string;
  path: string;
}

export interface ImpactRun {
  id: string;
  mode: string;
  /** analyze / radar */
  kind?: string;
  repo: string;
  baseRef: string;
  snapshotId: string;
  generatedAt: string;
  actor: string;
  /** GET /impact/runs/{id} 回看时携带：全量结果与「是否含全量」标记 */
  result?: ImpactResult;
  full?: boolean;
  summary: {
    changedTotal: number;
    affectedApis: number;
    uncoveredApis: number;
    recommendedCases: number;
    risk: string;
  };
}

/* ============ 仓库接入 ============ */
export type RepoRole = "backend" | "frontend" | "other";

export interface Repo {
  id: string;
  projectId: string;
  name: string;
  /** 所属系统（默认=仓库名） */
  system: string;
  /** 后端服务 / 前端工程 / 其他；影响分析据此决定联动方向 */
  role: RepoRole;
  url: string;
  branch: string;
  /** 平台托管克隆目录（绝对路径），克隆成功后自动绑定到项目 */
  path: string;
  status: "未克隆" | "克隆中" | "已就绪" | "失败";
  commit: string;
  error: string;
  sizeMb: number;
  createdBy: string;
  createdAt: string;
  lastSyncAt: string;
  /** 最近一次 sync 后的自动重扫结果（增量链路闭环），未扫过为 null/缺省 */
  lastScan?: { ok: boolean; summary: string; at: string } | null;
  /** 扫描画像（scan_profile）：仓库级扫描知识覆盖，未配置为 null/缺省 */
  scanProfile?: ScanProfile | null;
}

/** 仓库级扫描画像（P1 去硬编码），全部可选 */
export interface ScanProfile {
  /** 库名（表 ID 前缀；改它会使旧表标失效） */
  database?: string;
  /** 模块 → 服务名映射 */
  moduleServices?: Record<string, string>;
  /** 模块 → 默认 schema 映射 */
  moduleSchemas?: Record<string, string>;
  /** 管理端路径前缀（鉴权推断 login:admin） */
  adminPrefix?: string;
  /** 资源/模块 → 中文名（叠加内置词典） */
  resourceCn?: Record<string, string>;
  /** 页面路径首段 → 模块同义词桥接 */
  pageAliases?: Record<string, string[]>;
}

/* ============ 静态调用图（地基四 P1） ============ */
export interface CallgraphStats {
  classes: number;
  methods: number;
  edges: number;
  ambiguousCalls: number;
  testRefs: number;
  testMatchedMethods: number;
  truncated: boolean;
  coverageNote: string;
}

export interface CallgraphSummary {
  ready: boolean;
  repo?: string;
  generatedAt?: string;
  stats?: CallgraphStats;
  repos?: { repoId: string; name: string; repo: string; generatedAt: string; methods: number }[];
  linkage?: { links: number; backendLinks: number; frontendLinks: number; scanNote?: string };
}

export interface ApiChainRow {
  apiId: string;
  method: string;
  path: string;
  summary: string;
  service: string;
  entryPoint: string;
  chainSize: number;
  covered: number;
  ratio: number;
  truncated?: boolean;
  missing: boolean;
}

export interface ChainNode {
  id: string;
  klass: string;
  name: string;
  file: string;
  line: number;
  covered: boolean;
  level: number;
  callees: string[];
  runtimeOnly?: boolean;
  runtimeCallees?: string[];
}

export interface ChainResult {
  apiId?: string;
  entry: string;
  levels: ChainNode[][];
  nodes: ChainNode[];
  truncated: boolean;
  coverage: { covered: number; total: number; ratio: number };
}

/** 方法级变更（git 模式） */
export interface ChangedMethod {
  id: string;
  file: string;
  change: "modified" | "deleted";
}

export interface ImpactMethodHit {
  method: string;
  file: string;
  depth: number;
  path: string[];
}

/* ============ 符号详情 / 调用关系 / 覆盖（对照代码分析手册） ============ */
export interface SymbolDetail {
  id: string;
  klass: string;
  name: string;
  file: string;
  line: number;
  endLine?: number;
  calls?: { name: string; recv: string }[];
  resolved?: string[];
  covered: boolean;
  directTest: boolean;
  testStatus: "direct" | "indirect" | "none";
  callers: string[];
  callees: string[];
  /** 运行时记录的真实调用（静态分析看不到的动态调用） */
  runtimeCallees: string[];
  runtimeCallers: string[];
  runtimeOnly: boolean;
  fanIn: number;
  sameNameDefs: string[];
  sameNameCount: number;
}

export interface CallLevelNode {
  id: string;
  file: string;
  line: number;
  covered: boolean;
  directTest: boolean;
}

export interface CallsRelation {
  root: CallLevelNode;
  up: CallLevelNode[][];
  down: CallLevelNode[][];
}

export interface CoverageSummary {
  repo: string;
  generatedAt: string;
  methods: number;
  covered: number;
  coveredRatio: number;
  directTest: number;
  directRatio: number;
  apis: number;
  apisCovered: number;
  apisRatio: number;
  untested: { id: string; file: string; line: number; fanIn: number }[];
  untestedTotal: number;
  files: { file: string; total: number; covered: number; ratio: number }[];
  note: string;
}

export interface CaseCodeLink {
  repoId: string;
  repoName: string;
  system: string;
  methodId: string;
  file: string;
  linkedAt: string;
  linkedBy: string;
}

export interface CallgraphRun {
  id: string;
  repoId: string;
  repoName: string;
  at: string;
  stats: Record<string, number | boolean | string>;
}

/* ============ 安全扫描（对照代码分析手册第 5 章） ============ */
export interface SecurityFinding {
  fingerprint: string;
  ruleId: string;
  title: string;
  severity: "high" | "medium" | "low";
  category: string;
  advice: string;
  file: string;
  line: number;
  snippet: string;
  method: string;
  reachable: boolean;
  testStatus: "direct" | "indirect" | "none";
  critical: boolean;
  tool?: string;
  alsoReportedBy?: string[];
}

export interface SecurityToolStatus {
  id: string;
  name: string;
  available: boolean;
  detail: string;
  count: number;
  error: string;
}

export interface SecurityScan {
  ready: boolean;
  id: string;
  repoId: string;
  repoName: string;
  generatedAt: string;
  findings: SecurityFinding[];
  ignoredCount: number;
  stats: {
    total: number;
    critical: number;
    bySeverity: Record<string, number>;
    reachable: number;
    untested: number;
    dependencies: string;
    note: string;
    byTool?: Record<string, number>;
    tools?: SecurityToolStatus[];
  };
}

export interface SecurityIgnore {
  fingerprint: string;
  ruleId: string;
  file: string;
  line: number;
  reason: string;
  by: string;
  at: string;
}

/* ============ 文件视图 / 热点（对照代码分析手册 3.1 / 3.7） ============ */
export interface SourceFileNode {
  path: string;
  name: string;
  dir: string;
  isTest: boolean;
  methods: number;
}

export interface FileTreeResult {
  repoId: string;
  repoName: string;
  files: SourceFileNode[];
  note: string;
}

export interface FileMethod {
  id: string;
  line: number;
  endLine: number;
  covered: boolean;
  directTest: boolean;
}

export interface FileDetail {
  path: string;
  repoId: string;
  repoName: string;
  language: string;
  lineCount: number;
  lines: string[];
  truncated: boolean;
  methods: FileMethod[];
  dependsOn: string[];
  dependedBy: string[];
  tests: string[];
  note: string;
}

export interface HotspotMethod {
  id: string;
  file: string;
  line: number;
  covered: boolean;
  fanIn: number;
  callees: number;
  length: number;
}

export interface Hotspots {
  repoId: string;
  repoName: string;
  commitsWindow: number;
  quadrant: { file: string; churn: number; fanIn: number; score: number }[];
  mostCalled: HotspotMethod[];
  mostCalling: HotspotMethod[];
  longest: HotspotMethod[];
  mostChanged: { file: string; churn: number }[];
  deadCode: { id: string; file: string; line: number }[];
  deadCodeTotal: number;
  entryFunctions: HotspotMethod[];
  entryLike: { id: string; file: string; line: number }[];
  notes: Record<string, string>;
}

/* ============ 星图 / 模块依赖（对照代码分析手册 3.6） ============ */
export interface GraphNode {
  id: string;
  file: string;
  line: number;
  covered: boolean;
  directTest: boolean;
  entry: boolean;
  fanIn: number;
}
export interface GraphEdge {
  source: string;
  target: string;
}
export interface CodeGraph {
  repoId: string;
  repoName: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  stats: { nodes: number; edges: number; entries: number; totalNodes: number; truncated: boolean };
  note: string;
}
export interface ModuleNode {
  module: string;
  methods: number;
  files: number;
}
export interface ModuleDeps {
  repoId: string;
  repoName: string;
  depth: number;
  modules: ModuleNode[];
  edges: { from: string; to: string; count: number }[];
  cycles: string[][];
  note: string;
}

/* ---------------- Skill Hub / MCP 市场 / 安全扫描 / L分级流程 ---------------- */
export type SkillCategory = "spec" | "executor" | "tool" | "assertion" | "case_gen";
export type LLevel = "L1" | "L2" | "L3";
export type ScanVerdict = "passed" | "blocked" | "exempted";

export interface HubSkill {
  id: string; name: string; description: string;
  category: SkillCategory; categoryLabel: string;
  tags: string[]; lLevel: LLevel; visibility: string; ownerName: string;
  currentVersion: string; riskLevel: string; scanStatus: string; onlineStatus: string;
  rating: number; subscribeCount: number; invokeCount: number;
  specDoc?: string; createdAt: string; updatedAt: string;
}

export interface SkillVersion {
  id: string; skillId: string; version: string; tag: "beta" | "stable" | "archived";
  content: string;
  rules: RuleDefinition[]; changelog: string;
  scanReportId: string; scanVerdict: ScanVerdict; publishedBy: string; publishedAt: string;
}

export interface RuleDefinition {
  ruleId: string; name: string; severity: "blocker" | "major" | "minor" | "suggest";
  implementation: { type: "engine" | "prompt" | "assertion"; expression?: string; template?: string; expect?: string };
  enabled?: boolean; suggestionTemplate?: string;
}

export interface ScanFinding {
  vulnId: string; level: "critical" | "major" | "minor" | "info"; levelLabel: string;
  type: string; title: string; detail: string; suggestion: string;
  location: string; fingerprint: string; exempted: boolean;
}

export interface ScanReport {
  id: string; scene: "skill_package" | "mcp_service" | "flow_content";
  targetRef: Record<string, string>; targetKey: string;
  verdict: ScanVerdict;
  summary: { critical: number; major: number; minor: number; info: number };
  findings: ScanFinding[]; scannerVersion: string; durationMs: number;
  createdBy: string; createdAt: string;
}

export interface ScanExemption {
  id: string; fingerprint: string; targetKey: string; reason: string;
  applicant: string; approver: string; createdAt: string; expiresAt: string;
}

export interface Feedback {
  id: string; targetType: string; targetId: string; userName: string;
  rating: number; category: string; comment: string; status: string; createdAt: string;
}

export interface HubSkillDetail extends HubSkill {
  versions: SkillVersion[]; scanReports: ScanReport[]; feedback: Feedback[];
}

export interface SkillMdExport {
  filename: string; content: string; version: string; generatedAt: string;
  mode: "local" | "ai"; model?: string; originalPrompt?: string;
  parsed?: { questions: number; steps: number; formulas: number; constraints: number; outputReqs: number };
}

export interface McpCapability { name: string; description: string; inputSchema: Record<string, unknown>; riskLevel: string }

export interface McpService {
  id: string; name: string; description: string; endpoint: string; protocol: string;
  capabilities: McpCapability[]; dependencies: string[];
  sla: { availability: number; maxLatencyMs: number };
  riskTags: string[]; authType: string; credentialKeys: string[];
  ownerName: string; visibility: string;
  healthStatus: string; scanStatus: string; onlineStatus: string;
  rating: number; subscribeCount: number; invokeCount: number;
  lastCheck?: { reachable: boolean; latencyMs: number; detail: string };
  externalRef?: { source: string; official?: boolean; externalId?: string };
  createdAt: string; updatedAt: string;
}

export interface McpHealthLog { id: string; serviceId: string; result: string; latencyMs: number; detail: string; createdAt: string }
export interface McpInvokeLog { id: string; serviceId: string; capability: string; callerType: string; caller: string; flowRunId: string; traceId: string; latencyMs: number; status: string; createdAt: string }

export interface McpServiceDetail extends McpService {
  healthLogs: McpHealthLog[]; scanReports: ScanReport[]; recentInvokes: McpInvokeLog[];
}

export interface McpConfigExport {
  filename: string; content: string; serverKey: string; transport: string;
  notes: string[]; generatedAt: string;
}

export interface SpecFlowNode {
  nodeId: string; kind: "spec_skill" | "skill" | "mcp" | "human_review" | "condition" | "notification";
  name: string; refId: string; refVersion: string;
  config: Record<string, unknown>; forceHumanReview: boolean; onBlocker: string;
}

export interface FlowTemplate {
  id: string; name: string; pipelineType: string; pipelineLabel: string;
  lLevel: LLevel; nodes: SpecFlowNode[]; edges: { from: string; to: string }[];
  l3Eligibility: { trialRuns: number; humanPassRate: number; eligible: boolean; missing?: string[] };
  ownerName: string; runCount: number; createdAt: string; updatedAt: string;
  levelChanges?: LevelChange[];
}

export interface LevelChange {
  id: string; templateId: string; fromLevel: string; toLevel: string;
  operator: string; reason: string; createdAt: string;
}

export interface RuleHit {
  nodeId: string; skillId: string; passed: boolean; blocking: boolean; summary: string;
  hits: { ruleId: string; ruleName: string; severity: string; message: string; suggestion: string }[];
}

export interface NodeResult { nodeId: string; name: string; status: string; message: string; traceId?: string }

export interface Intervention {
  nodeId: string; reason: string; operator: string; action: string; durationSec: number; createdAt: string;
}

export interface FlowRun {
  id: string; templateId: string; templateName: string; lLevel: LLevel;
  status: "running" | "paused_human" | "passed" | "failed" | "degraded";
  input: string; inputScanReportId: string; inputScanVerdict: ScanVerdict;
  specSnapshot: { kind: string; id: string; name: string; version: string; scanReportId?: string; onlineStatus?: string }[];
  ruleHits: RuleHit[]; nodeResults: NodeResult[]; interventions: Intervention[];
  currentNodeIndex: number; startedBy: string; startedAt: string; endedAt: string | null;
  conclusion?: string;
  trace?: { kind: string; id: string; name: string; version: string; onlineStatus?: string; scanVerdict?: string; scanSummary?: Record<string, number> }[];
  mcpInvokes?: McpInvokeLog[];
}

export interface FlowDashboard {
  totalRuns: number;
  levelDist: Record<string, number>;
  levelRatio: Record<string, number>;
  autoPassRate: number; interventionRate: number;
  topViolations: { rule: string; count: number; blocker: number; major: number; minor: number }[];
  interventionReasons: { reason: string; count: number }[];
  templateCount: number;
}

/* ---------------- 外部市场接入（skills.sh / mcpserverhub.com） ---------------- */
export interface ExternalCatalogItem {
  id: string; name: string; description: string; source: string;
  imported: boolean; syncedFrom?: string;
  category?: string; tags?: string[]; repo?: string; installs?: string; rules?: unknown[];
  official?: boolean; endpoint?: string; protocol?: string; authType?: string;
  capabilities?: McpCapability[]; riskTags?: string[];
}

export interface ExternalImportResult {
  gate: string;
  scanReport: ScanReport;
  skill?: HubSkill;
  service?: McpService;
}

export interface MarketRegistry {
  id: string; type: "skill" | "mcp"; name: string; baseUrl: string; description: string;
  enabled: boolean; syncMode: string; builtin: boolean; deleted?: boolean;
  lastSyncAt: string; lastSyncCount: number; lastSyncMode: string; lastSyncDetail: string;
  createdAt: string;
}

export interface MarketSyncLog {
  id: string; registryId: string; registryName: string; type: string;
  mode: "online" | "offline_cache"; itemCount: number; detail: string;
  operator: string; createdAt: string;
}

/* ============ 接口用例对照（手册 3.3） ============ */
export interface CaseCompareInterface {
  apiId: string;
  method: string;
  path: string;
  summary: string;
  service: string;
  repo: string;
  entryPoint: string;
}
export interface CaseCompare {
  repoId: string;
  repoName: string;
  stats: {
    interfaces: number;
    withCases: number;
    withoutCases: number;
    allSkipped: number;
    apiCases: number;
    matchedCases: number;
    unmatchedCases: number;
  };
  withoutCases: CaseCompareInterface[];
  allSkippedInterfaces: CaseCompareInterface[];
  unmatchedCases: { caseId: string; title: string; relatedApi: string; status: string; lastVerdict: string }[];
  note: string;
}

/* ============ 真实单测运行与行覆盖率（手册 4.2） ============ */
export interface TestRunConfig {
  enabled: boolean;
  runner: string;
  timeoutSeconds: number;
  repoRunners: Record<string, string>;
  note: string;
}

export interface TestRun {
  ready: boolean;
  id: string;
  repoId: string;
  repoName: string;
  runner: string;
  status: "passed" | "failed" | "env-issue" | "timeout" | "no-tests";
  finishedAt: string;
  durationSeconds: number;
  counts: { passed: number; failed: number; errors: number; skipped: number };
  envIssues: string[];
  coverage: {
    percent: number;
    statements: number;
    coveredLines: number;
    files: { file: string; percent: number; statements: number; covered: number }[];
  };
  outputTail: string;
  failures?: { test: string; kind: string; message: string }[];
  runtime?: {
    observed: number;
    addedEdges?: number;
    runtimeOnlyNodes?: number;
    error?: string;
  };
}

export type QualityStatus = "pass" | "review" | "block";
export type QualityReview = "pending" | "approved" | "rejected";
export type QualityEvidenceKind = "requirement" | "design" | "architecture" | "api" | "execution" | "ai" |
  "security" | "performance" | "defect" | "other";

export interface QualitySkill {
  members?: string[];
  id: string;
  title: string;
  agent: string;
  version: string;
  description: string;
  tool: string;
  modelEnabled: boolean;
  checks: string[];
  guide: string;
  schema: { properties: Record<string, { type?: string }>; required?: string[] };
  examples: { name: string; input: Record<string, unknown>; expected_status: string; finding: string }[];
}

export interface QualityCatalog {
  agents: Record<string, string>;
  skills: QualitySkill[];
  outputSchema: Record<string, unknown>;
  evidenceTypes: Record<QualityEvidenceKind, string>;
}

export interface QualityEvidenceSummary {
  id: string;
  kind: QualityEvidenceKind;
  title: string;
  createdAt: string;
}

export interface QualityEvidence extends QualityEvidenceSummary {
  body: string;
  source?: { id: string; version: string; kind: string };
  analysisNote?: string;
  analysis?: { requests: number; passed: boolean; metrics: {
    key: "p95_ms" | "failure_rate"; value: number; limit: number; passed: boolean;
  }[] };
}

export interface QualitySource {
  id: string;
  title: string;
  version: string;
  design: boolean;
  api: boolean;
}

export interface QualityRunSummary {
  id: string;
  skill: string;
  version: string;
  agent: string;
  createdAt: string;
  createdBy: string;
  review: QualityReview;
  status: QualityStatus;
  summary: string;
}

export interface QualityRun extends Omit<QualityRunSummary, "status" | "summary"> {
  engine: string;
  input: Record<string, unknown>;
  evidenceIds: string[];
  upstreamIds: string[];
  reviewer?: string;
  reviewNote?: string;
  reviewedAt?: string;
  result: {
    status: QualityStatus;
    summary: string;
    findings: { severity: string; rule: string; evidence: string; action: string }[];
    artifacts: { name: string; media_type: string; content: unknown }[];
    advisory?: { model: string; findings: { quote: string; question: string }[]; excluded: number };
  };
}

export interface QualityWorkspace {
  appUrl: string;
  canEdit: boolean;
  canReview: boolean;
  runs: QualityRunSummary[];
  evidence: QualityEvidenceSummary[];
}

export interface AutomationCaseSource {
  id: string; title: string; status: string; version?: string; fixtureId?: string;
  steps?: unknown[]; expected?: unknown; precondition?: string; preconditions?: string[];
  assertions?: unknown[]; automationIntent?: Record<string, unknown>;
  source?: string; sourceTrust?: string; sourceRequirementId?: string;
  sourceRequirementVersionId?: string; sourceClaimRefs?: string[]; sourceEvidenceRefs?: string[];
  sourceTestPointId?: string;
}

export interface AutomationAssetPackage {
  id: string; commit: string; repository: string;
  assets: { asset_id: string; asset_version: string; verification_status: string;
    operations: { name: string; action: string; parameters: string[] }[] }[];
}

export interface AutomationOracleRecord {
  id: string;
  oracle: { id: string; source_type: string; source_id: string; source_version: string;
    source_hash: string; expected: unknown; basis: string };
}

export interface AutomationPreparationRequest {
  caseId: string; packageId: string; oracleIds: string[];
  testData: Record<string, unknown>; credentialRef?: string;
  intent?: Record<string, unknown>;
}

export interface AutomationPreparationPreview {
  status: "READY" | "NEEDS_REVIEW"; caseId: string; caseVersion?: string; caseHash: string;
  source: Record<string, unknown>; original: Record<string, unknown>;
  gaps: { code: string; field: string; message: string }[];
  usage: { calls: number; inputTokens: number; outputTokens: number };
  ir?: Record<string, unknown>; irHash?: string; script?: string; scriptHash?: string;
}

export interface RuntimeEnvironment {
  id: string; name: string; apiUrl: string; webUrl: string; approvedBy: string;
}
export interface RuntimeRun {
  id: string; taskId: string; projectId: string; status: string; stage: string;
  graphVersion: string; error: string; createdAt: string; finishedAt: string | null;
  environment: { name: string; apiUrl: string; webUrl: string };
  approval: Record<string, unknown>;
  output: { verdict?: string; planned?: number; executed?: number; passRate?: number; executionRate?: number; results?: Record<string, unknown>[] };
  steps?: { id: string; name: string; mode: string; status: string; output: Record<string, unknown> }[];
  artifacts?: { id: string; name: string; kind: string; sha256: string; provenance: Record<string, unknown>; content: Record<string, unknown>; download: boolean }[];
  events?: { id: number; kind: string; detail: Record<string, unknown>; createdAt: string }[];
}


export interface EvaluationDataset {
  version: string; scope: string; sha256: string; topK: number;
  thresholds: { recallAtK: number; mrrAtK: number }; documents: number; queries: number;
}
export interface RetrievalEvaluationRun extends Omit<RuntimeRun, "output"> {
  output: {
    kind?: string; verdict?: string; scope?: string; datasetVersion?: string; datasetSha256?: string;
    snapshot?: { kbId: string; indexId: string; sourceHash: string; model: string };
    topK?: number; thresholds?: { recallAtK: number; mrrAtK: number };
    metrics?: { recallAtK: number; mrrAtK: number }; planned?: number; executed?: number;
    results?: { id: string; query: string; expected: string[]; actual: string[]; recall: number; reciprocalRank: number; durationMs: number }[];
  };
}


export interface ModelEvaluationDataset {
  version: string; scope: string; sha256: string; scenarios: number;
  thresholds: { scenarioPassRate: number };
}
export interface ModelEvaluationRun extends Omit<RuntimeRun, "output"> {
  output: {
    verdict?: string; scope?: string; datasetVersion?: string; datasetSha256?: string;
    modelSnapshot?: { model: string; modelDigest: string };
    metrics?: { scenarioPassRate: number }; planned?: number; executed?: number;
    usage?: { calls: number; inputTokens: number | null; outputTokens: number | null };
    results?: { id: string; title: string; passed: boolean; durationMs: number;
      checks: { name: string; passed: boolean; detail?: string }[];
      actual: Record<string, unknown>; expected: Record<string, unknown>[];
      modelCalls: Record<string, unknown>[] }[];
  };
}

export interface RuntimeCorrection {
  id: string; projectId: string; sourceRunId: string; status: string; createdBy: string;
  proposalSha256: string; approval: Record<string, unknown>;
  payload: { kind: string; applicationCodeModified: boolean; rationale: string; basis: string;
    changes: { caseId: string; before: Record<string, unknown>; after: Record<string, unknown> }[] };
  rerun: RuntimeRun | null; revalidationVerdict: string; applicationRepairVerified: boolean;
}


export interface CapabilityRequest {
  idempotencyKey: string;
  capability: "requirement" | "design";
  requirement?: string;
  upstreamRunId?: string;
  repositoryId?: string;
  sourceRefs?: { path: string }[];
}
export interface CapabilityRun extends Omit<RuntimeRun, "output"> {
  output: {
    kind?: "agent-capability"; capability?: "requirement" | "design";
    status?: "draft"; executionVerified?: false; requirement?: string;
    result?: { summary?: string; rules?: string[]; risks?: string[]; questions?: string[];
      rationale?: string; apiCases?: Record<string, unknown>[]; webCases?: Record<string, unknown>[] };
    evidence?: { sources: { path?: string; kind?: string; sha256: string; text: string }[] };
    modelCalls?: Record<string, unknown>[]; validationIssues?: string[];
    upstream?: { runId: string; artifactSha256: string } | null;
  };
}

/* ============ 知识库评测集与矛盾检测（批次 6） ============ */
export interface EvalSet {
  id: string;
  name: string;
  kbId?: string;
  questionCount: number;
  lastRun: { hitRate: number | null; at: string; total: number } | null;
}

export interface EvalQuestion {
  id: string;
  question: string;
  expectDoc: string;
  points: string[];
}

export interface EvalRunDetail {
  questionId: string;
  question: string;
  expectDoc: string;
  hit: boolean | null;
  topDocs: string[];
  pointCoverage: number | null;
  costMs: number;
}

export interface EvalRun {
  id: string;
  createdAt: string;
  hitRate: number | null;
  hitDelta: number | null;
  scoredCount: number;
  totalCount: number;
  pointCoverage: number | null;
  details: EvalRunDetail[];
}

export interface KbConflict {
  id: string;
  kind: string;
  reason: string;
  status: "待确认" | "已确认" | "已忽略";
  similarity: number;
  handledBy?: string;
  left: { doc: string; chunkIndex: number; content: string };
  right: { doc: string; chunkIndex: number; content: string };
}

/* ============ 性能测试 ============ */
export type PerfMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE" | "HEAD" | "OPTIONS";

export interface PerfExtractor {
  /** 提取到 VU 上下文中的变量名 */
  name: string;
  type: "jsonpath" | "regex" | "header";
  /** jsonpath 表达式 / 正则 / 响应头名 */
  expr: string;
  /** 命中序号，0 表示第一个 */
  index?: number;
  defaultValue?: string;
  required?: boolean;
}

export interface PerfAssertion {
  type: "status" | "rt" | "contains" | "notContains" | "jsonEquals";
  /** status 时为期望状态码；rt 时为毫秒上限；jsonEquals 时为 jsonpath */
  target?: string;
  /** 期望值：状态码 / 毫秒 / 文本 / JSON 期望值 */
  expected: string;
}

export interface PerfStep {
  id: string;
  name: string;
  method: PerfMethod;
  url: string;
  headers: { name: string; value: string }[];
  params: { name: string; value: string }[];
  bodyType: "none" | "json" | "form" | "text";
  body: string;
  /** 秒，0 表示不等待 */
  thinkTime: number;
  extractors: PerfExtractor[];
  assertions: PerfAssertion[];
}

export interface PerfThreadModel {
  vus: number;
  rampUpSeconds: number;
  /** 二选一：持续时长（秒）或总循环次数 */
  durationSeconds: number;
  loops: number;
}

export interface PerfScenario {
  id: string;
  projectId: string;
  name: string;
  description: string;
  status: "草稿" | "就绪" | "已归档";
  projectRef: string;
  thread: PerfThreadModel;
  variables: { name: string; value: string }[];
  steps: PerfStep[];
  datasetId: string;
  sla: PerfSlaConfig;
  createdAt: string;
  updatedAt: string;
  /** 列表接口附带的派生字段 */
  stepCount?: number;
  lastRun?: { id: string; status: string; startedAt: string; verdict?: string } | null;
}

export interface PerfSlaConfig {
  p95Ms: number;
  errorRatePercent: number;
  minTps: number;
}

export interface PerfDataset {
  id: string;
  projectId: string;
  name: string;
  fileName: string;
  delimiter: string;
  hasHeader: boolean;
  columns: string[];
  rowCount: number;
  createdAt: string;
}

export type PerfExecutionStatus = "排队中" | "运行中" | "已完成" | "失败" | "已停止";

export interface PerfExecution {
  id: string;
  projectId: string;
  scenarioId: string;
  scenarioName: string;
  status: PerfExecutionStatus;
  /** 样本数 */
  samples: number;
  errorRate: number;
  p90: number;
  p95: number;
  p99: number;
  tps: number;
  startedAt: string;
  finishedAt?: string;
  error?: string;
  /** 终态汇总是否已落库 */
  finalized: boolean;
  sla?: PerfSlaResult;
  aiAnalysis?: PerfAiAnalysis;
}

export interface PerfSlaResult {
  verdict: "达标" | "有风险" | "不达标" | "证据不足";
  items: { key: string; label: string; actual: number; threshold: number; pass: boolean }[];
  note?: string;
  /** k6 原生 threshold 结论，与后端判定不一致时前端展示差异 */
  k6ThresholdPassed?: boolean | null;
}

export interface PerfAiAnalysis {
  available: boolean;
  message?: string;
  summary?: string;
  suggestions?: string[];
  conflict?: boolean;
  model?: string;
  createdAt?: string;
}

export interface PerfMetricPoint {
  t: string;
  avgRt: number;
  p95Rt: number;
  tps: number;
  errorRate: number;
  vus: number;
}

export interface PerfMetricsSnapshot {
  running: boolean;
  /** 指标来源：live=跑测中内存聚合；history=Prometheus；none=无历史 */
  source: "live" | "history" | "none";
  points: PerfMetricPoint[];
  transactions: { name: string; count: number; errorRate: number; p95: number; tps: number }[];
  note?: string;
}

export interface PerfDashboard {
  projects: number;
  scenarios: number;
  executions: number;
  running: number;
  recent: PerfExecution[];
}

/* ---------- row37 请求性能监控：平台自身接口耗时 ---------- */

export interface RequestRouteStat {
  route: string;
  method: string;
  count: number;
  p50: number;
  p95: number;
  p99: number;
  avg: number;
  max: number;
  errorRate: number;
  slowCount: number;
}

export interface RequestOverall {
  p50: number;
  p95: number;
  p99: number;
  avg: number;
  errorRate: number;
  slowCount: number;
  slowThresholdMs: number;
}

export interface RequestSummary {
  window: string;
  windowSeconds: number;
  total: number;
  routes: RequestRouteStat[];
  overall: RequestOverall;
}

export interface RequestSlowItem {
  id: string;
  route: string;
  rawPath: string;
  method: string;
  status: number;
  ms: number;
  at: string;
  slow: boolean;
  error: boolean;
}

/* ---------- row35 压测节点 ---------- */

export interface PerfNode {
  id: string;
  projectId?: string;
  name: string;
  status: "在线" | "离线";
  maxVus: number;
  engines: string[];
  k6Version?: string;
  host?: string;
  os?: string;
  arch?: string;
  busy?: boolean;
  totalCommands: number;
  failedCommands: number;
  idleSeconds?: number;
  lastHeartbeat?: string;
  pairedAt?: string;
}

export interface PerfNodeStats {
  total: number;
  online: number;
  offline: number;
  busy: number;
  totalMaxVus: number;
  engines: Record<string, number>;
}

export interface PerfShard {
  id: string;
  runId: string;
  nodeId: string;
  nodeName?: string;
  vus: number;
  engine: string;
  commandId?: string;
  status: string;
  summary?: {
    samples?: number;
    http_reqs?: number;
    iterations?: number;
    tps?: number;
    errorRate?: number;
    p90?: number;
    p95?: number;
    p99?: number;
  } | null;
  createdAt?: string;
  finishedAt?: string;
}

export interface ShardPlan {
  vus: number;
  engine: string;
  grantedVus: number;
  feasible: boolean;
  shards: { nodeId: string; nodeName: string; vus: number; maxVus: number; capped?: boolean }[];
}

/** row33 Allure 产物生成结果 */
export interface AllureBuildResult {
  reportId: string;
  written: number;
  resultsDir: string;
  ok: boolean;
  cliMissing: boolean;
  message?: string;
  reportDir?: string;
  sizeBytes?: number;
  zipPath?: string;
  zipBytes?: number;
  indexExists?: boolean;
}

export interface AllureStatus {
  reportId: string;
  generated: boolean;
  cliAvailable: boolean;
  cliPath: string;
  resultsDir: string;
  reportDir: string;
  zipPath?: string;
  generatedAt?: string;
  cliMissing: boolean;
}

export interface RepositoryRule { id: string; statement: string; question: string; sourceIds: string[]; status: string }
export interface RepositoryRuleDecision { id: string; statement: string; basis: string }
export interface RepositorySnapshot { repositoryId: string; repositoryName: string; ref: string; commit: string; scopes: string[]; snapshotSha256: string; workingTreeChangesExcluded: boolean; sources: { id: string; path: string; commit: string; sha256: string; text: string; lineCount: number }[] }
export interface RepositoryCase { id: string; title: string; method: string; path: string; status: number; ruleIds: string[]; assertions: { path: string; operator: string; expected: unknown }[] }
export interface RepositoryTestRun extends Omit<RuntimeRun, 'output' | 'approval'> {
  approval: Record<string, unknown> & { rules?: RepositoryRuleDecision[] };
  output: { kind?: string; summary?: string; snapshot?: RepositorySnapshot; profile?: { files: number; springApis: unknown[]; entities: unknown[]; vueFiles: string[]; scopeNote: string }; rules?: RepositoryRule[]; design?: { apiCases: RepositoryCase[]; rationale: string }; validationIssues?: string[]; upstream?: { runId: string }; executionVerified?: boolean };
}

/* ============ 数据工厂工具箱 ============ */
export interface ToolParam {
  name: string;
  label: string;
  type: "string" | "text" | "int" | "number" | "bool";
  required: boolean;
  default: unknown;
  example: unknown;
  description: string;
}

export interface ToolDef {
  key: string;
  name: string;
  category: string;
  description: string;
  params: ToolParam[];
  returns: string;
  supportsVariable: boolean;
  available: boolean;
  /** 缺失的依赖模块名（available=false 时有值） */
  requires: string[];
  sensitive: boolean;
}

export interface ToolCatalog {
  categories: { category: string; label: string; tools: ToolDef[] }[];
  total: number;
}

export type ToolResultKind = "text" | "json" | "list" | "bool" | "number" | "image";

export interface ToolResult {
  value: unknown;
  kind: ToolResultKind;
  download?: { filename: string; mime: string; dataUrl: string } | null;
}

export interface VariableFunctionDef {
  key: string;
  name: string;
  category: string;
  description: string;
  params: ToolParam[];
  available: boolean;
  requires: string[];
  hidden: boolean;
}

export interface ToolRecord {
  id: string;
  projectId: string;
  toolKey: string;
  toolName: string;
  category: string;
  input: Record<string, unknown>;
  output: unknown;
  tags: string[];
  createdBy: string;
  createdAt: string;
  masked: boolean;
}

export interface ToolStats {
  total: number;
  byCategory: Record<string, number>;
  topTools: [string, number][];
  recent: ToolRecord[];
  customFunctions: number;
}

export interface VariableFunctionParam {
  name: string;
  label?: string;
  example?: string;
  description?: string;
}

export interface VariableFunction {
  id: string;
  projectId: string;
  name: string;
  category: string;
  description: string;
  params: VariableFunctionParam[];
  script: string;
  dsl?: AiDsl | null;
  enabled: boolean;
  createdBy: string;
  createdAt: string;
  updatedAt: string;
}

export interface AiDslField {
  name: string;
  kind: "tool" | "enum" | "template" | "literal" | "array";
  tool?: string;
  args?: Record<string, unknown>;
  values?: unknown[];
  value?: unknown;
  count?: number;
  of?: AiDslField;
}

export interface AiDsl {
  version?: number;
  rootType?: "array" | "object" | "scalar_array";
  count?: number;
  fields: AiDslField[];
  unique?: string[];
  note?: string;
}

export interface AiCompileResult {
  dsl: AiDsl;
  attempts: number;
  log: string[];
}

export interface AiExecuteResult {
  rows: Record<string, unknown>[];
  columns: string[];
  count: number;
}

/* ============ WebUI 登录态 ============ */
export interface WebuiAuthState {
  id: string;
  projectId: string;
  name: string;
  sites: string[];
  cookieCount: number;
  status: "有效" | "已过期";
  createdBy: string;
  createdAt: string;
  expiredAt: string;
}

/* ============ 代码覆盖率（隔离运行） ============ */
export type CoverageLanguage = "java" | "python";
export type CoverageDependencyKind = "postgres" | "mysql" | "redis" | "rabbitmq" | "kafka";

export interface CoverageEnvVar {
  key: string;
  value: string;
  secret: boolean;
  hasValue?: boolean;
}

export interface CoverageDataDependency {
  id: string;
  kind: CoverageDependencyKind;
  database?: string;
  initSqlFiles: string[];
  topics: string[];
  image?: string;
}

export interface CoverageTarget {
  id: string;
  projectId?: string;
  name: string;
  service: string;
  repoId: string;
  repoName?: string;
  language: CoverageLanguage;
  dockerfile: string;
  context: string;
  startCommand: string[];
  containerPort: number;
  healthPath: string;
  readyTimeoutSeconds: number;
  buildTimeoutSeconds: number;
  sourceRoot: string;
  classFilesPath: string;
  env: CoverageEnvVar[];
  dataDependencies: CoverageDataDependency[];
  enabled: boolean;
  hasSecrets?: boolean;
  createdAt?: string;
  updatedAt?: string;
  lastRun?: Record<string, unknown>;
}

export interface CoverageDockerStatus {
  available: boolean;
  version: string;
  error: string;
}

export interface CoverageEndpoint {
  apiId: string;
  method: string;
  path: string;
  service: string;
  module: string;
  entryMethod: string;
  entryFile?: string;
  entryLine?: number;
  entryCovered: boolean;
  entryStatus?: "covered" | "partial" | "uncovered" | string;
  chainCovered: number;
  chainPartial?: number;
  chainHit?: number;
  chainTotal: number;
  chainRatio: number;
  chainTruncated: boolean;
  uncoveredMethods: Array<{ id: string; name: string; file: string; line: number }>;
  partialMethods?: Array<{ id: string; name: string; file: string; line: number }>;
  status: string;
  missingReason: string;
}

export interface CoverageRunProbe {
  type?: string;
  version?: string;
  reportPath?: string;
  error?: string;
  warnings?: string[];
}

export interface CoverageRun {
  id: string;
  projectId?: string;
  taskId?: string;
  targetId: string;
  targetSnapshot: { id?: string; name?: string; service?: string; language?: string; repoId?: string; repoName?: string; commit?: string };
  scope: "full" | "partial";
  status: string;
  phase: string;
  progress?: number;
  caseIds: string[];
  caseCount: number;
  passed: number;
  failed: number;
  skipped: number;
  envId?: string;
  startedAt: string;
  finishedAt?: string;
  durationMs: number;
  build: { image?: string; durationMs?: number; logTail?: string };
  runtime: { network?: string; serviceContainer?: string; hostPort?: number; dependencies?: Array<Record<string, unknown>>; serviceLogTail?: string };
  probe: CoverageRunProbe;
  overall: { lines?: { covered: number; total: number; ratio: number }; methods?: { covered: number; total: number; ratio: number }; services?: number };
  endpoints: CoverageEndpoint[];
  reportId?: string;
  baselineEligible?: boolean;
  baselineId?: string;
  cleanup: { status: string; error: string };
  error?: string;
}

export interface CoverageBaseline {
  id: string;
  projectId: string;
  runId: string;
  targetId?: string;
  targetName?: string;
  service?: string;
  image?: string;
  commit?: string;
  capturedAt: string;
  overall: CoverageRun["overall"];
  probe?: CoverageRunProbe;
}

export interface CoverageOverview {
  docker: CoverageDockerStatus;
  targets: CoverageTarget[];
  baseline: CoverageBaseline | null;
  latestRun: CoverageRun | null;
  runs: CoverageRun[];
  endpoints: CoverageEndpoint[];
}

export interface CoverageChainNode {
  id: string;
  name: string;
  klass: string;
  file: string;
  line: number;
  level: number;
  covered: boolean;
  status?: "covered" | "partial" | "uncovered" | "unknown" | string;
  inReport?: boolean;
  runtimeOnly?: boolean;
  callees: string[];
  allCallees: string[];
  children?: CoverageChainNode[];
}

export interface CoverageChain {
  apiId: string;
  entry: string;
  levels: CoverageChainNode[][];
  nodes: CoverageChainNode[];
  tree?: CoverageChainNode | null;
  truncated: boolean;
  endpoint: CoverageEndpoint;
  coverage: { covered: number; partial?: number; hit?: number; total: number; ratio: number };
}

export interface CoverageSourceLine {
  line: number;
  text: string;
  status: "covered" | "partial" | "uncovered" | "unknown" | string;
}

export interface CoverageSource {
  runId: string;
  file: string;
  language: string;
  lines: string[];
  lineDetails?: CoverageSourceLine[];
  startLine: number;
  endLine: number;
  coveredLines: number[];
  partialLines?: number[];
  methodStatus?: "covered" | "partial" | "uncovered" | "unknown" | string;
  method?: { id: string; name: string; line: number; endLine: number } | null;
  truncated: boolean;
  missingReason: string;
  sourceVersion?: string;
  collectedAt?: string;
}

export interface CoverageSuggestion {
  methodId: string;
  methodIds?: string[];
  entryMethod?: string;
  name: string;
  file: string;
  line: number;
  reason: string;
  generated?: boolean;
}

export interface CoverageSuggestions {
  runId: string;
  apiId: string;
  entryMethod: string;
  suggestions: CoverageSuggestion[];
  existingCount?: number;
  pendingCount?: number;
  canGenerate: boolean;
}

export interface CoverageReportSummary {
  scope: "全量" | "部分";
  status: string;
  linePercent: number;
  methodPercent: number;
  lines?: { covered: number; total: number };
  methods?: { covered: number; total: number };
  endpointsCovered: number;
  endpointsTotal: number;
  collectedAt: string;
  probeVersion: string;
  targetName: string;
  note: string;
}

/* ============ 接口覆盖率工作台 ============ */
export interface CoverageEndpointSummary {
  apiId: string;
  method: string;
  path: string;
  service: string;
  status: string;
  entryMethod: string;
  entryCovered: boolean;
  entryStatus?: string;
  chainCovered: number;
  chainPartial?: number;
  chainHit?: number;
  chainTotal: number;
  chainRatio: number;
  chainTruncated?: boolean;
  uncoveredMethods: Array<{ id: string; name: string; file: string; line: number }>;
  partialMethods?: Array<{ id: string; name: string; file: string; line: number }>;
  missingReason: string;
}

export interface CoverageEndpointSummaries {
  runId: string;
  scope: string;
  status: string;
  isBaseline: boolean;
  collectedAt: string;
  items: CoverageEndpointSummary[];
}

export interface CoverageWorkspaceRun {
  id: string;
  scope?: string;
  status?: string;
  startedAt?: string;
  finishedAt?: string;
  isBaseline?: boolean;
  overall?: CoverageRun["overall"];
  probeVersion?: string;
}

export interface CoverageEndpointWorkspace {
  api: {
    id: string;
    method: string;
    path: string;
    summary: string;
    service: string;
    module: string;
    catalogPath: string;
    sources: ApiSourceRef[];
    status: string;
    stale: boolean;
    traceId: string;
  };
  endpoint: CoverageEndpointSummary;
  selectedRun: CoverageWorkspaceRun | null;
  baselineRunId: string;
  runs: CoverageWorkspaceRun[];
}


/* ============ 接口版本与变更影响 ============ */
export interface ApiVersionDiffItem {
  field: string;
  area: string;
  change: "added" | "removed" | "modified";
  before: unknown;
  after: unknown;
  breaking: "breaking" | "review" | "compatible";
  reason: string;
}

export interface ApiVersionDiffCounts {
  total: number;
  breaking: number;
  review: number;
  compatible: number;
}

export interface ApiVersionRecord {
  id: string;
  projectId?: string;
  apiId: string;
  version: number;
  method?: string;
  path?: string;
  summary?: string;
  capturedAt: string;
  actor?: string;
  trigger?: string;
  previousVersionId?: string;
  contractHash?: string;
  diff?: ApiVersionDiffItem[];
  diffCounts?: ApiVersionDiffCounts;
  changeSummary?: string;
  snapshot?: Record<string, unknown>;
}

export interface ApiVersionSummaryItem {
  apiId: string;
  method: string;
  path: string;
  summary: string;
  service: string;
  catalogPath: string;
  currentVersion: number;
  versionId: string;
  capturedAt: string;
  trigger?: string;
  changeSummary: string;
  diffCounts: ApiVersionDiffCounts;
  hasBreaking: boolean;
  updatedAt: string;
  snapshot?: Record<string, unknown>;
}

export interface ApiVersionListResponse {
  total: number;
  items: ApiVersionSummaryItem[];
}

export interface ApiVersionDiffResponse {
  api: { id: string; method: string; path: string; summary: string };
  from: ApiVersionRecord;
  to: ApiVersionRecord;
  diff: ApiVersionDiffItem[];
  counts: ApiVersionDiffCounts;
}

export interface ApiVersionImpactCase {
  caseId: string;
  title: string;
  priority: string;
  status?: string;
  relatedApi: string;
  action: "update" | "review" | "regression";
  reasons: string[];
}

export interface ApiVersionImpact {
  diffCounts: ApiVersionDiffCounts;
  risk: { level: "low" | "medium" | "high"; reasons: string[] };
  consumers: {
    frontend: LinkageLink[];
    callers: LinkageLink[];
    requirements: Array<{ id: string; title: string; owner: string; priority: string; status: string; apiIds: string[]; features: Array<{ id: string; name: string }> }>;
    pages: Array<{ id: string; name: string; owner: string; apiIds: string[] }>;
    topology: Array<{ systemId: string; name: string; kind: string; owner: string; linkType: string; contract: string; direction: string }>;
    scenarios: Array<{ id: string; name: string }>;
  };
  cases: ApiVersionImpactCase[];
  gaps: Array<{ field: string; kind: string; suggestion: string }>;
  caseCount: number;
}

export interface ApiVersionImpactResponse {
  api: { id: string; method: string; path: string; summary: string };
  fromVersion: ApiVersionRecord;
  toVersion: ApiVersionRecord;
  diff: ApiVersionDiffItem[];
  impact: ApiVersionImpact;
  ai: ImpactAiSummary;
}
