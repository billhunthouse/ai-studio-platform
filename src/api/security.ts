import { get, post } from "./http";
import type { SecurityIgnore, SecurityScan, Task } from "./types";

const enc = encodeURIComponent;

export const securityApi = {
  scan: (repoId: string) => post<Task>("/trace/security/scan", { repoId }),
  latest: (repoId = "") => get<SecurityScan>(`/trace/security/latest?repoId=${enc(repoId)}`),
  ignore: (scanId: string, fingerprint: string, reason = "") =>
    post<SecurityScan>(`/trace/security/${enc(scanId)}/ignore`, { fingerprint, reason }),
  toDefect: (scanId: string, fingerprint: string) =>
    post<{ id: string; status: string }>(`/trace/security/${enc(scanId)}/defect`, { fingerprint }),
  ignores: () => get<SecurityIgnore[]>("/trace/security/ignores"),
};
