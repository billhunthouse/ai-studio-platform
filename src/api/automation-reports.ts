import { get } from "./http";

export type AutomationSource = "api" | "ui";

export interface AutomationReportItem {
  id: string;
  source: AutomationSource;
  sourceLabel: string;
  kind: string;
  name: string;
  trigger: string;
  result: string;
  passed: number;
  total: number;
  failed: number;
  skipped: number;
  assertions: number;
  assertionsPassed: number;
  createdAt: string;
  duration: string;
  durationMs: number;
  operator: string;
  environment: { name?: string; baseUrl?: string };
  caseIds: string[];
  requirementIds: string[];
  hasEvidence: boolean;
  reportId: string;
}

export interface AutomationReportsPayload {
  items: AutomationReportItem[];
  stats: { total: number; passed: number; failed: number; api: number; ui: number };
}

export interface AutomationReportDetail {
  source: AutomationSource;
  kind?: string;
  report: Record<string, unknown>;
}

export const automationReportsApi = {
  list: (params?: { source?: string; result?: string; trigger?: string; keyword?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(params ?? {})) {
      if (value !== undefined && value !== "") qs.set(key, String(value));
    }
    const query = qs.toString();
    return get<AutomationReportsPayload>(`/automation-reports${query ? `?${query}` : ""}`);
  },
  detail: (id: string, source: AutomationSource) =>
    get<AutomationReportDetail>(`/automation-reports/${encodeURIComponent(id)}?source=${source}`),
};
