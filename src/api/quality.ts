import { get } from "./http";

export interface QualityGate {
  projectId: string;
  passRate: number | null;
  passed: number;
  total: number;
  lastExecutedAt: string | null;
  openDefects: number;
  openP0P1: number;
  disclaimer: string;
}

export const qualityApi = {
  gate: () => get<QualityGate>("/quality-gate"),
};
