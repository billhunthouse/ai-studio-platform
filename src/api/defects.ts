import { get, post } from "./http";
import type { Defect, DefectDraft, DefectStats } from "./types";

export const defectsApi = {
  list: (params?: { status?: string; severity?: string; caseId?: string; requirementId?: string }) => {
    const qs = new URLSearchParams(Object.entries(params ?? {}).filter(([, v]) => v) as [string, string][]).toString();
    return get<Defect[]>(`/defects${qs ? `?${qs}` : ""}`);
  },
  stats: () => get<DefectStats>("/defects/stats"),
  overdue: () => get<Defect[]>("/defects/overdue"),
  get: (id: string) => get<Defect>(`/defects/${encodeURIComponent(id)}`),
  create: (input: { title: string; severity: string; assignee?: string; caseId?: string; requirementId?: string; detail?: string }) =>
    post<Defect>("/defects", input),
  transition: (id: string, to: string, comment = "") =>
    post<Defect>(`/defects/${encodeURIComponent(id)}/transition`, { to, comment }),
  comment: (id: string, text: string) =>
    post<Defect>(`/defects/${encodeURIComponent(id)}/comments`, { text }),

  drafts: (status?: string) => get<DefectDraft[]>(`/defect-drafts${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  createDraft: (input: { title: string; detail?: string; caseId?: string; requirementId?: string }) =>
    post<DefectDraft>("/defect-drafts", input),
  confirmDraft: (id: string, severity: string, assignee = "") =>
    post<Defect>(`/defect-drafts/${encodeURIComponent(id)}/confirm`, { severity, assignee }),
  cancelDraft: (id: string) => post<DefectDraft>(`/defect-drafts/${encodeURIComponent(id)}/cancel`),
};
