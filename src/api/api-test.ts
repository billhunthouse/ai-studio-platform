import { del, download, get, patch, post } from "./http";
import { downloadBlob } from "../lib/download";
import type {
  AiAnalysis, ApiBatchFilters, ApiBatchOptions, ApiCapability, ApiDefinitionInput, ApiEndpoint, ApiReport,
  ApiResponse, ApiSuite, Assertion, AssertionResult, HttpMethod, Task,
} from "./types";

/** 接口用例生成结果（含自检执行） */
export interface ApiCaseGenResult {
  created: number;
  cases: Array<{ id: string; title: string; type: string; priority: string; assertions: Assertion[] }>;
  runs: Array<{ caseId: string; title: string; verdict: string; detail: string; assertions: AssertionResult[] }>;
  message: string;
}

export const apiTestApi = {
  definitions: () => get<ApiEndpoint[]>("/api-defs"),
  create: (input: ApiDefinitionInput) => post<ApiEndpoint>("/api-defs", input),
  remove: (id: string) => del<null>(`/api-defs/${encodeURIComponent(id)}`),
  importYaml: (yaml: string, module = "导入") => post<ApiEndpoint[]>("/api-defs/import", { yaml, module }),
  /** 把代码扫描出的接口（trace_apis）同步进接口管理：幂等，按服务分组，状态待调试 */
  syncTrace: () => post<{ created: number; skipped: number; total: number }>("/api-defs/sync-trace"),
  /** 契约+需求双驱动生成接口用例（草稿待评审），run=true 生成后立即自检执行；
   *  obligationType 非空时走义务定向生成（试点 money_precision，只补该类缺口） */
  generateCases: (input: { apiId?: string; method?: string; path?: string; module?: string;
                           requirementId?: string; obligationType?: string; run?: boolean }) =>
    post<ApiCaseGenResult>("/api-defs/generate-cases", input),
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
    method: HttpMethod; url: string; body: string;
    auth?: "admin" | "customer" | "none";
    headers?: Record<string, string>;
    assertions: Assertion[];
  }) => post<ApiResponse>("/api-defs/send", req),
  /** 真实样本探测：替换路径占位、按契约构造请求体（来自 case_runner 运行引擎） */
  sample: (method: string, path: string) =>
    post<{ filledPath: string; query: string; body: Record<string, unknown> | null; auth: string; notes: string[]; known?: boolean }>(
      "/api-defs/sample", { method, path }),
  suites: () => get<ApiSuite[]>("/api-suites"),
  createSuite: (input: { name: string; cron: string; count: number }) => post<ApiSuite>("/api-suites", input),
  /** 真实执行套件（地基一 W2）：后台任务驱动，返回任务记录，进度在任务悬浮窗可见 */
  runSuite: (id: string) => post<Task>(`/api-suites/${encodeURIComponent(id)}/run`),
  reports: () => get<ApiReport[]>("/api-reports"),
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
};
