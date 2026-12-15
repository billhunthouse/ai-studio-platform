import { del, get, post, put } from "./http";
import type {
  PerfAiAnalysis, PerfDashboard, PerfDataset, PerfExecution, PerfMetricsSnapshot, PerfNode,
  PerfNodeStats, PerfScenario, PerfShard, RequestSlowItem, RequestSummary, ShardPlan,
} from "./types";

const enc = encodeURIComponent;

export const perfApi = {
  dashboard: () => get<PerfDashboard>("/perf/dashboard"),

  /* 压测场景 */
  scenarios: () => get<PerfScenario[]>("/perf/scenarios"),
  scenario: (id: string) => get<PerfScenario>(`/perf/scenarios/${enc(id)}`),
  createScenario: (input: Partial<PerfScenario>) => post<PerfScenario>("/perf/scenarios", input),
  updateScenario: (id: string, input: Partial<PerfScenario>) =>
    put<PerfScenario>(`/perf/scenarios/${enc(id)}`, input),
  removeScenario: (id: string) => del<null>(`/perf/scenarios/${enc(id)}`),
  duplicateScenario: (id: string) => post<PerfScenario>(`/perf/scenarios/${enc(id)}/duplicate`),

  /* 数据集 */
  datasets: () => get<PerfDataset[]>("/perf/datasets"),
  uploadDataset: (body: { name: string; fileName: string; content: string; delimiter?: string; hasHeader?: boolean }) =>
    post<PerfDataset>("/perf/datasets", body),

  /* 执行 */
  executions: () => get<PerfExecution[]>("/perf/executions"),
  execution: (id: string) => get<PerfExecution>(`/perf/executions/${enc(id)}`),
  /** 发起压测：先就绪检查，不通过时抛错并带原因 */
  run: (input: { scenarioId: string; authorized: boolean }) =>
    post<{ execution: PerfExecution; taskId?: string }>("/perf/executions", input),
  readiness: (scenarioId: string) =>
    post<{ ok: boolean; issues: { key: string; message: string }[]; warnings: string[] }>(
      "/perf/readiness", { scenarioId }),
  stop: (id: string) => post<{ id: string }>(`/perf/executions/${enc(id)}/stop`),
  removeExecution: (id: string) => del<null>(`/perf/executions/${enc(id)}`),
  metrics: (id: string) => get<PerfMetricsSnapshot>(`/perf/executions/${enc(id)}/metrics`),

  /* AI 解读 */
  aiAnalysis: (id: string) => get<PerfAiAnalysis>(`/perf/executions/${enc(id)}/ai-analysis`),
  runAiAnalysis: (id: string) => post<PerfAiAnalysis>(`/perf/executions/${enc(id)}/ai-analysis`),

  /* 从接口测试导入 */
  importFromApis: (input: { scenarioId: string; apiIds: string[] }) =>
    post<{ scenarioId: string; imported: number; skipped: number }>("/perf/import-apis", input),
};

/** row37 请求性能监控：平台自身接口耗时（与 k6 压测指标无关）。 */
export const metricsApi = {
  requestSummary: (window = "1h") =>
    get<RequestSummary>(`/metrics/requests/summary?window=${enc(window)}`),
  slowRequests: (limit = 50) =>
    get<{ items: RequestSlowItem[]; thresholdMs: number; count: number }>(
      `/metrics/requests/slow?limit=${limit}`).then((r) => r.items),
  recentRequests: (limit = 50) =>
    get<{ items: RequestSlowItem[] }>(`/metrics/requests/recent?limit=${limit}`).then((r) => r.items),
  clearRequestMetrics: () => post<{ cleared: number }>("/metrics/requests/clear"),
};

/** row35 压测节点：接入码、节点列表、容量规划、分片记录。 */
export const perfNodesApi = {
  list: (pid: string) =>
    get<{ nodes: PerfNode[]; stats: PerfNodeStats }>(`/perf/nodes?pid=${enc(pid)}`),
  createPairCode: (pid: string, name: string, maxVus: number) =>
    post<{ code: string; expiresInSeconds: number; name: string; maxVus: number }>(
      `/perf/nodes/pair-codes?pid=${enc(pid)}`, { name, maxVus }),
  remove: (nodeId: string) => del<unknown>(`/perf/nodes/${enc(nodeId)}`),
  plan: (pid: string, vus: number, engine = "k6") =>
    post<ShardPlan>(`/perf/nodes/plan?pid=${enc(pid)}`, { vus, engine }),
  nodeShards: (nodeId: string) =>
    get<{ nodeId: string; shards: PerfShard[]; count: number }>(
      `/perf/nodes/${enc(nodeId)}/shards`).then((r) => r.shards),
  /** 汇总最近分片：从节点列表逐个取，最多 5 个节点，避免 N+1 打爆后端 */
  recentShards: async (pid: string): Promise<PerfShard[]> => {
    const { nodes } = await perfNodesApi.list(pid);
    const picked = nodes.slice(0, 5);
    const groups = await Promise.all(
      picked.map((n) => perfNodesApi.nodeShards(n.id).catch(() => [] as PerfShard[])));
    return groups.flat()
      .sort((a, b) => String(b.createdAt ?? "").localeCompare(String(a.createdAt ?? "")))
      .slice(0, 30);
  },
};
