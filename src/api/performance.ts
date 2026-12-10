import { del, get, post, put } from "./http";
import type {
  PerfAiAnalysis, PerfDashboard, PerfDataset, PerfExecution, PerfMetricsSnapshot, PerfScenario,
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
