import { del, download, get, post, projectHttp, put, upload } from "./http";
import type {
  GenerationResult,
  Prototype,
  Requirement,
  RequirementApproval,
  RequirementReview,
  ReviewOverview,
  SplitChild,
} from "./types";

export interface EnrichKnowledgeHit {
  kbId: string;
  kbName: string;
  docId: string;
  doc: string;
  chunkIndex: number;
  content: string;
  score: number;
  sourceSha256?: string;
}

export interface EnrichBusinessRule {
  text: string;
  evidence?: string;
}

export interface EnrichAcceptance {
  id?: string;
  frId?: string;
  type?: string;
  given: string;
  when: string;
  then: string[];
  text?: string;
  checked?: boolean;
  source?: string;
}

export interface RequirementEnrichDraft {
  requirementId: string;
  businessRules: EnrichBusinessRule[];
  acceptance: EnrichAcceptance[];
  suggestionsUsed: number;
  knowledge: EnrichKnowledgeHit[];
  knowledgeUsed: boolean;
}

export function requirementApprovalApi(pid: string, requirementId: string) {
  const http = projectHttp(pid);
  const path = `/requirements/${encodeURIComponent(requirementId)}/approval`;
  return {
    get: () => http.get<RequirementApproval>(path),
    submit: (comment: string) => http.post<RequirementApproval>(path + "/submit", { comment }),
    comment: (comment: string) => http.post<RequirementApproval>(path + "/comments", { comment }),
    decide: (action: "通过" | "驳回", comment: string) => http.post<RequirementApproval>(path + "/decision", { action, comment }),
  };
}

export const requirementsApi = {
  list: () => get<Requirement[]>("/requirements"),
  get: (id: string) => get<Requirement>(`/requirements/${encodeURIComponent(id)}`),
  create: (input: { title: string; priority: Requirement["priority"]; description: string; owner: string; docName?: string }) =>
    post<Requirement>("/requirements", input),
  remove: (id: string) => del<null>(`/requirements/${encodeURIComponent(id)}`),
  update: (id: string, patch: { title?: string; priority?: Requirement["priority"]; status?: string; owner?: string; description?: string }) =>
    put<Requirement>(`/requirements/${encodeURIComponent(id)}`, patch),
  upload: (files: File[], title: string) => {
    const form = new FormData();
    form.append("title", title);
    files.forEach((file) => form.append("files", file));
    return upload<Requirement>("/requirements/upload", form);
  },
  generate: (id: string, kind: "prototype" | "api") =>
    post<GenerationResult>(`/requirements/${encodeURIComponent(id)}/generate`, { kind }),
  savePrototype: (id: string, prototype: Prototype) =>
    put<Requirement>(`/requirements/${encodeURIComponent(id)}/prototype`, prototype),
  saveYaml: (id: string, yaml: string) =>
    put<Requirement>(`/requirements/${encodeURIComponent(id)}/yaml`, { yaml }),
  split: (id: string) => post<Requirement>(`/requirements/${encodeURIComponent(id)}/split`),
  confirmSplit: (id: string, children: SplitChild[]) =>
    post<Requirement[]>(`/requirements/${encodeURIComponent(id)}/split/confirm`, { children }),
  children: (id: string) => get<Requirement[]>(`/requirements/${encodeURIComponent(id)}/children`),
  downloadFile: (requirementId: string, fileId: string) =>
    download(`/requirements/${encodeURIComponent(requirementId)}/files/${encodeURIComponent(fileId)}`),
  fileText: (requirementId: string, fileId: string) =>
    get<{ filename: string; text: string; parseStatus: string }>(
      `/requirements/${encodeURIComponent(requirementId)}/files/${encodeURIComponent(fileId)}/text`,
    ),
  /** 需求挖掘器：预览（不落库） */
  minePreview: () => post<MinePreview>("/requirements/mine/preview", {}),
  /** App 工程挖掘预览：手测清单/页面代码逆向功能模块，不走接口资产 */
  mineAppPreview: () => post<AppMinePreview>("/requirements/mine-app/preview", {}),
  /** 需求挖掘器：工程类型探测（backend/web/h5/mp/app 与可生成用例类型） */
  mineDetect: () => get<{
    platforms: string[]; caseTypes: string[];
    byRepo: Array<{ repoId: string; name: string; role: string; system: string; path: string; platforms: string[] }>;
  }>("/requirements/mine/detect"),
  /** 需求挖掘器：落库（moduleKeys 空/缺省 = 全部模块；幂等；可同步生成用例） */
  mineApply: (moduleKeys?: string[], opts?: { generateCases?: boolean; caseTypes?: string[]; limitPerType?: number }) =>
    post<{
      modulesCreated: number; modulesUpdated: number; featuresCreated: number;
      relationsProposed: number; message: string;
      caseGen?: { created: number; byType: Record<string, number>; skipped: number;
                  platforms: string[]; requirements: number; error?: string };
    }>("/requirements/mine/apply", {
      moduleKeys: moduleKeys ?? null,
      generateCases: opts?.generateCases ?? true,
      caseTypes: opts?.caseTypes ?? null,
      limitPerType: opts?.limitPerType ?? 50,
    }),
  /** App 工程挖掘落库（幂等，可同步生成用例） */
  mineAppApply: (moduleKeys?: string[], opts?: { generateCases?: boolean; caseTypes?: string[]; limitPerType?: number }) =>
    post<{
      modulesCreated: number; modulesUpdated: number; featuresCreated: number;
      message: string;
      caseGen?: { created: number; byType: Record<string, number>; skipped: number; platforms: string[]; error?: string; requirements?: number };
    }>("/requirements/mine-app/apply", {
      moduleKeys: moduleKeys ?? null,
      generateCases: opts?.generateCases ?? true,
      caseTypes: opts?.caseTypes ?? null,
      limitPerType: opts?.limitPerType ?? 50,
    }),
  /** 需求质量评估：执行（单条 requirementId 同步返回；空 body 或批量 = 后台任务异步） */
  review: (requirementId?: string) =>
    post<{ total: number; async?: boolean; taskId?: string; results?: Array<{ requirementId: string; title: string; status: string; review?: RequirementReview }> }>(
      "/requirements/review",
      requirementId ? { requirementId } : {},
    ),
  /** 需求质量评估：项目摘要列表（最新在前） */
  reviewResults: () => get<RequirementReview[]>("/requirements/review/results"),
  /** 需求质量评估：项目级概览（整体评分/分布/四维度健康度/待整改清单） */
  reviewOverview: () => get<ReviewOverview>("/requirements/review/overview"),
  /** 需求质量评估：单条最新完整结果 */
  reviewDetail: (requirementId: string) =>
    get<RequirementReview>(`/requirements/${encodeURIComponent(requirementId)}/review`),
  /** 需求补全：基于评估整改建议，批量补全业务规则与验收标准（空 body 或批量 = 后台任务） */
  enrich: (requirementId?: string) =>
    post<{ total: number; async?: boolean; taskId?: string; results?: Array<{ requirementId: string; title: string; status: string; businessRules?: number; acceptance?: number; error?: string }> }>(
      "/requirements/enrich",
      requirementId ? { requirementId } : {},
    ),
  /** 生成单条需求补全草稿：关联项目知识库，返回可编辑内容，不直接写库 */
  enrichDraft: (requirementId: string, kbId?: string) =>
    post<RequirementEnrichDraft>("/requirements/enrich/draft", { requirementId, ...(kbId ? { kbId } : {}) }),
  /** 保存用户编辑后的补全内容（显式确认后才写回 PRD） */
  applyEnrich: (requirementId: string, businessRules: EnrichBusinessRule[], acceptance: EnrichAcceptance[]) =>
    post<{ requirementId: string; status: string; businessRules: number; acceptance: number }>(
      "/requirements/enrich/apply",
      { requirementId, businessRules, acceptance },
    ),
};

/** 需求挖掘预览：系统 → 业务模块 → 功能点 */
export interface MinePreview {
  systems: Array<{
    service: string;
    modules: Array<{
      key: string; title: string; service: string; apiCount: number;
      exists: boolean; existingId: string;
      features: Array<{
        spine: string; title: string; role: string;
        apis: Array<{ id: string; method: string; path: string; summary: string }>;
      }>;
    }>;
  }>;
  stats: { apis: number; modules: number; features: number; existingModules: number };
}

/** App 工程挖掘预览：手测清单/页面代码 → 功能模块 → 功能点（不产出接口资产） */
export interface AppMinePreview {
  app: { name: string; version: string; description: string; deps: string[] };
  systems: Array<{
    service: string;
    modules: Array<{
      key: string; title: string; service: string; source: string;
      featureCount: number; exists: boolean; existingId: string;
      features: Array<{ spine: string; title: string; evidence: string }>;
    }>;
  }>;
  stats: { modules: number; features: number; sources: string[]; existingModules: number };
}
