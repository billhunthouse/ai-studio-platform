import { del, get, post } from "./http";
import type { ImpactResult, ImpactRun, ImpactSnapshot } from "./types";

export const impactApi = {
  snapshots: () => get<ImpactSnapshot[]>("/trace/impact/snapshots"),
  captureSnapshot: (repo: string, label = "") =>
    post<ImpactSnapshot>("/trace/impact/snapshots", { repo, label }),
  removeSnapshot: (id: string) => del<null>(`/trace/impact/snapshots/${encodeURIComponent(id)}`),
  analyze: (input: {
    mode: "git" | "snapshot" | "function";
    /** 按一个函数：假设修改该方法（mode=function） */
    methodId?: string;
    repo?: string;
    /** 指定已登记仓库（多仓库项目推荐；服务端解析本地路径） */
    repoId?: string;
    baseRef?: string;
    headRef?: string;
    snapshotId?: string;
  }) => post<ImpactResult>("/trace/impact/analyze", input),
  /** 分析 + 雷达报告（受影响功能点/变更分类/回归分层/通知清单） */
  radar: (input: {
    mode: "git" | "snapshot" | "function";
    methodId?: string;
    repo?: string;
    repoId?: string;
    baseRef?: string;
    headRef?: string;
    snapshotId?: string;
  }) => post<ImpactResult>("/trace/impact/radar", input),
  runs: () => get<ImpactRun[]>("/trace/impact/runs"),
  /** 单条记录全量回看（存量记录可能只有摘要，full=false） */
  run: (id: string) => get<ImpactRun>(`/trace/impact/runs/${encodeURIComponent(id)}`),
  /** 生成/刷新 AI 影响解读（确定性结果不变） */
  aiSummary: (runId: string, withAi = true) =>
    post<import("./types").ImpactAiSummary>(`/trace/impact/runs/${encodeURIComponent(runId)}/ai-summary`, { withAi }),
};
