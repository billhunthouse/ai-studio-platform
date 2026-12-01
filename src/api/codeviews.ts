import { get } from "./http";
import type { CaseCompare, CodeGraph, FileDetail, FileTreeResult, Hotspots, ModuleDeps } from "./types";

const enc = encodeURIComponent;

export const codeviewsApi = {
  files: (repoId: string) => get<FileTreeResult>(`/trace/codes/files?repoId=${enc(repoId)}`),
  file: (repoId: string, path: string) =>
    get<FileDetail>(`/trace/codes/file?repoId=${enc(repoId)}&path=${enc(path)}`),
  hotspots: (repoId: string, commits = 500) =>
    get<Hotspots>(`/trace/codes/hotspots?repoId=${enc(repoId)}&commits=${commits}`),
  graph: (repoId: string, limit = 300) =>
    get<CodeGraph>(`/trace/codes/graph?repoId=${enc(repoId)}&limit=${limit}`),
  modules: (repoId: string, depth = 1) =>
    get<ModuleDeps>(`/trace/codes/modules?repoId=${enc(repoId)}&depth=${depth}`),
  casesCompare: (repoId = "") =>
    get<CaseCompare>(`/trace/codes/cases-compare?repoId=${enc(repoId)}`),
};
