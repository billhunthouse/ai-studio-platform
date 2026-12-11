import { del, download, get, post, put } from "./http";
import type { DataSet, DataTemplate, LedgerEnv } from "./types";

export const dataFactoryApi = {
  /* 环境台账 */
  environments: () => get<LedgerEnv[]>("/environments"),
  saveEnvironment: (input: {
    envId?: string; name: string; baseUrl: string; purpose?: string; owner?: string; baselineVersion?: string;
    adminUser?: string; adminPass?: string; cPhone?: string; cSms?: string;
    dbUrl?: string; redisUrl?: string; mqType?: string; mqUrl?: string; mqUser?: string; mqPass?: string;
  }) => post<LedgerEnv>("/environments", input),
  removeEnvironment: (id: string) => del<null>(`/environments/${encodeURIComponent(id)}`),

  /* 造数模板 */
  templates: () => get<DataTemplate[]>("/data-templates"),
  createTemplate: (input: Partial<DataTemplate>) => post<DataTemplate>("/data-templates", input),
  updateTemplate: (id: string, input: Partial<DataTemplate>) => put<DataTemplate>(`/data-templates/${encodeURIComponent(id)}`, input),
  removeTemplate: (id: string) => del<null>(`/data-templates/${encodeURIComponent(id)}`),
  runTemplate: (id: string, count?: number) => post<{ id: string }>(`/data-templates/${encodeURIComponent(id)}/run`, { count }),
  /** AI 生成 DSL 草稿（两段式第一阶段，不落库） */
  aiDraft: (prompt: string) => post<Partial<DataTemplate> & { conflicts: string[] }>("/data-templates/ai-draft", { prompt }),

  /* 数据产出 */
  datasets: (kind?: string) => get<DataSet[]>(`/data-sets${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`),
  dataset: (id: string) => get<DataSet>(`/data-sets/${encodeURIComponent(id)}`),
  exportCsv: (id: string) => download(`/data-sets/${encodeURIComponent(id)}/export.csv`),
  reclaim: (id: string) => post<{ id: string }>(`/data-sets/${encodeURIComponent(id)}/reclaim`),

  /** 设为接口用例的默认数据集（datasetId 为空则解除） */
  bindDefaultDataset: (apiId: string, datasetId: string) =>
    post<unknown>(`/api-defs/${encodeURIComponent(apiId)}/default-dataset`, { datasetId }),
};
