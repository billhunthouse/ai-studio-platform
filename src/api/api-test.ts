import { del, download, get, patch, post, put, upload } from "./http";
import { downloadBlob } from "../lib/download";
import type {
  AiAnalysis, AllureBuildResult, AllureStatus, ApiBatchFilters, ApiBatchOptions, ApiCapability, ApiDefinitionInput, ApiEndpoint, ApiExecution, ApiReport, ApiResponse, ApiSpec,
  ApiSuite, ApiSyncApplyResult, ApiSyncPreview, Assertion, AssertionResult, CaseSyncApplyResult,
  ApiCatalog, ApiCatalogAutoPreview, ApiDuplicateResult, CaseSyncPreview, HttpMethod, ApiScenario,
  ScenarioDebugResult, ScenarioGenerationResult,
  ScenarioLinkResult, ScenarioRepairResult, ScenarioResourceCandidate, ScenarioStep, ScenarioVariable, SmartScenarioDraft,
  SpecGenerationResult, Task,
} from "./types";

/** 接口用例生成结果（含自检执行） */
export interface ApiCaseGenResult {
  created: number;
  skipped?: number;
  updated?: number;
  cases: Array<{ id: string; title: string; type: string; priority: string; assertions: Assertion[] }>;
  runs: Array<{ caseId: string; title: string; verdict: string; detail: string; assertions: AssertionResult[] }>;
  message: string;
}

export const apiTestApi = {
  definitions: () => get<ApiEndpoint[]>("/api-defs"),
  create: (input: ApiDefinitionInput) => post<ApiEndpoint>("/api-defs", input),
  remove: (id: string) => del<null>(`/api-defs/${encodeURIComponent(id)}`),
  importYaml: (yaml: string, module = "导入") => post<{
    created: ApiEndpoint[];
    merged: Array<ApiEndpoint & { changes: Array<{ field: string; from: unknown; to: unknown }> }>;
    createdCount: number;
    mergedCount: number;
  }>("/api-defs/import", { yaml, module }),
  /** 把代码扫描出的接口（trace_apis）同步进接口管理：兼容入口，默认只补新增 */
  syncTrace: () => post<{
    created: number; skipped: number; total: number;
    updated?: number; stale?: number; conflict?: number; unchanged?: number; policy?: string;
  }>("/api-defs/sync-trace"),
  /** 同步预览：只计算差异，不写回 */
  syncPreview: () => post<ApiSyncPreview>("/api-defs/sync-preview"),
  /** 业务目录列表/新建（支持空目录） */
  catalogs: () => get<ApiCatalog[]>("/api-catalogs"),
  createCatalog: (path: string) => post<ApiCatalog>("/api-catalogs", { path }),
  /** 保存目录手工拖拽顺序 */
  reorderCatalogs: (items: Array<{ path: string; order: number }>) =>
    post<{ updated: number }>("/api-catalogs/order", { items }),
  /** 重命名/合并人工业务目录 */
  renameCatalog: (fromPath: string, toPath: string) =>
    post<{ updated: number; catalogUpdated: number; from: string; to: string }>(
      "/api-defs/catalog/rename", { fromPath, toPath }),
  /** 自动生成业务目录：预览与应用 */
  autoCatalogPreview: () => post<ApiCatalogAutoPreview>("/api-defs/catalog/auto-preview", {}),
  autoCatalogApply: () => post<{ updated: number }>("/api-defs/catalog/auto-apply", {}),
  /** 跨来源疑似重复接口 */
  duplicates: () => get<ApiDuplicateResult>("/api-defs/duplicates"),
  /** 将重复接口合并到主接口 */
  mergeDuplicates: (targetId: string, sourceId: string) =>
    post<{ target: ApiEndpoint; sourceId: string }>("/api-defs/duplicates/merge", { targetId, sourceId }),
  /** 应用同步：add_only / merge_contract / apply_all */
  syncApply: (policy: "add_only" | "merge_contract" | "apply_all") =>
    post<ApiSyncApplyResult>("/api-defs/sync-apply", { policy }),
  /** 契约+需求双驱动生成接口用例（草稿待评审），run=true 生成后立即自检执行；
   *  obligationType 非空时走义务定向生成；接口文档来源请用 generateFromSpec */
  generateCases: (input: { apiId?: string; method?: string; path?: string; module?: string;
                           requirementId?: string; obligationType?: string; run?: boolean;
                           basis?: string[] }) =>
    post<ApiCaseGenResult>("/api-defs/generate-cases", input),
  /** 生成预检（dry-run）：接口文档来源 */
  generatePreview: (input: { specId: string; endpointKeys?: string[]; requirementId?: string }) =>
    post<SpecGenerationResult>("/testcases/generate-preview", input),
  /** 用例同步预检：来源规范变化后的待更新/冲突/孤立 */
  caseSyncPreview: (input: { specId?: string; caseIds?: string[] }) =>
    post<CaseSyncPreview>("/testcases/sync-preview", input),
  caseSyncApply: (input: { specId?: string; caseIds?: string[]; policy: "append_missing" | "adopt_source" | "skip" }) =>
    post<CaseSyncApplyResult>("/testcases/sync-apply", input),
  /** 已注册的执行器插件（SPI：框架可插拔）+ 按项目平台探测的推荐 */
  executors: () => get<{
    items: Array<{
      key: string; label: string; framework: string; desc: string; caseTypes: string[]; available: boolean;
      environment?: {
        ready: boolean; reason: string; serverUrl: string;
        checks: Array<{ key: string; label: string; ok: boolean; hint: string }>;
      };
    }>;
    platforms: string[];
    caseTypes: string[];
    defaultKey: string | null;
    recommendations: Record<string, string | null>;
    stats: { total: number; available: number };
    note: string;
  }>("/executors"),
  /** 平台侧后端日志 tail（执行报错排障附件） */
  logTail: (lines = 80) => get<{ lines: string[]; file?: string; note?: string }>(`/api-defs/logs/tail?lines=${lines}`),
  send: (req: {
    protocol?: "http" | "websocket" | "grpc" | "thrift" | "dubbo";
    method: HttpMethod | "WS" | "GRPC" | "THRIFT" | "DUBBO"; url: string; body: string;
    operation?: string; proto?: string;
    transport?: string; serialization?: string;
    dubboInterface?: string; dubboMethod?: string; dubboParameterTypes?: string[];
    dubboRegistry?: string; dubboGroup?: string; dubboVersion?: string; dubboToken?: string;
    auth?: "admin" | "customer" | "none";
    headers?: Record<string, string>;
    assertions: Assertion[];
  }) => post<ApiResponse>("/api-defs/send", req),
  /** 真实样本探测：替换路径占位、按契约构造请求体（来自 case_runner 运行引擎） */
  sample: (method: string, path: string) =>
    post<{ filledPath: string; query: string; body: Record<string, unknown> | null; auth: string; notes: string[]; known?: boolean }>(
      "/api-defs/sample", { method, path }),
  suites: () => get<ApiSuite[]>("/api-suites"),
  createSuite: (input: {
    name: string; cron: string; count: number; description?: string;
    tags?: string[]; status?: string; caseIds?: string[];
  }) => post<ApiSuite>("/api-suites", input),
  updateSuite: (id: string, input: Partial<Omit<ApiSuite, "id">>) =>
    patch<ApiSuite>(`/api-suites/${encodeURIComponent(id)}`, input),
  deleteSuite: (id: string) => del<null>(`/api-suites/${encodeURIComponent(id)}`),
  batchDeleteSuites: (ids: string[]) => post<{ deleted: number }>("/api-suites/batch-delete", { ids }),
  /** 一键编排为场景草稿（阶段一只落草稿） */
  createScenarioFromCases: (caseIds: string[]) =>
    post<ApiScenario>("/api-scenarios/from-cases", { caseIds }),
  /* ---------- 场景用例 ---------- */
  scenarios: () => get<ApiScenario[]>("/api-scenarios"),
  scenario: (id: string) => get<ApiScenario>(`/api-scenarios/${encodeURIComponent(id)}`),
  createScenario: (input: {
    name: string; description?: string; sourceType?: string; sourceRefs?: unknown[];
    variables?: ScenarioVariable[]; steps?: ScenarioStep[]; status?: string;
  }) => post<ApiScenario>("/api-scenarios", input),
  updateScenario: (id: string, input: {
    name?: string; description?: string; variables?: ScenarioVariable[]; steps?: ScenarioStep[]; status?: string;
  }) => put<ApiScenario>(`/api-scenarios/${encodeURIComponent(id)}`, input),
  deleteScenario: (id: string) => del<null>(`/api-scenarios/${encodeURIComponent(id)}`),
  /** 自动关联步骤间变量：创建接口返回值 → 后续路径/查询串/请求体 */
  linkScenarioVariables: (steps: ScenarioStep[], variables: ScenarioVariable[]) =>
    post<ScenarioLinkResult>("/api-scenarios/link-variables", { steps, variables }),
  /** 单步调试：through=true 时先执行前置步骤带出变量，不写执行记录 */
  debugScenarioStep: (input: {
    steps: ScenarioStep[]; variables: ScenarioVariable[]; stepId: string; through: boolean;
  }) => post<ScenarioDebugResult>("/api-scenarios/debug-step", input),
  /** 智能编排：可编排资源候选 */
  scenarioResources: () => get<ScenarioResourceCandidate[]>("/api-scenarios/resource-candidates"),
  /** 智能编排预览（不落库） */
  smartScenarioPreview: (input: { goal?: string; resource?: string; cleanup?: boolean }) =>
    post<SmartScenarioDraft>("/api-scenarios/smart-preview", input),
  /** 智能编排生成场景草稿 */
  smartScenarioGenerate: (input: { goal?: string; resource?: string; cleanup?: boolean; name?: string }) =>
    post<ScenarioGenerationResult>("/api-scenarios/smart-generate", input),
  /** 一键修复：返回修复后的步骤与动作 */
  repairScenarioSteps: (input: { steps: ScenarioStep[]; variables: ScenarioVariable[]; stepId: string }) =>
    post<ScenarioRepairResult>("/api-scenarios/repair", input),
  previewScenario: (sourceType: "functional_case" | "api_case", caseIds: string[]) =>
    post<ScenarioGenerationResult>("/api-scenarios/preview", { sourceType, caseIds }),
  fromFunctionalCases: (caseIds: string[], name = "") =>
    post<ScenarioGenerationResult>("/api-scenarios/from-functional-cases", { caseIds, name }),
  fromApiCases: (caseIds: string[], name = "") =>
    post<ScenarioGenerationResult>("/api-scenarios/from-api-cases", { caseIds, name }),
  runScenario: (id: string) =>
    post<Task>(`/api-scenarios/${encodeURIComponent(id)}/run`, {}),
  /** 真实执行套件：后台任务驱动，可带环境/超时/重试 */
  runSuite: (id: string, opts?: { envId?: string; timeoutSeconds?: number; retries?: number; concurrency?: number; executionMode?: "native" | "pytest-xdist" }) =>
    post<Task>(`/api-suites/${encodeURIComponent(id)}/run`, opts ?? {}),
  reports: (filters?: {
    executionType?: string; status?: string; trigger?: string;
    caseId?: string; scenarioId?: string; suiteId?: string; taskId?: string;
    from?: string; to?: string;
  }) => {
    const qs = new URLSearchParams();
    if (filters?.executionType) qs.set("executionType", filters.executionType);
    if (filters?.status) qs.set("status", filters.status);
    if (filters?.trigger) qs.set("trigger", filters.trigger);
    if (filters?.caseId) qs.set("caseId", filters.caseId);
    if (filters?.scenarioId) qs.set("scenarioId", filters.scenarioId);
    if (filters?.suiteId) qs.set("suiteId", filters.suiteId);
    if (filters?.taskId) qs.set("taskId", filters.taskId);
    if (filters?.from) qs.set("from", filters.from);
    if (filters?.to) qs.set("to", filters.to);
    const query = qs.toString();
    return get<ApiExecution[]>(`/api-reports${query ? `?${query}` : ""}`);
  },
  batchDeleteReports: (ids: string[]) => post<{ deleted: number }>("/api-reports/batch-delete", { ids }),
  /** 批量/单接口执行：后台任务驱动，进度在任务悬浮窗可见 */
  runBatch: (body: { filters: ApiBatchFilters; options?: ApiBatchOptions; trigger?: "batch" | "api" }) =>
    post<Task>("/api-cases/run-batch", body),
  /** 报告详情（含逐条执行证据 results；列表接口省略） */
  report: (id: string) => get<ApiReport>(`/api-reports/${encodeURIComponent(id)}`),
  mergeReports: (reportIds: string[], name?: string) =>
    post<{ reportId: string; total: number; passed: number; failed: number; skipped: number }>(
      "/api-reports/merge", { reportIds, name }),
  /** 框架能力自检：环境/凭据/落库校验/执行器/断言/报告/JUnit */
  capabilities: () => get<ApiCapability>("/api-automation/capabilities"),
  /** 下载 JUnit XML（沿用 http.ts 的鉴权与项目头） */
  downloadJunit: async (id: string, filename?: string) => {
    const blob = await download(`/api-reports/${encodeURIComponent(id)}/junit`);
    downloadBlob(filename ?? `api-report-${id}.xml`, blob);
  },
  /** 人工改判业务归因（三分法，批次 5） */
  retriage: (reportId: string, index: number, triage: string) =>
    patch<ApiReport>(`/api-reports/${encodeURIComponent(reportId)}/triage`, { index, triage }),
  /** AI 失败归因（可选增强）：模型不可用时返回 unavailable，规则聚类不受影响 */
  aiAnalysis: (reportId: string, refresh = false) =>
    post<AiAnalysis>(`/api-reports/${encodeURIComponent(reportId)}/ai-analysis${refresh ? "?refresh=true" : ""}`),

  /* ---------- 接口规范资产 ---------- */
  specs: () => get<ApiSpec[]>("/api-specs"),
  spec: (id: string) => get<ApiSpec>(`/api-specs/${encodeURIComponent(id)}`),
  uploadSpec: (file: File, meta: { name: string; description: string; type: string }) => {
    const form = new FormData();
    form.append("file", file);
    form.append("name", meta.name);
    form.append("description", meta.description);
    form.append("type", meta.type);
    return upload<ApiSpec>("/api-specs", form);
  },
  deleteSpec: (id: string) => del<null>(`/api-specs/${encodeURIComponent(id)}`),
  reparseSpec: (id: string) => post<Task>(`/api-specs/${encodeURIComponent(id)}/parse`),
  generateFromSpec: (id: string, input: { endpointKeys?: string[]; requirementId?: string }) =>
    post<SpecGenerationResult>(`/api-specs/${encodeURIComponent(id)}/generate-cases`, input),

  /* ---- row33 Allure 报告产物 ---- */
  /** 生成 Allure 产物（结果目录 + HTML 站点 + zip）；CLI 缺失时 cliMissing=true */
  buildAllure: (reportId: string) =>
    post<AllureBuildResult>(`/api-reports/${encodeURIComponent(reportId)}/allure`),
  allureStatus: (reportId: string) =>
    get<AllureStatus>(`/api-reports/${encodeURIComponent(reportId)}/allure/status`),
  allureHtml: (reportId: string) =>
    download(`/api-reports/${encodeURIComponent(reportId)}/allure/file/index.html`),
  downloadAllure: async (reportId: string) => {
    const zip = await download(`/api-reports/${encodeURIComponent(reportId)}/allure/download`);
    downloadBlob(`${reportId}-allure.zip`, zip);
  },
};
