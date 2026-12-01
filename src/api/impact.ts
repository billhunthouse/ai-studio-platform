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
  runs: () => get<ImpactRun[]>("/trace/impact/runs"),
};
