import { del, get, post, put } from "./http";
import type {
  CoverageChain, CoverageEndpointSummaries, CoverageEndpointWorkspace, CoverageOverview,
  CoverageRun, CoverageSource, CoverageSuggestions, CoverageTarget, Task,
} from "./types";

const enc = encodeURIComponent;

export interface CoverageTargetInput {
  name: string;
  service: string;
  repoId: string;
  language: "java" | "python";
  dockerfile: string;
  context: string;
  startCommand: string[];
  containerPort: number;
  healthPath: string;
  readyTimeoutSeconds: number;
  buildTimeoutSeconds: number;
  sourceRoot: string;
  classFilesPath: string;
  env: Array<{ key: string; value: string; secret: boolean }>;
  dataDependencies: Array<{ id: string; kind: string; database?: string; initSqlFiles: string[]; topics: string[] }>;
  enabled: boolean;
}

export const coverageApi = {
  runtime: () => get<{ docker: { available: boolean; version: string; error: string }; note: string }>("/coverage/runtime"),
  targets: () => get<CoverageTarget[]>("/coverage/targets"),
  createTarget: (input: CoverageTargetInput) => post<CoverageTarget>("/coverage/targets", input),
  updateTarget: (id: string, input: CoverageTargetInput) => put<CoverageTarget>(`/coverage/targets/${enc(id)}`, input),
  deleteTarget: (id: string) => del<null>(`/coverage/targets/${enc(id)}`),
  checkTarget: (id: string) => post<{ ok: boolean; problems: string[]; docker: { available: boolean; version: string; error: string } }>(
    `/coverage/targets/${enc(id)}/check`, {}),
  overview: () => get<CoverageOverview>("/coverage/overview"),
  endpointSummaries: () => get<CoverageEndpointSummaries>("/coverage/endpoint-summaries"),
  endpointSummary: (input: { apiId?: string; method?: string; path?: string; runId?: string }) => {
    const qs = new URLSearchParams();
    if (input.apiId) qs.set("apiId", input.apiId);
    if (input.method) qs.set("method", input.method);
    if (input.path) qs.set("path", input.path);
    if (input.runId) qs.set("runId", input.runId);
    return get<CoverageEndpointWorkspace>(`/coverage/endpoint-summary?${qs.toString()}`);
  },
  runs: (limit = 30) => get<CoverageRun[]>(`/coverage/runs?limit=${limit}`),
  run: (id: string) => get<CoverageRun>(`/coverage/runs/${enc(id)}`),
  logs: (id: string) => get<{ build: string; service: string; error: string; cleanup: Record<string, unknown> }>(
    `/coverage/runs/${enc(id)}/logs`),
  chain: (id: string, apiId: string) => get<CoverageChain>(
    `/coverage/runs/${enc(id)}/chain?apiId=${enc(apiId)}`),
  source: (id: string, file: string, methodId = "") => get<CoverageSource>(
    `/coverage/runs/${enc(id)}/source?file=${enc(file)}&methodId=${enc(methodId)}`),
  suggestions: (id: string, apiId: string) => get<CoverageSuggestions>(
    `/coverage/runs/${enc(id)}/suggestions?apiId=${enc(apiId)}`),
  supplementCases: (id: string, apiId: string) => post<{ created: number; skipped?: number; cases: unknown[]; message: string }>(
    `/coverage/runs/${enc(id)}/supplement-cases`, { apiId }),
  start: (input: { targetId: string; scope: "full" | "partial"; caseIds?: string[]; envId?: string; timeoutSeconds?: number; retries?: number; concurrency?: number; executionMode?: "native" | "pytest-xdist" }) =>
    post<Task>("/coverage/run", input),
};
