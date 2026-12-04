import { del, get, post } from "./http";

/** 一句话生成目标：app / webui 已实现，api 为接口预留（后端会明确拒绝）。 */
export type OneLinerTarget = "app" | "webui" | "api";

export interface OneLinerTargetInfo {
  key: OneLinerTarget;
  label: string;
  framework: string;
  enabled: boolean;
  reason?: string;
}

export interface OneLinerIrStep {
  index: number;
  raw: string;
  keyword: string;
  args: Record<string, string>;
  confidence: "high" | "medium" | "low";
  note?: string;
}

export interface OneLinerScan {
  verdict: "passed" | "warned" | "blocked";
  findings: { rule: string; severity: string; line: number; message: string; excerpt: string }[];
  stats: { high: number; medium: number };
}

export interface OneLinerCase {
  title: string;
  designMethod: string;
  priority: "P0" | "P1" | "P2";
  confidence: "high" | "low";
  irSteps: OneLinerIrStep[];
  script: string;
  framework: string;
  scan: OneLinerScan;
  warnings: string[];
  needsReview: boolean;
}

export interface OneLinerPlan {
  target: OneLinerTarget;
  targetLabel: string;
  engine: "llm" | "rules";
  contextUsed: boolean;
  contextLines: number;
  warnings: string[];
  cases: OneLinerCase[];
  limit: number;
}

export interface OneLinerDraft extends OneLinerCase {
  id: string;
  target: OneLinerTarget;
  targetLabel: string;
  sourceSentence: string;
  contextUsed: boolean;
  status: "草稿" | "已发布";
  assetId: string;
  createdAt: string;
  updatedAt: string;
}

export const oneLinerApi = {
  targets: () => get<OneLinerTargetInfo[]>("/one-liner/targets"),
  plan: (input: {
    sentence: string;
    target: OneLinerTarget;
    limit?: number;
    contextText?: string;
    useContext?: boolean;
    packageName?: string;
    baseUrl?: string;
  }) => post<OneLinerPlan>("/one-liner/plan", input),
  save: (input: {
    sentence: string;
    target: OneLinerTarget;
    contextUsed?: boolean;
    packageName?: string;
    baseUrl?: string;
    cases: OneLinerCase[];
  }) => post<{ created: OneLinerDraft[]; skipped: { index: number; reason: string }[]; count: number }>(
    "/one-liner/drafts", input,
  ),
  drafts: () => get<OneLinerDraft[]>("/one-liner/drafts"),
  publish: (id: string) => post<{ assetId: string; collection: string; status: string }>(
    `/one-liner/drafts/${encodeURIComponent(id)}/publish`, {},
  ),
  remove: (id: string) => del<{ deleted: string }>(`/one-liner/drafts/${encodeURIComponent(id)}`),
};
