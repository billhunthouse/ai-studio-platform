import { get, post, put } from "./http";
import type { Task, TestRun, TestRunConfig } from "./types";

const enc = encodeURIComponent;

export const testRunsApi = {
  config: () => get<TestRunConfig>("/trace/tests/config"),
  saveConfig: (input: { enabled: boolean; runner?: string; timeoutSeconds?: number }) =>
    put<TestRunConfig>("/trace/tests/config", input),
  run: (repoId: string) => post<Task>("/trace/tests/run", { repoId }),
  latest: (repoId = "") => get<TestRun>(`/trace/tests/latest?repoId=${enc(repoId)}`),
  runs: (repoId = "") => get<{ id: string; status: string; runner?: string; coveragePercent: number; finishedAt: string }[]>(
    `/trace/tests/runs?repoId=${enc(repoId)}`),
  runDetail: (runId: string) => get<TestRun>(`/trace/tests/runs/${enc(runId)}`),
};
