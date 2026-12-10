import { del, get, post, put } from "./http";
import type { Repo, RepoRole, ScanProfile, Task } from "./types";

/** 导入初始化报告（onboard 流水线汇总，落 import_runs 集合） */
export interface ImportRun {
  id: string;
  projectId: string;
  repoId: string;
  repoName: string;
  generateCases: boolean;
  steps: { name: string; status: string; result: string; at: string }[];
  status: string;
  at: string;
  /** 结构化扫描结果（P0 协议）：插件级实体/警告/统计 */
  scanResults?: {
    plugin: string; summary: string; entityCount: number;
    warnings: { file: string; message: string }[];
  }[];
}

export const reposApi = {
  list: () => get<Repo[]>("/repos"),
  create: (input: { name: string; url: string; branch?: string; role?: RepoRole; system?: string }) =>
    post<Repo>("/repos", input),
  clone: (id: string) => post<Task>(`/repos/${encodeURIComponent(id)}/clone`),
  sync: (id: string) => post<Task>(`/repos/${encodeURIComponent(id)}/sync`),
  /** 导入初始化流水线（后台任务）：扫描→探测→挖掘→（可选）用例→PRD→拓扑 */
  onboard: (id: string, generateCases = true) =>
    post<Task>(`/repos/${encodeURIComponent(id)}/onboard`, { generateCases }),
  importRuns: () => get<ImportRun[]>("/repos/import-runs"),
  /** 更新扫描画像（scan_profile），下次扫描/同步重扫生效 */
  updateProfile: (id: string, profile: ScanProfile) =>
    put<Repo>(`/repos/${encodeURIComponent(id)}/profile`, profile),
  remove: (id: string, removeFiles = false) =>
    del<null>(`/repos/${encodeURIComponent(id)}?removeFiles=${removeFiles ? "true" : "false"}`),
};
