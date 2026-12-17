import { del, download, get, post, put, upload } from "./http";
import type { CaseReviewItem, CaseRunReport, TestCase } from "./types";

export interface ImportResult {
  created: number;
  updated: number;
  errors: string[];
}

/** 补充生成前的 dry-run 去重预览 */
export interface AgentCasePreview {
  requirementId: string;
  candidateCount: number;
  newCount: number;
  exactSkipped: string[];
  suspects: Array<{ title: string; existingTitle: string; score: number }>;
  suspectCount: number;
  bySection: Record<string, number>;
  /** 平台统一 Skill 元信息 */
  engine: "skill";
  skillId?: string;
  skillVersion?: string;
  sourceLevel?: "L0" | "L1" | "L2";
  qualityScore?: number;
  degraded?: boolean;
  automationSummary?: { A: number; B: number; C: number; D: number };
  pendingQuestions?: string[];
}

export type CaseLesson = {
  id: string;
  caseId: string;
  caseTitle?: string;
  requirementId?: string;
  module?: string;
  relatedApi?: string;
  oldExpected: string;
  newExpected: string;
  note?: string;
  actor?: string;
  source?: string;
  createdAt: string;
};

export const testcasesApi = {
  /** requirementId + section 同时在后端生效，确保列表只含本需求本章节用例 */
  list: (requirementId?: string, section?: string, requirementScope: "current" | "descendants" = "current") => {
    const qs = new URLSearchParams();
    if (requirementId) qs.set("requirementId", requirementId);
    if (section) qs.set("section", section);
    if (requirementId) qs.set("requirementScope", requirementScope);
    const query = qs.toString();
    return get<TestCase[]>(`/testcases${query ? `?${query}` : ""}`);
  },
  /** 列表摘要：不携带脚本/请求响应/断言全文，供用例列表首屏使用 */
  summary: (requirementId?: string, section?: string, requirementScope: "current" | "descendants" = "current") => {
    const qs = new URLSearchParams({ view: "summary" });
    if (requirementId) qs.set("requirementId", requirementId);
    if (section) qs.set("section", section);
    if (requirementId) qs.set("requirementScope", requirementScope);
    return get<{ items: TestCase[]; total: number; view: "summary" }>(`/testcases?${qs.toString()}`);
  },
  /** 用例详情：编辑/详情按需读取完整文档（含脚本与证据） */
  detail: (id: string) => get<TestCase>(`/testcases/detail/${encodeURIComponent(id)}`),
  create: (input: Omit<TestCase, "id" | "updatedAt" | "version" | "status">) =>
    post<TestCase>("/testcases", input),
  update: (id: string, body: Partial<TestCase> & { expectedNote?: string }) =>
    put<TestCase & { expectedLesson?: CaseLesson | null }>(`/testcases/${encodeURIComponent(id)}`, body),
  experience: (params: { requirementId?: string; module?: string; relatedApi?: string; limit?: number } = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== "") qs.set(key, String(value));
    });
    return get<CaseLesson[]>(`/testcases/experience${qs.toString() ? `?${qs}` : ""}`);
  },
  remove: (id: string) => del<null>(`/testcases/${encodeURIComponent(id)}`),
  engines: () => get<{
    engines: Array<{ value: "internal" | "external" | "agent"; label: string; available: boolean; desc: string }>;
    externalReady: boolean;
    model: string;
  }>("/testcases/engines"),
  generate: (input: {
    source: string;
    requirementId?: string;
    engine: "internal" | "external";
    strategies: string[];
    rag: boolean;
    model?: string;
    relatedRequirementIds?: string[];
    requirementVersionId?: string;
    requirementScope?: "current" | "descendants";
  }) => post<TestCase[] | { drafts?: TestCase[] }>("/testcases/generate", input),
  /** 资深测试工程师 AGENT：方法论驱动的专业用例生成（requirementId 空为全量补缺） */
  agentGenerate: (input: { requirementId?: string; dryRun?: boolean; overwrite?: boolean; includeTitles?: string[] }) =>
    post<{ message: string; output: string; totalCases: number }>("/testcases/agent/generate", input),
  /** 补充生成去重预览：不落库，返回新增/标题跳过/疑似重复 */
  agentPreview: (requirementId: string) =>
    post<AgentCasePreview>("/testcases/agent/preview", { requirementId }),
  submitReview: (cases: TestCase[]) => post<number>("/testcases/review", { cases }),
  /** 按当前接口契约重新生成 DB 校验（列表接口改为 COUNT 数量校验） */
  refreshDbCheck: (id: string) => post<{ dbCheck: string; verifyDb: Record<string, unknown>; message: string }>(
    `/testcases/${encodeURIComponent(id)}/refresh-db-check`, {}),
  /** 运行用例：API 用例真实执行；功能用例传 manualVerdict 记录人工结果 */
  run: (id: string, opts?: { force?: boolean; envId?: string; manualVerdict?: "通过" | "失败" | "阻塞"; manualNote?: string }) =>
    post<CaseRunReport>(`/testcases/${encodeURIComponent(id)}/run`, opts ?? {}),
  reviewQueue: () => get<CaseReviewItem[]>("/testcases/reviews"),
  /** 状态直转（外层一键操作）：提交评审（草稿/失败→待评审）、通过/驳回（评审者） */
  transition: (id: string, to: string, comment = "") =>
    post<{ status: string }>(`/testcases/${encodeURIComponent(id)}/transition`, { to, comment }),
  review: (caseId: string, action: "通过" | "驳回", comment: string) =>
    post<CaseReviewItem[]>(`/testcases/reviews/${encodeURIComponent(caseId)}`, { action, comment }),
  exportXlsx: () => download("/testcases/export.xlsx"),
  importXlsx: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return upload<ImportResult>("/testcases/import.xlsx", form);
  },
};
