import { get } from "./http";

export interface UsageTrendPoint {
  date: string;
  tokens: number;
}

export interface UsageSummary {
  rangeDays: number;
  totalPrompt: number;
  totalCompletion: number;
  totalTokens: number;
  calls: number;
  trend: UsageTrendPoint[];
  byModel: { model: string; prompt: number; completion: number; calls: number; tokens: number }[];
  byProject: { projectId: string; tokens: number }[];
  adoption: { total: number; adopted: number; rate: number | null };
}

export const usageApi = {
  summary: (days = 30) => get<UsageSummary>(`/usage/summary?days=${days}`),
};
