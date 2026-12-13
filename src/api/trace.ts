import { get, post, put, projectHttp } from "./http";
import type { Requirement } from "./types";

export interface TraceRelation {
  relationId: string;
  relType: string;
  directionLabel?: string;
  src: { type: string; id: string; name?: string };
  dst: { type: string; id: string; name?: string };
  type?: string;
  id?: string;
  name?: string;
  source: string;
  confidence: number;
  status: string;
  note?: string;
  createdAt?: string | null;
  validFromRelease?: string | null;
  validToRelease?: string | null;
}

/** 系统拓扑（知识图谱第二层：系统/服务/前端应用间的拓扑） */
export interface TopologyNode {
  id: string;
  kind: "system" | "microservice" | "frontend_app" | "gateway";
  kindLabel: string;
  name: string;
  platform: string;
  owner: string;
  repo: string;
  module: string;
  description: string;
  status: string;
  source: string;
  stats?: { apiCount: number; tableCount: number };
}

export interface TopologyLink {
  id: string;
  srcId: string;
  dstId: string;
  linkType: string;
  linkLabel: string;
  contract: string;
  topic: string;
  evidence: string;
  source: string;
  confidence: number;
  status: string;
  note: string;
  srcName?: string;
  dstName?: string;
}

export interface TopologyGraph {
  nodes: TopologyNode[];
  links: TopologyLink[];
  stats: {
    nodes: number; links: number;
    byKind: Record<string, number>; byLinkType: Record<string, number>;
    pendingLinks: number;
  };
}

export interface TopologyNeighbors {
  node: TopologyNode;
  upstream: Array<{ link: TopologyLink; node: TopologyNode }>;
  downstream: Array<{ link: TopologyLink; node: TopologyNode }>;
}

export interface DataLineageItem {
  tableId: string;
  table: string;
  database: string;
  schema?: string;
  services: Array<{ service: string; apiCount: number }>;
  crossService: boolean;
}

export interface TopologyConfig {
  pageIdPattern: string;
  pageApps: Record<string, { name: string; platform: string }>;
  ignorePageTokens: string[];
}

export interface TopologyManifestNode {
  kind: string;
  name: string;
  platform?: string;
  owner?: string;
  repo?: string;
  module?: string;
  description?: string;
  status?: string;
  source?: string;
}

export interface TopologyManifest {
  version: 1;
  nodes: TopologyManifestNode[];
  links: Array<{
    src: { kind: string; name: string };
    dst: { kind: string; name: string };
    linkType: string;
    contract?: string;
    topic?: string;
    evidence?: string;
    source?: string;
    confidence?: number;
    status?: string;
    note?: string;
  }>;
}

export interface TopologyImportStats {
  nodesCreated: number;
  nodesSkipped: number;
  linksCreated: number;
  linksSkipped: number;
  dryRun: boolean;
}

export interface TopologyReadiness {
  ready: boolean;
  missing: string[];
  hint: string;
}

/** 全景追踪矩阵：需求→功能点/规则→页面→接口（契约）→代码→表（字段）→用例 */
export interface PanoramaCase {
  id: string;
  title: string;
  priority: string;
  status: string;
  /** 关联通道：接口关联 / 代码关联 / 需求关联 */
  via: string;
}

export interface PanoramaNode {
  type: "requirement" | "page" | "api" | "code_artifact" | "table";
  id: string;
  relType: string;
  name: string;
  subtitle: string;
  missing: boolean;
  /** true = 图中已展开过的回边占位，不再展开 */
  ref: boolean;
  /** true = 子需求沿父级继承的页面（页面是模块级资产） */
  inherited?: boolean;
  children: PanoramaNode[];
  /** api 节点：契约字段透传 */
  contract?: {
    auth: string; service: string;
    params: Array<Record<string, unknown>>;
    bodyFields: Array<Record<string, unknown>>;
  };
  /** api/需求节点：三通道聚合的用例 */
  cases?: PanoramaCase[];
  /** table 节点：字段透传 */
  columns?: Array<{ name: string; type: string; nullable: boolean; primaryKey: boolean; comment: string }>;
}

export interface PanoramaFeature {
  id: string;
  name: string;
  kind: string;
  rules: string[];
  relatedApis: string[];
  matchedApiIds: string[];
}

export interface Panorama {
  requirement: { id: string; title: string; priority: string; status: string; owner: string };
  hasPrd: boolean;
  features: PanoramaFeature[];
  businessRules: Array<{ text: string; evidence: string }>;
  tree: PanoramaNode;
  stats: { pages: number; apis: number; codeArtifacts: number; tables: number; cases: number; uncoveredApis: number };
  /** 页面缺口语义：""=有页面；infra=接口型模块（无页面属正常）；missing=真缺口 */
  pageGap: string;
}

export interface TraceOverview {
  requirementTotal: number;
  coverageRate: number;
  linkedRate: number;
  layerCoverage: Record<string, number>;
  gaps: Array<{ id: string; title: string; missing: string[] }>;
  pendingRelationCount: number;
  staleRelationCount: number;
}

export interface MatrixRow {
  id: string;
  title: string;
  priority: string;
  status: string;
  page: number;
  api: number;
  code_artifact: number;
  table: number;
  coverage: number;
  missing: string[];
}

export interface ImpactItem {
  hop: number;
  type: string;
  id: string;
  name: string;
  relType: string;
}

export interface TraceEntityDetail {
  entity: Record<string, unknown>;
  relations: { upstream: TraceRelation[]; downstream: TraceRelation[] };
}

/** 关系类型语义字典（后端 /trace/relations/meta） */
export interface RelationMeta {
  type: string;
  label: string;
  reverseLabel: string;
  category: string;
  from: string;
  to: string;
  question: string;
  example: string;
  note: string;
}

export interface TraceLink {
  type: string;
  id: string;
  name: string;
  subtitle?: string;
  relLabel?: string;
  category?: string;
}

export interface TableColumn {
  name: string;
  type: string;
  nullable?: boolean;
  primaryKey?: boolean;
  comment?: string;
}

export interface ApiParam {
  name: string;
  in: string;
  type: string;
  required: boolean;
  default?: string | null;
  description: string;
  example: string;
}

/** 实体详情聚合接口（后端 /trace/detail） */
export interface TraceDetail {
  entityType: string;
  /** 实体关系来源集合（CODE_SCAN/DOC_PARSE/HUMAN/AI_INFER/SPEC），决定来源徽标 */
  sources?: string[];
  entity: Record<string, unknown>;
  relations: { upstream: TraceLink[]; downstream: TraceLink[] };
  extra: {
    // api
    contract?: {
      authRequirement: string; service: string; specRef?: string | null;
      requestSchema: { params?: ApiParam[]; bodyType?: string;
        bodyFields?: Array<{ name: string; type: string; description: string;
          example: string; required: boolean }> };
      responseSchema: { wrapper?: string; itemType?: string };
      internalCalls?: string;
    };
    implementations?: Array<{ filePath: string; entryPoint: string; commitSha?: string | null }>;
    implemented?: boolean;
    pages?: TraceLink[];
    apis?: TraceLink[];
    tables?: TraceLink[];
    // table
    columns?: TableColumn[];
    indexes?: Array<{ name: string; columns?: string[] | string; unique?: boolean; definition?: string }>;
    primaryKey?: string | null;
    writers?: TraceLink[];
    requirements?: TraceLink[];
    // page
    requirementDetail?: { id: string; title: string; priority: string; status: string;
      owner: string; description: string };
    // code_artifact
    filePath?: string;
    entryPoint?: string;
    // requirement
    layerCounts?: Record<string, number>;
  };
}

export interface TraceReleaseSummary {
  requirementTotal: number;
  linkedRequirementCount: number;
  linkedRate: number;
  confirmedRelationCount: number;
  [key: string]: unknown;
}

export interface TraceRelease {
  id: string;
  version: string;
  name?: string | null;
  description: string;
  changelog: Record<string, unknown>;
  releasedAt?: string | null;
  createdAt?: string | null;
  createdBy?: string | null;
  summary: TraceReleaseSummary;
}

export interface TraceReleaseSnapshot {
  requirements: Array<{
    id: string;
    title: string;
    status: string;
    priority: string;
    owner: string;
    plannedRelease?: string | null;
    releasedIn?: string | null;
  }>;
  relations: Array<{
    id: string;
    srcType: string;
    srcId: string;
    relType: string;
    dstType: string;
    dstId: string;
    source: string;
    confidence: number;
  }>;
  coverage: TraceReleaseSummary;
}

export interface TraceReleaseDetail extends TraceRelease {
  snapshot: TraceReleaseSnapshot;
}

export interface TraceReleaseDiff {
  requirements: {
    added: TraceReleaseSnapshot["requirements"];
    removed: TraceReleaseSnapshot["requirements"];
    changed: Array<{ before: TraceReleaseSnapshot["requirements"][number]; after: TraceReleaseSnapshot["requirements"][number] }>;
  };
  relations: {
    added: TraceReleaseSnapshot["relations"];
    removed: TraceReleaseSnapshot["relations"];
    changed: Array<{ before: TraceReleaseSnapshot["relations"][number]; after: TraceReleaseSnapshot["relations"][number] }>;
  };
  coverage: { from: TraceReleaseSummary; to: TraceReleaseSummary };
}

export interface ObligationItem {
  apiId: string; method: string; path: string; service: string; summary: string;
  obligations: { type: string; label: string; reason: string; evidence: string;
                 status: "covered" | "gap" | "waived"; coveredBy: string[] }[];
  covered: number; gap: number;
}

export interface TraceSearchHit { type: string; id: string; name: string }
export interface TraceSearchResult { query: string; truncated: boolean; hitCount: number; hits: TraceSearchHit[]; text: string }
export interface TraceImpact { root: { type: string; id: string }; affectedCount: number; items: ImpactItem[]; crossDatabaseWarning: boolean; maxDepth: number; depthCounts: Record<string, number>; truncated: boolean }

export function traceWorkspaceApi(pid: string) {
  const http = projectHttp(pid);
  return {
    requirements: () => http.get<Requirement[]>("/requirements"),
    panorama: (id: string) => http.get<Panorama>(`/trace/panorama?requirement_id=${encodeURIComponent(id)}`),
    overview: () => http.get<TraceOverview>("/trace/overview"),
    matrix: () => http.get<{ columns: string[]; rows: MatrixRow[] }>("/trace/matrix"),
    pending: (status: "proposed" | "stale") => http.get<{ total: number; staleCount: number; items: TraceRelation[] }>(`/trace/relations/pending?status=${status}`),
    meta: () => http.get<{ items: RelationMeta[]; categories: Record<string, string> }>("/trace/relations/meta"),
    impact: (id: string) => http.get<TraceImpact>(`/trace/impact/forward?entity_type=requirement&entity_id=${encodeURIComponent(id)}&max_hops=5`),
    search: (q: string, type: "page" | "api") => http.get<TraceSearchResult>(`/trace/search?q=${encodeURIComponent(q)}&entity_type=${type}`),
    detail: (type: string, id: string) => http.get<TraceDetail>(`/trace/detail?entity_type=${encodeURIComponent(type)}&entity_id=${encodeURIComponent(id)}`),
    relations: (id: string) => http.get<{ total: number; items: TraceRelation[] }>(`/trace/relations?entity_type=requirement&entity_id=${encodeURIComponent(id)}&direction=forward&status=all`),
    create: (body: { src_type: "requirement"; src_id: string; rel_type: "SPLITS_INTO" | "TRIGGERS"; dst_type: "page" | "api"; dst_id: string; note: string }) => http.post<{ relationId: string; status: string }>("/trace/relations", body),
    confirm: (id: string) => http.post<{ status: string }>(`/trace/relations/${encodeURIComponent(id)}/confirm`),
    reject: (id: string, reason: string) => http.post<{ status: string }>(`/trace/relations/${encodeURIComponent(id)}/reject`, { reason }),
    batchConfirm: (ids: string[]) => http.post<{ confirmed: number }>("/trace/relations/batch-confirm", { ids }),
  };
}

export const traceApi = {
  overview: () => get<TraceOverview>("/trace/overview"),
  matrix: () => get<{ columns: string[]; rows: MatrixRow[] }>("/trace/matrix"),
  /** 测试义务清单：接口「该测什么」+ 用例覆盖判定 */
  obligations: () => get<{
    items: ObligationItem[];
    stats: { apis: number; total: number; covered: number; gap: number; waived: number;
             byType: Record<string, { total: number; covered: number; gap: number; waived: number }>;
             labels: Record<string, string> };
  }>("/trace/obligations"),
  /** 孤儿检测：执行过但无需求关联的用例 / 无需求可达的接口与代码 */
  orphans: () => get<{
    orphanCases: Array<{ caseId: string; title: string; verdict: string; relatedApi: string }>;
    orphanApis: Array<{ apiId: string; method: string; path: string; service: string }>;
    orphanCode: Array<{ artifactId: string; entryPoint: string; filePath: string; apiId: string; service: string }>;
    stats: { orphanCases: number; orphanApis: number; orphanCode: number; totalCases: number; totalApis: number; totalCode: number };
  }>("/trace/orphans"),
  /** 图谱画布：全项目 confirmed 关系图（节点含类型/服务/来源，边含关系类型） */
  graph: (limit = 500) => get<{
    nodes: Array<{ id: string; type: string; rawId: string; name: string; subtitle: string;
                   service: string; sources: string[]; degree: number }>;
    edges: Array<{ source: string; target: string; relType: string; evidence: string; status?: string }>;
    truncated: boolean; stats: { nodes: number; edges: number };
  }>(`/trace/graph?limit=${limit}`),
  topology: (opts?: { includePending?: boolean; kind?: string; linkType?: string }) => {
    const qs = new URLSearchParams();
    if (opts?.includePending === false) qs.set("include_pending", "false");
    if (opts?.kind) qs.set("kind", opts.kind);
    if (opts?.linkType) qs.set("link_type", opts.linkType);
    const s = qs.toString();
    return get<TopologyGraph>(`/trace/topology${s ? `?${s}` : ""}`);
  },
  topologyNeighbors: (systemId: string) =>
    get<TopologyNeighbors>(`/trace/topology/neighbors?system_id=${encodeURIComponent(systemId)}`),
  topologySync: () =>
    post<{ nodes: number; links: number; skipped: number }>("/trace/topology/sync", {}),
  topologyConfig: () => get<TopologyConfig>("/trace/topology/config"),
  saveTopologyConfig: (body: TopologyConfig) => put<TopologyConfig>("/trace/topology/config", body),
  topologyExport: () => get<TopologyManifest>("/trace/topology/export"),
  topologyImport: (body: { manifest: TopologyManifest; dryRun?: boolean; status?: "proposed" | "confirmed" }) =>
    post<TopologyImportStats>("/trace/topology/import", body),
  topologyReadiness: () => get<TopologyReadiness>("/trace/topology/readiness"),
  registerSystem: (body: { kind: string; name: string; platform?: string; owner?: string; repo?: string; module?: string; description?: string }) =>
    post<TopologyNode>("/trace/topology/systems", body),
  registerSystemLink: (body: { srcId: string; dstId: string; linkType: string; contract?: string; topic?: string; evidence?: string; note?: string }) =>
    post<{ status: string; message: string }>("/trace/topology/links", body),
  pendingSystemLinks: () =>
    get<{ total: number; items: TopologyLink[] }>("/trace/topology/links/pending"),
  confirmSystemLink: (id: string) => post<{ status: string }>(`/trace/topology/links/${encodeURIComponent(id)}/confirm`, {}),
  rejectSystemLink: (id: string, reason = "") =>
    post<{ status: string }>(`/trace/topology/links/${encodeURIComponent(id)}/reject`, { reason }),
  dataLineage: () =>
    get<{ items: DataLineageItem[]; stats: { tables: number; crossServiceTables: number } }>(
      "/trace/topology/data-lineage"),
  pending: (status = "proposed") => get<{
    total: number; staleCount: number; items: TraceRelation[];
  }>(`/trace/relations/pending?status=${encodeURIComponent(status)}`),
  entity: (entityType: string, entityId: string) =>
    get<TraceEntityDetail>(
      `/trace/entity?entity_type=${encodeURIComponent(entityType)}&entity_id=${encodeURIComponent(entityId)}`
    ),
  impactForward: (entityType: string, entityId: string, maxHops = 3) =>
    get<{ root: { type: string; id: string }; affectedCount: number;
          items: ImpactItem[]; crossDatabaseWarning: boolean;
          maxDepth: number; depthCounts: Record<string, number>; truncated: boolean }>(
      `/trace/impact/forward?entity_type=${encodeURIComponent(entityType)}` +
      `&entity_id=${encodeURIComponent(entityId)}&max_hops=${maxHops}`
    ),
  impactBackward: (entityType: string, entityId: string, maxHops = 3) =>
    get<{ root: { type: string; id: string }; upstreamRequirements: ImpactItem[];
          allAffectedCount: number; items: ImpactItem[] }>(
      `/trace/impact/backward?entity_type=${encodeURIComponent(entityType)}` +
      `&entity_id=${encodeURIComponent(entityId)}&max_hops=${maxHops}`
    ),
  confirmRelation: (rid: string) => post<{ status: string }>(`/trace/relations/${rid}/confirm`),
  rejectRelation: (rid: string, reason: string) =>
    post<{ status: string }>(`/trace/relations/${rid}/reject`, { reason }),
  batchConfirm: (ids: string[]) =>
    post<{ confirmed: number }>("/trace/relations/batch-confirm", { ids }),
  relations: (entityType: string, entityId: string, direction = "both") =>
    get<{ total: number; items: TraceRelation[] }>(
      `/trace/relations?direction=${direction}` +
      `&entity_type=${encodeURIComponent(entityType)}&entity_id=${encodeURIComponent(entityId)}`
    ),
  apis: (status: "active" | "stale" | "all" = "active") =>
    get<Array<{ id: string; method: string; path: string; summary: string;
      service: string; source: string; status: string;
      upstreamRequirementCount: number }>>(`/trace/apis?status=${status}`),
  /** 单接口完整契约（参数/请求体字段），供 API 调试面板联动真实业务 */
  apiContract: (method: string, path: string) =>
    get<{
      id: string; method: string; path: string; summary: string; service: string; authRequirement: string;
      requestSchema: {
        params?: Array<{ in: string; name: string; type?: string; required?: boolean; description?: string; example?: string }>;
        bodyFields?: Array<{ name: string; type?: string; required?: boolean; description?: string; example?: string }>;
        bodyType?: string;
      };
      responseSchema: Record<string, unknown>;
    }>(`/trace/api-contract?method=${encodeURIComponent(method)}&path=${encodeURIComponent(path)}`),
  tables: () => get<Array<{ id: string; database: string; service: string; name: string;
    columnCount: number; upstreamRequirementCount: number }>>("/trace/tables"),
  detail: (entityType: string, entityId: string) =>
    get<TraceDetail>(
      `/trace/detail?entity_type=${encodeURIComponent(entityType)}` +
      `&entity_id=${encodeURIComponent(entityId)}`
    ),
  relationsMeta: () => get<{ items: RelationMeta[]; categories: Record<string, string> }>(
    "/trace/relations/meta"),
  releases: () => get<TraceRelease[]>("/trace/releases"),
  createRelease: (body: { version: string; name?: string; description?: string }) =>
    post<TraceRelease>("/trace/releases", body),
  release: (releaseId: string) =>
    get<TraceReleaseDetail>(`/trace/releases/${encodeURIComponent(releaseId)}`),
  releaseDiff: (fromVersion: string, toVersion: string) =>
    get<{ from: TraceRelease; to: TraceRelease; diff: TraceReleaseDiff }>(
      `/trace/releases/diff?from_version=${encodeURIComponent(fromVersion)}&to_version=${encodeURIComponent(toVersion)}`),
};
