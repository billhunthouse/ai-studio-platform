import { del, get, post } from "./http";
import type {
  ApiChainRow, CallgraphRun, CallgraphSummary, CallsRelation, CaseCodeLink,
  ChainResult, CoverageSummary, SymbolDetail, Task,
} from "./types";

const enc = encodeURIComponent;

export const callgraphApi = {
  summary: () => get<CallgraphSummary>("/trace/callgraph/summary"),
  scan: (input: { repo?: string; repoId?: string }) => post<Task>("/trace/callgraph/scan", input),
  /** 扫描项目下全部已就绪仓库并重建跨仓库联动 */
  scanAll: () => post<Task>("/trace/callgraph/scan-all", {}),
  linkage: () => get<{ ready: boolean; links: import("./types").LinkageLink[]; stats: Record<string, unknown>; generatedAt?: string }>("/trace/callgraph/linkage"),
  apis: () => get<{
    generatedAt: string;
    items: ApiChainRow[];
    stats: { apis: number; missingEntries: number; withCoverage: number; note: string };
  }>("/trace/callgraph/apis"),
  chain: (apiId: string) => get<ChainResult & ApiChainRow>(`/trace/callgraph/api?apiId=${enc(apiId)}`),

  /** 符号详情：调用方/被调方、测试标记 */
  symbol: (methodId: string, repoId = "") =>
    get<SymbolDetail>(`/trace/callgraph/symbol?methodId=${enc(methodId)}&repoId=${enc(repoId)}`),
  /** 调用关系：上下 N 层 */
  calls: (method: string, repoId = "", up = 2, down = 2, includeTests = false) =>
    get<CallsRelation>(`/trace/callgraph/calls?method=${enc(method)}&repoId=${enc(repoId)}&up=${up}&down=${down}&includeTests=${includeTests}`),
  /** 两点调用路径 */
  path: (fromMethod: string, toMethod: string, repoId = "") =>
    get<{ path: string[] | null; steps: number }>(
      `/trace/callgraph/path?fromMethod=${enc(fromMethod)}&toMethod=${enc(toMethod)}&repoId=${enc(repoId)}`),
  /** 静态覆盖估算 */
  coverage: (repoId = "") => get<CoverageSummary>(`/trace/callgraph/coverage?repoId=${enc(repoId)}`),
  /** 扫描历史（索引简版） */
  runs: () => get<CallgraphRun[]>("/trace/callgraph/runs"),

  /* 用例 ↔ 代码关联 */
  linksOfMethod: (methodId: string, repoId = "") =>
    get<(CaseCodeLink & { caseId: string; title: string })[]>(
      `/trace/case-links?methodId=${enc(methodId)}&repoId=${enc(repoId)}`),
  linkCase: (input: { caseId: string; repoId: string; methodId: string }) =>
    post<unknown>("/trace/case-links", input),
  unlinkCase: (caseId: string, repoId: string, methodId: string) =>
    del<unknown>(`/trace/case-links?caseId=${enc(caseId)}&repoId=${enc(repoId)}&methodId=${enc(methodId)}`),
};
