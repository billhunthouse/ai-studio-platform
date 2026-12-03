import { get, post, put, del } from "./http";
import type {
  ExternalCatalogItem, ExternalImportResult, FlowDashboard, FlowRun, FlowTemplate,
  HubSkill, HubSkillDetail, MarketRegistry, MarketSyncLog, McpConfigExport, McpService, McpServiceDetail,
  RuleDefinition, ScanExemption, ScanReport, SkillMdExport, SkillVersion,
} from "./types";

/* ---------------- Skill Hub（技能市场） ---------------- */
export const skillHubApi = {
  list: (q: { category?: string; lLevel?: string; risk?: string; keyword?: string } = {}) => {
    const params = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
    return get<HubSkill[]>(`/hub/skills?${params}`);
  },
  detail: (id: string) => get<HubSkillDetail>(`/hub/skills/${encodeURIComponent(id)}`),
  skillMd: (id: string, mode: "auto" | "local" | "ai" = "auto") =>
    get<SkillMdExport>(`/hub/skills/${encodeURIComponent(id)}/skill.md?mode=${mode}`),
  install: (id: string, mode: "auto" | "local" | "ai" = "local") =>
    post<{ dir: string; file: string; created: boolean; filename: string; version: string }>(`/hub/skills/${encodeURIComponent(id)}/install?mode=${mode}`),
  create: (body: { name: string; description: string; category: string; tags: string[]; lLevel: string; visibility: string; content: string; rules: RuleDefinition[]; specDoc?: string }) =>
    post<HubSkill & { firstVersion: SkillVersion }>("/hub/skills", body),
  publishVersion: (id: string, body: { version: string; content: string; rules: RuleDefinition[]; changelog: string }) =>
    post<SkillVersion>(`/hub/skills/${encodeURIComponent(id)}/versions`, body),
  tagVersion: (id: string, version: string, tag: string) =>
    post<SkillVersion>(`/hub/skills/${encodeURIComponent(id)}/versions/${encodeURIComponent(version)}/tag`, { tag }),
  rollback: (id: string, version: string) =>
    post<HubSkill>(`/hub/skills/${encodeURIComponent(id)}/versions/${encodeURIComponent(version)}/rollback`),
  online: (id: string) => post<HubSkill>(`/hub/skills/${encodeURIComponent(id)}/online`),
  offline: (id: string, mode: "soft" | "hard") =>
    post<HubSkill & { degradedFlows: { id: string; name: string }[] }>(`/hub/skills/${encodeURIComponent(id)}/offline`, { mode }),
  subscribe: (id: string) => post<{ token: string }>(`/hub/skills/${encodeURIComponent(id)}/subscribe`),
  feedback: (id: string, body: { rating: number; category: string; comment: string }) =>
    post(`/hub/skills/${encodeURIComponent(id)}/feedback`, body),
  externalCatalog: (keyword = "") =>
    get<ExternalCatalogItem[]>(`/hub/skills/external/catalog${keyword ? `?keyword=${encodeURIComponent(keyword)}` : ""}`),
  importExternal: (externalId: string) =>
    post<ExternalImportResult>(`/hub/skills/external/import/${encodeURIComponent(externalId)}`),
};

/* ---------------- MCP 服务市场 ---------------- */
export const mcpMarketApi = {
  list: (q: { keyword?: string; health?: string; online?: string } = {}) => {
    const params = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
    return get<McpService[]>(`/mcp/market/services?${params}`);
  },
  detail: (id: string) => get<McpServiceDetail>(`/mcp/market/services/${encodeURIComponent(id)}`),
  config: (id: string) => get<McpConfigExport>(`/mcp/market/services/${encodeURIComponent(id)}/config`),
  install: (id: string) =>
    post<{ dir: string; file: string; notesFile: string; created: boolean; filename: string; serverKey: string; settings: { file: string; merged: boolean; created: boolean; overwritten: boolean; serverKey: string } }>(`/mcp/market/services/${encodeURIComponent(id)}/install`),
  register: (body: { name: string; description: string; endpoint: string; protocol: string; capabilities: McpService["capabilities"]; riskTags: string[]; authType: string; credential: Record<string, string> }) =>
    post<McpService & { gate: string; message?: string; scanReport?: ScanReport }>("/mcp/market/services", body),
  healthCheck: (id: string) => post(`/mcp/market/services/${encodeURIComponent(id)}/health-check`),
  online: (id: string) => post<McpService>(`/mcp/market/services/${encodeURIComponent(id)}/online`),
  offline: (id: string, mode: "soft" | "hard") =>
    post<McpService & { degradedFlows: { id: string; name: string }[] }>(`/mcp/market/services/${encodeURIComponent(id)}/offline`, { mode }),
  subscribe: (id: string) => post<{ token: string }>(`/mcp/market/services/${encodeURIComponent(id)}/subscribe`),
  invoke: (id: string, body: { capability: string; params: Record<string, unknown>; token?: string }) =>
    post<{ traceId: string; status: string; latencyMs: number; result: Record<string, unknown> }>(`/mcp/market/gateway/${encodeURIComponent(id)}/invoke`, body),
  feedback: (id: string, body: { rating: number; category: string; comment: string }) =>
    post(`/mcp/market/services/${encodeURIComponent(id)}/feedback`, body),
  externalCatalog: (keyword = "") =>
    get<ExternalCatalogItem[]>(`/mcp/market/external/catalog${keyword ? `?keyword=${encodeURIComponent(keyword)}` : ""}`),
  importExternal: (externalId: string) =>
    post<ExternalImportResult>(`/mcp/market/external/import/${encodeURIComponent(externalId)}`),
};

/* ---------------- 统一安全扫描中心 ---------------- */
export const securityCenterApi = {
  scan: (body: { scene: string; targetRef: Record<string, string>; content: string }) =>
    post<ScanReport>("/security-center/scans", body),
  list: (scene = "") => get<ScanReport[]>(`/security-center/scans${scene ? `?scene=${scene}` : ""}`),
  detail: (id: string) => get<ScanReport>(`/security-center/scans/${encodeURIComponent(id)}`),
  exemptions: () => get<ScanExemption[]>("/security-center/exemptions"),
  exempt: (body: { fingerprint: string; targetKey: string; reason: string; days?: number }) =>
    post<ScanExemption>("/security-center/exemptions", body),
  rescan: (targetType: "skill" | "mcp", targetId: string) =>
    post<{ report: ScanReport; degradedFlows: { id: string; name: string }[] }>("/security-center/rescan", { targetType, targetId }),
};

/* ---------------- L1/L2/L3 流程规范体系 ---------------- */
export const flowApi = {
  templates: () => get<FlowTemplate[]>("/flow/templates"),
  template: (id: string) => get<FlowTemplate>(`/flow/templates/${encodeURIComponent(id)}`),
  createTemplate: (body: Partial<FlowTemplate>) => post<FlowTemplate>("/flow/templates", body),
  updateTemplate: (id: string, body: Partial<FlowTemplate>) => put<FlowTemplate>(`/flow/templates/${encodeURIComponent(id)}`, body),
  deleteTemplate: (id: string) => del<null>(`/flow/templates/${encodeURIComponent(id)}`),
  switchLevel: (id: string, level: string, reason: string) =>
    post<FlowTemplate>(`/flow/templates/${encodeURIComponent(id)}/level`, { level, reason }),
  run: (id: string, input: string) => post<FlowRun>(`/flow/templates/${encodeURIComponent(id)}/run`, { input }),
  runs: (templateId = "") => get<FlowRun[]>(`/flow/runs${templateId ? `?template_id=${templateId}` : ""}`),
  runDetail: (id: string) => get<FlowRun>(`/flow/runs/${encodeURIComponent(id)}`),
  intervene: (id: string, body: { nodeId?: string; reason: string; action: string }) =>
    post<FlowRun>(`/flow/runs/${encodeURIComponent(id)}/intervene`, body),
  dashboard: () => get<FlowDashboard>("/flow/dashboard"),
  ruleFeedback: (body: { ruleId: string; ruleName: string; category: string; comment: string; flowRunId?: string }) =>
    post("/flow/rule-feedback", body),
};

/* ---------------- 外部市场注册中心 ---------------- */
export const marketRegistryApi = {
  list: () => get<MarketRegistry[]>("/market/registries"),
  create: (body: { type: "skill" | "mcp"; name: string; baseUrl: string; description?: string; enabled?: boolean }) =>
    post<MarketRegistry>("/market/registries", body),
  update: (id: string, body: Partial<Pick<MarketRegistry, "name" | "baseUrl" | "description" | "enabled" | "syncMode">>) =>
    put<MarketRegistry>(`/market/registries/${encodeURIComponent(id)}`, body),
  remove: (id: string) => del<{ id: string; deleted: boolean }>(`/market/registries/${encodeURIComponent(id)}`),
  sync: (id: string) =>
    post<{ registry: MarketRegistry; log: MarketSyncLog; itemCount: number }>(`/market/registries/${encodeURIComponent(id)}/sync`),
  syncLogs: () => get<MarketSyncLog[]>("/market/registries/sync-logs"),
};
