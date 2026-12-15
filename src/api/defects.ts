import { get, post } from "./http";
import type { Defect, DefectDraft, DefectStats } from "./types";

/** 禅道缺陷（概览字段 + 跳转坐标，不含正文） */
export type ZentaoBug = {
  id: string;
  title: string;
  status: string;
  statusLabel: string;
  severity: string;
  pri: string | number;
  openedBy: string;
  assignedTo: string;
  openedDate: string;
  /** 点击详情跳转到禅道系统 */
  zentaoUrl: string;
};

export type Bucket = { name: string; count: number };

export type ZentaoOverview = {
  connected: boolean;
  baseUrl: string;
  latencyMs: number;
  product: string;
  total: number;
  openCount: number;
  byStatus: Bucket[];
  bySeverity: Bucket[];
  byAssignee: Bucket[];
  bugs: ZentaoBug[];
  error: string;
  /** 缺陷列表页兜底跳转地址（概览拿不到时也能进禅道） */
  browseUrl: string;
  /** 实例本身是否健康（区分「配置错」和「禅道坏了」） */
  instanceHealthy: boolean;
};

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

  /** 禅道缺陷集成（row46/47/48）：只展示概览，点击跳转禅道 */
  zentaoStatus: () => get<{
    connected: boolean;
    baseUrl: string;
    latencyMs: number;
    account: string;
    product: string;
    error: string;
  }>("/zentao/status"),

  zentaoOverview: (productId = "") =>
    get<ZentaoOverview>(`/zentao/overview${productId ? `?productId=${encodeURIComponent(productId)}` : ""}`),

  zentaoBugs: (productId = "", limit = 200) => {
    const qs = new URLSearchParams();
    if (productId) qs.set("productId", productId);
    qs.set("limit", String(limit));
    return get<{ bugs: ZentaoBug[]; error: string }>(`/zentao/bugs?${qs}`);
  },

  zentaoSync: (productId = "") =>
    post<{ synced: number; product: string; byStatus: Bucket[]; bySeverity: Bucket[]; error: string }>(
      "/zentao/sync", { productId },
    ),
};
