import { del, get, post } from "./http";
import type { AiAnalysis, ApiDefinitionInput, ApiEndpoint, ApiReport, ApiResponse, ApiSuite, Assertion, HttpMethod, Task } from "./types";

export const apiTestApi = {
  definitions: () => get<ApiEndpoint[]>("/api-defs"),
  create: (input: ApiDefinitionInput) => post<ApiEndpoint>("/api-defs", input),
  remove: (id: string) => del<null>(`/api-defs/${encodeURIComponent(id)}`),
  importYaml: (yaml: string, module = "导入") => post<ApiEndpoint[]>("/api-defs/import", { yaml, module }),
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
  /** AI 失败归因（可选增强）：模型不可用时返回 unavailable，规则聚类不受影响 */
  aiAnalysis: (reportId: string, refresh = false) =>
    post<AiAnalysis>(`/api-reports/${encodeURIComponent(reportId)}/ai-analysis${refresh ? "?refresh=true" : ""}`),
};
